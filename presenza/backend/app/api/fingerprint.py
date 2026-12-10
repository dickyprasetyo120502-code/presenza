from datetime import time
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.core.security import now_jakarta
from app.hardware.fingerprint import MockFingerprintAdapter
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

router = APIRouter(prefix="/fingerprint", tags=["Fingerprint Attendance"])

# In production, swap MockFingerprintAdapter with RealFingerprintAdapter via config
_device = MockFingerprintAdapter()
_device.connect()


class FingerprintEnrollRequest(BaseModel):
    employee_id: int
    consent_confirmed: bool = False


class FingerprintVerifyRequest(BaseModel):
    employee_code: str


@router.get("/status")
def get_device_status(_: User = Depends(get_current_user)):
    st = _device.getDeviceStatus()
    return {
        "connected": st.connected,
        "device_id": st.device_id,
        "device_name": st.device_name,
        "demo_mode": st.demo_mode,
        "message": st.message,
    }


@router.post("/enroll", status_code=status.HTTP_201_CREATED)
def enroll_fingerprint(
    payload: FingerprintEnrollRequest,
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

    capture = _device.capture(emp.employee_code)
    if not capture.success or not capture.template_bytes:
        raise HTTPException(status_code=400, detail=capture.message)

    db.query(BiometricTemplate).filter(
        BiometricTemplate.employee_id == emp.id,
        BiometricTemplate.biometric_type == BiometricType.FINGERPRINT_TEMPLATE,
        BiometricTemplate.is_active.is_(True),
    ).update({"is_active": False})

    db.add(
        BiometricTemplate(
            employee_id=emp.id,
            biometric_type=BiometricType.FINGERPRINT_TEMPLATE,
            encrypted_template=capture.template_bytes,
            model_version="mock-fp-v1",
            is_active=True,
        )
    )
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="FINGERPRINT_ENROLLED",
            resource="biometric_templates",
            detail=f"Enrolled fingerprint for {emp.employee_code}",
        )
    )
    db.commit()

    return {
        "status": "enrolled",
        "demo_mode": _device.getDeviceStatus().demo_mode,
        "employee_code": emp.employee_code,
        "full_name": emp.full_name,
    }


@router.post("/verify-attendance")
def verify_fingerprint_attendance(
    payload: FingerprintVerifyRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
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
        raise HTTPException(status_code=404, detail="Active employee not found.")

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
        raise HTTPException(
            status_code=404,
            detail="Fingerprint not enrolled for this employee.",
        )

    capture = _device.capture(emp.employee_code)
    if not capture.success or not capture.template_bytes:
        raise HTTPException(status_code=400, detail=capture.message)

    res = _device.verify(capture.template_bytes, tpl.encrypted_template)
    if not res.matched:
        raise HTTPException(status_code=400, detail=res.message)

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
    if existing:
        return {
            "already_checked_in": True,
            "demo_mode": _device.getDeviceStatus().demo_mode,
            "employee_code": emp.employee_code,
            "full_name": emp.full_name,
            "department": emp.department.name if emp.department else "-",
            "status": existing.status.value,
            "timestamp": existing.check_in_time.strftime("%H:%M:%S WIB")
            if existing.check_in_time
            else now.strftime("%H:%M:%S WIB"),
            "message": "Attendance already recorded for today.",
        }

    cutoff = time(9, 15)
    att_status = (
        AttendanceStatus.LATE if now.time() > cutoff else AttendanceStatus.ON_TIME
    )

    db.add(
        Attendance(
            employee_id=emp.id,
            attendance_date=today,
            check_in_time=now,
            method=AttendanceMethod.FINGERPRINT,
            status=att_status,
            verification_score=f"{res.score:.2f}",
        )
    )
    db.commit()

    return {
        "already_checked_in": False,
        "demo_mode": _device.getDeviceStatus().demo_mode,
        "employee_code": emp.employee_code,
        "full_name": emp.full_name,
        "department": emp.department.name if emp.department else "-",
        "status": att_status.value,
        "timestamp": now.strftime("%H:%M:%S WIB"),
        "message": "Fingerprint verified and attendance recorded.",
    }
