"""v88: Nick's Notes by team and player (notes.json schema v2) and the persona's over-only rule."""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import hub.nick_notes as nn  # noqa: E402
from hub.live_restore import merge_notes  # noqa: E402
from ingest_note import ingest, parse_issue  # noqa: E402

BODY = "**Team:** DET\n**Player:** Jahmyr Gibbs (RB)\n**Kind:** player\n**Tag:** trust\n**Category:** Players\n**Sent:** Fri Dec 11, 2026, 12:32 PM CT\n**App:** kong-shell-v88\n\nRun game should go.\n\n---\nSent from Kong Hub Notes"


def test_parse_issue_v2_and_legacy():
    got = parse_issue(BODY)
    assert (got["team"], got["player"], got["kind"], got["tag"], got["text"]) == ("DET", "Jahmyr Gibbs", "player", "trust", "Run game should go.")
    old = parse_issue("**Category:** UI\n**Sent:** Sun Dec 6\n**App:** kong-shell-v87\n\nBigger nav labels\n\n---\nSent from Kong Hub Notes")
    assert old["kind"] == "general" and old["team"] == "" and old["text"] == "Bigger nav labels"


def test_ingest_and_merge_keep_team_and_player():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "notes.json"
        path.write_text(json.dumps({"notes": [{"id": "1", "text": "old", "date": "a"}]}))
        ingest(path, BODY, "issue-9")
        blob = json.loads(path.read_text())
        assert blob["version"] == 2 and len(blob["notes"]) == 2
        new = [n for n in blob["notes"] if n["id"] == "issue-9"][0]
        assert new["team"] == "DET" and new["player"] == "Jahmyr Gibbs"
        merged = merge_notes({"notes": [{"id": "1", "text": "old", "date": "a"}]}, blob)
        assert merged["version"] == 2 and any(n.get("player") == "Jahmyr Gibbs" for n in merged["notes"])


def test_seeded_notes_file_is_valid_and_not_double_counted():
    blob = json.loads((ROOT / "pwa" / "data" / "notes.json").read_text())
    assert blob.get("version") == 2
    seeds = [n for n in blob["notes"] if n.get("source") == "persona"]
    assert len(seeds) >= 36
    assert {n["team"] for n in seeds if n["kind"] == "player"} >= {"DET", "KC", "CAR", "TB", "BUF"}
    assert all(n["kind"] != "player" or n["player"] for n in seeds)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "notes.json"
        path.write_text(json.dumps({"version": 2, "notes": seeds}))
        assert nn.hub_notes(path) == []


def test_persona_never_plays_an_under():
    nn.load.cache_clear()
    for team, opp, pos, stat, line in (("PIT", "MIN", "RB", "rush_yds", 55.5), ("CHI", "GB", "QB", "pass_yds", 230.5), ("DET", "TB", "QB", "pass_yds", 250.5)):
        for side in ("over", "under"):
            res = nn.score_packet({"player": "Test Player", "team": team, "opp": opp, "stat": stat, "line": line, "chosen_side": side,
                                   "chosen_price": -110, "pos": pos, "over_price": -110, "under_price": -110, "wind_mph": 25, "ol_edge": -2})
            assert res["stance"] in {"over", "yes", "pass"}
    picks = nn.pick_from_packets([{"player": "Jared Goff", "team": "DET", "opp": "GB", "stat": "pass_yds", "line": 250.5, "chosen_side": "under",
                                   "chosen_price": -110, "pos": "QB", "over_price": -110, "under_price": -110}])
    assert picks is None or picks["side"] in {"over", "yes"}


BATCH = """**Batch:** 3 notes
**Sent:** Fri Dec 11, 2026, 1:52 PM CT
**App:** kong-shell-v89

### Note 1
**Team:** DET
**Player:** Jahmyr Gibbs (RB)
**Kind:** player
**Tag:** trust
**Category:** Players
**Sent:** Fri Dec 11, 2026, 1:52 PM CT

Trust him, the run game should get going.

### Note 2
**Team:** KC
**Player:** Travis Kelce (TE)
**Kind:** player
**Tag:** watch
**Category:** Players
**Sent:** Fri Dec 11, 2026, 1:52 PM CT

Watch his snap count.

### Note 3
**Team:** BUF
**Kind:** team
**Tag:** trust
**Category:** Teams
**Sent:** Fri Dec 11, 2026, 1:52 PM CT

Trust this offense at home.

---
Sent from Kong Hub Notes"""


