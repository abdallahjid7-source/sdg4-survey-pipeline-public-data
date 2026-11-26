"""Country indicator review reports.

One workbook per country, in a fixed layout so reviewers can compare
submissions side by side, plus a standalone HTML version for sharing with
the Regional Field Network and with countries themselves.
"""
from __future__ import annotations

import html
from datetime import date
from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .indicators import definitions, parity_status
from .schema import BANDS_BY_CODE, LEVELS_BY_CODE

UIS_BLUE = "1F4E79"
SEVERITY_FILL = {
    "error": PatternFill("solid", fgColor="F8CBAD"),
    "warning": PatternFill("solid", fgColor="FFE699"),
    "info": PatternFill("solid", fgColor="DDEBF7"),
}


def _level_name(code) -> str:
    text = str(code)
    if text in LEVELS_BY_CODE:
        return LEVELS_BY_CODE[text].label
    if text in BANDS_BY_CODE:
        return f"Ages {BANDS_BY_CODE[text].label}"
    return text


def _indicator_table(indicators: pd.DataFrame, country: str) -> pd.DataFrame:
    sub = indicators[(indicators["country"] == country) & (indicators["sex"] == "total")]
    if sub.empty:
        return pd.DataFrame()
    table = sub.pivot_table(
        index=["indicator", "level"], columns="year", values="value", aggfunc="first"
    ).round(2)
    table = table.reset_index()
    table["level"] = table["level"].map(_level_name)
    defs = definitions()
    table.insert(
        1, "indicator_name",
        table["indicator"].map(lambda i: defs.get(i.replace("GPIA_", ""), {}).get("name", i)),
    )
    return table


def _parity_table(indicators: pd.DataFrame, country: str, year: int | None) -> pd.DataFrame:
    sub = indicators[
        (indicators["country"] == country) & indicators["indicator"].str.startswith("GPIA_")
    ]
    if sub.empty:
        return pd.DataFrame()
    if year is not None:
        sub = sub[sub["year"] == year]
    out = sub.loc[:, ["indicator", "level", "year", "value"]].copy()
    out["level"] = out["level"].map(_level_name)
    out["assessment"] = out["value"].map(parity_status)
    out["value"] = out["value"].round(3)
    return out.sort_values(["indicator", "level"]).reset_index(drop=True)


