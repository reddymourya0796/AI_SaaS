import random
import smtplib
from datetime import datetime
from email.mime.text import MIMEText

from fastapi import APIRouter, Depends, HTTPException, Response, Request, status
from sqlalchemy.orm import Session

from core.database import get_db
from core.config import settings
from core.security import (
    hash_password,
    verify_password,
    validate_password_policy,
    validate_personal_email,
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


router = APIRouter(prefix="/auth", tags=["Authentication"])

OTP_PURPOSE_REGISTRATION = "registration"
OTP_PURPOSE_FORGOT_PASSWORD = "forgot_password"
OTP_PURPOSE_RESET_PASSWORD = "reset_password"


def generate_otp() -> str:
    return str(random.randint(100000, 999999))


def send_otp_email(email: str, otp: str):
    sender_email = "reddymourya0796@gmail.com"
    app_password = "toiz nvnr jqyh cwif"

    msg = MIMEText(f"Your OTP is: {otp}")
    msg["Subject"] = "OTP Verification"
    msg["From"] = sender_email
    msg["To"] = email

    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.starttls()
        server.login(sender_email, app_password)
        server.send_message(msg)


def set_cookie(response: Response, key: str, value: str, max_age: int):
    response.set_cookie(
        key=key,
        value=value,
        httponly=True,
        secure=False,
        samesite="lax",
        max_age=max_age,
        path="/"
    )


def clear_cookie(response: Response, key: str):
    response.delete_cookie(key=key, path="/", samesite="lax")


def get_otp_payload_from_cookie(request: Request):
    token = request.cookies.get("otp_token")

    if not token:
        raise HTTPException(status_code=401, detail="OTP token missing")

    payload = decode_token(token)

    if payload.get("token_type") != "otp":
        raise HTTPException(status_code=401, detail="Invalid OTP token")

    return payload


def validate_otp_from_token(payload: dict, otp: str):
    if payload.get("otp") != otp:
        raise HTTPException(status_code=400, detail="Invalid OTP")


@router.post("/register", response_model=MessageResponse)
def register_user(request_data: RegisterRequest, response: Response, db: Session = Depends(get_db)):
    account_type = request_data.account_type.lower()

    if account_type not in ["individual", "organization"]:
        raise HTTPException(status_code=400, detail="Account type must be Individual or Organization")

    if request_data.password != request_data.confirm_password:
        raise HTTPException(status_code=400, detail="Password and Confirm Password do not match")

    validate_password_policy(request_data.password)

    if account_type == "individual":
        validate_personal_email(request_data.email)

    if account_type == "organization":
        if not request_data.organization_name:
            raise HTTPException(status_code=400, detail="Organization name is mandatory for organization account")
        validate_business_email(request_data.email)

    existing_user = db.query(User).filter(User.email == request_data.email).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")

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

    extra_data = {"account_type": account_type, "otp": otp}
    if account_type == "organization":
        extra_data["organization_name"] = request_data.organization_name

    otp_token = create_otp_token(
        email=request_data.email,
        purpose=OTP_PURPOSE_REGISTRATION,
        extra_data=extra_data
    )

    set_cookie(response, "otp_token", otp_token, settings.OTP_TOKEN_EXPIRE_MINUTES * 60)
    send_otp_email(request_data.email, otp)

    return {"message": "Registration successful. OTP sent to email."}


@router.post("/verify-otp", response_model=MessageResponse)
def verify_registration_otp(
    request_data: VerifyOtpRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    payload = get_otp_payload_from_cookie(request)

    if payload.get("purpose") != OTP_PURPOSE_REGISTRATION:
        raise HTTPException(status_code=400, detail="Invalid OTP purpose")

    validate_otp_from_token(payload, request_data.otp)

    email = payload.get("email")
    user = db.query(User).filter(User.email == email).first()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    user.is_active = True

    if user.account_type == "organization":
        tenant = Tenant(
            organization_name=payload.get("organization_name"),
            admin_email=user.email,
            is_active=True
        )
        db.add(tenant)

    db.commit()
    clear_cookie(response, "otp_token")

    return {"message": "OTP verified successfully. Account activated."}


@router.post("/resend-otp", response_model=MessageResponse)
def resend_otp(request: Request, response: Response, db: Session = Depends(get_db)):
    payload = get_otp_payload_from_cookie(request)

    otp = generate_otp()
    extra_data = {"otp": otp}

    if payload.get("organization_name"):
        extra_data["organization_name"] = payload.get("organization_name")

    if payload.get("account_type"):
        extra_data["account_type"] = payload.get("account_type")

    otp_token = create_otp_token(
        email=payload.get("email"),
        purpose=payload.get("purpose"),
        extra_data=extra_data
    )

    set_cookie(response, "otp_token", otp_token, settings.OTP_TOKEN_EXPIRE_MINUTES * 60)
    send_otp_email(payload.get("email"), otp)

    return {"message": "OTP resent successfully."}


@router.post("/login", response_model=MessageResponse)
def login(request_data: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == request_data.email).first()

    if not user or not verify_password(request_data.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is not active. Please verify OTP.")

    access_token = create_access_token(
        user_id=user.id,
        email=user.email,
        account_type=user.account_type
    )

    refresh_token = create_refresh_token(user_id=user.id)

    otp_token = create_otp_token(
        email=user.email,
        purpose="login",
        extra_data={"otp": generate_otp()}
    )

    set_cookie(response, "access_token", access_token, settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60)
    set_cookie(response, "refresh_token", refresh_token, settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60)
    set_cookie(response, "otp_token", otp_token, settings.OTP_TOKEN_EXPIRE_MINUTES * 60)

    return {"message": "Login successful."}


@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(request_data: ForgotPasswordRequest, response: Response, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == request_data.email).first()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    otp = generate_otp()

    otp_token = create_otp_token(
        email=request_data.email,
        purpose=OTP_PURPOSE_FORGOT_PASSWORD,
        extra_data={"otp": otp}
    )

    set_cookie(response, "otp_token", otp_token, settings.OTP_TOKEN_EXPIRE_MINUTES * 60)
    send_otp_email(request_data.email, otp)

    return {"message": "Forgot password OTP sent to email."}


@router.post("/verify-forgot-otp", response_model=MessageResponse)
def verify_forgot_password_otp(
    request_data: VerifyOtpRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    payload = get_otp_payload_from_cookie(request)

    if payload.get("purpose") != OTP_PURPOSE_FORGOT_PASSWORD:
        raise HTTPException(status_code=400, detail="Invalid OTP purpose")

    validate_otp_from_token(payload, request_data.otp)

    reset_token = create_otp_token(
        email=payload.get("email"),
        purpose=OTP_PURPOSE_RESET_PASSWORD
    )

    set_cookie(response, "otp_token", reset_token, settings.OTP_TOKEN_EXPIRE_MINUTES * 60)

    return {"message": "OTP verified. You can reset password now."}


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(
    request_data: ResetPasswordRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    payload = get_otp_payload_from_cookie(request)

    if payload.get("purpose") != OTP_PURPOSE_RESET_PASSWORD:
        raise HTTPException(status_code=400, detail="Password reset is not allowed")

    if request_data.new_password != request_data.confirm_password:
        raise HTTPException(status_code=400, detail="Password and Confirm Password do not match")

    validate_password_policy(request_data.new_password)

    user = db.query(User).filter(User.email == payload.get("email")).first()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    user.password_hash = hash_password(request_data.new_password)
    db.commit()

    clear_cookie(response, "otp_token")

    return {"message": "Password reset successful."}


@router.post("/refresh-token", response_model=MessageResponse)
def refresh_access_token(request: Request, response: Response, db: Session = Depends(get_db)):
    refresh_token = request.cookies.get("refresh_token")

    if not refresh_token:
        raise HTTPException(status_code=401, detail="Refresh token missing")

    payload = decode_token(refresh_token)

    if payload.get("token_type") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    user = db.query(User).filter(User.id == payload.get("user_id")).first()

    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User invalid or inactive")

    access_token = create_access_token(
        user_id=user.id,
        email=user.email,
        account_type=user.account_type
    )

    set_cookie(response, "access_token", access_token, settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60)

    return {"message": "Access token refreshed successfully."}


@router.post("/logout", response_model=MessageResponse)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    clear_cookie(response, "access_token")
    clear_cookie(response, "refresh_token")
    clear_cookie(response, "otp_token")
    clear_cookie(response, "csrftoken")

    return {"message": "Logout successful."}