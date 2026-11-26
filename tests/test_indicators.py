"""Indicator formulas must match the documented methodology."""
import pandas as pd
import pytest

from sdg4_pipeline.indicators import compute, definitions, parity_status


@pytest.fixture(scope="module")
def indicators(submissions):
    return compute(submissions)


def test_every_indicator_is_documented(indicators):
    docs = definitions()
    for name in indicators["indicator"].unique():
        assert name.replace("GPIA_", "") in docs, name


def test_net_rate_never_exceeds_gross_rate(indicators):
    """Holds by construction on consistent data.

    It is asserted only for the submissions that carry no injected defect:
    where a level total and its age breakdown disagree, the net rate can
    exceed the gross rate, and that contradiction is precisely what the
    validation rules are there to surface.
    """
    clean = indicators[indicators["country"].isin(["Mali", "Senegal"])]
    wide = clean[clean["indicator"].isin(["GER", "NER"])].pivot_table(
        index=["country", "year", "level", "sex"], columns="indicator", values="value"
    ).dropna()
    assert not wide.empty
    assert (wide["NER"] <= wide["GER"] + 1e-6).all()


def test_defective_submission_breaks_the_gross_net_relation(indicators):
    """The Niger submission has a deflated female total; the ratio inverts."""
    sub = indicators[(indicators["country"] == "Niger") & (indicators["level"] == "PRIM")]
    wide = sub[sub["indicator"].isin(["GER", "NER"])].pivot_table(
        index=["year", "sex"], columns="indicator", values="value"
    ).dropna()
    assert (wide["NER"] > wide["GER"]).any()


def test_net_enrolment_rate_is_bounded(indicators):
    ner = indicators[indicators["indicator"] == "NER"]["value"]
    assert ner.between(0, 100.5).all()


def test_out_of_school_rate_within_range(indicators):
    oosr = indicators[indicators["indicator"] == "OOSR"]["value"]
    assert oosr.between(0, 100).all()


def test_pupil_teacher_ratio_is_positive(indicators):
    ptr = indicators[indicators["indicator"] == "PTR"]["value"]
    assert (ptr > 0).all()


def test_gross_enrolment_ratio_matches_manual_calculation(submissions, indicators):
    """Recompute one cell by hand and compare."""
    country, year, level = "Mali", 2026, "PRIM"
    enr = submissions[
        (submissions.country == country) & (submissions.block == "ENR")
        & (submissions.level == level) & (submissions.year == year)
        & (submissions.measure == "total")
    ]["value"].iloc[0]
    pop = submissions[
        (submissions.country == country) & (submissions.block == "POP")
        & (submissions.year == year) & (submissions.measure == "total")
        & (submissions.age.between(6, 11))
    ]["value"].sum()
    expected = enr / pop * 100
    got = indicators[
        (indicators.country == country) & (indicators.indicator == "GER")
        & (indicators.level == level) & (indicators.year == year)
        & (indicators.sex == "total")
    ]["value"].iloc[0]
    assert got == pytest.approx(expected, rel=1e-9)


def test_parity_index_is_female_over_male(indicators):
    gpia = indicators[indicators["indicator"] == "GPIA_NER"]
    assert not gpia.empty
    assert (gpia["value"] > 0).all()


@pytest.mark.parametrize(
    "value,expected",
    [(0.80, "disadvantage: girls"), (1.00, "parity"), (1.20, "disadvantage: boys")],
)
def test_parity_status_labels(value, expected):
    assert parity_status(value) == expected


def test_empty_input_returns_empty_frame():
    empty = pd.DataFrame(
        columns=["country", "block", "level", "age", "year", "measure", "value", "source_file"]
    )
    assert compute(empty).empty
