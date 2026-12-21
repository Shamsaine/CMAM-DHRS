from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.clinical_rules.models import RULE_KEY_PATTERN
from cmam_dhrs.modules.clinical_rules.schemas import (
    RuleSetCreate,
    RuleSetDetail,
    RuleSetFilters,
    RuleSetPage,
    RuleValueFilters,
    RuleValuePatch,
    RuleValueView,
    VersionToken,
)
from cmam_dhrs.modules.clinical_rules.service import ClinicalRuleService
from cmam_dhrs.shared.pagination import PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/clinical-rule-sets",
    tags=["Clinical rule sets"],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return ClinicalRuleService(db, settings)


Service = Annotated[ClinicalRuleService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]
RuleKey = Annotated[str, Path(pattern=RULE_KEY_PATTERN, max_length=200)]


@router.get("", response_model=RuleSetPage)
async def listing(
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    filters: Annotated[RuleSetFilters, Query()],
):
    """List rule sets (global reference data). Values are reference only: nothing applies them."""
    return await service.list_sets(actor, pagination, filters)


@router.post("", response_model=RuleSetDetail, status_code=201)
async def create_draft(body: RuleSetCreate, actor: CurrentUser, service: Service):
    """Create a draft set, optionally cloning every value of another set as draft values."""
    return await service.create_draft(actor, body)


@router.get("/{rule_set_id}", response_model=RuleSetDetail)
async def detail(
    rule_set_id: UUID,
    actor: CurrentUser,
    service: Service,
    filters: Annotated[RuleValueFilters, Query()],
):
    """Read a set with its values, optionally filtered by component_code and rule_key prefix."""
    return await service.detail(actor, rule_set_id, filters)


@router.get("/{rule_set_id}/values/{rule_key}", response_model=RuleValueView)
async def value_detail(rule_set_id: UUID, rule_key: RuleKey, actor: CurrentUser, service: Service):
    """Read one value of a set by its rule_key (unique within the set)."""
    return await service.value_detail(actor, rule_set_id, rule_key)


@router.patch("/{rule_set_id}/values/{rule_key}", response_model=RuleValueView)
async def update_value(
    rule_set_id: UUID, rule_key: RuleKey, body: RuleValuePatch, actor: CurrentUser, service: Service
):
    """Edit an unapproved value of a draft or provisional set (optimistic concurrency)."""
    return await service.update_value(actor, rule_set_id, rule_key, body)


@router.post("/{rule_set_id}/values/{rule_key}/approve", response_model=RuleValueView)
async def approve_value(
    rule_set_id: UUID, rule_key: RuleKey, body: VersionToken, actor: CurrentUser, service: Service
):
    """Approve one value (clinical_rules.approve)."""
    return await service.approve_value(actor, rule_set_id, rule_key, body)


@router.post("/{rule_set_id}/approve", response_model=RuleSetDetail)
async def approve_set(rule_set_id: UUID, body: VersionToken, actor: CurrentUser, service: Service):
    """Approve a set whose values are all approved and that overlaps no set in force."""
    return await service.approve_set(actor, rule_set_id, body)


@router.post("/{rule_set_id}/retire", response_model=RuleSetDetail)
async def retire_set(rule_set_id: UUID, body: VersionToken, actor: CurrentUser, service: Service):
    """Retire a set. Sets are never deleted."""
    return await service.retire_set(actor, rule_set_id, body)
