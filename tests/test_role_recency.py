"""Role recency: last-3 weighted most, no old-season inflation, thin vs-opp splits barely move, part-timers held to role."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hub import nfl_factors as nf  # noqa: E402
from hub import role_cap as rc  # noqa: E402


def test_recent_blend_leans_on_last_three_and_trusts_a_collapse():
    assert nf.recent_blend(4.0, 2.0) > 2.0 + 0.5 * 2.0 * 0.9 - 0.2
    # last 3 far below the season: trust it
    assert abs(nf.recent_blend(0.5, 3.0) - (0.85 * 0.5 + 0.15 * 3.0)) < 1e-9
    assert nf.recent_blend(None, 2.0) == 2.0


def test_route_tprr_ignores_last_year_and_follows_snaps():
    rows = [{"week": w, "targets": t} for w, t in zip(range(1, 12), [3, 2, 4, 1, 2, 1, 2, 2, 1, 1, 0])]
    snaps = [{"week": w, "offense_pct": p} for w, p in zip(range(1, 12), [.6, .6, .6, .5, .5, .45, .4, .4, .35, .35, .35])]
    out = nf.blended_route_tprr(rows, snaps, 0.9, 34.0)
    assert out and out["snap_l3"] < out["snap_szn"]
    assert out["route_pct"] < 0.9 * out["snap_szn"]  # recent snaps pull route share down
    assert out["tprr"] < out["tprr_szn"] + 1e-9      # a cold last 3 pulls targets per route down
    assert nf.blended_route_tprr(rows[:3], snaps[:3], 0.9, 34.0) is None  # thin current sample: old path


def test_part_timer_is_capped_even_when_a_teammate_is_out():
    out_wr = {"name": "WR1", "pos": "WR", "status": "out", "role_targets": 8.0, "tgt_pg": 8.0}
    ridley = {"name": "R", "pos": "WR", "status": "active", "_weight": 4.87, "role_targets": 1.13, "role_n": 3, "snap_pct_l3": 0.35}
    tate = {"name": "T", "pos": "WR", "status": "active", "_weight": 7.34, "role_targets": 8.8, "role_n": 3, "snap_pct_l3": 0.8}
    other = {"name": "O", "pos": "TE", "status": "active", "_weight": 3.0, "role_targets": 3.0, "role_n": 3, "snap_pct_l3": 0.7}
    rc.apply_high_usage_cap([out_wr, ridley, tate, other])
    assert ridley["_weight"] < 2.5
    assert tate["_weight"] >= 7.34  # full-time starter keeps the vacated work (and gets some of Ridley's)


def test_qb_touchdowns_not_recency_blended():
    logs = [{"team": "TEN", "week": w, "season": 2026, "pass_attempts": 34, "completions": 21, "pass_yards": 230,
             "pass_tds": t} for w, t in zip(range(1, 10), [2, 2, 1, 2, 2, 1, 2, 0, 0])]
    out = nf.qb_pass_rates(logs, "TEN")
    szn = sum([2, 2, 1, 2, 2, 1, 2, 0, 0]) / 9
    assert out["pass_td_pg"] > 0.8 * szn
