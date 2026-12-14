"""Big Buck Hunter form: a quarterback's zero-attempt and mop-up weeks are not his form (Rudolph, MNF 12/14: 'season avg 5.0')."""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hub import bot_parlays as bp  # noqa: E402


def _db(tmp_path, rows):
    path = tmp_path / "k.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE nfl_player_weeks (season INT, week INT, player_name TEXT, pass_yards REAL, completions REAL, pass_attempts REAL, rush_yards REAL, carries REAL, receptions REAL, rec_yards REAL)")
    conn.executemany("INSERT INTO nfl_player_weeks VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()
    return path


def test_backup_weeks_do_not_drag_qb_form(tmp_path):
    rows = [(2026, w, "Back Up", 0, 0, 0, 0, 0, 0, 0) for w in range(1, 7)]
    rows += [(2026, 7, "Back Up", 142, 9, 15, 0, 0, 0, 0), (2026, 8, "Back Up", 286, 20, 29, 0, 0, 0, 0)]
    db = _db(tmp_path, rows)
    form = bp.load_form(2026, 14, db)
    assert "completions" not in form["Back Up"]  # only 2 real games: no form, no fake 'under' edge
    assert "completions" not in form["Back Up"] and "pass_yds" not in form["Back Up"]
    assert form["Back Up"]["rush_att"][2] == 8  # non-QB stats keep every week


def test_full_time_qb_form_unchanged(tmp_path):
    rows = [(2026, w, "Starter", 250, 22, 33, 5, 2, 0, 0) for w in range(1, 7)]
    form = bp.load_form(2026, 14, _db(tmp_path, rows))
    assert form["Starter"]["completions"] == (22.0, 22.0, 6)