def _write_sheet(ws, frame: pd.DataFrame, title: str, start: int = 1) -> int:
    ws.cell(row=start, column=1, value=title).font = Font(bold=True, size=12, color=UIS_BLUE)
    row = start + 2
    if frame.empty:
        ws.cell(row=row, column=1, value="No data.")
        return row + 2
    for j, col in enumerate(frame.columns, start=1):
        c = ws.cell(row=row, column=j, value=str(col))
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=UIS_BLUE)
        c.alignment = Alignment(horizontal="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(j)].width = max(14, min(34, len(str(col)) + 6))
    for i, record in enumerate(frame.itertuples(index=False), start=row + 1):
        for j, value in enumerate(record, start=1):
            ws.cell(row=i, column=j, value=None if pd.isna(value) else value)
    return row + len(frame) + 3


def country_report(
    country: str,
    indicators: pd.DataFrame,
    findings: pd.DataFrame,
    *,
    reference_year: int | None = None,
    output_dir: Path | str = "output/reports",
    release: str = "",
) -> Path:
    """Write the review workbook for one country."""
    from openpyxl import Workbook

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    wb = Workbook()

    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = f"Country indicator review — {country}"
    ws["A1"].font = Font(bold=True, size=15, color=UIS_BLUE)
    ws["A2"] = f"{release}  ·  generated {date.today().isoformat()}"
    ws["A2"].font = Font(italic=True, size=9, color="595959")

    sub_f = findings[findings["country"] == country]
    summary = pd.DataFrame(
        [
            {"item": "Errors", "count": int((sub_f["severity"] == "error").sum())},
            {"item": "Warnings", "count": int((sub_f["severity"] == "warning").sum())},
            {
                "item": "Release status",
                "count": "blocked" if (sub_f["severity"] == "error").any() else "cleared",
            },
        ]
    )
    nxt = _write_sheet(ws, summary, "Quality control", start=4)
    _write_sheet(ws, _parity_table(indicators, country, reference_year),
                 "Gender parity (SDG 4.5.1)", start=nxt)

    ws2 = wb.create_sheet("Indicators")
    _write_sheet(ws2, _indicator_table(indicators, country), "Indicator time series")

    ws3 = wb.create_sheet("Findings")
    cols = ["rule_id", "severity", "check", "block", "level", "age", "year",
            "measure", "observed", "expected", "message"]
    table = sub_f.loc[:, [c for c in cols if c in sub_f.columns]]
    _write_sheet(ws3, table.reset_index(drop=True), "Validation findings")
    for i, severity in enumerate(table["severity"].tolist(), start=4):
        fill = SEVERITY_FILL.get(severity)
        if fill:
            ws3.cell(row=i, column=2).fill = fill

    path = out / f"review_{country.replace(' ', '_').replace(chr(39), '')}.xlsx"
    wb.save(path)
    return path


def _html_table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return "<p class='muted'>No data.</p>"
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in frame.columns)
    body = "".join(
        "<tr>"
        + "".join(
            f"<td>{'' if pd.isna(v) else html.escape(str(v))}</td>" for v in record
        )
        + "</tr>"
        for record in frame.itertuples(index=False)
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def country_report_html(
    country: str,
    indicators: pd.DataFrame,
    findings: pd.DataFrame,
    *,
    reference_year: int | None = None,
    output_dir: Path | str = "output/reports",
    release: str = "",
) -> Path:
    """Standalone HTML version of the review report."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    sub_f = findings[findings["country"] == country]
    errors = int((sub_f["severity"] == "error").sum())
    warnings = int((sub_f["severity"] == "warning").sum())
    status = "blocked" if errors else ("review" if warnings else "cleared")

    finding_cols = [
        "rule_id", "severity", "block", "level", "age", "year",
        "observed", "expected", "message",
    ]
    findings_table = sub_f.loc[
        :, [c for c in finding_cols if c in sub_f.columns]
    ].reset_index(drop=True)

    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Country indicator review — {html.escape(country)}</title>
<style>
 body{{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;margin:0;
  padding:2rem;color:#1a1a1a;background:#fff;line-height:1.5}}
 h1{{color:#1F4E79;font-size:1.5rem;margin:0 0 .25rem}}
 h2{{color:#1F4E79;font-size:1.05rem;margin:2rem 0 .5rem}}
 .meta{{color:#666;font-size:.85rem;margin-bottom:1.5rem}}
 .pill{{display:inline-block;padding:.15rem .6rem;border-radius:999px;font-size:.8rem;
  font-weight:600}}
 .blocked{{background:#F8CBAD}} .review{{background:#FFE699}} .cleared{{background:#C6E0B4}}
 table{{border-collapse:collapse;font-size:.82rem;width:100%;margin-top:.5rem}}
 th{{background:#1F4E79;color:#fff;text-align:left;padding:.4rem .5rem;font-weight:600}}
 td{{border-bottom:1px solid #e5e5e5;padding:.35rem .5rem}}
 tr:nth-child(even) td{{background:#fafafa}}
 .muted{{color:#777;font-size:.85rem}}
</style></head><body>
<h1>Country indicator review — {html.escape(country)}</h1>
<div class="meta">{html.escape(release)} · generated {date.today().isoformat()} ·
 <span class="pill {status}">{status}</span> · {errors} errors · {warnings} warnings</div>
<h2>Gender parity (SDG 4.5.1)</h2>
{_html_table(_parity_table(indicators, country, reference_year))}
<h2>Indicator time series</h2>
{_html_table(_indicator_table(indicators, country))}
<h2>Validation findings</h2>
{_html_table(findings_table)}
</body></html>"""
    path = out / f"review_{country.replace(' ', '_').replace(chr(39), '')}.html"
    path.write_text(doc, encoding="utf-8")
    return path


def all_reports(
    indicators: pd.DataFrame,
    findings: pd.DataFrame,
    countries,
    *,
    reference_year: int | None = None,
    output_dir: Path | str = "output/reports",
    release: str = "",
) -> list[Path]:
    paths: list[Path] = []
    for country in sorted(countries):
        paths.append(country_report(country, indicators, findings,
                                    reference_year=reference_year,
                                    output_dir=output_dir, release=release))
        paths.append(country_report_html(country, indicators, findings,
                                         reference_year=reference_year,
                                         output_dir=output_dir, release=release))
    return paths
