"""Tests for Week 15 fixes: QB ATD BOTN bias, Juicy Matchup prop-matched defense, L3, and bet-side rank colors."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hub.nfl_engine import _anchor_anytime
from hub.warroom import _document, _name_botn
from hub.matchup_edges import _bet_rank, _rank_tier, build


def test_anchor_anytime_caps_qb_and_longshots_at_market():
    qb = {"pos": "QB", "_lam_rtd": 0.35, "_lam_ctd": 0.0, "bookTd": 0.22}
    _anchor_anytime(qb)
    import math
    p_qb = 1.0 - math.exp(-(qb["_lam_rtd"] + qb["_lam_ctd"]))
    assert p_qb <= 0.22 + 1e-6

    wr_long = {"pos": "WR", "_lam_rtd": 0.0, "_lam_ctd": 0.40, "bookTd": 0.25}
    _anchor_anytime(wr_long)
    p_wr = 1.0 - math.exp(-(wr_long["_lam_rtd"] + wr_long["_lam_ctd"]))
    assert p_wr <= 0.25 + 1e-6


def test_botn_prefers_real_bet_and_diversifies_from_qb_atd():
    qb_atd = {
        "packet": {"id": "Cam Ward|anytime_td|0.5", "player": "Cam Ward", "pos": "QB", "stat": "anytime_td"},
        "decision": {"verdict": "PASS", "ev": 0.19, "stake": 0.03, "side": "yes", "thin": True},
        "consensus": {},
    }
    wr_over = {
        "packet": {"id": "Ja'Marr Chase|rec_yds|94.5", "player": "Ja'Marr Chase", "pos": "WR", "stat": "rec_yds"},
        "decision": {"verdict": "PASS", "ev": 0.07, "stake": 0.03, "side": "over", "thin": True},
        "consensus": {},
    }
    cards = [qb_atd, wr_over]
    _name_botn(cards)
    doc = _document({"season": 2026, "week": 15}, cards, status="rules", calls=0)
    assert doc["bet_of_the_night"]["player"] == "Ja'Marr Chase"


def test_bet_side_rank_and_colors():
    # Over: 1st-most allowed is 1st (green), 32nd-most is 32nd (red)
    assert _bet_rank(1, False) == 1 and _rank_tier(1) == "good"
    assert _bet_rank(12, False) == 12 and _rank_tier(12) == "good"
    assert _bet_rank(15, False) == 15 and _rank_tier(15) == "mid"
    assert _bet_rank(28, False) == 28 and _rank_tier(28) == "bad"
    # Under: flips so stingiest defense (over_rank 32) becomes 1st (green)!
    assert _bet_rank(32, True) == 1 and _rank_tier(1) == "good"
    assert _bet_rank(1, True) == 32 and _rank_tier(32) == "bad"


def test_matchup_edges_prop_matched_defense_for_rb_rec_and_qb_rush():
    week = {
        "season": 2026, "week": 15,
        "games": [{"id": "KC@DAL", "away": "KC", "home": "DAL", "total": 49.5, "home_spread": 3.5, "kickoff_ct": "Sun 3:25 PM CT", "day": "sunday", "lineup": {"away": {}, "home": {}}}],
        "players": [
            {
                "name": "Test RB", "team": "KC", "opp": "DAL", "pos": "RB", "game": "KC@DAL",
                "proj_carries": 6.0, "proj_targets": 5.0, "role_carries": 5.5, "role_targets": 4.8,
                "snap_pct_szn": 0.62, "snap_pct_l3": 0.68,
                "stats": {
                    "rec_yds": {"mean": 42.0, "line": 30.5, "over": -110, "under": -110, "book": "DK"},
                },
            },
            {
                "name": "Test QB", "team": "KC", "opp": "DAL", "pos": "QB", "game": "KC@DAL", "qb1": True,
                "proj_carries": 6.0, "proj_targets": 0.0, "snap_pct_szn": 1.0, "snap_pct_l3": 1.0,
                "stats": {
                    "rush_yds": {"mean": 46.0, "line": 32.5, "over": -110, "under": -110, "book": "DK"},
                },
            },
        ],
    }
    team_stats = {"teams": {"DAL": {"def": {"rush_ypg": 149.5, "rush_ypg_rank": 32, "pass_ypg": 234.3, "pass_ypg_rank": 26}}}}
    dvp = {"teams": {"DAL": {"RB_REC": {"ypg": 35.4, "rank": 10, "mult_yds": 1.15}, "RB_RUSH": {"ypg": 115.4, "rank": 2, "mult_yds": 1.15}}}}
    pbp = {"DAL": {"pass_ypg_l3": 240.0, "rush_ypg_l3": 142.0, "qb_rush_ypg": 28.5, "qb_rush_ypg_l3": 31.0, "qb_rush_ypg_rank": 3, "epa_db": 0.08, "epa_db_l3": 0.11, "epa_db_rank": 6, "ypc": 4.9, "ypc_l3": 5.1, "ypc_rank": 4, "epa_rush": 0.05}, "_league": {"qb_rush_ypg": 20.0, "epa_db": 0.0, "ypc": 4.3, "epa_rush": 0.0}}
    out = build(week, team_stats, None, pbp, dvp)
    by_name = {e["player"]: e for e in out["edges"]}
    rb_labels = [f["label"] for f in by_name["Test RB"]["factors"]]
    qb_labels = [f["label"] for f in by_name["Test QB"]["factors"]]
    assert "Defense vs RB receiving" in rb_labels
    assert "Pass D" in rb_labels
    assert "Run D (all rushers)" not in rb_labels
    assert "Defense vs QB rushing" in qb_labels
    assert "Run D (all rushers)" in qb_labels
    assert "Pass D" not in qb_labels
    assert "Player form (Season vs L3)" in rb_labels
