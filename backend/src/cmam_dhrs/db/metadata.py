"""Import future domain ORM models here so Alembic can discover their tables."""

from cmam_dhrs.db.base import Base
from cmam_dhrs.modules.access import models as access_models  # noqa: F401
from cmam_dhrs.modules.audit import models as audit_models  # noqa: F401
from cmam_dhrs.modules.auth import models as auth_models  # noqa: F401
from cmam_dhrs.modules.clinical_rules import models as clinical_rule_models  # noqa: F401
from cmam_dhrs.modules.cmam import models as cmam_models  # noqa: F401
from cmam_dhrs.modules.locations import models as location_models  # noqa: F401
from cmam_dhrs.modules.otp import models as otp_models  # noqa: F401
from cmam_dhrs.modules.patients import models as patient_models  # noqa: F401
from cmam_dhrs.modules.reference_data import models as reference_models  # noqa: F401
from cmam_dhrs.modules.sfp import models as sfp_models  # noqa: F401
from cmam_dhrs.modules.staff import models as staff_models  # noqa: F401

target_metadata = Base.metadata
