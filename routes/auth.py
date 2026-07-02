import random
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response, Request, status
from sqlalchemy.orm import Session

from core.database import get_db
from core.config import settings
from core.security import (
    hash_password,
    verify_password,
    validate_password_policy,
    validate_business_email
)
from core.jwt_handler import (
    create_otp_token,
    create_access_token,
    create_refresh_token,
    decode_token
)

from schemas.auth_schema import (
    RegisterRequest,
    VerifyOtpRequest,
    LoginRequest,
    ForgotPasswordRequest,
    ResetPasswordRequest,
    MessageResponse
)

from models.user import User
from models.tenant import Tenant
from models.otp_verification import OTPVerification
from models.refresh_token import RefreshToken


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)


OTP_PURPOSE_REGISTRATION = "registration"
OTP_PURPOSE_FORGOT_PASSWORD = "forgot_password"
OTP_PURPOSE_RESET_PASSWORD = "reset_password"

MAX_OTP_RETRIES = 3


def generate_otp() -> str:
    return str(random.randint(100000, 999999))


def send_otp_email(email: str, otp: str):
    # Temporary development email service.
    # Later replace this with real SMTP/email provider.
    print(f"OTP for {email}: {otp}")


def set_cookie(response: Response, key: str, value: str, max_age: int):
    response.set_cookie(
        key=key,
        value=value,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        max_age=max_age,
        path="/"
    )


def clear_cookie(response: Response, key: str):
    response.delete_cookie(
        key=key,
        path="/"
    )


def get_otp_payload_from_cookie(request: Request):
    token = request.cookies.get("otp_token")

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="OTP token missing"
        )

    payload = decode_token(token)

    if payload.get("token_type") != "otp":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid OTP token"
        )

    return payload


def get_latest_otp(db: Session, email: str, purpose: str):
    return (
        db.query(OTPVerification)
        .filter(
            OTPVerification.email == email,
            OTPVerification.purpose == purpose,
            OTPVerification.verified == False
        )
        .order_by(OTPVerification.created_at.desc())
        .first()
    )


def validate_otp(db: Session, email: str, purpose: str, otp: str):
    otp_record = get_latest_otp(db, email, purpose)

    if not otp_record:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP not found"
        )

    if otp_record.expires_at < datetime.utcnow():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP expired"
        )

    if otp_record.retry_count >= MAX_OTP_RETRIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maximum OTP retry limit reached"
        )

    if otp_record.otp != otp:
        otp_record.retry_count += 1
        db.commit()

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OTP"
        )

    otp_record.verified = True
    db.commit()

    return True


@router.post("/register", response_model=MessageResponse)
def register_user(
    request_data: RegisterRequest,
    response: Response,
    db: Session = Depends(get_db)
):
    account_type = request_data.account_type.lower()

    if account_type not in ["individual", "organization"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account type must be Individual or Organization"
        )

    if request_data.password != request_data.confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password and Confirm Password do not match"
        )

    validate_password_policy(request_data.password)

    if account_type == "organization":
        if not request_data.organization_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Organization name is mandatory for organization account"
            )

        validate_business_email(request_data.email)

    existing_user = db.query(User).filter(User.email == request_data.email).first()

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )

    user = User(
        full_name=request_data.full_name,
        email=request_data.email,
        password_hash=hash_password(request_data.password),
        account_type=account_type,
        is_active=False
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    otp = generate_otp()

    otp_record = OTPVerification(
        email=request_data.email,
        otp=otp,
        purpose=OTP_PURPOSE_REGISTRATION,
        expires_at=datetime.utcnow() + timedelta(minutes=settings.OTP_TOKEN_EXPIRE_MINUTES),
        verified=False,
        retry_count=0
    )

    db.add(otp_record)
    db.commit()

    extra_data = {
        "account_type": account_type
    }

    if account_type == "organization":
        extra_data["organization_name"] = request_data.organization_name

    otp_token = create_otp_token(
        email=request_data.email,
        purpose=OTP_PURPOSE_REGISTRATION,
        extra_data=extra_data
    )

    set_cookie(
        response=response,
        key="otp_token",
        value=otp_token,
        max_age=settings.OTP_TOKEN_EXPIRE_MINUTES * 60
    )

    send_otp_email(request_data.email, otp)

    return {
        "message": "Registration successful. OTP sent to email."
    }


@router.post("/verify-otp", response_model=MessageResponse)
def verify_registration_otp(
    request_data: VerifyOtpRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    payload = get_otp_payload_from_cookie(request)

    if payload.get("purpose") != OTP_PURPOSE_REGISTRATION:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OTP purpose"
        )

    email = payload.get("email")

    validate_otp(
        db=db,
        email=email,
        purpose=OTP_PURPOSE_REGISTRATION,
        otp=request_data.otp
    )

    user = db.query(User).filter(User.email == email).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )

    user.is_active = True

    if user.account_type == "organization":
        organization_name = payload.get("organization_name")

        if not organization_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Organization name missing in token"
            )

        tenant = Tenant(
            organization_name=organization_name,
            owner_user_id=user.id,
            status="active"
        )

        db.add(tenant)

    db.commit()

    clear_cookie(response, "otp_token")

    return {
        "message": "OTP verified successfully. Account activated."
    }


