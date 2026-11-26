# SDG 4 Education Survey — data processing and template automation

A reproducible Python pipeline for a national education survey round: it
**generates the multi-year dynamic templates**, **reads the workbooks countries
return**, **validates them against documented rules**, **computes SDG 4
indicators**, **consolidates everything into a database**, and **publishes
country indicator review reports** — with a Streamlit application on top so
that the people who own the data can run a review round without writing code.

The repository ships synthetic submissions for six West African countries, so
the whole chain runs end to end on a clean clone in under a minute.

![Release overview](docs/img/overview.png)

---

## Why this exists

Survey rounds fail in predictable ways. A country returns the template renamed
and re-saved from a different Excel build. A sex breakdown no longer adds up to
its total. Single ages stop summing to the level total after a last-minute
correction. An enrolment figure doubles year on year because a new region was
folded in. None of these are hard to find once you look — but looking by hand,
across a hundred workbooks and five reference years, is where the time goes and
where mistakes survive into a release.

This pipeline makes every one of those checks explicit, declarative and
repeatable, and puts the result in front of a reviewer as a release decision
per country: **cleared**, **review**, or **blocked**.

## What it does

| Stage | Module | Output |
|---|---|---|
| Build templates | `templates.py` | One Excel workbook per country and language, historical years pre-filled and locked, live in-sheet formulas, cell-level data validation |
| Read submissions | `ingest.py` | One tidy table of every reported value, plus a read log with one row per file |
| Validate | `validation.py` | Findings table and a per-country quality-control checklist |
| Compute indicators | `indicators.py` | GER, NER, out-of-school rate, pupil-teacher ratio, trained teachers, repetition, gender parity |
| Consolidate | `consolidate.py` | SQLite and Parquet databases, plus a run manifest with checksums |
| Report | `reports.py` | Country indicator review reports in Excel and standalone HTML |
| Review | `app.py` | Streamlit application over all of the above |

## Quickstart

```bash
git clone https://github.com/abdallahjid7-source/sdg4-survey-pipeline.git
cd sdg4-survey-pipeline
pip install -r requirements.txt

python -m sdg4_pipeline synth     # create six synthetic country submissions
python -m sdg4_pipeline run       # read, validate, compute, consolidate, report
streamlit run app.py              # open the review application
```

`run` prints the release decision for every country:

```
      country  errors  warnings  status  rules_triggered
 Burkina Faso       1         0 blocked             V020
Côte d'Ivoire       1         1 blocked       V020, V040
        Ghana       5         0 blocked V001, V010, V030
         Mali       0         0 cleared                —
        Niger       1         0 blocked             V010
      Senegal       0         0 cleared                —
```

Other commands:

```bash
python -m sdg4_pipeline templates --langs en fr es pt ru      # build blank templates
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
  they send the file back, whether the sex breakdown adds up and whether single
  ages sum to the level total. Catching an error in the country office is
  cheaper than catching it in the consolidation run.
- **Cell-level data validation** rejects non-integer and negative entries at the
  point of entry.
- **Hidden machine-readable metadata** (template version, language, country,
  reference years) means a renamed file is still identified correctly.
- **Five languages** — English, French, Spanish, Portuguese and Russian — are
  generated from one translation file. Adding a language is a configuration
  change.

```bash
python -m sdg4_pipeline templates --countries Mali --langs fr
```

## Validation rules

Rules live in [`config/validation_rules.yaml`](config/validation_rules.yaml),
not in the code, so a methodologist can tune a threshold between rounds without
a code change or a release.

| ID | Check | Severity | What it catches |
|---|---|---|---|
| V001 | `non_negative` | error | Negative values |
| V010 | `sex_sum` | error | Male + female ≠ total |
| V020 | `age_cohort_sum` | error | Single ages do not sum to the level total |
| V021 | `age_outside_official_range` | warning | Implausible share of under- or over-age enrolment |
| V030 | `enrolment_exceeds_population` | error | More children enrolled at an age than the reported population |
| V040 | `year_on_year_change` | warning | Year-on-year change beyond the plausibility band |
| V050 | `subset_not_greater` | error | Repeaters above enrolment; trained teachers above all teachers |
| V060 | `ratio_band` | warning | Pupil-teacher ratio outside a plausible band |
| V070 | `mandatory_missing` | warning | A mandatory cell left empty for a reference year |

Adding a rule means adding an entry here and, at most, one small function
decorated with `@check("name")` in `validation.py`.

## Indicators

Formulas are documented in [`config/indicators.yaml`](config/indicators.yaml)
and implemented in `indicators.py`, so a reviewer can check the code against
the stated methodology without reading the code. `test_indicators.py`
recomputes one cell by hand and compares it to the pipeline's answer.

- **GER** — gross enrolment ratio
- **NER** — net enrolment rate, restricted to the official age group
- **OOSR** — out-of-school rate (SDG 4.1.4), from the adjusted net rate
- **GPIA** — gender parity index (SDG 4.5.1), with the 0.97–1.03 parity band
- **PTR**, **TRTEA** — pupil-teacher ratio and share of trained teachers (SDG 4.c)
- **REPRATE** — repetition rate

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

**Configuration over code.** Survey structure, validation thresholds,
indicator definitions and translations are all data files. A new survey round
is a configuration change.

**The defects are part of the demo.** The synthetic submissions deliberately
carry five error patterns — a sex mismatch, an age-cohort gap, an implausible
jump, a negative value, and enrolment above population — so that running the
pipeline shows the checks working rather than an empty findings table.

## Testing

```bash
pytest -q        # 34 tests
```

The suite covers template generation in all five languages, round-tripping a
renamed workbook, graceful handling of an unreadable file, each injected defect
firing its intended rule, indicator formulas against a hand calculation, and
the full CLI run producing the database and the reports.

## Project layout

```
sdg4_pipeline/
  schema.py        survey structure: ISCED levels, blocks, reference years
  i18n.py          translation lookup
  templates.py     multi-year dynamic template generation
  ingest.py        reading country workbooks into a tidy table
  validation.py    the rule engine
  indicators.py    SDG 4 indicator calculations
  consolidate.py   SQLite and Parquet databases, run manifest
  reports.py       country indicator review reports
  synth.py         synthetic submissions for the demo
  cli.py           command line
config/            validation rules, indicator definitions, translations
docs/              methodology notes
tests/             pytest suite
app.py             Streamlit review application
```

## Data

No real country data is distributed here. `synth.py` fabricates plausible
submissions calibrated to published participation patterns in West Africa.
To run the pipeline on real data, point `--input` at a folder of completed
templates.

## Author

**Abdoulaye Haidara** — data analysis and digital systems, Bamako, Mali.
Previously a data and NLP consultancy for the United Nations mission in Mali
(MINUSMA) and distance-learning programme management for Mali's national
employment agency (ANPE).

## License

MIT — see [LICENSE](LICENSE).
