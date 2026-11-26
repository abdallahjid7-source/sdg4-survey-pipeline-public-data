"""Survey schema: what the SDG 4 questionnaire asks for.

The structure mirrors what national statistical offices actually report to the
UNESCO Institute for Statistics, and — deliberately — what the open databases
actually publish. Levels, blocks and reference years are declared here, so a
new survey round is a configuration change rather than a code change.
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


#: ISCED levels collected in the questionnaire. Secondary is kept as a single
#: level because the open series publish ISCED 2 and 3 together.
LEVELS: tuple[EducationLevel, ...] = (
    EducationLevel("PREPRIM", "ISCED 02", "Pre-primary education", 3, 3),
    EducationLevel("PRIM", "ISCED 1", "Primary education", 6, 6),
    EducationLevel("SEC", "ISCED 2-3", "Secondary education", 12, 6),
)

LEVELS_BY_CODE: dict[str, EducationLevel] = {lv.code: lv for lv in LEVELS}


@dataclass(frozen=True)
class AgeBand:
    """A five-year age band, the finest grain the population series publish."""

    code: str
    low: int
    high: int

    @property
    def ages(self) -> list[int]:
        return list(range(self.low, self.high + 1))

    @property
    def label(self) -> str:
        return f"{self.low}-{self.high}"


AGE_BANDS: tuple[AgeBand, ...] = (
    AgeBand("A0004", 0, 4),
    AgeBand("A0509", 5, 9),
    AgeBand("A1014", 10, 14),
    AgeBand("A1519", 15, 19),
)

BANDS_BY_CODE: dict[str, AgeBand] = {b.code: b for b in AGE_BANDS}


@dataclass(frozen=True)
class Block:
    """One worksheet of the questionnaire."""

    code: str
    label: str
    row_dimension: Literal["level", "band"]
    measures: tuple[str, ...]
    note: str = ""


BLOCKS: tuple[Block, ...] = (
    Block(
        "ENR",
        "Enrolment by level and sex",
        "level",
        SEXES,
        note="Total enrolment in public and private institutions, all ages.",
    ),
    Block(
        "POP",
        "School-age population by five-year age band and sex",
        "band",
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
        "OOS",
        "Out-of-school children of primary school age, by sex",
        "level",
        SEXES,
        note="Children of official primary age who are not enrolled at any level.",
    ),
    Block(
        "REP",
        "Repeaters by level and sex",
        "level",
        SEXES,
    ),
)

BLOCKS_BY_CODE: dict[str, Block] = {b.code: b for b in BLOCKS}

#: Blocks whose rows are a single level only.
SINGLE_LEVEL_BLOCKS: dict[str, str] = {"OOS": "PRIM"}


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


def default_round(survey_year: int = 2024, n_history: int = 4) -> SurveyRound:
    """The multi-year window used by the dynamic templates.

    Defaults to a 2024 round so that the window (2018-2023) matches the years
    the open databases currently cover.
    """
    reference = [survey_year - 2, survey_year - 1]
    history = [survey_year - 2 - i for i in range(n_history, 0, -1)]
    return SurveyRound(
        name=f"SDG 4 Education Survey {survey_year}",
        reference_years=reference,
        historical_years=history,
    )
