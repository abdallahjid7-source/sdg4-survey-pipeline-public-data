# SDG 4 Education Survey — data processing and template automation

A reproducible Python pipeline for an education survey round: it **generates
the multi-year dynamic templates**, **reads the workbooks countries return**,
**validates them against documented rules**, **computes SDG 4 indicators**,
**consolidates everything into a database**, and **publishes country indicator
review reports** — with a Streamlit application on top so that the people who
own the data can run a review round without writing code.

Everything runs on **published open data**, not on invented figures: the
education series come from the UNESCO Institute for Statistics as
redistributed in World Bank Open Data, the population series from the UN World
Population Prospects. Six West African countries, 2018–2023, 839 reported
values.

![Release overview](docs/img/overview.png)

---

## It finds a real error in the published data

Running the pipeline blocks one of the six submissions. Ghana's out-of-school
figures for 2021 report **427,902 girls** and **427,311 boys**, against a
published total of **472,753**. The parts add to 855,213 — they cannot both be
right. The same three series reconcile to the unit in 2018, 2019 and 2020.

That finding is not staged. It is what the source currently publishes
(series last updated 11 November 2026), and it is exactly the class of problem
a survey round exists to catch before a release goes out.

## Why this exists

Survey rounds fail in predictable ways. A country returns the template renamed
and re-saved from a different Excel build. A sex breakdown no longer adds up to
its total. An enrolment figure jumps by a third because a new region was folded
in, or because schools closed. Half the cells for a reference year are simply
never filled. None of these are hard to find once you look — but looking by
hand, across a hundred workbooks and six reference years, is where the time
goes and where mistakes survive into a release.

This pipeline makes every check explicit, declarative and repeatable, and puts
the result in front of a reviewer as a release decision per country:
**cleared**, **review**, or **blocked**.

## What it does

| Stage | Module | Output |
|---|---|---|
| Load the source | `sources/worldbank.py` | Published series mapped to questionnaire cells, with a provenance row behind every value |
| Build templates | `templates.py` | One Excel workbook per country and language, historical years pre-filled and locked, live in-sheet formulas, cell-level data validation |
| Read submissions | `ingest.py` | One tidy table of every reported value, plus a read log with one row per file |
| Validate | `validation.py` | Findings table and a per-country quality-control checklist |
| Compute indicators | `indicators.py` | Gross enrolment ratio, out-of-school rate, pupil-teacher ratio, trained teachers, repetition, gender parity |
| Consolidate | `consolidate.py` | SQLite and Parquet databases, plus a run manifest with checksums |
| Report | `reports.py` | Country indicator review reports in Excel and standalone HTML |
| Review | `app.py` | Streamlit application over all of the above |

## Quickstart

```bash
git clone https://github.com/abdallahjid7-source/sdg4-survey-pipeline-public-data.git
cd sdg4-survey-pipeline-public-data
pip install -r requirements.txt

python -m sdg4_pipeline submissions   # fill six country templates from the snapshot
python -m sdg4_pipeline run           # read, validate, compute, consolidate, report
streamlit run app.py                  # open the review application
```

`run` prints the release decision for every country:

```
      country  errors  warnings  status  rules_triggered
 Burkina Faso       0         6  review       V040, V070
Côte d'Ivoire       0         6  review       V040, V070
        Ghana       1        12 blocked V010, V040, V070
         Mali       0        10  review       V040, V070
        Niger       0         6  review             V070
      Senegal       0         4  review             V070
```

Other commands:

```bash
python -m sdg4_pipeline templates --langs en fr es pt ru      # blank templates
python -m sdg4_pipeline templates --prefill-from output/database/sdg4_survey.sqlite
python -m sdg4_pipeline validate --strict                     # exit 2 when errors remain
```

## Multi-year dynamic templates

Each generated workbook carries an information sheet, one sheet per
questionnaire block, and a validation sheet.

- **Historical years** are pre-filled from the previous release and locked, so
  the respondent sees their own past submission as context but cannot overwrite
  it. **Reference years** are open for entry.
- **Live Excel formulas** on the validation sheet tell the respondent, before
  they send the file back, whether each sex breakdown adds up. Catching an
  error in the country office is cheaper than catching it in consolidation.
- **Cell-level data validation** rejects non-integer and negative entries at
  the point of entry.
- **Hidden machine-readable metadata** (template version, language, country,
  reference years) means a renamed file is still identified correctly.
- **Five languages** — English, French, Spanish, Portuguese and Russian — are
  generated from one translation file. Adding a language is a configuration
  change.

The demonstration round sends four countries a French template and two an
English one, so the multilingual path is exercised on the way back in.

## Validation rules

Rules live in [`config/validation_rules.yaml`](config/validation_rules.yaml),
not in the code, so a methodologist can tune a threshold between rounds without
a code change or a release.

