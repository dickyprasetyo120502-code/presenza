import csv
import io
from datetime import date, timedelta
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.database import get_db
from app.core.security import now_jakarta
from app.models.entities import Attendance, AttendanceStatus, Employee, User, UserRole

router = APIRouter(prefix="/reports", tags=["Reports & Analytics"])


def _resolve_range(period: str, start: date | None, end: date | None):
    today = now_jakarta().date()
    if period == "weekly":
        return today - timedelta(days=today.weekday()), today
    if period == "monthly":
        return today.replace(day=1), today
    if period == "custom" and start and end:
        return start, end
    return today, today


@router.get("/summary")
def get_report_summary(
    period: str = Query(default="daily"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.HR_MANAGER)),
):
    start_date, end_date = _resolve_range(period, start, end)
    rows = (
        db.query(Attendance)
        .join(Employee, Employee.id == Attendance.employee_id)
        .filter(
            Attendance.attendance_date >= start_date,
            Attendance.attendance_date <= end_date,
        )
        .order_by(Attendance.attendance_date.desc())
        .all()
    )

    on_time = sum(1 for r in rows if r.status == AttendanceStatus.ON_TIME)
    late = sum(1 for r in rows if r.status == AttendanceStatus.LATE)
    absent = sum(1 for r in rows if r.status == AttendanceStatus.ABSENT)
    leave = sum(
        1
        for r in rows
        if r.status in {AttendanceStatus.PERMISSION, AttendanceStatus.SICK_LEAVE}
    )

    items = [
        {
            "employee_code": r.employee.employee_code if r.employee else "-",
            "full_name": r.employee.full_name if r.employee else "Unknown",
            "department": (
                r.employee.department.name
                if r.employee and r.employee.department
                else "-"
            ),
            "date": r.attendance_date.isoformat(),
            "check_in": r.check_in_time.strftime("%H:%M:%S")
            if r.check_in_time
            else "-",
            "check_out": r.check_out_time.strftime("%H:%M:%S")
            if r.check_out_time
            else "-",
            "method": r.method.value,
            "status": r.status.value,
        }
        for r in rows
    ]

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "totals": {
            "records": len(rows),
            "on_time": on_time,
            "late": late,
            "absent": absent,
            "leave": leave,
        },
        "items": items,
    }


@router.get("/export/csv")
def export_csv(
    period: str = Query(default="daily"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.HR_MANAGER)),
):
    summary = get_report_summary(period=period, start=start, end=end, db=db)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        ["Employee ID", "Full Name", "Department", "Date", "Check In", "Check Out", "Method", "Status"]
    )
    for item in summary["items"]:
        writer.writerow(
            [
                item["employee_code"],
                item["full_name"],
                item["department"],
                item["date"],
                item["check_in"],
                item["check_out"],
                item["method"],
                item["status"],
            ]
        )

    output.seek(0)
    filename = f"presenza_report_{period}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/export/excel")
def export_excel(
    period: str = Query(default="daily"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.HR_MANAGER)),
):
    summary = get_report_summary(period=period, start=start, end=end, db=db)
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance Report"
    ws.append(
        ["Employee ID", "Full Name", "Department", "Date", "Check In", "Check Out", "Method", "Status"]
    )
    for item in summary["items"]:
        ws.append(
            [
                item["employee_code"],
                item["full_name"],
                item["department"],
                item["date"],
                item["check_in"],
                item["check_out"],
                item["method"],
                item["status"],
            ]
        )

    stream = io.BytesIO()
    wb.save(stream)
    stream.seek(0)
    filename = f"presenza_report_{period}.xlsx"
    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
