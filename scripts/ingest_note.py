"""File a "kong-note" GitHub issue into pwa/data/notes.json (schema v2).

Usage: python3 scripts/ingest_note.py --title "Note: DET Jahmyr Gibbs — ..." --body-file body.md [--id issue-123] [--date ...]
The Notes tab writes **Team:**, **Player:**, **Kind:**, **Tag:**, **Category:** lines at the top of the issue body.
Old-style notes (no Team/Player) are filed as general. Nothing here sends anything anywhere.

v89 batch issues ("Notes batch 12/11: N notes") hold several notes, each starting with a "### Note k" line
followed by the same **Team:**/**Player:**/**Kind:**/**Tag:** fields and the text. ingest_all() files every note
in the issue (ids "<issue id>-1", "<issue id>-2", ...) and still handles single-note issues.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hub.nick_notes import team_code  # noqa: E402

FIELD = re.compile(r"^\*\*(Team|Player|Kind|Tag|Category|Sent|App):\*\*\s*(.*)$")


def parse_issue(body: str) -> dict:
    fields: dict[str, str] = {}
    lines = (body or "").replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        m = FIELD.match(lines[i].strip())
        if not m:
            if lines[i].strip() == "" and fields:
                i += 1
                break
            if lines[i].strip():
                break
        else:
            fields[m.group(1).lower()] = m.group(2).strip()
        i += 1
    text = "\n".join(lines[i:]).split("\n---\n")[0].strip()
    player = re.sub(r"\s*\((QB|RB|WR|TE|K)\)\s*$", "", fields.get("player", "")).strip()
    team = team_code(fields.get("team")) or ""
    kind = fields.get("kind") or ("player" if player else "team" if team else "general")
    return {"text": text, "team": team, "player": player, "kind": kind, "tag": (fields.get("tag") or "").lower() or None,
            "category": fields.get("category") or ("Players" if player else "Teams" if team else "Other"), "date": fields.get("sent") or ""}


BLOCK = re.compile(r"^###\s*Note\s+\d+\s*$", re.M)


def parse_batch(body: str) -> list[dict]:
    """Every note in an issue body: one entry for a single note, one per '### Note k' block for a batch."""
    body = (body or "").replace("\r\n", "\n")
    starts = [m.start() for m in BLOCK.finditer(body)]
    if not starts:
        return [parse_issue(body)]
    out = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else len(body)
        block = body[start:end]
        block = block.split("\n", 1)[1] if "\n" in block else ""
        block = block.split("\n---\n")[0]
        entry = parse_issue(block.strip("\n"))
        if entry["text"]:
            out.append(entry)
    return out


def ingest_all(path: Path, body: str, note_id: str, date: str | None = None) -> list[dict]:
    entries = parse_batch(body)
    blob = json.loads(path.read_text()) if path.exists() else {}
    notes = [n for n in (blob.get("notes") or []) if isinstance(n, dict)]
    batch = len(entries) > 1 or bool(BLOCK.search(body or ""))
    ids = [f"{note_id}-{i + 1}" if batch else note_id for i in range(len(entries))]
    notes = [n for n in notes if n.get("id") not in set(ids) | ({note_id} if batch else set())]
    filed = []
    for nid, entry in zip(ids, entries):
        entry = dict(entry)
        if date:
            entry["date"] = date
        entry.update({"id": nid, "status": "New", "version_done": "", "kong_reply": ""})
        notes.append(entry)
        filed.append(entry)
    path.write_text(json.dumps({"version": 2, "notes": sorted(notes, key=lambda n: str(n.get("date") or ""), reverse=True)}, indent=1, ensure_ascii=False) + "\n")
    return filed


def ingest(path: Path, body: str, note_id: str, date: str | None = None) -> dict:
    blob = json.loads(path.read_text()) if path.exists() else {}
    notes = [n for n in (blob.get("notes") or []) if isinstance(n, dict)]
    entry = parse_issue(body)
    if date:
        entry["date"] = date
    entry.update({"id": note_id, "status": "New", "version_done": "", "kong_reply": ""})
    notes = [n for n in notes if n.get("id") != note_id] + [entry]
    path.write_text(json.dumps({"version": 2, "notes": sorted(notes, key=lambda n: str(n.get("date") or ""), reverse=True)}, indent=1, ensure_ascii=False) + "\n")
    return entry


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--body-file", required=True)
    ap.add_argument("--id", required=True)
    ap.add_argument("--date")
    ap.add_argument("--notes", default=str(ROOT / "pwa" / "data" / "notes.json"))
    args = ap.parse_args()
    filed = ingest_all(Path(args.notes), Path(args.body_file).read_text(), args.id, args.date)
    for entry in filed:
        print(f"filed {entry['id']}: {entry['kind']} {entry['team']} {entry['player']}".strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
