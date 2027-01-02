from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.reports.schemas import ChildPage, MonthlyReportResponse, Trend
from cmam_dhrs.modules.reports.service import ReportService
from cmam_dhrs.shared.pagination import PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/reports",
    tags=["Reports"],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return ReportService(db, settings)


Service = Annotated[ReportService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]
MonthParam = Annotated[str, Query(description="Calendar month, YYYY-MM.", examples=["2026-11"])]
PlaceParam = Annotated[
    UUID | None, Query(description="A site, ward, LGA or State. Empty: all places in scope.")
]
# Neutral codes (decision register P77): "nc" not classified, "ux" unexplained, "k1" defaulters
# confirmed alive later, "k2" deaths reported later. There is no list for HIV.
Line = Literal[
    "a", "b1", "b2", "c", "nc", "d", "e1", "e2", "e3", "e4", "f", "g", "h", "ux", "k1", "k2"
]


@router.get("/otp/monthly", response_model=MonthlyReportResponse)
async def monthly(
    actor: CurrentUser, service: Service, month: MonthParam, location_id: PlaceParam = None
):
    """The national monthly CMAM summary (2010 Annex 9; Annex 10 rows), calculated now from the
    records. Nothing is stored. HIV totals only with otp.hiv_status.read at the place."""
    return await service.monthly(actor, month, location_id)


@router.get("/otp/trend", response_model=Trend)
async def trend(
    actor: CurrentUser,
    service: Service,
    month: MonthParam,
    months: Annotated[int, Query(ge=1, le=24)] = 12,
    location_id: PlaceParam = None,
):
    """The report lines for each of the ``months`` months ending with ``month``, and the new
    cases of that month. Never HIV."""
    return await service.trend(actor, month, months, location_id)


@router.get("/otp/monthly/children", response_model=ChildPage)
async def children(
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    month: MonthParam,
    line: Line,
    location_id: PlaceParam = None,
):
    """The children behind one number of the monthly report. Its total always equals that
    number for the same caller."""
    return await service.children(actor, month, location_id, line, pagination)