def test_batch_issue_files_every_note():
    from ingest_note import ingest_all, parse_batch
    got = parse_batch(BATCH)
    assert [(g["team"], g["player"], g["kind"], g["tag"]) for g in got] == [
        ("DET", "Jahmyr Gibbs", "player", "trust"), ("KC", "Travis Kelce", "player", "watch"), ("BUF", "", "team", "trust")]
    assert got[0]["text"] == "Trust him, the run game should get going." and got[2]["text"] == "Trust this offense at home."
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "notes.json"
        path.write_text(json.dumps({"version": 2, "notes": [{"id": "old", "text": "old", "date": "a"}]}))
        filed = ingest_all(path, BATCH, "issue-50")
        assert [f["id"] for f in filed] == ["issue-50-1", "issue-50-2", "issue-50-3"]
        ingest_all(path, BATCH, "issue-50")  # re-filing the same issue does not duplicate
        ingest_all(path, BODY, "issue-51")  # single-note issues still work
        blob = json.loads(path.read_text())
        ids = sorted(n["id"] for n in blob["notes"])
        assert ids == ["issue-50-1", "issue-50-2", "issue-50-3", "issue-51", "old"] and blob["version"] == 2


def test_sync_issues_adds_notes_once_and_keeps_seeds():
    from ingest_note import is_note_issue, sync_issues
    issues = [
        {"number": 1, "title": "Note: ATL Andy Dalton — old", "labels": [], "body": BODY},
        {"number": 2, "title": "Notes batch 12/11: 3 notes", "labels": [], "body": BATCH},
        {"number": 3, "title": "Notes batch 12/11: 3 notes", "labels": [], "body": BATCH},  # re-sent batch
        {"number": 4, "title": "Unrelated", "labels": [], "body": "hello"},
    ]
    assert [is_note_issue(i) for i in issues] == [True, True, True, False]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "notes.json"
        path.write_text(json.dumps({"version": 2, "notes": [{"id": "seed-p-det-x", "text": "seed", "source": "persona"}]}))
        res = sync_issues(path, [i for i in issues if is_note_issue(i)])
        assert res["added"] == ["issue-1", "issue-2-1", "issue-2-2", "issue-2-3"] and res["duplicates_skipped"] == 3
        assert sync_issues(path, issues[:3])["added"] == []
        blob = json.loads(path.read_text())
        assert len(blob["notes"]) == 5 and any(n["id"] == "seed-p-det-x" for n in blob["notes"])


def test_sync_issues_adds_notes_once_and_keeps_seeds():
    from ingest_note import is_note_issue, sync_issues
    issues = [
        {"number": 1, "title": "Note: ATL Andy Dalton — old", "labels": [], "body": BODY},
        {"number": 2, "title": "Notes batch 12/11: 3 notes", "labels": [], "body": BATCH},
        {"number": 3, "title": "Notes batch 12/11: 3 notes", "labels": [], "body": BATCH},  # re-sent batch
        {"number": 4, "title": "Unrelated", "labels": [], "body": "hello"},
    ]
    assert [is_note_issue(i) for i in issues] == [True, True, True, False]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "notes.json"
        path.write_text(json.dumps({"version": 2, "notes": [{"id": "seed-p-det-x", "text": "seed", "source": "persona"}]}))
        res = sync_issues(path, [i for i in issues if is_note_issue(i)])
        assert res["added"] == ["issue-1", "issue-2-1", "issue-2-2", "issue-2-3"] and res["duplicates_skipped"] == 3
        assert sync_issues(path, issues[:3])["added"] == []
        blob = json.loads(path.read_text())
        assert len(blob["notes"]) == 5 and any(n["id"] == "seed-p-det-x" for n in blob["notes"])
