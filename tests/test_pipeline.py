"""The whole chain must run and produce the deliverables."""
import json

from sdg4_pipeline.cli import main
from sdg4_pipeline.consolidate import load_database, prefill_map
from sdg4_pipeline.templates import build_template


def test_cli_run_produces_database_and_reports(submissions_dir, tmp_path):
    code = main(["run", "-i", str(submissions_dir), "-o", str(tmp_path)])
    assert code == 0

    manifest = json.loads((tmp_path / "database" / "manifest.json").read_text())
    assert manifest["row_counts"]["submissions"] > 0
    assert manifest["errors"] >= 1

    tables = load_database(tmp_path / "database" / "sdg4_survey.sqlite")
    assert {"submissions", "indicators", "findings", "quality_checklist"} <= set(tables)

    reports = list((tmp_path / "reports").glob("review_*.xlsx"))
    assert len(reports) == len(manifest["countries"])
    assert list((tmp_path / "reports").glob("review_*.html"))


def test_strict_mode_exits_non_zero_on_errors(submissions_dir, tmp_path):
    assert main(["validate", "-i", str(submissions_dir), "-o", str(tmp_path), "--strict"]) == 2


def test_prefill_round_trips_into_a_new_template(submissions, tmp_path, survey):
    values = prefill_map(submissions, "Mali")
    assert values
    path = build_template(
        "Mali", lang="fr", survey=survey, prefill=values, output_dir=tmp_path
    )
    from openpyxl import load_workbook

    ws = load_workbook(path)["ENR"]
    # historical years are pre-filled, so the first data cell carries a value
    assert ws.cell(row=6, column=3).value is not None
