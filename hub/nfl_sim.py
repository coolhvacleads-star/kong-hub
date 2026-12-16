[... earlier output omitted: 600 lines, 28993 characters dropped from the start ...]
          FROM nfl_player_weeks
         WHERE season=? AND week<?
         GROUP BY team, week
        """,
        (season, week),
    ).fetchall()
    games = conn.execute(
        """
        SELECT week, away_team, home_team FROM nfl_game_context
         WHERE season=? AND week<? AND source='nflverse'
        """,
        (season, week),
    ).fetchall()
    offense = {(row["team"], row["week"]): row for row in rows}
    bucket = {"pass": {}, "rush": {}, "rec": {}}
    for game in games:
        away_off = offense.get((game["away_team"], game["week"]))
        home_off = offense.get((game["home_team"], game["week"]))
        if away_off is not None:
            bucket["pass"].setdefault(game["home_team"], []).append(away_off["pass_yards"] or 0)
            bucket["rush"].setdefault(game["home_team"], []).append(away_off["rush_yards"] or 0)
            bucket["rec"].setdefault(game["home_team"], []).append(away_off["rec_yards"] or 0)
        if home_off is not None:
            bucket["pass"].setdefault(game["away_team"], []).append(home_off["pass_yards"] or 0)
            bucket["rush"].setdefault(game["away_team"], []).append(home_off["rush_yards"] or 0)
            bucket["rec"].setdefault(game["away_team"], []).append(home_off["rec_yards"] or 0)
    league = {kind: (sum(sum(values) for values in groups.values()) / max(sum(len(values) for values in groups.values()), 1)) for kind, groups in bucket.items()}
    factors = {}
    teams = set(bucket["pass"]) | set(bucket["rush"]) | set(bucket["rec"])
    for team in teams:
        factors[team] = {}
        for kind, groups in bucket.items():
            values = groups.get(team) or []
            if not values or not league[kind]:
                continue
            mean = sum(values) / len(values)
            factors[team][kind] = clamp(mean / league[kind], 0.90, 1.10)
    return factors


def _blocked(conn, season: int, week: int) -> set[str]:
    rows = []
    for row in conn.execute(
        """
        SELECT player_name, status, week, report_date, fetched_at
          FROM nfl_availability
         WHERE season=? AND (week IS NULL OR week<=?)
        """,
        (season, week),
    ):
        rows.append(dict(row))
    for row in conn.execute(
        """
        SELECT player_name, game_status, practice, source, fetched_at
          FROM injury_reports WHERE sport='nfl'
        """
    ):
        rows.append({
            "player_name": row["player_name"],
            "status": row["game_status"],
            "practice": row["practice"],
            "fetched_at": row["fetched_at"],
            "week": week,
        })
    blocked = availability_keys(rows)
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='nfl_espn_roster'").fetchone():
        for row in conn.execute("SELECT player_name, status FROM nfl_espn_roster"):
            status = (row["status"] or "").lower()
            if status in {"injured reserve", "ir", "practice-squad", "practice squad", "suspended"}:
                blocked.add(name_key(row["player_name"]))
                blocked.add(snap_name_key(row["player_name"]))
                continue
            if status not in {"active", "day-to-day"}:
                continue
            blocked.discard(name_key(row["player_name"]))
            blocked.discard(snap_name_key(row["player_name"]))
    return blocked


def _rostered_players(conn, season: int, week: int, team: str) -> list[dict]:
    from hub.nfl_roster import apply_moves, changes_for, history_for, keep_current_club
    players = _prior_players(conn, season, week, team)
    changes = changes_for(conn, season, week)
    if changes:
        arrivals = [row for row in changes if row.get("new_team") == team and row.get("old_team") != team]
        players = apply_moves(players, team, changes, history_for(conn, season, week, arrivals))
    return keep_current_club(conn, team, players)


def _roster(conn) -> dict[str, str]:
    found = {}
    for row in conn.execute("SELECT name, team FROM players WHERE sport='nfl' AND team IS NOT NULL"):
        found[name_key(row["name"])] = _canon(row["team"])
        found[snap_name_key(row["name"])] = _canon(row["team"])
    for row in conn.execute(
        """
        SELECT player_name, team FROM nfl_player_weeks
         WHERE season=(SELECT MAX(season) FROM nfl_player_weeks)
        """
    ):
        found.setdefault(name_key(row["player_name"]), row["team"])
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='nfl_espn_roster'").fetchone():
        from collections import defaultdict
        hits = defaultdict(set)
        for row in conn.execute("SELECT player_name, team, status FROM nfl_espn_roster"):
            if (row["status"] or "").lower() not in {"active", "day-to-day"}:
                continue
            club = _canon(row["team"] or "")
            if not club:
                continue
            for key in (name_key(row["player_name"]), snap_name_key(row["player_name"])):
                hits[key].add(club)
        for key, clubs in hits.items():
            if len(clubs) == 1:
                found[key] = next(iter(clubs))
            elif len(clubs) > 1:
                found[key] = set(clubs)
    return found


def _store_market(conn, slate_id: int, game, label: str, result: dict, n_sims: int) -> int:
    margin = result["home_margin"]
    total = result["total"]
    specs = [
        ("spread", game["home_team"], "home_margin", margin, game["spread_line"]),
        ("total", None, "total", total, game["total_line"]),
        ("team_total", game["home_team"], "team_total", result["scores"][:, 1], None),
        ("team_total", game["away_team"], "team_total", result["scores"][:, 0], None),
    ]
    count = 0
    for market, team, stat, values, line in specs:
        if market == "spread" and line is not None:
            p_over = float((values - float(line) > 0).mean())
            side = "home"
            note = "home cover probability; a positive nflverse spread_line means the home team is favored"
        else:
            p_over = None if line is None else float((values > float(line)).mean())
            side = "over" if market in {"total", "team_total"} else "home"
            note = "drive sim"
        _insert_row(conn, slate_id, game, label, {
            "market": market,
            "team": team,
            "player_name": None,
            "position": None,
            "stat": stat,
            "line": line,
            "side": side,
            "sim_mean": float(values.mean()),
            "p_over": p_over,
            "p_event": p_over,
            "fair_american": None if p_over is None else fair_american(p_over),
            "p10": float(np.quantile(values, 0.10)),
            "p50": float(np.quantile(values, 0.50)),
            "p90": float(np.quantile(values, 0.90)),
            "active": "ok",
            "drivers": note,
        }, n_sims)
        count += 1
    return count


def _same_qb(left: str, right: str) -> bool:
    from hub.nfl_roster import normalize_person
    return normalize_person(left) == normalize_person(right)


def _emit(player, stat, values, books, keep, *, capture: bool = False, anytime: bool = False) -> dict:
    row = _finish(player, stat, values, books, anytime=anytime)
    if capture or (keep and keep.get(name_key(player["player_name"])) == stat):
        row["values"] = values
    return row


def _finish(player: dict, stat: str, values: np.ndarray, books: dict | None, *, anytime: bool = False) -> dict:
    row = _prop(player, stat, values)
    if anytime:
        probability = float((values >= 1).mean())
        row["p_event"] = probability
        row["fair_american"] = fair_american(probability)
        row["sim_mean"] = float(values.mean())
    offer = None if not books else books.get((name_key(player["player_name"]), stat))
    if offer is None or offer.get("line") is None:
        return row
    scored = score_line(
        values, float(offer["line"]), stat=stat, games=int(player.get("games") or 0),
        over_price=offer.get("over_price"), under_price=offer.get("under_price"),
    )
    row["line"] = float(offer["line"])
    row["p_over"] = scored["hit_over"]
    row["p_event"] = scored["hit_over"] if not anytime else row["p_event"]
    row["fair_american"] = scored["fair_over"] if not anytime else row["fair_american"]
    row["side"] = scored.get("best_side")
    notes = [row.get("drivers") or "", f"{offer['book']} {offer['line']}"]
    if offer.get("over_price") is not None:
        notes.append(f"over {int(offer['over_price'])}")
    if offer.get("under_price") is not None:
        notes.append(f"under {int(offer['under_price'])}")
    if scored.get("conflict_note"):
        notes.append(scored["conflict_note"])
    if scored.get("best_ev") is not None:
        notes.append(f"EV {scored['best_ev']:+.3f}")
    row["drivers"] = "; ".join(part for part in notes if part)
    return row


def _books(conn, label: str) -> dict:
    """Latest two-way DK/FD line for this game, keyed by name and stat. Unpriced rows stay out."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='prop_lines'").fetchone() is None:
        return {}
    compact = label.replace(" ", "")
    rows = conn.execute(
        """
        SELECT player_name, stat, book, line, over_price, under_price, captured_at
          FROM prop_lines
         WHERE sport='nfl' AND REPLACE(IFNULL(game_label, ''), ' ', '')=?
           AND over_price IS NOT NULL AND under_price IS NOT NULL
         ORDER BY captured_at DESC
        """,
        (compact,),
    ).fetchall()
    found = {}
    for row in rows:
        key = (name_key(row["player_name"] or ""), row["stat"])
        found.setdefault(key, {
            "book": row["book"],
            "line": row["line"],
            "over_price": row["over_price"],
            "under_price": row["under_price"],
        })
    return found


