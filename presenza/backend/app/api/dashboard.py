from datetime import date, timedelta
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import now_jakarta
from app.models.entities import (
    Attendance,
    AttendanceStatus,
    Department,
    Employee,
    EmployeeStatus,
    User,
)

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("")
def get_dashboard_stats(
    filter: str = Query(default="today"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    today = now_jakarta().date()
    if filter == "week":
        start_date = today - timedelta(days=today.weekday())
        end_date = today
    elif filter == "month":
        start_date = today.replace(day=1)
        end_date = today
    elif filter == "custom" and start and end:
        start_date = start
        end_date = end
    else:
        start_date = today
        end_date = today

    total_employees = (
        db.query(Employee).filter(Employee.status == EmployeeStatus.ACTIVE).count()
    )

    present_count = (
        db.query(func.count(func.distinct(Attendance.employee_id)))
        .filter(
            Attendance.attendance_date >= start_date,
            Attendance.attendance_date <= end_date,
            Attendance.status.in_([AttendanceStatus.ON_TIME, AttendanceStatus.LATE, AttendanceStatus.OVERTIME]),
        )
        .scalar()
        or 0
    )

    late_count = (
        db.query(func.count(func.distinct(Attendance.employee_id)))
        .filter(
            Attendance.attendance_date >= start_date,
            Attendance.attendance_date <= end_date,
            Attendance.status == AttendanceStatus.LATE,
        )
        .scalar()
        or 0
    )

    absent_count = max(0, total_employees - present_count)
    attendance_rate = (
        round((present_count / total_employees) * 100, 1)
        if total_employees > 0
        else 0.0
    )

    # Department stats
    departments = db.query(Department).all()
    dept_stats = []
    for dept in departments:
        dept_total = (
            db.query(Employee)
            .filter(Employee.department_id == dept.id, Employee.status == EmployeeStatus.ACTIVE)
            .count()
        )
        dept_present = (
            db.query(func.count(func.distinct(Attendance.employee_id)))
            .join(Employee, Employee.id == Attendance.employee_id)
            .filter(
                Employee.department_id == dept.id,
                Attendance.attendance_date >= start_date,
                Attendance.attendance_date <= end_date,
            )
            .scalar()
            or 0
        )
        dept_rate = round((dept_present / dept_total) * 100, 1) if dept_total > 0 else 0.0
        dept_stats.append(
            {
                "department": dept.name,
                "total": dept_total,
                "present": dept_present,
                "rate": dept_rate,
            }
        )

    # Recent attendance activity
    recent_rows = (
        db.query(Attendance)
        .order_by(Attendance.created_at.desc())
        .limit(8)
        .all()
    )
    recent_activity = [
        {
            "id": str(row.id),
            "employeeId": row.employee.employee_code if row.employee else "-",
            "employeeName": row.employee.full_name if row.employee else "Unknown",
            "department": (
                row.employee.department.name
                if row.employee and row.employee.department
                else "-"
            ),
            "method": row.method.value,
            "status": row.status.value,
            "timestamp": (
                row.check_in_time.strftime("%H:%M:%S WIB")
                if row.check_in_time
                else row.created_at.strftime("%H:%M:%S WIB")
            ),
        }
        for row in recent_rows
    ]

    return {
        "kpi": {
            "totalEmployees": total_employees,
            "presentToday": present_count,
            "lateArrivals": late_count,
            "absentEmployees": absent_count,
            "attendanceRate": attendance_rate,
        },
        "trends": [],
        "departments": dept_stats,
        "recentActivity": recent_activity,
    }
