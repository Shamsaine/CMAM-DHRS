from datetime import timedelta

import pytest
from pydantic import ValidationError

from cmam_dhrs.db.metadata import target_metadata
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import Page, PaginationParams


def test_pagination_bounds():
    assert PaginationParams(page=3, page_size=10).offset == 20
    with pytest.raises(ValidationError):
        PaginationParams(page_size=101)
    assert Page[int](items=[1], total=1, page=1, page_size=25).items == [1]


def test_utc_and_no_premature_schema():
    assert utc_now().utcoffset() == timedelta(0)
    assert set(target_metadata.tables) == {
        "user_accounts",
        "auth_sessions",
        "auth_one_time_tokens",
        "staff_profiles",
        "permissions",
        "roles",
        "role_permissions",
        "global_role_assignments",
        "locations",
        "location_role_assignments",
        "audit_events",
        "reference_sets",
        "reference_values",
        "patients",
        "caregivers",
        "patient_caregivers",
        "programme_components",
        "cmam_episodes",
        "component_enrollments",
        "component_transfers",
        "component_transfer_reasons",
        "sfp_admissions",
        "sfp_follow_up_visits",
        "sfp_intervention_records",
        "sfp_ration_issues",
        "sfp_exit_records",
        "otp_admissions",
        "otp_follow_up_visits",
        "otp_admission_assessments",
        "otp_treatment_records",
        "otp_exit_records",
        "otp_home_visits",
        "otp_home_visit_reasons",
        "otp_home_visit_absence_reasons",
        "otp_exit_follow_up_reports",
        "clinical_rule_sets",
        "clinical_rule_values",
    }