@router.post("/resend-otp", response_model=MessageResponse)
def resend_otp(
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    payload = get_otp_payload_from_cookie(request)

    email = payload.get("email")
    purpose = payload.get("purpose")

    otp = generate_otp()

    old_otps = (
        db.query(OTPVerification)
        .filter(
            OTPVerification.email == email,
            OTPVerification.purpose == purpose,
            OTPVerification.verified == False
        )
        .all()
    )

    for old_otp in old_otps:
        old_otp.verified = True

    otp_record = OTPVerification(
        email=email,
        otp=otp,
        purpose=purpose,
        expires_at=datetime.utcnow() + timedelta(minutes=settings.OTP_TOKEN_EXPIRE_MINUTES),
        verified=False,
        retry_count=0
    )

    db.add(otp_record)
    db.commit()

    extra_data = {}

    if payload.get("organization_name"):
        extra_data["organization_name"] = payload.get("organization_name")

    if payload.get("account_type"):
        extra_data["account_type"] = payload.get("account_type")

    otp_token = create_otp_token(
        email=email,
        purpose=purpose,
        extra_data=extra_data
    )

    set_cookie(
        response=response,
        key="otp_token",
        value=otp_token,
        max_age=settings.OTP_TOKEN_EXPIRE_MINUTES * 60
    )

    send_otp_email(email, otp)

    return {
        "message": "OTP resent successfully."
    }


@router.post("/login", response_model=MessageResponse)
def login(
    request_data: LoginRequest,
    response: Response,
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.email == request_data.email).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )

    if not verify_password(request_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is not active. Please verify OTP."
        )

    access_token = create_access_token(
        user_id=user.id,
        email=user.email,
        account_type=user.account_type
    )

    refresh_token = create_refresh_token(user_id=user.id)

    refresh_record = RefreshToken(
        user_id=user.id,
        token=refresh_token,
        expires_at=datetime.utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        is_revoked=False
    )

    db.add(refresh_record)
    db.commit()

    set_cookie(
        response=response,
        key="access_token",
        value=access_token,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    )

    set_cookie(
        response=response,
        key="refresh_token",
        value=refresh_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60
    )

    return {
        "message": "Login successful."
    }


@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(
    request_data: ForgotPasswordRequest,
    response: Response,
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.email == request_data.email).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )

    otp = generate_otp()

    otp_record = OTPVerification(
        email=request_data.email,
        otp=otp,
        purpose=OTP_PURPOSE_FORGOT_PASSWORD,
        expires_at=datetime.utcnow() + timedelta(minutes=settings.OTP_TOKEN_EXPIRE_MINUTES),
        verified=False,
        retry_count=0
    )

    db.add(otp_record)
    db.commit()

    otp_token = create_otp_token(
        email=request_data.email,
        purpose=OTP_PURPOSE_FORGOT_PASSWORD
    )

    set_cookie(
        response=response,
        key="otp_token",
        value=otp_token,
        max_age=settings.OTP_TOKEN_EXPIRE_MINUTES * 60
    )

    send_otp_email(request_data.email, otp)

    return {
        "message": "Forgot password OTP sent to email."
    }


@router.post("/verify-forgot-otp", response_model=MessageResponse)
def verify_forgot_password_otp(
    request_data: VerifyOtpRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    payload = get_otp_payload_from_cookie(request)

    if payload.get("purpose") != OTP_PURPOSE_FORGOT_PASSWORD:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OTP purpose"
        )

    email = payload.get("email")

    validate_otp(
        db=db,
        email=email,
        purpose=OTP_PURPOSE_FORGOT_PASSWORD,
        otp=request_data.otp
    )

    reset_token = create_otp_token(
        email=email,
        purpose=OTP_PURPOSE_RESET_PASSWORD
    )

    set_cookie(
        response=response,
        key="otp_token",
        value=reset_token,
        max_age=settings.OTP_TOKEN_EXPIRE_MINUTES * 60
    )

    return {
        "message": "OTP verified. You can reset password now."
    }


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(
    request_data: ResetPasswordRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    payload = get_otp_payload_from_cookie(request)

    if payload.get("purpose") != OTP_PURPOSE_RESET_PASSWORD:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password reset is not allowed"
        )

    if request_data.new_password != request_data.confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password and Confirm Password do not match"
        )

    validate_password_policy(request_data.new_password)

    email = payload.get("email")

    user = db.query(User).filter(User.email == email).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )

    user.password_hash = hash_password(request_data.new_password)
    db.commit()

    clear_cookie(response, "otp_token")

    return {
        "message": "Password reset successful."
    }


@router.post("/refresh-token", response_model=MessageResponse)
def refresh_access_token(
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    refresh_token = request.cookies.get("refresh_token")

    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing"
        )

    payload = decode_token(refresh_token)

    if payload.get("token_type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token"
        )

    token_record = (
        db.query(RefreshToken)
        .filter(
            RefreshToken.token == refresh_token,
            RefreshToken.is_revoked == False
        )
        .first()
    )

    if not token_record:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token invalid or revoked"
        )

    if token_record.expires_at < datetime.utcnow():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expired"
        )

    user = db.query(User).filter(User.id == payload.get("user_id")).first()

    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User invalid or inactive"
        )

    access_token = create_access_token(
        user_id=user.id,
        email=user.email,
        account_type=user.account_type
    )

    set_cookie(
        response=response,
        key="access_token",
        value=access_token,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    )

    return {
        "message": "Access token refreshed successfully."
    }


@router.post("/logout", response_model=MessageResponse)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    refresh_token = request.cookies.get("refresh_token")

    if refresh_token:
        token_record = (
            db.query(RefreshToken)
            .filter(RefreshToken.token == refresh_token)
            .first()
        )

        if token_record:
            token_record.is_revoked = True
            db.commit()

    clear_cookie(response, "access_token")
    clear_cookie(response, "refresh_token")

    return {
        "message": "Logout successful."
    }