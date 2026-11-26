"""SDG 4 Education Survey — data processing and template automation.

A reproducible pipeline that generates multi-year dynamic templates, reads the
workbooks countries return, validates them against documented rules, computes
SDG 4 indicators, consolidates everything into a database and publishes
country indicator review reports.
"""
__version__ = "0.3.0"

from .schema import BLOCKS, LEVELS, SurveyRound, default_round  # noqa: F401
