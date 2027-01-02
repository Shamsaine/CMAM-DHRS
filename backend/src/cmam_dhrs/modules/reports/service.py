"""The monthly CMAM report, its trend and the children behind a number (Stage 20).

Read-only: no table is written and no audit event is recorded (P64). Each request reads in one
REPEATABLE READ transaction, so that every statement sees the same records and the form adds up.
The number of statements does not depend on the number of months, places or children.

Scope (P75, P76): ``reports.read`` at the chosen place, or, without a place, at the places where
the caller holds it. A place outside the scope gives the same 404 as one that does not exist.
Totals are by site, not by patient visibility. HIV totals (P74) need ``otp.hiv_status.read`` at
the place and are never logged.
"""

import re
from calendar import monthrange
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select, text

from cmam_dhrs.core.exceptions import ApplicationError
from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.cmam.models import CmamEpisode, ComponentEnrollment
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.locations.repository import descendants
from cmam_dhrs.modules.otp.models import OtpAdmission
from cmam_dhrs.modules.patients.models import Patient
from cmam_dhrs.modules.reports.counting import (
    AGE_GROUPS,
    ENROLLMENT_LINES,
    REFERRAL_SOURCES,
    SEXES,
    Counts,
    age_group,
    change_date_column,
    change_query,
    changes_query,
    count,
    enrollment_facts,
    hiv_query,
    lines_of,
    meets,
    new_cases,
    percentage,
    rutf_query,
)
from cmam_dhrs.modules.reports.schemas import (
    AgeGroups,
    BySex,
    Changes,
    ChildLine,
    ChildPage,
    Criteria,
    HivTotals,
    MonthlyReport,
    MonthlyReportWithHiv,
    NewCases,
    PlaceView,
    Rate,
    Rates,
    Referral,
    ReportPlace,
    Row,
    RuleSet,
    Rutf,
    SendingDate,
    Target,
    Totals,
    Trend,
    TrendMonth,
    TrendTargets,
)
from cmam_dhrs.modules.reports.targets import ReportValues, report_values
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

REPORTS_READ = "reports.read"
HIV_READ = "otp.hiv_status.read"
ADMISSIONS_READ = "otp.admissions.read"
EXITS_READ = "otp.exits.read"
TRANSFERS_READ = "transfers.read"
MONTH = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
# Lines whose list also needs the exit or transfer permission (P77).
EXIT_LIST_LINES = {"e1", "e2", "e3", "e4", "g", "ux", "k1", "k2"}
TRANSFER_LIST_LINES = {"f", "g", "ux"}
# The date that places a child in the month, for each list.
ENDED_LINES = {"e1", "e2", "e3", "e4", "f", "g", "ux"}
SENDING_LEVEL = {
    "facility": "facility_to_lga",
    "community": "facility_to_lga",
    "ward": "facility_to_lga",
    "lga": "lga_to_state",
    "state": "state_to_federal",
}


def _error(code, message, status):
    return ApplicationError(code, message, status_code=status)


def not_found():
    return _error("REPORT_PLACE_NOT_FOUND", "Place not found.", 404)


