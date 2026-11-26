"""Rule engine for country submissions.

Each rule in ``config/validation_rules.yaml`` names a check implemented here
and carries its own thresholds. Checks receive the tidy table for one country
and return finding rows, so adding a rule is a configuration edit plus, at
most, one small function.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path

import pandas as pd
import yaml

from .schema import LEVELS_BY_CODE
from .sources.worldbank import population_for_ages

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"

FINDING_COLUMNS = [
    "country", "rule_id", "severity", "check", "block", "level", "year",
    "measure", "observed", "expected", "message",
]

_REGISTRY: dict[str, Callable] = {}


def check(name: str):
    def wrap(fn):
        _REGISTRY[name] = fn
        return fn
    return wrap


def load_rules(path: Path | str | None = None) -> list[dict]:
    path = Path(path) if path else CONFIG_DIR / "validation_rules.yaml"
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)["rules"]


def _finding(rule: dict, country: str, message: str, **kw) -> dict:
    row = {c: None for c in FINDING_COLUMNS}
    row.update(
        country=country,
        rule_id=rule["id"],
        severity=rule["severity"],
        check=rule["check"],
        message=message,
    )
    row.update(kw)
    return row


def _pivot(df: pd.DataFrame, block: str) -> pd.DataFrame:
    sub = df[df["block"] == block]
    if sub.empty:
        return sub
    return sub.pivot_table(
        index=["level", "year"],
        columns="measure",
        values="value",
        dropna=False,
        aggfunc="first",
    ).reset_index()


# --- checks ---------------------------------------------------------------
@check("non_negative")
def _non_negative(df, rule, country, **_):
    for _, r in df[df["value"] < 0].iterrows():
        yield _finding(
            rule, country, rule["message"], block=r["block"], level=r["level"],
            year=r["year"], measure=r["measure"], observed=r["value"], expected=">= 0",
        )


@check("sex_sum")
def _sex_sum(df, rule, country, **_):
    for block in rule.get("blocks", []):
        p = _pivot(df, block)
        if p.empty or not {"total", "male", "female"} <= set(p.columns):
            continue
        p = p.dropna(subset=["total", "male", "female"])
        diff = (p["male"] + p["female"] - p["total"]).abs()
        tol = (p["total"].abs() * rule.get("tolerance_rel", 0.0)).clip(
            lower=rule.get("tolerance_abs", 1)
        )
        for _, r in p[diff > tol].iterrows():
            yield _finding(
                rule, country, rule["message"], block=block, level=r["level"],
                year=r["year"], measure="total",
                observed=r["total"], expected=r["male"] + r["female"],
            )


@check("participation_above_population")
def _participation(df, rule, country, **_):
    enr = df[(df["block"] == "ENR") & (df["measure"] == "total")]
    if enr.empty:
        return
    limit = 1 + rule.get("tolerance_rel", 0.05)
    for level_code, grp in enr.groupby("level", dropna=False):
        lv = LEVELS_BY_CODE.get(str(level_code))
        if lv is None:
            continue
        pop = population_for_ages(df, lv.official_ages)
        pop = pop[pop["measure"] == "total"]
        if pop.empty:
            continue
        merged = grp.merge(pop, on=["country", "year"], how="inner")
        # a gross ratio above 100% is normal; this rule looks for the
        # implausible, not the merely over-age
        over = merged[merged["value"] > merged["population"] * 1.3 * limit]
        for _, r in over.iterrows():
            yield _finding(
                rule, country, rule["message"], block="ENR", level=level_code,
                year=r["year"], measure="total", observed=r["value"],
                expected=round(r["population"], 0),
            )


@check("out_of_school_above_population")
def _oos_above_pop(df, rule, country, **_):
    level_code = rule.get("level", "PRIM")
    oos = df[(df["block"] == "OOS") & (df["measure"] == "total")]
    lv = LEVELS_BY_CODE.get(level_code)
    if oos.empty or lv is None:
        return
    pop = population_for_ages(df, lv.official_ages)
    pop = pop[pop["measure"] == "total"]
    if pop.empty:
        return
    merged = oos.merge(pop, on=["country", "year"], how="inner")
    for _, r in merged[merged["value"] > merged["population"]].iterrows():
        yield _finding(
            rule, country, rule["message"], block="OOS", level=level_code,
            year=r["year"], measure="total", observed=r["value"],
            expected=round(r["population"], 0),
        )


@check("level_ordering")
def _level_ordering(df, rule, country, **_):
    enr = _pivot(df, "ENR")
    if enr.empty or "total" not in enr.columns:
        return
    wide = enr.pivot_table(index="year", columns="level", values="total", aggfunc="first")
    if not {"PRIM", "SEC"} <= set(wide.columns):
        return
    for year, r in wide.dropna(subset=["PRIM", "SEC"]).iterrows():
        if r["SEC"] > r["PRIM"]:
            yield _finding(
                rule, country, rule["message"], block="ENR", level="SEC",
                year=year, measure="total", observed=r["SEC"], expected=f"<= {r['PRIM']:.0f}",
            )


@check("year_on_year_change")
def _yoy(df, rule, country, **_):
    sub = df[df["block"].isin(rule.get("blocks", [])) & (df["measure"] == "total")]
    if sub.empty:
        return
    for key, grp in sub.groupby(["block", "level"], dropna=False):
        grp = grp.sort_values("year")
        prev_year = prev = None
        for _, r in grp.iterrows():
            if prev is not None and prev >= rule.get("min_base", 0) and prev > 0:
                change = (r["value"] - prev) / prev
                if abs(change) > rule.get("max_abs_pct", 0.2):
                    yield _finding(
                        rule, country,
                        f"{rule['message']} ({change:+.1%} vs {prev_year})",
                        block=key[0], level=key[1], year=r["year"],
                        measure="total", observed=r["value"], expected=prev,
                    )
            prev_year, prev = r["year"], r["value"]


@check("subset_not_greater")
def _subset(df, rule, country, **_):
    for pair in rule.get("pairs", []):
        child = df[(df["block"] == pair["child_block"]) & (df["measure"] == pair["child_measure"])]
        parent = df[
            (df["block"] == pair["parent_block"])
            & (df["measure"] == pair["parent_measure"])
        ]
        if child.empty or parent.empty:
            continue
        merged = child.merge(
            parent, on=["level", "year"], suffixes=("_child", "_parent")
        ).dropna(subset=["value_child", "value_parent"])
        for _, r in merged[merged["value_child"] > merged["value_parent"]].iterrows():
            yield _finding(
                rule, country, pair.get("label", rule["message"]),
                block=pair["child_block"], level=r["level"], year=r["year"],
                measure=pair["child_measure"], observed=r["value_child"],
                expected=r["value_parent"],
            )


@check("ratio_band")
def _ratio_band(df, rule, country, **_):
    num_spec, den_spec = rule["numerator"], rule["denominator"]
    num = df[(df["block"] == num_spec["block"]) & (df["measure"] == num_spec["measure"])]
    den = df[(df["block"] == den_spec["block"]) & (df["measure"] == den_spec["measure"])]
    if num.empty or den.empty:
        return
    merged = num.merge(den, on=["level", "year"], suffixes=("_n", "_d"))
    merged = merged[merged["value_d"] > 0]
    merged["ratio"] = merged["value_n"] / merged["value_d"]
    out = merged[(merged["ratio"] < rule["low"]) | (merged["ratio"] > rule["high"])]
    for _, r in out.iterrows():
        yield _finding(
            rule, country, f"{rule['message']} ({r['ratio']:.1f})",
            block=num_spec["block"], level=r["level"], year=r["year"],
            measure="ratio", observed=round(r["ratio"], 2),
            expected=f"{rule['low']}-{rule['high']}",
        )


@check("mandatory_missing")
def _mandatory_missing(df, rule, country, reference_years=(), **_):
    present = {
        (str(b), str(lv), int(y), str(m))
        for b, lv, y, m in df[["block", "level", "year", "measure"]].itertuples(index=False)
    }
    for block in rule.get("blocks", []):
        levels = ["A0509"] if block == "POP" else list(LEVELS_BY_CODE)
        for year in reference_years:
            for measure in rule.get("measures", ["total"]):
                for level in levels:
                    if (block, level, int(year), measure) not in present:
                        yield _finding(
                            rule, country, rule["message"], block=block,
                            level=level, year=year, measure=measure,
                            observed=None, expected="reported",
                        )


@check("reference_series_agreement")
def _reference_agreement(df, rule, country, reference=None, **_):
    """Cross-check a computed indicator against the ratio the source publishes."""
    if reference is None or reference.empty:
        return
    from .indicators import compute

    ind = compute(df)
    level = rule.get("level", "PRIM")
    want = ind[
        (ind["indicator"] == rule.get("indicator", "GER"))
        & (ind["level"] == level)
        & (ind["sex"] == "total")
        & (ind["country"] == country)
    ]
    ref = reference[
        (reference["country"] == country)
        & (reference["indicator"] == rule["reference_series"])
    ]
    if want.empty or ref.empty:
        return
    merged = want.merge(ref[["year", "value"]], on="year", suffixes=("_computed", "_published"))
    bad = merged[(merged["value_computed"] - merged["value_published"]).abs()
                 > rule.get("max_abs_diff", 10)]
    for _, r in bad.iterrows():
        yield _finding(
            rule, country,
            f"{rule['message']} ({r['value_computed']:.1f} vs {r['value_published']:.1f})",
            block="ENR", level=level, year=r["year"], measure="GER",
            observed=round(r["value_computed"], 1), expected=round(r["value_published"], 1),
        )


# --- driver ---------------------------------------------------------------
def validate_country(
    df: pd.DataFrame,
    country: str,
    *,
    rules: list[dict] | None = None,
    reference_years: Iterable[int] = (),
    reference: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Run every rule against one country's tidy table."""
    rules = rules if rules is not None else load_rules()
    sub = df[df["country"] == country]
    findings: list[dict] = []
    for rule in rules:
        fn = _REGISTRY.get(rule["check"])
        if fn is None:
            continue
        findings.extend(
            fn(sub, rule, country, reference_years=reference_years, reference=reference)
        )
    return pd.DataFrame(findings, columns=FINDING_COLUMNS)


