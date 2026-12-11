"""Start every run from the newest saved data, not the frozen data inside bundle.tgz.b64.

Order of trust:
1. The gh-pages branch itself (git fetch), which is current the moment the last run pushed.
   The public site URL lags a minute or more behind a deploy, and a run that starts right after
   another one used to read the old site (seen 11/20).
2. The kong-data branch (hub/data_store.py) for files that must never be lost: pick archives,
   reviews, learning history, the War Room brain and log. Archives are merged, never replaced.
3. The public site, only when git is unavailable (local runs).
Any failure leaves the bundled files alone.
"""

from __future__ import annotations

import json
from fnmatch import fnmatch
from pathlib import Path

import requests

LIVE = "https://coolhvacleads-star.github.io/kong-hub/data/"
TIMEOUT = 20
BOARD_FILES = ("streaks.json", "warroom.json", "roster-moves.json")


def _site(name: str):
    res = requests.get(LIVE + name, timeout=TIMEOUT, headers={"Cache-Control": "no-cache"})
    if res.status_code != 200:
        return None
    return res.json()


def _pages(name: str):
    try:
        from hub import data_store
        blob = data_store.read(name, branch="gh-pages")
        if blob is not None:
            return blob, "gh-pages"
    except Exception:
        pass
    try:
        return _site(name), "site"
    except Exception:
        return None, "error"


def _write(path: Path, payload) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def _local(path: Path):
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def restore(data_dir: Path) -> dict:
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    done = {"board": False, "carried": []}
    try:
        live, source = _pages("latest.json")
        done["source"] = source
        local = _local(data_dir / "latest.json") or {}
        if isinstance(live, dict) and live.get("file") and str(live.get("generated_at") or "") > str(local.get("generated_at") or ""):
            week, _ = _pages(live["file"])
            if isinstance(week, dict) and week.get("players"):
                _write(data_dir / live["file"], week)
                for name in BOARD_FILES:
                    blob, _ = _pages(name)
                    if blob is not None:
                        _write(data_dir / name, blob)
                _write(data_dir / "latest.json", live)
                done["board"] = live.get("generated_at")
    except Exception as exc:
        done["board_error"] = type(exc).__name__
    _carry(data_dir, done)
    return done


def _carry(data_dir: Path, done: dict) -> None:
    from hub.data_store import PATTERNS
    names: set[str] = set()
    stored: dict[str, str] = {}
    try:
        from hub import data_store
        for name in data_store.list_files():
            if any(fnmatch(name, pattern) for pattern in PATTERNS):
                stored[name] = "kong-data"
        names |= set(stored)
    except Exception:
        pass
    try:
        latest = _local(data_dir / "latest.json") or {}
        season, week = int(latest["season"]), int(latest["week"])
        for wk in (week, week - 1):
            names |= {f"pick-archive-{season}-w{wk:02d}.json", f"review-extras-{season}-w{wk:02d}.json"}
    except Exception:
        pass
    names |= {"warroom_brain.json", "warroom-log.json", "learning.json", "reviews.json", "persona_report.json", "nick_bets.json", "dvp.json", "bot-parlays-log.json", "notes.json"}
    for name in sorted(names):
        try:
            blob = None
            if stored.get(name):
                from hub import data_store
                blob = data_store.read(name)
            if blob is None:
                blob, _ = _pages(name)
            if not blob:
                continue
            path = data_dir / name
            mine = _local(path)
            if fnmatch(name, "pick-archive-*.json"):
                from hub.weekly_review import merge_archives
                if stored.get(name):
                    site, _ = _pages(name)
                    blob = merge_archives(site, blob) if isinstance(site, dict) else blob
                blob = merge_archives(blob, mine) if isinstance(mine, dict) else blob
            elif name == "bot-parlays-log.json" and isinstance(mine, dict):
                merged = {e["key"]: e for e in mine.get("entries") or []}
                for e in blob.get("entries") or []:
                    if e.get("result") or e["key"] not in merged:
                        merged[e["key"]] = e
                blob = {"entries": list(merged.values())}
            elif name == "learning.json" and isinstance(mine, dict) and str(mine.get("built_at") or "") > str(blob.get("built_at") or ""):
                continue
            elif name == "reviews.json" and isinstance(mine, dict):
                weeks = {int(w["week"]): w for w in blob.get("weeks") or []}
                weeks.update({int(w["week"]): w for w in mine.get("weeks") or []})
                blob = {"weeks": sorted(weeks.values(), key=lambda w: -int(w["week"]))}
            elif fnmatch(name, "week-*-review.json") and path.exists():
                continue
            elif name == "notes.json":
                blob = merge_notes(blob, mine)
            _write(path, blob)
            done["carried"].append(name)
        except Exception:
            pass
    # Reviews listed in the index but missing locally.
    index = _local(data_dir / "reviews.json") or {}
    for entry in index.get("weeks") or []:
        path = data_dir / entry["file"]
        if path.exists():
            continue
        try:
            blob, _ = _pages(entry["file"])
            if isinstance(blob, dict) and blob:
                _write(path, blob)
                done["carried"].append(entry["file"])
        except Exception:
            pass


def merge_notes(remote, local):
    """Union notes by id (or text). Prefer the copy that has moved further along."""
    order = {"New": 0, "Building": 1, "Done": 2, "Won't do": 2, "Sent, waiting on Kong": 0}
    merged = {}

    def key(note):
        return str(note.get("id") or "").strip() or ("t:" + " ".join(str(note.get("text") or "").split()).lower())

    def score(note):
        status = order.get(note.get("status") or "New", 0)
        reply = 1 if note.get("kong_reply") else 0
        done = 1 if note.get("version_done") else 0
        return (status, reply, done)

    for src in (remote, local):
        notes = src.get("notes") if isinstance(src, dict) else None
        if not notes:
            continue
        for note in notes:
            if not isinstance(note, dict):
                continue
            k = key(note)
            if not k or k == "t:":
                continue
            prev = merged.get(k)
            if prev is None or score(note) >= score(prev):
                merged[k] = note
    return {"version": 2, "notes": sorted(merged.values(), key=lambda n: str(n.get("date") or ""), reverse=True)}


def carry_notes(data_dir) -> dict:
    """Pull notes.json from gh-pages / the live site and merge it into pwa/data. Safe to run just before Deploy."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    blob, source = _pages("notes.json")
    mine = _local(data_dir / "notes.json")
    if not isinstance(blob, dict) and not isinstance(mine, dict):
        empty = {"version": 2, "notes": []}
        _write(data_dir / "notes.json", empty)
        return {"source": "empty", "n": 0}
    merged = merge_notes(blob if isinstance(blob, dict) else {"notes": []}, mine)
    _write(data_dir / "notes.json", merged)
    return {"source": source if isinstance(blob, dict) else "local", "n": len(merged["notes"])}
