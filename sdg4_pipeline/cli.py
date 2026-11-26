"""Command-line entry points.

``python -m sdg4_pipeline <command>`` runs each stage, and ``run`` executes the
whole chain. Every stage writes to ``output/`` and prints a short summary, so
the pipeline can be driven from a scheduler as easily as from a terminal.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

from . import __version__
from .consolidate import prefill_map, write_database
from .i18n import languages
from .indicators import compute
from .ingest import read_folder
from .reports import all_reports
from .schema import default_round
from .sources.worldbank import COUNTRIES
from .sources.worldbank import build as build_snapshot
from .submissions import generate_submissions
from .templates import build_all
from .validation import quality_control_checklist, validate_all

log = logging.getLogger("sdg4")


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(levelname)-8s %(message)s",
    )


def cmd_templates(args) -> int:
    survey = default_round(args.survey_year)
    prefill = None
    if args.prefill_from:
        from .consolidate import load_database

        tables = load_database(args.prefill_from)
        subs = tables.get("submissions")
        if subs is not None and not subs.empty:
            prefill = {c: prefill_map(subs, c) for c in subs["country"].unique()}
            log.info("pre-filling from %s", args.prefill_from)

    countries = args.countries or list(COUNTRIES.values())
    paths = build_all(
        countries, langs=args.langs, survey=survey,
        prefill=prefill, output_dir=args.output,
    )
    log.info("wrote %d templates to %s", len(paths), args.output)
    return 0


def cmd_submissions(args) -> int:
    survey = default_round(args.survey_year)
    paths = generate_submissions(args.output, survey=survey)
    log.info("wrote %d country submissions to %s", len(paths), args.output)
    return 0


def cmd_run(args) -> int:
    survey = default_round(args.survey_year)
    root = Path(args.output)

    submissions, read_log = read_folder(args.input)
    if submissions.empty:
        log.error("no data read from %s", args.input)
        return 1
    log.info(
        "read %d values from %d workbooks (%d countries)",
        len(submissions), len(read_log), submissions["country"].nunique(),
    )

    reference = build_snapshot().reference
    findings = validate_all(
        submissions, reference_years=survey.reference_years, reference=reference
    )
    countries = sorted(submissions["country"].dropna().unique())
    checklist = quality_control_checklist(findings, countries)
    errors = int((findings["severity"] == "error").sum()) if not findings.empty else 0
    warnings = int((findings["severity"] == "warning").sum()) if not findings.empty else 0
    log.info("validation: %d errors, %d warnings", errors, warnings)

    indicators = compute(submissions)
    log.info("computed %d indicator values", len(indicators))

    manifest = write_database(
        submissions, indicators, findings, checklist, read_log,
        output_dir=root / "database", release=survey.name,
    )
    reports = all_reports(
        indicators, findings, countries,
        reference_year=survey.reference_years[-1],
        output_dir=root / "reports", release=survey.name,
    )
    log.info("wrote %d report files", len(reports))

    print()
    print(checklist.to_string(index=False))
    print()
    print(f"database : {manifest['database']}")
    print(f"reports  : {root / 'reports'}")
    return 2 if (errors and args.strict) else 0


def cmd_validate(args) -> int:
    survey = default_round(args.survey_year)
    submissions, read_log = read_folder(args.input)
    if submissions.empty:
        log.error("no data read from %s", args.input)
        return 1
    findings = validate_all(
        submissions, reference_years=survey.reference_years,
        reference=build_snapshot().reference,
    )
    countries = sorted(submissions["country"].dropna().unique())
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    findings.to_csv(out / "findings.csv", index=False)
    checklist = quality_control_checklist(findings, countries)
    checklist.to_csv(out / "quality_checklist.csv", index=False)
    print(checklist.to_string(index=False))
    errors = int((findings["severity"] == "error").sum()) if not findings.empty else 0
    return 2 if (errors and args.strict) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sdg4_pipeline",
        description="SDG 4 Education Survey: template automation, validation and consolidation.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--survey-year", type=int, default=2024)
    sub = p.add_subparsers(dest="command", required=True)

    t = sub.add_parser("templates", help="generate country templates")
    t.add_argument("--countries", nargs="*")
    t.add_argument("--langs", nargs="*", default=["en"], choices=languages())
    t.add_argument("--prefill-from", help="SQLite database from a previous release")
    t.add_argument("-o", "--output", default="output/templates")
    t.set_defaults(func=cmd_templates)

    s = sub.add_parser("submissions", help="build country submissions from the published snapshot")
    s.add_argument("-o", "--output", default="data/submissions")
    s.set_defaults(func=cmd_submissions)

    v = sub.add_parser("validate", help="validate submissions only")
    v.add_argument("-i", "--input", default="data/submissions")
    v.add_argument("-o", "--output", default="output/validation")
    v.add_argument("--strict", action="store_true", help="exit non-zero when errors are found")
    v.set_defaults(func=cmd_validate)

    r = sub.add_parser("run", help="full pipeline: read, validate, compute, consolidate, report")
    r.add_argument("-i", "--input", default="data/submissions")
    r.add_argument("-o", "--output", default="output")
    r.add_argument("--strict", action="store_true")
    r.set_defaults(func=cmd_run)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _setup_logging(args.verbose)
    pd.set_option("display.width", 160)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
