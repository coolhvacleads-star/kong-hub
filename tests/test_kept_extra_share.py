"""Leftover from 7c2b22f: kept extra WRs (Wilson, Hunter) lost their target share to the rotation cut / role cap."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hub import nfl_sim as ns  # noqa: E402
from hub.nfl_engine import _concentrate  # noqa: E402


def _wr(name, depth, target, kept=False, **kw):
    row = {"name": name, "pos": "WR", "depth": depth, "status": "active", "target": target, "route_pct": 0.6, "tprr": 0.2, "carry": 0.0}
    if kept:
        row["kept_extra"] = True
    row.update(kw)
    return row


def test_concentrate_keeps_kept_extra_wr_share():
    players = [_wr("A", 0, .25), _wr("B", 1, .15), _wr("C", 2, .1), _wr("D", 3, .08), _wr("Wilson", 4, .073, True), _wr("Bench", 5, .05)]
    _concentrate(players)
    by = {p["name"]: p for p in players}
    assert by["Wilson"]["target"] == .073 and by["Wilson"]["route_pct"] == 0.6
    assert by["Bench"]["target"] == 0.0  # ordinary depth WRs are still cut


def test_hunter_with_no_share_gets_recent_role_and_pool_renormalizes():
    hunter = _wr("Hunter", 4, 0.0, True, route_pct=0.138, tprr=0.0, role_targets=2.0, role_n=3, tgt_pg=1.33)
    meyers = _wr("Meyers", 0, .315)
    live = [hunter, meyers, _wr("Cameron", 1, .156)]
    ns.restore_kept_extra_share(live)
    assert hunter["target"] > 0.05  # 0.6*2.0 + 0.4*1.33 = 1.73 targets -> ~5.4%
    before = ns.catcher_share(meyers)
    shares = [ns.catcher_share(p) for p in live]
    assert ns.catcher_share(hunter) > 0
    assert before / sum(shares) < 1.0 and before / sum(shares) < before / (sum(shares) - ns.catcher_share(hunter))


def test_untouched_players_are_not_changed():
    a = _wr("A", 0, .25)
    ns.restore_kept_extra_share([a])
    assert a["target"] == .25 and a["route_pct"] == 0.6
