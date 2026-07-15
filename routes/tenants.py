from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from core.database import SessionLocal
from models.tenant import Tenant
from schemas.tenant_schema import TenantCreate, TenantUpdate, TenantResponse


router = APIRouter(prefix="/tenants", tags=["Tenants"])


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@router.post("/", response_model=TenantResponse)
def create_tenant(request: TenantCreate, db: Session = Depends(get_db)):
    existing_tenant = db.query(Tenant).filter(Tenant.admin_email == request.admin_email).first()

    if existing_tenant:
        raise HTTPException(status_code=400, detail="Tenant email already exists")

    tenant = Tenant(
        organization_name=request.organization_name,
        admin_email=request.admin_email,
        is_active=True
    )

    db.add(tenant)
    db.commit()
    db.refresh(tenant)

    return tenant


@router.get("/", response_model=list[TenantResponse])
def get_all_tenants(db: Session = Depends(get_db)):
    return db.query(Tenant).all()


@router.get("/{tenant_id}", response_model=TenantResponse)
def get_tenant_by_id(tenant_id: int, db: Session = Depends(get_db)):
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()

    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    return tenant


@router.put("/{tenant_id}", response_model=TenantResponse)
def update_tenant(
    tenant_id: int,
    request: TenantUpdate,
    db: Session = Depends(get_db)
):
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()

    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    if request.organization_name is not None:
        tenant.organization_name = request.organization_name

    if request.admin_email is not None:
        tenant.admin_email = request.admin_email

    if request.is_active is not None:
        tenant.is_active = request.is_active

    db.commit()
    db.refresh(tenant)

    return tenant


@router.delete("/{tenant_id}")
def delete_tenant(tenant_id: int, db: Session = Depends(get_db)):
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()

    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    db.delete(tenant)
    db.commit()

    return {
        "status": "success",
        "message": "Tenant deleted successfully"
    }