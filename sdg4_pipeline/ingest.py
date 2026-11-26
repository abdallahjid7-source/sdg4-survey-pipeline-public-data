"""Read country workbooks into one tidy table.

Countries return the template renamed, re-saved from different Excel builds,
and occasionally with rows reordered. Reading is therefore driven by the row
and column labels found in the file rather than by fixed cell addresses, and
every file is read defensively: a workbook that cannot be parsed is reported,
never silently dropped.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from .schema import BLOCKS_BY_CODE

log = logging.getLogger(__name__)

TIDY_COLUMNS = [
    "country", "block", "level", "age", "year", "measure", "value", "source_file",
]


@dataclass
class ReadResult:
    """Outcome of reading one workbook."""

    path: Path
    country: str | None = None
    metadata: dict = field(default_factory=dict)
    frame: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=TIDY_COLUMNS))
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _read_metadata(wb) -> dict:
    """Pull the hidden ``__key__`` block from the information sheet."""
    meta: dict = {}
    for ws in wb.worksheets:
        for row in ws.iter_rows(min_col=1, max_col=2, max_row=40, values_only=True):
            key = row[0]
            if isinstance(key, str) and key.startswith("__") and key.endswith("__"):
                meta[key.strip("_")] = row[1]
        if meta:
            break
    return meta


def _header_map(ws, n_label: int) -> dict[int, tuple[int, str]]:
    """Map worksheet column -> (year, measure) using the two header rows."""
    mapping: dict[int, tuple[int, str]] = {}
    current_year: int | None = None
    for col in range(n_label + 1, ws.max_column + 1):
        top = ws.cell(row=4, column=col).value
        if top is not None:
            token = str(top).split()[0]
            if token.isdigit():
                current_year = int(token)
        measure = ws.cell(row=5, column=col).value
        if current_year is None or measure is None:
            continue
        mapping[col] = (current_year, _normalise_measure(str(measure)))
    return mapping


_MEASURE_ALIASES = {
    "total": "total", "ensemble": "total", "всего": "total",
    "male": "male", "masculin": "male", "hombres": "male", "masculino": "male", "мужчины": "male",
    "female": "female", "féminin": "female", "feminin": "female", "mujeres": "female",
    "feminino": "female", "женщины": "female",
}


def _normalise_measure(label: str) -> str:
    key = label.strip().lower()
    if key in _MEASURE_ALIASES:
        return _MEASURE_ALIASES[key]
    if "train" in key or "formé" in key or "capacit" in key or "подготов" in key:
        return "trained_total"
    return key


def _coerce(value) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        cleaned = value.replace(" ", "").replace(" ", "").replace(",", "")
        if cleaned in {"", "-", "..", "n/a", "N/A"}:
            return None
        try:
            return float(cleaned)
        except ValueError:
            return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def read_workbook(path: Path | str) -> ReadResult:
    """Read one country workbook into tidy rows."""
    path = Path(path)
    result = ReadResult(path=path)
    try:
        wb = load_workbook(path, data_only=True, read_only=False)
    except Exception as exc:  # noqa: BLE001 - surfaced to the caller as an error row
        result.errors.append(f"cannot open workbook: {exc}")
        return result

    result.metadata = _read_metadata(wb)
    country = result.metadata.get("country") or path.stem.split("_")[1:2]
    result.country = country if isinstance(country, str) else (country[0] if country else path.stem)

    records: list[dict] = []
    for code, block in BLOCKS_BY_CODE.items():
        if code not in wb.sheetnames:
            result.errors.append(f"missing sheet: {code}")
            continue
        ws = wb[code]
        n_label = {"level": 2, "age": 1, "level_age": 3}[block.row_dimension]
        columns = _header_map(ws, n_label)
        if not columns:
            result.errors.append(f"{code}: no year/measure header found")
            continue

        for row in range(6, ws.max_row + 1):
            first = ws.cell(row=row, column=1).value
            if first is None:
                continue
            if block.row_dimension == "level":
                level, age = str(first).strip(), None
            elif block.row_dimension == "age":
                level, age = None, _coerce(first)
                if age is None:
                    continue
            else:
                level = str(first).strip()
                age = _coerce(ws.cell(row=row, column=3).value)
            for col, (year, measure) in columns.items():
                value = _coerce(ws.cell(row=row, column=col).value)
                if value is None:
                    continue
                records.append(
                    {
                        "country": result.country,
                        "block": code,
                        "level": level,
                        "age": None if age is None else int(age),
                        "year": int(year),
                        "measure": measure,
                        "value": value,
                        "source_file": path.name,
                    }
                )

    result.frame = pd.DataFrame(records, columns=TIDY_COLUMNS)
    if result.frame.empty:
        result.errors.append("no data values found")
    return result


def read_folder(folder: Path | str, pattern: str = "*.xlsx") -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read every workbook in ``folder``.

    Returns the consolidated tidy table and a one-row-per-file read log, so a
    failed submission is visible in the log instead of vanishing.
    """
    folder = Path(folder)
    frames, log_rows = [], []
    for path in sorted(folder.glob(pattern)):
        if path.name.startswith("~$"):
            continue
        res = read_workbook(path)
        log_rows.append(
            {
                "source_file": path.name,
                "country": res.country,
                "rows_read": len(res.frame),
                "status": "ok" if res.ok else "error",
                "messages": "; ".join(res.errors),
                "template_version": res.metadata.get("template_version"),
                "language": res.metadata.get("language"),
            }
        )
        if not res.frame.empty:
            frames.append(res.frame)
        if res.errors:
            log.warning("%s: %s", path.name, "; ".join(res.errors))

    data = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=TIDY_COLUMNS)
    return data, pd.DataFrame(log_rows)