| ID | Check | Severity | What it catches |
|---|---|---|---|
| V001 | `non_negative` | error | Negative values |
| V010 | `sex_sum` | error | Male + female ≠ total |
| V020 | `participation_above_population` | error | Enrolment implausible against the official-age population |
| V021 | `out_of_school_above_population` | error | More out-of-school children than children |
| V030 | `level_ordering` | warning | Secondary enrolment above primary |
| V040 | `year_on_year_change` | warning | Movement beyond the plausibility band |
| V050 | `subset_not_greater` | error | Repeaters above enrolment; trained teachers above all teachers |
| V060 | `ratio_band` | warning | Pupil-teacher ratio outside a plausible band |
| V070 | `mandatory_missing` | warning | A mandatory cell empty for a reference year |
| V080 | `reference_series_agreement` | info | Computed ratio drifting from the ratio the source publishes |

V080 is the pipeline checking its own arithmetic: the gross enrolment ratio it
computes from counts is compared against the ratio the source publishes
directly. Across 28 country-years the mean absolute difference is 0.97
percentage points and the largest is 3.13, which is what validates the
population apportionment described below.

Adding a rule means adding an entry here and, at most, one small function
decorated with `@check("name")` in `validation.py`.

## Indicators

Formulas are documented in [`config/indicators.yaml`](config/indicators.yaml)
and implemented in `indicators.py`, so a reviewer can check the code against
the stated methodology without reading the code.

- **GER** — gross enrolment ratio
- **OOSR** — out-of-school rate (SDG 4.1.4), from the published count rather
  than as a residual of a net rate
- **GPIA** — gender parity index (SDG 4.5.1), with the 0.97–1.03 parity band
- **PTR**, **TRTEA** — pupil-teacher ratio and share of trained teachers (SDG 4.c)
- **REPRATE** — repetition rate

The net enrolment rate is deliberately absent: it needs enrolment by single
age, which no open database publishes. Saying so is better than approximating
it and calling it a net rate.

## The review application

![Country review](docs/img/country-review.png)

Five views: **release overview** (the checklist and findings by rule),
**country review** (findings, indicator time series, parity against the band,
and the downloadable review report), **validation rules** (the rule catalogue
and a filterable findings table), **indicator explorer** (cross-country
comparison), and **templates** (build a pre-filled template on demand).

The application reads either a folder of workbooks or files uploaded through
the browser, so a regional adviser can check a single country's submission
without a local Python environment.

## Design decisions

**Reading is label-driven, not address-driven.** Countries move rows and
re-save from different Excel builds. Ingestion locates data by its row and
column labels, and normalises measure names across the five template
languages, so a French workbook and an English one produce identical records.

**Nothing is dropped silently.** A workbook that cannot be parsed appears in
the read log with its error, not as an absence. A release that is short two
countries should say so.

**Gaps stay gaps.** Where the source publishes nothing, the cell is empty and
V070 reports it. Filling a hole with a carried-forward value would make the
release look complete and be wrong.

**Every derived value is traceable.** The snapshot loader emits a provenance
row for each cell it writes, recording whether the value was published
directly, recovered from a published share and its base, or obtained as a
residual.

**Configuration over code.** Survey structure, validation thresholds,
indicator definitions and translations are all data files.

## Data and provenance

[`data/raw/`](data/raw) holds the snapshot exactly as the World Bank API
returned it, with [`source.json`](data/raw/source.json) recording the endpoint,
the retrieval date and the series update date. Two transformations are applied,
both reversible arithmetic on published numbers and both logged:

1. a published percentage is multiplied by its published base to recover a
   count — female enrolment from the female share, for instance;
2. a five-year population band is apportioned to single ages on a uniform
   assumption, which is needed because official school-age ranges (6–11 for
   primary) straddle the published 5–9 and 10–14 bands.

The second is an approximation, and V080 is how it is kept honest.
[`docs/methodology.md`](docs/methodology.md) sets both out in full.

Source data is World Bank Open Data, CC BY 4.0.

## Testing

```bash
pytest -q        # 48 tests
```

The suite covers template generation in all five languages, round-tripping a
renamed workbook, graceful handling of an unreadable file, the published
values surviving template-fill-read unchanged, the Ghana 2021 inconsistency
being caught, indicator formulas against a hand calculation, the computed
gross ratio tracking the published one, and the full CLI run producing the
database and the reports.

## Project layout

```
sdg4_pipeline/
  schema.py        survey structure: ISCED levels, blocks, age bands, years
  sources/         loading the published snapshot, with provenance
  i18n.py          translation lookup
  templates.py     multi-year dynamic template generation
  submissions.py   filling country templates from the snapshot
  ingest.py        reading country workbooks into a tidy table
  validation.py    the rule engine
  indicators.py    SDG 4 indicator calculations
  consolidate.py   SQLite and Parquet databases, run manifest
  reports.py       country indicator review reports
  cli.py           command line
config/            validation rules, indicator definitions, translations
data/raw/          the published snapshot and its provenance
docs/              methodology notes and example outputs
tests/             pytest suite
app.py             Streamlit review application
```

## Author

**Abdoulaye Haidara** — data analysis and digital systems, Bamako, Mali.
Previously a data and NLP consultancy for the United Nations mission in Mali
(MINUSMA) and distance-learning programme management for Mali's national
employment agency (ANPE).

## License

MIT — see [LICENSE](LICENSE). The data in `data/raw/` is World Bank Open Data,
licensed CC BY 4.0.
