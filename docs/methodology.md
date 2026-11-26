# Methodological notes

This note documents where the data comes from, how the pipeline prepares it,
what each indicator means, and which assumptions a reader should keep in mind.
It is written so that the preparation can be reproduced — or challenged —
without reading the source.

## 1. Data source

All figures come from **World Bank Open Data**, retrieved from the public API
on 26 November 2026; the series themselves were last updated on 11 November
2026. Within that database:

- the `SE.*` education series originate from the **UNESCO Institute for
  Statistics**;
- the `SP.POP.*` population series originate from the **United Nations World
  Population Prospects**.

The snapshot is committed to `data/raw/` exactly as the API returned it, with
`source.json` recording the endpoint, the countries, the years, the retrieval
date and the licence (CC BY 4.0). Percentage series are rounded to four
decimals and nothing else is altered.

Scope: Burkina Faso, Côte d'Ivoire, Ghana, Mali, Niger and Senegal, 2018–2023.

## 2. Scope and units

The questionnaire collects **headcounts**, never rates. Rates are derived here
from the reported counts, so the same formula is applied to every country and
a correction to a count propagates to every indicator built on it.

Three ISCED levels are collected:

| Code | ISCED | Entry age | Duration | Official ages |
|---|---|---|---|---|
| `PREPRIM` | ISCED 02 | 3 | 3 | 3–5 |
| `PRIM` | ISCED 1 | 6 | 6 | 6–11 |
| `SEC` | ISCED 2–3 | 12 | 6 | 12–17 |

Secondary is a single level because the open series publish ISCED 2 and 3
together. Splitting them in the schema while the source does not would create
an empty column and invite someone to fill it.

Population is collected in **five-year age bands** (0–4, 5–9, 10–14, 15–19),
which is the finest grain the population series publish.

## 3. From published series to questionnaire cells

Three kinds of mapping are used, and every written cell carries a provenance
row naming which was applied:

- **published** — the series maps straight onto a cell. Primary enrolment
  (`SE.PRM.ENRL`) is the enrolment total for `PRIM`.
- **share × base** — the source publishes a percentage and its base
  separately. Female primary enrolment is `SE.PRM.ENRL.FE.ZS` × `SE.PRM.ENRL`.
- **residual** — male enrolment is the published total minus the female value
  obtained above; a band total is male plus female.

One trap is worth naming because the pipeline's own rules caught it during
development. Repetition rates by sex (`SE.PRM.REPT.FE.ZS`) are shares of
enrolment **of the same sex**, not of total enrolment. Using the total as the
base produced male and female repeater counts that did not add up to the
total, and rule V010 flagged it. The base is now the same-sex enrolment, and
the three figures reconcile.

Where a series is not published for a country and year, the cell stays empty.
Those gaps are real and rule V070 reports them; they are never filled by
carrying a value forward.

## 4. Apportioning population bands

Official school-age ranges straddle the published bands: primary is 6–11,
while the bands are 5–9 and 10–14. The denominator for a level is therefore
built by apportioning each band to single ages on a **uniform assumption**
within the band, then summing the ages the level needs. Primary population is
four-fifths of the 5–9 band plus two-fifths of the 10–14 band.

This is an approximation, and the pipeline checks it rather than asserting it.
Rule V080 compares the gross enrolment ratio computed this way against
`SE.PRM.ENRR`, the ratio the source publishes directly from its own
single-age denominators. Across 28 country-years the mean absolute difference
is 0.97 percentage points and the largest is 3.13. The approximation is
therefore good enough for the ratios reported here, and the check will say so
if that stops being true for another country or period.

## 5. Reading the submissions

Values are located by **row and column labels**, not by cell addresses. This
survives the three things countries actually do: insert or reorder rows,
re-save the file from a different Excel build, and rename the file.

Measure labels are normalised across the five template languages through an
alias table, so `Féminin`, `Mujeres`, `Feminino` and `Женщины` all resolve to
`female`.

