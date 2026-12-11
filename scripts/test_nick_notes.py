"""Sanity checks for the Nick's Notes War Room persona."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import json
import tempfile

import hub.nick_notes as nn
from hub.nick_notes import load, lookup_player, parse_grade, score_packet, tag_from_text, hub_notes
from hub.warroom_engines import CONSENSUS_KEYS, PERSONAS, evaluate, log_odds_pool


def check(cond, msg):
    if not cond:
        raise SystemExit("FAIL: " + msg)
    print("ok:", msg)


def main() -> int:
    check(parse_grade("C+/B-")[1] == (6 + 7) / 2, "slash grades average")
    check(parse_grade("A-")[0] == "A-", "A- parses")
    data = load()
    check("DET" in data["grades"] and data["grades"]["DET"]["def"] == "C-", "DET D is C-")
    check(lookup_player("Jahmyr Gibbs", "DET")["tag"] == "trust", "Gibbs is trusted")
    check(lookup_player("Omarion Hampton", "LAC")["tag"] == "watch", "Hampton is the Chargers exception")

    gibbs = score_packet({
        "player": "Jahmyr Gibbs", "team": "DET", "opp": "TB", "stat": "rush_yds",
        "line": 79.5, "chosen_side": "over", "chosen_price": -110, "pos": "RB",
        "over_price": -110, "under_price": -110,
    })
    check(gibbs["stance"] == "over", "Gibbs vs TB is an over")
    check("stud" in (gibbs["note"] or "").lower() or "trusted" in (gibbs["note"] or "").lower(), "Gibbs reason names the tag")
    check("TB D" in gibbs["note"], "Gibbs reason names opponent defense")
    check(gibbs["p_over"] >= 0.53, "Gibbs p_over clears 53%")

    jets = score_packet({
        "player": "Breece Hall", "team": "NYJ", "opp": "LAC", "stat": "receptions",
        "line": 3.5, "chosen_side": "over", "chosen_price": -110, "pos": "RB",
        "over_price": -110, "under_price": -110,
    })
    check(jets["stance"] == "pass" and jets["excluded"], "Jets players are excluded")

    pit = score_packet({
        "player": "Jaylen Warren", "team": "PIT", "opp": "MIN", "stat": "rush_yds",
        "line": 55.5, "chosen_side": "over", "chosen_price": -110, "pos": "RB",
        "over_price": -110, "under_price": -110,
    })
    check(pit["stance"] == "pass" and pit["under_blocked"] and not pit["under_rule"], "Steelers vs Vikings D (A) points to an under, which Nick's Notes never plays (pass)")
    for stat, line in (("rush_yds", 55.5), ("rec_yds", 30.5)):
        for side in ("over", "under"):
            res = score_packet({"player": "Jaylen Warren", "team": "PIT", "opp": "MIN", "stat": stat, "line": line, "chosen_side": side,
                                "chosen_price": -110, "pos": "RB", "over_price": -110, "under_price": -110})
            check(res["stance"] in {"over", "yes", "pass"}, f"never an under ({stat}, board side {side})")

    atd = score_packet({
        "player": "Javonte Williams", "team": "DAL", "opp": "TEN", "stat": "anytime_td",
        "line": 0.5, "chosen_side": "yes", "chosen_price": 165, "pos": "RB",
        "over_price": 165, "under_price": None,
    })
    check(atd["small_stake"], "ATD at +165 is small stake only")

    engines = evaluate({
        "player": "Jahmyr Gibbs", "team": "DET", "opp": "TB", "stat": "rush_yds",
        "line": 79.5, "chosen_side": "over", "chosen_price": -110, "pos": "RB",
        "sim_p_side": 0.58, "novig": 0.52, "ev": 0.06, "vs_opp_games": 2,
        "over_price": -110, "under_price": -110,
    })
    check("nick_notes" in engines and "nick_notes" in PERSONAS, "evaluate includes nick_notes")
    pooled, _ = log_odds_pool(engines, {k: 0.25 for k in CONSENSUS_KEYS})
    check(0 < pooled < 1, "consensus pool still runs without nick_notes voting")
    # Per-player notes.json (schema v2): read into the persona, seeded persona copies skipped, Won't do skipped.
    check(tag_from_text("fade him, bad OL") == "fade" and tag_from_text("really trust this guy") == "trust" and tag_from_text("hmm") is None, "free-text notes map to tags")
    blob = {"version": 2, "notes": [
        {"id": "a", "date": "2026-12-12", "team": "KC", "player": "Xavier Worthy", "kind": "player", "text": "love him, trust him", "status": "New"},
        {"id": "b", "date": "2026-12-12", "team": "DET", "player": "Jahmyr Gibbs", "kind": "player", "text": "fade this week, banged up", "status": "New"},
        {"id": "c", "date": "2026-12-12", "team": "SEA", "kind": "team", "text": "no trust in this offense", "status": "New"},
        {"id": "d", "date": "2026-12-12", "team": "DEN", "player": "Somebody", "kind": "player", "text": "trust", "status": "Won't do"},
        {"id": "seed-x", "team": "DET", "player": "Jahmyr Gibbs", "kind": "player", "text": "seed", "source": "persona"},
        {"id": "legacy", "date": "2026-11-01", "category": "UI", "text": "bigger buttons", "status": "Done"},
    ]}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "notes.json"
        path.write_text(json.dumps(blob))
        got = hub_notes(path)
        check(len(got) == 3 and {n["player"] for n in got if n["kind"] == "player"} == {"Xavier Worthy", "Jahmyr Gibbs"}, "hub_notes keeps active player/team notes only")
        old = nn.HUB_NOTES
        nn.HUB_NOTES = path
        nn.load.cache_clear()
        try:
            check(lookup_player("Xavier Worthy", "KC")["tag"] == "trust", "per-player note makes Worthy trusted")
            check(lookup_player("Jahmyr Gibbs", "DET")["tag"] == "fade", "newest per-player note overrides the old tag (fade)")
            worthy = score_packet({"player": "Xavier Worthy", "team": "KC", "opp": "TB", "stat": "rec_yds", "line": 55.5, "chosen_side": "over",
                                   "chosen_price": -110, "pos": "WR", "over_price": -110, "under_price": -110})
            check(worthy["stance"] == "over", "a trusted per-player note produces an over")
            gibbs2 = score_packet({"player": "Jahmyr Gibbs", "team": "DET", "opp": "TB", "stat": "rush_yds", "line": 79.5, "chosen_side": "over",
                                   "chosen_price": -110, "pos": "RB", "over_price": -110, "under_price": -110})
            check(gibbs2["stance"] == "pass" and gibbs2["excluded"], "a fade note excludes the player")
            check("SEA" in load()["team_no_trust"], "a team-level no-trust note is read")
        finally:
            nn.HUB_NOTES = old
            nn.load.cache_clear()
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