def _apply_madden(conn, season: int, week: int, away: str, home: str, away_side: dict, away_list: list, home_side: dict, home_list: list) -> None:
    """Shift EPA and receiving efficiency only when a stored Madden row exists for this season."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='line_matchups'").fetchone() is None:
        return
    edges = {}
    for row in conn.execute(
        """
        SELECT week, side, blended_pass FROM line_matchups
         WHERE season=? AND week<=? AND away_team=? AND home_team=? AND blended_pass IS NOT NULL
         ORDER BY week DESC
        """,
        (season, week, away, home),
    ):
        edges.setdefault(row["side"], (row["week"], row["blended_pass"]))
    if not edges:
        file_week = _madden_edge(conn, away, home)
        edges = file_week
    for side, team in (("away", away_side), ("home", home_side)):
        if side not in edges:
            continue
        madden_week, edge = edges[side]
        if edge is None:
            continue
        team["off_epa"] = float(team.get("off_epa") or 0.0) + clamp(float(edge) / 250.0, -0.04, 0.04)
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='line_player_grades'").fetchone() is None:
        return
    gaps = {}
    for row in conn.execute(
        """
        SELECT team, player_name, matchup_score, week FROM line_player_grades
         WHERE season=? AND week<=? AND team IN (?, ?) AND matchup_score IS NOT NULL
         ORDER BY week DESC
        """,
        (season, week, away, home),
    ):
        gaps.setdefault((row["team"], name_key(row["player_name"])), (row["week"], row["matchup_score"]))
    for player in away_list + home_list:
        found = gaps.get((player["team"], name_key(player["player_name"])))
        if found is None:
            continue
        madden_week, score = found
        factor = 1.0 + clamp(float(score) / 100.0, -0.15, 0.15)
        if player["position"] == "QB":
            player["ypa"] = float(player["ypa"]) * factor
        else:
            player["ypt"] = float(player["ypt"]) * factor
        player["drivers"] = (player.get("drivers") or "") + f"; Madden matchup {float(score):+.1f} from week {int(madden_week)}"


def _madden_edge(conn, away: str, home: str) -> dict:
    """Mean pass-block minus the other team's edge rush when the blended row is empty."""
    found = {}
    for side, offense, defense in (("away", away, home), ("home", home, away)):
        ol = conn.execute(
            """
            SELECT AVG(pass_block), MAX(week) FROM line_player_grades
             WHERE team=? AND group_name='ol' AND pass_block IS NOT NULL
            """,
            (offense,),
        ).fetchone()
        rush = conn.execute(
            """
            SELECT AVG((IFNULL(power_moves,0) + IFNULL(finesse_moves,0)) / 2.0)
              FROM line_player_grades
             WHERE team=? AND group_name='edge' AND (power_moves IS NOT NULL OR finesse_moves IS NOT NULL)
            """,
            (defense,),
        ).fetchone()
        if ol is None or ol[0] is None or rush is None or rush[0] is None:
            continue
        found[side] = (ol[1] or 0, float(ol[0]) - float(rush[0]))
    return found


