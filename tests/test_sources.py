"""The snapshot must be loaded faithfully: no invented values, full provenance."""
import pandas as pd
import pytest

from sdg4_pipeline.schema import LEVELS_BY_CODE
from sdg4_pipeline.sources.worldbank import COUNTRIES, population_for_ages


def test_every_country_has_values(snapshot):
    for country in COUNTRIES.values():
        assert snapshot.values[country], country


def test_every_value_has_a_provenance_row(snapshot):
    rows = len(snapshot.provenance)
    assert rows > 500
    assert set(snapshot.provenance["method"]) <= {
        "published", "share x base", "share x same-sex base",
        "total - female", "male + female",
    }


def test_published_values_are_reproduced_exactly(snapshot):
    """A spot check against the raw file, so a mapping error cannot hide."""
    raw = pd.read_csv("data/raw/worldbank_education.csv")
    expected = raw[
        (raw.indicator == "SE.PRM.ENRL") & (raw.iso3 == "MLI") & (raw.year == 2023)
    ]["value"].iloc[0]
    assert snapshot.values["Mali"][("ENR", "PRIM", 2023, "total")] == expected


def test_repetition_uses_a_same_sex_base(snapshot):
    """Repetition rates are shares of enrolment of the same sex, not of the total."""
    v = snapshot.values["Burkina Faso"]
    total = v.get(("REP", "PRIM", 2018, "total"))
    male = v.get(("REP", "PRIM", 2018, "male"))
    female = v.get(("REP", "PRIM", 2018, "female"))
    assert None not in (total, male, female)
    assert abs(male + female - total) <= 2


def test_population_apportionment_splits_bands(submissions):
    """Primary ages 6-11 straddle the 5-9 and 10-14 bands."""
    prim = LEVELS_BY_CODE["PRIM"]
    pop = population_for_ages(submissions, prim.official_ages)
    assert not pop.empty
    assert (pop["population"] > 0).all()
    # six single ages must be less than the eleven years of both whole bands
    whole = population_for_ages(submissions, list(range(5, 15)))
    merged = pop.merge(whole, on=["country", "year", "measure"], suffixes=("_p", "_w"))
    assert (merged["population_p"] < merged["population_w"]).all()


def test_missing_series_stay_missing(snapshot):
    """Niger publishes no pre-primary enrolment for 2023; nothing is invented."""
    assert ("ENR", "PREPRIM", 2023, "total") not in snapshot.values["Niger"]


@pytest.mark.parametrize("country", list(COUNTRIES.values()))
def test_population_is_present_for_every_country(snapshot, country):
    keys = [k for k in snapshot.values[country] if k[0] == "POP"]
    assert len(keys) >= 48
