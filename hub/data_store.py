"""Durable history for the hub's saved stats, kept in git on the `kong-data` branch.

gh-pages is force-pushed as a single orphan commit every run, so anything that only lives
there survives only if the next run copies it forward. This module commits the files that
must never be lost (pick archives, graded reviews, learning history, War Room brain/log)
to a normal branch with full history, using git plumbing so the working tree is untouched.
It only runs where `origin` is writable (GitHub Actions with contents: write).
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

BRANCH = "kong-data"
REMOTE_REF = f"refs/remotes/origin/{BRANCH}"
PATTERNS = ("pick-archive-*.json", "review-extras-*.json", "week-*-review.json", "reviews.json", "learning.json",
            "warroom_brain.json", "warroom-log.json", "persona_report.json", "nick_bets.json",
            "bot-parlays-log.json", "finals-state.json", "postfinal.json", "notes.json")
ROOT = Path(__file__).resolve().parents[1]
_fetched: dict[str, bool] = {}


def _git(*args, env=None, check=True, data=None) -> str:
    res = subprocess.run(["git", *args], cwd=ROOT, env={**os.environ, **(env or {})}, input=data,
                         capture_output=True, text=data is None or isinstance(data, str), timeout=120)
    if check and res.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {(res.stderr or '')[:300]}")
    return res.stdout if isinstance(res.stdout, str) else res.stdout.decode()


def fetch(branch: str = BRANCH) -> str | None:
    """Fetch the tip of a branch into refs/remotes/origin/<branch>. Returns the commit or None."""
    if branch in _fetched:
        return _tip(branch) if _fetched[branch] else None
    try:
        _git("fetch", "--quiet", "--depth", "1", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
        _fetched[branch] = True
        return _tip(branch)
    except Exception:
        _fetched[branch] = False
        return None


def _tip(branch: str) -> str | None:
    try:
        return _git("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}").strip() or None
    except Exception:
        return None


def list_files(branch: str = BRANCH, prefix: str = "data/") -> list[str]:
    if not fetch(branch):
        return []
    out = _git("ls-tree", "-r", "--name-only", f"refs/remotes/origin/{branch}", prefix, check=False)
    return [line[len(prefix):] for line in out.splitlines() if line.startswith(prefix)]


def read(name: str, branch: str = BRANCH, prefix: str = "data/"):
    """Parsed JSON of data/<name> on the branch, or None."""
    if not fetch(branch):
        return None
    res = subprocess.run(["git", "show", f"refs/remotes/origin/{branch}:{prefix}{name}"], cwd=ROOT, capture_output=True, timeout=60)
    if res.returncode != 0:
        return None
    try:
        return json.loads(res.stdout.decode("utf-8"))
    except ValueError:
        return None


def save(pwa_data: Path, message: str = "Save hub stats") -> dict:
    try:
        return _save(pwa_data, message)
    except RuntimeError as exc:
        if "push" not in str(exc):
            raise
        _fetched.pop(BRANCH, None)  # someone else pushed first: refetch, re-merge, try once more
        return _save(pwa_data, message)


def _save(pwa_data: Path, message: str) -> dict:
    """Commit the persistent files to kong-data. Pick archives are merged with the branch copy first."""
    from fnmatch import fnmatch
    pwa_data = Path(pwa_data)
    names = sorted({p.name for pattern in PATTERNS for p in pwa_data.glob(pattern) if p.is_file()})
    if not names:
        return {"saved": 0}
    parent = fetch(BRANCH)
    for name in names:
        if fnmatch(name, "pick-archive-*.json") and parent:
            old = read(name)
            if isinstance(old, dict):
                from hub.weekly_review import merge_archives
                local = json.loads((pwa_data / name).read_text())
                merged = merge_archives(old, local)
                if merged != local:
                    (pwa_data / name).write_text(json.dumps(merged, separators=(",", ":")))
    with tempfile.TemporaryDirectory() as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index"),
               "GIT_AUTHOR_NAME": "kong-hub bot", "GIT_AUTHOR_EMAIL": "kong-hub-bot@users.noreply.github.com",
               "GIT_COMMITTER_NAME": "kong-hub bot", "GIT_COMMITTER_EMAIL": "kong-hub-bot@users.noreply.github.com"}
        if parent:
            _git("read-tree", parent, env=env)
        for name in names:
            blob = _git("hash-object", "-w", str(pwa_data / name), env=env).strip()
            _git("update-index", "--add", "--cacheinfo", f"100644,{blob},data/{name}", env=env)
        tree = _git("write-tree", env=env).strip()
        if parent and _git("rev-parse", f"{parent}^{{tree}}").strip() == tree:
            return {"saved": 0, "unchanged": True, "commit": parent}
        args = ["commit-tree", tree, "-m", message] + (["-p", parent] if parent else [])
        commit = _git(*args, env=env).strip()
    _git("push", "--quiet", "origin", f"{commit}:refs/heads/{BRANCH}")
    _git("update-ref", REMOTE_REF, commit, check=False)
    _fetched[BRANCH] = True
    return {"saved": len(names), "commit": commit[:12], "files": names}
