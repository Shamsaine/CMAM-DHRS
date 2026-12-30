"""Stage 18 static checks: no threshold in code, no HIV data, no reverse imports (P31-P46)."""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "cmam_dhrs"
OTP = SRC / "modules" / "otp"
# Modules that compare recorded data with guideline values. Input bounds in warning_schemas.py
# (for example a height of at most 300 cm) are request validation, not guideline thresholds.
CHECK_MODULES = ("wfh.py", "warning_checks.py", "warning_service.py")
WARNING_MODULES = ("wfh", "warning_checks", "warning_service", "warning_schemas", "warning_router")
# Named module-level constants that may hold a literal: unit conversions and rounding steps.
NAMED_CONSTANTS = {
    "GRAMS_PER_KG": 1000,
    "DAYS_PER_WEEK": 7,
    "MONTHS_PER_YEAR": 12,
    "HEIGHT_PRECISION": "0.1",
    "HEIGHT_STEP": "0.5",
    "WEIGHT_PRECISION": "0.1",
    "GAIN_PRECISION": "0.1",
    "WFH_AGREEMENT": "0.05",
}


def _named_constant_nodes(tree):
    allowed = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in NAMED_CONSTANTS:
                allowed.update(id(child) for child in ast.walk(node.value))
    return allowed


@pytest.mark.parametrize("name", CHECK_MODULES)
def test_no_threshold_literal_in_the_check_modules(name):
    tree = ast.parse((OTP / name).read_text(encoding="utf-8"))
    allowed = _named_constant_nodes(tree)
    offenders = []
    for node in ast.walk(tree):
        if id(node) in allowed or not isinstance(node, ast.Constant):
            continue
        value = node.value
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, int | float) and value not in (0, 1):
            offenders.append(value)
    # A Decimal("...") built from a number written as text is a literal threshold too.
    for node in ast.walk(tree):
        if (
            id(node) not in allowed
            and isinstance(node, ast.Call)
            and getattr(node.func, "id", None) in ("Decimal", "D")
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            offenders.append(node.args[0].value)
    assert offenders == [], (name, offenders)
    source = (OTP / name).read_text(encoding="utf-8")
    assert "timedelta" not in source and "relativedelta" not in source


def test_named_constants_hold_only_conversions_and_rounding_steps():
    for name in CHECK_MODULES:
        tree = ast.parse((OTP / name).read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                key = node.targets[0].id
                if key in NAMED_CONSTANTS:
                    literal = next(
                        n.value for n in ast.walk(node.value) if isinstance(n, ast.Constant)
                    )
                    assert literal == NAMED_CONSTANTS[key], (name, key)


@pytest.mark.parametrize("name", (*CHECK_MODULES, "warning_schemas.py", "warning_router.py"))
def test_warning_code_never_reads_hiv_data(name):
    source = (OTP / name).read_text(encoding="utf-8")
    code = ast.unparse(ast.parse(source))  # without comments; docstrings remain as strings
    tree = ast.parse(source)
    identifiers = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)
    }
    for forbidden in (
        "hiv_test_date",
        "hiv_test_result_id",
        "hiv_test_result",
        "on_art",
        "on_cotrimoxazole_prophylaxis",
        "can_read_hiv",
        "HIV_PERMISSION",
        "HIV_ASSESSMENT_FIELDS",
        "HIV_MEDICATION_CODES",
    ):
        assert forbidden not in identifiers, (name, forbidden)
    assert "otp.hiv_status.read" not in code


def test_earlier_workflows_do_not_import_the_warnings():
    paths = [
        OTP / name
        for name in (
            "attendance.py",
            "defaulters.py",
            "home_visits.py",
            "home_visit_router.py",
            "exits.py",
            "exit_router.py",
            "visits.py",
            "visit_router.py",
            "service.py",
            "router.py",
            "assessments.py",
            "treatments.py",
            "guidance.py",
        )
    ] + list((SRC / "modules" / "transfers").glob("*.py"))
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules = []
            if isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            elif isinstance(node, ast.Import):
                modules = [a.name for a in node.names]
            for module in modules:
                assert not any(module.endswith(f"otp.{w}") for w in WARNING_MODULES), (path, module)


def test_warning_service_writes_nothing():
    source = (OTP / "warning_service.py").read_text(encoding="utf-8")
    for forbidden in (
        ".add(",
        ".add_all(",
        ".delete(",
        "insert(",
        "update(",
        ".flush(",
        "record_event",
        "AuditService",
        "logger",
        "logging",
        "print(",
    ):
        assert forbidden not in source, forbidden
