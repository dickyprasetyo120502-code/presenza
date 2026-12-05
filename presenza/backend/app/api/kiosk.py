from datetime import time
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.biometric.face_engine import (
    cosine_similarity,
    decode_base64_image,
    decrypt_embedding,
    extract_embedding_and_check_liveness,
)
from app.core.database import get_db
from app.core.security import now_jakarta
from app.hardware.fingerprint import MockFingerprintAdapter
from app.models.entities import (
    Attendance,
    AttendanceMethod,
    AttendanceStatus,
    BiometricTemplate,
    BiometricType,
    Employee,
    EmployeeStatus,
)

router = APIRouter(prefix="/kiosk", tags=["Public Attendance Kiosk"])

SIMILARITY_THRESHOLD = 0.85
_fp_device = MockFingerprintAdapter()
_fp_device.connect()


class KioskFaceRequest(BaseModel):
    image_base64: str
    action: Literal["CHECK_IN", "CHECK_OUT"] = "CHECK_IN"


class KioskFingerprintRequest(BaseModel):
    employee_code: str
    action: Literal["CHECK_IN", "CHECK_OUT"] = "CHECK_IN"


def _process_attendance(
    db: Session,
    emp: Employee,
    method: AttendanceMethod,
    action: Literal["CHECK_IN", "CHECK_OUT"],
    score_str: str,
):
    now = now_jakarta()
    today = now.date()

    existing = (
        db.query(Attendance)
        .filter(
            Attendance.employee_id == emp.id,
            Attendance.attendance_date == today,
        )
        .first()
    )

    if action == "CHECK_IN":
        if existing:
            return {
                "action": "CHECK_IN",
                "already_recorded": True,
                "employee_code": emp.employee_code,
                "full_name": emp.full_name,
                "department": emp.department.name if emp.department else "-",
                "status": existing.status.value,
                "timestamp": existing.check_in_time.strftime("%H:%M:%S WIB")
                if existing.check_in_time
                else now.strftime("%H:%M:%S WIB"),
                "message": "Anda sudah melakukan Absen Masuk hari ini.",
            }

        att_status = (
            AttendanceStatus.LATE
            if now.time() > time(9, 15)
            else AttendanceStatus.ON_TIME
        )
        db.add(
            Attendance(
                employee_id=emp.id,
                attendance_date=today,
                check_in_time=now,
                method=method,
                status=att_status,
                verification_score=score_str,
            )
        )
        db.commit()
        return {
            "action": "CHECK_IN",
            "already_recorded": False,
            "employee_code": emp.employee_code,
            "full_name": emp.full_name,
            "department": emp.department.name if emp.department else "-",
            "status": att_status.value,
            "timestamp": now.strftime("%H:%M:%S WIB"),
            "message": "Absen Masuk berhasil dicatat.",
        }

    # CHECK_OUT
    if not existing or not existing.check_in_time:
        raise HTTPException(
            status_code=400,
            detail="Belum ada data Absen Masuk hari ini. Silakan Absen Masuk terlebih dahulu.",
        )
    if existing.check_out_time is not None:
        return {
            "action": "CHECK_OUT",
            "already_recorded": True,
            "employee_code": emp.employee_code,
            "full_name": emp.full_name,
            "department": emp.department.name if emp.department else "-",
            "status": existing.status.value,
            "timestamp": existing.check_out_time.strftime("%H:%M:%S WIB"),
            "message": "Anda sudah melakukan Absen Pulang hari ini.",
        }

    existing.check_out_time = now
    if now.time() < time(17, 0):
        existing.status = AttendanceStatus.EARLY_DEPARTURE
    elif now.time() > time(18, 30):
        existing.status = AttendanceStatus.OVERTIME

    db.commit()
    return {
        "action": "CHECK_OUT",
        "already_recorded": False,
        "employee_code": emp.employee_code,
        "full_name": emp.full_name,
        "department": emp.department.name if emp.department else "-",
        "status": existing.status.value,
        "timestamp": now.strftime("%H:%M:%S WIB"),
        "message": "Absen Pulang berhasil dicatat.",
    }


@router.post("/face")
def kiosk_face_attendance(payload: KioskFaceRequest, db: Session = Depends(get_db)):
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
        raise HTTPException(status_code=404, detail="Belum ada wajah karyawan yang terdaftar.")

    best_match = None
    best_score = -1.0
    for tpl in templates:
        score = cosine_similarity(analysis.embedding, decrypt_embedding(tpl.encrypted_template))
        if score > best_score:
            best_score = score
            best_match = tpl

    if best_match is None or best_score < SIMILARITY_THRESHOLD:
        raise HTTPException(status_code=401, detail="Wajah tidak dikenali.")

    return _process_attendance(
        db, best_match.employee, AttendanceMethod.FACE, payload.action, f"{best_score:.3f}"
    )


@router.post("/fingerprint")
def kiosk_fingerprint_attendance(
    payload: KioskFingerprintRequest, db: Session = Depends(get_db)
):
    emp = (
        db.query(Employee)
        .filter(
            Employee.employee_code == payload.employee_code.strip(),
            Employee.status == EmployeeStatus.ACTIVE,
        )
        .first()
    )
    if not emp:
        raise HTTPException(status_code=404, detail="Karyawan aktif tidak ditemukan.")

    tpl = (
        db.query(BiometricTemplate)
        .filter(
            BiometricTemplate.employee_id == emp.id,
            BiometricTemplate.biometric_type == BiometricType.FINGERPRINT_TEMPLATE,
            BiometricTemplate.is_active.is_(True),
        )
        .first()
    )
    if not tpl:
        raise HTTPException(status_code=404, detail="Sidik jari belum terdaftar.")

    capture = _fp_device.capture(emp.employee_code)
    if not capture.success or not capture.template_bytes:
        raise HTTPException(status_code=400, detail=capture.message)

    res = _fp_device.verify(capture.template_bytes, tpl.encrypted_template)
    if not res.matched:
        raise HTTPException(status_code=401, detail=res.message)

    return _process_attendance(
        db, emp, AttendanceMethod.FINGERPRINT, payload.action, f"{res.score:.2f}"
    )
