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


ISSUES_API = "https://api.github.com/repos/coolhvacleads-star/kong-hub/issues?state=all&per_page=100&page={page}"


def is_note_issue(issue: dict) -> bool:
    """A note from the hub: the kong-note label, or (the label is often missing) a hub note title/body."""
    if "pull_request" in issue:
        return False
    labels = {str((l or {}).get("name") if isinstance(l, dict) else l).lower() for l in issue.get("labels") or []}
    title = str(issue.get("title") or "")
    body = str(issue.get("body") or "")
    return ("kong-note" in labels or title.startswith("Note:") or title.startswith("Notes batch")
            or "Sent from Kong Hub Notes" in body)


def fetch_note_issues(fetch=None) -> list[dict]:
    import urllib.request

    def default_fetch(url):
        req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "kong-hub-notes"})
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.loads(res.read().decode())
    fetch = fetch or default_fetch
    out = []
    for page in range(1, 11):
        rows = fetch(ISSUES_API.format(page=page))
        if not isinstance(rows, list) or not rows:
            break
        out.extend(r for r in rows if isinstance(r, dict) and is_note_issue(r))
        if len(rows) < 100:
            break
    return sorted(out, key=lambda r: int(r.get("number") or 0))


def _content_key(note: dict) -> tuple:
    return (str(note.get("team") or ""), str(note.get("player") or "").lower(), " ".join(str(note.get("text") or "").split()).lower())


def sync_issues(path: Path, issues: list[dict]) -> dict:
    """Add every note from the hub's GitHub issues to notes.json. Idempotent: ids issue-N / issue-N-k, and a note that
    repeats an earlier one word for word (a re-sent batch) is skipped. Existing notes, including seeds, are kept."""
    blob = json.loads(path.read_text()) if path.exists() else {}
    notes = [n for n in (blob.get("notes") or []) if isinstance(n, dict)]
    ids = {n.get("id") for n in notes}
    seen = {_content_key(n) for n in notes if str(n.get("id") or "").startswith("issue-")}
    added, skipped = [], 0
    for issue in issues:
        num = int(issue.get("number") or 0)
        body = str(issue.get("body") or "")
        entries = parse_batch(body)
        batch = len(entries) > 1 or bool(BLOCK.search(body))
        for k, entry in enumerate(entries, 1):
            nid = f"issue-{num}-{k}" if batch else f"issue-{num}"
            if nid in ids:
                continue
            ck = _content_key(entry)
            if ck in seen:
                skipped += 1
                continue
            entry = dict(entry)
            entry.update({"id": nid, "status": "New", "version_done": "", "kong_reply": "", "issue": num})
            notes.append(entry)
            ids.add(nid)
            seen.add(ck)
            added.append(nid)
    path.write_text(json.dumps({"version": 2, "notes": sorted(notes, key=lambda n: str(n.get("date") or ""), reverse=True)}, indent=1, ensure_ascii=False) + "\n")
    return {"added": added, "duplicates_skipped": skipped, "total": len(notes)}



def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--body-file")
    ap.add_argument("--id")
    ap.add_argument("--from-github", action="store_true", help="pull every hub note issue from GitHub and add new ones")
    ap.add_argument("--date")
    ap.add_argument("--notes", default=str(ROOT / "pwa" / "data" / "notes.json"))
    args = ap.parse_args()
    if args.from_github:
        try:
            issues = fetch_note_issues()
        except Exception as exc:  # never fail a publish over GitHub being unreachable
            print(f"notes sync skipped: {exc}")
            return 0
        res = sync_issues(Path(args.notes), issues)
        print(f"notes sync: {len(issues)} note issues, added {len(res['added'])}, duplicates skipped {res['duplicates_skipped']}, total {res['total']}")
        return 0
    if not args.body_file or not args.id:
        ap.error("--body-file and --id are required unless --from-github")
    filed = ingest_all(Path(args.notes), Path(args.body_file).read_text(), args.id, args.date)
    for entry in filed:
        print(f"filed {entry['id']}: {entry['kind']} {entry['team']} {entry['player']}".strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