Blank means **not available**. A blank cell produces no record; it never
becomes a zero. A zero is a measurement, an absence is not, and conflating
them understates every rate built on the denominator.

## 6. Validation

Three severities:

- **error** — the submission cannot go into a release: an internal
  contradiction, an impossible value, or a sub-total above its total.
- **warning** — the value is possible but unusual and needs a country comment.
  Large year-on-year movements, out-of-band ratios and missing mandatory cells
  sit here.
- **info** — recorded for context, including the pipeline's own cross-check
  against the published ratio.

Tolerances are relative with an absolute floor, so a rounding difference of
one person does not raise a finding on a cohort of two million, and a
one-person difference on a cohort of fifty still does.

### What the rules found in this snapshot

One error, and it is in the source rather than in the handling. Ghana's
out-of-school figures for 2021 report 427,902 girls and 427,311 boys against a
published total of 472,753. The three series reconcile to the unit in 2018,
2019 and 2020, so this is specific to 2021. The Ghana submission is blocked
until the discrepancy is resolved with the country.

The warnings are mostly real-world volatility that a reviewer should see and a
country should annotate, not errors: Ghana's out-of-school count nearly
doubles between 2019 and 2020, Burkina Faso's rises by a third in 2023, and
Côte d'Ivoire's secondary enrolment rises by 23% in 2023. Education systems do
move that fast when schools close or a new cohort is absorbed; the point of the
rule is to make someone say which it was.

## 7. Indicator definitions

Let `E(level)` be total enrolment in a level, `P(ages)` the population of an
age range, and `OOS` the published count of out-of-school children of primary
age.

| Indicator | Formula | Note |
|---|---|---|
| GER | `E(level) / P(official ages) × 100` | Exceeds 100 where under- or over-age enrolment is common |
| OOSR | `OOS / P(6–11) × 100` | SDG 4.1.4, from a published count |
| GPIA | `female value / male value` | SDG 4.5.1; parity band 0.97–1.03 |
| PTR | `E(level) / teachers(level)` | Headcounts, not full-time equivalents |
| TRTEA | `trained teachers / all teachers × 100` | SDG 4.c.1; "trained" follows each country's national standard |
| REPRATE | `repeaters / enrolment × 100` | Apparent repetition, not a cohort measure |

Three cautions a user should carry:

**There is no net enrolment rate here.** It requires enrolment by single age,
which no open database publishes. Reporting a gross ratio and a published
out-of-school count is honest; reconstructing a net rate from five-year bands
and calling it one would not be.

**Pupil-teacher ratios use headcounts.** Where part-time teaching is common,
the ratio understates the load per full-time-equivalent teacher and is not
comparable with systems that report FTE.

**"Trained teacher" is not a single standard.** Côte d'Ivoire reports 100% in
every year and at every level, which reflects how the country defines the
category rather than a different reality from its neighbours. Cross-country
comparison of TRTEA is therefore weak, and the pipeline reports the figure
without ranking countries on it.

## 8. Gender parity

The parity index is the female value divided by the male value of the same
indicator, so it inherits that indicator's weaknesses. Note the direction
trap: for a *negative* indicator such as the out-of-school rate, a parity
index above 1 means girls are doing **worse**, not better. The reported
assessment label follows the convention for positive indicators; read it
against the indicator it qualifies.

## 9. Consolidation and reproducibility

Each run writes a manifest recording the release name, the generation
timestamp, the countries and years included, the row counts of every table and
a checksum of the submissions table. Two runs over the same inputs produce the
same checksum, which is what makes a release reproducible rather than merely
repeatable.

Both SQLite and Parquet are written: SQLite for querying and for people who
want a single file, Parquet for analysis at scale.

## 10. What this is not

It is not a UIS product and carries no endorsement. The questionnaire
structure is a plausible reconstruction for demonstration, not the actual UIS
instrument. Figures reproduced here should be cited from their original
source, not from this repository.
