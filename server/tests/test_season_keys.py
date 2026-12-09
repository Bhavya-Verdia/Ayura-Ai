"""Every season the calendar can return reaches every engine's season table.

The calendar names Hemant, Shishir and Vasant without the final -a and the tables
are keyed hemanta, shishira, vasanta, so for half the year the diet brief said
'no specific season provided' and yoga's seasonal boost was silent."""
from datetime import date

from engine.seasonal import get_current_season, ritu_key


def _all_seasons():
    return {get_current_season(date(2026, m, d)).name for m in range(1, 13) for d in (1, 16)}


def test_the_calendar_returns_all_six_ritus():
    assert len(_all_seasons()) == 6


def test_every_season_reaches_the_diet_brief_and_engine():
    from services.diet_brief_builder import SEASON_GUIDANCE
    from services import diet_plan_engine as dpe
    for name in _all_seasons():
        assert ritu_key(name) in SEASON_GUIDANCE, name
        assert dpe._SEASON_VIRYA.get(ritu_key(name.lower())) is not None, name


def test_every_season_reaches_yoga():
    from services.yoga_plan_engine import _get_season_boost
    for name in _all_seasons():
        assert _get_season_boost(name.lower()), name
