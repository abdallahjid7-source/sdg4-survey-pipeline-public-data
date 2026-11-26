"""Generate realistic synthetic country submissions.

The repository ships no real country data. This module fabricates plausible
submissions so the whole pipeline can be run end to end by anyone who clones
it, and deliberately injects the error patterns the validation rules exist to
catch: a sex breakdown that does not add up, single ages that miss the level
total, an implausible year-on-year jump, a negative value and a missing block.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from openpyxl import load_workbook

from .schema import BLOCKS_BY_CODE, LEVELS, SEXES, SurveyRound, default_round
from .templates import FIRST_DATA_ROW, _age_rows, _block_rows, build_template, column_for

#: Country profiles: (population scale, net attendance by level, GPI).
PROFILES: dict[str, dict] = {
    "Mali":        dict(pop=320_000, attend=(0.05, 0.62, 0.38, 0.19), gpi=0.86, ptr=42),
    "Senegal":     dict(pop=430_000, attend=(0.18, 0.78, 0.46, 0.28), gpi=1.08, ptr=31),
    "Burkina Faso":dict(pop=560_000, attend=(0.04, 0.68, 0.33, 0.16), gpi=0.98, ptr=38),
    "Niger":       dict(pop=640_000, attend=(0.08, 0.59, 0.25, 0.12), gpi=0.83, ptr=36),
    "Côte d'Ivoire":dict(pop=680_000, attend=(0.12, 0.84, 0.52, 0.31), gpi=0.92, ptr=40),
    "Ghana":       dict(pop=720_000, attend=(0.72, 0.91, 0.78, 0.55), gpi=1.01, ptr=27),
}

#: Which defect to inject into which country, so the demo has findings.
DEFECTS: dict[str, str] = {
    "Niger": "sex_mismatch",
    "Burkina Faso": "age_cohort_gap",
    "Côte d'Ivoire": "implausible_jump",
    "Ghana": "negative_value",
}


def _population(rng, profile, year_index: int) -> dict[tuple[int, str], float]:
    """Single-age population, declining slightly with age, growing with year."""
    out = {}
    growth = 1.028 ** year_index
    for age in range(3, 25):
        base = profile["pop"] * growth * (0.995 ** (age - 3))
        total = base * rng.uniform(0.97, 1.03)
        male = total * rng.uniform(0.502, 0.512)
        out[(age, "total")] = round(total)
        out[(age, "male")] = round(male)
        out[(age, "female")] = round(total - male)
    return out


def _enrolment(rng, profile, pop, year_index: int):
    """Enrolment by level, and by level and single age, consistent with each other."""
    by_level: dict[tuple[str, str], float] = {}
    by_age: dict[tuple[str, int, str], float] = {}
    trend = 1 + 0.012 * year_index
    for lv, rate in zip(LEVELS, profile["attend"], strict=True):
        gpi = profile["gpi"]
        ages = _age_rows(lv)
        official = set(lv.official_ages)
        male_tot = female_tot = 0.0
        for age in ages:
            in_official = age in official
            # under-age and over-age participation tails
            share = 1.0 if in_official else rng.uniform(0.03, 0.08)
            pop_m = pop.get((age, "male"), 0)
            pop_f = pop.get((age, "female"), 0)
            r = min(rate * trend * share * rng.uniform(0.93, 1.07), 1.02)
            m = pop_m * r * (2 / (1 + gpi))
            f = pop_f * r * (2 * gpi / (1 + gpi))
            by_age[(lv.code, age, "male")] = round(m)
            by_age[(lv.code, age, "female")] = round(f)
            by_age[(lv.code, age, "total")] = round(m) + round(f)
            male_tot += round(m)
            female_tot += round(f)
        by_level[(lv.code, "male")] = male_tot
        by_level[(lv.code, "female")] = female_tot
        by_level[(lv.code, "total")] = male_tot + female_tot
    return by_level, by_age


def _values_for_country(country: str, survey: SurveyRound, seed: int) -> dict[tuple, float]:
    """Full value map keyed as the template writer expects."""
    rng = np.random.default_rng(seed)
    profile = PROFILES[country]
    values: dict[tuple, float] = {}
    defect = DEFECTS.get(country)

    for yi, year in enumerate(survey.all_years):
        pop = _population(rng, profile, yi)
        by_level, by_age = _enrolment(rng, profile, pop, yi)

        for (age, sex), v in pop.items():
            values[("POP", age, year, sex)] = v
        for (code, sex), v in by_level.items():
            values[("ENR", code, year, sex)] = v
        for (code, age, sex), v in by_age.items():
            values[("ENR_AGE", code, age, year, sex)] = v

        for lv in LEVELS:
            enrolled = by_level[(lv.code, "total")]
            teachers = max(1, round(enrolled / (profile["ptr"] * rng.uniform(0.95, 1.05))))
            male_t = round(teachers * rng.uniform(0.35, 0.62))
            values[("TEACH", lv.code, year, "total")] = teachers
            values[("TEACH", lv.code, year, "male")] = male_t
            values[("TEACH", lv.code, year, "female")] = teachers - male_t
            values[("TEACH", lv.code, year, "trained_total")] = round(
                teachers * rng.uniform(0.45, 0.93)
            )
            rep_rate = rng.uniform(0.02, 0.14)
            rep_m = round(by_level[(lv.code, "male")] * rep_rate)
            rep_f = round(by_level[(lv.code, "female")] * rep_rate * rng.uniform(0.75, 0.95))
            values[("REP", lv.code, year, "male")] = rep_m
            values[("REP", lv.code, year, "female")] = rep_f
            values[("REP", lv.code, year, "total")] = rep_m + rep_f

    # --- deliberate defects, on the latest reference year only ----------------
    last = survey.reference_years[-1]
    if defect == "sex_mismatch":
        key = ("ENR", "PRIM", last, "female")
        values[key] = round(values[key] * 0.88)
    elif defect == "age_cohort_gap":
        for age in _age_rows({lv.code: lv for lv in LEVELS}["LOWSEC"]):
            for sex in SEXES:
                k = ("ENR_AGE", "LOWSEC", age, last, sex)
                if k in values:
                    values[k] = round(values[k] * 0.72)
    elif defect == "implausible_jump":
        for sex in SEXES:
            k = ("ENR", "UPPSEC", last, sex)
            values[k] = round(values[k] * 1.9)
    elif defect == "negative_value":
        values[("TEACH", "PREPRIM", last, "male")] = -12

    return values


def _write_values(path: Path, survey: SurveyRound, values: dict[tuple, float]) -> None:
    """Fill a generated template in place, as a country would."""
    wb = load_workbook(path)
    years = survey.all_years
    for code, block in BLOCKS_BY_CODE.items():
        ws = wb[code]
        for r, key in enumerate(_block_rows(block), start=FIRST_DATA_ROW):
            for year in years:
                for measure in block.measures:
                    v = values.get((code, *key, year, measure))
                    if v is None:
                        continue
                    ws.cell(row=r, column=column_for(block, year, measure, years), value=v)
    info = wb.worksheets[0]
    info.cell(row=8, column=2, value="National statistics office")
    info.cell(row=10, column=2, value="Ministry of Education")
    wb.save(path)


def generate_submissions(
    output_dir: Path | str = "data/submissions",
    *,
    survey: SurveyRound | None = None,
    countries: list[str] | None = None,
    seed: int = 20270115,
) -> list[Path]:
    """Create one filled workbook per country."""
    survey = survey or default_round()
    countries = countries or list(PROFILES)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    paths = []
    for i, country in enumerate(countries):
        lang = {"Mali": "fr", "Senegal": "fr", "Niger": "fr"}.get(country, "en")
        path = build_template(country, lang=lang, survey=survey, output_dir=out)
        _write_values(path, survey, _values_for_country(country, survey, seed + i))
        paths.append(path)
    return paths
