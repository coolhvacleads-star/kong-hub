"""Score board props from Nick's own scouting notes and team grades only.

Trusted players and weak opposing defenses push overs. Fade / no-trust players
are excluded.

v88: this persona plays OVERS (and anytime yes) ONLY. A note that points at an under (Steelers vs a strong D,
a pressured QB, windy Soldier Field, a fade) becomes a pass, never an under. The other War Room personas may
still play unders. Per-player and per-team notes Nick adds in the Notes tab (pwa/data/notes.json, schema v2)
are read in load() and merged with data/nick_notes/nick_notes.json.
"""

from __future__ import annotations

import csv
import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTES_DIR = ROOT / "data" / "nick_notes"
HUB_NOTES = ROOT / "pwa" / "data" / "notes.json"
VALID_TAGS = {"trust", "watch", "streaky", "pressure_qb", "split_back", "low_trust", "fade"}
_FADE = re.compile(r"\b(fade|no[- ]?trust|(?:do not|don'?t|dont|not|never) trust(?:ed)?|avoid|stay away|downgrade|sit him|bust)\b", re.I)
_STREAKY = re.compile(r"\b(streaky|boom[- ]or[- ]bust|inconsistent|erratic)\b", re.I)
_WATCH = re.compile(r"\b(watch|monitor|keep an eye|maybe|may become|worth a look)\b", re.I)
_TRUST = re.compile(r"\b(trust(?:ed)?|love|stud|best|awesome|reliable|smash|bet on|hammer|great|solid|target|like him|good)\b", re.I)

GRADE_POINTS = {
    "A+": 12, "A": 11, "A-": 10,
    "B+": 9, "B": 8, "B-": 7,
    "C+": 6, "C": 5, "C-": 4,
    "D+": 3, "D": 2, "D-": 1,
    "F": 0,
}

TEAM_ALIAS = {"JAC": "JAX", "WSH": "WAS", "WAS": "WAS", "LA": "LAR", "STL": "LAR", "OAK": "LV", "SD": "LAC"}

PASSING_STATS = {"pass_yds", "pass_att", "completions", "pass_td", "rec_yds", "receptions", "rec_td"}
QB_PASS_STATS = {"pass_yds", "pass_att", "completions", "pass_td"}
RUSH_STATS = {"rush_yds", "rush_att", "rush_td"}
INDOOR = {"indoor", "dome", "canopy", "closed", "retractable"}
EXCLUDE_TAGS = {"fade", "no-trust", "downgrade"}
ALT_LINE = {"receptions": 3.5, "rec_yds": 29.5, "rush_yds": 49.5, "rush_att": 9.5, "pass_yds": 199.5, "completions": 19.5}
# Tiny posted lines (0.5 rec yds, 0.5 receptions) are not useful Picks of the Week.
DUST_LINE = {"receptions": 1.5, "rec_yds": 15.5, "rush_yds": 25.5, "rush_att": 4.5, "pass_yds": 125.5, "completions": 8.5, "pass_att": 12.5}

# Defenses Nick would treat as "really good against the run" for the Steelers rule.
STRONG_DEF = 9  # B+ or better


def _norm(name: str) -> str:
    text = (name or "").lower().replace("’", "'")
    text = text.replace(".", " ")
    return re.sub(r"[^a-z0-9 ]+", " ", text)
    # collapse below


def norm(name: str) -> str:
    return re.sub(r"\s+", " ", _norm(name)).strip()


_COMMON_LAST = {
    "williams", "johnson", "jones", "smith", "brown", "moore", "allen", "cook",
    "walker", "harris", "thomas", "davis", "wilson", "miller", "hall", "young",
    "green", "adams", "baker", "carter", "mitchell",
}


def short_name(name, entry=None) -> str:
    full = ((entry or {}).get("name") or name or "").strip()
    parts = full.split()
    if len(parts) >= 2 and parts[-2].lower().rstrip(".") in {"st", "st."}:
        return parts[-2] + " " + parts[-1]
    if len(parts) >= 2 and parts[-1].lower() in _COMMON_LAST:
        return parts[-2] + " " + parts[-1]
    return parts[-1] if parts else full


