"""Build the Multi-Year Dynamic Templates (MYDTs).

One call produces a country workbook for a survey round in a given language,
with historical years pre-filled and locked, live Excel formulas for the
internal consistency checks, cell-level data validation and a machine-readable
metadata sheet that the ingestion step relies on.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

from . import i18n
from .schema import (
    AGE_BANDS,
    BANDS_BY_CODE,
    BLOCKS,
    BLOCKS_BY_CODE,
    LEVELS,
    LEVELS_BY_CODE,
    SINGLE_LEVEL_BLOCKS,
    Block,
    SurveyRound,
    default_round,
)

TEMPLATE_VERSION = "3.0.0"

# --- styling ---------------------------------------------------------------
UIS_BLUE = "1F4E79"
HEADER_FILL = PatternFill("solid", fgColor=UIS_BLUE)
LOCKED_FILL = PatternFill("solid", fgColor="D9D9D9")
INPUT_FILL = PatternFill("solid", fgColor="FFFFFF")
DERIVED_FILL = PatternFill("solid", fgColor="FFF2CC")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=10)
LABEL_FONT = Font(bold=True, size=10)
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)

FIRST_DATA_ROW = 6


def _block_rows(block: Block) -> list[tuple]:
    """Row keys for a block, in sheet order."""
    if block.row_dimension == "band":
        return [(band.code,) for band in AGE_BANDS]
    only = SINGLE_LEVEL_BLOCKS.get(block.code)
    if only:
        return [(only,)]
    return [(lv.code,) for lv in LEVELS]


def _row_label_columns(block: Block) -> int:
    return 2


def _row_label(block: Block, code: str, lang: str) -> str:
    """Human-readable label for a row key."""
    if block.row_dimension == "band":
        band = BANDS_BY_CODE.get(code)
        return f"{i18n.t('age', lang)} {band.label}" if band else code
    return i18n.t(code, lang, section="levels")


def column_for(block: Block, year: int, measure: str, years: list[str] | list[int]) -> int:
    """1-based worksheet column of a (year, measure) cell."""
    offset = _row_label_columns(block)
    yi = list(years).index(year)
    mi = list(block.measures).index(measure)
    return offset + yi * len(block.measures) + mi + 1


def _write_block_sheet(
    wb: Workbook,
    block: Block,
    survey: SurveyRound,
    lang: str,
    prefill: Mapping[tuple, float] | None,
) -> Worksheet:
    ws = wb.create_sheet(block.code)
    years = survey.all_years
    n_label = _row_label_columns(block)

    ws["A1"] = i18n.t(block.code, lang, section="blocks")
    ws["A1"].font = Font(bold=True, size=13, color=UIS_BLUE)
    ws["A2"] = block.note
    ws["A2"].font = Font(italic=True, size=9, color="595959")

    # header: year band over measure columns
    first_header = i18n.t("age", lang) if block.row_dimension == "band" else i18n.t("level", lang)
    labels = [first_header, ""]
    for i, text in enumerate(labels, start=1):
        c = ws.cell(row=4, column=i, value=text)
        c.fill, c.font, c.alignment, c.border = HEADER_FILL, HEADER_FONT, CENTER, BORDER
        ws.cell(row=5, column=i).fill = HEADER_FILL
        ws.cell(row=5, column=i).border = BORDER

    for year in years:
        first = column_for(block, year, block.measures[0], years)
        last = first + len(block.measures) - 1
        suffix = f" {i18n.t('historical', lang)}" if year in survey.historical_years else ""
        c = ws.cell(row=4, column=first, value=f"{year}{suffix}")
        c.fill, c.font, c.alignment, c.border = HEADER_FILL, HEADER_FONT, CENTER, BORDER
        if last > first:
            ws.merge_cells(start_row=4, start_column=first, end_row=4, end_column=last)
        for measure in block.measures:
            col = column_for(block, year, measure, years)
            m = ws.cell(row=5, column=col, value=i18n.t(measure, lang))
            m.fill, m.font, m.alignment, m.border = HEADER_FILL, HEADER_FONT, CENTER, BORDER
            ws.column_dimensions[get_column_letter(col)].width = 13

    ws.column_dimensions["A"].width = 14
    ws.column_dimensions["B"].width = 32

    validation = DataValidation(
        type="whole", operator="greaterThanOrEqual", formula1="0", allow_blank=True
    )
    validation.error = "Enter a whole number of persons, or leave blank if not available."
    validation.errorTitle = "Invalid value"
    ws.add_data_validation(validation)

    for r, key in enumerate(_block_rows(block), start=FIRST_DATA_ROW):
        ws.cell(row=r, column=1, value=key[0]).font = LABEL_FONT
        ws.cell(row=r, column=2, value=_row_label(block, key[0], lang))
        for i in range(1, n_label + 1):
            ws.cell(row=r, column=i).border = BORDER

        for year in years:
            historical = year in survey.historical_years
            for measure in block.measures:
                col = column_for(block, year, measure, years)
                cell = ws.cell(row=r, column=col)
                cell.border = BORDER
                cell.number_format = "#,##0"
                if historical:
                    cell.fill = LOCKED_FILL
                    cell.protection = Protection(locked=True)
                    if prefill is not None:
                        cell.value = prefill.get((block.code, *key, year, measure))
                else:
                    cell.fill = INPUT_FILL
                    cell.protection = Protection(locked=False)
                    validation.add(cell)

    ws.freeze_panes = ws.cell(row=FIRST_DATA_ROW, column=n_label + 1)
    ws.protection.sheet = True
    ws.protection.enable()
    return ws


def _write_info_sheet(wb: Workbook, survey: SurveyRound, lang: str, country: str) -> Worksheet:
    ws = wb.create_sheet(i18n.t("sheet_info", lang), 0)
    ws["A1"] = f"{i18n.t('workbook_title', lang)} — {survey.name}"
    ws["A1"].font = Font(bold=True, size=15, color=UIS_BLUE)
    ws["A2"] = i18n.t("instructions", lang)
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells("A2:F5")
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 42

    fields = [
        ("country", country),
        ("respondent", None),
        ("email", None),
        ("institution", None),
        ("submission_date", None),
    ]
    for i, (key, value) in enumerate(fields, start=7):
        ws.cell(row=i, column=1, value=i18n.t(key, lang)).font = LABEL_FONT
        cell = ws.cell(row=i, column=2, value=value)
        cell.fill = INPUT_FILL
        cell.border = BORDER
        cell.protection = Protection(locked=False)

    # Machine-readable metadata; hidden so respondents do not edit it, but the
    # ingestion step can always identify the file even if it is renamed.
    meta = [
        ("template_version", TEMPLATE_VERSION),
        ("survey_round", survey.name),
        ("language", lang),
        ("country", country),
        ("reference_years", ",".join(str(y) for y in survey.reference_years)),
        ("historical_years", ",".join(str(y) for y in survey.historical_years)),
        ("generated_on", date.today().isoformat()),
    ]
    for i, (key, value) in enumerate(meta, start=20):
        ws.cell(row=i, column=1, value=f"__{key}__")
        ws.cell(row=i, column=2, value=value)
        for col in (1, 2):
            ws.cell(row=i, column=col).font = Font(size=8, color="A6A6A6")
            ws.row_dimensions[i].hidden = True

    ws.protection.sheet = True
    ws.protection.enable()
    return ws


def _write_checks_sheet(wb: Workbook, survey: SurveyRound, lang: str) -> Worksheet:
    """Live Excel formulas so respondents see failures before they submit."""
    ws = wb.create_sheet(i18n.t("sheet_checks", lang))
    ws["A1"] = i18n.t("sheet_checks", lang)
    ws["A1"].font = Font(bold=True, size=13, color=UIS_BLUE)
    for col, key in enumerate(["check_name", "level", "status"], start=1):
        c = ws.cell(row=3, column=col, value=i18n.t(key, lang))
        c.fill, c.font, c.alignment, c.border = HEADER_FILL, HEADER_FONT, CENTER, BORDER
    ws.column_dimensions["A"].width = 52
    ws.column_dimensions["B"].width = 32
    ws.column_dimensions["C"].width = 16

    years = survey.all_years
    row = 4
    for code in ("ENR", "TEACH", "OOS"):
        block = BLOCKS_BY_CODE[code]
        for ri, key in enumerate(_block_rows(block)):
            sheet_row = FIRST_DATA_ROW + ri
            label = (
                LEVELS_BY_CODE[key[0]].label if key[0] in LEVELS_BY_CODE else key[0]
            )
            for year in survey.reference_years:
                cols = {
                    m: get_column_letter(column_for(block, year, m, years)) + str(sheet_row)
                    for m in ("total", "male", "female")
                }
                ws.cell(row=row, column=1,
                        value=f"{code} {year} — male + female equals the total")
                ws.cell(row=row, column=2, value=label)
                ws.cell(
                    row=row,
                    column=3,
                    value=(
                        f'=IF(COUNT({code}!{cols["total"]},{code}!{cols["male"]},'
                        f'{code}!{cols["female"]})<3,"—",'
                        f'IF(ABS({code}!{cols["male"]}+{code}!{cols["female"]}'
                        f'-{code}!{cols["total"]})<=MAX(1,0.001*{code}!{cols["total"]}),'
                        f'"OK","ERROR"))'
                    ),
                )
                row += 1

    for r in range(4, row):
        for col in range(1, 4):
            ws.cell(row=r, column=col).border = BORDER
        ws.cell(row=r, column=3).alignment = CENTER
        ws.cell(row=r, column=3).fill = DERIVED_FILL
    ws.freeze_panes = "A4"
    ws.protection.sheet = True
    ws.protection.enable()
    return ws


def build_template(
    country: str,
    *,
    lang: str = "en",
    survey: SurveyRound | None = None,
    prefill: Mapping[tuple, float] | None = None,
    output_dir: Path | str = "output/templates",
) -> Path:
    """Write one country template and return the path."""
    survey = survey or default_round()
    wb = Workbook()
    wb.remove(wb.active)
    _write_info_sheet(wb, survey, lang, country)
    for block in BLOCKS:
        _write_block_sheet(wb, block, survey, lang, prefill)
    _write_checks_sheet(wb, survey, lang)

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    slug = country.replace(" ", "_")
    path = out / f"MYDT_{slug}_{lang}_{survey.reference_years[-1]}.xlsx"
    wb.save(path)
    return path


def build_all(
    countries: list[str],
    *,
    langs: list[str] | None = None,
    survey: SurveyRound | None = None,
    prefill: Mapping[str, Mapping[tuple, float]] | None = None,
    output_dir: Path | str = "output/templates",
) -> list[Path]:
    """Batch generation: every country in every requested language."""
    langs = langs or ["en"]
    paths = []
    for country in countries:
        for lang in langs:
            paths.append(
                build_template(
                    country,
                    lang=lang,
                    survey=survey,
                    prefill=(prefill or {}).get(country),
                    output_dir=output_dir,
                )
            )
    return paths
