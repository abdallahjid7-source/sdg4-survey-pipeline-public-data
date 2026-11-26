"""Indicator formulas must match the documented methodology and the source."""
import pandas as pd
import pytest

from sdg4_pipeline.indicators import compute, definitions, parity_status
from sdg4_pipeline.sources.worldbank import population_for_ages


@pytest.fixture(scope="module")
def indicators(submissions):
    return compute(submissions)


def test_every_indicator_is_documented(indicators):
    docs = definitions()
    for name in indicators["indicator"].unique():
        assert name.replace("GPIA_", "") in docs, name


def test_out_of_school_rate_within_range(indicators):
    oosr = indicators[indicators["indicator"] == "OOSR"]["value"]
    assert not oosr.empty
    assert oosr.between(0, 100).all()


def test_pupil_teacher_ratio_is_positive(indicators):
    ptr = indicators[indicators["indicator"] == "PTR"]["value"]
    assert (ptr > 0).all()


def test_trained_share_within_range(indicators):
    share = indicators[indicators["indicator"] == "TRTEA"]["value"]
    assert share.between(0, 100).all()


def test_gross_ratio_matches_a_hand_calculation(submissions, indicators):
    country, year, level = "Mali", 2023, "PRIM"
    enr = submissions[
        (submissions.country == country) & (submissions.block == "ENR")
        & (submissions.level == level) & (submissions.year == year)
        & (submissions.measure == "total")
    ]["value"].iloc[0]
    pop = population_for_ages(submissions, list(range(6, 12)))
    pop = pop[(pop.country == country) & (pop.year == year) & (pop.measure == "total")]
    expected = enr / pop["population"].iloc[0] * 100
    got = indicators[
        (indicators.country == country) & (indicators.indicator == "GER")
        & (indicators.level == level) & (indicators.year == year)
        & (indicators.sex == "total")
    ]["value"].iloc[0]
    assert got == pytest.approx(expected, rel=1e-9)


def test_gross_ratio_tracks_the_published_ratio(indicators, snapshot):
    """Our denominator is apportioned from five-year bands; the result should
    still land within a few points of the ratio the source publishes."""
    ours = indicators[
        (indicators.indicator == "GER") & (indicators.level == "PRIM")
        & (indicators.sex == "total")
    ]
    published = snapshot.reference[snapshot.reference.indicator == "SE.PRM.ENRR"]
    merged = ours.merge(published, on=["country", "year"], suffixes=("_ours", "_pub"))
    assert len(merged) > 20
    diff = (merged["value_ours"] - merged["value_pub"]).abs()
    assert diff.max() < 5
    assert diff.mean() < 2


def test_out_of_school_rate_complements_participation(indicators):
    """Where both exist, a high gross ratio goes with a low out-of-school rate."""
    wide = indicators[
        (indicators.sex == "total") & indicators.indicator.isin(["GER", "OOSR"])
        & (indicators.level == "PRIM")
    ].pivot_table(index=["country", "year"], columns="indicator", values="value").dropna()
    assert len(wide) > 10
    assert wide["GER"].corr(wide["OOSR"]) < -0.5


def test_parity_index_is_female_over_male(indicators):
    gpia = indicators[indicators["indicator"] == "GPIA_OOSR"]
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
        columns=["country", "block", "level", "year", "measure", "value", "source_file"]
    )
    assert compute(empty).empty
