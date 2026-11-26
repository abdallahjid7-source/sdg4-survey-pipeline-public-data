"""Write country submissions filled with the published data.

This stands in for the step a real round performs by email: each country gets
its template, fills it and sends it back. Here the template is filled from the
World Bank snapshot in ``data/raw/``, so every figure in the resulting
workbooks is a published figure — including the gaps, which are left empty
exactly as the source leaves them.
"""
from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from .schema import BLOCKS_BY_CODE, SurveyRound, default_round
from .sources.worldbank import COUNTRIES, build
from .templates import FIRST_DATA_ROW, _block_rows, build_template, column_for

#: Languages used for the demonstration round, to exercise the multilingual
#: templates on the way back in through ingestion.
LANGS: dict[str, str] = {
    "Mali": "fr",
    "Senegal": "fr",
    "Niger": "fr",
    "Burkina Faso": "fr",
    "Côte d'Ivoire": "en",
    "Ghana": "en",
}


def _write_values(path: Path, survey: SurveyRound, values: dict[tuple, float]) -> int:
    """Fill a generated template in place; return how many cells were written."""
    wb = load_workbook(path)
    years = survey.all_years
    written = 0
    for code, block in BLOCKS_BY_CODE.items():
        ws = wb[code]
        for r, key in enumerate(_block_rows(block), start=FIRST_DATA_ROW):
            for year in years:
                for measure in block.measures:
                    v = values.get((code, *key, year, measure))
                    if v is None:
                        continue
                    ws.cell(row=r, column=column_for(block, year, measure, years), value=v)
                    written += 1
    info = wb.worksheets[0]
    info.cell(row=8, column=2, value="National statistics office")
    info.cell(row=10, column=2, value="Ministry of Education")
    wb.save(path)
    return written


def generate_submissions(
    output_dir: Path | str = "data/submissions",
    *,
    survey: SurveyRound | None = None,
    countries: list[str] | None = None,
    data_dir: str | None = None,
) -> list[Path]:
    """Create one filled workbook per country from the published snapshot."""
    survey = survey or default_round()
    snapshot = build(data_dir)
    countries = countries or list(COUNTRIES.values())
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    paths: list[Path] = []
    for country in countries:
        lang = LANGS.get(country, "en")
        path = build_template(country, lang=lang, survey=survey, output_dir=out)
        _write_values(path, survey, snapshot.values.get(country, {}))
        paths.append(path)
    return paths