def team_code(code) -> str | None:
    if not code:
        return None
    raw = str(code).strip().upper()
    return TEAM_ALIAS.get(raw, raw)


def parse_grade(text: str) -> tuple[str, float]:
    """'C+/B-' -> ('C+/B-', 5.5). Unknown grades are a neutral C (5)."""
    raw = (text or "").strip().upper().replace(" ", "")
    if not raw:
        return "", 5.0
    parts = [p for p in raw.split("/") if p]
    pts = [GRADE_POINTS[p] for p in parts if p in GRADE_POINTS]
    if not pts:
        return raw, 5.0
    return raw, sum(pts) / len(pts)


def letter_for(score: float) -> str:
    closest = min(GRADE_POINTS, key=lambda k: abs(GRADE_POINTS[k] - score))
    return closest


@lru_cache(maxsize=1)
def load() -> dict:
    grades: dict[str, dict] = {}
    path = NOTES_DIR / "grades.csv"
    if path.exists():
        with path.open(newline="") as handle:
            for row in csv.DictReader(handle):
                team = team_code(row.get("team"))
                if not team:
                    continue
                off_label, off = parse_grade(row.get("off") or "")
                def_label, defense = parse_grade(row.get("def") or "")
                grades[team] = {"off": off_label, "def": def_label, "off_score": off, "def_score": defense}
    notes = {}
    notes_path = NOTES_DIR / "nick_notes.json"
    if notes_path.exists():
        notes = json.loads(notes_path.read_text())
    players = []
    by_alias: dict[str, list[dict]] = {}
    for raw in notes.get("players") or []:
        entry = dict(raw)
        entry["team"] = team_code(entry.get("team"))
        entry["_names"] = [norm(entry.get("name") or "")] + [norm(a) for a in (entry.get("aliases") or [])]
        players.append(entry)
        for alias in entry["_names"]:
            if alias:
                by_alias.setdefault(alias, []).append(entry)
    team_no_trust = {team_code(t) for t in (notes.get("team_no_trust") or []) if team_code(t)}
    for note in hub_notes():
        if note["kind"] == "team":
            if note["team"] and note["tag"] == "fade":
                team_no_trust.add(note["team"])
            continue
        key = norm(note["player"])
        if not key:
            continue
        mine = [p for p in by_alias.get(key, []) if not note["team"] or p.get("team") in {None, note["team"]}]
        if mine:
            entry = mine[0]
            entry["note"] = (str(entry.get("note") or "") + ("; " if entry.get("note") else "") + note["text"])[:600]
            if note["tag"]:
                entry["tag"] = note["tag"]
            continue
        entry = {"name": note["player"], "team": note["team"], "tag": note["tag"], "note": note["text"],
                 "aliases": [], "source": "notes.json", "_names": [key]}
        players.append(entry)
        by_alias.setdefault(key, []).append(entry)
    return {
        "as_of": notes.get("as_of"),
        "grades": grades,
        "players": players,
        "by_alias": by_alias,
        "team_no_trust": team_no_trust,
        "team_offense_default": {team_code(k): v for k, v in (notes.get("team_offense_default") or {}).items() if team_code(k)},
        "rules": notes.get("rules") or [],
    }


def tag_from_text(text: str) -> str | None:
    """Read a free-text note into one of the persona tags. No keyword means no tag (the note is shown, nothing is played)."""
    body = text or ""
    if _FADE.search(body):
        return "fade"
    if _STREAKY.search(body):
        return "streaky"
    if _WATCH.search(body):
        return "watch"
    if _TRUST.search(body):
        return "trust"
    return None


def hub_notes(path: Path | None = None) -> list[dict]:
    """Active per-player and per-team notes from notes.json. Seeded copies of the persona file are skipped (already loaded)."""
    path = path or HUB_NOTES
    try:
        blob = json.loads(path.read_text())
    except Exception:
        return []
    out = []
    for note in (blob.get("notes") if isinstance(blob, dict) else None) or []:
        if not isinstance(note, dict) or note.get("source") == "persona":
            continue
        if str(note.get("status") or "").lower().startswith("won"):
            continue
        kind = note.get("kind") or ("player" if note.get("player") else "team" if note.get("team") else "general")
        if kind not in {"player", "team"}:
            continue
        text = str(note.get("text") or "").strip()
        if not text:
            continue
        tag = note.get("tag") if note.get("tag") in VALID_TAGS else tag_from_text(text)
        out.append({"kind": kind, "team": team_code(note.get("team")), "player": str(note.get("player") or "").strip(),
                    "text": text, "tag": tag, "date": str(note.get("date") or "")})
    return sorted(out, key=lambda n: n["date"])


