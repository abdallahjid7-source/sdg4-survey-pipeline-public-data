"""SDG 4 indicator calculations.

Formulas follow the definitions recorded in ``config/indicators.yaml``. Every
indicator is produced in the same tidy shape so downstream code — reports,
database, dashboard — never needs to know which indicator it is handling.

The net enrolment rate is deliberately absent: it requires enrolment by single
age, which no open database publishes. Participation is therefore measured
here by the gross ratio and, for primary, by the published out-of-school
count, which is a direct measurement rather than a residual.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from .schema import LEVELS, SEXES
from .sources.worldbank import population_for_ages

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"

INDICATOR_COLUMNS = ["country", "year", "indicator", "level", "sex", "value", "unit"]
PARITY_BAND = (0.97, 1.03)


@lru_cache(maxsize=1)
def definitions() -> dict:
    with (CONFIG_DIR / "indicators.yaml").open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)["indicators"]


def _long(df: pd.DataFrame, block: str, level: str | None = None) -> pd.DataFrame:
    sub = df[df["block"] == block]
    if level is not None:
        sub = sub[sub["level"] == level]
    return sub


def _rows(frame: pd.DataFrame, indicator: str, unit: str, value_col: str) -> pd.DataFrame:
    out = frame.loc[:, ["country", "year", "level", "sex", value_col]].copy()
    out = out.rename(columns={value_col: "value"})
    out["indicator"] = indicator
    out["unit"] = unit
    return out.loc[:, INDICATOR_COLUMNS]


def compute(df: pd.DataFrame) -> pd.DataFrame:
    """Compute every indicator from a tidy submissions table."""
    if df.empty:
        return pd.DataFrame(columns=INDICATOR_COLUMNS)
    parts: list[pd.DataFrame] = []

    # --- gross enrolment ratio, level by level ------------------------------
    for lv in LEVELS:
        pop = population_for_ages(df, lv.official_ages).rename(
            columns={"measure": "sex", "population": "pop"}
        )
        enr = _long(df, "ENR", lv.code)
        if pop.empty or enr.empty:
            continue
        m = enr.rename(columns={"measure": "sex", "value": "enrolled"}).merge(
            pop, on=["country", "year", "sex"], how="inner"
        )
        if m.empty:
            continue
        m["level"] = lv.code
        m["ger"] = np.where(m["pop"] > 0, m["enrolled"] / m["pop"] * 100, np.nan)
        parts.append(_rows(m, "GER", "%", "ger"))

    # --- out-of-school rate, from the published count -----------------------
    prim = next((lv for lv in LEVELS if lv.code == "PRIM"), None)
    oos = _long(df, "OOS")
    if prim is not None and not oos.empty:
        pop = population_for_ages(df, prim.official_ages).rename(
            columns={"measure": "sex", "population": "pop"}
        )
        m = oos.rename(columns={"measure": "sex", "value": "out"}).merge(
            pop, on=["country", "year", "sex"], how="inner"
        )
        if not m.empty:
            m["level"] = "PRIM"
            m["oosr"] = np.where(m["pop"] > 0, m["out"] / m["pop"] * 100, np.nan)
            parts.append(_rows(m, "OOSR", "%", "oosr"))

    # --- teacher indicators --------------------------------------------------
    teach = _long(df, "TEACH").pivot_table(
        index=["country", "level", "year"], columns="measure", values="value",
        aggfunc="first",
    ).reset_index() if not _long(df, "TEACH").empty else pd.DataFrame()
    enr_tot = df[(df["block"] == "ENR") & (df["measure"] == "total")]
    if not teach.empty and not enr_tot.empty and "total" in teach.columns:
        t = teach.rename(columns={"total": "teachers", "trained_total": "trained"})
        e = enr_tot.loc[:, ["country", "level", "year", "value"]].rename(
            columns={"value": "enrolled"}
        )
        m = e.merge(t, on=["country", "level", "year"], how="inner")
        m["sex"] = "total"
        m["ptr"] = np.where(m["teachers"] > 0, m["enrolled"] / m["teachers"], np.nan)
        parts.append(_rows(m, "PTR", "pupils per teacher", "ptr"))
        if "trained" in m.columns:
            m["trtea"] = np.where(
                m["teachers"] > 0, m["trained"] / m["teachers"] * 100, np.nan
            )
            parts.append(_rows(m, "TRTEA", "%", "trtea"))

    # --- repetition ----------------------------------------------------------
    rep, enr = _long(df, "REP"), _long(df, "ENR")
    if not rep.empty and not enr.empty:
        r = rep.rename(columns={"measure": "sex", "value": "repeaters"})
        e = enr.rename(columns={"measure": "sex", "value": "enrolled"})
        m = r.merge(e, on=["country", "level", "year", "sex"], how="inner")
        if not m.empty:
            m["reprate"] = np.where(
                m["enrolled"] > 0, m["repeaters"] / m["enrolled"] * 100, np.nan
            )
            parts.append(_rows(m, "REPRATE", "%", "reprate"))

    if not parts:
        return pd.DataFrame(columns=INDICATOR_COLUMNS)

    out = pd.concat(parts, ignore_index=True)
    out = out[out["sex"].isin(SEXES)].dropna(subset=["value"])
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
    wide = wide.dropna(subset=["male", "female"])
    wide = wide[wide["male"] > 0]
    if wide.empty:
        return pd.DataFrame(columns=INDICATOR_COLUMNS)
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
