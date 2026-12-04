from datetime import date, time
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.core.security import now_jakarta
from app.models.entities import (
    Attendance,
    AttendanceMethod,
    AttendanceStatus,
    AuditLog,
    Employee,
    User,
    UserRole,
)

router = APIRouter(prefix="/attendance", tags=["Attendance Management"])


class CheckOutRequest(BaseModel):
    employee_code: str


class ManualAttendanceRequest(BaseModel):
    employee_code: str
    attendance_date: date
    status: AttendanceStatus  # PERMISSION | SICK_LEAVE | ABSENT | OVERTIME


@router.get("")
def list_attendance(
    search: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    status_filter: AttendanceStatus | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = db.query(Attendance).join(Employee, Employee.id == Attendance.employee_id)

    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Employee.full_name.ilike(term),
                Employee.employee_code.ilike(term),
            )
        )
    if start_date:
        query = query.filter(Attendance.attendance_date >= start_date)
    if end_date:
        query = query.filter(Attendance.attendance_date <= end_date)
    if status_filter:
        query = query.filter(Attendance.status == status_filter)

    total = query.count()
    rows = (
        query.order_by(Attendance.attendance_date.desc(), Attendance.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items = [
        {
            "id": r.id,
            "employee_code": r.employee.employee_code if r.employee else "-",
            "full_name": r.employee.full_name if r.employee else "Unknown",
            "department": (
                r.employee.department.name
                if r.employee and r.employee.department
                else "-"
            ),
            "attendance_date": r.attendance_date.isoformat(),
            "check_in_time": r.check_in_time.strftime("%H:%M:%S WIB")
            if r.check_in_time
            else "-",
            "check_out_time": r.check_out_time.strftime("%H:%M:%S WIB")
            if r.check_out_time
            else "-",
            "method": r.method.value,
            "status": r.status.value,
        }
        for r in rows
    ]

    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/check-out")
def check_out(
    payload: CheckOutRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    emp = (
        db.query(Employee)
        .filter(Employee.employee_code == payload.employee_code.strip())
        .first()
    )
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found.")

    now = now_jakarta()
    today = now.date()

    record = (
        db.query(Attendance)
        .filter(
            Attendance.employee_id == emp.id,
            Attendance.attendance_date == today,
        )
        .first()
    )
    if not record:
        raise HTTPException(
            status_code=400, detail="No check-in record found for today."
        )
    if record.check_out_time is not None:
        raise HTTPException(
            status_code=400, detail="Employee has already checked out today."
        )

    record.check_out_time = now
    if now.time() < time(17, 0):
        record.status = AttendanceStatus.EARLY_DEPARTURE
    elif now.time() > time(18, 30):
        record.status = AttendanceStatus.OVERTIME

    db.commit()
    return {
        "status": record.status.value,
        "check_out_time": now.strftime("%H:%M:%S WIB"),
        "message": "Check-out recorded.",
    }


@router.post("/manual", status_code=status.HTTP_201_CREATED)
def record_manual_attendance(
    payload: ManualAttendanceRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.HR_MANAGER)),
):
    emp = (
        db.query(Employee)
        .filter(Employee.employee_code == payload.employee_code.strip())
        .first()
    )
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found.")

    existing = (
        db.query(Attendance)
        .filter(
            Attendance.employee_id == emp.id,
            Attendance.attendance_date == payload.attendance_date,
        )
        .first()
    )
    if existing:
        existing.status = payload.status
        existing.method = AttendanceMethod.MANUAL
    else:
        db.add(
            Attendance(
                employee_id=emp.id,
                attendance_date=payload.attendance_date,
                method=AttendanceMethod.MANUAL,
                status=payload.status,
            )
        )

    db.add(
        AuditLog(
            user_id=current_user.id,
            action="ATTENDANCE_MANUAL",
            resource="attendance",
            detail=f"{emp.employee_code} marked {payload.status.value} on {payload.attendance_date}",
        )
    )
    db.commit()
    return {"status": "saved", "employee_code": emp.employee_code}
