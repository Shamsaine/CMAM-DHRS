"""Stage 18 migration: 14 provisional rule values and the controlled value "No oedema"; exact,
idempotent and conflict-checked seeds; one downgrade refusal per kind of Stage 18 data; roundtrip
without data. Runs in the disposable per-test database."""

import pytest
from sqlalchemy import func, select, text
from test_otp_admissions import HEAD, allow_otp, check_schema_matches_models, load_migration
from test_otp_warnings import ALL, admit

from cmam_dhrs.modules.access.models import Permission
from cmam_dhrs.modules.clinical_rules.models import ClinicalRuleValue
from cmam_dhrs.modules.clinical_rules.schemas import validate_rule_value
from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue

pytestmark = pytest.mark.integration
pytest_plugins = ("test_locations",)
STAGE18 = "c7f3a2d91e58"
PARENT = "b6d2e8f4a913"
STAGE20 = "d4e9b7a2c613"
KEYS = {
    "otp.home_visit.weight_loss_visits",
    "otp.home_visit.static_weight_visits",
    "otp.home_visit.after_sc_weeks",
    "otp.card.below_admission_weight_from_visit",
    "otp.refer_sc.weight_loss_visits",
    "otp.refer_sc.static_weight_visits",
    "otp.refer_sc.week_check",
    "otp.refer_sc.temperature_above_c",
    "otp.refer_sc.temperature_below_c",
    "otp.complications.axillary_temperature_high_c",
    "otp.complications.axillary_temperature_low_c",
    "otp.complications.respiratory_rate_by_age",
    "classification.wfh_table.boys",
    "classification.wfh_table.girls",
}


async def version(world):
    async with world.env.database.session_factory() as db, db.begin():
        return await db.scalar(text("SELECT version_num FROM alembic_version"))


async def execute(world, statement, **params):
    async with world.env.database.engine.begin() as connection:
        return await connection.execute(text(statement), params)


async def totals(world):
    async with world.env.database.session_factory() as db, db.begin():
        return (
            await db.scalar(select(func.count()).select_from(Permission)),
            await db.scalar(select(func.count()).select_from(ReferenceSet)),
            await db.scalar(select(func.count()).select_from(ReferenceValue)),
            await db.scalar(select(func.count()).select_from(ClinicalRuleValue)),
        )


async def seed(world, migration):
    async with world.env.database.engine.begin() as connection:
        await connection.run_sync(migration.seed_rule_values)
        await connection.run_sync(migration.seed_no_oedema)


async def test_stage18_is_parent_of_head_and_seeds_are_exact_idempotent_and_conflict_checked(
    world,
):
    w = world
    migration = load_migration(STAGE18)
    # Stage 20 adds one migration (reports.read) on top of Stage 18.
    assert HEAD == await version(w) == STAGE20
    assert load_migration(STAGE20).down_revision == STAGE18
    assert (migration.revision, migration.down_revision) == (STAGE18, PARENT)
    assert {key for key, *_ in migration.RULE_VALUES} == KEYS
    assert await totals(w) == (62, 31, 128, 67)
    async with w.env.database.session_factory() as db, db.begin():
        values = list(
            await db.scalars(select(ClinicalRuleValue).where(ClinicalRuleValue.rule_key.in_(KEYS)))
        )
        assert {value.rule_key for value in values} == KEYS
        for value in values:
            assert value.status == "provisional" and value.approved_at is None
            assert value.source_reference.startswith("2010 guideline, ")
            assert value.rule_set_id == migration.RULE_SET_ID
            validate_rule_value(value.value_type, value.value, value.unit)
        tables = {value.rule_key: value for value in values if value.value_type == "table"}
        for key in ("classification.wfh_table.boys", "classification.wfh_table.girls"):
            assert tables[key].component_code is None
            assert len(tables[key].value["rows"]) == 121
        no_oedema = await db.get(ReferenceValue, migration.NO_OEDEMA_ID)
        assert (no_oedema.code, no_oedema.label, no_oedema.is_active) == (
            "no_oedema",
            "No oedema",
            True,
        )
        assert no_oedema.reference_set_id == migration.OEDEMA_SET_ID
    for _ in range(2):
        await seed(w, migration)
    assert await totals(w) == (62, 31, 128, 67)

    # A rule value with other content is refused, naming the key only.
    await execute(
        w,
        "UPDATE clinical_rule_values SET notes = 'edited' WHERE id = CAST(:id AS UUID)",
        id=str(migration.RULE_VALUE_IDS["otp.refer_sc.week_check"]),
    )
    async with w.env.database.engine.begin() as connection:
        with pytest.raises(RuntimeError, match="'otp.refer_sc.week_check' already exists"):
            await connection.run_sync(migration.seed_rule_values)
    await execute(
        w,
        "UPDATE clinical_rule_values SET notes = :notes WHERE id = CAST(:id AS UUID)",
        notes=next(row[6] for row in migration.RULE_VALUES if row[0] == "otp.refer_sc.week_check"),
        id=str(migration.RULE_VALUE_IDS["otp.refer_sc.week_check"]),
    )
    await seed(w, migration)

    await execute(
        w,
        "UPDATE reference_values SET label = 'None seen' WHERE id = CAST(:id AS UUID)",
        id=str(migration.NO_OEDEMA_ID),
    )
    async with w.env.database.engine.begin() as connection:
        with pytest.raises(RuntimeError, match="ng_otp_oedema_grade.no_oedema conflicts"):
            await connection.run_sync(migration.seed_no_oedema)


