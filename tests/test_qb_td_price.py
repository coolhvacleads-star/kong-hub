"""Averaging American prices across books (+102 and -111 -> '-4') broke QB passing-TD sims."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hub.sources import sportsbooks as sb  # noqa: E402
from hub.nfl_engine import _td_lambda  # noqa: E402


def _offers(*prices):
    return {("cam ward", "TEN", "pass_td"): {f"b{i}": {"over": p, "line": 1.5} for i, p in enumerate(prices)}}


def test_posted_over_averages_probabilities_not_prices():
    price = sb._posted_over(_offers(102, -111), "cam ward", "TEN", "pass_td")
    assert price is not None and abs(price) >= 100 and -112 <= price <= -100
    assert sb._posted_over(_offers(183, 172), "cam ward", "TEN", "pass_td") in range(170, 186)
    assert sb._posted_over(_offers(-102, -107), "cam ward", "TEN", "pass_td") in (-105, -104, -106)


def test_td_lambda_survives_a_bogus_price_and_tracks_the_season_rate():
    good = _td_lambda(1.15, 1.5, -104)
    bad = _td_lambda(1.15, 1.5, -4)  # defensive guard: treated as even money
    assert 1.2 < good < 2.0 and 1.2 < bad < 2.0
    # a QB far below his season rate is no longer possible from a mangled price
    assert _td_lambda(1.35, 1.5, 177) > 1.0
