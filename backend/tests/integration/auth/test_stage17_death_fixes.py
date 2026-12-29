"""Stage 17 B: the two death fixes.

5A (P29, O38): a death in transit after "not arrived" and a manual Episode closure. The Episode
stays closed, the close date moves later only, and a later Episode refuses the death.
5B (P30): the date of a "died" exit is compared only with visits not recorded as absences.
"""

from datetime import date
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from test_otp_admissions import OTP, otp_body
from test_otp_exits import EPISODES, EXITS, admitted, error_code, events
from test_transfer_outcomes import exit_of
from test_transfers import (
    TRANSFERS,
    act,
    return_to_otp,
    send,
    sent_to_sc,
    sites,
    state,
    transfer_row,
)

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.cmam.models import CmamEpisode

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)


async def closed_after_not_arrived(w, *, closed_on="2025-03-27"):
    """An OTP child sent to the SC, recorded "not arrived", Episode closed manually."""
    child, admission = await admitted(w)
    slip = (await send(w, admission["id"], to="inpatient_care")).json()
    await act(w, slip["id"], "not-arrived", {"recorded_on": "2025-03-27"})
    closed = await w.env.client.post(
        f"{EPISODES}/{admission['episode']['id']}/close",
        headers=w.worker_headers,
        json={"closed_on": closed_on},
    )
    assert closed.status_code == 200, closed.text
    return child, admission, slip


async def visit(w, admission_id, visit_date, outcome=None):
    body = {"visit_date": visit_date}
    if outcome is not None:
        body["visit_outcome_code"] = outcome
    response = await w.env.client.post(
        f"{OTP}/{admission_id}/visits", headers=w.worker_headers, json=body
    )
    assert response.status_code == 201, response.text
    return response.json()


# 5A ------------------------------------------------------------------------------------------


async def test_death_after_manual_close_keeps_episode_closed_and_moves_close_date_later(world):
    w = await sites(world)
    _, admission, slip = await closed_after_not_arrived(w)
    closures = len(await events(w, EventCode.CMAM_EPISODE_CLOSED))
    died = await act(w, slip["id"], "death-in-transit", {"died_on": "2025-03-30"})
    assert died.json()["status"] == "died_in_transit"
    row = await transfer_row(w, slip["id"])
    assert row.death_recorded_after_closure is True and row.episode_closed_by_outcome is False
    record = await exit_of(w, admission["id"])
    assert record.exit_date == date(2025, 3, 30)
    assert record.episode_closed_by_exit is False
    after = await state(w, admission)
    assert after.ended_on == after.closed_on == date(2025, 3, 30)
    # Never reopened, never closed again: the close date was corrected.
    assert len(await events(w, EventCode.CMAM_EPISODE_CLOSED)) == closures
    assert len(await events(w, EventCode.CMAM_EPISODE_CLOSE_DATE_CORRECTED)) == 1
    episode = (
        await w.env.client.get(f"{EPISODES}/{admission['episode']['id']}", headers=w.worker_headers)
    ).json()
    assert episode["status"] == "closed" and episode["closed_on"] == "2025-03-30"

    # A later correction moves the close date later only, never earlier.
    corrected = await w.env.client.patch(
        f"{TRANSFERS}/{slip['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": died.json()["updated_at"], "died_on": "2025-04-02"},
    )
    assert corrected.status_code == 200, corrected.text
    assert (await state(w, admission)).closed_on == date(2025, 4, 2)
    earlier = await w.env.client.patch(
        f"{TRANSFERS}/{slip['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": corrected.json()["updated_at"], "died_on": "2025-03-28"},
    )
    assert earlier.status_code == 200, earlier.text
    after = await state(w, admission)
    assert after.ended_on == date(2025, 3, 28) and after.closed_on == date(2025, 4, 2)
    assert (await exit_of(w, admission["id"])).exit_date == date(2025, 3, 28)
    row = await transfer_row(w, slip["id"])
    assert row.death_recorded_after_closure is True and row.outcome_date == date(2025, 3, 28)


