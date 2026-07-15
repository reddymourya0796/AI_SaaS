from pydantic import BaseModel, EmailStr
from datetime import datetime
from typing import Optional


class TenantCreate(BaseModel):
    organization_name: str
    admin_email: EmailStr


class TenantUpdate(BaseModel):
    organization_name: Optional[str] = None
    admin_email: Optional[EmailStr] = None
    is_active: Optional[bool] = None


class TenantResponse(BaseModel):
    id: int
    organization_name: str
    admin_email: EmailStr
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True