"""Kong Hub v48 model layer.

1. Skewed prop distributions: negative binomial counts, gamma yards (fit on nflverse
   2018-2023, tested on 2024-2026; see hub/model_v48_static.json).
2. Key-number push tables for spreads and totals.
3. Practice-trend injury grading (report status x practice status -> play probability
   and snap haircut), with a daily Wed/Thu/Fri log for the trend.
4. Garbage-time filter (Q4, offense win probability <5% or >95%) for team metrics.
Add-ons: EPA/play (dropback, rush; offense and defense), success rate, CPOE, pressure rate.

Pure Python for the draw/probability helpers so the engine stays SciPy-free.
"""

from __future__ import annotations

import io
import json
import math
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATIC = HERE / "model_v48_static.json"
LIVE = "https://coolhvacleads-star.github.io/kong-hub/data/"
BASE = "https://github.com/nflverse/nflverse-data/releases/download/"

# Market-anchored dispersion (perfect-information fit; the market mean is no sharper than a
# player's own full-season mean, so these are the honest floor on game-to-game noise).
REC_R = 10.0
CAR_R = 6.0
ATT_R = 16.0
COMP_R = 16.0
REC_CV = 0.85
RUSH_CV = 0.75
PASS_CV = 0.35
# Rolling-mean dispersion (what the alt-streak model sees: a player's recent per-game rate).
ROLL = {"receptions": 6.0, "rec_yds": 0.85, "rush_yds": 0.80, "pass_yds": 0.40, "rush_rec_yds": 0.70}
PLAYER_K = 16.0


# ---------------------------------------------------------------- distributions
def _gamma_p(shape: float, x: float) -> float:
    """Lower regularized gamma P(shape, x)."""
    if x <= 0:
        return 0.0
    if x < shape + 1.0:
        term = 1.0 / shape
        total = term
        for k in range(1, 500):
            term *= x / (shape + k)
            total += term
            if abs(term) < abs(total) * 1e-13:
                break
        return min(1.0, total * math.exp(-x + shape * math.log(x) - math.lgamma(shape)))
    tiny = 1e-300
    b = x + 1.0 - shape
    c = 1.0 / tiny
    d = 1.0 / b
    h = d
    for i in range(1, 500):
        an = -i * (i - shape)
        b += 2.0
        d = an * d + b
        d = tiny if abs(d) < tiny else d
        c = b + an / c
        c = tiny if abs(c) < tiny else c
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-13:
            break
    return max(0.0, 1.0 - h * math.exp(-x + shape * math.log(x) - math.lgamma(shape)))


def gamma_sf_mean(x: float, mean: float, cv: float) -> float:
    """P(X > x) for a gamma with this mean and coefficient of variation."""
    if mean <= 0:
        return 0.0
    k = 1.0 / (cv * cv)
    return 1.0 - _gamma_p(k, k * max(x, 0.0) / mean)


@lru_cache(maxsize=256)
def gamma_quantile_unit(k: float, p: float) -> float:
    """Quantile of a unit-mean gamma (shape k, scale 1/k)."""
    lo, hi = 0.0, 1.0
    while _gamma_p(k, k * hi) < p and hi < 64:
        hi *= 2.0
    for _ in range(70):
        mid = 0.5 * (lo + hi)
        if _gamma_p(k, k * mid) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def gamma_median_unit(k: float) -> float:
    return gamma_quantile_unit(round(k, 6), 0.5)


def nb_sf(mean: float, r: float, threshold: int) -> float:
    """P(X >= threshold) for NB2 with this mean and size r."""
    if threshold <= 0:
        return 1.0
    if mean <= 0:
        return 0.0
    p = r / (r + mean)
    log_p = math.log(p)
    log_q = math.log(1.0 - p)
    total = 0.0
    for k in range(int(threshold)):
        total += math.exp(math.lgamma(k + r) - math.lgamma(k + 1) - math.lgamma(r) + r * log_p + k * log_q)
    return max(0.0, min(1.0, 1.0 - total))


def nb_mean_for(threshold: int, probability: float, r: float = REC_R) -> float:
    lo, hi = 0.02, 40.0
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if nb_sf(mid, r, threshold) > probability:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)


