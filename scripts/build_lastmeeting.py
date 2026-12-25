#!/usr/bin/env python3
"""Build data/lastmeeting.json for Kong Hub: the most recent meeting (within 12 months)
between the two teams of every game on the current board.

Sources
- ESPN public API: week scoreboard, team schedules (regular + post), game summary
  (linescore by quarter, team stats, player box score).
- nflverse (github.com/nflverse): games.csv (roof, recorded temp/wind), weekly rosters
  (status INA = game-day inactive), injury reports (Out/Doubtful/Questionable),
  weekly player stats (positions + cross-check).
- Open-Meteo historical archive: observed kickoff-hour temperature, wind, precipitation
  when nflverse has no recorded weather.

Usage: python3 build_lastmeeting.py [--out data/lastmeeting.json]
Never invents a value: a field that no source provides is left out.
"""
import csv, io, json, sys, os, gzip, datetime, urllib.request, argparse

UA = {"User-Agent": "Mozilla/5.0 (KongHub last-meeting builder)"}
ESPN = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"
NV = "https://github.com/nflverse/nflverse-data/releases/download"
NVG = "https://github.com/nflverse/nfldata/raw/master/data/games.csv"

ALIAS = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}  # hub/ESPN -> nflverse
HUB = {"LA": "LAR", "WAS": "WSH"}

def get(url, binary=False):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=90) as r:
        b = r.read()
    return b if binary else b.decode("utf-8", "replace")

def get_json(url):
    return json.loads(get(url))

def csv_rows(url):
    b = get(url, binary=True)
    if url.endswith(".gz"):
        b = gzip.decompress(b)
    return list(csv.DictReader(io.StringIO(b.decode("utf-8", "replace"))))

import re
def norm_name(n):
    n = (n or "").lower().replace(".", "").replace("'", "").replace("’", "")
    n = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", n)
    return re.sub(r"[^a-z]", "", n)

def nv(team):
    return ALIAS.get(team, team)

def hub(team):
    return HUB.get(team, team)

def iso(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))

def num(x):
    try:
        f = float(x)
        return int(f) if f.is_integer() else f
    except Exception:
        return None

def minus_year(d):
    try:
        return d.replace(year=d.year - 1)
    except ValueError:
        return d.replace(year=d.year - 1, day=28)

def board_games():
    latest = get_json("https://coolhvacleads-star.github.io/kong-hub/data/latest.json?cb=%d" % datetime.datetime.now().timestamp())
    season, week = int(latest["season"]), int(latest["week"])
    games = []
    for st in (2, 3):
        try:
            sb = get_json(f"{ESPN}/scoreboard?dates={season}&seasontype={st}&week={week}")
        except Exception:
            continue
        for e in sb.get("events", []):
            c = e["competitions"][0]
            away = next(x for x in c["competitors"] if x["homeAway"] == "away")["team"]["abbreviation"]
            home = next(x for x in c["competitors"] if x["homeAway"] == "home")["team"]["abbreviation"]
            games.append({"id": f"{away}@{home}", "away": away, "home": home, "kickoff": e["date"],
                          "espn_id": e["id"], "status": c["status"]["type"]["name"], "seasontype": st})
    return season, week, games

def schedules(teams, seasons):
    out = {}
    for t in teams:
        for s in seasons:
            for st in (2, 3):
                try:
                    d = get_json(f"{ESPN}/teams/{t.lower()}/schedule?season={s}&seasontype={st}")
                except Exception:
                    continue
                for e in d.get("events", []):
                    c = e["competitions"][0]
                    comps = {x["homeAway"]: x for x in c["competitors"]}
                    out[e["id"]] = {
                        "id": e["id"], "date": e["date"],
                        "away": comps["away"]["team"]["abbreviation"], "home": comps["home"]["team"]["abbreviation"],
                        "status": c["status"]["type"]["name"], "season": s, "seasontype": st,
                        "note": (e.get("seasonType") or {}).get("name") if isinstance(e.get("seasonType"), dict) else None,
                        "week": (e.get("week") or {}).get("text") if isinstance(e.get("week"), dict) else None,
                    }
    return out

def stat_map(team_block):
    m = {}
    for s in team_block.get("statistics", []):
        m.setdefault(s.get("name"), s.get("displayValue"))
    return m

