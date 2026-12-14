"""MNF 12/14: Roman Wilson (ESPN Active) was cut by the 4-WR rotation and read as absent; Travis Hunter never reached the sim."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hub.nfl_export import _side_blob  # noqa: E402
from hub.nfl_roster import normalize_person  # noqa: E402


def _blob(team, wrs, blocked=(), injuries=()):
    sunday = {"skill": {team: {"QB": ["Q B"], "RB": ["R B"], "WR": wrs, "TE": ["T E"]}}, "injuries": list(injuries)}
    return _side_blob({}, [], team, sunday, {normalize_person(n) for n in blocked})


def test_wilson_kept_active_when_espn_lists_him_active():
    wrs = ["A One", "B Two", "C Three", "D Four", "Roman Wilson"]
    blob = _blob("PIT", wrs, blocked=["Roman Wilson"], injuries=[{"name": "Roman Wilson", "status": "Active"}])
    row = [p for p in blob["players"] if p["name"] == "Roman Wilson"]
    assert row and row[0]["status"] == "active" and row[0]["pos"] == "WR"


def test_hunter_kept_as_wr():
    blob = _blob("JAX", ["A One", "B Two", "C Three", "D Four", "Travis Hunter"], injuries=[{"name": "Travis Hunter", "status": "Active"}])
    assert any(p["name"] == "Travis Hunter" and p["pos"] == "WR" and p["status"] == "active" for p in blob["players"])


def test_other_fifth_wr_still_cut_and_real_outs_stay_out():
    blob = _blob("PIT", ["A One", "B Two", "C Three", "D Four", "E Five"])
    assert not any(p["name"] == "E Five" for p in blob["players"])
    blob = _blob("PIT", ["A One", "B Two", "C Three", "D Four", "Roman Wilson"], blocked=["Roman Wilson"], injuries=[{"name": "Roman Wilson", "status": "Out"}])
    assert not any(p["name"] == "Roman Wilson" and p["status"] == "active" for p in blob["players"])
