"""Seed pwa/data/notes.json (schema v2) from the notes the Nick's Notes persona already uses.

Idempotent: seeded rows have ids "seed-..." and source "persona". The persona does not re-read them
(it already loads data/nick_notes/nick_notes.json); they exist so the Notes tab shows every existing note
filed under its team and player. Real notes (anything without source "persona") are never touched.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hub.nick_notes import norm, team_code  # noqa: E402

DATE = "Mon Nov 23, 2026"
TEAM_RULES = {"bears_wind": "CHI", "pit_vs_run_d": "PIT", "raiders_ol": "LV", "kc_rb_split": "KC"}


def build() -> list[dict]:
    src = json.loads((ROOT / "data" / "nick_notes" / "nick_notes.json").read_text())
    rows: list[dict] = []

    def add(rid, team, player, kind, text, tag=None, category="Players"):
        rows.append({"id": rid, "date": DATE, "category": category, "text": text, "status": "Done", "version_done": "",
                     "kong_reply": "From Nick's scouting notes (Nov 23). The Nick's Notes persona already uses this.",
                     "team": team, "player": player, "kind": kind, "tag": tag, "source": "persona"})

    for p in src.get("players") or []:
        team = team_code(p.get("team"))
        name = p["name"]
        if len(name.split()) == 1:  # one-word names show up better as the full name when we have one
            longer = [a for a in (p.get("aliases") or []) if len(a.split()) >= 2 and a.lower().replace(".", "").split()[-1] == name.lower()]
            if longer:
                name = " ".join(w.upper() if len(w) <= 2 else w.title() for w in longer[0].replace(".", "").split())
        add(f"seed-p-{team}-{norm(name).replace(' ', '-')}", team, name, "player", p.get("note") or p.get("tag") or "", p.get("tag"))
    for team in src.get("team_no_trust") or []:
        team = team_code(team)
        add(f"seed-t-notrust-{team}", team, "", "team", "No trust: this team's player props are off the board (named exceptions excepted).", "fade", "Teams")
    for team, tag in (src.get("team_offense_default") or {}).items():
        team = team_code(team)
        add(f"seed-t-offense-{team}", team, "", "team", f"Rest of the offense is {tag}d: low trust unless a player is tagged.", "fade", "Teams")
    for rule in src.get("rules") or []:
        team = TEAM_RULES.get(rule.get("id"))
        if team:
            add(f"seed-t-rule-{rule['id']}", team, "", "team", rule["note"], None, "Teams")
        else:
            add(f"seed-g-{rule['id']}", "", "", "general", rule["note"], None, "Picks/War Room")
    with (ROOT / "data" / "nick_notes" / "grades.csv").open(newline="") as handle:
        for row in csv.DictReader(handle):
            team = team_code(row.get("team"))
            if team:
                add(f"seed-t-grades-{team}", team, "", "team", f"Nick's grades: offense {row.get('off') or '-'}, defense {row.get('def') or '-'}.", None, "Teams")
    return rows


def main() -> int:
    path = ROOT / "pwa" / "data" / "notes.json"
    try:
        current = json.loads(path.read_text())
    except Exception:
        current = {}
    real = [n for n in (current.get("notes") or []) if isinstance(n, dict) and n.get("source") != "persona"]
    seeds = build()
    out = {"version": 2, "notes": sorted(real + seeds, key=lambda n: str(n.get("date") or ""), reverse=True)}
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(real)} real notes kept, {len(seeds)} seeded ({sum(1 for s in seeds if s['kind'] == 'player')} player, "
          f"{sum(1 for s in seeds if s['kind'] == 'team')} team, {sum(1 for s in seeds if s['kind'] == 'general')} general)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
