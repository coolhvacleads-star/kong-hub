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


def test_role_cap_preserves_season_tgt_pg_for_kept_extra_restore():
    from hub.role_cap import apply_high_usage_cap
    wilson = _wr(
        "Wilson", 4, 0.0, True,
        route_pct=0.25, tprr=0.0, tgt_pg=4.2,
        role_targets=1.0, role_n=3,
        role_log=[{"week": 12, "carries": 0, "targets": 1, "snap": 0.4},
                  {"week": 13, "carries": 0, "targets": 1, "snap": 0.4},
                  {"week": 14, "carries": 0, "targets": 1, "snap": 0.4}],
        _weight=4.5, _gadget=0.0,
    )
    wr1 = _wr("WR1", 0, 0.25, role_targets=8.0, role_n=3, _weight=8.0, _gadget=0.0)
    apply_high_usage_cap([wr1, wilson])
    assert wilson.get("tgt_pg_season") == 4.2
    assert wilson["tgt_pg"] == 1.0  # capped
    ns.restore_kept_extra_share([wr1, wilson])
    # 0.6*1.0 + 0.4*4.2 = 2.28 -> 2.28/32 = 0.07125 (vs crushed 1.0/32 = 0.03125)
    assert wilson["target"] > 0.065