async def test_death_before_the_manual_close_date_leaves_the_close_date(world):
    w = await sites(world)
    _, admission, slip = await closed_after_not_arrived(w, closed_on="2025-03-29")
    await act(w, slip["id"], "death-in-transit", {"died_on": "2025-03-24"})
    after = await state(w, admission)
    assert after.ended_on == date(2025, 3, 24) and after.closed_on == date(2025, 3, 29)
    assert await events(w, EventCode.CMAM_EPISODE_CLOSE_DATE_CORRECTED) == []
    record = await exit_of(w, admission["id"])
    assert record.exit_date == date(2025, 3, 24) and record.episode_closed_by_exit is False


async def test_death_after_closure_refused_when_a_later_episode_exists(world):
    w = await sites(world)
    child, admission, slip = await closed_after_not_arrived(w)
    readmitted = await w.env.client.post(
        OTP,
        headers=w.worker_headers,
        json=otp_body(w, child["id"], admission_date="2025-04-07", otp_registration_number="R2"),
    )
    assert readmitted.status_code == 201, readmitted.text
    refused = await act(w, slip["id"], "death-in-transit", {"died_on": "2025-03-30"}, expected=409)
    assert error_code(refused) == "TRANSFER_DEATH_NOT_ALLOWED"
    message = refused.json()["error"]["message"]
    # Nothing about the later record or its site is revealed.
    for value in ("2025-04-07", "R2", readmitted.json()["id"], "Episode"):
        assert value not in message
    row = await transfer_row(w, slip["id"])
    assert row.status == "not_arrived" and row.death_recorded_after_closure is False
    assert await exit_of(w, admission["id"]) is None
    assert (await state(w, admission)).closed_on == date(2025, 3, 27)


async def test_death_from_sc_after_manual_close_moves_close_date_later_only(world):
    w = await sites(world)
    _, admission, to_sc = await sent_to_sc(w)
    back = (await return_to_otp(w, to_sc["id"])).json()
    await act(w, back["id"], "not-arrived", {"recorded_on": "2025-04-05"}, headers=w.dest_headers)
    closed = await w.env.client.post(
        f"{EPISODES}/{admission['episode']['id']}/close",
        headers=w.worker_headers,
        json={"closed_on": "2025-04-05"},
    )
    assert closed.status_code == 200, closed.text
    died = (
        await act(
            w, back["id"], "death-in-transit", {"died_on": "2025-04-08"}, headers=w.dest_headers
        )
    ).json()
    row = await transfer_row(w, back["id"])
    assert row.death_recorded_after_closure is True and row.episode_closed_by_outcome is False
    assert await exit_of(w, admission["id"]) is None
    assert (await state(w, admission)).closed_on == date(2025, 4, 8)
    earlier = await w.env.client.patch(
        f"{TRANSFERS}/{back['id']}",
        headers=w.dest_headers,
        json={"expected_updated_at": died["updated_at"], "died_on": "2025-04-03"},
    )
    assert earlier.status_code == 200, earlier.text
    assert (await state(w, admission)).closed_on == date(2025, 4, 8)


async def test_other_closures_keep_the_stage16_refusal(world):
    w = await sites(world)
    # Closed after arrival at the SC (not "not arrived"): a death in transit is refused.
    _, admission = await admitted(w)
    slip = (await send(w, admission["id"], to="inpatient_care")).json()
    await act(w, slip["id"], "arrival", {"arrived_on": "2025-03-21"}, headers=w.dest_headers)
    closed = await w.env.client.post(
        f"{EPISODES}/{admission['episode']['id']}/close",
        headers=w.worker_headers,
        json={"closed_on": "2025-03-21"},
    )
    assert closed.status_code == 200
    refused = await act(w, slip["id"], "death-in-transit", {"died_on": "2025-03-22"}, expected=409)
    assert error_code(refused) in {"TRANSFER_STATUS_INVALID", "TRANSFER_EPISODE_CLOSED"}
    # An ordinary death in transit (Episode open) is unchanged: the exit closes the Episode.
    _, second = await admitted(w)
    slip2 = (await send(w, second["id"], to="inpatient_care")).json()
    await act(w, slip2["id"], "death-in-transit", {"died_on": "2025-03-21"})
    row = await transfer_row(w, slip2["id"])
    assert row.death_recorded_after_closure is False
    assert (await exit_of(w, second["id"])).episode_closed_by_exit is True