def player_cv(base_cv: float, values: list[float]) -> float:
    """Shrink a player's own game-to-game CV toward the position CV (k = 16 games)."""
    vals = [float(v) for v in values if v is not None]
    n = len(vals)
    if n < 3:
        return base_cv
    mean = sum(vals) / n
    if mean <= 0:
        return base_cv
    sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1))
    own = min(1.5, max(0.2, sd / mean))
    return (n * own + PLAYER_K * base_cv) / (n + PLAYER_K)


# ---------------------------------------------------------------- draws (mirrored in pwa/sim-engine.js)
def _std_normal(rng) -> float:
    u1 = max(rng(), 1e-12)
    u2 = rng()
    return math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)


def gamma_unit(rng, k: float) -> float:
    """Unit-mean gamma draw (Marsaglia-Tsang)."""
    k0 = k
    boost = 1.0
    if k < 1.0:
        boost = max(rng(), 1e-12) ** (1.0 / k)
        k += 1.0
    d = k - 1.0 / 3.0
    c = 1.0 / math.sqrt(9.0 * d)
    for _ in range(64):
        x = _std_normal(rng)
        v = 1.0 + c * x
        if v <= 0:
            continue
        v = v * v * v
        u = max(rng(), 1e-12)
        if math.log(u) < 0.5 * x * x + d - d * v + d * math.log(v):
            return d * v * boost / k0
    return 1.0


def poisson_big(rng, mean: float) -> int:
    if mean <= 0:
        return 0
    if mean >= 30.0:
        return max(0, int(round(mean + math.sqrt(mean) * _std_normal(rng))))
    limit = math.exp(-mean)
    count = 0
    product = 1.0
    while product > limit and count < 120:
        count += 1
        product *= rng()
    return count - 1


def nb_draw(rng, mean: float, r: float) -> int:
    if mean <= 0:
        return 0
    return poisson_big(rng, mean * gamma_unit(rng, r))


def skew_yards(rng, center: float, cv: float, cap: float = 260.0, *, align: str = "median") -> float:
    """Right-skewed yards. Default align='median' keeps receiving/passing centers.

    align='mean' makes E[yards] sit on `center`. Rush draws use this so reported
    YPC is not 20%+ hot from a median-calibrated gamma (RUSH_CV 0.75).
    """
    if center <= 0:
        return 0.0
    k = 1.0 / (cv * cv)
    unit = gamma_unit(rng, k)
    denom = 1.0 if align == "mean" else gamma_median_unit(k)
    return min(cap, center * unit / denom)


def yard_center(season, line, price, cv: float = REC_CV) -> float:
    """Median whose gamma P(X > line) sits within 3 points of the posted over."""
    american = float(price)
    market_p = 100.0 / (american + 100.0) if american > 0 else abs(american) / (abs(american) + 100.0)
    model_p = gamma_sf_mean(float(line), float(season), cv) if season is not None and float(season) > 0 else market_p
    blended = 0.45 * model_p + 0.55 * market_p
    blended = min(max(blended, market_p - 0.03), market_p + 0.03)
    blended = min(max(blended, 0.04), 0.96)
    k = 1.0 / (cv * cv)
    q = gamma_quantile_unit(round(k, 6), round(1.0 - blended, 6))
    if q <= 0:
        return float(line)
    return max(0.0, float(line) * gamma_median_unit(k) / q)


def rec_lambda(rate: float, line, price, r: float = REC_R) -> float:
    """NB mean whose P(X >= line+0.5) sits within 3 points of the posted over."""
    threshold = int(float(line)) + 1
    american = float(price)
    market_p = 100.0 / (american + 100.0) if american > 0 else abs(american) / (abs(american) + 100.0)
    model_p = nb_sf(float(rate), r, threshold)
    blended = 0.45 * model_p + 0.55 * market_p
    blended = min(max(blended, market_p - 0.03), market_p + 0.03)
    return nb_mean_for(threshold, min(max(blended, 0.02), 0.95), r)


# ---------------------------------------------------------------- practice grading
PS = {
    "did not participate in practice": "DNP",
    "limited participation in practice": "LP",
    "full participation in practice": "FP",
}
_PRACTICE: dict | None = None


