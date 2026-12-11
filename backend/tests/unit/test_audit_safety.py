import math
from unittest.mock import MagicMock

import pytest
from pydantic import SecretStr, ValidationError

from cmam_dhrs.modules.audit.events import CATEGORIES, EventCode
from cmam_dhrs.modules.audit.sanitizer import UnsafeAuditDetails, sanitize_details
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.reference_data.schemas import SetCreate, SetPatch, ValueCreate, ValuePatch


@pytest.mark.parametrize(
    "key",
    [
        "password",
        "Password",
        "password_hash",
        "access_token",
        "refresh_token",
        "secret",
        "Authorization",
        "Cookie",
        "credentials",
        "PaSs-WoRd",
        "refreshSession",
        "full_request_payload",
        "pass word",
        "\uff30\uff41\uff53\uff53\uff57\uff4f\uff52\uff44",
    ],
)
@pytest.mark.parametrize("shape", ["flat", "nested", "list"])
def test_sensitive_keys_rejected_recursively_without_echo(key, shape):
    secret = "never-persist-this-secret-value"
    data = {key: secret}
    if shape == "nested":
        data = {"safe": {"nested": data}}
    if shape == "list":
        data = {"safe": [1, {"nested": [data]}]}
    with pytest.raises(UnsafeAuditDetails) as exc:
        sanitize_details(data)
    assert secret not in str(exc.value) and key not in str(exc.value)


@pytest.mark.parametrize(
    "data",
    [
        [1],
        {"safe": math.nan},
        {"safe": math.inf},
        {"safe": b"bytes"},
        {"safe": SecretStr("hidden")},
        {1: "invalid"},
        {"safe": "x" * 8193},
    ],
)
def test_non_json_and_oversized_details_rejected(data):
    with pytest.raises(UnsafeAuditDetails):
        sanitize_details(data)


def test_safe_metadata_copied_and_depth_bounded():
    data = {
        "changed_fields": ["job_title"],
        "role_code": "reader",
        "nested": [{"ok": True, "count": 2, "value": None, "ratio": 1.2}],
    }
    copy = sanitize_details(data)
    assert copy == data and copy is not data and copy["nested"] is not data["nested"]
    deep = {}
    for _ in range(10):
        deep = {"child": deep}
    with pytest.raises(UnsafeAuditDetails):
        sanitize_details(deep)


async def test_writer_requires_caller_transaction_and_has_no_mutators():
    db = MagicMock()
    db.in_transaction.return_value = False
    with pytest.raises(RuntimeError, match="caller-owned"):
        await AuditService(db).record_event(EventCode.STAFF_CREATED)
    assert not hasattr(AuditService, "update") and not hasattr(AuditService, "delete")
    db.commit.assert_not_called()


def test_event_constants_have_category_and_unique_codes():
    codes = [event.value for event in EventCode]
    assert len(codes) == len(set(codes))
    assert all(code.split(".")[0] in CATEGORIES for code in codes)


@pytest.mark.parametrize(
    ("schema", "data"),
    [
        (SetCreate, {"code": "good", "name": "Name", "is_system": True}),
        (SetCreate, {"code": "bad code", "name": "Name"}),
        (SetPatch, {"code": "new"}),
        (SetPatch, {"name": None}),
        (ValuePatch, {"code": "new"}),
        (ValuePatch, {"reference_set_id": "new"}),
        (ValuePatch, {"label": None}),
        (ValueCreate, {"code": "ok", "label": " "}),
        (
            ValueCreate,
            {"code": "ok", "label": "Name", "valid_from": "2026-10-18", "valid_to": "2026-10-17"},
        ),
    ],
)
def test_reference_identity_and_validation(schema, data):
    with pytest.raises(ValidationError):
        schema.model_validate(data)
