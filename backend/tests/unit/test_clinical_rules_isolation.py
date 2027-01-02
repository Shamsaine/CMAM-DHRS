"""Stage 14-15: rule value shapes, module isolation and the HIV/assessment contract."""

import ast
import hashlib
import importlib.util
from pathlib import Path

import pytest

from cmam_dhrs.modules.clinical_rules.schemas import RuleSetCreate, validate_rule_value
from cmam_dhrs.modules.otp.assessment_schemas import OtpAssessmentView, OtpAssessmentViewWithHiv
from cmam_dhrs.modules.otp.hiv import HIV_ASSESSMENT_FIELDS, HIV_MEDICATION_CODES

SRC = Path(__file__).resolve().parents[2] / "src" / "cmam_dhrs"
REPO = Path(__file__).resolve().parents[3]
# Only the API router (to serve the endpoints) and the metadata registry (so Alembic sees the
# tables) may import the clinical_rules package.
ALLOWED_IMPORTERS = {"api/v1/router.py", "db/metadata.py"}
# Stage 15: exactly one workflow module may read rule values, and only through one narrow,
# display-only function (hints next to the OTP exit and readmission forms).
DISPLAY_CONSUMER = "modules/otp/guidance.py"
DISPLAY_MODULE = "cmam_dhrs.modules.clinical_rules.display"
DISPLAY_FUNCTION = "get_values_for_display"
# Stage 18: exactly one more module may read rule values, through its own narrow function, to
# compare a child's recorded data with them (advisory warnings, decision register P31-P46).
EVALUATION_CONSUMER = "modules/otp/warning_service.py"
EVALUATION_MODULE = "cmam_dhrs.modules.clinical_rules.evaluation"
EVALUATION_FUNCTION = "get_values_for_evaluation"
# Stage 20: exactly one more, the monthly report's targets, sending days and carton size
# (decision register P71, P73, P80), through the same evaluation function.
REPORT_CONSUMER = "modules/reports/targets.py"
CONSUMERS = {
    DISPLAY_CONSUMER: (DISPLAY_MODULE, (DISPLAY_FUNCTION,)),
    EVALUATION_CONSUMER: (EVALUATION_MODULE, (EVALUATION_FUNCTION,)),
    REPORT_CONSUMER: (EVALUATION_MODULE, (EVALUATION_FUNCTION,)),
}
RULE_TABLE_NAMES = ("clinical_rule_values", "clinical_rule_sets", "ClinicalRuleValue")


@pytest.mark.parametrize(
    ("value_type", "value", "unit"),
    [
        ("integer", 3, None),
        ("decimal", "-2.5", "z_score"),
        ("boolean", True, None),
        ("text", "WHO Child Growth Standards (2006)", None),
        ("duration", 12, "weeks"),
        ("comparison", {"operator": "<", "value": 115}, "mm"),
        ("comparison", {"operator": ">=", "value": "-3"}, "z_score"),
        ("range", {"min": 115, "max": 125, "min_inclusive": True, "max_inclusive": False}, "mm"),
        ("range", {"min": None, "max": "-2", "min_inclusive": False, "max_inclusive": False}, None),
        ("table", {"columns": ["a", "b"], "rows": [["x", 1], ["y", None]]}, None),
    ],
)
def test_valid_rule_values(value_type, value, unit):
    validate_rule_value(value_type, value, unit)


