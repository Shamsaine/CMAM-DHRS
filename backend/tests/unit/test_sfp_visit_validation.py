from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from cmam_dhrs.modules.sfp.models import SfpFollowUpVisit
from cmam_dhrs.modules.sfp.visit_schemas import (
    SfpFollowUpVisitCorrection,
    SfpFollowUpVisitCreate,
)


def test_optional_measurements_and_negative_who_z_score_are_accepted():
    empty = SfpFollowUpVisitCreate(visit_date=date(2025, 1, 1))
    assert empty.weight_kg is None and empty.wfh_value is None
    who = SfpFollowUpVisitCreate(
        visit_date=date(2025, 1, 1),
        wfh_value=Decimal("-2.125"),
        wfh_reference_standard="who_z_score",
    )
    assert who.wfh_value == Decimal("-2.125")
    nchs = SfpFollowUpVisitCreate(
        visit_date=date(2025, 1, 1),
        wfh_value=Decimal("91.500"),
        wfh_reference_standard="nchs_percent_median",
    )
    assert nchs.wfh_reference_standard == "nchs_percent_median"


@pytest.mark.parametrize(
    "body",
    [
        {"weight_kg": "-0.001"},
        {"height_cm": "-0.01"},
        {"muac_mm": -1},
        {"weight_kg": "NaN"},
        {"height_cm": "Infinity"},
        {"wfh_value": "-Infinity", "wfh_reference_standard": "who_z_score"},
        {"wfh_value": "-1", "wfh_reference_standard": "nchs_percent_median"},
        {"wfh_value": "-1"},
        {"wfh_reference_standard": "who_z_score"},
    ],
)
def test_measurement_validation_rejects_invalid_shapes_or_values(body):
    with pytest.raises(ValidationError):
        SfpFollowUpVisitCreate(visit_date=date(2025, 1, 1), **body)


def test_correction_requires_timezone_and_optimistic_version():
    current = datetime(2025, 1, 1, tzinfo=UTC)
    body = SfpFollowUpVisitCorrection(expected_updated_at=current, remarks="Corrected note")
    assert body.expected_updated_at == current
    with pytest.raises(ValidationError):
        SfpFollowUpVisitCorrection(
            expected_updated_at=datetime(2025, 1, 1), remarks="Corrected note"
        )
    with pytest.raises(ValidationError):
        SfpFollowUpVisitCorrection(expected_updated_at=current)
    with pytest.raises(ValidationError):
        SfpFollowUpVisitCorrection(
            expected_updated_at=current,
            wfh_value=None,
        )


def test_database_measurement_columns_preserve_units_and_precision():
    columns = SfpFollowUpVisit.__table__.c
    assert (columns.weight_kg.type.precision, columns.weight_kg.type.scale) == (7, 3)
    assert (columns.height_cm.type.precision, columns.height_cm.type.scale) == (7, 2)
    assert columns.muac_mm.type.python_type is int
    assert (columns.wfh_value.type.precision, columns.wfh_value.type.scale) == (7, 3)
    assert columns.visit_date.type.python_type is date
