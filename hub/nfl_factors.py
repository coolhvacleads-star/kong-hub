"""Build the matchup spec from nflverse, Next Gen Stats, FTN, snaps, and Madden.

Every rate is computed from rows dated before the kickoff week. A missing
personal sample falls back to the 2026 positional average of players who have
the feed, and the split records that source.
"""

from __future__ import annotations

from hub.nfl_volume import game_weight, snap_index, snap_pct, typical_snap

import math
from collections import defaultdict

from hub.line_grades import _canon
from hub.nfl_roster import PLAYABLE, RAMP_SHARE, normalize_person
from hub.util import clamp

INDOOR = {"dome", "closed", "indoor", "canopy", "retractable"}
OUTDOOR = {"outdoors", "open", "outdoor"}


def attach(conn, fact: dict, season: int, week: int, bundle: "Bundle") -> None:
    """Fill fact['engine'] and copy splits onto the lineup already stored."""
    away = fact["away"]
    home = fact["home"]
    weather = fact.get("weather") or {}
    roof = fact.get("roof") or "outdoor"
    spec = {
        "id": fact["id"],
        "roof": roof,
        "wind": weather.get("wind_game_mph") or weather.get("wind_mph") or 0,
        "wind_game": weather.get("wind_game_mph") or weather.get("wind_mph") or 0,
        "gust": weather.get("gust_mph") or 0,
        "precip": weather.get("precip_probability") or 0,
        "precip_in": weather.get("precip_in") or 0,
        "wet": bool(weather.get("wet")),
        "temp": weather.get("temp_f"),
        "altitude": fact.get("altitude_ft") or 0,
        "homeSpread": fact.get("home_spread") if fact.get("home_spread") is not None else fact.get("spread"),
        "total": fact.get("total"),
        "league": bundle.league,
        "weights": {
            "opportunity": "route_pct x tprr",
            "vs_opp": "n/(n+4) toward 1, cap 0.85-1.18",
            "env": "n/(n+6) toward 1",
            "efficiency": "45% skill, 30% defense, 15% trench, 10% history",
            "market": "65% vegas team total, 35% EPA",
        },
        "away": bundle.side(fact["lineup"]["away"], home, roof, weather),
        "home": bundle.side(fact["lineup"]["home"], away, roof, weather),
    }
    fact["engine"] = spec
    fact["lineup"] = {"away": spec["away"], "home": spec["home"]}


