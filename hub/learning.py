"""Learning loop from the weekly review. Read by the War Room, the parlay desk and the PWA board.

pwa/data/learning.json holds, per market, how much to trust the sim versus the no-vig
price (w), plus an over-side give-back. Missing or broken file means no change.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "pwa" / "data" / "learning.json"


@lru_cache(maxsize=1)
def load() -> dict:
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def adjust_over(stat: str, p_over, novig_over) -> tuple[float | None, float | None]:
    """Blend the sim's over probability toward the no-vig over, then give back the over shift.

    v88: the sim's weight is capped per stat (V88["max_w"], from the Week 9-13 backtest: only a fraction of the
    sim's gap to the line held up), a one-sided line shrinks toward 0.5 instead of passing through, and neither
    side is ever priced above V88["p_cap"] (0.62).

    Returns (adjusted p_over, weight used). Anytime TD is untouched.
    """
    from hub.v88 import V88, cap_side
    if p_over is None or stat == "anytime_td":
        return p_over, None
    data = load()
    weights = data.get("w") or {}
    ceiling = V88["max_w"].get(stat)
    if stat not in weights and ceiling is None:
        return p_over, None
    w = float(weights.get(stat, ceiling))
    w = max(0.0, min(1.0, w))
    if ceiling is not None:
        w = min(w, float(ceiling))
    shift = max(0.0, min(0.04, float(data.get("over_shift") or 0.0)))
    anchor = 0.5 if novig_over is None else float(novig_over)
    p = anchor + w * (float(p_over) - anchor) - shift
    return cap_side(max(0.02, min(0.98, p))), w


def persona_lesson(key: str) -> str | None:
    return ((load().get("personas") or {}).get(key)) or None
