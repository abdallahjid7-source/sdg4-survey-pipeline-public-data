"""Survey schema: what the SDG 4 education questionnaire asks for.

The structure mirrors the way national statistical offices report to the
UNESCO Institute for Statistics: a small number of blocks, each a matrix of
``(education level x disaggregation)`` rows against reference years.
Keeping the schema declarative means a new survey round is a configuration
change, not a code change.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Sex = Literal["total", "male", "female"]
SEXES: tuple[Sex, ...] = ("total", "male", "female")


@dataclass(frozen=True)
class EducationLevel:
    """An ISCED level as used in the survey."""

    code: str
    isced: str
    label: str
    entry_age: int
    duration: int

    @property
    def official_ages(self) -> list[int]:
        return list(range(self.entry_age, self.entry_age + self.duration))


#: ISCED levels collected in the questionnaire.
LEVELS: tuple[EducationLevel, ...] = (
    EducationLevel("PREPRIM", "ISCED 02", "Pre-primary education", 3, 3),
    EducationLevel("PRIM", "ISCED 1", "Primary education", 6, 6),
    EducationLevel("LOWSEC", "ISCED 2", "Lower secondary education", 12, 4),
    EducationLevel("UPPSEC", "ISCED 3", "Upper secondary education", 16, 3),
)

LEVELS_BY_CODE: dict[str, EducationLevel] = {lv.code: lv for lv in LEVELS}

#: Single ages for which enrolment is collected, used by the age-cohort checks.
AGE_RANGE: tuple[int, ...] = tuple(range(3, 25))


@dataclass(frozen=True)
class Block:
    """One worksheet of the questionnaire."""

    code: str
    label: str
    row_dimension: Literal["level", "age", "level_age"]
    measures: tuple[str, ...]
    unit: str = "persons"
    note: str = ""


BLOCKS: tuple[Block, ...] = (
    Block(
        "ENR",
        "Enrolment by level and sex",
        "level",
        SEXES,
        note="Total enrolment in public and private institutions.",
    ),
    Block(
        "ENR_AGE",
        "Enrolment by level, single age and sex",
        "level_age",
        SEXES,
        note="Must sum, across ages, to the totals reported in ENR.",
    ),
    Block(
        "POP",
        "School-age population by single age and sex",
        "age",
        SEXES,
        note="National population estimates for the reference year.",
    ),
    Block(
        "TEACH",
        "Teachers by level, sex and training status",
        "level",
        ("total", "male", "female", "trained_total"),
        note="Headcount of teaching staff, not full-time equivalents.",
    ),
    Block(
        "REP",
        "Repeaters by level and sex",
        "level",
        SEXES,
    ),
)

BLOCKS_BY_CODE: dict[str, Block] = {b.code: b for b in BLOCKS}


@dataclass
class SurveyRound:
    """A survey round: the years a country is asked to report."""

    name: str
    reference_years: list[int]
    #: Years shown read-only for context, pre-filled from the last release.
    historical_years: list[int] = field(default_factory=list)

    @property
    def all_years(self) -> list[int]:
        return sorted({*self.historical_years, *self.reference_years})


def default_round(survey_year: int = 2027, n_history: int = 3) -> SurveyRound:
    """The multi-year window used by the dynamic templates."""
    reference = [survey_year - 2, survey_year - 1]
    history = [survey_year - 2 - i for i in range(n_history, 0, -1)]
    return SurveyRound(
        name=f"SDG 4 Education Survey {survey_year}",
        reference_years=reference,
        historical_years=history,
    )