def lookup_player(name, team=None) -> dict | None:
    data = load()
    key = norm(name or "")
    team = team_code(team)
    if not key:
        return None
    hits = list(data["by_alias"].get(key) or [])
    if not hits and " " in key:
        last = key.split()[-1]
        hits = list(data["by_alias"].get(last) or [])
    if team:
        tagged = [p for p in hits if p.get("team") == team]
        if tagged:
            hits = tagged
        elif hits and any(p.get("team") for p in hits):
            hits = []
    if len(hits) == 1:
        return hits[0]
    return None


def _home_team(game) -> str | None:
    text = str(game or "")
    if "@" in text:
        return team_code(text.split("@")[-1])
    return None


def _is_passing(stat: str) -> bool:
    return stat in PASSING_STATS or (stat or "").startswith("pass")


def _is_rush(stat: str) -> bool:
    return stat in RUSH_STATS or (stat or "").startswith("rush")


def _alt_line(stat: str, line) -> bool:
    cap = ALT_LINE.get(stat)
    if cap is None or line is None:
        return True
    try:
        return float(line) <= cap
    except (TypeError, ValueError):
        return True


def _reason(bits: list[str]) -> str:
    body = "; ".join(b for b in bits if b)
    return "Nick's notes: " + (body or "no specific tag on this player")


