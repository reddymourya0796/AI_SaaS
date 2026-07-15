from sqlalchemy import Column, Integer, String, Boolean, DateTime
from sqlalchemy.sql import func

from core.database import Base


class OTPVerification(Base):
    __tablename__ = "otp_verifications"

    id = Column(Integer, primary_key=True, index=True)

    email = Column(
        String(255),
        nullable=False,
        index=True
    )

    otp = Column(
        String(255),
        nullable=False
    )
    # otp_hash = Column(String(255), nullable=False)

    purpose = Column(
        String(50),
        nullable=False
    )

    expires_at = Column(
        DateTime(timezone=True),
        nullable=False
    )

    verified = Column(
        Boolean,
        default=False
    )

    retry_count = Column(
        Integer,
        default=0
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )