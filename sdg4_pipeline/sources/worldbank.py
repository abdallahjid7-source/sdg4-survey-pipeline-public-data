"""Build country submissions from the World Bank Open Data snapshot.

The snapshot in ``data/raw/`` holds the series exactly as the World Bank API
returned them: the ``SE.*`` education series originate from the UNESCO
Institute for Statistics, the ``SP.POP.*`` population series from the United
Nations World Population Prospects. Nothing here invents a value. Two
transformations are applied, both reversible arithmetic on published numbers
and both recorded in the provenance table this module returns:

1. a published percentage is multiplied by its published base to recover a
   count (female enrolment from the female share, for instance);
2. a five-year population band is split into single ages by assuming the
   band is evenly distributed, which is needed because official school-age
   ranges (6-11 for primary) straddle the published bands.

Where a series is simply not published for a country and year, the cell stays
empty. Those gaps are real, and the validation rules are meant to see them.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pandas as pd

from ..schema import AGE_BANDS, BANDS_BY_CODE, LEVELS_BY_CODE

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "raw"

COUNTRIES: dict[str, str] = {
    "BFA": "Burkina Faso",
    "CIV": "Côte d'Ivoire",
    "GHA": "Ghana",
    "MLI": "Mali",
    "NER": "Niger",
    "SEN": "Senegal",
}

#: Series that map straight onto a (block, level, measure) cell.
DIRECT: dict[str, tuple[str, str, str]] = {
    "SE.PRE.ENRL": ("ENR", "PREPRIM", "total"),
    "SE.PRM.ENRL": ("ENR", "PRIM", "total"),
    "SE.SEC.ENRL": ("ENR", "SEC", "total"),
    "SE.PRE.TCHR": ("TEACH", "PREPRIM", "total"),
    "SE.PRM.TCHR": ("TEACH", "PRIM", "total"),
    "SE.SEC.TCHR": ("TEACH", "SEC", "total"),
    "SE.PRM.UNER": ("OOS", "PRIM", "total"),
    "SE.PRM.UNER.FE": ("OOS", "PRIM", "female"),
    "SE.PRM.UNER.MA": ("OOS", "PRIM", "male"),
}

#: Series published as a share of a base series: (share, base) -> cell.
SHARES: dict[str, tuple[str, tuple[str, str, str]]] = {
    "SE.PRM.ENRL.FE.ZS": ("SE.PRM.ENRL", ("ENR", "PRIM", "female")),
    "SE.SEC.ENRL.FE.ZS": ("SE.SEC.ENRL", ("ENR", "SEC", "female")),
    "SE.PRE.TCHR.FE.ZS": ("SE.PRE.TCHR", ("TEACH", "PREPRIM", "female")),
    "SE.PRM.TCHR.FE.ZS": ("SE.PRM.TCHR", ("TEACH", "PRIM", "female")),
    "SE.SEC.TCHR.FE.ZS": ("SE.SEC.TCHR", ("TEACH", "SEC", "female")),
    "SE.PRE.TCAQ.ZS": ("SE.PRE.TCHR", ("TEACH", "PREPRIM", "trained_total")),
    "SE.PRM.TCAQ.ZS": ("SE.PRM.TCHR", ("TEACH", "PRIM", "trained_total")),
    "SE.SEC.TCAQ.ZS": ("SE.SEC.TCHR", ("TEACH", "SEC", "trained_total")),
    "SE.PRM.REPT.ZS": ("SE.PRM.ENRL", ("REP", "PRIM", "total")),
}

#: Repetition rates are published as a share of enrolment *of the same sex*,
#: so their base is a derived cell rather than another published series.
SEX_SPECIFIC_SHARES: dict[str, tuple[tuple, tuple]] = {
    "SE.PRM.REPT.FE.ZS": (("ENR", "PRIM", "female"), ("REP", "PRIM", "female")),
    "SE.PRM.REPT.MA.ZS": (("ENR", "PRIM", "male"), ("REP", "PRIM", "male")),
}

#: Population bands published as a share of the male/female population.
POP_SHARES: dict[str, tuple[str, str, str]] = {
    "SP.POP.0004.MA.5Y": ("A0004", "male", "SP.POP.TOTL.MA.IN"),
    "SP.POP.0509.MA.5Y": ("A0509", "male", "SP.POP.TOTL.MA.IN"),
    "SP.POP.1014.MA.5Y": ("A1014", "male", "SP.POP.TOTL.MA.IN"),
    "SP.POP.1519.MA.5Y": ("A1519", "male", "SP.POP.TOTL.MA.IN"),
    "SP.POP.0004.FE.5Y": ("A0004", "female", "SP.POP.TOTL.FE.IN"),
    "SP.POP.0509.FE.5Y": ("A0509", "female", "SP.POP.TOTL.FE.IN"),
    "SP.POP.1014.FE.5Y": ("A1014", "female", "SP.POP.TOTL.FE.IN"),
    "SP.POP.1519.FE.5Y": ("A1519", "female", "SP.POP.TOTL.FE.IN"),
}

#: Published series kept for cross-checking rather than loaded into templates.
REFERENCE_SERIES = ("SE.PRM.NENR", "SE.PRM.ENRR")


@dataclass
class Snapshot:
    """The raw snapshot plus the provenance of every derived value."""

    values: dict[str, dict[tuple, float]]
    provenance: pd.DataFrame
    reference: pd.DataFrame


@lru_cache(maxsize=2)
def _raw(data_dir: str | None = None) -> pd.DataFrame:
    folder = Path(data_dir) if data_dir else DATA_DIR
    frames = [
        pd.read_csv(folder / name)
        for name in ("worldbank_education.csv", "worldbank_population.csv")
    ]
    return pd.concat(frames, ignore_index=True)


def _lookup(raw: pd.DataFrame) -> dict[tuple[str, str, int], float]:
    return {
        (r.indicator, r.iso3, int(r.year)): float(r.value)
        for r in raw.itertuples(index=False)
    }


def build(data_dir: str | None = None) -> Snapshot:
    """Turn the snapshot into per-country value maps for the templates."""
    raw = _raw(data_dir)
    table = _lookup(raw)
    years = sorted(raw["year"].unique())

    values: dict[str, dict[tuple, float]] = {name: {} for name in COUNTRIES.values()}
    prov: list[dict] = []

    for iso3, country in COUNTRIES.items():
        bucket = values[country]
        for year in years:
            year = int(year)

            for series, (block, level, measure) in DIRECT.items():
                v = table.get((series, iso3, year))
                if v is None:
                    continue
                bucket[(block, level, year, measure)] = round(v)
                prov.append(dict(country=country, year=year, block=block, level=level,
                                 measure=measure, method="published", series=series))

            for share_series, (base_series, (block, level, measure)) in SHARES.items():
                share = table.get((share_series, iso3, year))
                base = table.get((base_series, iso3, year))
                if share is None or base is None:
                    continue
                bucket[(block, level, year, measure)] = round(base * share / 100)
                prov.append(dict(country=country, year=year, block=block, level=level,
                                 measure=measure, method="share x base",
                                 series=f"{share_series} x {base_series}"))

            # male enrolment is the residual of a published total and a
            # published female share; it is only written when both exist
            for level in ("PRIM", "SEC"):
                tot = bucket.get(("ENR", level, year, "total"))
                fem = bucket.get(("ENR", level, year, "female"))
                if tot is not None and fem is not None:
                    bucket[("ENR", level, year, "male")] = tot - fem
                    prov.append(dict(country=country, year=year, block="ENR", level=level,
                                     measure="male", method="total - female",
                                     series="derived"))
            for level in ("PREPRIM", "PRIM", "SEC"):
                tot = bucket.get(("TEACH", level, year, "total"))
                fem = bucket.get(("TEACH", level, year, "female"))
                if tot is not None and fem is not None:
                    bucket[("TEACH", level, year, "male")] = tot - fem
                    prov.append(dict(country=country, year=year, block="TEACH", level=level,
                                     measure="male", method="total - female",
                                     series="derived"))

            for series, (base_cell, (block, level, measure)) in SEX_SPECIFIC_SHARES.items():
                share = table.get((series, iso3, year))
                base = bucket.get((base_cell[0], base_cell[1], year, base_cell[2]))
                if share is None or base is None:
                    continue
                bucket[(block, level, year, measure)] = round(base * share / 100)
                prov.append(dict(country=country, year=year, block=block, level=level,
                                 measure=measure, method="share x same-sex base",
                                 series=f"{series} x enrolment({base_cell[2]})"))

            for series, (band, sex, base_series) in POP_SHARES.items():
                share = table.get((series, iso3, year))
                base = table.get((base_series, iso3, year))
                if share is None or base is None:
                    continue
                bucket[("POP", band, year, sex)] = round(base * share / 100)
                prov.append(dict(country=country, year=year, block="POP", level=band,
                                 measure=sex, method="share x base",
                                 series=f"{series} x {base_series}"))
            for band in BANDS_BY_CODE:
                m = bucket.get(("POP", band, year, "male"))
                f = bucket.get(("POP", band, year, "female"))
                if m is not None and f is not None:
                    bucket[("POP", band, year, "total")] = m + f
                    prov.append(dict(country=country, year=year, block="POP", level=band,
                                     measure="total", method="male + female",
                                     series="derived"))

    reference = raw[raw["indicator"].isin(REFERENCE_SERIES)].copy()
    reference["country"] = reference["iso3"].map(COUNTRIES)
    return Snapshot(values=values, provenance=pd.DataFrame(prov), reference=reference)


def population_for_ages(
    submissions: pd.DataFrame, ages: list[int]
) -> pd.DataFrame:
    """Population of an arbitrary age range, from the published bands.

    Bands are apportioned to single ages on a uniform assumption, which is the
    only way to line a 6-11 official age range up against 5-9 and 10-14 bands.
    The approximation is documented in docs/methodology.md.
    """
    pop = submissions[submissions["block"] == "POP"]
    if pop.empty:
        return pd.DataFrame(columns=["country", "year", "measure", "population"])
    wanted = set(ages)
    rows = []
    for r in pop.itertuples(index=False):
        band = BANDS_BY_CODE.get(str(r.level))
        if band is None:
            continue
        overlap = len(wanted.intersection(band.ages)) / len(band.ages)
        if overlap:
            rows.append(
                {"country": r.country, "year": r.year, "measure": r.measure,
                 "population": r.value * overlap}
            )
    if not rows:
        return pd.DataFrame(columns=["country", "year", "measure", "population"])
    return (
        pd.DataFrame(rows)
        .groupby(["country", "year", "measure"], as_index=False)["population"]
        .sum()
    )


def official_ages(level_code: str) -> list[int]:
    lv = LEVELS_BY_CODE.get(level_code)
    return lv.official_ages if lv else []


__all__ = ["AGE_BANDS", "COUNTRIES", "Snapshot", "build", "official_ages",
           "population_for_ages"]
