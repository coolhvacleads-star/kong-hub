"""Sanity gate: every simulated side of the published week must add up.

Runs the real engine on every game in the week file and fails on garbage
receiving math (yards per catch, catch rate, team totals that do not match the QB).

Local run:  KONG_WEEK_FILE=/path/to/week-2026-13.json pytest tests/test_week_sim_sanity.py
CI:         the publish step writes the week file earlier in the same job (KONG_REQUIRE_WEEK=1 on full publishes).
"""

import copy
import glob
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from hub.nfl_engine import simulate_matchup  # noqa: E402
from hub.sim_guard import validate_sim  # noqa: E402


def _week_file() -> str | None:
    explicit = os.environ.get("KONG_WEEK_FILE")
    if explicit:
        return explicit
    found = sorted(path for path in glob.glob(os.path.join(ROOT, "pwa", "data", "week-*.json")) if re.search(r"week-\d{4}-\d{2}\.json$", path))
    return found[-1] if found else None


def _games() -> list[dict]:
    path = _week_file()
    if not path or not os.path.exists(path):
        if os.environ.get("KONG_REQUIRE_WEEK"):
            raise RuntimeError("week file missing; the publish step must write it before the sanity gate")
        return []
    with open(path, encoding="utf-8") as handle:
        return json.load(handle).get("games") or []


GAMES = _games()


def _spec(game: dict) -> dict:
    spec = copy.deepcopy(game["engine"])
    weather = game.get("weather")
    if isinstance(weather, dict):
        spec["weather"] = weather
        for key in ("wind_mph", "wind_late_mph", "gust_mph", "gust_late_mph", "hours"):
            if weather.get(key) is not None:
                spec[key] = weather[key]
    return spec


def test_week_file_has_games():
    if not GAMES and not os.environ.get("KONG_REQUIRE_WEEK"):
        pytest.skip("no week file locally; set KONG_WEEK_FILE")
    assert GAMES, "week file has no games"


@pytest.mark.parametrize("game", GAMES, ids=[g.get("id", str(i)) for i, g in enumerate(GAMES)])
def test_sim_receiving_math(game):
    if not game.get("engine"):
        pytest.skip("no engine spec for this game")
    sim = simulate_matchup(_spec(game), n=300, seed=20261206)
    bad = validate_sim(sim, game.get("id", ""))
    assert not bad, "sim failed sanity:\n  " + "\n  ".join(bad)
