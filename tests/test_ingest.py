"""Reading must be robust to language, renaming and unreadable files."""
import pandas as pd

from sdg4_pipeline.ingest import read_folder, read_workbook
from sdg4_pipeline.sources.worldbank import COUNTRIES


def test_every_submission_is_read(read_log):
    assert len(read_log) == len(COUNTRIES)
    assert (read_log["status"] == "ok").all()
    assert read_log["rows_read"].min() > 0


def test_french_and_english_templates_yield_the_same_measures(submissions):
    fr = set(submissions[submissions["country"] == "Mali"]["measure"].unique())
    en = set(submissions[submissions["country"] == "Ghana"]["measure"].unique())
    assert {"total", "male", "female"} <= fr
    assert {"total", "male", "female"} <= en


def test_renaming_a_file_does_not_lose_the_country(submissions_dir, tmp_path):
    source = next(submissions_dir.glob("*Mali*.xlsx"))
    target = tmp_path / "submission_final_v3.xlsx"
    target.write_bytes(source.read_bytes())
    assert read_workbook(target).country == "Mali"


def test_unreadable_file_is_reported_not_dropped(tmp_path):
    (tmp_path / "broken.xlsx").write_text("this is not a workbook")
    data, log = read_folder(tmp_path)
    assert data.empty
    assert len(log) == 1
    assert log.iloc[0]["status"] == "error"


def test_values_are_numeric(submissions):
    assert pd.api.types.is_numeric_dtype(submissions["value"])


def test_round_trip_preserves_a_known_value(submissions):
    """Mali's 2023 primary enrolment survives template, fill and read-back."""
    v = submissions[
        (submissions.country == "Mali") & (submissions.block == "ENR")
        & (submissions.level == "PRIM") & (submissions.year == 2023)
        & (submissions.measure == "total")
    ]["value"].iloc[0]
    assert v == 2973205


def test_gaps_in_the_source_remain_gaps(submissions):
    niger_preprim = submissions[
        (submissions.country == "Niger") & (submissions.block == "ENR")
        & (submissions.level == "PREPRIM") & (submissions.year == 2023)
    ]
    assert niger_preprim.empty
