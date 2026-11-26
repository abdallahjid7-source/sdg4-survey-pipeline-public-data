# Methodological notes

This note documents how the pipeline prepares the data, what each indicator
means, and which assumptions a reader should keep in mind when using the
output. It is written so that the preparation can be reproduced — or
challenged — without reading the source.

## 1. Scope and units

The survey collects **headcounts**, never rates. Rates are derived here, from
the reported counts, so that the same formula is applied to every country and
so that a correction to a count propagates automatically to every indicator
built on it.

Four ISCED levels are collected, each with an official entry age and duration:

| Code | ISCED | Entry age | Duration | Official ages |
|---|---|---|---|---|
| `PREPRIM` | ISCED 02 | 3 | 3 | 3–5 |
| `PRIM` | ISCED 1 | 6 | 6 | 6–11 |
| `LOWSEC` | ISCED 2 | 12 | 4 | 12–15 |
| `UPPSEC` | ISCED 3 | 16 | 3 | 16–18 |

The official age range drives both the net rates and the age-cohort checks,
so changing a country's structure is a change to `schema.py` alone.

Enrolment by single age is collected one year below the entry age and one year
above the end of the level, so that under-age and over-age participation is
measured rather than inferred.

## 2. Reference years and the multi-year window

A round opens with two reference years for entry and three historical years
shown read-only. Historical values are written from the previous release and
locked. Keeping them visible is deliberate: a respondent who can see their own
past submission is far more likely to notice a break in series than one
entering a single year in isolation.

## 3. Reading the submissions

Values are located by **row and column labels**, not by cell addresses. This
survives the three things countries actually do: insert or reorder rows,
re-save the file from a different Excel build, and rename the file.

Measure labels are normalised across the five template languages through an
alias table, so `Féminin`, `Mujeres`, `Feminino` and `Женщины` all resolve to
`female`.

Blank means **not available**. A blank cell produces no record; it never
becomes a zero. This distinction matters: a zero is a measurement, an absence
is not, and conflating them understates every rate built on the denominator.

Text that is not a number — `..`, `-`, `n/a` — is read as missing. Thousands
separators and non-breaking spaces are stripped before conversion.

## 4. Validation

Three severities:

- **error** — the submission cannot go into a release. An internal
  contradiction, an impossible value, or a sub-total above its total.
- **warning** — the value is possible but unusual; it needs a country comment
  before release. Large year-on-year movements and out-of-band ratios sit here.
- **info** — recorded for context only.

Tolerances are relative with an absolute floor, so a rounding difference of one
person does not raise a finding on a cohort of two million, and a one-person
difference on a cohort of fifty still does.

The age-cohort check compares the sum of single ages against the level total
with a 0.5 % tolerance. Countries commonly report the level total from an
administrative register and the age breakdown from a different extract; a
small gap is tolerable, a large one means the two sources disagree.

## 5. Indicator definitions

Let `E(level)` be total enrolment in a level, `E_official(level)` enrolment of
children of the official age for that level, and `P(ages)` the population of an
age range.

| Indicator | Formula | Note |
|---|---|---|
| GER | `E(level) / P(official ages) × 100` | Exceeds 100 where under- or over-age enrolment is common |
| NER | `E_official(level) / P(official ages) × 100` | Bounded by 100; a value above it is a data problem, not a result |
| OOSR | `100 − ANER`, where ANER counts official-age children enrolled at **any** level | SDG 4.1.4 |
| GPIA | `female value / male value` | SDG 4.5.1; parity band 0.97–1.03 |
| PTR | `E(level) / teachers(level)` | Headcounts, not full-time equivalents |
| TRTEA | `trained teachers / all teachers × 100` | SDG 4.c.1; "trained" follows each country's national standard |
| REPRATE | `repeaters / enrolment × 100` | Apparent repetition, not a cohort measure |

Two cautions a user should carry:

**The out-of-school rate is an adjusted-net-rate complement, not a direct
measurement.** It counts children of official age who appear in no level of
the system as reported. A child enrolled but unreported is counted as
out of school; the rate is therefore an upper bound on non-participation given
these data.

**Pupil-teacher ratios use headcounts.** Where part-time teaching is common the
ratio understates the load per full-time-equivalent teacher, and the figure is
not comparable with systems that report FTE.

## 6. Gender parity

The parity index is the female value divided by the male value of the same
indicator, so it inherits that indicator's weaknesses. Note the direction trap:
for a *negative* indicator such as the out-of-school rate, a parity index above
1 means girls are doing **worse**, not better. The reported assessment label
follows the convention for positive indicators; read it against the indicator
it qualifies.

## 7. Consolidation and reproducibility

Each run writes a manifest recording the release name, the generation
timestamp, the countries and years included, the row counts of every table and
a checksum of the submissions table. Two runs over the same inputs produce the
same checksum, which is what makes a release reproducible rather than merely
repeatable.

Both SQLite and Parquet are written: SQLite for querying and for people who
want a single file, Parquet for analysis at scale.

## 8. Synthetic data

The submissions in this repository are fabricated. Participation rates and
parity indices are calibrated to published patterns in West Africa so the
output is recognisable, but no figure here should be cited as a measurement of
any country.

Five defects are injected deliberately, one per country, so that a first run
demonstrates the checks rather than an empty findings table: a deflated female
total (Niger), an age breakdown that falls short of the level total (Burkina
Faso), an implausible year-on-year jump (Côte d'Ivoire), a negative teacher
count (Ghana), and single-age enrolment above the reported population (Ghana,
arising naturally from high participation plus over-age enrolment).

Mali and Senegal are left clean, so the pipeline is seen to clear a submission
as well as block one.
