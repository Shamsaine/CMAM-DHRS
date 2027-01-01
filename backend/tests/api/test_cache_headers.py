"""Stage 19: successful responses that may carry child data are never stored by a browser.

Before Stage 19 the no-store list missed /otp, /transfers and /clinical-rule-sets; the earlier
contract tests only checked a 401, which gets the header from the authentication error.
"""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import APIRouter

from cmam_dhrs.core.middleware import NO_STORE_PREFIXES
from cmam_dhrs.modules.auth.dependencies import CurrentUser, get_current_user
from cmam_dhrs.modules.auth.schemas import AccountView
from cmam_dhrs.modules.auth.service import Principal
from cmam_dhrs.modules.clinical_rules import router as rule_router
from cmam_dhrs.modules.otp import warning_router
from cmam_dhrs.modules.transfers import router as transfer_router

PREFIX = "/api/v1"


def principal() -> Principal:
    user = AccountView(
        id=uuid4(),
        email="probe@example.org",
        status="active",
        activated_at=None,
        last_login_at=None,
    )
    return Principal(user, uuid4())


class FakeService:
    async def list(self, actor, pagination, filters):
        return {"items": [], "total": 0, "page": 1, "page_size": pagination.page_size}

    async def list_sets(self, actor, pagination, filters):
        return {"items": [], "total": 0, "page": 1, "page_size": pagination.page_size}

    async def weight_for_height(self, actor, query):
        return {
            "sex": None,
            "height_length_cm": Decimal("80.0"),
            "weight_kg": Decimal("9.000"),
            "rounded_height_cm": None,
            "position": None,
            "band": None,
            "reason": "sex_missing",
            "below_minus_3_kg": None,
            "below_minus_2_kg": None,
            "median_kg": None,
            "table_rule_key": None,
            "rule_set_code": None,
            "rule_set_status": None,
            "source_reference": None,
            "note": f"Probe response of {date.today().isoformat()}.",
        }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("dependency", "url"),
    [
        (warning_router.get_service, "/otp/weight-for-height?height_length_cm=80&weight_kg=9"),
        (transfer_router.get_service, "/transfers"),
        (rule_router.get_service, "/clinical-rule-sets"),
    ],
)
async def test_successful_responses_are_not_stored(app, client, dependency, url):
    app.dependency_overrides[get_current_user] = principal
    app.dependency_overrides[dependency] = FakeService
    try:
        response = await client.get(PREFIX + url)
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"


def uncovered_authenticated_paths(app) -> list[str]:
    """Paths with a bearer-authenticated operation that lie outside every no-store prefix.

    Read from the OpenAPI document, which lists every mounted route and its security."""
    app.openapi_schema = None
    uncovered = []
    for path, operations in app.openapi()["paths"].items():
        if not any(op.get("security") for op in operations.values() if isinstance(op, dict)):
            continue
        covered = any(
            path == PREFIX + p or path.startswith(PREFIX + p + "/") for p in NO_STORE_PREFIXES
        )
        if not covered:
            uncovered.append(path)
    return uncovered


def test_every_authenticated_route_is_under_a_no_store_prefix(app):
    paths = app.openapi()["paths"]
    secured = [p for p, ops in paths.items() if any(o.get("security") for o in ops.values())]
    assert len(secured) > 90
    assert uncovered_authenticated_paths(app) == []


def test_a_new_authenticated_router_without_the_header_is_detected(app):
    probe = APIRouter(prefix="/new-module")

    @probe.get("/records")
    async def records(actor: CurrentUser):
        return {}

    app.include_router(probe, prefix=PREFIX)
    assert uncovered_authenticated_paths(app) == [PREFIX + "/new-module/records"]


@pytest.mark.asyncio
async def test_new_router_response_really_lacks_the_header(app, client):
    """The inventory test above matters: the middleware itself would not add the header."""
    probe = APIRouter(prefix="/new-module")

    @probe.get("/records")
    async def records(actor: CurrentUser):
        return {}

    app.include_router(probe, prefix=PREFIX)
    app.dependency_overrides[get_current_user] = principal
    try:
        response = await client.get(PREFIX + "/new-module/records")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert "cache-control" not in response.headers
