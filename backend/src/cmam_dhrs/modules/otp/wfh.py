"""Weight-for-height band from the printed guideline table (Stage 18, decision register P32-P34).

Pure functions, no database access. Shared by ``GET /api/v1/otp/weight-for-height`` and the OTP
warnings, so both read a child's band the same way.

- The table is the rule value ``classification.wfh_table.boys`` or ``.girls`` (2010 Annex 14,
  p.95-96 [PDF 86-87]) of the rule set in force, chosen by the child's recorded sex. No sex, no
  band: a sex is never assumed.
- The height is rounded to 0.1 cm (half up), then to the nearest 0.5 cm as in the 2016 inpatient
  guideline p.11 [PDF 21]: .1 and .2 down, .3 and .4 up to .5, .6 and .7 down to .5, .8 and .9
  up (the 2010 guideline gives no rule; P34).
- The rounded height selects the printed row; up to 84.5 cm the table assumes the child was
  lying down (length), from 85 cm standing (height). The card does not record the position, so
  the position the table assumes is returned. Outside the printed rows there is no band: nothing
  is extrapolated.
- Bands: ``below_minus_3`` (weight strictly below the "< -3" column), ``minus_3_to_minus_2``
  (from the "< -3" value up to, not including, the "< -2" value), ``at_minus_2`` (equal to the
  "< -2" value) and ``above_minus_2`` (strictly above it).

No numeric z-score is calculated (P32), and nothing is written: the band is never stored in
``wfh_value``, ``wfh_reference_standard`` is not changed and ``admission_criterion_wfh`` is not
ticked.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

HEIGHT_PRECISION = Decimal("0.1")
HEIGHT_STEP = Decimal("0.5")
TABLE_KEYS = {"male": "classification.wfh_table.boys", "female": "classification.wfh_table.girls"}
TABLE_COLUMNS = ("position", "cm", "below_minus_3_kg", "below_minus_2_kg", "median_kg")
POSITIONS = ("length", "height")
BANDS = ("below_minus_3", "minus_3_to_minus_2", "at_minus_2", "above_minus_2")


class TableUnusable(ValueError):
    """The rule value does not have the expected table shape."""


@dataclass(frozen=True)
class WfhRow:
    position: str
    cm: Decimal
    below_minus_3_kg: Decimal
    below_minus_2_kg: Decimal
    median_kg: Decimal


@dataclass(frozen=True)
class WfhResult:
    """``band`` is None with a ``reason`` when no band can be read."""

    band: str | None
    reason: str | None
    rounded_height_cm: Decimal | None
    row: WfhRow | None
    table_key: str | None


def round_height(height_cm: Decimal) -> Decimal:
    """0.1 cm half up, then the nearest 0.5 cm (P34)."""
    tenths = Decimal(height_cm).quantize(HEIGHT_PRECISION, rounding=ROUND_HALF_UP)
    steps = (tenths / HEIGHT_STEP).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return (steps * HEIGHT_STEP).quantize(HEIGHT_PRECISION)


def parse_table(value) -> dict[Decimal, WfhRow]:
    """Rows of a ``table`` rule value, by cm. Raises TableUnusable on any other shape."""
    if not isinstance(value, dict) or tuple(value.get("columns") or ()) != TABLE_COLUMNS:
        raise TableUnusable("unexpected columns")
    rows = {}
    for cells in value.get("rows") or ():
        if not isinstance(cells, list) or len(cells) != len(TABLE_COLUMNS):
            raise TableUnusable("unexpected row")
        position, *numbers = cells
        if position not in POSITIONS or not all(isinstance(cell, str) for cell in numbers):
            raise TableUnusable("unexpected cell")
        try:
            cm, minus_3, minus_2, median = (Decimal(cell) for cell in numbers)
        except InvalidOperation as error:
            raise TableUnusable("unexpected number") from error
        if cm in rows:
            raise TableUnusable("duplicate row")
        rows[cm] = WfhRow(position, cm, minus_3, minus_2, median)
    if not rows:
        raise TableUnusable("empty table")
    return rows


def band_of(weight_kg: Decimal, row: WfhRow) -> str:
    if weight_kg < row.below_minus_3_kg:
        return "below_minus_3"
    if weight_kg < row.below_minus_2_kg:
        return "minus_3_to_minus_2"
    if weight_kg == row.below_minus_2_kg:
        return "at_minus_2"
    return "above_minus_2"


def lookup(tables, sex: str | None, height_cm, weight_kg) -> WfhResult:
    """The printed band for one measurement.

    ``tables`` maps a table rule key to its rule value (``None`` or absent when the rule set in
    force has no such value). Reasons: ``sex_missing``, ``height_missing``, ``weight_missing``,
    ``no_rule_value`` and ``outside_table``.
    """
    if sex not in TABLE_KEYS:
        return WfhResult(None, "sex_missing", None, None, None)
    key = TABLE_KEYS[sex]
    if height_cm is None:
        return WfhResult(None, "height_missing", None, None, key)
    rounded = round_height(Decimal(height_cm))
    if weight_kg is None:
        return WfhResult(None, "weight_missing", rounded, None, key)
    try:
        rows = parse_table(tables.get(key))
    except TableUnusable:
        return WfhResult(None, "no_rule_value", rounded, None, key)
    row = rows.get(rounded)
    if row is None:
        return WfhResult(None, "outside_table", rounded, None, key)
    return WfhResult(band_of(Decimal(weight_kg), row), None, rounded, row, key)
