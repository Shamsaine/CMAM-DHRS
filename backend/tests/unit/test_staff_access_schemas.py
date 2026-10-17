import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from cmam_dhrs.core.exceptions import ApplicationError
from cmam_dhrs.modules.access.schemas import RoleCreate, RolePatch
from cmam_dhrs.modules.staff.schemas import StaffCreate, StaffPatch


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, Path("scripts") / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", ["O'Connor", "Anne-Marie", "Ọlá", "李 明", "Abdul Rahman"])
def test_inclusive_staff_names(name):
    body = StaffCreate(email="  PERSON@EXAMPLE.COM ", first_name=name, last_name=name)
    assert body.first_name == name and body.email == "person@example.com"
    assert body.middle_name is None


@pytest.mark.parametrize(
    "field,value",
    [
        ("email", "other@example.com"),
        ("role", "system_administrator"),
        ("status", "active"),
        ("password_hash", "secret"),
        ("user_account_id", "id"),
        ("first_name", None),
        ("last_name", "  "),
        ("phone_number", "x" * 41),
        ("staff_identifier", "x" * 101),
        ("job_title", "x" * 201),
        ("first_name", "bad\nname"),
    ],
)
def test_profile_patch_rejects_identity_and_invalid_values(field, value):
    with pytest.raises(ValidationError):
        StaffPatch(**{field: value})


@pytest.mark.parametrize(
    "body", [{"code": "new_code"}, {"is_system": True}, {"name": None}, {"scope_mode": "facility"}]
)
def test_role_patch_rejects_unsafe_fields(body):
    with pytest.raises(ValidationError):
        RolePatch(**body)


def test_optional_profile_fields_can_be_cleared():
    assert StaffPatch(middle_name=None).model_dump(exclude_unset=True) == {"middle_name": None}
    assert RoleCreate(code="reader", name=" Reader ").name == "Reader"


@pytest.mark.parametrize("environment", ["staging", "production"])
async def test_activation_console_refuses_production_before_connecting(
    environment, settings, monkeypatch
):
    module = load_script("issue_activation_token")
    settings.app_env = environment
    monkeypatch.setattr(module, "get_settings", lambda: settings)
    database = MagicMock()
    monkeypatch.setattr(module, "Database", database)
    with pytest.raises(ApplicationError, match="restricted"):
        await module.issue("person@example.com")
    database.assert_not_called()
