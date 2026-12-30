"""Stage 18: the Annex 14 tables as seeded, and the pure weight-for-height lookup (P32-P34)."""

import importlib.util
from decimal import Decimal as D
from pathlib import Path

import pytest

from cmam_dhrs.modules.clinical_rules.schemas import validate_rule_value
from cmam_dhrs.modules.otp.wfh import TABLE_COLUMNS, lookup, parse_table, round_height

VERSIONS = Path(__file__).resolve().parents[2] / "alembic" / "versions"


def _load(prefix):
    path = next(VERSIONS.glob(f"{prefix}_*.py"))
    spec = importlib.util.spec_from_file_location(f"m_{prefix}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


STAGE18 = _load("c7f3a2d91e58")
VALUES = {key: value for key, _, _, value, *_ in STAGE18.RULE_VALUES}
TABLES = {
    key: VALUES[key] for key in ("classification.wfh_table.boys", "classification.wfh_table.girls")
}
# Column sums (-3, -2, median) computed by hand from the printed pages p.95-96 [PDF 86-87].
SUMS = {
    ("classification.wfh_table.boys", "length"): ("388.3", "420.0", "493.3"),
    ("classification.wfh_table.boys", "height"): ("747.0", "808.4", "952.3"),
    ("classification.wfh_table.girls", "length"): ("369.9", "401.7", "479.5"),
    ("classification.wfh_table.girls", "height"): ("728.5", "793.2", "946.7"),
}


@pytest.mark.parametrize("key", sorted(TABLES))
def test_annex14_tables_are_stored_as_printed(key):
    table = TABLES[key]
    validate_rule_value("table", table, None)
    assert tuple(table["columns"]) == TABLE_COLUMNS
    rows = table["rows"]
    assert len(rows) == 121
    assert [D(row[1]) for row in rows] == [D("55.0") + D("0.5") * step for step in range(121)]
    assert [row[0] for row in rows] == ["length"] * 60 + ["height"] * 61
    assert rows[59][1] == "84.5" and rows[60][1] == "85.0"
    for row in rows:
        assert all(isinstance(cell, str) for cell in row)
        assert D(row[2]) < D(row[3]) < D(row[4]), row
    for column in (2, 3, 4):
        values = [D(row[column]) for row in rows]
        assert values == sorted(values), (key, column)
    for position in ("length", "height"):
        part = [row for row in rows if row[0] == position]
        sums = tuple(str(sum(D(row[column]) for row in part)) for column in (2, 3, 4))
        assert sums == SUMS[(key, position)]
    assert len(parse_table(table)) == 121


@pytest.mark.parametrize(
    ("height", "rounded"),
    [
        ("80.0", "80.0"),
        ("80.1", "80.0"),
        ("80.2", "80.0"),
        ("80.3", "80.5"),
        ("80.4", "80.5"),
        ("80.5", "80.5"),
        ("80.6", "80.5"),
        ("80.7", "80.5"),
        ("80.8", "81.0"),
        ("80.9", "81.0"),
        ("80.44", "80.5"),
        ("80.25", "80.5"),
        ("80.24", "80.0"),
        ("80.75", "81.0"),
        ("80.74", "80.5"),
    ],
)
def test_height_rounds_to_tenths_then_nearest_half(height, rounded):
    assert round_height(D(height)) == D(rounded)


@pytest.mark.parametrize(
    ("sex", "height", "weight", "band", "row_cm", "position", "minus_3"),
    [
        ("male", "80.4", "7.9", "below_minus_3", "80.5", "length", "8.3"),
        ("female", "80.4", "7.9", "minus_3_to_minus_2", "80.5", "length", "7.9"),
        ("male", "84.7", "9.6", "minus_3_to_minus_2", "84.5", "length", "9.0"),
        ("male", "84.8", "9.6", "minus_3_to_minus_2", "85.0", "height", "9.2"),
        ("male", "55.0", "3.5", "below_minus_3", "55.0", "length", "3.6"),
        ("male", "54.8", "3.6", "minus_3_to_minus_2", "55.0", "length", "3.6"),
        ("female", "115.2", "20.7", "above_minus_2", "115.0", "height", "15.7"),
    ],
)
def test_examples_and_table_ends(sex, height, weight, band, row_cm, position, minus_3):
    result = lookup(TABLES, sex, D(height), D(weight))
    assert result.band == band and result.reason is None
    assert result.rounded_height_cm == D(row_cm)
    assert result.row.position == position and result.row.below_minus_3_kg == D(minus_3)


@pytest.mark.parametrize(
    ("weight", "band"),
    [
        ("8.2", "below_minus_3"),
        ("8.29", "below_minus_3"),
        ("8.3", "minus_3_to_minus_2"),
        ("8.9", "minus_3_to_minus_2"),
        ("8.99", "minus_3_to_minus_2"),
        ("9.0", "at_minus_2"),
        ("9.000", "at_minus_2"),
        ("9.01", "above_minus_2"),
        ("12.0", "above_minus_2"),
    ],
)
def test_each_band_and_each_limit(weight, band):
    # Boys 80.5 cm: < -3 is 8.3, < -2 is 9.0 (p.95).
    assert lookup(TABLES, "male", D("80.5"), D(weight)).band == band


@pytest.mark.parametrize(
    ("sex", "height", "weight", "reason"),
    [
        (None, "80.0", "8.0", "sex_missing"),
        ("unknown", "80.0", "8.0", "sex_missing"),
        ("male", "54.7", "3.0", "outside_table"),
        ("male", "115.3", "20.0", "outside_table"),
        ("female", "40.0", "2.0", "outside_table"),
        ("male", None, "8.0", "height_missing"),
        ("male", "80.0", None, "weight_missing"),
    ],
)
def test_no_band_without_sex_or_outside_the_table(sex, height, weight, reason):
    result = lookup(
        TABLES, sex, None if height is None else D(height), None if weight is None else D(weight)
    )
    assert result.band is None and result.reason == reason and result.row is None


def test_missing_or_misshaped_table_gives_no_rule_value():
    assert lookup({}, "male", D("80"), D("8")).reason == "no_rule_value"
    broken = {"classification.wfh_table.girls": {"columns": ["cm"], "rows": [["80"]]}}
    assert lookup(broken, "female", D("80"), D("8")).reason == "no_rule_value"
    # A changed printed value changes the result: no constant is used.
    edited = {
        key: {"columns": t["columns"], "rows": [list(r) for r in t["rows"]]}
        for key, t in TABLES.items()
    }
    row = next(r for r in edited["classification.wfh_table.boys"]["rows"] if r[1] == "80.5")
    row[2] = "7.8"
    assert lookup(edited, "male", D("80.4"), D("7.9")).band == "minus_3_to_minus_2"
