"""SDG 4 indicator calculations.

Formulas follow the definitions recorded in ``config/indicators.yaml``. Every
indicator is produced in the same tidy shape so downstream code — reports,
database, dashboard — never needs to know which indicator it is handling.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from .schema import LEVELS, SEXES

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"

INDICATOR_COLUMNS = ["country", "year", "indicator", "level", "sex", "value", "unit"]
PARITY_BAND = (0.97, 1.03)


@lru_cache(maxsize=1)
def definitions() -> dict:
    with (CONFIG_DIR / "indicators.yaml").open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)["indicators"]


def _wide(df: pd.DataFrame, block: str) -> pd.DataFrame:
    sub = df[df["block"] == block]
    if sub.empty:
        return pd.DataFrame()
    return sub.pivot_table(
        index=["country", "level", "age", "year"],
        columns="measure",
        values="value",
        aggfunc="first",
        dropna=False,
    ).reset_index()


def _rows(frame: pd.DataFrame, indicator: str, unit: str, value_col: str) -> pd.DataFrame:
    out = frame.loc[:, ["country", "year", "level", "sex", value_col]].copy()
    out = out.rename(columns={value_col: "value"})
    out["indicator"] = indicator
    out["unit"] = unit
    return out.loc[:, INDICATOR_COLUMNS]


def _population_for_ages(pop: pd.DataFrame, ages: list[int]) -> pd.DataFrame:
    if pop.empty or "age" not in pop.columns:
        return pd.DataFrame(columns=["country", "year", "sex", "pop"])
    sub = pop[pop["age"].isin(ages)]
    if sub.empty:
        return pd.DataFrame(columns=["country", "year", "sex", "pop"])
    melted = sub.melt(
        id_vars=["country", "year"], value_vars=[s for s in SEXES if s in sub.columns],
        var_name="sex", value_name="pop",
    )
    return melted.groupby(["country", "year", "sex"], as_index=False)["pop"].sum()


def compute(df: pd.DataFrame) -> pd.DataFrame:
    """Compute every indicator from a tidy submissions table."""
    enr, enr_age = _wide(df, "ENR"), _wide(df, "ENR_AGE")
    pop, teach, rep = _wide(df, "POP"), _wide(df, "TEACH"), _wide(df, "REP")
    parts: list[pd.DataFrame] = []

    # --- GER and NER, level by level so the official age group is right ------
    for lv in LEVELS:
        ages = lv.official_ages
        pop_lv = _population_for_ages(pop, ages)
        if pop_lv.empty:
            continue

        if not enr.empty:
            e = enr[enr["level"] == lv.code]
            e = e.melt(
                id_vars=["country", "year"],
                value_vars=[s for s in SEXES if s in e.columns],
                var_name="sex", value_name="enrolled",
            )
            m = e.merge(pop_lv, on=["country", "year", "sex"], how="inner")
            m["level"] = lv.code
            m["ger"] = np.where(m["pop"] > 0, m["enrolled"] / m["pop"] * 100, np.nan)
            parts.append(_rows(m, "GER", "%", "ger"))

        if not enr_age.empty:
            a = enr_age[(enr_age["level"] == lv.code) & (enr_age["age"].isin(ages))]
            a = a.melt(
                id_vars=["country", "year"],
                value_vars=[s for s in SEXES if s in a.columns],
                var_name="sex", value_name="enrolled",
            )
            a = a.groupby(["country", "year", "sex"], as_index=False)["enrolled"].sum()
            m = a.merge(pop_lv, on=["country", "year", "sex"], how="inner")
            m["level"] = lv.code
            m["ner"] = np.where(m["pop"] > 0, m["enrolled"] / m["pop"] * 100, np.nan)
            parts.append(_rows(m, "NER", "%", "ner"))

    # --- out-of-school rate: official-age children enrolled at any level -----
    if not enr_age.empty and not pop.empty:
        for lv in LEVELS:
            ages = lv.official_ages
            any_level = enr_age[enr_age["age"].isin(ages)]
            if any_level.empty:
                continue
            a = any_level.melt(
                id_vars=["country", "year"],
                value_vars=[s for s in SEXES if s in any_level.columns],
                var_name="sex", value_name="enrolled",
            ).groupby(["country", "year", "sex"], as_index=False)["enrolled"].sum()
            m = a.merge(_population_for_ages(pop, ages), on=["country", "year", "sex"], how="inner")
            m["level"] = lv.code
            aner = np.where(m["pop"] > 0, m["enrolled"] / m["pop"] * 100, np.nan)
            m["oosr"] = np.clip(100 - aner, 0, 100)
            parts.append(_rows(m, "OOSR", "%", "oosr"))

    # --- teacher indicators --------------------------------------------------
    if not teach.empty and not enr.empty:
        t = teach.loc[:, ["country", "level", "year"] + [
            c for c in ("total", "trained_total") if c in teach.columns
        ]].rename(columns={"total": "teachers", "trained_total": "trained"})
        e = enr.loc[:, ["country", "level", "year", "total"]].rename(columns={"total": "enrolled"})
        m = e.merge(t, on=["country", "level", "year"], how="inner")
        m["sex"] = "total"
        if "teachers" in m.columns:
            m["ptr"] = np.where(m["teachers"] > 0, m["enrolled"] / m["teachers"], np.nan)
            parts.append(_rows(m, "PTR", "pupils per teacher", "ptr"))
            if "trained" in m.columns:
                m["trtea"] = np.where(
                    m["teachers"] > 0, m["trained"] / m["teachers"] * 100, np.nan
                )
                parts.append(_rows(m, "TRTEA", "%", "trtea"))

    # --- repetition ----------------------------------------------------------
    if not rep.empty and not enr.empty:
        r = rep.melt(
            id_vars=["country", "level", "year"],
            value_vars=[s for s in SEXES if s in rep.columns],
            var_name="sex", value_name="repeaters",
        )
        e = enr.melt(
            id_vars=["country", "level", "year"],
            value_vars=[s for s in SEXES if s in enr.columns],
            var_name="sex", value_name="enrolled",
        )
        m = r.merge(e, on=["country", "level", "year", "sex"], how="inner")
        m["reprate"] = np.where(m["enrolled"] > 0, m["repeaters"] / m["enrolled"] * 100, np.nan)
        parts.append(_rows(m, "REPRATE", "%", "reprate"))

    if not parts:
        return pd.DataFrame(columns=INDICATOR_COLUMNS)

    out = pd.concat(parts, ignore_index=True).dropna(subset=["value"])
    return pd.concat([out, gender_parity(out)], ignore_index=True).reset_index(drop=True)


def gender_parity(indicators: pd.DataFrame) -> pd.DataFrame:
    """SDG 4.5.1 parity index: the female value over the male value."""
    sub = indicators[indicators["sex"].isin(["male", "female"])]
    if sub.empty:
        return pd.DataFrame(columns=INDICATOR_COLUMNS)
    wide = sub.pivot_table(
        index=["country", "year", "indicator", "level"],
        columns="sex", values="value", aggfunc="first",
    ).reset_index()
    if not {"male", "female"} <= set(wide.columns):
        return pd.DataFrame(columns=INDICATOR_COLUMNS)
    wide = wide[wide["male"] > 0]
    wide["value"] = wide["female"] / wide["male"]
    wide["indicator"] = "GPIA_" + wide["indicator"].astype(str)
    wide["sex"] = "total"
    wide["unit"] = "ratio"
    return wide.loc[:, INDICATOR_COLUMNS]


def parity_status(value: float) -> str:
    low, high = PARITY_BAND
    if pd.isna(value):
        return "—"
    if value < low:
        return "disadvantage: girls"
    if value > high:
        return "disadvantage: boys"
    return "parity"
