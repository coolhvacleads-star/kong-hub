"""Big Buck Hunter (internal key alpha): last-3 projection, opponent defense, alt-line hunt."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hub import alpha_form as af  # noqa: E402
from hub import warroom_engines as we  # noqa: E402

HAMPTON_DVP = {"mult": 1.15, "rank": 1, "pos": "rb", "stat": "rush", "opp": "LV"}


def _packet(**kw):
    p = {"id": "x", "player": "Omarion Hampton", "stat": "rush_yds", "line": 60.5, "over_price": -129, "under_price": 105,
         "chosen_side": "over", "chosen_price": -129, "sim_mean": 66.0, "sim_p_side": 0.56, "novig": 0.54, "ev": 0.03,
         "vs_opp_games": 3, "dvp": HAMPTON_DVP, "form": {"l3": 105.0, "season": 62.0, "games": 10}, "alt_ladder": None}
    p.update(kw)
    return p


def test_projection_leans_on_last_three_and_defense():
    hot = af.project({"l3": 105, "season": 62, "games": 10}, 66.0, HAMPTON_DVP, None)
    cold = af.project({"l3": 62, "season": 62, "games": 10}, 66.0, HAMPTON_DVP, None)
    assert hot["proj"] > cold["proj"] + 10
    assert hot["proj"] > 85  # the Hampton case: well past the 60.5 line
    assert "soft" in hot["def_label"]
    tough = af.project({"l3": 105, "season": 62, "games": 10}, 66.0, {"mult": 0.7, "rank": 32, "pos": "rb", "stat": "rush", "opp": "X"}, None)
    assert tough["proj"] < hot["proj"]


def test_defense_factor_is_capped():
    f, _ = af.defense_factor({"mult": 3.0, "rank": 1, "pos": "rb", "stat": "rush", "opp": "LV"})
    assert f <= 1.2 + 1e-9
    f, _ = af.defense_factor({"mult": 0.1, "rank": 32, "pos": "rb", "stat": "rush", "opp": "LV"})
    assert f >= 0.8 - 1e-9


def test_shrinks_when_few_games_or_limited():
    full = af.project({"l3": 105, "season": 62, "games": 10}, 66.0, None, None)
    short = af.project({"l3": 105, "season": 62, "games": 1}, 66.0, None, None)
    hurt = af.project({"l3": 105, "season": 62, "games": 10}, 66.0, None, "questionable")
    assert short["proj"] < full["proj"] and hurt["proj"] < full["proj"]


def test_probabilities_are_monotone():
    for stat, mean in (("rush_yds", 70.0), ("rec_yds", 60.0), ("receptions", 5.0), ("pass_yds", 250.0)):
        ps = [af.p_at_least(stat, mean, r) for r in (mean * 0.5, mean, mean * 1.5)]
        assert ps[0] > ps[1] > ps[2] > 0


def test_hunt_picks_trophy_alt_when_projection_runs_past_line():
    pick = af.hunt("rush_yds", 60.5, 94.0, "over")
    assert pick and pick["line"] > 60.5 and pick["line"] <= 94.0
    assert pick["listed"] is False and pick["price"] is None  # never invent a price
    assert pick["need_price"] is not None and pick["breakeven"] is not None


def test_hunt_stays_home_without_a_real_margin():
    assert af.hunt("rush_yds", 60.5, 64.0, "over") is None


def test_hunt_with_real_ladder_takes_most_aggressive_positive_ev_rung():
    ladder = [{"line": 79.5, "over": 120}, {"line": 89.5, "over": 260}, {"line": 99.5, "over": 330}, {"line": 119.5, "over": 900}]
    pick = af.hunt("rush_yds", 60.5, 94.0, "over", ladder)
    assert pick and pick["listed"] and pick["ev"] > 0
    assert pick["price"] == {79.5: 120, 89.5: 260, 99.5: 330, 119.5: 900}[pick["line"]]
    assert pick["line"] == 99.5  # 119.5 is too long a shot (hit chance under the floor)


def test_under_mirrors():
    pick = af.hunt("receptions", 6.5, 3.0, "under")
    assert pick and pick["line"] < 6.5


def test_alpha_engine_hampton_and_pool():
    out = we.alpha(_packet())
    assert out["pick_side"] == "over"
    assert out["alt"] and out["alt"]["line"] > 60.5
    assert out["small_stake"] is True  # alt hunt = small stakes
    assert 0 < out["p"] < 1 and out["lo"] <= out["p"] <= out["hi"]
    assert "alpha" in we.CONSENSUS_KEYS
    assert we.PERSONAS["alpha"]["name"] == "Big Buck Hunter"
    assert "L3" in out["brief"] and "season" in out["brief"]


def test_alpha_without_form_falls_back():
    out = we.alpha(_packet(form=None))
    assert "proj" not in out and 0 < out["p"] < 1


def test_alpha_under_is_flagged_and_overs_come_first():
    p = _packet(stat="receptions", line=6.5, over_price=-150, under_price=120, sim_mean=5.0, chosen_side="under", chosen_price=120,
                form={"l3": 3.0, "season": 4.0, "games": 10}, dvp=None)
    out = we.alpha(p)
    assert out["pick_side"] == "under" and "UNDER" in out["brief"]
    up = we.alpha(_packet())  # plenty of over edge -> over
    assert up["pick_side"] == "over"


def test_anytime_td_long_price_is_small_stake():
    p = _packet(stat="anytime_td", line=0.5, chosen_side="yes", chosen_price=200, over_price=200, under_price=None, form=None)
    assert we.alpha(p)["small_stake"] is True


def test_nick_notes_persona_untouched():
    assert "nick_notes" in we.PERSONAS and we.PERSONAS["nick_notes"]["name"] == "Nick's Notes"


def test_defense_grade_only_applies_to_its_own_job():
    dvp = {"mult": 1.15, "rank": 1, "group": "RB_RUSH", "opp": "LV"}
    rush = af.project({"l3": 60, "season": 60, "games": 10}, 60.0, dvp, None, "rush_yds")
    rec = af.project({"l3": 60, "season": 60, "games": 10}, 60.0, dvp, None, "rec_yds")
    assert rush["proj"] > rec["proj"] and rec["def_label"] is None


def test_alpha_card_voice_and_pick_of_week_use_his_own_side():
    from hub import warroom_explain as ex
    pk = _packet()
    eng = we.alpha(pk)
    why = ex.persona_why("alpha", eng, pk)
    assert why.startswith("I'm hunting") and "Trophy" in why and "L3" in why
    card = {"packet": pk, "personas": {"alpha": {k: eng[k] for k in ("p", "lo", "hi", "stance", "pick_side", "pick_price", "pick_p", "pick_ev", "alt", "proj", "brief", "small_stake")}}}
    out = ex.picks_of_week([card])
    assert out["alpha"]["name"] == "Big Buck Hunter" and out["alpha"]["side"] == "over" and out["alpha"]["stake_cap"] == 0.03
    assert out["alpha"]["alt"]["line"] > 60.5
