import os
import uuid
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import asc, desc, or_
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.config import get_settings
from app.core.database import get_db
from app.models.entities import (
    AuditLog,
    Department,
    Employee,
    EmployeeStatus,
    User,
    UserRole,
)
from app.schemas.employee import (
    EmployeeCreate,
    EmployeeListResponse,
    EmployeeOut,
    EmployeeUpdate,
)

router = APIRouter(prefix="/employees", tags=["Employees"])
settings = get_settings()


def _get_or_create_department(db: Session, name: str) -> Department:
    clean_name = name.strip()
    dept = db.query(Department).filter(Department.name.ilike(clean_name)).first()
    if dept:
        return dept
    code = "".join(ch for ch in clean_name.upper() if ch.isalnum())[:8] or "DEPT"
    dept = Department(name=clean_name, code=f"{code}-{uuid.uuid4().hex[:3].upper()}")
    db.add(dept)
    db.flush()
    return dept


def _to_employee_out(emp: Employee) -> EmployeeOut:
    return EmployeeOut(
        id=emp.id,
        employee_code=emp.employee_code,
        full_name=emp.full_name,
        email=emp.email,
        department_id=emp.department_id,
        department_name=emp.department.name if emp.department else None,
        position=emp.position,
        join_date=emp.join_date,
        status=emp.status,
        avatar_url=emp.avatar_url,
        biometric_consent=emp.biometric_consent,
    )


@router.get("", response_model=EmployeeListResponse)
def list_employees(
    search: str | None = Query(default=None),
    department: str | None = Query(default=None),
    status_filter: EmployeeStatus | None = Query(default=None, alias="status"),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.HR_MANAGER)),
):
    query = db.query(Employee)

    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Employee.full_name.ilike(term),
                Employee.employee_code.ilike(term),
                Employee.email.ilike(term),
                Employee.position.ilike(term),
            )
        )

    if department:
        query = query.join(Department).filter(Department.name.ilike(department.strip()))

    if status_filter:
        query = query.filter(Employee.status == status_filter)

    sort_col = getattr(Employee, sort_by, Employee.created_at)
    query = query.order_by(asc(sort_col) if sort_dir == "asc" else desc(sort_col))

    total = query.count()
    items = query.offset((page - 1) * page_size).limit(page_size).all()

    return EmployeeListResponse(
        items=[_to_employee_out(e) for e in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=EmployeeOut, status_code=status.HTTP_201_CREATED)
def create_employee(
    payload: EmployeeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.HR_MANAGER)),
):
    if db.query(Employee).filter(Employee.employee_code == payload.employee_code).first():
        raise HTTPException(status_code=400, detail="Employee ID already exists.")
    if db.query(Employee).filter(Employee.email == payload.email.lower()).first():
        raise HTTPException(status_code=400, detail="Employee email already exists.")

    dept = _get_or_create_department(db, payload.department_name)
    emp = Employee(
        employee_code=payload.employee_code.strip(),
        full_name=payload.full_name.strip(),
        email=payload.email.lower(),
        department_id=dept.id,
        position=payload.position.strip(),
        join_date=payload.join_date,
        status=payload.status,
        biometric_consent=payload.biometric_consent,
    )
    db.add(emp)
    db.flush()
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="EMPLOYEE_CREATED",
            resource="employees",
            detail=f"Created {emp.employee_code} ({emp.full_name})",
        )
    )
    db.commit()
    db.refresh(emp)
    return _to_employee_out(emp)


@router.put("/{employee_id}", response_model=EmployeeOut)
def update_employee(
    employee_id: int,
    payload: EmployeeUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.HR_MANAGER)),
):
    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found.")

    if payload.full_name is not None:
        emp.full_name = payload.full_name.strip()
    if payload.email is not None:
        emp.email = payload.email.lower()
    if payload.department_name is not None:
        dept = _get_or_create_department(db, payload.department_name)
        emp.department_id = dept.id
    if payload.position is not None:
        emp.position = payload.position.strip()
    if payload.join_date is not None:
        emp.join_date = payload.join_date
    if payload.status is not None:
        emp.status = payload.status
    if payload.biometric_consent is not None:
        emp.biometric_consent = payload.biometric_consent

    db.add(
        AuditLog(
            user_id=current_user.id,
            action="EMPLOYEE_UPDATED",
            resource="employees",
            detail=f"Updated {emp.employee_code}",
        )
    )
    db.commit()
    db.refresh(emp)
    return _to_employee_out(emp)


@router.delete("/{employee_id}", status_code=status.HTTP_204_NO_CONTENT)
def deactivate_or_delete_employee(
    employee_id: int,
    permanent: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.HR_MANAGER)),
):
    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found.")

    if permanent:
        code = emp.employee_code
        db.delete(emp)
        db.add(
            AuditLog(
                user_id=current_user.id,
                action="EMPLOYEE_DELETED",
                resource="employees",
                detail=f"Permanently deleted {code}",
            )
        )
    else:
        emp.status = EmployeeStatus.INACTIVE
        db.add(
            AuditLog(
                user_id=current_user.id,
                action="EMPLOYEE_DEACTIVATED",
                resource="employees",
                detail=f"Deactivated {emp.employee_code}",
            )
        )
    db.commit()


@router.post("/{employee_id}/avatar", response_model=EmployeeOut)
async def upload_employee_avatar(
    employee_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.HR_MANAGER)),
):
    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found.")

    if file.content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(status_code=400, detail="Only JPEG, PNG, or WebP images are allowed.")

    avatars_dir = os.path.join(settings.UPLOAD_DIR, "avatars")
    os.makedirs(avatars_dir, exist_ok=True)
    ext = os.path.splitext(file.filename or "avatar.jpg")[1] or ".jpg"
    filename = f"{emp.employee_code}_{uuid.uuid4().hex[:8]}{ext}"
    filepath = os.path.join(avatars_dir, filename)

    content = await file.read()
    with open(filepath, "wb") as f:
        f.write(content)

    emp.avatar_url = f"/uploads/avatars/{filename}"
    db.commit()
    db.refresh(emp)
    return _to_employee_out(emp)
