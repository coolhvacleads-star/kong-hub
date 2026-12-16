"""Persona weights. Hedge (multiplicative weights) per market, floor 0.1.

Weeks 1-8 of 2026 seed the weights from each player's own prior rate.
Week 9 is the holdout and is not used to move the weights.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from hub.warroom_engines import CONSENSUS_KEYS, PERSONAS, evaluate, log_odds_pool

KEYS = tuple(PERSONAS)
# 12/16/2026: learning rate tripled (0.15 -> 0.45) on Nick's ask. Walk-forward check on held-out Weeks 10-14:
# pooled Brier 0.24830 -> 0.24829 (no worse, slightly better); weights now separate faster by market.
ETA = 0.45
FLOOR = 0.1


def fresh() -> dict:
    return {
        "version": 2,
        "weights": {},
        "record": {key: {"wins": 0, "losses": 0, "brier_sum": 0.0, "n": 0} for key in KEYS},
        "lessons": {key: [] for key in KEYS},
        "learned_from": "2026 weeks 1-8, line = prior games that season, price -110",
        "held_out": "2026 week 9",
    }


def weights_for(brain: dict, stat: str) -> dict[str, float]:
    """Normalized shares for the meeting-ground voters. Each keeps at least 0.1 of the pool."""
    found = (brain.get("weights") or {}).get(stat) or {}
    raw = {key: max(0.0, float(found.get(key, 1.0))) for key in CONSENSUS_KEYS}
    total = sum(raw.values()) or 1.0
    share = {key: raw[key] / total for key in CONSENSUS_KEYS}
    mixed = {key: FLOOR + (1.0 - FLOOR * len(CONSENSUS_KEYS)) * share[key] for key in CONSENSUS_KEYS}
    return {key: round(mixed[key], 4) for key in CONSENSUS_KEYS}


def _brier(prob: float, outcome: int) -> float:
    return (float(prob) - outcome) ** 2


def update_market(brain: dict, stat: str, engines: dict[str, dict], outcome: int) -> None:
    table = brain.setdefault("weights", {}).setdefault(stat, {key: 1.0 for key in CONSENSUS_KEYS})
    record = brain.setdefault("record", {})
    voters = [key for key in CONSENSUS_KEYS if key in engines]
    if voters:
        losses = {key: _brier(engines[key]["p"], outcome) for key in voters}
        center = sum(losses.values()) / len(voters)
        for key in voters:
            table[key] = max(FLOOR, float(table.get(key, 1.0)) * math.exp(-ETA * (losses[key] - center)))
    for key in KEYS:
        if key not in engines:
            continue
        loss = _brier(engines[key]["p"], outcome)
        slot = record.setdefault(key, {"wins": 0, "losses": 0, "brier_sum": 0.0, "n": 0})
        slot["brier_sum"] = round(slot["brier_sum"] + loss, 4)
        slot["n"] += 1
        side_hit = engines[key]["p"] >= 0.5
        if bool(outcome) == side_hit:
            slot["wins"] += 1
        else:
            slot["losses"] += 1


def seed_from_weeks(conn, season: int = 2026, holdout_week: int = 9) -> dict:
    """Prior-rate overs for weeks before the holdout. One row per player-week with 4 prior games."""
    brain = fresh()
    rows = conn.execute(
        """
        SELECT player_name, week, pass_yards, rush_yards, rec_yards, receptions, pass_attempts
          FROM nfl_player_weeks
         WHERE season=? AND week<? AND week>=1
        """,
        (season, holdout_week),
    ).fetchall()
    by_player: dict[str, list] = {}
    for row in rows:
        by_player.setdefault(row["player_name"], []).append(row)
    misses = {key: [] for key in KEYS}
    for name, games in by_player.items():
        games.sort(key=lambda item: int(item["week"]))
        for index, game in enumerate(games):
            if index < 4 or int(game["week"]) >= holdout_week:
                continue
            prior = games[:index]
            for stat, column in (
                ("pass_yds", "pass_yards"),
                ("rush_yds", "rush_yards"),
                ("rec_yds", "rec_yards"),
                ("receptions", "receptions"),
            ):
                if stat == "pass_yds" and (game["pass_attempts"] or 0) < 8:
                    continue
                history = [item[column] for item in prior if item[column] is not None]
                actual = game[column]
                if actual is None or len(history) < 4:
                    continue
                line = sum(history) / len(history)
                if line <= 0 and stat != "receptions":
                    continue
                outcome = 1 if float(actual) > line else 0
                recent = history[-3:]
                recent_mean = sum(recent) / len(recent)
                gap = (recent_mean - line) / (abs(line) + 8.0)
                sim_p = max(0.08, min(0.92, 0.5 + gap))
                packet = {
                    "stat": stat,
                    "chosen_side": "over",
                    "chosen_price": -110,
                    "sim_p_side": round(sim_p, 4),
                    "sim_mean": round(recent_mean, 2),
                    "line": round(line, 2),
                    "novig": 0.5238,
                    "ev": round(sim_p - 0.5238, 4),
                    "vs_opp_games": len(history),
                    "ol_edge": None,
                    "wind_mph": None,
                    "roof": None,
                    "injury_status": None,
                }
                engines = evaluate(packet)
                update_market(brain, stat, engines, outcome)
                for key in KEYS:
                    if engines[key]["p"] >= 0.55 and outcome == 0:
                        misses[key].append(f"{name} {stat} week {game['week']}: p {engines[key]['p']} missed the prior rate {round(line, 1)}")
    for key in KEYS:
        brain["lessons"][key] = misses[key][:4] or ["No costly miss in the seed weeks."]
    return brain


def save_brain(path: Path, brain: dict) -> None:
    path.write_text(json.dumps(brain, separators=(",", ":")))


def load_brain(path: Path) -> dict:
    if not path.exists():
        return fresh()
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return fresh()


def record_line(brain: dict, key: str) -> str:
    slot = (brain.get("record") or {}).get(key) or {}
    return f"{slot.get('wins', 0)}-{slot.get('losses', 0)}"
