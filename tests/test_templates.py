"""Templates must be generated in every language and survive a round trip."""
from openpyxl import load_workbook

from sdg4_pipeline.i18n import languages, t
from sdg4_pipeline.schema import BLOCKS
from sdg4_pipeline.templates import TEMPLATE_VERSION, build_template


def test_every_language_builds(tmp_path, survey):
    for lang in languages():
        path = build_template("Testland", lang=lang, survey=survey, output_dir=tmp_path)
        assert path.exists(), lang
        wb = load_workbook(path)
        for block in BLOCKS:
            assert block.code in wb.sheetnames, f"{lang}: missing {block.code}"


def test_every_level_and_block_is_translated():
    for lang in languages():
        for code in ("PREPRIM", "PRIM", "SEC"):
            assert t(code, lang, section="levels") != code, (lang, code)
        for code in ("ENR", "POP", "TEACH", "OOS", "REP"):
            assert t(code, lang, section="blocks") != code, (lang, code)


def test_metadata_is_machine_readable(tmp_path, survey):
    path = build_template("Testland", lang="pt", survey=survey, output_dir=tmp_path)
    info = load_workbook(path).worksheets[0]
    meta = {
        str(r[0]).strip("_"): r[1]
        for r in info.iter_rows(min_col=1, max_col=2, max_row=40, values_only=True)
        if isinstance(r[0], str) and r[0].startswith("__")
    }
    assert meta["template_version"] == TEMPLATE_VERSION
    assert meta["country"] == "Testland"
    assert meta["language"] == "pt"


def test_historical_years_are_locked(tmp_path, survey):
    path = build_template("Testland", survey=survey, output_dir=tmp_path)
    ws = load_workbook(path)["ENR"]
    assert ws.protection.sheet is True
    assert ws.cell(row=6, column=3).protection.locked is True


def test_translation_falls_back_to_english():
    assert t("total", "xx") == t("total", "en")
    assert t("not_a_key", "fr") == "not_a_key"