def score_packet(packet: dict) -> dict:
    """Return an engine dict. p is P(chosen_side), like the other personas.

    Scoring uses only Nick's grades and player/team tags, never the sim.
    """
    data = load()
    player_name = packet.get("player") or ""
    team = team_code(packet.get("team"))
    opp = team_code(packet.get("opp"))
    stat = str(packet.get("stat") or "")
    line = packet.get("line")
    chosen = packet.get("chosen_side") or "over"
    price = packet.get("chosen_price")
    over_price = packet.get("over_price")
    under_price = packet.get("under_price")
    pos = str(packet.get("pos") or "")
    entry = lookup_player(player_name, team)
    tag = (entry or {}).get("tag") or ""
    player_note = (entry or {}).get("note") or ""
    bits: list[str] = []
    excluded = False
    under_rule = False
    small_stake = False
    p_over = 0.50

    if tag:
        label = {"trust": "stud" if "stud" in player_note.lower() or "best player" in player_note.lower() else "trusted",
                 "watch": "watch list", "streaky": "streaky", "pressure_qb": "pressure-sensitive",
                 "split_back": "split backfield", "low_trust": "low trust", "fade": "fade"}.get(tag, tag)
        who = short_name(player_name, entry)
        bits.append(f"{who} = {label}")
        if tag == "trust" and ("stud" in player_note.lower() or "best player" in player_note.lower()):
            bits[-1] = f"{who} = stud"

    # Team no-trust, with player exceptions (watch/trust).
    if team in data["team_no_trust"] and tag not in {"trust", "watch"}:
        excluded = True
        bits.append(f"{team} player props are no-trust")
    default = data["team_offense_default"].get(team)
    if default in EXCLUDE_TAGS and tag not in {"trust", "watch", "streaky", "pressure_qb", "split_back", "low_trust"} and not entry:
        excluded = True
        bits.append(f"rest of {team} offense is low trust")

    if tag in EXCLUDE_TAGS:
        excluded = True
        if player_note:
            bits.append(player_note.split(";")[0].strip())

    # Matchup: player's offense grade vs opponent defense grade.
    off = (data["grades"].get(team) or {})
    defense = (data["grades"].get(opp) or {})
    matchup = 0.0
    if off and defense:
        matchup = (off["off_score"] - defense["def_score"]) * 0.015
        p_over += matchup
        bits.append(f"{opp} D {defense['def']}")
        if off.get("off"):
            bits.append(f"{team} O {off['off']}")
    elif defense:
        bits.append(f"{opp} D {defense['def']}")
        p_over += (5.0 - defense["def_score"]) * 0.015

    # Defense vs position stacks with Nick's grades: what this defense really allows to the position.
    dvp = packet.get("dvp") if isinstance(packet.get("dvp"), dict) else None
    if dvp and isinstance(dvp.get("mult"), (int, float)):
        group = str(dvp.get("group") or "")
        fits = (group.endswith("_REC") and stat in {"rec_yds", "receptions", "rec_td"}) or \
               (group == "RB_RUSH" and _is_rush(stat)) or (group == "QB_PASS" and _is_passing(stat))
        if fits and abs(dvp["mult"] - 1.0) >= 0.03:
            p_over += max(-0.06, min(0.06, (dvp["mult"] - 1.0) * 0.4))
            rank = dvp.get("rank")
            bits.append(f"{opp} {'gives up' if dvp['mult'] > 1 else 'shuts down'} {group.split('_')[0]}s"
                        + (f" (#{rank} most allowed)" if rank else ""))

    if tag == "trust":
        p_over += 0.08
    elif tag == "watch":
        p_over += 0.04
    elif tag == "streaky":
        if _alt_line(stat, line):
            p_over += 0.03
            small_stake = True
            bits.append("alt-over / small stakes only")
        else:
            excluded = True
            bits.append("streaky, so the big line is off the board")
    elif tag == "low_trust":
        p_over -= 0.04
        small_stake = True
    elif tag == "split_back" and _is_rush(stat) and stat != "rush_td":
        excluded = True
        bits.append("avoid big KC RB yardage until the first game together")

    # Pressure-sensitive QBs (and Young).
    if tag == "pressure_qb" and (stat in QB_PASS_STATS or (pos == "QB" and _is_passing(stat))):
        ol = packet.get("ol_edge")
        if isinstance(ol, (int, float)):
            if ol <= -5:
                p_over -= 0.08
                bits.append("pressure look is bad, so the passing props get faded")
                if p_over < 0.47:
                    under_rule = True
            elif ol >= 5:
                p_over += 0.06
                bits.append("he should get time in the pocket")
            else:
                bits.append("pressure look is mixed")
        else:
            bits.append("needs time in the pocket")

    # Bears wind / indoor.
    if team == "CHI" and _is_passing(stat):
        roof = str(packet.get("roof") or "").lower()
        wind = packet.get("wind_mph")
        home = _home_team(packet.get("game")) == "CHI"
        if roof in INDOOR:
            p_over += 0.07
            bits.append("Bears indoors: hammer the overs")
        elif home and isinstance(wind, (int, float)) and wind >= 15 and roof not in INDOOR:
            p_over -= 0.07
            bits.append("windy at Soldier Field, so passing gets marked down")
            if p_over < 0.47:
                under_rule = True

    # Steelers vs a strong defense: unders on their player props.
    if team == "PIT" and defense and defense["def_score"] >= STRONG_DEF:
        p_over -= 0.10
        under_rule = True
        bits.append(f"Steelers vs {opp} D {defense['def']}: unders on PIT props")

    # Raiders OL: fade passing.
    if team == "LV" and _is_passing(stat):
        p_over -= 0.06
        bits.append("Raiders OL is terrible; fade LV passing")

    # Tremble floor.
    if entry and norm(entry.get("name") or "") == "tommy tremble" and stat in {"rec_yds", "receptions"}:
        if stat == "rec_yds" and (line is None or float(line) <= 15.5):
            p_over += 0.06
            bits.append("~15 rec yds is his usual floor")
        elif stat == "receptions" and (line is None or float(line) <= 2.5):
            p_over += 0.04
            bits.append("low receptions line on his usual floor")

    # Javonte late-season rushing fade. Week is optional on the packet.
    week = packet.get("week")
    if entry and "javonte" in norm(entry.get("name") or "") and _is_rush(stat) and isinstance(week, int) and week >= 13:
        p_over -= 0.05
        bits.append("late-season rushing fade to monitor")

    # Anytime TD longshots are small stakes only.
    atd_price = over_price if stat == "anytime_td" else price
    if stat == "anytime_td":
        try:
            if atd_price is not None and int(atd_price) >= 150:
                small_stake = True
                bits.append("anytime TD at +150 or longer, small stake only")
        except (TypeError, ValueError):
            pass
        if tag == "trust" and "touchdown" in player_note.lower():
            p_over += 0.03

    p_over = max(0.15, min(0.85, p_over))

    # Only take a side when a player tag or a specific rule supports it — a bare
    # matchup grade is not enough to bet an untagged player.
    tagged = tag in {"trust", "watch", "streaky", "pressure_qb", "low_trust"} or under_rule or any(
        s in " | ".join(bits) for s in ("indoors: hammer", "usual floor", "time in the pocket", "Steelers vs")
    )
    playable = (not excluded) and tagged
    if excluded or not playable:
        if not excluded and not playable and matchup:
            bits.append("no player tag, so this stays a pass")
        excluded = excluded or not playable
        p_side = 0.5
        stance = "pass"
        lo, hi = 0.47, 0.53
    else:
        p_side = p_over
        if p_over >= 0.53:
            stance = "yes" if chosen == "yes" or stat == "anytime_td" else "over"
        else:
            # v88: Nick's Notes never plays an under. A note that points that way is a pass.
            stance = "pass"
            if under_rule:
                bits.append("the notes point to an under, which this persona does not play, so it's a pass")
        width = 0.04
        lo, hi = round(max(0.05, p_side - width), 4), round(min(0.95, p_side + width), 4)

    ev_price = price
    if stance == "over" and chosen != "over" and over_price is not None:
        ev_price = over_price
    elif stance == "under" and chosen != "under" and under_price is not None:
        ev_price = under_price
    edge = None
    try:
        from hub.odds import ev_per_unit
        if ev_price is not None and not excluded:
            hit_p = p_over if stance in {"over", "yes"} else (1.0 - p_over if stance == "under" else p_side)
            edge = round(ev_per_unit(hit_p, int(ev_price)), 4)
    except Exception:
        edge = None

    note = _reason(bits)
    return {
        "p": round(p_side, 4),
        "p_over": round(p_over, 4),
        "lo": lo,
        "hi": hi,
        "delta": round(p_over - 0.5, 4),
        "edge_lo": edge,
        "stance": stance,
        "note": note,
        "reason": note,
        "excluded": excluded,
        "under_rule": False,
        "under_blocked": bool(under_rule),
        "small_stake": small_stake,
        "tag": tag or None,
        "cites": ["nick_notes", "nick_grades"],
        "pool": False,
    }