@pytest.mark.parametrize(
    ("value_type", "value", "unit"),
    [
        ("integer", True, None),
        ("integer", "3", None),
        ("decimal", 2.5, None),
        ("decimal", "1e3", None),
        ("boolean", "true", None),
        ("boolean", True, "mm"),
        ("text", "  ", None),
        ("duration", 2, None),
        ("duration", 2, "fortnights"),
        ("duration", -1, "weeks"),
        ("comparison", {"operator": "!=", "value": 1}, None),
        ("comparison", {"operator": "<", "value": 1.5}, None),
        ("comparison", {"operator": "<"}, None),
        ("range", {"min": 2, "max": 1, "min_inclusive": True, "max_inclusive": True}, None),
        ("range", {"min": None, "max": None, "min_inclusive": True, "max_inclusive": True}, None),
        ("range", {"min": 1, "max": 2}, None),
        ("range", {"min": 1, "max": 2, "min_inclusive": "yes", "max_inclusive": True}, None),
        ("table", {"columns": [], "rows": [[]]}, None),
        ("table", {"columns": ["a", "a"], "rows": [[1, 2]]}, None),
        ("table", {"columns": ["a"], "rows": []}, None),
        ("table", {"columns": ["a"], "rows": [[{"nested": 1}]]}, None),
    ],
)
def test_invalid_rule_values(value_type, value, unit):
    with pytest.raises(ValueError):
        validate_rule_value(value_type, value, unit)


