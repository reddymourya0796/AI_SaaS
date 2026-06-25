from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool
from alembic import context

from core.database import DATABASE_URL, Base

# Import all models
from models.user import User
from models.tenant import Tenant
from models.otp_verification import OTPVerification
from models.refresh_token import RefreshToken

config = context.config

# Set DB URL from application config
config.set_main_option("sqlalchemy.url", DATABASE_URL)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata