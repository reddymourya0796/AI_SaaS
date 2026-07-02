from datetime import datetime, timedelta, timezone

from jose import jwt, JWTError
from fastapi import HTTPException, status

from core.config import settings


def create_token(data: dict, expires_delta: timedelta) -> str:
    payload = data.copy()
    expire = datetime.now(timezone.utc) + expires_delta
    payload.update({"exp": expire})
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_otp_token(email: str, purpose: str, extra_data: dict | None = None) -> str:
    data = {
        "email": email,
        "purpose": purpose,
        "token_type": "otp"
    }

    if extra_data:
        data.update(extra_data)

    return create_token(
        data=data,
        expires_delta=timedelta(minutes=settings.OTP_TOKEN_EXPIRE_MINUTES)
    )


def create_access_token(user_id: int, email: str, account_type: str) -> str:
    return create_token(
        data={
            "user_id": user_id,
            "email": email,
            "account_type": account_type,
            "token_type": "access"
        },
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )


def create_refresh_token(user_id: int) -> str:
    return create_token(
        data={
            "user_id": user_id,
            "token_type": "refresh"
        },
        expires_delta=timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    )


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token"
        )