def pick_from_packets(packets: list[dict]) -> dict | None:
    """Choose Nick's Pick of the Week. Overs and anytime yes only (v88): this persona never plays an under."""
    overs = []
    for packet in packets or []:
        engine = score_packet(packet)
        if engine.get("excluded") or engine.get("stance") not in {"over", "yes"}:
            continue
        cap = DUST_LINE.get(packet.get("stat") or "")
        try:
            if cap is not None and packet.get("line") is not None and float(packet["line"]) < cap:
                continue
        except (TypeError, ValueError):
            pass
        ev = engine.get("edge_lo")
        strength = engine.get("p_over")
        ev_s = ev if ev is not None else -9
        pri = {"trust": 3, "watch": 2, "streaky": 1, "pressure_qb": 2, "low_trust": 0}.get(engine.get("tag") or "", 1)
        if engine.get("small_stake"):
            pri -= 0.5
        overs.append((pri, strength, ev_s, packet, engine))
    ranked = sorted(overs, key=lambda t: (t[0], t[1], t[2]), reverse=True)
    if not ranked:
        return None
    _pri, _score, _ev, packet, engine = ranked[0]
    side = engine["stance"]
    price = packet.get("over_price")
    if price is None and packet.get("chosen_side") in {"over", "yes"}:
        price = packet.get("chosen_price")
    return {"packet": packet, "engine": engine, "side": side, "price": price, "forced": False}