class Month:
    """A calendar month, counted up to today (UTC) when it has not ended."""

    def __init__(self, text_value: str, today: date):
        match = MONTH.match(text_value or "")
        if match is None:
            raise _error("REPORT_MONTH_INVALID", "Give the month as YYYY-MM.", 400)
        year, month = int(match.group(1)), int(match.group(2))
        if year < 1900:
            raise _error("REPORT_MONTH_INVALID", "Give the month as YYYY-MM.", 400)
        self.year, self.month = year, month
        self.first = date(year, month, 1)
        self.last = date(year, month, monthrange(year, month)[1])
        if self.first > today:
            raise _error(
                "REPORT_MONTH_IN_FUTURE",
                "This month has not started yet. Choose this month or an earlier one.",
                400,
            )
        self.counted_to = min(self.last, today)
        self.complete = self.last < today
        self.today = today

    @property
    def code(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"

    def shifted(self, months: int) -> "Month":
        index = self.year * 12 + self.month - 1 + months
        return Month(f"{index // 12:04d}-{index % 12 + 1:02d}", self.today)


def _place_view(location) -> PlaceView:
    return PlaceView(id=location.id, name=location.name, type=location.type, code=location.code)


def _target(value) -> Target | None:
    if value is None:
        return None
    return Target(
        rule_key=value.rule_key,
        operator=value.operator,
        value=str(value.value),
        unit=value.unit,
        status=value.status,
    )


def _rates(counts: Counts, values: ReportValues) -> Rates | None:
    """Each of E1-E4 divided by the discharges; none with no discharges (P70, P71)."""
    denominator = counts.discharges
    if denominator == 0:
        return None

    def rate(line, name):
        target = values.targets.get(name)
        result = None
        if target is not None:
            result = (
                "met"
                if meets(counts[line], denominator, target.operator, target.value)
                else "not_met"
            )
        return Rate(
            count=counts[line],
            denominator=denominator,
            percentage=percentage(counts[line], denominator),
            target=_target(target),
            result=result,
        )

    return Rates(
        recovered=rate("e1", "recovered"),
        died=rate("e2", "died"),
        defaulter=rate("e3", "defaulter"),
        non_recovered=rate("e4", "non_recovered"),
    )


def _totals(counts: Counts, values: ReportValues) -> Totals:
    return Totals(
        a=counts["a"],
        b1=counts["b1"],
        b2=counts["b2"],
        c=counts["c"],
        not_classified=counts["nc"],
        d=counts["d"],
        e1=counts["e1"],
        e2=counts["e2"],
        e3=counts["e3"],
        e4=counts["e4"],
        discharges=counts.discharges,
        f=counts["f"],
        f_inpatient=counts.f_inpatient,
        f_outpatient=counts.f_outpatient,
        g=counts["g"],
        h=counts["h"],
        unexplained_exits=counts["ux"],
        rates=_rates(counts, values),
    )


def _by_sex(facts) -> BySex:
    counted = {sex: 0 for sex in SEXES}
    missing = 0
    for fact in facts:
        if fact.sex in counted:
            counted[fact.sex] += 1
        else:
            missing += 1
    return BySex(
        male=counted["male"], female=counted["female"], not_recorded=missing, total=len(facts)
    )


class ReportService:
    def __init__(self, db, settings):
        self.db = db
        self.access = AccessService(db, settings)

    # Shared steps ----------------------------------------------------------------------------

    async def _snapshot(self):
        """Every later statement of this transaction sees the same committed records."""
        await self.db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))

    async def _scope(self, user_id, location_id):
        """(chosen place or None, the caller's permissions there, condition on the site)."""
        if location_id is None:
            condition = await self.access.scope_filter(
                user_id, REPORTS_READ, ComponentEnrollment.service_location_id
            )
            permissions = set(await self.access.repo.effective_permissions(user_id))
            return None, permissions, condition
        location = await self.db.get(Location, location_id)
        if location is None:
            raise not_found()
        permissions = set(await self.access.repo.effective_permissions(user_id, location_id))
        if REPORTS_READ not in permissions:
            raise not_found()
        tree = descendants([location_id])
        return location, permissions, ComponentEnrollment.service_location_id.in_(select(tree.c.id))

    async def _locations(self, ids) -> dict:
        """The given places and all their ancestors. One statement."""
        if not ids:
            return {}
        up = select(Location.id, Location.parent_id).where(Location.id.in_(list(ids)))
        up = up.cte("report_places", recursive=True)
        up = up.union(
            select(Location.id, Location.parent_id).join(up, Location.id == up.c.parent_id)
        )
        rows = await self.db.scalars(select(Location).where(Location.id.in_(select(up.c.id))))
        return {location.id: location for location in rows}

    @staticmethod
    def _chain(location_id, locations):
        chain = []
        current = locations.get(location_id)
        while current is not None and len(chain) < 64:
            chain.append(current)
            current = locations.get(current.parent_id) if current.parent_id else None
        return chain

    def _report_place(self, chosen, locations) -> ReportPlace:
        if chosen is None:
            return ReportPlace(place=None, lga=None, state=None)
        chain = self._chain(chosen.id, locations)
        lga = next((item for item in chain if item.type == "lga"), None)
        state = next((item for item in chain if item.type == "state"), None)
        return ReportPlace(
            place=_place_view(chosen),
            lga=_place_view(lga) if lga else None,
            state=_place_view(state) if state else None,
        )

    def _row_key(self, site_id, chosen, locations):
        """All places: by State. A State: by the place directly under it. Else: by site."""
        if chosen is not None and chosen.type != "state":
            return site_id
        chain = self._chain(site_id, locations)
        if chosen is None:
            return chain[-1].id if chain else site_id
        for item in chain:
            if item.id == chosen.id or item.parent_id == chosen.id:
                return item.id
        return site_id

    @staticmethod
    def _row_level(chosen):
        if chosen is None:
            return "state"
        return "lga" if chosen.type == "state" else "site"

    @staticmethod
    def _sending_date(chosen, month: Month, values: ReportValues) -> SendingDate | None:
        if chosen is None:
            return None
        level = SENDING_LEVEL.get(chosen.type)
        day = values.deadline_days.get(level) if level else None
        if day is None:
            return None
        year, number = month.year + month.month // 12, month.month % 12 + 1
        day = min(day, monthrange(year, number)[1])
        return SendingDate(level=level, day=day, date=date(year, number, day))

    @staticmethod
    def _rule_set(values: ReportValues) -> RuleSet:
        return RuleSet(code=values.rule_set_code, status=values.rule_set_status)

    # Monthly report --------------------------------------------------------------------------

    async def monthly(self, actor, month_code: str, location_id):
        month = Month(month_code, utc_now().date())
        user_id = actor.user.id
        async with self.db.begin():
            await self._snapshot()
            chosen, permissions, condition = await self._scope(user_id, location_id)
            start, end = month.first, month.counted_to
            facts = await enrollment_facts(self.db, start, end, condition)
            ids = {fact.site_id for fact in facts} | ({chosen.id} if chosen else set())
            locations = await self._locations(ids)
            rutf = (await self.db.execute(rutf_query(start, end, condition))).one()
            changes = (await self.db.execute(changes_query(start, end, condition))).one()
            values = await report_values(self.db, on_date=end)
            hiv = None
            if HIV_READ in permissions:
                hiv = (await self.db.execute(hiv_query(start, end, condition))).one()

        counts = count(facts, start, end)
        grouped: dict = {}
        for fact in facts:
            grouped.setdefault(self._row_key(fact.site_id, chosen, locations), []).append(fact)
        rows = sorted(
            (
                Row(
                    place=_place_view(locations[key]),
                    totals=_totals(count(members, start, end), values),
                )
                for key, members in grouped.items()
            ),
            key=lambda row: (row.place.name.casefold(), str(row.place.id)),
        )
        fresh = new_cases(facts, start, end)
        sachets = int(rutf[0]) + int(rutf[2])
        per_box = values.sachets_per_carton
        boxes = None
        if per_box:
            boxes = str(
                (Decimal(sachets) / Decimal(per_box)).quantize(
                    Decimal("0.1"), rounding=ROUND_HALF_UP
                )
            )
        not_included = [
            "inpatient_outcomes",
            "rutf_stock",
            "rutf_at_admission",
            "sites_functional",
            "reports_received",
        ]
        if hiv is None:
            not_included.append("hiv_totals")
        body = {
            "place": self._report_place(chosen, locations),
            "month": month.code,
            "first_day": month.first,
            "last_day": month.last,
            "counted_to": month.counted_to,
            "month_complete": month.complete,
            "calculated_at": utc_now(),
            "totals": _totals(counts, values),
            "new_cases_by_sex": _by_sex(fresh),
            "relapses": sum(1 for fact in fresh if fact.subtype == "relapse"),
            "rutf": Rutf(
                sachets_given=sachets,
                boxes_given=boxes,
                sachets_per_box=per_box,
                visits_without_sachets=int(rutf[1]),
            ),
            "changes": Changes(confirmed_alive=int(changes[0]), death_reported=int(changes[1])),
            "row_level": self._row_level(chosen),
            "rows": rows,
            "sites_with_records": len({fact.site_id for fact in facts}),
            "not_included": not_included,
            "sending_date": self._sending_date(chosen, month, values),
            "rule_set": self._rule_set(values),
        }
        if hiv is None:
            return MonthlyReport(**body)
        positive, negative, tested, undated = (int(value) for value in hiv)
        return MonthlyReportWithHiv(
            **body,
            hiv=HivTotals(
                tested=tested, positive=positive, negative=negative, no_test_date=undated
            ),
        )

    # Trend -----------------------------------------------------------------------------------

    async def trend(self, actor, month_code: str, months: int, location_id):
        month = Month(month_code, utc_now().date())
        first = month.shifted(-(months - 1))
        user_id = actor.user.id
        async with self.db.begin():
            await self._snapshot()
            chosen, _, condition = await self._scope(user_id, location_id)
            facts = await enrollment_facts(self.db, first.first, month.counted_to, condition)
            locations = await self._locations({chosen.id} if chosen else set())
            values = await report_values(self.db, on_date=month.counted_to)

        series = []
        for offset in range(months):
            current = first.shifted(offset)
            counts = count(facts, current.first, current.counted_to)
            series.append(
                TrendMonth(
                    month=current.code,
                    first_day=current.first,
                    last_day=current.last,
                    month_complete=current.complete,
                    a=counts["a"],
                    new_cases=counts["b1"] + counts["b2"],
                    old_cases=counts["c"],
                    not_classified=counts["nc"],
                    d=counts["d"],
                    e1=counts["e1"],
                    e2=counts["e2"],
                    e3=counts["e3"],
                    e4=counts["e4"],
                    discharges=counts.discharges,
                    f=counts["f"],
                    g=counts["g"],
                    h=counts["h"],
                    rates=_rates(counts, values),
                )
            )
        fresh = new_cases(facts, month.first, month.counted_to)
        ages = {group: 0 for group in AGE_GROUPS}
        referral = {source: 0 for source in REFERRAL_SOURCES}
        referral_missing = 0
        criteria = {"oedema": 0, "muac": 0, "wfh": 0, "none": 0}
        for fact in fresh:
            ages[age_group(fact.age_months)] += 1
            if fact.referral_source in referral:
                referral[fact.referral_source] += 1
            else:
                referral_missing += 1
            criteria["oedema"] += fact.criterion_oedema
            criteria["muac"] += fact.criterion_muac
            criteria["wfh"] += fact.criterion_wfh
            if not (fact.criterion_oedema or fact.criterion_muac or fact.criterion_wfh):
                criteria["none"] += 1
        return Trend(
            place=self._report_place(chosen, locations),
            month=month.code,
            months=series,
            new_cases=NewCases(
                total=len(fresh),
                by_sex=_by_sex(fresh),
                by_age_group=AgeGroups(**ages),
                criteria=Criteria(**criteria),
                referral=Referral(**referral, not_recorded=referral_missing),
                relapses=sum(1 for fact in fresh if fact.subtype == "relapse"),
            ),
            targets=TrendTargets(
                recovered=_target(values.targets.get("recovered")),
                died=_target(values.targets.get("died")),
                defaulter=_target(values.targets.get("defaulter")),
            ),
            calculated_at=utc_now(),
            rule_set=self._rule_set(values),
        )

    # Children behind a number ----------------------------------------------------------------

    async def children(self, actor, month_code, location_id, line, pagination: PaginationParams):
        month = Month(month_code, utc_now().date())
        user_id = actor.user.id
        start, end = month.first, month.counted_to
        async with self.db.begin():
            await self._snapshot()
            chosen, permissions, condition = await self._scope(user_id, location_id)
            required = {ADMISSIONS_READ}
            if line in EXIT_LIST_LINES:
                required.add(EXITS_READ)
            if line in TRANSFER_LIST_LINES:
                required.add(TRANSFERS_READ)
            if not required <= permissions:
                raise _error("AUTHZ_PERMISSION_DENIED", "Permission denied.", 403)
            if line in ENROLLMENT_LINES:
                facts = await enrollment_facts(self.db, start, end, condition)
                members = [
                    (fact.ended_on if line in ENDED_LINES else fact.enrolled_on, fact)
                    for fact in facts
                    if line in lines_of(fact, start, end)
                ]
                members.sort(key=lambda item: (item[0], str(item[1].enrollment_id)))
                total = len(members)
                page = members[pagination.offset : pagination.offset + pagination.page_size]
                placed = [(when, fact.admission_id) for when, fact in page]
            else:
                when = change_date_column(line)
                listing = change_query(line, start, end, condition, OtpAdmission.id, when).order_by(
                    when, OtpAdmission.id
                )
                rows = (await self.db.execute(listing)).all()
                total = len(rows)
                page = rows[pagination.offset : pagination.offset + pagination.page_size]
                placed = [(row[1], row[0]) for row in page]
            details = await self._children_details([admission for _, admission in placed])
        items = []
        for when, admission_id in placed:
            detail = details.get(admission_id)
            if detail is None:
                continue
            items.append(ChildLine(date=when, **detail))
        return ChildPage(
            items=items,
            total=total,
            page=pagination.page,
            page_size=pagination.page_size,
            line=line,
            month=month.code,
        )

    async def _children_details(self, admission_ids) -> dict:
        """Name, registration number and site of one page of admissions. One statement."""
        if not admission_ids:
            return {}
        rows = await self.db.execute(
            select(
                OtpAdmission.id,
                Patient.first_name,
                Patient.middle_name,
                Patient.last_name,
                OtpAdmission.otp_registration_number,
                Location,
            )
            .join(
                ComponentEnrollment, ComponentEnrollment.id == OtpAdmission.component_enrollment_id
            )
            .join(CmamEpisode, CmamEpisode.id == ComponentEnrollment.episode_id)
            .join(Patient, Patient.id == CmamEpisode.patient_id)
            .join(Location, Location.id == ComponentEnrollment.service_location_id)
            .where(OtpAdmission.id.in_([item for item in admission_ids if item is not None]))
        )
        return {
            row[0]: {
                "admission_id": row[0],
                "first_name": row[1],
                "middle_name": row[2],
                "last_name": row[3],
                "registration_number": row[4],
                "site": _place_view(row[5]),
            }
            for row in rows
        }
