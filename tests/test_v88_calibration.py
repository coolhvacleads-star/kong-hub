"""v88 calibration: constants match between Python and JS, the market blend is capped, QB volume and TD lift apply."""

import copy
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from hub import v88  # noqa: E402
from hub.v88 import V88, cap_side, v88_td  # noqa: E402


def test_js_constants_match_python():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    code = "const s=require(process.argv[1]);process.stdout.write(JSON.stringify(s.V88))"
    out = subprocess.run([node, "-e", code, os.path.join(ROOT, "pwa", "sim-engine.js")], capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == json.loads(json.dumps(V88))


def test_js_td_lift_matches_python():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    code = "const s=require(process.argv[1]);process.stdout.write(JSON.stringify([0.02,0.1,0.3,0.7].map(p=>['QB','RB','WR','TE'].map(q=>s.v88Td(p,q)))))"
    out = subprocess.run([node, "-e", code, os.path.join(ROOT, "pwa", "sim-engine.js")], capture_output=True, text=True, check=True)
    got = json.loads(out.stdout)
    for i, p in enumerate([0.02, 0.1, 0.3, 0.7]):
        for j, pos in enumerate(["QB", "RB", "WR", "TE"]):
            assert abs(got[i][j] - v88_td(p, pos)) < 1e-9


def test_td_lift_raises_small_probabilities_and_stays_bounded():
    for pos in ("QB", "RB", "WR", "TE"):
        last = 0.0
        for p in (0.01, 0.05, 0.1, 0.2, 0.4, 0.7, 0.85):
            lifted = v88_td(p, pos)
            assert lifted >= p - 1e-12
            assert lifted <= V88["td_cap"] + 1e-12
            assert lifted >= last - 1e-12  # monotonic
            last = lifted
    assert v88_td(0.05, "WR") > 1.5 * 0.05


def test_cap_side_is_symmetric():
    assert cap_side(0.9) == pytest.approx(0.62)
    assert cap_side(0.1) == pytest.approx(0.38)
    assert cap_side(0.5) == 0.5


def test_adjust_over_caps_and_ceilings():
    from hub.learning import adjust_over
    p, w = adjust_over("rec_yds", 0.99, 0.55)
    assert p <= V88["p_cap"] + 1e-9 and w <= V88["max_w"]["rec_yds"] + 1e-9
    p, _ = adjust_over("rush_yds", 0.01, 0.45)
    assert p >= 1 - V88["p_cap"] - 1e-9
    # A one-sided line shrinks toward 0.5 instead of passing the raw sim through.
    p, _ = adjust_over("pass_yds", 0.9, None)
    assert 0.5 < p < 0.62 + 1e-9
    # Anytime TD is not blended here.
    assert adjust_over("anytime_td", 0.3, 0.2) == (0.3, None)


def _sanity():
    import importlib.util
    spec = importlib.util.spec_from_file_location("kong_sanity", os.path.join(ROOT, "tests", "test_week_sim_sanity.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_qb_volume_and_yards_per_attempt_applied():
    sanity = _sanity()
    games = [g for g in sanity.GAMES if g.get("engine")]
    if not games:
        pytest.skip("no week file locally; set KONG_WEEK_FILE")
    from hub.nfl_engine import simulate_matchup
    keep = copy.deepcopy(V88)
    old_att = new_att = old_yds = new_yds = 0.0
    n = 0
    try:
        for game in games[:3]:
            spec = sanity._spec(game)
            V88.update(qb_att_delta=0.0, qb_ypa_mult=1.0)
            base = simulate_matchup(copy.deepcopy(spec), n=400, seed=88)
            V88.update(keep)
            new = simulate_matchup(copy.deepcopy(spec), n=400, seed=88)
            for side in ("away", "home"):
                for a, b in zip(base[side]["players"], new[side]["players"]):
                    if a.get("pos") == "QB" and (a.get("att") or 0) >= 15:
                        old_att += a["att"]; new_att += b["att"]
                        old_yds += a["passYds"]; new_yds += b["passYds"]
                        n += 1
    finally:
        V88.update(keep)
    assert n >= 3
    assert new_att < old_att  # fewer attempts
    assert new_yds / new_att > old_yds / old_att  # more yards per attempt
    assert abs(new_yds - old_yds) < 0.06 * old_yds  # yards stay near, not over-corrected