def validate_all(
    df: pd.DataFrame,
    *,
    rules: list[dict] | None = None,
    reference_years: Iterable[int] = (),
    reference: pd.DataFrame | None = None,
) -> pd.DataFrame:
    rules = rules if rules is not None else load_rules()
    frames = [
        validate_country(
            df, c, rules=rules, reference_years=reference_years, reference=reference
        )
        for c in sorted(df["country"].dropna().unique())
    ]
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=FINDING_COLUMNS)
    order = {"error": 0, "warning": 1, "info": 2}
    if not out.empty:
        out = out.sort_values(
            ["country", "severity", "rule_id"],
            key=lambda s: s.map(order) if s.name == "severity" else s,
        ).reset_index(drop=True)
    return out


def quality_control_checklist(findings: pd.DataFrame, countries: Iterable[str]) -> pd.DataFrame:
    """One row per country: the release gate the terms of reference ask for."""
    rows = []
    for country in sorted(countries):
        sub = findings[findings["country"] == country]
        errors = int((sub["severity"] == "error").sum())
        warnings = int((sub["severity"] == "warning").sum())
        rows.append(
            {
                "country": country,
                "errors": errors,
                "warnings": warnings,
                "status": "blocked" if errors else ("review" if warnings else "cleared"),
                "rules_triggered": ", ".join(sorted(sub["rule_id"].unique())) or "—",
            }
        )
    return pd.DataFrame(rows)
