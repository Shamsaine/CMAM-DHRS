"""Import future domain ORM models here so Alembic can discover their tables."""

from cmam_dhrs.db.base import Base
from cmam_dhrs.modules.access import models as access_models  # noqa: F401
from cmam_dhrs.modules.auth import models as auth_models  # noqa: F401
from cmam_dhrs.modules.locations import models as location_models  # noqa: F401
from cmam_dhrs.modules.staff import models as staff_models  # noqa: F401

target_metadata = Base.metadata
