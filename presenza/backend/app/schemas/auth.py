from pydantic import BaseModel, EmailStr
from app.models.entities import UserRole


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class SetupAdminRequest(BaseModel):
    email: EmailStr
    password: str
    full_name: str


class UserOut(BaseModel):
    id: int
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