async def test_marker_is_server_set_and_constrained(world):
    w = await sites(world)
    _, admission = await admitted(w)
    slip = (await send(w, admission["id"], to="inpatient_care")).json()
    rejected = await w.env.client.patch(
        f"{TRANSFERS}/{slip['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": slip["updated_at"], "death_recorded_after_closure": True},
    )
    assert rejected.status_code == 422
    assert "death_recorded_after_closure" not in slip
    with pytest.raises(IntegrityError, match="death_after_closure_consistent"):
        async with w.env.database.engine.begin() as connection:
            await connection.execute(
                text(
                    "UPDATE component_transfers SET death_recorded_after_closure = true "
                    "WHERE id = CAST(:id AS UUID)"
                ),
                {"id": slip["id"]},
            )


# 5B ------------------------------------------------------------------------------------------


async def test_died_exit_ignores_absences_other_categories_do_not(world):
    w = await sites(world)
    _, admission = await admitted(w)
    await visit(w, admission["id"], "2025-03-10")
    await visit(w, admission["id"], "2025-03-17", "absent")
    await visit(w, admission["id"], "2025-03-24", "defaulter")
    path = f"{OTP}/{admission['id']}/exit"
    for category, exit_date in (("defaulter", "2025-03-20"), ("died", "2025-03-09")):
        refused = await w.env.client.post(
            path,
            headers=w.worker_headers,
            json={"exit_category_code": category, "exit_date": exit_date},
        )
        assert refused.status_code == 400, (category, refused.text)
        assert error_code(refused) == "OTP_EXIT_DATE_INVALID"
    died = await w.env.client.post(
        path,
        headers=w.worker_headers,
        json={"exit_category_code": "died", "exit_date": "2025-03-12"},
    )
    assert died.status_code == 201, died.text
    # A category change away from "died" re-validates the date against the final category.
    away = await w.env.client.patch(
        f"{EXITS}/{died.json()['id']}",
        headers=w.worker_headers,
        json={"expected_updated_at": died.json()["updated_at"], "exit_category_code": "defaulter"},
    )
    assert away.status_code == 400 and error_code(away) == "OTP_EXIT_DATE_INVALID"
    both = await w.env.client.patch(
        f"{EXITS}/{died.json()['id']}",
        headers=w.worker_headers,
        json={
            "expected_updated_at": died.json()["updated_at"],
            "exit_category_code": "defaulter",
            "exit_date": "2025-03-24",
        },
    )
    assert both.status_code == 200, both.text
    # And towards "died": an earlier date is then allowed in the same correction.
    back = await w.env.client.patch(
        f"{EXITS}/{died.json()['id']}",
        headers=w.worker_headers,
        json={
            "expected_updated_at": both.json()["updated_at"],
            "exit_category_code": "died",
            "exit_date": "2025-03-11",
        },
    )
    assert back.status_code == 200, back.text
    async with w.env.database.session_factory() as db, db.begin():
        episode = await db.get(CmamEpisode, UUID(admission["episode"]["id"]))
        assert episode.closed_on == date(2025, 3, 11)


async def test_died_visit_outcome_still_bounds_the_date_of_death(world):
    w = await sites(world)
    _, admission = await admitted(w)
    await visit(w, admission["id"], "2025-03-17", "died")
    refused = await w.env.client.post(
        f"{OTP}/{admission['id']}/exit",
        headers=w.worker_headers,
        json={"exit_category_code": "died", "exit_date": "2025-03-16"},
    )
    assert refused.status_code == 400 and error_code(refused) == "OTP_EXIT_DATE_INVALID"