STADIUM_LL = {
    "DEN00": (39.7439, -105.0201), "SEA00": (47.5952, -122.3316), "GNB00": (44.5013, -88.0622),
    "CLE00": (41.5061, -81.6995), "BOS00": (42.0909, -71.2643), "TAM00": (27.9759, -82.5033),
}

WX_CODE = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog",
           51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
           61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
           71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Rain showers",
           81: "Rain showers", 82: "Heavy rain showers", 85: "Snow showers", 86: "Snow showers",
           95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with hail"}

def archive_weather(lat, lon, kick):
    day = kick.strftime("%Y-%m-%d")
    nxt = (kick + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    u = (f"https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}&start_date={day}&end_date={nxt}"
         "&hourly=temperature_2m,precipitation,wind_speed_10m,wind_gusts_10m,weather_code"
         "&temperature_unit=fahrenheit&wind_speed_unit=mph&precipitation_unit=inch&timezone=UTC")
    d = get_json(u)
    H = d["hourly"]
    idx = {}
    for i, t in enumerate(H["time"]):
        idx[datetime.datetime.fromisoformat(t).replace(tzinfo=datetime.timezone.utc)] = i
    k0 = kick.replace(minute=0, second=0, microsecond=0)
    if k0 not in idx:
        return None
    i = idx[k0]
    hours = [idx[k0 + datetime.timedelta(hours=h)] for h in range(0, 4) if (k0 + datetime.timedelta(hours=h)) in idx]
    precip = sum(float(H["precipitation"][j] or 0) for j in hours)
    codes = [H["weather_code"][j] for j in hours]
    worst = max(codes, key=lambda c: (c or 0)) if codes else None
    return {
        "temp_f": round(float(H["temperature_2m"][i])),
        "wind_mph": round(float(H["wind_speed_10m"][i])),
        "gust_mph": round(max(float(H["wind_gusts_10m"][j] or 0) for j in hours)),
        "precip_in_game": round(precip, 2),
        "conditions": WX_CODE.get(worst, None),
        "source": "Open-Meteo historical archive (observed, kickoff hour; precip/gusts over kickoff + 3 h)",
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="lastmeeting.json")
    args = ap.parse_args()

    season, week, board = board_games()
    teams = sorted({g["away"] for g in board} | {g["home"] for g in board})
    sched = schedules(teams, (season - 1, season))

    nv_games = {r["espn"]: r for r in csv_rows(NVG) if r.get("espn")}
    seasons_needed = sorted({season - 1, season})
    rosters, injuries, pstats = {}, {}, {}
    for s in seasons_needed:
        rosters[s] = csv_rows(f"{NV}/weekly_rosters/roster_weekly_{s}.csv")
        injuries[s] = csv_rows(f"{NV}/injuries/injuries_{s}.csv")
        pstats[s] = csv_rows(f"{NV}/stats_player/stats_player_week_{s}.csv")

    out_games = {}
    summary = []
    for g in board:
        if g["status"] == "STATUS_FINAL":
            continue
        kick = iso(g["kickoff"])
        start = minus_year(kick)
        pair = {g["away"], g["home"]}
        cands = [s for s in sched.values()
                 if {s["away"], s["home"]} == pair and s["status"] == "STATUS_FINAL"
                 and s["id"] != g["espn_id"] and start <= iso(s["date"]) < kick]
        entry = {"away": g["away"], "home": g["home"], "kickoff_utc": g["kickoff"],
                 "window_start_utc": start.strftime("%Y-%m-%dT%H:%MZ")}
        if g["status"] == "STATUS_FINAL":
            entry["board_status"] = "final"
        if not cands:
            entry["found"] = False
            entry["message"] = "No meeting in the last 12 months"
            out_games[g["id"]] = entry
            summary.append((g["id"], "none"))
            continue
        m = max(cands, key=lambda s: s["date"])
        d = get_json(f"{ESPN}/summary?event={m['id']}")
        hdr = d["header"]
        comp = hdr["competitions"][0]
        sides = {x["homeAway"]: x for x in comp["competitors"]}
        m_away, m_home = sides["away"]["team"]["abbreviation"], sides["home"]["team"]["abbreviation"]
        nper = max(len(sides["away"].get("linescores", [])), 4)
        labels = ["1", "2", "3", "4"] + ["OT"] * max(0, nper - 4)
        def line(x):
            return [num(l.get("displayValue")) for l in x.get("linescores", [])]
        gi = d.get("gameInfo", {})
        venue = gi.get("venue", {}) or {}
        meeting = {
            "espn_id": m["id"],
            "date_utc": m["date"],
            "season": hdr["season"]["year"],
            "round": hdr.get("gameNote") or ("Week %s" % hdr.get("week") if hdr.get("week") else None),
            "away": m_away, "home": m_home,
            "away_score": num(sides["away"].get("score")), "home_score": num(sides["home"].get("score")),
            "periods": labels,
            "linescore": {"away": line(sides["away"]), "home": line(sides["home"])},
            "venue": venue.get("fullName"),
            "venue_city": ", ".join(v for v in [(venue.get("address") or {}).get("city"), (venue.get("address") or {}).get("state")] if v) or None,
            "neutral_site": bool(comp.get("neutralSite")),
        }
        if meeting["round"] and meeting["round"].startswith("Week"):
            meeting["round"] = f"{meeting['season']} regular season · Week {hdr.get('week')}"
        elif meeting["round"]:
            meeting["round"] = f"{meeting['season']} season · {meeting['round']}"

        # team stats
        ts = {}
        for tb in d["boxscore"]["teams"]:
            ab = tb["team"]["abbreviation"]
            s = stat_map(tb)
            ts[ab] = {
                "total_yards": num(s.get("totalYards")),
                "plays": num(s.get("totalOffensivePlays")),
                "yards_per_play": num(s.get("yardsPerPlay")),
                "net_passing_yards": num(s.get("netPassingYards")),
                "comp_att": s.get("completionAttempts"),
                "rushing_yards": num(s.get("rushingYards")),
                "rushing_attempts": num(s.get("rushingAttempts")),
                "first_downs": num(s.get("firstDowns")),
                "third_down": s.get("thirdDownEff"),
                "turnovers": num(s.get("turnovers")),
                "sacks_yards_lost": s.get("sacksYardsLost"),
                "penalties": s.get("totalPenaltiesYards"),
                "possession": s.get("possessionTime"),
            }
            ts[ab] = {k: v for k, v in ts[ab].items() if v is not None}
        meeting["team_stats"] = ts

        # positions from nflverse weekly player stats
        nvg = nv_games.get(m["id"])
        pos_by = {}
        nv_players = []
        if nvg:
            for r in pstats.get(int(nvg["season"]), []):
                r = dict(r)
                if r["game_id"] == nvg["game_id"]:
                    pos_by[(hub(r["team"]), norm_name(r["player_display_name"]))] = r["position"]
                    nv_players.append(r)

        players = {}
        for pb in d["boxscore"]["players"]:
            ab = pb["team"]["abbreviation"]
            cats = {c["name"]: c for c in pb["statistics"]}
            def rows(cat):
                c = cats.get(cat)
                if not c:
                    return []
                keys = c.get("keys") or []
                res = []
                for a in c.get("athletes", []):
                    nm = a["athlete"]["displayName"]
                    st = dict(zip(keys, a.get("stats", [])))
                    st["name"] = nm
                    p = pos_by.get((ab, norm_name(nm)))
                    if p:
                        st["pos"] = p
                    res.append(st)
                return res
            passing = [{"name": r["name"], "pos": r.get("pos", "QB"), "c_att": r.get("completions/passingAttempts"),
                        "yds": num(r.get("passingYards")), "td": num(r.get("passingTouchdowns")),
                        "int": num(r.get("interceptions")), "sacks": r.get("sacks-sackYardsLost"),
                        "rating": num(r.get("QBRating"))} for r in rows("passing")]
            rushing = [{"name": r["name"], "pos": r.get("pos"), "car": num(r.get("rushingAttempts")),
                        "yds": num(r.get("rushingYards")), "td": num(r.get("rushingTouchdowns")),
                        "long": num(r.get("longRushing"))} for r in rows("rushing")]
            rushing.sort(key=lambda r: -(r["yds"] or 0))
            receiving = [{"name": r["name"], "pos": r.get("pos"), "rec": num(r.get("receptions")),
                          "tgt": num(r.get("receivingTargets")), "yds": num(r.get("receivingYards")),
                          "td": num(r.get("receivingTouchdowns"))} for r in rows("receiving")]
            receiving = [r for r in receiving if (r["rec"] or 0) > 0 or (r["tgt"] or 0) > 0]
            receiving.sort(key=lambda r: (-(r["yds"] or 0), -(r["tgt"] or 0)))
            clean = lambda lst: [{k: v for k, v in r.items() if v is not None} for r in lst]
            players[ab] = {"passing": clean(passing), "rushing": clean(rushing[:4]), "receiving": clean(receiving[:6])}
        meeting["players"] = players

        # weather
        roof = (nvg or {}).get("roof", "")
        wx = {"roof": roof or None}
        if roof in ("dome", "closed"):
            wx["dome"] = True
            wx["label"] = "Dome" if roof == "dome" else "Retractable roof closed (indoor)"
        else:
            arch = None
            ll = STADIUM_LL.get((nvg or {}).get("stadium_id", ""))
            if ll:
                try:
                    arch = archive_weather(ll[0], ll[1], iso(m["date"]))
                except Exception as ex:
                    print("weather archive failed", m["id"], ex)
            if nvg and nvg.get("temp"):
                wx["temp_f"] = num(nvg["temp"])
                if nvg.get("wind"):
                    wx["wind_mph"] = num(nvg["wind"])
                wx["temp_wind_source"] = "nflverse games.csv (recorded game-time weather)"
            elif arch:
                wx["temp_f"] = arch["temp_f"]
                wx["wind_mph"] = arch["wind_mph"]
                wx["temp_wind_source"] = "Open-Meteo historical archive (observed, kickoff hour)"
            if arch:
                wx["gust_mph"] = arch["gust_mph"]
                wx["precip_in_game"] = arch["precip_in_game"]
                if arch.get("conditions"):
                    wx["conditions"] = arch["conditions"]
                wx["precip_source"] = "Open-Meteo historical archive (observed, kickoff through +3 h)"
            if roof == "open":
                wx["roof_note"] = "Retractable roof open"
        meeting["weather"] = {k: v for k, v in wx.items() if v is not None}

        # injuries + inactives
        inj = {}
        ina = {}
        if nvg:
            s = int(nvg["season"]); w = str(nvg["week"])
            gteams = {nvg["away_team"], nvg["home_team"]}
            for r in injuries.get(s, []):
                if r["week"] == w and r["team"] in gteams and r["report_status"] in ("Out", "Doubtful", "Questionable"):
                    inj.setdefault(hub(r["team"]), []).append({"name": r["full_name"], "pos": r["position"],
                        "status": r["report_status"], "injury": r["report_primary_injury"] or None})
            for r in rosters.get(s, []):
                if r["week"] == w and r["team"] in gteams and r["status"] == "INA":
                    ina.setdefault(hub(r["team"]), []).append({"name": r["full_name"], "pos": r["position"]})
        order = {"Out": 0, "Doubtful": 1, "Questionable": 2}
        for t in inj:
            inj[t] = [{k: v for k, v in x.items() if v} for x in sorted(inj[t], key=lambda x: (order[x["status"]], x["name"]))]
        for t in ina:
            ina[t] = sorted(ina[t], key=lambda x: (x["pos"], x["name"]))
        meeting["injury_report"] = inj
        meeting["inactives"] = ina
        meeting["sources"] = {
            "box_score": f"ESPN game summary {m['id']}",
            "injuries": "nflverse injury report for that week (official game status)",
            "inactives": "nflverse weekly rosters, status INA for that week",
        }
        if nvg:
            meeting["nflverse_game_id"] = nvg["game_id"]
        entry["found"] = True
        entry["meeting"] = meeting
        out_games[g["id"]] = entry
        summary.append((g["id"], f"{m['id']} {m['date']} {m_away} {meeting['away_score']} @ {m_home} {meeting['home_score']} roof={roof}"))

    result = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "season": season, "week": week,
        "rule": "Most recent completed meeting between the two teams in the 12 months before this game's kickoff (regular season or playoffs).",
        "games": out_games,
    }
    with open(args.out, "w") as f:
        json.dump(result, f, indent=1, ensure_ascii=False)
    for s in summary:
        print(*s)

if __name__ == "__main__":
    main()
