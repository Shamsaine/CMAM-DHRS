from datetime import date, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from cmam_dhrs.modules.patients.normalization import (
    identity_lock_keys,
    normalize_name,
    normalize_phone,
)
from cmam_dhrs.modules.patients.schemas import (
    CaregiverCreate,
    CaregiverPatch,
    PatientCreate,
    PatientPatch,
)
from cmam_dhrs.shared.datetime import utc_now


@pytest.mark.parametrize(
    ("display", "normalized"),
    [
        ("  Amina  Bello  ", "amina bello"),
        ("\uff21\uff2d\uff29\uff2e\uff21", "amina"),
        ("Stra\u00dfe", "strasse"),
        ("\u00c9ka O'Neil-\u014c\u1e63un", "\u00e9ka o'neil-\u014d\u1e63un"),
        ("\u674e \u660e", "\u674e \u660e"),
        ("Mary-Jane", "mary-jane"),
        ("O'Neil", "o'neil"),
        ("Jean\u00a0  Luc", "jean luc"),
    ],
)
def test_names_preserved_and_normalized_separately(display, normalized):
    body = PatientCreate(first_name=display, last_name="Family", registration_location_id=uuid4())
    assert body.first_name == display.strip()
    assert normalize_name(body.first_name) == normalized
    assert normalize_name(normalized) == normalized
    assert "normalized" not in body.model_dump_json()


@pytest.mark.parametrize(
    "field",
    [
        "id",
        "registration_location_id",
        "registered_by_user_id",
        "created_at",
        "updated_at",
        "first_name_normalized",
        "sex_reference_value_id",
        "primary_caregiver",
        "sfp_registration_number",
        "patient_number",
        "current_age",
        "age_months",
        "age_years",
        "community_id",
        "residence_location_id",
        "place_of_origin",
        "address",
        "muac",
        "weight",
        "height",
        "wfh",
        "oedema",
        "admission_date",
        "ration",
        "treatment",
        "client_operation_id",
    ],
)
def test_patient_patch_rejects_identity_provenance_and_deferred_fields(field):
    with pytest.raises(ValidationError):
        PatientPatch(**{field: "forbidden"})


@pytest.mark.parametrize(
    "body",
    [
        {"first_name": ""},
        {"last_name": "   "},
        {"first_name": None},
        {"last_name": None},
        {"first_name": "Line\nBreak"},
        {"last_name": "Null\x00Byte"},
        {"middle_name": ""},
        {"first_name": "a" * 101},
    ],
)
def test_patient_name_validation(body):
    with pytest.raises(ValidationError):
        PatientPatch(**body)


@pytest.mark.parametrize("value", [None, "2000-02-29", "2020-01-01"])
def test_dob_optional_exact_date(value):
    body = PatientCreate(
        first_name="Given",
        last_name="Family",
        registration_location_id=uuid4(),
        date_of_birth=value,
    )
    assert body.date_of_birth == (date.fromisoformat(value) if value else None)


@pytest.mark.parametrize(
    "value",
    [
        "2023-02-29",
        "2020-01-01T00:00:00Z",
        "2020-01-01T23:00:00-12:00",
        1577836800,
        datetime(2020, 1, 1),
    ],
)
def test_no_implicit_date_or_timezone_conversion(value):
    with pytest.raises(ValidationError):
        PatientPatch(date_of_birth=value)


def test_future_dob_rejected_and_null_never_fabricated():
    with pytest.raises(ValidationError):
        PatientPatch(date_of_birth=utc_now().date() + timedelta(days=1))
    assert (
        PatientCreate(
            first_name="Given", last_name="Family", registration_location_id=uuid4()
        ).date_of_birth
        is None
    )


@pytest.mark.parametrize(
    ("phone", "expected"),
    [
        (None, None),
        ("+234 801 234 5678", "+2348012345678"),
        ("+44 (20) 1234-5678", "+442012345678"),
        ("0801.234.5678", "08012345678"),
        ("+1 202-555-0100", "+12025550100"),
    ],
)
def test_optional_international_phone_without_country_assumption(phone, expected):
    body = CaregiverCreate(first_name="Given", last_name="Family", phone_number=phone)
    assert normalize_phone(body.phone_number) == expected
    assert body.phone_number == phone


@pytest.mark.parametrize("phone", ["", "letters", "+", "++123", "123+456", "12\n345"])
def test_invalid_phone(phone):
    with pytest.raises(ValidationError):
        CaregiverCreate(first_name="Given", last_name="Family", phone_number=phone)


def test_caregiver_optional_fields_can_clear_but_names_cannot():
    assert CaregiverPatch(phone_number=None, middle_name=None).model_dump(exclude_unset=True) == {
        "phone_number": None,
        "middle_name": None,
    }
    with pytest.raises(ValidationError):
        CaregiverPatch(first_name=None)


def test_lock_buckets_overlap_for_every_supported_partial_name_match():
    first = identity_lock_keys(("Amina", "Bello"))
    assert first == identity_lock_keys((" AMINA ", "bello"))
    assert set(first) & set(identity_lock_keys(("Amina", "Other")))
    assert set(first) & set(identity_lock_keys(("Other", "Bello")))
    assert identity_lock_keys(("Amina", "Bello"), ("Other", "Family")) == identity_lock_keys(
        ("Other", "Family"), ("Amina", "Bello")
    )
