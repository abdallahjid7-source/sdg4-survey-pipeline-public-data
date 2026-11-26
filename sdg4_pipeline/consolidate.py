"""Build the consolidated databases.

Two outputs, as the terms of reference ask: one database of the raw country
submissions and one of the computed indicators, each written to SQLite for
querying and Parquet for analysis, with a run manifest recording what went in.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


def _hash_frame(df: pd.DataFrame) -> str:
    return hashlib.sha256(
        pd.util.hash_pandas_object(df, index=False).values.tobytes()
    ).hexdigest()[:16]


def write_database(
    submissions: pd.DataFrame,
    indicators: pd.DataFrame,
    findings: pd.DataFrame,
    checklist: pd.DataFrame,
    read_log: pd.DataFrame,
    *,
    output_dir: Path | str = "output/database",
    release: str = "unspecified",
) -> dict:
    """Write every table and return the run manifest."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    db_path = out / "sdg4_survey.sqlite"

    tables = {
        "submissions": submissions,
        "indicators": indicators,
        "findings": findings,
        "quality_checklist": checklist,
        "read_log": read_log,
    }

    with sqlite3.connect(db_path) as conn:
        for name, frame in tables.items():
            frame.to_sql(name, conn, if_exists="replace", index=False)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS ix_sub_country_year "
            "ON submissions(country, year)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS ix_ind_country_indicator "
            "ON indicators(country, indicator)"
        )

    for name, frame in tables.items():
        try:
            frame.to_parquet(out / f"{name}.parquet", index=False)
        except Exception:
            # Mixed-type columns (a numeric observation next to a textual
            # expectation) cannot be typed by Arrow; store them as text.
            coerced = frame.copy()
            for col in coerced.columns:
                if coerced[col].dtype == object:
                    coerced[col] = coerced[col].astype("string")
            try:
                coerced.to_parquet(out / f"{name}.parquet", index=False)
            except Exception:  # pragma: no cover - parquet engine optional
                frame.to_csv(out / f"{name}.csv", index=False)

    manifest = {
        "release": release,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "database": str(db_path),
        "countries": sorted(submissions["country"].dropna().unique().tolist()),
        "years": sorted(int(y) for y in submissions["year"].dropna().unique()),
        "row_counts": {name: int(len(frame)) for name, frame in tables.items()},
        "errors": 0 if findings.empty else int((findings["severity"] == "error").sum()),
        "warnings": 0 if findings.empty else int((findings["severity"] == "warning").sum()),
        "submissions_checksum": _hash_frame(submissions),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


DEFAULT_DB = "output/database/sdg4_survey.sqlite"


def load_database(path: Path | str = DEFAULT_DB) -> dict[str, pd.DataFrame]:
    """Read every table back, for the dashboard or for analysis."""
    path = Path(path)
    if not path.exists():
        return {}
    with sqlite3.connect(path) as conn:
        names = pd.read_sql_query(
            "SELECT name FROM sqlite_master WHERE type='table'", conn
        )["name"].tolist()
        return {n: pd.read_sql_query(f"SELECT * FROM {n}", conn) for n in names}


def prefill_map(submissions: pd.DataFrame, country: str) -> dict[tuple, float]:
    """Values keyed for the template writer, so next round opens pre-filled."""
    sub = submissions[submissions["country"] == country]
    out: dict[tuple, float] = {}
    for r in sub.itertuples(index=False):
        if r.block == "ENR_AGE":
            key = (r.block, r.level, int(r.age), int(r.year), r.measure)
        elif r.block == "POP":
            key = (r.block, int(r.age), int(r.year), r.measure)
        else:
            key = (r.block, r.level, int(r.year), r.measure)
        out[key] = r.value
    return out
