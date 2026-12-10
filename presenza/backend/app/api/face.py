from datetime import time
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.biometric.face_engine import (
    cosine_similarity,
    decode_base64_image,
    decrypt_embedding,
    encrypt_embedding,
    extract_embedding_and_check_liveness,
)
from app.core.database import get_db
from app.core.security import now_jakarta
from app.models.entities import (
    Attendance,
    AttendanceMethod,
    AttendanceStatus,
    AuditLog,
    BiometricTemplate,
    BiometricType,
    Employee,
    EmployeeStatus,
    User,
    UserRole,
)

router = APIRouter(prefix="/face", tags=["Face Recognition"])

SIMILARITY_THRESHOLD = 0.85


class FaceEnrollRequest(BaseModel):
    employee_id: int
    image_base64: str
    consent_confirmed: bool = False


class FaceVerifyRequest(BaseModel):
    image_base64: str


@router.post("/enroll", status_code=status.HTTP_201_CREATED)
def enroll_face(
    payload: FaceEnrollRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.HR_MANAGER)),
):
    emp = db.query(Employee).filter(Employee.id == payload.employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found.")

    if not emp.biometric_consent and not payload.consent_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Employee biometric consent is required before enrollment.",
        )

    if payload.consent_confirmed and not emp.biometric_consent:
        emp.biometric_consent = True

    try:
        img = decode_base64_image(payload.image_base64)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    analysis = extract_embedding_and_check_liveness(img)
    if not analysis.detected or not analysis.liveness_passed or analysis.embedding is None:
        raise HTTPException(status_code=400, detail=analysis.liveness_reason)

    # Deactivate previous face templates for this employee
    db.query(BiometricTemplate).filter(
        BiometricTemplate.employee_id == emp.id,
        BiometricTemplate.biometric_type == BiometricType.FACE_EMBEDDING,
        BiometricTemplate.is_active.is_(True),
    ).update({"is_active": False})

    encrypted = encrypt_embedding(analysis.embedding)
    template = BiometricTemplate(
        employee_id=emp.id,
        biometric_type=BiometricType.FACE_EMBEDDING,
        encrypted_template=encrypted,
        model_version="opencv-256d-v1",
        is_active=True,
    )
    db.add(template)
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="FACE_ENROLLED",
            resource="biometric_templates",
            detail=f"Enrolled face embedding for {emp.employee_code}",
        )
    )
    db.commit()

    return {
        "status": "enrolled",
        "employee_id": emp.id,
        "employee_code": emp.employee_code,
        "full_name": emp.full_name,
    }


@router.post("/verify-attendance")
def verify_face_attendance(
    payload: FaceVerifyRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    try:
        img = decode_base64_image(payload.image_base64)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    analysis = extract_embedding_and_check_liveness(img)
    if not analysis.detected or not analysis.liveness_passed or analysis.embedding is None:
        raise HTTPException(status_code=400, detail=analysis.liveness_reason)

    templates = (
        db.query(BiometricTemplate)
        .join(Employee, Employee.id == BiometricTemplate.employee_id)
        .filter(
            BiometricTemplate.biometric_type == BiometricType.FACE_EMBEDDING,
            BiometricTemplate.is_active.is_(True),
            Employee.status == EmployeeStatus.ACTIVE,
        )
        .all()
    )

    if not templates:
        raise HTTPException(
            status_code=404,
            detail="No enrolled face templates found. Please enroll an employee first.",
        )

    best_match: BiometricTemplate | None = None
    best_score = -1.0

    for tpl in templates:
        stored_vec = decrypt_embedding(tpl.encrypted_template)
        score = cosine_similarity(analysis.embedding, stored_vec)
        if score > best_score:
            best_score = score
            best_match = tpl

    if best_match is None or best_score < SIMILARITY_THRESHOLD:
        raise HTTPException(
            status_code=400,
            detail=f"Face not recognized (confidence {max(0.0, best_score):.2f}).",
        )

    emp = best_match.employee
    now = now_jakarta()
    today = now.date()

    # Prevent duplicate check-in on the same day
    existing = (
        db.query(Attendance)
        .filter(
            Attendance.employee_id == emp.id,
            Attendance.attendance_date == today,
        )
        .first()
    )
    if existing:
        return {
            "already_checked_in": True,
            "employee_code": emp.employee_code,
            "full_name": emp.full_name,
            "department": emp.department.name if emp.department else "-",
            "avatar_url": emp.avatar_url,
            "status": existing.status.value,
            "confidence": round(best_score, 3),
            "timestamp": existing.check_in_time.strftime("%H:%M:%S WIB")
            if existing.check_in_time
            else now.strftime("%H:%M:%S WIB"),
            "message": "Attendance already recorded for today.",
        }

    # Check schedule (default 09:00 + 15m grace)
    cutoff = time(9, 15)
    att_status = (
        AttendanceStatus.LATE if now.time() > cutoff else AttendanceStatus.ON_TIME
    )

    record = Attendance(
        employee_id=emp.id,
        attendance_date=today,
        check_in_time=now,
        method=AttendanceMethod.FACE,
        status=att_status,
        verification_score=f"{best_score:.3f}",
    )
    db.add(record)
    db.commit()

    return {
        "already_checked_in": False,
        "employee_code": emp.employee_code,
        "full_name": emp.full_name,
        "department": emp.department.name if emp.department else "-",
        "avatar_url": emp.avatar_url,
        "status": att_status.value,
        "confidence": round(best_score, 3),
        "timestamp": now.strftime("%H:%M:%S WIB"),
        "message": "Attendance verified and recorded.",
    }
