"""Rules must fire on real inconsistencies and stay quiet otherwise."""
import pandas as pd
import pytest

from sdg4_pipeline.validation import (
    load_rules,
    quality_control_checklist,
    validate_all,
    validate_country,
)


@pytest.fixture(scope="module")
def findings(submissions, survey, snapshot):
    return validate_all(
        submissions,
        reference_years=survey.reference_years,
        reference=snapshot.reference,
    )


def test_rules_load_with_required_fields():
    for rule in load_rules():
        assert {"id", "check", "severity", "message"} <= set(rule)
        assert rule["severity"] in {"error", "warning", "info"}


def test_rule_ids_are_unique():
    ids = [r["id"] for r in load_rules()]
    assert len(ids) == len(set(ids))


def test_ghana_2021_out_of_school_split_is_flagged(findings):
    """427,902 girls + 427,311 boys against a published total of 472,753.

    A real inconsistency in the source series, and the reason the Ghana
    submission is blocked.
    """
    hit = findings[
        (findings["country"] == "Ghana") & (findings["rule_id"] == "V010")
        & (findings["block"] == "OOS") & (findings["year"] == 2021)
    ]
    assert len(hit) == 1
    assert hit.iloc[0]["observed"] == 472753
    assert hit.iloc[0]["expected"] == 855213


def test_only_ghana_is_blocked(findings, submissions):
    checklist = quality_control_checklist(findings, submissions["country"].unique())
    blocked = set(checklist[checklist["status"] == "blocked"]["country"])
    assert blocked == {"Ghana"}


def test_sparse_source_produces_missing_data_warnings(findings):
    assert (findings["rule_id"] == "V070").sum() > 0
    assert (findings[findings["rule_id"] == "V070"]["severity"] == "warning").all()


def test_volatile_series_are_flagged(findings):
    """Ghana's out-of-school count nearly doubles between 2019 and 2020."""
    hit = findings[
        (findings["country"] == "Ghana") & (findings["rule_id"] == "V040")
        & (findings["block"] == "OOS") & (findings["year"] == 2020)
    ]
    assert not hit.empty


def test_computed_ratio_agrees_with_the_published_one(findings):
    """V080 compares our gross ratio with the source's; it should not fire."""
    assert (findings["rule_id"] == "V080").sum() == 0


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
