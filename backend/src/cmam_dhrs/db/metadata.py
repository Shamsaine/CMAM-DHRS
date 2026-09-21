"""Import future domain ORM models here so Alembic can discover their tables."""

from cmam_dhrs.db.base import Base

target_metadata = Base.metadata