def test_seed_values_match_their_declared_types():
    path = next((SRC.parents[1] / "alembic" / "versions").glob("5e7c2a91d4f3_*.py"))
    spec = importlib.util.spec_from_file_location("stage14_seed", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    keys = set()
    for key, component, value_type, value, unit, location, _ in migration.RULE_VALUES:
        validate_rule_value(value_type, value, unit)
        assert location and key not in keys
        assert component in (None, "outpatient_care")
        keys.add(key)
    assert migration._source_reference("Table 3.1") == "2010 guideline, Table 3.1"
    # The same shapes are accepted through the API schema (component scoping included).
    RuleSetCreate(
        code="shape_check",
        family_code="shape",
        name="Shape check",
        effective_from="2027-01-01",
        values=[
            {
                "rule_key": key,
                "component_code": component,
                "value_type": value_type,
                "value": value,
                "unit": unit,
                "source_reference": migration._source_reference(location),
            }
            for key, component, value_type, value, unit, location, _ in migration.RULE_VALUES
        ],
    )


def _clinical_rules_imports(source):
    """(module, imported names) of every import statement that touches clinical_rules."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            if any("clinical_rules" in name for name in names):
                found.append((node.module, tuple(a.name for a in node.names)))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if "clinical_rules" in alias.name:
                    found.append((alias.name, ()))
    return found


def test_no_module_outside_clinical_rules_imports_or_reads_rule_values():
    offenders = []
    consumers = {}
    reader_modules = {module for module, _ in CONSUMERS.values()}
    for path in SRC.rglob("*.py"):
        relative = path.relative_to(SRC).as_posix()
        if relative.startswith("modules/clinical_rules/"):
            continue
        source = path.read_text(encoding="utf-8")
        for module, names in _clinical_rules_imports(source):
            if module in reader_modules:
                consumers.setdefault(module, set()).add(relative)
            if relative in CONSUMERS:
                if (module, names) != CONSUMERS[relative]:
                    offenders.append(relative)
            elif relative not in ALLOWED_IMPORTERS or module in reader_modules:
                offenders.append(relative)
        if any(name in source for name in RULE_TABLE_NAMES):
            offenders.append(relative)
    assert offenders == []
    # Exactly three consumers: the display read, and the evaluation read for the warnings and
    # the monthly report.
    assert consumers == {
        DISPLAY_MODULE: {DISPLAY_CONSUMER},
        EVALUATION_MODULE: {EVALUATION_CONSUMER, REPORT_CONSUMER},
    }


@pytest.mark.parametrize(
    ("relative", "source", "allowed"),
    [
        (DISPLAY_CONSUMER, f"from {DISPLAY_MODULE} import {DISPLAY_FUNCTION}\n", True),
        (DISPLAY_CONSUMER, f"from {DISPLAY_MODULE} import DisplayRuleSet\n", False),
        (DISPLAY_CONSUMER, "from cmam_dhrs.modules.clinical_rules.models import X\n", False),
        (DISPLAY_CONSUMER, "import cmam_dhrs.modules.clinical_rules.display\n", False),
        ("modules/otp/exits.py", f"from {DISPLAY_MODULE} import {DISPLAY_FUNCTION}\n", False),
    ],
)
def test_display_consumer_rule_is_exact(relative, source, allowed):
    imports = _clinical_rules_imports(source)
    ok = all(CONSUMERS.get(relative) == (module, names) for module, names in imports)
    assert ok is allowed


@pytest.mark.parametrize(
    ("relative", "source", "allowed"),
    [
        (EVALUATION_CONSUMER, f"from {EVALUATION_MODULE} import {EVALUATION_FUNCTION}\n", True),
        (EVALUATION_CONSUMER, f"from {DISPLAY_MODULE} import {DISPLAY_FUNCTION}\n", False),
        (DISPLAY_CONSUMER, f"from {EVALUATION_MODULE} import {EVALUATION_FUNCTION}\n", False),
        (EVALUATION_CONSUMER, f"from {EVALUATION_MODULE} import EvaluationRuleSet\n", False),
        (
            "modules/otp/warning_checks.py",
            f"from {EVALUATION_MODULE} import {EVALUATION_FUNCTION}\n",
            False,
        ),
        (
            "modules/otp/visits.py",
            f"from {EVALUATION_MODULE} import {EVALUATION_FUNCTION}\n",
            False,
        ),
        (REPORT_CONSUMER, f"from {EVALUATION_MODULE} import {EVALUATION_FUNCTION}\n", True),
        (REPORT_CONSUMER, f"from {DISPLAY_MODULE} import {DISPLAY_FUNCTION}\n", False),
        (REPORT_CONSUMER, f"from {EVALUATION_MODULE} import EvaluationRuleSet\n", False),
        (
            "modules/reports/service.py",
            f"from {EVALUATION_MODULE} import {EVALUATION_FUNCTION}\n",
            False,
        ),
    ],
)
def test_evaluation_consumer_rule_is_exact(relative, source, allowed):
    imports = _clinical_rules_imports(source)
    ok = all(CONSUMERS.get(relative) == (module, names) for module, names in imports)
    assert ok is allowed


def test_hiv_fields_are_only_on_the_gated_view():
    hidden = set(OtpAssessmentView.model_fields)
    visible = set(OtpAssessmentViewWithHiv.model_fields)
    gated = {"hiv_test_date", "hiv_test_result", "on_art", "on_cotrimoxazole_prophylaxis"}
    assert not gated & hidden and gated <= visible
    assert "on_tb_therapy" in hidden
    assert OtpAssessmentView.model_config["extra"] == "forbid"
    assert set(HIV_ASSESSMENT_FIELDS) == {
        "hiv_test_date",
        "hiv_test_result_code",
        "on_art",
        "on_cotrimoxazole_prophylaxis",
    }
    assert HIV_MEDICATION_CODES == {"art", "cotrimoxazole_prophylaxis"}


def test_nigerian_sources_are_registered_with_checksums():
    sources = REPO / "docs" / "source_forms"
    index = (sources / "README.md").read_text(encoding="utf-8")
    for name, digest in {
        "NG-FMoH-CMAM-National-Operational-Guidelines-2010.pdf": (
            "298907cfcc273cebbe537c14b358fd320762b65af6922d3214c9bd62e5494ab0"
        ),
        "NG-FMoH-Inpatient-SAM-Guidelines-2016.pdf": (
            "3763a7eba82d57d75e7c3c8c9ce0a45bcb4aa82f6d5008d8ca04b8f3a8a1ceb2"
        ),
        "NG-NE-Simplified-Approaches-SOP-2022.pdf": (
            "84d06da4d5e8ba6257f569c9e2202483362f313bc954879c1b3fa31c56e5b482"
        ),
    }.items():
        assert hashlib.sha256((sources / name).read_bytes()).hexdigest() == digest
        assert name in index and digest in index
    mapping = (sources / "NG-OTP-Card-Annex6-mapping.md").read_text(encoding="utf-8")
    for label in ("R = Recovered", "R = Refused inpatient care", "ng_fmoh_2010_annex6_otp_card"):
        assert label in mapping