def _static() -> dict:
    try:
        return json.loads(STATIC.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _norm(name: str) -> str:
    import re
    text = re.sub(r"[^a-z ]", "", str(name or "").lower())
    text = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", text)
    return " ".join(text.split())


TEAMFIX = {"LA": "LAR", "OAK": "LV", "SD": "LAC", "STL": "LAR", "WSH": "WAS", "JAC": "JAX"}


def _team(code) -> str:
    text = str(code or "").upper()
    return TEAMFIX.get(text, text)


SMALL_SAMPLE_DROPBACKS = 60


def _name_parts(name: str) -> tuple[str, str]:
    """Return (first-token blob, last name) with punctuation and suffixes stripped."""
    import re
    text = re.sub(r"[^a-z. ]", " ", str(name or "").lower())
    text = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", " ", text)
    parts = text.replace(".", " ").split()
    if not parts:
        return "", ""
    return "".join(parts[:-1]), parts[-1]


def qb_names_match(left, right) -> bool:
    """Match PBP short names (J.McCarthy, C.Stroud, D.Uiagalelei) to full verified names."""
    if not left or not right:
        return False
    if _norm(left) == _norm(right):
        return True
    first_a, last_a = _name_parts(left)
    first_b, last_b = _name_parts(right)
    if not last_a or last_a != last_b:
        return False
    if first_a and first_b and (first_a == first_b or first_a.startswith(first_b) or first_b.startswith(first_a)):
        return True
    # Initials: Kirk/K, J.J./J, C.J./C, DJ/D, Mac/M
    if first_a and first_b and first_a[0] == first_b[0]:
        return True
    return False


def qb1_from_payload(payload: dict | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for player in (payload or {}).get("players") or []:
        if not player.get("qb1"):
            continue
        if str(player.get("pos") or "").upper() != "QB":
            continue
        team = _team(player.get("team"))
        name = str(player.get("name") or "").strip()
        if team and name:
            out[team] = name
    return out


def load_qb1(root: Path | None = None) -> dict[str, str]:
    """Verified starters from the current week file (team code -> full name)."""
    root = root or HERE.parent
    folder = root / "pwa" / "data"
    paths: list[Path] = []
    latest = folder / "latest.json"
    if latest.exists():
        try:
            name = json.loads(latest.read_text(encoding="utf-8")).get("file")
            if name:
                paths.append(folder / name)
        except Exception:
            pass
    paths.append(folder / "week.json")
    paths.extend(sorted(folder.glob("week-2*.json"), key=lambda p: p.stat().st_mtime, reverse=True))
    seen: set[Path] = set()
    for path in paths:
        if path in seen or not path.exists() or "review" in path.name:
            continue
        seen.add(path)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        found = qb1_from_payload(payload)
        if len(found) >= 20:
            return found
    return {}


def attach_qb1(teams: dict, qb1: dict[str, str]) -> dict:
    """Key each team's displayed QB to the verified starter, current-team snaps only.

    Never fall back to the season dropback leader. A new starter with few or no
    snaps on this club still owns the row, with a small-sample note.
    """
    if not teams and not qb1:
        return teams
    for raw_club, name in (qb1 or {}).items():
        club = _team(raw_club)
        block = teams.setdefault(club, {})
        qbs = list(block.get("qbs") or [])
        hit = next((row for row in qbs if qb_names_match(row.get("name"), name)), None)
        n = int((hit or {}).get("dropbacks") or 0)
        garbage = bool((hit or {}).get("includes_garbage"))
        small = n < SMALL_SAMPLE_DROPBACKS or garbage
        if n <= 0:
            note = f"No 2026 dropbacks on {club} yet"
        elif garbage:
            note = f"Small sample: {n} dropbacks on {club}, all in garbage time"
        elif small:
            note = f"Small sample: {n} dropbacks on {club}"
        else:
            note = None
        block["qb1"] = {
            "name": name,
            "pbp_name": None if not hit else hit.get("name"),
            "dropbacks": n,
            "epa_db": None if not hit else hit.get("epa_db"),
            "epa_play": None if not hit else hit.get("epa_db"),
            "sr": None if not hit else hit.get("sr"),
            "cpoe": None if not hit else hit.get("cpoe"),
            "pressure_rate": None if not hit else hit.get("pressure_rate"),
            "small_sample": small,
            "includes_garbage": garbage,
            "sample_note": note,
        }
        if hit:
            block["qbs"] = [hit] + [row for row in qbs if row is not hit]
        else:
            placeholder = {
                "name": name,
                "dropbacks": 0,
                "epa_db": None,
                "sr": None,
                "cpoe": None,
                "small_sample": True,
            }
            block["qbs"] = [placeholder] + qbs
    return teams


def stamp_qb1(root: Path | None = None, payload: dict | None = None) -> dict:
    """Re-key model-v48.json to the just-published week starters. Called after every week export
    so the 11 AM refresh keeps the chart on the verified 32, even if the model48 step ran first.
    """
    root = root or HERE.parent
    path = root / "pwa" / "data" / "model-v48.json"
    qb1 = qb1_from_payload(payload) if payload else load_qb1(root)
    if not qb1:
        return {"ok": False, "reason": "no verified qb1"}
    if not path.exists():
        return {"ok": False, "reason": "model-v48.json missing", "qb1": len(qb1)}
    blob = json.loads(path.read_text(encoding="utf-8"))
    epa = blob.setdefault("epa", {})
    teams = epa.get("teams") or {}
    attach_qb1(teams, qb1)
    epa["teams"] = teams
    epa["qb1_source"] = "verified week starters; 2026 EPA/play, success rate and CPOE on current-team dropbacks only"
    path.write_text(json.dumps(blob, separators=(",", ":")), encoding="utf-8")
    return {"ok": True, "qb1": len(qb1), "teams": len(teams)}


def grade(report: str | None, practice: str | None, trend: list[str] | None = None) -> dict:
    grades = (_static().get("practice") or {}).get("grades") or {}
    rs = report if report in {"Out", "Doubtful", "Questionable"} else "None"
    ps = practice if practice in {"DNP", "LP", "FP"} else "NA"
    row = grades.get(f"{rs}|{ps}") or {"play_prob": 1.0 if rs == "None" else 0.7, "snap_mult": 1.0, "n": 0}
    mult = float(row.get("snap_mult") or 1.0)
    if rs != "Questionable":
        mult = 1.0  # only Questionable players get a haircut; Out/Doubtful stay blocked by the gate
    mult = min(1.0, max(0.85, mult))
    label = None
    if trend and len(trend) >= 2:
        order = {"DNP": 0, "LP": 1, "FP": 2}
        seq = [order[t] for t in trend if t in order]
        if len(seq) >= 2:
            label = "trending up" if seq[-1] > seq[0] else ("trending down" if seq[-1] < seq[0] else "flat")
    return {
        "status": rs if rs != "None" else None,
        "practice": ps if ps != "NA" else None,
        "trend": trend or None,
        "trend_label": label,
        "play_prob": round(float(row.get("play_prob") or 0.0), 3),
        "snap_mult": round(mult, 3),
        "sample": int(row.get("n") or 0),
    }


def load_practice(root: Path | None = None) -> dict:
    global _PRACTICE
    if _PRACTICE is not None:
        return _PRACTICE
    root = root or HERE.parent
    try:
        blob = json.loads((root / "pwa" / "data" / "model-v48.json").read_text(encoding="utf-8"))
        _PRACTICE = (blob.get("practice") or {}).get("players") or {}
    except Exception:
        _PRACTICE = {}
    return _PRACTICE


def _stamp_player(player: dict, team: str) -> None:
    rows = load_practice()
    row = rows.get(f"{_norm(player.get('name'))}|{_team(team)}")
    if row:
        player["practice"] = row


def stamp_engine(engine: dict | None) -> None:
    if not isinstance(engine, dict):
        return
    for side_key in ("home", "away"):
        side = engine.get(side_key)
        if not isinstance(side, dict):
            continue
        for player in side.get("players") or []:
            if isinstance(player, dict):
                _stamp_player(player, side.get("team"))


def stamp_payload(payload: dict | None) -> None:
    if not isinstance(payload, dict):
        return
    for player in payload.get("players") or []:
        if isinstance(player, dict):
            _stamp_player(player, player.get("team"))
    for game in payload.get("games") or []:
        stamp_engine((game or {}).get("engine"))


def practice_mult(player: dict) -> float:
    blob = player.get("practice") if isinstance(player.get("practice"), dict) else None
    if not blob or blob.get("status") != "Questionable":
        return 1.0
    try:
        return min(1.0, max(0.85, float(blob.get("snap_mult") or 1.0)))
    except (TypeError, ValueError):
        return 1.0


# ---------------------------------------------------------------- publish
def _get(url: str, timeout: int = 120) -> bytes | None:
    try:
        import requests
        res = requests.get(url, timeout=timeout, headers={"User-Agent": "kong-hub"})
        if res.status_code == 200:
            return res.content
    except Exception:
        return None
    return None


def _parquet(url: str, columns=None):
    import pandas as pd
    body = _get(url, 180)
    if body is None:
        return None
    return pd.read_parquet(io.BytesIO(body), columns=columns)


def _ct_now() -> datetime:
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("America/Chicago"))


NICK = {
    "Cardinals": "ARI", "Falcons": "ATL", "Ravens": "BAL", "Bills": "BUF", "Panthers": "CAR", "Bears": "CHI",
    "Bengals": "CIN", "Browns": "CLE", "Cowboys": "DAL", "Broncos": "DEN", "Lions": "DET", "Packers": "GB",
    "Texans": "HOU", "Colts": "IND", "Jaguars": "JAX", "Chiefs": "KC", "Raiders": "LV", "Chargers": "LAC",
    "Rams": "LAR", "Dolphins": "MIA", "Vikings": "MIN", "Patriots": "NE", "Saints": "NO", "Giants": "NYG",
    "Jets": "NYJ", "Eagles": "PHI", "Steelers": "PIT", "49ers": "SF", "Seahawks": "SEA", "Buccaneers": "TB",
    "Titans": "TEN", "Commanders": "WAS",
}


def nfl_com_report(season: int, week: int) -> list[dict]:
    """Current-week report from NFL.com (more current game statuses than the nflverse mirror)."""
    body = _get(f"https://www.nfl.com/injuries/league/{season}/reg{week}", 60)
    if not body:
        return []
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(body, "html.parser")
    rows = []
    for unit in soup.select("section.nfl-o-injury-report__unit"):
        teams = [NICK[a.get_text(strip=True)] for a in unit.find_all("a") if a.get_text(strip=True) in NICK]
        tables = unit.find_all("table")
        for idx, table in enumerate(tables):
            if idx >= len(teams):
                break
            for tr in table.find_all("tr")[1:]:
                td = [x.get_text(" ", strip=True) for x in tr.find_all("td")]
                if len(td) >= 5:
                    rows.append({"full_name": td[0], "position": td[1], "injury": td[2] or None, "practice_status": td[3], "report_status": td[4] or None, "team": teams[idx]})
    return rows


def build_practice(season: int, out_dir: Path) -> dict:
    inj = _parquet(BASE + f"injuries/injuries_{season}.parquet")
    if inj is None or inj.empty:
        return {"players": {}, "note": "injury report unavailable"}
    inj = inj[inj.game_type.astype(str) == "REG"]
    week = int(inj.week.max())
    cur = inj[inj.week == week]
    source = "nflverse injuries"
    try:
        live_rows = nfl_com_report(season, week)
    except Exception:
        live_rows = []
    if len(live_rows) >= 100:
        import pandas as pd
        frame = pd.DataFrame(live_rows)
        frame["report_primary_injury"] = frame.pop("injury")
        frame["practice_primary_injury"] = None
        cur = frame
        source = "NFL.com injury report"
    now = _ct_now()
    # The morning run captures the report released the previous afternoon.
    log = {}
    body = _get(LIVE + "practice-log.json", 60)
    if body:
        try:
            log = json.loads(body)
        except Exception:
            log = {}
    local = out_dir / "practice-log.json"
    if not log and local.exists():
        try:
            log = json.loads(local.read_text(encoding="utf-8"))
        except Exception:
            log = {}
    if int(log.get("season") or 0) != season or int(log.get("week") or 0) != week:
        log = {"season": season, "week": week, "days": {}}
    # Reports post in the afternoon: before 4 PM CT the latest one is from the previous day.
    ref = now if now.hour >= 16 else now - timedelta(days=1)
    day = {1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat", 7: "Sun"}[ref.isoweekday()]
    if day in {"Wed", "Thu", "Fri"}:
        snap = {}
        for row in cur.itertuples():
            ps = PS.get(str(row.practice_status or "").strip().lower())
            if ps:
                snap[f"{_norm(row.full_name)}|{_team(row.team)}"] = ps
        log["days"][day] = snap
    log["updated_ct"] = now.strftime("%a %b %d %I:%M %p CT")
    local.write_text(json.dumps(log), encoding="utf-8")
    players = {}
    for row in cur.itertuples():
        key = f"{_norm(row.full_name)}|{_team(row.team)}"
        ps = PS.get(str(row.practice_status or "").strip().lower())
        rs = row.report_status if isinstance(row.report_status, str) else None
        trend = [log["days"][d][key] for d in ("Wed", "Thu", "Fri") if key in (log["days"].get(d) or {})]
        if ps and (not trend or trend[-1] != ps) and day not in {"Wed", "Thu", "Fri"}:
            trend = trend + [ps]
        g = grade(rs, ps, trend)
        g.update({"name": row.full_name, "team": _team(row.team), "pos": row.position, "injury": row.report_primary_injury if isinstance(row.report_primary_injury, str) else (row.practice_primary_injury if isinstance(row.practice_primary_injury, str) else None)})
        players[key] = g
    return {"season": season, "week": week, "source": source, "players": players, "days_logged": sorted((log.get("days") or {}).keys())}


def build_teams(season: int) -> dict:
    import pandas as pd
    cols = ["season_type", "week", "posteam", "defteam", "qtr", "wp", "epa", "success", "cpoe", "qb_dropback", "rush", "play_type", "passer_player_name", "two_point_attempt"]
    pbp = _parquet(BASE + f"pbp/play_by_play_{season}.parquet", cols)
    if pbp is None or pbp.empty:
        return {}
    pbp = pbp[(pbp.season_type.astype(str) == "REG") & pbp.play_type.isin(["pass", "run"]) & (pbp.two_point_attempt != 1)].copy()
    pbp["garbage"] = (pbp.qtr >= 4) & ((pbp.wp < 0.05) | (pbp.wp > 0.95))
    pbp["off"] = pbp.posteam.map(_team)
    pbp["def"] = pbp.defteam.map(_team)
    clean = pbp[~pbp.garbage]
    teams: dict = {}

    def rates(frame, key):
        out = {}
        for club, sub in frame.groupby(key):
            db = sub[sub.qb_dropback == 1]
            ru = sub[sub.rush == 1]
            out[club] = {
                "epa_db": round(float(db.epa.mean()), 3) if len(db) else None,
                "epa_rush": round(float(ru.epa.mean()), 3) if len(ru) else None,
                "epa_play": round(float(sub.epa.mean()), 3),
                "sr": round(float(sub.success.mean()), 3),
                "plays": int(len(sub)),
            }
        return out

    off = rates(clean, "off")
    de = rates(clean, "def")
    off_all = rates(pbp, "off")
    for club in sorted(set(off) | set(de)):
        teams[club] = {"off": off.get(club), "def": de.get(club), "off_incl_garbage": (off_all.get(club) or {}).get("epa_play")}
    # ranks (1 = best)
    for side, better_high in (("off", True), ("def", False)):
        for metric in ("epa_db", "epa_rush", "epa_play", "sr"):
            vals = [(club, (teams[club][side] or {}).get(metric)) for club in teams if teams[club].get(side)]
            vals = [v for v in vals if v[1] is not None]
            vals.sort(key=lambda kv: kv[1], reverse=better_high)
            for rank, (club, _) in enumerate(vals, 1):
                teams[club][side][metric + "_rank"] = rank
    # QB CPOE / EPA / success rate per dropback, current team only.
    # Prefer non-garbage snaps. If a passer only appeared in garbage time
    # (typical of a backup who is now starting), keep those snaps and flag them.
    def qb_agg(frame):
        db = frame[(frame.qb_dropback == 1) & frame.passer_player_name.notna()]
        return db.groupby(["off", "passer_player_name"]).agg(n=("epa", "size"), epa=("epa", "mean"), sr=("success", "mean"), cpoe=("cpoe", "mean")).reset_index()

    clean_qbs = qb_agg(clean)
    all_qbs = qb_agg(pbp)
    seen = set()
    for row in clean_qbs.sort_values("n", ascending=False).itertuples():
        if row.n < 1:
            continue
        seen.add((row.off, row.passer_player_name))
        teams.setdefault(row.off, {}).setdefault("qbs", []).append({
            "name": row.passer_player_name,
            "dropbacks": int(row.n),
            "epa_db": round(float(row.epa), 3),
            "sr": None if pd.isna(row.sr) else round(float(row.sr), 3),
            "cpoe": None if pd.isna(row.cpoe) else round(float(row.cpoe), 1),
        })
    for row in all_qbs.itertuples():
        if row.n < 1 or (row.off, row.passer_player_name) in seen:
            continue
        teams.setdefault(row.off, {}).setdefault("qbs", []).append({
            "name": row.passer_player_name,
            "dropbacks": int(row.n),
            "epa_db": round(float(row.epa), 3),
            "sr": None if pd.isna(row.sr) else round(float(row.sr), 3),
            "cpoe": None if pd.isna(row.cpoe) else round(float(row.cpoe), 1),
            "includes_garbage": True,
            "small_sample": True,
        })
    # pressure rate (PFR via nflverse): pressures / dropbacks
    pfr = _parquet(BASE + f"pfr_advstats/advstats_week_pass_{season}.parquet")
    if pfr is not None and not pfr.empty:
        pfr = pfr[pfr.game_type.astype(str) == "REG"].copy()
        pfr["team"] = pfr.team.map(_team)
        pfr["opponent"] = pfr.opponent.map(_team)
        drops_off = pbp[pbp.qb_dropback == 1].groupby("off").size()
        drops_def = pbp[pbp.qb_dropback == 1].groupby("def").size()
        allowed = pfr.groupby("team").times_pressured.sum()
        made = pfr.groupby("opponent").times_pressured.sum()
        for club in teams:
            if club in allowed and drops_off.get(club):
                teams[club]["pressure_allowed"] = round(float(allowed[club]) / float(drops_off[club]), 3)
            if club in made and drops_def.get(club):
                teams[club]["pressure_rate"] = round(float(made[club]) / float(drops_def[club]), 3)
        for side, field, high in (("pressure_rate", "pressure_rate_rank", True), ("pressure_allowed", "pressure_allowed_rank", False)):
            vals = sorted([(c, t.get(side)) for c, t in teams.items() if t.get(side) is not None], key=lambda kv: kv[1], reverse=high)
            for rank, (club, _) in enumerate(vals, 1):
                teams[club][field] = rank
        by_qb = pfr.groupby(["team", "pfr_player_name"]).times_pressured.sum()
        for club, t in teams.items():
            for qb in t.get("qbs") or []:
                hit = None
                last = qb["name"].split(".")[-1].strip().lower()
                for (tm, nm), val in by_qb.items():
                    if tm == club and nm.lower().split()[-1] == last:
                        hit = val
                if hit is not None and qb["dropbacks"]:
                    qb["pressure_rate"] = round(float(hit) / float(qb["dropbacks"]), 3)
    return teams


def publish(root: Path | None = None) -> dict:
    root = root or HERE.parent
    out_dir = root / "pwa" / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    static = _static()
    now = _ct_now()
    season = now.year if now.month >= 8 else now.year - 1
    note = {}
    try:
        practice = build_practice(season, out_dir)
    except Exception as exc:
        practice = {"players": {}, "note": f"practice skipped: {type(exc).__name__}"}
    try:
        teams = build_teams(season)
    except Exception as exc:
        teams = {}
        note["teams"] = f"skipped: {type(exc).__name__}"
    qb1 = load_qb1(root)
    if qb1:
        attach_qb1(teams, qb1)
    else:
        note["qb1"] = "week file had no verified starters; chart will be stamped after week export"
    blob = {
        "version": 48,
        "generated_ct": now.strftime("%a %b %d %I:%M %p CT"),
        "season": season,
        "skew": {k: static.get("skew", {}).get(k) for k in ("market", "rolling", "player_cv_shrink_k", "backtest", "verdict", "note")},
        "key_numbers": static.get("key_numbers"),
        "practice": {**practice, "grades": (static.get("practice") or {}).get("grades"), "backtest": {k: (static.get("practice") or {}).get(k) for k in ("test_play", "test_questionable", "verdict")}},
        "garbage_time": static.get("garbage_time"),
        "epa": {"teams": teams, "backtest": (static.get("epa") or {}).get("backtest"), "verdict": (static.get("epa") or {}).get("verdict"), "filter": "non-garbage plays (drops Q4 snaps with win probability under 5% or over 95%)", "qb1_source": "verified week starters; 2026 EPA/play, success rate and CPOE on current-team dropbacks only"},
        "notes": note,
    }
    (out_dir / "model-v48.json").write_text(json.dumps(blob, separators=(",", ":")), encoding="utf-8")
    global _PRACTICE
    _PRACTICE = practice.get("players") or {}
    return {"model_v48": True, "practice_players": len(_PRACTICE), "teams": len(teams), "week": practice.get("week"), "days": practice.get("days_logged")}