class Bundle:
    def __init__(self, conn, season: int, week: int):
        self.season = season
        self.week = week
        self.display: dict[str, str] = {}
        self.teams_of: dict[str, set] = defaultdict(set)
        self.init_index: dict[tuple, list] = defaultdict(list)
        self.weeks: dict[str, list] = defaultdict(list)
        self.games = {}
        self.ngs: dict[str, list] = defaultdict(list)
        self.ftn: dict[str, list] = defaultdict(list)
        self.snaps: dict[str, list] = defaultdict(list)
        self.routes: dict[str, list] = defaultdict(list)
        self.plays: dict[str, list] = defaultdict(list)
        self.adv_def: list = []
        self.espn: dict[str, dict] = {}
        self.espn_club: dict[str, str] = {}
        self.espn_inactive: set[tuple[str, str]] = set()
        self.unit_chart: dict = {}
        self.specialists: dict[str, list] = {}
        self.full_roster: dict[str, list] = {}
        self.madden: dict[str, dict] = {}
        self._load(conn)
        self.dvp = self._build_dvp()
        self.league = self._league()
        self.route_ratio = self._route_ratios()

    def side(self, blob: dict, opponent: str, roof: str, weather: dict) -> dict:
        team = blob["team"]
        players = []
        for row in blob.get("players") or []:
            players.append(self.player(row, team, opponent, roof, weather))
        self._usage_rates(players, team)
        self._give_back_departures(players, team)
        vacuum = self._role_vacuum(players, team)
        self._breakout_carries(players, team)
        trench = self._trench(team, players, blob.get("olChart") or [])
        removed = []
        by_pos = defaultdict(list)
        for player in players:
            by_pos[player["pos"]].append(player)
        for pos, group in by_pos.items():
            group.sort(key=lambda item: item["depth"])
            for index, player in enumerate(group):
                if player["status"] != "out":
                    continue
                nxt = next((item["name"] for item in group[index + 1:] if item["status"] != "out"), None)
                removed.append({
                    "name": player["name"],
                    "pos": pos,
                    "status": player.get("note") or "Out",
                    "replaced_by": nxt,
                })
        self._attach_season_cards(players, team)
        return {
            "team": team,
            "vacuum": vacuum,
            "offEpa": blob.get("offEpa") or 0,
            "defEpa": blob.get("defEpa") or 0,
            "passRate": blob.get("passRate") or 0.57,
            "proe": blob.get("proe") or 0,
            "plays": blob.get("plays") or 5.6,
            "pace": blob.get("pace"),
            "madden_ol_pb": trench["ol_pb"],
            "madden_ol_rb": trench["ol_rb"],
            "madden_dl_pr": trench["dl_pr"],
            "madden_run_def": trench["run_def"],
            "madden_cov": trench["cov"],
            "ol": trench["ol"],
            "dl": trench["dl"],
            "cb": trench["cb"],
            "lb": trench["lb"],
            "removed": removed,
            "players": players,
            "specialists": self.specialists.get(team) or [],
            "roster": self.full_roster.get(team) or [],
        }

    def _install_units(self, conn) -> None:
        from hub.nfl_units import units_from_conn
        if not _table(conn, "nfl_espn_roster"):
            return
        self.unit_chart = units_from_conn(conn, self.season, self.week)
        for team, blob in self.unit_chart.items():
            have = {self._resolve(row["player_name"], team) for row in (self.madden.get(team) or [])}
            for key in ("ol", "dl", "cb", "lb", "specialists"):
                for row in blob.get(key) or []:
                    norm = self._resolve(row["player_name"], team)
                    if norm in have:
                        continue
                    self.madden.setdefault(team, []).append(row)
                    have.add(norm)
            self.specialists[team] = [
                {"name": row["name"], "pos": row["pos"], "status": row["status"], "depth": row["depth"], "overall": row.get("overall"), "grade_source": row.get("grade_source"), "moved": row.get("moved"), "from": row.get("from")}
                for row in blob.get("specialists") or []
            ]
            self.full_roster[team] = blob.get("roster") or []

    def _usage_rates(self, players: list[dict], team: str) -> None:
        """Own per-game targets and carries. A new club gets 45% until he has played there."""
        for player in players:
            norm = self._resolve(player["name"], team)
            logs = [
                row for row in self.weeks.get(norm, [])
                if int(row.get("season") or 0) == self.season and 0 < int(row.get("week") or 0) < self.week
            ]
            snaps = list(self.snaps.get(norm) or [])
            typ = typical_snap(snaps)
            if typ is not None:
                player["snap_pct"] = round(typ, 3)
            from hub.role_cap import attach_role
            attach_role(player, logs, snaps, team, self.season, self.week)
            rates = usage_rate(logs, team, ramp=RAMP_SHARE, snaps=snaps)
            if rates.get("ramp"):
                player["role"] = "ramp"
            for key in ("tgt_pg", "rec_pg", "rush_pg"):
                if rates.get(key) is not None:
                    player[key] = rates[key]
            if player.get("pos") == "RB" and player.get("rush_pg") is not None:
                player["rush_recent"] = player["rush_pg"]
            if player.get("pos") == "QB":
                for key, value in qb_pass_rates(logs, team, snaps=snaps).items():
                    player[key] = value
        try:
            from hub.role_cap import attach_usage_actual
            attach_usage_actual(players, self.weeks, team, self.season, self.week)
        except Exception as exc:
            print(f"usage_actual skipped: {type(exc).__name__}: {exc}")

    def _attach_season_cards(self, players: list[dict], team: str) -> None:
        """Season averages, totals, highs, and the week-by-week log from nflverse weeks already in memory."""
        for player in players:
            norm = self._resolve(player["name"], team)
            logs = [
                row for row in self.weeks.get(norm, [])
                if int(row.get("season") or 0) == self.season and 0 < int(row.get("week") or 0) < self.week
            ]
            here = [row for row in logs if _canon(row.get("team") or "") == team]
            src = here or logs
            n = len(src)
            routes = ((player.get("splits") or {}).get("routes") or {})
            ua = player.get("usage_actual") or {}

            def tot(key):
                return sum(float(row.get(key) or 0) for row in src)

            def high(key):
                return max((float(row.get(key) or 0) for row in src), default=0)

            rec_yds, recs, tgts = tot("rec_yards"), tot("receptions"), tot("targets")
            rush_yds, car = tot("rush_yards"), tot("carries")
            pass_yds, att, comp = tot("pass_yards"), tot("pass_attempts"), tot("completions")
            season = {"games": n}
            if n:
                season.update({
                    "tgt_share": ua.get("tgt_share"),
                    "car_share": ua.get("car_share"),
                    "tgt_pg": round(tgts / n, 2),
                    "tgt": round(tgts, 1),
                    "rec_pg": round(recs / n, 2),
                    "rec": round(recs, 1),
                    "rec_yds_pg": round(rec_yds / n, 2),
                    "rec_yds": round(rec_yds, 1),
                    "rec_yds_high": round(high("rec_yards"), 1),
                    "carries_pg": round(car / n, 2),
                    "carries": round(car, 1),
                    "rush_yds_pg": round(rush_yds / n, 2),
                    "rush_yds": round(rush_yds, 1),
                    "rush_yds_high": round(high("rush_yards"), 1),
                })
                if att or player.get("pos") == "QB":
                    season.update({
                        "att_pg": round(att / n, 2),
                        "att": round(att, 1),
                        "comp_pg": round(comp / n, 2),
                        "comp": round(comp, 1),
                        "pass_yds_pg": round(pass_yds / n, 2),
                        "pass_yds": round(pass_yds, 1),
                        "pass_yds_high": round(high("pass_yards"), 1),
                    })
                if player.get("rec_g") is None and recs:
                    player["rec_g"] = round(recs / n, 2)
            if routes.get("routes_per_game") is not None:
                season["routes_pg"] = routes.get("routes_per_game")
            if routes.get("route_pct") is not None or player.get("route_pct") is not None:
                season["route_pct"] = routes.get("route_pct") if routes.get("route_pct") is not None else player.get("route_pct")
            player["season"] = season
            try:
                player["game_log"] = game_log(src, self.games, player.get("pos") or "WR")
            except Exception:
                player["game_log"] = []

    def _give_back_departures(self, players: list[dict], team: str) -> None:
        """Split a traded player's old per-game work across the teammates who stayed."""
        present = {normalize_person(player["name"]) for player in players}
        departed_tgt = 0.0
        departed_rush = 0.0
        for norm, logs in self.weeks.items():
            if norm in present:
                continue
            club = self.espn_club.get(norm)
            if not club or club == team:
                continue
            mine = [
                row for row in logs
                if _canon(row.get("team") or "") == team
                and int(row.get("season") or 0) == self.season
                and 0 < int(row.get("week") or 0) < self.week
            ]
            if not mine:
                continue
            departed_tgt += per_week(mine, "targets") or 0.0
            departed_rush += per_week(mine, "carries") or 0.0
        _spread(players, {"WR", "TE", "RB"}, "tgt_pg", departed_tgt)
        _spread(players, {"RB"}, "rush_pg", departed_rush)
        for player in players:
            if player.get("pos") == "RB" and player.get("rush_pg") is not None:
                player["rush_recent"] = player["rush_pg"]

    def _role_vacuum(self, players: list[dict], team: str) -> dict | None:
        """Re-split an absent contributor's targets/carries by the games this club played without him."""
        try:
            from hub import role_vacuum as rv
            norm_of = {id(p): self._resolve(p["name"], team) for p in players}
            active_norms = {norm_of[id(p)] for p in players if p.get("status") != "out"}
            out_norms = {norm_of[id(p)] for p in players if p.get("status") == "out"}
            # On this club this season but not active: injury report Outs plus IR/omitted players not traded away.
            gone = set(out_norms)
            for norm, rows in self.weeks.items():
                if norm in active_norms or norm in gone:
                    continue
                club = self.espn_club.get(norm)
                if club and club != team:
                    continue
                if any(_canon(r.get("team") or "") == team and int(r.get("season") or 0) == self.season for r in rows):
                    gone.add(norm)
            logs = {}
            for norm in set(active_norms) | gone:
                logs[norm] = [{"season": int(r.get("season") or 0), "week": int(r.get("week") or 0), "team": _canon(r.get("team") or ""),
                               "targets": float(r.get("targets") or 0), "carries": float(r.get("carries") or 0)} for r in self.weeks.get(norm, [])]
            absent = rv.stars(logs, team, self.season, self.week, gone)
            if not absent:
                return None
            # Club games come from every player's log, so include the whole club's rows for game discovery.
            for norm, rows in self.weeks.items():
                if norm not in logs and any(_canon(r.get("team") or "") == team for r in rows):
                    logs[norm] = [{"season": int(r.get("season") or 0), "week": int(r.get("week") or 0), "team": _canon(r.get("team") or ""),
                                   "targets": float(r.get("targets") or 0), "carries": float(r.get("carries") or 0)} for r in rows]
            active = {norm_of[id(p)]: {"pos": p.get("pos"), "tgt_pg": p.get("tgt_pg"), "rush_pg": p.get("rush_pg")}
                      for p in players if p.get("status") != "out" and p.get("pos") in {"WR", "TE", "RB"}}
            res = rv.redistribute(logs, team, self.season, self.week, active, absent)
            names = {norm: self.display.get(norm) or norm for norm in absent}
            ranks = self._depth_ranks(players)
            for player in players:
                norm = norm_of[id(player)]
                if player.get("status") == "out" and norm in absent:
                    # Already re-split here; zero it so the sim does not split it a second time.
                    player["vacuum_vacated"] = {"tgt_pg": player.get("tgt_pg"), "rush_pg": player.get("rush_pg")}
                    player["tgt_pg"] = 0.0
                    if player.get("pos") == "RB":
                        player["rush_pg"] = 0.0
                    continue
                got = res["players"].get(norm)
                if not got or player.get("status") == "out":
                    continue
                delta = {}
                if got.get("tgt_pg") is not None and player.get("tgt_pg") is not None:
                    delta["tgt"] = round(got["tgt_pg"] - float(player["tgt_pg"]), 2)
                    player["tgt_pg"] = round(got["tgt_pg"], 2)
                if got.get("rush_pg") is not None and player.get("rush_pg") is not None:
                    delta["car"] = round(got["rush_pg"] - float(player["rush_pg"]), 2)
                    player["rush_pg"] = round(got["rush_pg"], 2)
                    player["rush_recent"] = player["rush_pg"]
                if delta:
                    self._cap_by_history(player, delta, int(got.get("n") or 0), ranks.get(id(player)))
                    player["vacuum"] = {**delta, "n": got["n"], "without": sorted(names.values())}
            # The volume the established teammates did not absorb goes to the depth guys (backtest: that is
            # where it really lands), so team targets/carries stay whole and the QB's volume is not cut.
            # Capped (+1.5 targets, +4 carries a man): the backtest says known teammates absorb little, not
            # that one backup inherits the whole role. What is left stays untargeted, as before.
            history = {p.get("name"): res["players"].get(norm_of[id(p)]) or {} for p in players}
            self._fill_depth(players, absent, "tgt_pg", {"WR", "TE"}, 3.0, "tgt", history)
            self._fill_depth(players, absent, "rush_pg", {"RB"}, 6.0, "car", history)
            summary_conserve = {
                "tgt_vacated": round(sum(a["tgt_pg"] for a in absent.values()), 2),
                "tgt_reassigned": round(sum(float((p.get("vacuum") or {}).get("tgt") or 0) for p in players if p.get("status") != "out"), 2),
                "car_vacated": round(sum(a["rush_pg"] for a in absent.values()), 2),
                "car_reassigned": round(sum(float((p.get("vacuum") or {}).get("car") or 0) for p in players if p.get("status") != "out"), 2),
            }
            summary = {"team": team, "out": [{"name": names[n], "tgt_pg": round(a["tgt_pg"], 1), "rush_pg": round(a["rush_pg"], 1)} for n, a in absent.items()],
                       "games_without": res["games"], "pass_shift": res["pass_shift"], "conserve": summary_conserve}
            self.vacuum_by_team = getattr(self, "vacuum_by_team", {})
            self.vacuum_by_team[team] = summary
            return summary
        except Exception as exc:  # never break a publish over this
            print(f"role vacuum skipped for {team}: {exc}")
            return None

    # Who may inherit leftover volume, and how much at most (per game): starters at a position are
    # skipped, then the next two on the depth chart. Deep backups get little; history caps the rest.
    FILL_STARTERS = {"RB": 1, "WR": 3, "TE": 1}
    FILL_CAPS = {"tgt_pg": (0.6, 0.3), "rush_pg": (1.5, 0.6)}
    # Gain caps by games-without-starter history (n). Starters: n=0 +3 car/+1.5 tgt, n=1 +4/+2,
    # n=2 +6/+3, n>=3 uncapped. Backups with no history get the depth-fill caps, so one boost, not two.
    STARTER_CAPS = {0: (1.5, 3.0), 1: (2.0, 4.0), 2: (3.0, 6.0)}

    @classmethod
    def _depth_ranks(cls, players: list[dict]) -> dict:
        """id(player) -> (rank within active position group, is_starter)."""
        out = {}
        for pos in ("RB", "WR", "TE"):
            field = "rush_pg" if pos == "RB" else "tgt_pg"

            def key(p):
                d = p.get("depth")
                d = 9 if d in (None, "") else int(d)
                return (d, -float(p.get(field) or 0.0))
            group = sorted((p for p in players if p.get("status") != "out" and p.get("pos") == pos), key=key)
            starters = cls.FILL_STARTERS.get(pos, 1)
            for i, p in enumerate(group):
                out[id(p)] = (i if i < starters else i - starters, i < starters)
        return out

    @classmethod
    def _cap_by_history(cls, player: dict, delta: dict, n: int, rank) -> None:
        """Shrink a positive vacuum gain by how much games-without-starter history backs it."""
        if not rank:
            return
        idx, starter = rank
        if starter:
            if n >= 3:
                return
            caps = cls.STARTER_CAPS[n]
        elif n == 0:
            caps = (cls.FILL_CAPS["tgt_pg"][min(idx, 1)], cls.FILL_CAPS["rush_pg"][min(idx, 1)])
        else:
            return
        for tag, field, cap in (("tgt", "tgt_pg", caps[0]), ("car", "rush_pg", caps[1])):
            gain = delta.get(tag)
            if gain is None or gain <= cap:
                continue
            player[field] = round(float(player[field]) - gain + cap, 2)
            if field == "rush_pg":
                player["rush_recent"] = player[field]
            delta[tag] = round(cap, 2)
            delta.setdefault("capped", []).append(tag)

    @classmethod
    def _fill_depth(cls, players: list[dict], absent: dict, field: str, positions: set, ceiling: float, tag: str,
                    history: dict | None = None) -> None:
        history = history or {}
        vacated = sum(a["tgt_pg" if field == "tgt_pg" else "rush_pg"] for a in absent.values())
        taken = sum(float((p.get("vacuum") or {}).get(tag) or 0.0) for p in players if p.get("status") != "out")
        left = vacated - taken
        if left <= 0.3:
            return

        def rank_key(p):
            d = p.get("depth")
            d = 9 if d in (None, "") else int(d)
            return (d, -float(p.get(field) or 0.0))

        eligible = []
        for pos in positions:
            group = sorted((p for p in players if p.get("status") != "out" and p.get("pos") == pos), key=rank_key)
            backups = group[cls.FILL_STARTERS.get(pos, 1):][:2]
            eligible += [(i, p) for i, p in enumerate(backups) if float(p.get(field) or 0.0) < ceiling]
        if not eligible:
            return
        eligible.sort(key=lambda t: (t[0], rank_key(t[1])))
        caps = cls.FILL_CAPS[field]
        weights = [1.0 / (i + 1) for i, _ in eligible]
        total = sum(weights)
        for (rank, p), w in zip(eligible, weights):
            cap = caps[min(rank, 1)]
            hist = history.get(p.get("name")) or {}
            past = hist.get("wowy_t" if field == "tgt_pg" else "wowy_c")
            if not hist.get("n") and float((p.get("vacuum") or {}).get(tag) or 0.0) >= 0.05:
                continue  # no history and already boosted by the general split: one boost, not both
            if hist.get("n") and past is not None:
                # Never past what his own games without the starter support.
                cap = min(cap, max(0.0, float(past) - float(p.get(field) or 0.0)))
            add = round(min(left * w / total, cap), 2)
            if add < 0.05:
                continue
            p[field] = round(float(p.get(field) or 0.0) + add, 2)
            if field == "rush_pg":
                p["rush_recent"] = p[field]
            v = p.setdefault("vacuum", {"n": int(hist.get("n") or 0), "without": []})
            v[tag] = round(float(v.get(tag) or 0.0) + add, 2)
            v["depth_fill"] = True

    def _breakout_carries(self, players: list[dict], team: str) -> None:
        """A back whose last two games are 1.75x his earlier rate keeps a lead share."""
        rbs = [player for player in players if player.get("pos") == "RB" and player.get("status") != "out"]
        qualified = []
        for player in rbs:
            norm = self._resolve(player["name"], team)
            logs = [row for row in self.weeks.get(norm, []) if row["team"] == team and row["season"] == self.season and row["week"] < self.week and (row.get("carries") or 0) > 0]
            logs.sort(key=lambda row: row["week"])
            if len(logs) < 3:
                continue
            last2 = logs[-2:]
            earlier = logs[:-2]
            last2_car = sum(row["carries"] or 0 for row in last2)
            early_car = sum(row["carries"] or 0 for row in earlier)
            early_pg = early_car / max(len(earlier), 1)
            if last2_car >= 30 and early_pg > 0 and (last2_car / 2.0) >= 1.75 * early_pg:
                ypc = sum(row["rush_yards"] or 0 for row in last2) / last2_car
                qualified.append((player, last2_car, ypc))
        if not qualified:
            return
        lead, _carries, ypc = max(qualified, key=lambda item: item[1])
        others = [player for player in rbs if player is not lead]
        others.sort(key=lambda player: float(player.get("carry") or 0), reverse=True)
        others = others[:2]
        lead["carry"] = 0.56
        lead["ypc"] = round(min(max(ypc, 4.8), 5.7), 2)
        weight = sum(max(float(player.get("carry") or 0), 0.04) for player in others) or 1.0
        for player in rbs:
            if player is lead:
                continue
            if player not in others:
                player["carry"] = 0.0
                continue
            player["carry"] = round(0.44 * max(float(player.get("carry") or 0), 0.04) / weight, 3)

    def player(self, row: dict, team: str, opponent: str, roof: str, weather: dict) -> dict:
        name = row["name"]
        norm = self._remember(name, team)
        pos = (row.get("pos") or "WR").upper()
        logs = self.weeks.get(norm) or []
        active = [item for item in logs if _active(item, pos)]
        vs = self._vs(norm, pos, opponent, active)
        env = self._env(norm, pos, active, roof, weather)
        success = self._success(norm, pos, opponent)
        routes = self._routes(norm, pos, team)
        opened = self._open(norm, pos)
        skill = self._skill(norm, pos, active)
        opp_mult = self._opp_mult(pos, opponent)
        cmp_mult = self._cmp_mult(opponent)
        from hub.dvp import for_player as dvp_for_player
        dvp_fields = dvp_for_player(getattr(self, "dvp", None), pos, opponent)
        built = dict(row)
        built.update({
            "route_pct": routes["route_pct"],
            "tprr": routes["tprr"],
            "ypr": routes.get("ypr") or _rate(active, "rec_yards", "receptions", 8, 11.0),
            "skill_index": skill,
            "opp_pos_mult": opp_mult,
            **dvp_fields,
            "vs_opp_mult": vs["mult"],
            "env_mult": env["mult"],
            "success_mult": success["mult"],
            "open_pct": opened["open_pct"],
            "sep": opened["sep"],
            "cushion": opened["cushion"],
            "yac_oe": opened["yac_oe"],
            "cmp_mult": cmp_mult,
            "rzTarget": _rz_rate(active, "rz_targets", "targets"),
            "rzCarry": _rz_rate(active, "rz_carries", "carries"),
            "madden_skill": self._skill_grade(norm, team),
            **_qb_rush_fields(pos, active, season=self.season),
            "splits": {
                "vs_opp": vs,
                "env": env,
                "success": success,
                "routes": routes,
                "open": opened,
                **usage_splits(active, self.games, opponent, env.get("sunday") or "", routes, opened),
            },
        })
        return built

    def _load(self, conn) -> None:
        season, week = self.season, self.week
        for row in conn.execute(
            """
            SELECT season, week, away_team, home_team, roof, wind_mph, temp_f, gameday
              FROM nfl_game_context
             WHERE season < ? OR (season = ? AND week < ?)
            """,
            (season, season, week),
        ):
            for team, opp in ((row["away_team"], row["home_team"]), (row["home_team"], row["away_team"])):
                self.games[(int(row["season"]), int(row["week"]), _canon(team))] = {
                    "opp": _canon(opp),
                    "roof": (row["roof"] or "").lower(),
                    "wind": row["wind_mph"],
                    "temp": row["temp_f"],
                    "date": str(row["gameday"] or "")[:10] or None,
                }
        week_cols = {row[1] for row in conn.execute("PRAGMA table_info(nfl_player_weeks)")}
        sack_sql = ", sacks" if "sacks" in week_cols else ""
        for row in conn.execute(
            f"""
            SELECT season, week, team, player_name, position, targets, carries, receptions,
                   rec_yards, rush_yards, pass_yards, pass_attempts, completions,
                   rec_tds, rush_tds, pass_tds, interceptions{sack_sql}, rz_targets, rz_carries
              FROM nfl_player_weeks
             WHERE season < ? OR (season = ? AND week < ?)
            """,
            (season, season, week),
        ):
            item = dict(row)
            item["team"] = _canon(item["team"])
            norm = self._remember(item["player_name"], item["team"])
            self.weeks[norm].append(item)
        self._rows(conn, "nfl_ngs", self.ngs, "player_name", "team", season, week)
        self._rows(conn, "nfl_ftn_targets", self.ftn, "player_name", "team", season, week)
        self._rows(conn, "nfl_snaps", self.snaps, "player_name", "team", season, week)
        self._rows(conn, "nfl_route_counts", self.routes, "player_name", "team", season, week)
        if _table(conn, "nfl_skill_plays"):
            for row in conn.execute(
                """
                SELECT * FROM nfl_skill_plays
                 WHERE season < ? OR (season = ? AND week < ?)
                """,
                (season, season, week),
            ):
                item = dict(row)
                norm = self._resolve(item["player_name"], item.get("offense"))
                self.plays[norm].append(item)
        if _table(conn, "nfl_adv"):
            self.adv_def = [dict(row) for row in conn.execute(
                """
                SELECT * FROM nfl_adv
                 WHERE kind='def' AND (season < ? OR (season = ? AND week < ?))
                """,
                (season, season, week),
            )]
        self._madden(conn)
        self._load_espn(conn)
        self._espn_clubs(conn)
        self._install_units(conn)

    def _rows(self, conn, table: str, bucket: dict, name_col: str, team_col: str, season: int, week: int) -> None:
        if not _table(conn, table):
            return
        for row in conn.execute(f"SELECT * FROM {table} WHERE season < ? OR (season = ? AND week < ? AND week > 0)", (season, season, week)):
            item = dict(row)
            team = _canon(item.get(team_col) or "")
            norm = self._resolve(item[name_col], team)
            bucket[norm].append(item)

    def _madden(self, conn) -> None:
        if not _table(conn, "line_player_grades"):
            return
        for row in conn.execute(
            """
            SELECT team, player_name, position, group_name, overall, pass_block, run_block,
                   power_moves, finesse_moves, block_shedding, pursuit, man_coverage,
                   zone_coverage, press, skill_grade, depth_rank
              FROM line_player_grades
            """
        ):
            team = _canon(row["team"])
            self.madden.setdefault(team, []).append(dict(row))
            self._remember(row["player_name"], team)

    def _league(self) -> dict:
        sep = {"WR": [], "TE": []}
        opened = {"WR": [], "TE": []}
        catch = []
        ypa = []
        success = defaultdict(lambda: [0, 0])
        cov = []
        for norm, rows in self.ngs.items():
            pos = self._pos(norm)
            for row in rows:
                if row.get("kind") != "rec" or row.get("separation") is None:
                    continue
                if pos in sep:
                    sep[pos].append(row["separation"])
                if row.get("catch_pct"):
                    catch.append(row["catch_pct"] / 100.0)
        for norm, rows in self.ftn.items():
            targets = sum(row["targets"] or 0 for row in rows)
            contested = sum(row["contested"] or 0 for row in rows)
            pos = self._pos(norm)
            if targets >= 8 and pos in opened:
                opened[pos].append(1 - contested / targets)
        for rows in self.weeks.values():
            attempts = sum(row["pass_attempts"] or 0 for row in rows)
            yards = sum(row["pass_yards"] or 0 for row in rows)
            if attempts >= 50:
                ypa.append(yards / attempts)
        for rows in self.plays.values():
            for row in rows:
                success[row["kind"]][0] += row["successes"] or 0
                success[row["kind"]][1] += row["plays"] or 0
        for rows in self.madden.values():
            for row in rows:
                if row["group_name"] == "cb":
                    grade = _mean_present(row.get("man_coverage"), row.get("zone_coverage"), row.get("press"))
                    if grade is not None:
                        cov.append(grade)
        def avg(values, fallback):
            return fallback if not values else sum(values) / len(values)
        league_success = {}
        for kind, (good, plays) in success.items():
            league_success[kind] = (good / plays) if plays else None
        rz_carries = 0.0
        carries = 0.0
        for rows in self.weeks.values():
            rz_carries += sum(row.get("rz_carries") or 0 for row in rows)
            carries += sum(row.get("carries") or 0 for row in rows)
        return {
            "rz_carry": (rz_carries / carries) if carries else 0.15,
            "sep": avg(sep["WR"], 2.9),
            "sep_te": avg(sep["TE"], 3.1),
            "open": avg(opened["WR"] + opened["TE"], 0.72),
            "catch": avg(catch, 0.64),
            "ypa": avg(ypa, 7.1),
            "cov": avg(cov, 78),
            "qb": 80,
            "success": league_success,
            "open_by_pos": {pos: avg(values, 0.72) for pos, values in opened.items()},
            "sep_by_pos": {"WR": avg(sep["WR"], 2.9), "TE": avg(sep["TE"], 3.1)},
        }

    def _route_ratios(self) -> dict:
        ratios = defaultdict(list)
        for norm, rows in self.routes.items():
            routes = sum(row["routes"] or 0 for row in rows)
            drops = sum(row["dropbacks"] or 0 for row in rows)
            snaps = [row["offense_pct"] for row in self.snaps.get(norm, []) if row.get("offense_pct")]
            if routes <= 0 or drops <= 0 or not snaps:
                continue
            route_pct = routes / drops
            snap_pct = sum(snaps) / len(snaps)
            if snap_pct <= 0.05:
                continue
            pos = self._pos(norm)
            if pos in {"WR", "TE", "RB"}:
                ratios[pos].append(route_pct / snap_pct)
        return {pos: (sorted(values)[len(values) // 2] if values else 1.0) for pos, values in ratios.items()}

    def _build_dvp(self) -> dict | None:
        """Defense vs position from the same weekly box scores (this season, weeks before this one)."""
        try:
            from hub import dvp as dvp_mod
            rows = []
            for logs in self.weeks.values():
                for row in logs:
                    meta = self.games.get((int(row["season"]), int(row["week"]), row["team"]))
                    if meta and int(row["season"]) == self.season:
                        rows.append({**row, "opp": meta["opp"]})
            built = dvp_mod.build(rows, self.season, self.week)
            return built if built.get("teams") else None
        except Exception as exc:  # never break a publish over this
            print(f"dvp skipped: {type(exc).__name__}: {exc}")
            return None

    def _vs(self, norm: str, pos: str, opponent: str, active: list) -> dict:
        games = []
        for row in active:
            meta = self.games.get((int(row["season"]), int(row["week"]), row["team"]))
            if meta and meta["opp"] == opponent:
                games.append(row)
        overall = _yards(active, pos)
        versus = _yards(games, pos)
        if not games or not overall:
            return {"games": 0, "mult": 1.0, "line": f"No career games vs {opponent} (2023–26)", "per_game": {}}
        # Only the last two seasons count, and a thin split barely moves the number (1 game is ~8%, not 20%).
        recent_games = [row for row in games if int(row.get("season") or 0) >= self.season - 1]
        raw = max(0.5, min(2.0, _yards(recent_games, pos) / overall)) if recent_games else 1.0
        mult = _shrink(len(recent_games), raw, 4 if len(recent_games) >= 3 else 12, 0.90, 1.12)
        per = _per_game(games, pos)
        line = _vs_line(opponent, len(games), pos, per)
        return {"games": len(games), "mult": round(mult, 3), "line": line, "per_game": per,
                "log": game_log(games, self.games, pos)}

    def _env(self, norm: str, pos: str, active: list, roof: str, weather: dict) -> dict:
        buckets = {"in": [], "out": [], "weather": []}
        for row in active:
            meta = self.games.get((int(row["season"]), int(row["week"]), row["team"]))
            if not meta:
                continue
            yards = _yards([row], pos)
            wind = meta["wind"] or 0
            temp = meta["temp"]
            bad = (wind or 0) >= 15 or (temp is not None and temp <= 40)
            if meta["roof"] in INDOOR:
                buckets["in"].append(yards)
            elif meta["roof"] in OUTDOOR or not meta["roof"]:
                buckets["out"].append(yards)
            if bad:
                buckets["weather"].append(yards)
        def avg(values):
            return None if not values else sum(values) / len(values)
        indoor_now = any(token in (roof or "").lower() for token in ("indoor", "dome", "canopy", "closed", "retractable"))
        wind_now = weather.get("wind_game_mph") or weather.get("wind_mph") or 0
        temp_now = weather.get("temp_f")
        precip = weather.get("precip_probability") or 0
        bad_now = (not indoor_now) and (wind_now >= 15 or (temp_now is not None and temp_now <= 40) or precip >= 40)
        if bad_now and buckets["weather"]:
            chosen, sample = "weather", buckets["weather"]
        elif indoor_now and buckets["in"]:
            chosen, sample = "in", buckets["in"]
        elif buckets["out"]:
            chosen, sample = "out", buckets["out"]
        else:
            chosen, sample = "none", []
        overall = _yards(active, pos)
        if sample and overall:
            mult = _shrink(len(sample), (sum(sample) / len(sample)) / overall, 6, 0.88, 1.12)
        else:
            mult = 1.0
        sunday = "Indoor" if indoor_now else "Outdoor"
        if weather.get("label"):
            sunday = ("Indoor · " if indoor_now else "Outdoor · ") + weather["label"].replace("°F · ", "°F · ")
            if indoor_now:
                sunday = "Indoor"
            else:
                sunday = "Outdoor · " + weather["label"]
        return {
            "n_in": len(buckets["in"]),
            "n_out": len(buckets["out"]),
            "n_weather": len(buckets["weather"]),
            "in_yds": _round(avg(buckets["in"])),
            "out_yds": _round(avg(buckets["out"])),
            "weather_yds": _round(avg(buckets["weather"])),
            "mult": round(mult, 3),
            "sunday": sunday,
            "bucket": chosen,
        }

    def _success(self, norm: str, pos: str, opponent: str) -> dict:
        kind = {"QB": "pass", "RB": "rush"}.get(pos, "target")
        plays = [row for row in self.plays.get(norm, []) if row["kind"] == kind]
        player_rate = _ratio(plays)
        opp_rows = []
        for rows in self.plays.values():
            for row in rows:
                if row["defense"] != opponent or row["kind"] != kind:
                    continue
                if pos in {"WR", "TE", "RB"} and self._pos(self._resolve(row["player_name"], row["offense"])) != pos:
                    continue
                opp_rows.append(row)
        opp_rate = _ratio(opp_rows)
        league = (self.league.get("success") or {}).get(kind)
        parts = []
        if player_rate is not None and opp_rate is not None:
            matchup = 0.5 * player_rate + 0.5 * opp_rate
        else:
            matchup = player_rate if player_rate is not None else opp_rate
        mult = 1.0 if matchup is None or not league else clamp(matchup / league, 0.92, 1.08)
        if matchup is not None:
            label = f"{matchup * 100:.1f}% Matchup Success"
            if player_rate is not None and opp_rate is not None:
                label += f" (Player {player_rate * 100:.1f}% vs {opponent} Def {opp_rate * 100:.1f}% allowed)"
        else:
            label = "No success sample"
        return {
            "player": _round(player_rate, 3) if player_rate is not None else None,
            "opp": _round(opp_rate, 3) if opp_rate is not None else None,
            "matchup": _round(matchup, 3) if matchup is not None else None,
            "league": _round(league, 3) if league else None,
            "mult": round(mult, 3),
            "label": label,
        }

    def _routes(self, norm: str, pos: str, team: str) -> dict:
        if pos not in {"WR", "TE", "RB"}:
            return {"routes_per_game": None, "route_pct": None, "tprr": None, "yprr": None, "ypr": None, "source": None}
        snap_rows = [row for row in self.snaps.get(norm, []) if row.get("team") == team and (row.get("offense_pct") or 0) > 0]
        current = [row for row in snap_rows if int(row["season"]) == self.season]
        earlier = [row for row in snap_rows if int(row["season"]) < self.season]
        snap_pct = None if not (current or snap_rows) else sum(row["offense_pct"] for row in (current or snap_rows)) / len(current or snap_rows)
        own = self.routes.get(norm) or []
        own_routes = sum(row["routes"] or 0 for row in own)
        own_drops = sum(row["dropbacks"] or 0 for row in own)
        ratio = None
        source = None
        prior_pct = None if not earlier else sum(row["offense_pct"] for row in earlier) / len(earlier)
        if own_routes > 0 and own_drops > 0 and prior_pct:
            ratio = (own_routes / own_drops) / max(prior_pct, 0.05)
            source = "participation"
        elif snap_pct and self.route_ratio.get(pos):
            ratio = self.route_ratio[pos]
            source = "snap_calibration"
        if snap_pct is None or ratio is None:
            espn_routes = (self.espn.get(norm) or {}).get("routes")
            drops = self._team_dropbacks(team)
            logs = [row for row in self.weeks.get(norm, []) if row["team"] == team and _active(row, pos)]
            games = len({(row["season"], row["week"]) for row in logs}) or 1
            if not espn_routes or not drops:
                return {"routes_per_game": None, "route_pct": None, "tprr": None, "yprr": None, "ypr": None, "source": None}
            routes_pg = float(espn_routes) / games
            route_pct = clamp(routes_pg / drops, 0.02, 0.96)
            targets = sum(row["targets"] or 0 for row in logs)
            yards = sum(row["rec_yards"] or 0 for row in logs)
            total_routes = routes_pg * games
            return {
                "routes_per_game": _round(routes_pg, 1),
                "route_pct": _round(route_pct, 3),
                "tprr": _round(targets / total_routes, 3) if total_routes else None,
                "yprr": _round(yards / total_routes, 2) if total_routes else None,
                "ypr": _round(yards / sum(row["receptions"] or 0 for row in logs), 2) if sum(row["receptions"] or 0 for row in logs) else None,
                "source": "espn",
            }
        espn = self.espn.get(norm) or {}
        route_pct = clamp(snap_pct * ratio, 0.02, 0.96)
        logs = [row for row in self.weeks.get(norm, []) if row["team"] == team]
        # Current role only: this season's games on this club (last 3 weighted most). Old seasons are dropped once he has 4 games.
        cur_logs = [row for row in logs if int(row["season"]) == self.season and 0 < int(row["week"]) < self.week and _active(row, pos)]
        blended = blended_route_tprr(cur_logs, current, ratio, self._team_dropbacks(team))
        if blended and blended.get("tprr") is not None:
            cur_all = [row for row in logs if int(row["season"]) == self.season and 0 < int(row["week"]) < self.week]
            yards = sum(row["rec_yards"] or 0 for row in cur_all)
            recs = sum(row["receptions"] or 0 for row in cur_all)
            ypr = yards / recs if recs else None
            total_routes = (blended["routes_pg"] or 0) * len(cur_logs)
            return {
                "routes_per_game": _round(blended["routes_pg"], 1),
                "route_pct": _round(blended["route_pct"], 3),
                "tprr": _round(blended["tprr"], 3),
                "yprr": _round(yards / total_routes, 2) if total_routes else None,
                "ypr": _round(ypr, 2) if ypr else None,
                "source": (source or "snap_calibration") + "+last3",
            }
        games = len({(row["season"], row["week"]) for row in logs if _active(row, pos)}) or len(snap_rows) or 1
        targets = sum(row["targets"] or 0 for row in logs)
        yards = sum(row["rec_yards"] or 0 for row in logs)
        team_drops = self._team_dropbacks(team)
        routes_pg = route_pct * team_drops if team_drops else None
        total_routes = (routes_pg or 0) * games
        tprr = targets / total_routes if total_routes else None
        yprr = yards / total_routes if total_routes else None
        ypr = yards / sum(row["receptions"] or 0 for row in logs) if sum(row["receptions"] or 0 for row in logs) else None
        return {
            "routes_per_game": _round(routes_pg, 1),
            "route_pct": _round(route_pct, 3),
            "tprr": _round(tprr, 3),
            "yprr": _round(yprr, 2),
            "ypr": _round(ypr, 2),
            "source": source,
        }

    def _team_dropbacks(self, team: str) -> float | None:
        attempts = []
        seen = defaultdict(float)
        games = set()
        for rows in self.weeks.values():
            for row in rows:
                if row["team"] != team:
                    continue
                if (row["pass_attempts"] or 0) <= 0:
                    continue
                key = (row["season"], row["week"])
                seen[key] += row["pass_attempts"] or 0
                games.add(key)
        if not games:
            return None
        return sum(seen.values()) / len(games)

    def _open(self, norm: str, pos: str) -> dict:
        if pos not in {"WR", "TE"}:
            return {"open_pct": None, "sep": None, "cushion": None, "yac_oe": None, "uncontested_pct": None, "source": None}
        ngs = [row for row in self.ngs.get(norm, []) if row.get("kind") == "rec" and row.get("separation") is not None]
        weight = sum(row.get("targets") or 1 for row in ngs) or 0
        sep = None if not ngs else sum((row.get("targets") or 1) * row["separation"] for row in ngs) / weight
        cushion = None if not ngs else sum((row.get("targets") or 1) * (row.get("cushion") or 0) for row in ngs) / weight
        yac = None if not ngs else sum((row.get("targets") or 1) * (row.get("yac_oe") or 0) for row in ngs) / weight
        ftn = self.ftn.get(norm) or []
        targets = sum(row["targets"] or 0 for row in ftn)
        contested = sum(row["contested"] or 0 for row in ftn)
        ftn_open = None if targets < 8 else 1 - contested / targets
        ngs_open = None if sep is None else 1 / (1 + math.exp(-(sep - 2.5) / 0.45))
        league_sep = self.league["sep_by_pos"].get(pos) or self.league["sep"]
        if ftn_open is not None and ngs_open is not None:
            open_pct, source = 0.7 * ftn_open + 0.3 * ngs_open, "ftn+ngs"
        elif ftn_open is not None:
            open_pct, source = ftn_open, "ftn"
        elif ngs_open is not None:
            open_pct, source = ngs_open, "ngs"
        else:
            open_pct, source = self.league["open_by_pos"].get(pos) or self.league["open"], "2026 position"
            sep = sep if sep is not None else league_sep
        espn = self.espn.get(norm)
        if espn and espn.get("open_score") is not None:
            espn_open = float(espn["open_score"]) / 100.0
            open_pct = espn_open if source == "2026 position" else 0.8 * open_pct + 0.2 * espn_open
            source = "espn" if source == "2026 position" else source + "+espn"
        return {
            "open_pct": _round(open_pct, 3),
            "sep": _round(sep, 2),
            "cushion": _round(cushion, 2) if cushion else None,
            "uncontested_pct": _round(ftn_open, 3) if ftn_open is not None else _round(open_pct, 3),
            "yac_oe": _round(yac, 2) if yac is not None else None,
            "league_sep": _round(league_sep, 2),
            "source": source,
        }

    def _skill(self, norm: str, pos: str, active: list) -> float:
        if len(active) < 2:
            form = 1.0
        else:
            recent = active[-4:]
            recent_rate = _yards(recent, pos)
            season_rate = _yards(active, pos)
            form = 1.0 if not season_rate else clamp(recent_rate / season_rate, 0.85, 1.15)
        league_rate = self._league_yards(pos)
        season_rate = _yards(active, pos)
        season_index = 1.0 if not league_rate or not season_rate else clamp(season_rate / league_rate, 0.85, 1.15)
        grade = self._skill_grade(norm, None)
        league_grade = self.league.get("qb") if pos == "QB" else 75
        madden_index = 1.0 if grade is None else clamp(grade / league_grade, 0.85, 1.15)
        return round(0.30 * form + 0.50 * season_index + 0.20 * madden_index, 3)

    def _league_yards(self, pos: str) -> float | None:
        rates = []
        for norm, rows in self.weeks.items():
            if self._pos(norm) != pos:
                continue
            active = [row for row in rows if _active(row, pos)]
            if len(active) >= 4:
                rates.append(_yards(active, pos))
        if not rates:
            return None
        return sum(rates) / len(rates)

    def _opp_mult(self, pos: str, opponent: str) -> float:
        kind = {"QB": "pass", "RB": "rush"}.get(pos, "target")
        league_yards = 0.0
        league_plays = 0
        opp_yards = 0.0
        opp_plays = 0
        for norm, rows in self.plays.items():
            if pos in {"WR", "TE", "RB"} and self._pos(norm) != pos and kind == "target":
                continue
            for row in rows:
                if row["kind"] != kind:
                    continue
                yards = row["yards"] or 0
                plays = row["plays"] or 0
                league_yards += yards
                league_plays += plays
                if row["defense"] == opponent:
                    opp_yards += yards
                    opp_plays += plays
        if league_plays < 20 or opp_plays < 8 or league_yards <= 0:
            return 1.0
        return round(clamp((opp_yards / opp_plays) / (league_yards / league_plays), 0.90, 1.10), 3)

    def _cmp_mult(self, opponent: str) -> float:
        league_c = league_t = opp_c = opp_t = 0.0
        for row in self.adv_def:
            targets = row.get("targets") or 0
            comps = row.get("completions") or 0
            league_c += comps
            league_t += targets
            if _canon(row.get("team") or "") == opponent:
                opp_c += comps
                opp_t += targets
        if league_t < 20 or opp_t < 8:
            return 1.0
        return round(clamp((opp_c / opp_t) / (league_c / league_t), 0.92, 1.08), 3)

    def _skill_grade(self, norm: str, team: str | None):
        for club, rows in self.madden.items():
            if team and club != team:
                continue
            for row in rows:
                if self._resolve(row["player_name"], club) != norm:
                    continue
                return row.get("skill_grade") or row.get("overall")
        return None

    def _espn_clubs(self, conn) -> None:
        """Playable ESPN club for a unique name. A traded lineman leaves the old unit."""
        self.espn_club = {}
        self.espn_inactive = set()
        if not _table(conn, "nfl_espn_roster"):
            return
        playable: dict[str, set[str]] = defaultdict(set)
        blocked: dict[str, set[str]] = defaultdict(set)
        for row in conn.execute("SELECT player_name, team, status FROM nfl_espn_roster"):
            norm = normalize_person(row["player_name"])
            club = _canon(row["team"] or "")
            if not norm or not club:
                continue
            if (row["status"] or "").lower() in PLAYABLE:
                playable[norm].add(club)
            else:
                blocked[norm].add(club)
        for norm, clubs in playable.items():
            if len(clubs) == 1:
                self.espn_club[norm] = next(iter(clubs))
        for norm, clubs in blocked.items():
            if norm in self.espn_club or len(clubs) != 1:
                continue
            self.espn_inactive.add((norm, next(iter(clubs))))

    def _trench(self, team: str, players: list, ol_chart: list) -> dict:
        status = {self._resolve(player["name"], team): player["status"] for player in players}
        rows = list(self.madden.get(team) or [])
        seen_names = {self._resolve(row["player_name"], team) for row in rows}
        for club, club_rows in self.madden.items():
            if club == team:
                continue
            for row in club_rows:
                norm = self._resolve(row["player_name"], club)
                if norm in seen_names:
                    continue
                if self.espn_club.get(norm) == team:
                    rows.append(row)
                    seen_names.add(norm)
        ol, dl, cb, lb = [], [], [], []
        listed = set()
        for row in rows:
            norm = self._resolve(row["player_name"], team)
            if norm in listed:
                continue
            listed.add(norm)
            state = status.get(norm, "active")
            live = self.espn_club.get(norm)
            if live is not None and live != team:
                state = "out"
            elif (norm, team) in self.espn_inactive:
                state = "out"
            group = row.get("group_name")
            if group == "ol" and row.get("pass_block") is not None:
                ol.append({"name": row["player_name"], "pos": row.get("position"), "pb": row.get("pass_block"), "rb": row.get("run_block"), "depth": row.get("depth_rank") or 50, "status": state, "overall": row.get("overall") or 0})
            elif group in {"edge", "interior"}:
                pr = _mean_present(row.get("power_moves"), row.get("finesse_moves"))
                run = _mean_present(row.get("block_shedding"), row.get("pursuit"))
                if pr is not None:
                    dl.append({"name": row["player_name"], "pos": row.get("position"), "group": group, "pr": pr, "run": run, "depth": row.get("depth_rank") or 50, "status": state, "overall": row.get("overall") or 0})
            elif group == "cb":
                cov = _mean_present(row.get("man_coverage"), row.get("zone_coverage"), row.get("press"))
                if cov is not None:
                    cb.append({"name": row["player_name"], "pos": row.get("position") or "CB", "group": "cb", "cov": cov, "depth": row.get("depth_rank") or 50, "status": state, "overall": row.get("overall") or 0})
            elif group in {"lb", "s"}:
                cov = _mean_present(row.get("zone_coverage"), row.get("man_coverage"), row.get("pursuit"))
                if cov is not None:
                    pos = row.get("position") or ("S" if group == "s" else "LB")
                    lb.append({"name": row["player_name"], "pos": pos, "group": group, "cov": cov, "depth": row.get("depth_rank") or 50, "status": state, "overall": row.get("overall") or 0})
        chart = {self._resolve(name, team): index for index, name in enumerate(ol_chart)}
        if chart:
            for item in ol:
                item["depth"] = chart.get(self._resolve(item["name"], team), 80)
            ol.sort(key=lambda item: item["depth"])
        else:
            ol.sort(key=lambda item: (-(item.get("overall") or 0), item["depth"]))
            for index, item in enumerate(ol):
                item["depth"] = index
        for group in (dl, cb, lb):
            group.sort(key=lambda item: (-(item.get("overall") or 0), item["depth"]))
            for index, item in enumerate(group):
                item["depth"] = index
        def top(group, key, count):
            live = [item for item in group if item["status"] != "out" and item.get(key) is not None][:count]
            if not live:
                return None
            return round(sum(item[key] for item in live) / len(live), 1)
        return {
            "ol": ol[:16], "dl": dl[:16], "cb": cb[:16], "lb": lb[:24],
            "ol_pb": top(ol, "pb", 5), "ol_rb": top(ol, "rb", 5),
            "dl_pr": top(dl, "pr", 4), "run_def": top(dl, "run", 4), "cov": top(cb, "cov", 3),
        }

    def _load_espn(self, conn) -> None:
        if not _table(conn, "nfl_espn_open"):
            return
        for row in conn.execute("SELECT * FROM nfl_espn_open"):
            norm = self._resolve(row["player_name"], row["team"])
            current = self.espn.get(norm)
            if current is None or (row["season"] or 0) >= (current.get("season") or 0):
                self.espn[norm] = dict(row)

    def _pos(self, norm: str) -> str:
        rows = self.weeks.get(norm) or []
        for row in reversed(rows):
            if row.get("position"):
                return row["position"]
        return ""

    def _remember(self, name: str, team: str | None) -> str:
        text = (name or "").replace(".", " ")
        norm = normalize_person(text)
        if not norm:
            return ""
        self.display.setdefault(norm, name)
        if team:
            self.teams_of[norm].add(team)
        parts = norm.split()
        if len(parts) >= 2:
            self.init_index[(parts[0][0], parts[-1])].append(norm)
        return norm

    def _resolve(self, name: str, team: str | None) -> str:
        text = (name or "").replace(".", " ")
        norm = normalize_person(text)
        parts = norm.split()
        abbreviated = len(parts) >= 2 and len(parts[0]) == 1
        if not abbreviated and (norm in self.display or norm in self.weeks):
            return norm
        if abbreviated:
            cands = list(dict.fromkeys(self.init_index.get((parts[0], parts[-1]), [])))
            full = [item for item in cands if len(item.split()[0]) > 1]
            pool = full or cands
            if team:
                same = [item for item in pool if team in self.teams_of.get(item, set())]
                if len(same) == 1:
                    return same[0]
            if len(pool) == 1:
                return pool[0]
        return norm


def _qb_rush_fields(pos: str, logs: list, season: int | None = None) -> dict:
    """A quarterback's 2026 rushing rate. Prior seasons only shrink a thin current sample."""
    if pos != "QB" or not logs:
        return {}
    if season is None:
        season = max(int(row.get("season") or 0) for row in logs)
    current = [row for row in logs if int(row.get("season") or 0) == season]
    prior = [row for row in logs if int(row.get("season") or 0) < season]

    def avg(rows):
        if not rows:
            return 0.0, 0.0
        carries = sum(row.get("carries") or 0 for row in rows) / len(rows)
        yards = sum(row.get("rush_yards") or 0 for row in rows) / len(rows)
        return carries, yards

    carries, yards = avg(current)
    # League-ish pocket prior. Do not let an old mobile year (or one spike) set the mean.
    league_c, league_y = 2.2, 9.0
    n = len(current)
    if n == 0:
        pc, py = avg(prior[-6:]) if prior else (league_c, league_y)
        carries = 0.30 * pc + 0.70 * league_c
        yards = 0.30 * py + 0.70 * league_y
    elif n < 4:
        w = n / (n + 4)
        carries = w * carries + (1 - w) * league_c
        yards = w * yards + (1 - w) * league_y
    carries = max(0.0, min(8.0, carries))
    yards = max(0.0, min(40.0, yards))
    ypc = yards / carries if carries >= 0.25 else 4.0
    ypc = max(1.5, min(6.2, ypc))
    return {"qb_rush_pg": round(carries, 2), "qb_rush_ypc": round(ypc, 2)}


def per_week(rows: list, key: str, snaps: list | None = None) -> float | None:
    """One value per week. Short snap games are converted to a full-game rate and down-weighted."""
    by_week: dict[int, float] = {}
    weights: dict[int, float] = {}
    typ = typical_snap(snaps)
    by_snap = snap_index(snaps)
    for row in rows:
        week = int(row.get("week") or 0)
        if week <= 0:
            continue
        raw = float(row.get(key) or 0)
        season = int(row.get("season") or 0)
        weight, value = game_weight(raw, by_snap.get((season, week)), typ)
        prev = by_week.get(week)
        if prev is None or value > prev:
            by_week[week] = value
            weights[week] = weight
    if not by_week:
        return None
    total_w = sum(weights.get(week, 1.0) for week in by_week)
    if total_w <= 0:
        return sum(by_week.values()) / len(by_week)
    return sum(by_week[week] * weights.get(week, 1.0) for week in by_week) / total_w


def qb_pass_rates(logs: list, team: str, *, ramp: float = RAMP_SHARE, snaps: list | None = None) -> dict:
    """Attempts, yards, and touchdowns per game for the quarterback who is on the field.

    Starter games (15+ attempts) are shrunk toward a prior-club or league mean
    with a weight of 80 attempts. A short current-club sample is no longer dropped,
    so a mid-season starter is not left with empty passing priors.
    """
    def started(rows: list) -> list:
        # Relief appearances (under 15 attempts) are not starter volume.
        return [row for row in rows if (row.get("pass_attempts") or 0) >= 15]

    here = started([row for row in logs if _canon(row.get("team") or "") == team])
    prior = started([row for row in logs if _canon(row.get("team") or "") != team])
    if not here and not prior:
        return {}

    def weekly(rows: list):
        if not rows:
            return None, None, None, None, 0.0
        _all, last3 = split_recent(rows)
        recent = len(_all) >= 4

        def rate(key):
            season = per_week(rows, key, snaps)
            return recent_blend(per_week(last3, key, snaps), season) if recent and season is not None else season

        attempts = rate("pass_attempts")
        completions = rate("completions")
        yards = rate("pass_yards")
        touchdowns = per_week(rows, "pass_tds", snaps)  # TDs are too lumpy for a 3-game blend (a 0-TD stretch is not a role change)
        n_att = sum(float(row.get("pass_attempts") or 0) for row in rows)
        # A week file that never copied passing_tds stores 0 on every start.
        if attempts and attempts >= 15 and (touchdowns or 0) < 0.15:
            touchdowns = None
        return attempts, completions, yards, touchdowns, n_att

    cur_att, cur_comp, cur_yds, cur_tds, cur_n = weekly(here)
    pri_att, pri_comp, pri_yds, pri_tds, pri_n = weekly(prior)

    league_att, league_cmp, league_ypa, league_tda = 32.0, 0.645, 7.0, 0.046
    shrink_k, min_cmp = 80.0, 0.55

    def blend(cur, n_cur, pri, n_pri, league):
        if cur is None and pri is None:
            return league, True
        if cur is None:
            weight = n_pri / (n_pri + shrink_k) if n_pri else 0.0
            return weight * pri + (1.0 - weight) * league, n_pri < shrink_k
        prior_val = pri if pri is not None else league
        weight = n_cur / (n_cur + shrink_k)
        return weight * cur + (1.0 - weight) * prior_val, n_cur < shrink_k

    def per_att(num, den):
        if num is None or not den or den <= 0:
            return None
        return float(num) / float(den)

    att, _thin_att = blend(cur_att, cur_n, pri_att, pri_n, league_att)
    att = min(42.0, max(24.0, float(att)))
    cmp_rt, thin_cmp = blend(per_att(cur_comp, cur_att), cur_n, per_att(pri_comp, pri_att), pri_n, league_cmp)
    if thin_cmp:
        cmp_rt = max(cmp_rt, min_cmp)
    cmp_rt = min(0.75, max(min_cmp if thin_cmp else 0.0, cmp_rt))
    ypa, _ = blend(per_att(cur_yds, cur_att), cur_n, per_att(pri_yds, pri_att), pri_n, league_ypa)
    ypa = min(8.5, max(6.0, float(ypa)))
    td_rt, thin_td = blend(per_att(cur_tds, cur_att), cur_n, per_att(pri_tds, pri_att), pri_n, league_tda)
    td_pg = att * float(td_rt)
    if td_pg < 0.15 or (thin_td and td_pg < 1.0):
        td_pg = min(2.2, max(1.0, att * league_tda))
    return {
        "att_pg": round(att, 2),
        "comp_pg": round(att * cmp_rt, 2),
        "pass_yds_pg": round(att * ypa, 2),
        "pass_td_pg": round(td_pg, 2),
    }


def usage_rate(logs: list, team: str, *, ramp: float = RAMP_SHARE, snaps: list | None = None) -> dict:
    """Current-club games when he has them. Otherwise a ramp of his own old rate."""
    here = [row for row in logs if _canon(row.get("team") or "") == team]
    prior = [row for row in logs if _canon(row.get("team") or "") != team]
    source = here if here else prior
    if not source:
        return {}
    scale = 1.0 if source is here else ramp
    def rate(key):
        season = per_week(source, key, snaps)
        if scale < 1 or season is None:
            return season
        _rows, last3 = split_recent(source)
        if len(_rows) < 4:
            return season
        return recent_blend(per_week(last3, key, snaps), season)

    targets = rate("targets")
    carries = rate("carries")
    yards = rate("rec_yards")
    found = {"ramp": scale < 1}
    if targets is not None:
        found["tgt_pg"] = round(targets * scale, 2)
    if yards is not None:
        found["rec_pg"] = round(yards * scale, 2)
    if carries is not None:
        found["rush_pg"] = round(carries * scale, 2)
    return found


def _spread(players: list[dict], positions: set[str], field: str, amount: float) -> None:
    if amount <= 0.2:
        return
    group = [player for player in players if player.get("pos") in positions and player.get("status") != "out"]
    if not group:
        return
    weights = [max(float(player.get(field) or player.get("target") or 0.05), 0.05) for player in group]
    total = sum(weights) or 1.0
    for player, weight in zip(group, weights):
        player[field] = round(float(player.get(field) or 0.0) + amount * weight / total, 2)


def game_log(rows: list, games: dict, pos: str) -> list[dict]:
    """Every game in rows, newest first, with its date and full stat line for the position."""
    out = []
    for row in rows:
        season, week = int(row["season"]), int(row["week"])
        meta = games.get((season, week, row.get("team"))) or {}
        item = {"date": meta.get("date"), "season": season, "week": week, "team": row.get("team"), "opp": meta.get("opp")}
        def num(*keys):
            for key in keys:
                if row.get(key) is None:
                    continue
                try:
                    return round(float(row.get(key) or 0), 1)
                except (TypeError, ValueError):
                    continue
            return 0.0
        if pos == "QB":
            item.update(
                comp=num("completions"),
                att=num("pass_attempts", "attempts"),
                yds=num("pass_yards", "passing_yards"),
                td=num("pass_tds", "passing_tds"),
                int=num("interceptions", "passing_interceptions"),
                sacks=num("sacks", "sacks_suffered"),
            )
            item["line"] = (
                f"{int(item['comp'])}/{int(item['att'])}, {int(item['yds'])} yds, "
                f"{int(item['td'])} TD, {int(item['int'])} INT, {int(item['sacks'])} sacks"
            )
        elif pos == "RB" and not row.get("targets") and row.get("carries"):
            item.update(att=num("carries"), yds=num("rush_yards"), td=num("rush_tds"))
            item["line"] = f"{int(item['att'])} car, {int(item['yds'])} yds, {int(item['td'])} TD"
        elif pos == "RB":
            item.update(att=num("carries"), rush_yds=num("rush_yards"), rush_td=num("rush_tds"),
                        tgt=num("targets"), rec=num("receptions"), rec_yds=num("rec_yards"), rec_td=num("rec_tds"))
            item["line"] = (f"{int(item['att'])} car, {int(item['rush_yds'])} rush yds, {int(item['rush_td'])} TD · "
                            f"{int(item['tgt'])} tgt, {int(item['rec'])} rec, {int(item['rec_yds'])} yds, {int(item['rec_td'])} TD")
        else:
            item.update(tgt=num("targets"), rec=num("receptions"), yds=num("rec_yards"), td=num("rec_tds"))
            item["line"] = f"{int(item['tgt'])} tgt, {int(item['rec'])} rec, {int(item['yds'])} yds, {int(item['td'])} TD"
        out.append(item)
    out.sort(key=lambda item: (item["season"], item["week"]), reverse=True)
    return out


def usage_splits(logs: list, games: dict, opponent: str, sunday: str, routes: dict | None = None, opened: dict | None = None) -> dict:
    """Rushing splits for the rush table and receiving splits for the receiving table."""

    def roof_of(row: dict) -> str:
        meta = games.get((int(row["season"]), int(row["week"]), row.get("team"))) or {}
        return (meta.get("roof") or "").lower()

    def opp_of(row: dict) -> str:
        meta = games.get((int(row["season"]), int(row["week"]), row.get("team"))) or {}
        return meta.get("opp") or ""

    def avg(values: list):
        return None if not values else round(sum(values) / len(values), 1)

    def bundle(kind: str) -> dict:
        versus = [row for row in logs if opp_of(row) == opponent]
        indoor, outdoor = [], []
        for row in logs:
            yards = row.get("rush_yards") if kind == "rush" else row.get("rec_yards")
            roof = roof_of(row)
            if not roof:
                continue
            if roof in INDOOR:
                indoor.append(yards or 0)
            else:
                outdoor.append(yards or 0)
        count = len(versus) or 1
        if kind == "rush":
            per = {
                "car": round(sum(row.get("carries") or 0 for row in versus) / count, 1),
                "rush_yds": round(sum(row.get("rush_yards") or 0 for row in versus) / count, 1),
                "td": round(sum(row.get("rush_tds") or 0 for row in versus) / count, 1),
            } if versus else {}
            line = (
                f"vs {opponent} ({len(versus)}g): {per['car']} car, {per['rush_yds']} rush yds, {per['td']} TD"
                if versus else f"No rush games vs {opponent}"
            )
        else:
            per = {
                "targets": round(sum(row.get("targets") or 0 for row in versus) / count, 1),
                "rec": round(sum(row.get("receptions") or 0 for row in versus) / count, 1),
                "rec_yds": round(sum(row.get("rec_yards") or 0 for row in versus) / count, 1),
                "td": round(sum(row.get("rec_tds") or 0 for row in versus) / count, 1),
            } if versus else {}
            line = (
                f"vs {opponent} ({len(versus)}g): {per['targets']} tgt, {per['rec']} rec, {per['rec_yds']} yds, {per['td']} TD"
                if versus else f"No receiving games vs {opponent}"
            )
        packed = {
            "vs_opp": {"games": len(versus), "line": line, "per_game": per,
                       "log": game_log(versus, games, "RB" if kind == "rush" else "WR")},
            "env": {"n_in": len(indoor), "n_out": len(outdoor), "in_yds": avg(indoor), "out_yds": avg(outdoor), "sunday": sunday},
        }
        if kind == "rec":
            packed["routes"] = routes or {}
            packed["open"] = opened or {}
        return packed

    return {"rushing": bundle("rush"), "receiving": bundle("rec")}


RECENT_W = 0.60  # weight on the last 3 games; the rest is the 2026 season
FAR_BELOW = 0.50  # last 3 under half the season rate: trust the last 3 almost entirely


def recent_weight(l3: float | None, season: float | None) -> float:
    if l3 is None or not season or season <= 0:
        return 1.0 if l3 is not None else 0.0
    return 0.85 if l3 < FAR_BELOW * season else RECENT_W


def recent_blend(l3: float | None, season: float | None) -> float | None:
    """Current-role rate: last 3 games weighted most, then the season. A role collapse (last 3 far below season) is trusted."""
    if l3 is None:
        return season
    if season is None:
        return l3
    w = recent_weight(l3, season)
    return w * l3 + (1.0 - w) * season


def split_recent(rows: list, n: int = 3) -> tuple[list, list]:
    """(season rows, last-n rows) one row per week, oldest first."""
    by_week: dict[int, dict] = {}
    for row in rows:
        wk = int(row.get("week") or 0)
        if wk > 0:
            by_week[wk] = row
    ordered = [by_week[w] for w in sorted(by_week)]
    return ordered, ordered[-n:]


def blended_route_tprr(cur_rows: list, snaps_cur: list, ratio: float, team_drops: float | None) -> dict | None:
    """Route share and targets per route from this season's games on this club, last 3 weighted most.

    cur_rows: this season's active game rows (targets, rec_yards, week). snaps_cur: this season's offense_pct rows.
    Returns None when there are fewer than 4 current-season games (callers fall back to the older path).
    """
    rows, l3_rows = split_recent(cur_rows)
    if len(rows) < 4 or not snaps_cur or not ratio:
        return None
    pcts = {int(r["week"]): float(r["offense_pct"]) for r in snaps_cur if r.get("offense_pct")}
    if not pcts:
        return None
    szn_snap = sum(pcts.values()) / len(pcts)
    l3_weeks = [int(r["week"]) for r in l3_rows]
    l3_snaps = [pcts[w] for w in l3_weeks if w in pcts]
    l3_snap = sum(l3_snaps) / len(l3_snaps) if l3_snaps else szn_snap
    w_snap = recent_weight(l3_snap, szn_snap)
    snap_eff = w_snap * l3_snap + (1.0 - w_snap) * szn_snap
    route_pct = clamp(snap_eff * ratio, 0.02, 0.96)
    out = {"route_pct": route_pct, "snap_l3": l3_snap, "snap_szn": szn_snap}
    if team_drops:
        szn_routes = clamp(szn_snap * ratio, 0.02, 0.96) * team_drops * len(rows)
        l3_routes = clamp(l3_snap * ratio, 0.02, 0.96) * team_drops * len(l3_rows)
        szn_t = sum(float(r.get("targets") or 0) for r in rows) / szn_routes if szn_routes else None
        l3_t = sum(float(r.get("targets") or 0) for r in l3_rows) / l3_routes if l3_routes else None
        out["tprr"] = recent_blend(l3_t, szn_t)
        out["tprr_l3"], out["tprr_szn"] = l3_t, szn_t
        out["routes_pg"] = route_pct * team_drops
    return out


def _table(conn, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _active(row: dict, pos: str) -> bool:
    if pos == "QB":
        return (row.get("pass_attempts") or 0) >= 5
    return (row.get("targets") or 0) + (row.get("carries") or 0) + (row.get("receptions") or 0) > 0


def _yards(rows: list, pos: str) -> float:
    if not rows:
        return 0.0
    if pos == "QB":
        return sum(row.get("pass_yards") or 0 for row in rows) / len(rows)
    if pos == "RB":
        return sum((row.get("rush_yards") or 0) + (row.get("rec_yards") or 0) for row in rows) / len(rows)
    return sum(row.get("rec_yards") or 0 for row in rows) / len(rows)


def _per_game(rows: list, pos: str) -> dict:
    count = len(rows) or 1
    def avg(key):
        return round(sum(row.get(key) or 0 for row in rows) / count, 1)
    if pos == "QB":
        return {"pass_yds": avg("pass_yards"), "pass_td": avg("pass_tds")}
    if pos == "RB":
        return {"car": avg("carries"), "rush_yds": avg("rush_yards"), "td": round(avg("rush_tds") + avg("rec_tds"), 1)}
    return {"targets": avg("targets"), "rec": avg("receptions"), "rec_yds": avg("rec_yards"), "td": avg("rec_tds")}


def _vs_line(opponent: str, games: int, pos: str, per: dict) -> str:
    if pos == "QB":
        body = f"{per['pass_yds']} pass yds, {per['pass_td']} TD"
    elif pos == "RB":
        body = f"{per['car']} car, {per['rush_yds']} rush yds, {per['td']} TD"
    else:
        body = f"{per['targets']} tgt, {per['rec']} rec, {per['rec_yds']} yds, {per['td']} TD"
    return f"vs {opponent} ({games}g): {body}"


def _rz_rate(rows: list, key: str, volume: str) -> float:
    top = sum(row.get(key) or 0 for row in rows)
    bottom = sum(row.get(volume) or 0 for row in rows)
    if bottom < 8 or top <= 0:
        return 0.0
    return round(top / bottom, 3)


def _rate(rows: list, num: str, den: str, minimum: float, fallback: float) -> float:
    top = sum(row.get(num) or 0 for row in rows)
    bottom = sum(row.get(den) or 0 for row in rows)
    if bottom < minimum:
        return fallback
    return round(top / bottom, 2)


def _ratio(rows: list) -> float | None:
    plays = sum(row.get("plays") or 0 for row in rows)
    if plays < 8:
        return None
    return sum(row.get("successes") or 0 for row in rows) / plays


def _shrink(sample: int, raw: float, prior: int, low: float, high: float) -> float:
    if sample <= 0 or raw <= 0:
        return 1.0
    weight = sample / (sample + prior)
    return clamp(1.0 + weight * (raw - 1.0), low, high)


def _mean_present(*values):
    found = [float(value) for value in values if value is not None]
    if not found:
        return None
    return sum(found) / len(found)


def _round(value, digits: int = 1):
    if value is None:
        return None
    return round(float(value), digits)
