from datetime import date
from pydantic import BaseModel, EmailStr
from app.models.entities import EmployeeStatus


class DepartmentOut(BaseModel):
    id: int
    name: str
    code: str

    model_config = {"from_attributes": True}


class EmployeeCreate(BaseModel):
    employee_code: str
    full_name: str
    email: EmailStr
    department_name: str
    position: str
    join_date: date
    status: EmployeeStatus = EmployeeStatus.ACTIVE
    biometric_consent: bool = False


class EmployeeUpdate(BaseModel):
    full_name: str | None = None
    email: EmailStr | None = None
    department_name: str | None = None
    position: str | None = None
    join_date: date | None = None
    status: EmployeeStatus | None = None
    biometric_consent: bool | None = None


class EmployeeOut(BaseModel):
    id: int
    employee_code: str
    full_name: str
    email: EmailStr
    department_id: int | None
    department_name: str | None = None
    position: str
    join_date: date
    status: EmployeeStatus
    avatar_url: str | None = None
    biometric_consent: bool
    

    model_config = {"from_attributes": True}


class EmployeeListResponse(BaseModel):
    items: list[EmployeeOut]
    total: int
    page: int
    page_size: int
    
