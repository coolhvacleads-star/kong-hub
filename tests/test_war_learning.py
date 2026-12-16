"""Grading, CLV and walk-forward math for the War Room learning loop."""

import json
from pathlib import Path

import pytest

from hub import war_learning as wl


def test_implied_and_novig():
    assert wl.implied(-110) == pytest.approx(0.5238, abs=1e-4)
    assert wl.implied(150) == pytest.approx(0.4)
    assert wl.novig(-110, -110) == pytest.approx(0.5)
    # one-sided market strips the assumed hold
    assert wl.novig(-110, None) == pytest.approx(0.5238 / 1.045, abs=1e-4)
    assert wl.hold(-110, -110) == pytest.approx(0.0476, abs=1e-4)


def test_fair_american_round_trip():
    assert wl.fair_american(0.5) == -100
    assert wl.fair_american(0.6) == -150
    assert wl.fair_american(0.25) == 300
    assert wl.fair_american(None) is None


def test_profit_and_kelly_caps():
    assert wl.profit(-110, True) == pytest.approx(0.9091, abs=1e-4)
    assert wl.profit(+200, True) == pytest.approx(2.0)
    assert wl.profit(-110, False) == -1.0
    # 60% at +100: full Kelly 0.20, quarter 0.05
    assert wl.kelly_units(0.6, 100) == 0.05
    # cap holds for long-shot TDs
    assert wl.kelly_units(0.4, 400, 0.25, cap=0.03) == 0.03
    assert wl.kelly_units(0.3, -200) == 0.0


def test_best_price_line_shopping():
    assert wl.best_price({"dk": -115, "fd": -105}) == ("fd", -105)
    assert wl.best_price({"dk": 120, "fd": 110}) == ("dk", 120)
    assert wl.best_price({}) == (None, None)


def test_shrunk_rate_pulls_small_samples_to_half():
    assert wl.shrunk_rate(4, 4) == pytest.approx((4 + 50) / 104, abs=1e-4)
    assert wl.shrunk_rate(0, 0) is None
    assert abs(wl.shrunk_rate(600, 1000) - 0.5) < abs(0.6 - 0.5)


def test_clv_same_line_price_moved_toward_bet():
    # bet over at -110; close over -130 / under +110 -> fair over ~0.548 > 0.524 break-even
    out = wl.clv("receptions", "over", 4.5, -110, 4.5, -130, 110)
    assert out["clv_pts"] > 0
    assert out["line_move"] == 0
    # the under at the same spot lost value
    out_u = wl.clv("receptions", "under", 4.5, -110, 4.5, -130, 110)
    assert out_u["clv_pts"] < 0


def test_clv_line_move_counts_toward_side():
    up = wl.clv("rec_yds", "over", 50.5, -110, 55.5, -110, -110)
    down = wl.clv("rec_yds", "over", 50.5, -110, 45.5, -110, -110)
    assert up["clv_pts"] > 0 > down["clv_pts"]
    assert up["line_move"] == 5.0
    # unders mirror
    u = wl.clv("rec_yds", "under", 50.5, -110, 45.5, -110, -110)
    assert u["clv_pts"] > 0 and u["line_move"] == 5.0


def test_clv_missing_inputs():
    assert wl.clv("receptions", "over", 4.5, None, 4.5, -110, -110) is None
    assert wl.clv("receptions", "over", 4.5, -110, None, -110, -110) is None


def _row(stat, p, y, op=-110, up=-110, pp=None, fl=None):
    row = {"stat": stat, "p": p, "nv": 0.5, "y": y, "side": "over" if p >= 0.5 else "under", "line": 4.5, "op": op, "up": up,
           "pp": pp or {"professor": p, "alpha": p, "actuary": p, "coordinator": p, "nick_notes": 0.5}}
    if fl is not None:
        row.update({"fl": fl, "fo": -110, "fu": -110})
    return row


def test_walk_forward_never_scores_training_weeks():
    weeks = {1: [_row("receptions", 0.7, 1.0)] * 5, 2: [_row("receptions", 0.7, 0.0)] * 3}
    out = wl.walk_forward(weeks)
    assert out["tested"] == [2]
    assert out["by_week"]["2"]["trained_on"] == [1]
    sim = out["total"]["plain_sim"]
    assert sim["n"] == 3 and sim["wins"] == 0 and sim["losses"] == 3
    assert sim["units"] == -3.0
    room = out["total"]["war_room"]
    # 0.7 vs -110 clears the 4% EV gate, so the War Room bets all three and loses them
    assert room["n"] == 3 and room["wins"] == 0


def test_persona_records_grades_leans_and_brier():
    weeks = {10: [_row("receptions", 0.6, 1.0), _row("receptions", 0.6, 0.0), _row("receptions", 0.51, 1.0)]}
    rec = wl.persona_records(weeks)
    prof = rec["professor"]
    assert prof["brier_n"] == 3
    assert prof["n"] == 2  # 0.51 is inside the 3-point lean band
    assert prof["wins"] == 1 and prof["losses"] == 1
    assert prof["brier"] == pytest.approx(((0.4) ** 2 + 0.6 ** 2 + 0.49 ** 2) / 3, abs=1e-4)


def test_graded_picks_and_refresh(tmp_path: Path):
    review = {"pow": [
        {"persona": "actuary", "player": "A", "stat": "receptions", "line": 4.5, "side": "under", "price": -110, "game": "X@Y", "result": "win"},
        {"persona": "actuary", "player": "B", "stat": "receptions", "line": 3.5, "side": "over", "price": 120, "game": "X@Y", "result": "loss"},
        {"persona": "alpha", "player": "C", "stat": "receptions", "line": 3.5, "side": "over", "price": 120, "game": "X@Y", "result": "win", "superseded": True},
    ], "botn": []}
    archive = {"board": {"X@Y": {"rows": [
        {"player": "A", "stat": "receptions", "line": 4.5, "over": 110, "under": -130, "book": "draftkings"},
    ]}}}
    (tmp_path / "week-2026-11-review.json").write_text(json.dumps(review))
    (tmp_path / "pick-archive-2026-w11.json").write_text(json.dumps(archive))
    out = wl.graded_picks(tmp_path, [11])
    act = out["personas"]["actuary"]
    assert (act["wins"], act["losses"]) == (1, 1)
    assert act["units"] == pytest.approx(0.9091 - 1.0, abs=1e-3)
    assert act["clv_n"] == 1 and act["clv"] > 0  # under closed -130 vs bet -110
    assert "alpha" not in out["personas"]  # superseded picks are not counted


def test_refresh_needs_two_weeks(tmp_path: Path):
    (tmp_path / "learning.json").write_text(json.dumps({"history": {"10": [_row("receptions", 0.6, 1.0)]}}))
    assert wl.refresh(tmp_path)["refreshed"] is False


def test_refit_if_stale_stamps_eta(tmp_path: Path):
    from hub.warroom_brain import ETA
    rows = {str(w): [_row("receptions", 0.6, float(i % 2)) for i in range(6)] for w in (10, 11)}
    (tmp_path / "learning.json").write_text(json.dumps({"history": rows}))
    (tmp_path / "warroom_brain.json").write_text(json.dumps({"version": 3, "weights": {}}))
    out = wl.refit_if_stale(tmp_path)
    brain = json.loads((tmp_path / "warroom_brain.json").read_text())
    assert brain["eta"] == ETA and out.get("rebuilt")
    # second call is a no-op
    assert wl.refit_if_stale(tmp_path).get("rebuilt") is False