async def test_stage18_upgrade_refuses_a_missing_or_non_provisional_rule_set(world):
    w = world
    migration = load_migration(STAGE18)
    await execute(
        w,
        "UPDATE clinical_rule_sets SET status = 'retired', retired_at = now() "
        "WHERE id = CAST(:id AS UUID)",
        id=str(migration.RULE_SET_ID),
    )
    async with w.env.database.engine.begin() as connection:
        with pytest.raises(RuntimeError, match="is retired, not provisional"):
            await connection.run_sync(migration.seed_rule_values)
    await execute(
        w,
        "UPDATE clinical_rule_sets SET status = 'provisional', retired_at = NULL, "
        "code = 'renamed_set' WHERE id = CAST(:id AS UUID)",
        id=str(migration.RULE_SET_ID),
    )
    async with w.env.database.engine.begin() as connection:
        with pytest.raises(RuntimeError, match="'ng_fmoh_cmam_2010' is missing"):
            await connection.run_sync(migration.seed_rule_values)


async def test_stage18_downgrade_refuses_each_kind_of_stage18_data_naming_kinds_only(world):
    w = world
    migration = load_migration(STAGE18)
    await allow_otp(w, permissions=ALL)
    admission = await admit(w, bilateral_pitting_oedema_code="no_oedema")

    async def refused(reason):
        with pytest.raises(RuntimeError, match="Stage 18 downgrade refused: " + reason) as failure:
            await w.env.migrate(PARENT, downgrade=True)
        assert admission["id"] not in str(failure.value)
        assert await version(w) == HEAD
        assert await totals(w) == (62, 31, 128, 67)

    await refused('records use the value "No oedema"')
    await execute(w, "UPDATE otp_admissions SET bilateral_pitting_oedema_id = NULL")

    await execute(
        w,
        "UPDATE clinical_rule_sets SET status = 'retired', retired_at = now() "
        "WHERE id = CAST(:id AS UUID)",
        id=str(migration.RULE_SET_ID),
    )
    await refused("the rule set ng_fmoh_cmam_2010 is no longer provisional")
    await execute(
        w,
        "UPDATE clinical_rule_sets SET status = 'provisional', retired_at = NULL "
        "WHERE id = CAST(:id AS UUID)",
        id=str(migration.RULE_SET_ID),
    )

    await execute(
        w,
        "UPDATE clinical_rule_values SET unit = 'fahrenheit' WHERE id = CAST(:id AS UUID)",
        id=str(migration.RULE_VALUE_IDS["otp.refer_sc.temperature_above_c"]),
    )
    await refused("Stage 18 rule values were edited or approved")


async def test_stage18_roundtrip_without_stage18_data(world):
    w = world
    migration = load_migration(STAGE18)
    await allow_otp(w, permissions=ALL)
    await admit(w)
    async with w.env.database.session_factory() as db, db.begin():
        events = await db.scalar(text("SELECT count(*) FROM audit_events"))
    await w.env.migrate(PARENT, downgrade=True)
    assert await version(w) == PARENT
    assert await totals(w) == (61, 31, 127, 53)
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.get(ReferenceValue, migration.NO_OEDEMA_ID) is None
        assert not await db.scalar(
            select(func.count())
            .select_from(ClinicalRuleValue)
            .where(ClinicalRuleValue.rule_key.in_(KEYS))
        )
        assert await db.scalar(text("SELECT count(*) FROM otp_admissions")) == 1
    await w.env.migrate()
    assert await version(w) == HEAD
    assert await totals(w) == (62, 31, 128, 67)
    async with w.env.database.session_factory() as db, db.begin():
        assert await db.scalar(text("SELECT count(*) FROM otp_admissions")) == 1
        # Neither direction writes an audit event.
        assert await db.scalar(text("SELECT count(*) FROM audit_events")) == events
    await check_schema_matches_models(w)