def _insert_row(conn, slate_id: int, game, label: str, row: dict, n_sims: int) -> None:
    conn.execute(
        """
        INSERT INTO nfl_slate_rows (
          slate_id, season, week, game_key, game_label, kickoff, market, team, player_name,
          position, stat, line, side, sim_mean, p_over, p_event, fair_american, p10, p50, p90,
          n_sims, active_check, drivers
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            slate_id, game["season"], game["week"], game["game_key"], label, game["gameday"],
            row["market"], row.get("team"), row.get("player_name"), row.get("position"), row["stat"],
            row.get("line"), row.get("side"), row.get("sim_mean"), row.get("p_over"), row.get("p_event"),
            row.get("fair_american"), row.get("p10"), row.get("p50"), row.get("p90"), n_sims,
            row.get("active"), row.get("drivers"),
        ),
    )


def _depth(player: dict) -> int:
    value = player.get("depth")
    return 9 if value is None else int(value)


BELLCOW = {"jahmyr gibbs", "saquon barkley", "bijan robinson", "christian mccaffrey"}
MARKET_PULL = 0.58


def carry_cap(player: dict) -> float:
    """68% of the rush share, or 74% for a posted bellcow."""
    from hub.nfl_roster import normalize_person
    if normalize_person(player.get("name") or "") in BELLCOW:
        return 0.74
    rush = player.get("bookRush")
    if rush is not None and float(rush) >= 85:
        return 0.70
    return 0.68



def skill_rush_rate(player: dict) -> float:
    """Jet-sweep / end-around rate from 2026 usage only. Most WRs stay near 0-0.3."""
    if not player or player.get("status") == "out":
        return 0.0
    season = max(0.0, float(player.get("rush_pg") or 0.0))
    logs = player.get("role_log") or []
    recent = None
    if logs:
        recent = sum(float(game.get("carries") or 0.0) for game in logs) / len(logs)
    actual = season if recent is None else 0.5 * season + 0.5 * recent
    if actual < 0.08:
        return 0.0
    return min(actual, 1.5)


def park_skill_carries(players: list[dict]) -> None:
    """WR/TE keep their own 2026 rush rate. They do not take a share of RB carries."""
    backs = [player for player in players if player.get("pos") == "RB" and player.get("status") != "out"]
    freed = 0.0
    for player in players:
        if player.get("pos") not in {"WR", "TE"}:
            continue
        if player.get("status") == "out":
            player["_gadget"] = 0.0
            player["_carry"] = 0.0
            continue
        player["_gadget"] = skill_rush_rate(player)
        freed += float(player.get("_carry") or 0.0)
        player["_carry"] = 0.0
    if freed <= 0 or not backs:
        return
    total = sum(float(player.get("_carry") or 0.0) for player in backs)
    if total <= 0:
        share = freed / len(backs)
        for player in backs:
            player["_carry"] = float(player.get("_carry") or 0.0) + share
        return
    for player in backs:
        player["_carry"] = float(player.get("_carry") or 0.0) + freed * float(player.get("_carry") or 0.0) / total


def cap_rush_share(players: list[dict]) -> None:
    """Lead-back cap. The carries above it move to the other active backs, not to receivers."""
    park_skill_carries(players)
    backs = [player for player in players if player.get("pos") == "RB" and player.get("status") != "out"]
    if not backs:
        return
    rushers = backs + [player for player in players if player.get("pos") == "QB" and player.get("status") != "out"]
    total = sum(float(player.get("_carry") or 0) for player in rushers)
    if total <= 0:
        return
    lead = max(backs, key=lambda player: float(player.get("_carry") or 0))
    cap = carry_cap(lead)
    if lead["_carry"] / total <= cap:
        return
    removed = float(lead["_carry"]) - cap * total
    lead["_carry"] = cap * total
    others = [player for player in backs if player is not lead]
    if not others:
        lead["_carry"] += removed
        return
    raw = [max(float(player.get("_carry") or 0.0), 0.05) for player in others]
    scale = removed / sum(raw)
    for player, weight in zip(others, raw):
        share = weight * scale
        cap = depth_carry_cap(player)
        room = share if cap is None else max(0.0, cap - float(player.get("_carry") or 0.0))
        player["_carry"] = float(player.get("_carry") or 0.0) + min(share, room)


def restore_depth_chart(players: list[dict]) -> None:
    """Posted DK/FD order leads when two teammates are priced. Depth chart is the fallback."""
    for pos, key, market in (("RB", "_carry", "bookRush"), ("WR", "_weight", "bookRec"), ("TE", "_weight", "bookRec")):
        group = [player for player in players if player.get("pos") == pos and player.get("status") != "out"]
        priced = [player for player in group if player.get(market) is not None]
        if len(priced) >= 2:
            starter = max(priced, key=lambda player: float(player[market]))
        else:
            starter = next((player for player in group if _depth(player) == 0), None)
        if starter is None:
            continue
        for other in group:
            if other is starter:
                continue
            if float(other.get(key) or 0) > float(starter.get(key) or 0):
                starter[key], other[key] = other[key], starter[key]


def _num(value, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _recent_rate(player: dict) -> float:
    if player.get("rush_recent") is not None:
        return max(0.0, float(player["rush_recent"]))
    return max(0.0, float(player.get("rush_pg") or 0.0))


def _near_line(value: float, line) -> float:
    """Keep a blended projection close enough to the posted line that a draw is not a 90% hit."""
    if line in (None, ""):
        return value
    posted = float(line)
    if posted <= 0:
        return value
    return min(max(value, posted * 0.94), posted * 1.06)


def _return_ramp(player: dict) -> float:
    try:
        return max(0.45, min(1.0, float(player.get("return_ramp") or 1.0)))
    except (TypeError, ValueError):
        return 1.0


def assign_rb_carries(players: list[dict], rush_target: float, team_rush_ypg: float | None = None, run_gap: float = 0.0) -> None:
    """Each back's yards are his own carries times yards per carry, blended with his line.

    After that baseline, leftover team rush attempts (rush_target minus QB rushes)
    are given to the remaining backs, mostly the active lead, so a starter being
    out does not shrink the team to 10 carries. The sum of rush yards still cannot
    exceed the team's 2026 average, adjusted a little for the line edge.
    """
    backs = [player for player in players if player.get("pos") == "RB" and player.get("status") != "out"]
    backs.sort(key=lambda player: (_depth(player), -_recent_rate(player)))
    plans: list[tuple[dict, float, float]] = []
    for index, player in enumerate(backs):
        recent = _recent_rate(player) * _return_ramp(player)
        ypc = float(player.get("_ypc") or player.get("ypc") or 4.4) or 4.4
        ypc = max(3.4, min(5.3, ypc))
        # Opponent already sits in prepare-side runEff. Do not bake DvP into yards
        # then rebake YPC from yards/carries — that stacked rate runs 10-15% hot.
        season_yards = recent * ypc
        line = player.get("bookRush")
        higher = None
        if line not in (None, ""):
            for other in backs:
                other_line = other.get("bookRush")
                if other is not player and other_line not in (None, "") and float(other_line) >= float(line) * 1.5:
                    higher = float(other_line)
                    break
        if higher is not None:
            season_yards = min(season_yards, float(line) * 1.35)
            recent = min(recent, season_yards / ypc)
        if index < 2 and line not in (None, "") and ypc > 0:
            yards = _near_line(0.45 * season_yards + 0.55 * float(line), line)
            carries = yards / ypc
        else:
            yards = season_yards
            carries = recent
        if index >= 2:
            own = _recent_rate(player)
            carries = min(carries, own)
            yards = min(yards, own * ypc)
        cap = depth_carry_cap(player)
        if cap is not None:
            carries = min(carries, cap)
            yards = min(yards, carries * ypc)
        plans.append((player, max(0.0, carries), max(0.0, yards)))
    priced = [index for index, player in enumerate(backs) if index < 2 and player.get("bookRush") not in (None, "")]
    if len(priced) >= 2:
        left_i, right_i = priced[0], priced[1]
        left = float(backs[left_i]["bookRush"])
        right = float(backs[right_i]["bookRush"])
        if min(left, right) > 0 and max(left, right) / min(left, right) <= 1.20:
            pair = plans[left_i][2] + plans[right_i][2]
            line_share = left / (left + right)
            form_share = (plans[left_i][2] / pair) if pair else line_share
            mixed = 0.5 * form_share + 0.5 * line_share
            for index, share in ((left_i, mixed), (right_i, 1.0 - mixed)):
                player, carries, yards = plans[index]
                new_yards = pair * share
                ratio = (new_yards / yards) if yards else 1.0
                plans[index] = (player, carries * ratio, new_yards)
    if team_rush_ypg:
        cap = float(team_rush_ypg) * max(0.92, min(1.08, 1.0 + float(run_gap) * 0.004))
        total = sum(yards for _player, _carries, yards in plans)
        if total > cap > 0:
            scale = cap / total
            plans = [(player, carries * scale, yards * scale) for player, carries, yards in plans]
    for index, (player, carries, yards) in enumerate(plans):
        if index < 2 and player.get("bookRush") not in (None, ""):
            yards = _near_line(yards, player.get("bookRush"))
            ypc = max(3.4, min(5.3, float(player.get("_ypc") or 4.4)))
            carries = yards / ypc if ypc else carries
            plans[index] = (player, carries, yards)
    for player, carries, yards in plans:
        player["_carry"] = 0.0
        if carries < 0.15:
            player["_gadget"] = 0.0
            continue
        player["_gadget"] = min(carries, 22.0)
        # Keep the shrunk prior YPC. Never rebake from yards that had other multipliers.
        if not player.get("_ypc"):
            player["_ypc"] = max(3.55, min(5.05, yards / carries))
    fill_rush_target(backs, players, rush_target)


def _qb_rush_estimate(players: list[dict]) -> float:
    n = 0.0
    for player in players or []:
        if player.get("pos") != "QB" or player.get("status") == "out":
            continue
        if player.get("_qbStarter") is False:
            continue
        if player.get("_qbStarter") or player.get("qb_rush_pg") is not None:
            n = max(n, _num(player.get("qb_rush_pg")))
    return n


def fill_rush_target(backs: list[dict], players: list[dict], rush_target: float) -> None:
    """Give vacated / missing backfield volume to the remaining active backs."""
    if not backs or not rush_target:
        return
    need = max(0.0, float(rush_target) - _qb_rush_estimate(players))
    total = sum(_num(p.get("_gadget")) for p in backs)
    deficit = need - total
    if deficit <= 0.75:
        return
    from hub.role_cap import vacated_kind
    team = total + _qb_rush_estimate(players)
    if not vacated_kind(players, "carries") and team >= 20 and deficit < 6:
        return

    def cap_for(index: int) -> float:
        if index == 0:
            return 22.0
        if index == 1:
            return 12.0
        return 6.0

    left = deficit
    lead_add = min(left * 0.8, max(0.0, cap_for(0) - _num(backs[0].get("_gadget"))))
    backs[0]["_gadget"] = _num(backs[0].get("_gadget")) + lead_add
    left -= lead_add
    for _pass in range(2):
        if left <= 0.05:
            break
        for i, player in enumerate(backs):
            if left <= 0.05:
                break
            room = max(0.0, cap_for(i) - _num(player.get("_gadget")))
            if room <= 0:
                continue
            take = min(room, left if _pass or i == 0 else left / max(1, len(backs) - i))
            player["_gadget"] = _num(player.get("_gadget")) + take
            left -= take


def _roster_tgt_rate(row: dict) -> float:
    unit = (row or {}).get("unit") or {}
    games = max(0.0, _num(unit.get("g")))
    tgts = max(0.0, _num(unit.get("tgt_n")))
    return tgts / games if games > 0 and tgts > 0 else 0.0



def ensure_usage_keys(player: dict | None) -> None:
    """Every live player must have carry and target-share keys. Missing is 0."""
    if not player:
        return
    if player.get("_carry") is None:
        player["_carry"] = 0.0
    if player.get("_weight") is None:
        player["_weight"] = 0.0
    if player.get("_gadget") is None:
        player["_gadget"] = 0.0


def ensure_live_usage(players: list[dict] | None) -> None:
    for player in players or []:
        ensure_usage_keys(player)


KEPT_EXTRA_MIN_SHARE = 0.03  # floor when a kept WR has no usage history at all (~1 target a game)


def restore_kept_extra_share(live: list[dict]) -> None:
    """A WR kept past the 4-WR cut (kept_extra) gets his own target share from recent games, season rate, or routes.

    Monday 12/14: the rotation cut and the role cap left Roman Wilson at 0.84 targets and Travis Hunter at 0,
    so Hurleman and Meyers kept the targets those two should have taken.
    """
    for player in live or []:
        if not player.get("kept_extra") or player.get("pos") != "WR" or player.get("status") == "out":
            continue
        recent = _num(player.get("role_targets")) if int(player.get("role_n") or 0) >= 2 else 0.0
        season = _num(player.get("tgt_pg"))
        if recent > 0 and season > 0:
            rate = 0.6 * recent + 0.4 * season
        else:
            rate = recent or season
        if rate <= 0:
            rate = _num(player.get("route_pct")) * _num(player.get("tprr")) * 32.0
        share = max(KEPT_EXTRA_MIN_SHARE, rate / 32.0)
        player["target"] = share
        player["route_pct"] = 0.0
        player["tprr"] = 0.0
        player["_weight"] = max(_num(player.get("_weight")), share * 32.0)
        player["kept_share"] = round(share, 4)


def adopt_roster_catchers(side: dict | None, live: list[dict]) -> None:
    if not side:
        return
    players = side.get("players") or []
    have = {name_key(p.get("name") or "") for p in players}
    for row in side.get("roster") or []:
        if not row or row.get("status") == "out":
            continue
        if row.get("pos") not in {"WR", "TE", "RB"}:
            continue
        key = name_key(row.get("name") or "")
        if not key or key in have:
            continue
        rate = _roster_tgt_rate(row)
        games = _num((row.get("unit") or {}).get("g"))
        tgts = _num((row.get("unit") or {}).get("tgt_n"))
        if games < 4 and tgts < 20:
            continue
        if rate < 1.5:
            continue
        share = min(0.08, rate / 32.0)
        player = {
            "name": row.get("name"),
            "pos": row.get("pos"),
            "status": row.get("status") or "active",
            "depth": 4,
            "target": share,
            "tgt_pg": rate or None,
            "catch": 0.62,
            "_ypr": 10.0,
            "_ypc": 4.3,
            "_open": 1.0,
            "_weight": 0.0,
            "_carry": 0.0,
            "_gadget": 0.0,
            "from_roster": True,
        }
        ensure_usage_keys(player)
        players.append(player)
        live.append(player)
        have.add(key)


def catcher_share(player: dict) -> float:
    share = max(0.0, _num(player.get("target")))
    route = _num(player.get("route_pct")) * _num(player.get("tprr"))
    if route > share:
        share = route
    if share < 0.01 and _num(player.get("tgt_pg")) > 0:
        share = max(share, _num(player.get("tgt_pg")) / 32.0)
    if share < 0.005 and _num(player.get("_weight")) > 0:
        share = max(share, _num(player.get("_weight")) / 32.0)
    from hub.v88 import V88
    pos = player.get("pos")
    if pos == "TE":
        share *= float(V88["te_target"])
    elif pos == "RB":
        share *= float(V88["rb_target"])
    return share


def target_attempt_budget(qb: dict | None, pass_plays: float, throwaway) -> float:
    att = _num(qb.get("_cal_att")) if qb and qb.get("_cal_att") is not None else _num(pass_plays)
    if att <= 0:
        return 0.0
    raw = 0.06 if throwaway is None else float(throwaway)
    if 0 < raw < 0.12:
        keep = max(0.93, min(0.95, 1.0 - raw))
    else:
        keep = 0.94
    return att * keep


def anchor_team_targets(players: list[dict], live: list[dict], side: dict | None, qb: dict | None, pass_plays: float, throwaway) -> None:
    """Set team targets to ~0.93–0.95 of the QB's projected attempts and split by share."""
    adopt_roster_catchers(side, live)
    restore_kept_extra_share(live)
    ensure_live_usage(live)
    skill = [
        p for p in (live or [])
        if p.get("pos") in {"RB", "WR", "TE"} and p.get("status") != "out"
    ]
    if not skill:
        return
    budget = target_attempt_budget(qb, pass_plays, throwaway)
    if budget <= 0:
        return
    weights = [catcher_share(p) for p in skill]
    total = sum(weights)
    if total <= 0:
        weights = [1.0 if p.get("pos") == "WR" else 0.6 if p.get("pos") == "TE" else 0.3 for p in skill]
        total = sum(weights)
    for player, weight in zip(skill, weights):
        next_w = budget * weight / total
        prev = _num(player.get("_weight"))
        ratio = next_w / prev if prev > 0.15 else None
        player["_weight"] = next_w
        catch_rate = max(0.45, min(0.85, _num(player.get("catch"), 0.64) or 0.64))
        if ratio is not None:
            if player.get("_cal_rec") is not None:
                player["_cal_rec"] = max(0.0, _num(player.get("_cal_rec")) * ratio)
            if player.get("_cal_yds") is not None:
                player["_cal_yds"] = max(0.0, _num(player.get("_cal_yds")) * ratio)
        else:
            if player.get("_cal_rec") is None or _num(player.get("_cal_rec")) < 0.05:
                player["_cal_rec"] = next_w * catch_rate
            if player.get("_cal_yds") is None or _num(player.get("_cal_yds")) < 0.5:
                player["_cal_yds"] = _num(player.get("_cal_rec")) * (_num(player.get("_ypr") or player.get("ypr"), 11.0) or 11.0)
        if player.get("_cal_rec") is not None:
            player["_cal_rec"] = min(_num(player.get("_cal_rec")), next_w * catch_rate)
        if player.get("_cal_yds") is not None and _num(player.get("_cal_rec")) > 0:
            ypr = _num(player.get("_cal_yds")) / max(0.2, _num(player.get("_cal_rec")))
            player["_cal_yds"] = _num(player.get("_cal_rec")) * max(4.0, min(18.0, ypr or 11.0))


def clamp_team_carries(players: list[dict], rush_target: float) -> None:
    live = [p for p in (players or []) if p.get("status") != "out"]
    backs = [p for p in live if p.get("pos") == "RB"]
    qb_rush = sum(_num(p.get("_gadget")) for p in live if p.get("pos") == "QB" and p.get("_qbStarter"))
    rb = sum(_num(p.get("_gadget")) for p in backs)
    team = rb + qb_rush
    if team > 32 and rb > 0:
        scale = max(0.05, (31.9 - qb_rush) / rb)
        for player in backs:
            if player.get("_gadget"):
                player["_gadget"] = _num(player.get("_gadget")) * scale
        return
    floor = max(20.0, min(32.0, float(rush_target or 20)))
    if team < 20 and backs:
        fill_rush_target(backs, live, floor)


def fill_target_budget(players: list[dict], pass_plays: float, untargeted_rate, live=None, side=None, qb=None) -> None:
    """Back-compat wrapper. Prefer anchor_team_targets after means are set."""
    anchor_team_targets(players, live or players, side, qb, pass_plays, untargeted_rate)



def blend_market_role(players: list[dict], *, pass_plays: float, rush_target: float, qb: dict | None, sack: float = 0.055, team_rush_ypg: float | None = None, run_gap: float = 0.0) -> None:
    """Backfield yards from each back's own rate blended with his posted line."""
    assign_rb_carries(players, rush_target, team_rush_ypg=team_rush_ypg, run_gap=run_gap)


def _blend_carries(players: list[dict], rush_target: float) -> None:
    backs = [player for player in players if player.get("pos") == "RB" and player.get("status") != "out"]
    qb_weight = sum(float(player.get("_carry") or 0) for player in players if player.get("pos") == "QB" and player.get("status") != "out")
    total = sum(float(player.get("_carry") or 0) for player in backs) + qb_weight
    if total <= 0:
        return
    scales = []
    for player in backs:
        market = player.get("bookRush")
        if market is None:
            continue
        expected = (float(player.get("_carry") or 0) / total) * float(rush_target) * float(player.get("_ypc") or 4.4)
        if expected < 1:
            continue
        scales.append((player, _mixed(player, expected, float(market)) / expected))
    for player, scale in scales:
        player["_carry"] = float(player["_carry"]) * scale


def anchor_targets(players: list[dict], pass_plays: float, untargeted_rate: float | None = None) -> float:
    """Give each skill player his own target count. Return the untargeted rate.

    Base targets are the 2026 per-game rate blended with the posted receptions
    line. An injured player's targets are split across the remaining skill
    players in proportion to those bases, then each player is capped. Team
    targets are attempts times one minus the starter's own untargeted rate.
    Targets the caps do not claim stay untargeted instead of landing on one player.
    """
    skill = [player for player in players if player.get("pos") in {"RB", "WR", "TE"}]
    bases = {id(player): _base_targets(player) for player in skill}
    active = [player for player in skill if player.get("status") != "out"]
    vacated = sum(bases[id(player)] for player in skill if player.get("status") == "out")
    active_sum = sum(bases[id(player)] for player in active)
    for player in active:
        base = bases[id(player)]
        extra = vacated * (base / active_sum) if active_sum > 0 else 0.0
        player["_weight"] = _cap_targets(player, base + extra)
        if player.get("pos") == "RB":
            _set_rb_catch_length(player, player["_weight"])
    for player in skill:
        if player.get("status") == "out":
            player["_weight"] = 0.0
    allocated = sum(float(player.get("_weight") or 0.0) for player in active)
    rate = 0.109 if untargeted_rate is None else max(0.0, min(0.4, float(untargeted_rate)))
    if pass_plays <= 0:
        return rate
    budget = float(pass_plays) * (1.0 - rate)
    if allocated > budget > 0:
        scale = budget / allocated
        for player in active:
            player["_weight"] = float(player.get("_weight") or 0.0) * scale
        return rate
    return max(rate, min(0.9, 1.0 - allocated / float(pass_plays)))


def pull_receiving_yards(players: list[dict]) -> None:
    """Aim receiving yards at 45% of the 2026 rate and 55% of the posted line.

    A catch in the drive sim is about 11 yards, so the target count is what
    has to move. Vacated targets cannot push a player past that blend.
    """
    for player in players:
        if player.get("pos") not in {"WR", "TE", "RB"} or player.get("status") == "out":
            continue
        season = player.get("rec_pg")
        line = player.get("bookRec")
        if season is None and line is None:
            continue
        if season is not None and line is not None:
            yards = 0.45 * float(season) + 0.55 * float(line)
        elif line is not None:
            yards = float(line)
        else:
            yards = float(season)
        catches = None
        book_recs = player.get("bookRecs")
        if book_recs not in (None, ""):
            season_rec = None if season is None else float(season) / 11.0
            catches = float(book_recs) if season_rec is None else 0.45 * season_rec + 0.55 * float(book_recs)
            catches = _near_line(catches, book_recs)
        if line is not None:
            yards = _near_line(yards, line)
        ypt = max(8.0, float(player.get("_ypr") or 11.0))
        desired = max(0.0, yards) / ypt
        if catches is not None:
            desired = min(desired, catches / 0.70)
        cap = float(player["tgt_pg"]) * 1.35 if player.get("tgt_pg") not in (None, "") else desired * 1.15
        player["_weight"] = min(max(0.0, desired), max(desired, 0.0) if cap < 0 else max(0.0, min(desired, cap)))


def _base_targets(player: dict) -> float:
    season = player.get("tgt_pg")
    season_f = None if season is None else float(season)
    book = player.get("bookRecs")
    catch = max(float(player.get("catch") or 0.70), 0.45)
    implied = None if book is None else float(book) / catch
    if season_f is not None and implied is not None:
        return max(0.0, 0.45 * season_f + 0.55 * implied)
    if season_f is not None:
        return max(0.0, season_f)
    if implied is not None:
        return max(0.0, implied)
    return 0.0


def _cap_targets(player: dict, value: float) -> float:
    season = player.get("tgt_pg")
    season_f = None if season is None else float(season)
    if player.get("pos") == "RB":
        if season_f is not None and season_f > 4:
            return min(value, season_f * 1.25)
        return min(value, 4.0)
    if season_f is not None:
        return min(value, season_f * 1.40)
    return max(0.0, value)


def _set_rb_catch_length(player: dict, targets: float) -> None:
    """Short running-back catches follow the 2026 yards rate and the yardage line."""
    if targets <= 0.2:
        return
    season = player.get("rec_pg")
    book = player.get("bookRec")
    if season is not None and book is not None:
        yards = 0.45 * float(season) + 0.55 * float(book)
    elif season is not None:
        yards = float(season)
    elif book is not None:
        yards = float(book)
    else:
        return
    catch = max(float(player.get("catch") or 0.70), 0.45)
    receptions = max(targets * catch * 0.85, 0.35)
    player["_ypr"] = max(2.5, min(14.5, yards / receptions))


def _expected_rec(player: dict, share: float, pass_plays: float, qb: dict, sack: float) -> float:
    comp = float(qb.get("_comp") or 0.64)
    ypa = float(qb.get("_ypa_abs") or 7.0)
    opened = float(player.get("_open") or 1.0)
    complete_p = max(0.52, min(0.71, comp * (0.82 + 0.18 * opened)))
    rel = max(0.88, min(1.18, float(player.get("_ypr") or 11.0) / 11.0))
    per_catch = (ypa / max(comp, 0.55)) * rel
    return share * float(pass_plays) * (1.0 - sack) * complete_p * per_catch


def _desired_rec(player: dict, expected: float) -> float | None:
    season = player.get("rec_pg")
    book = player.get("bookRec")
    season_f = None if season is None else float(season)
    book_f = None if book is None else float(book)
    if player.get("pos") == "TE":
        if season_f is not None and book_f is not None:
            return 0.45 * season_f + 0.55 * book_f
        if season_f is not None:
            return season_f
        if book_f is not None:
            return (1.0 - MARKET_PULL) * expected + MARKET_PULL * book_f
        return None
    if season_f is not None and book_f is not None:
        blend = 0.45 * season_f + 0.55 * book_f
        if expected <= blend:
            return None
        return 0.82 * blend
    if season_f is not None and expected > 1.25 * season_f:
        return 0.82 * season_f
    return None


def _mixed(player: dict, expected: float, market: float) -> float:
    return (1.0 - MARKET_PULL) * expected + MARKET_PULL * market


def apply_qb_rush(players: list[dict]) -> None:
    """Starter quarterback rushes at his own rate, blended with a posted rush-yards line.

    Team carry leftovers never move onto the quarterback.
    """
    for player in players:
        if player.get("pos") != "QB":
            continue
        player["_carry"] = 0.0
        if not player.get("_qbStarter") or player.get("qb_rush_pg") is None:
            player["_gadget"] = 0.0
            continue
        carries = max(0.0, float(player.get("qb_rush_pg") or 0.0))
        ypc = float(player.get("qb_rush_ypc") or 4.0)
        recent = [float(game.get("carries") or 0) for game in (player.get("role_log") or []) if float(game.get("carries") or 0) > 0]
        if recent:
            rec = sum(recent) / len(recent)
            if carries > rec + 0.75:
                carries = 0.35 * carries + 0.65 * rec
        carries = max(0.0, min(8.0, carries))
        ypc = max(1.5, min(6.2, ypc))
        line = player.get("bookRush")
        if line not in (None, "") and ypc > 0:
            yards = carries * ypc
            book_car = min(carries + 1.0, float(line) / ypc)
            carries = 0.60 * carries + 0.40 * book_car
            yards = 0.60 * yards + 0.40 * min(float(line), 40.0)
            ypc = yards / carries if carries else ypc
        player["_gadget"] = carries
        player["_ypc"] = ypc
