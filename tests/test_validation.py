"""Each rule must fire on the defect it exists to catch, and stay quiet otherwise."""
import pandas as pd
import pytest

from sdg4_pipeline.synth import DEFECTS
from sdg4_pipeline.validation import (
    load_rules,
    quality_control_checklist,
    validate_all,
    validate_country,
)


@pytest.fixture(scope="module")
def findings(submissions, survey):
    return validate_all(submissions, reference_years=survey.reference_years)


def test_rules_load_with_required_fields():
    for rule in load_rules():
        assert {"id", "check", "severity", "message"} <= set(rule)
        assert rule["severity"] in {"error", "warning", "info"}


def test_rule_ids_are_unique():
    ids = [r["id"] for r in load_rules()]
    assert len(ids) == len(set(ids))


def test_clean_countries_have_no_errors(findings):
    clean = set(findings[findings["severity"] == "error"]["country"])
    assert "Mali" not in clean
    assert "Senegal" not in clean


@pytest.mark.parametrize(
    "country,rule_id",
    [("Niger", "V010"), ("Burkina Faso", "V020"), ("Côte d'Ivoire", "V040"), ("Ghana", "V001")],
)
def test_injected_defect_is_detected(findings, country, rule_id):
    hit = findings[(findings["country"] == country) & (findings["rule_id"] == rule_id)]
    assert not hit.empty, f"{rule_id} did not fire for {country} ({DEFECTS[country]})"


def test_checklist_blocks_countries_with_errors(findings, submissions):
    countries = submissions["country"].unique()
    checklist = quality_control_checklist(findings, countries)
    assert set(checklist["status"]) <= {"blocked", "review", "cleared"}
    blocked = set(checklist[checklist["status"] == "blocked"]["country"])
    assert "Niger" in blocked
    assert "Mali" not in blocked


def test_negative_values_always_flagged(submissions, survey):
    data = submissions.copy()
    data.loc[data.index[0], "value"] = -1
    country = data.loc[data.index[0], "country"]
    out = validate_country(data, country, reference_years=survey.reference_years)
    assert (out["rule_id"] == "V001").any()


def test_findings_schema_is_stable(findings):
    assert isinstance(findings, pd.DataFrame)
    for column in ("country", "rule_id", "severity", "message"):
        assert column in findings.columns
