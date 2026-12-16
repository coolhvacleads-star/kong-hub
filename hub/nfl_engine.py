[... earlier output omitted: 1300 lines, 60095 characters dropped from the start ...]
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    if p > phigh:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)


def _yard_mean(season, line, price, cv: float = 0.42) -> float:
    """Yard mean whose P(X > line) sits within 3 points of the posted over."""
    american = float(price)
    market_p = 100.0 / (american + 100.0) if american > 0 else abs(american) / (abs(american) + 100.0)
    if season is not None and float(season) > 0:
        model_p = 1.0 - _phi((float(line) - float(season)) / (cv * float(season)))
    else:
        model_p = market_p
    blended = 0.45 * model_p + 0.55 * market_p
    blended = min(max(blended, market_p - 0.03), market_p + 0.03)
    blended = min(max(blended, 0.04), 0.96)
    z = _normsinv(1.0 - blended)
    denom = 1.0 + z * cv
    if abs(denom) < 0.08:
        return float(line)
    return max(0.0, float(line) / denom)


def _td_lambda(rate: float, line, price) -> float:
    """Poisson mean whose P(X >= line+0.5) sits within 3 points of the posted over."""
    threshold = int(float(line)) + 1
    american = float(price)
    if -100.0 < american < 100.0:
        american = 100.0 if american >= 0 else -100.0  # not a real American price (e.g. an averaged -4): treat as even money
    market_p = 100.0 / (american + 100.0) if american > 0 else abs(american) / (abs(american) + 100.0)
    model_p = _poisson_sf(float(rate), threshold)
    blended = 0.45 * model_p + 0.55 * market_p
    blended = min(max(blended, market_p - 0.03), market_p + 0.03)
    return _lam_for(threshold, min(max(blended, 0.02), 0.95))


FIT_SCALE_MIN = 0.6
FIT_SCALE_MAX = 1.3


def _fit_skill(skill: list[dict], book_key: str, cal_key: str, target, total: float) -> None:
    """Give unpriced players the leftover. A posted line stays on that line."""
    if target is None or not (float(target) > 0 and total > 0):
        return
    flexible = [player for player in skill if player.get(book_key) is None and player.get(cal_key)]
    flex = sum(float(player[cal_key]) for player in flexible)
    pinned = total - flex
    if flex <= 0:
        return
    # Unpriced players absorb only a modest share of any gap; never multiply
    # a low-usage player's own rate several times over (Croskey-Merritt 8 -> 43 rec yds).
    scale = (float(target) - pinned) / flex
    scale = min(FIT_SCALE_MAX, max(FIT_SCALE_MIN, scale))
    for player in flexible:
        player[cal_key] = float(player[cal_key]) * scale


def starter_volume(qb: dict | None, att=None) -> bool:
    """True when a packed per-game attempt rate is already starter-sized."""
    if qb is None:
        return False
    if att is not None:
        return float(att) >= 15.0
    return float(qb.get("dropbacks") or 0.0) >= 80.0


def passing_priors(qb: dict, att, comp, pyd, ptd):
    """Fill missing starter passing means so a short sample cannot emit 0 TDs or a mid-40s completion rate."""
    league_att, league_cmp, league_ypa, league_tda, min_cmp = 32.0, 0.645, 7.0, 0.046, 0.55
    cmp_rt = min(0.75, max(min_cmp, float(qb.get("comp") or qb.get("qb_base_comp") or league_cmp)))
    ypa = min(8.5, max(6.0, float(qb.get("ypa") or qb.get("qb_base_ypa") or league_ypa)))
    tda = min(0.08, max(0.035, float(qb.get("ptd") or league_tda)))
    filled_comp = False
    if att is None:
        att = league_att
    att = min(42.0, max(24.0, float(att)))
    if comp is None:
        comp = att * cmp_rt
        filled_comp = True
    if pyd is None:
        pyd = att * ypa
    if ptd is None or float(ptd) < 0.15:
        ptd = min(2.2, max(1.0, att * tda))
    if filled_comp and att > 0 and float(comp) / att < min_cmp:
        comp = att * min_cmp
    return att, comp, pyd, ptd


VOLUME_FLAGS: list[dict] = []


def _flag_volume(player: dict, kind: str, value, bound, detail: str) -> None:
    row = {
        "player": player.get("name"),
        "team": player.get("team") or player.get("club"),
        "pos": player.get("pos"),
        "kind": kind,
        "value": None if value is None else round(float(value), 3),
        "bound": bound,
        "detail": detail,
    }
    VOLUME_FLAGS.append(row)
    print("volume clamp:", row["player"], kind, detail, flush=True)


def _clamp_calibrated_volume(players: list[dict], qb: dict | None) -> None:
    """Keep completion rate, yards/completion, and yards/reception in a real NFL range."""
    if qb is not None:
        att = qb.get("_cal_att")
        comp = qb.get("_cal_comp")
        pyd = qb.get("_cal_pyd")
        if att not in (None, 0) and comp is not None:
            rate = float(comp) / float(att)
            if rate < 0.55:
                _flag_volume(qb, "comp_pct", rate, 0.55, f"{comp:.1f}/{att:.1f} = {rate:.1%} below 55%")
                qb["_cal_comp"] = float(att) * 0.55
                comp = qb["_cal_comp"]
            elif rate > 0.75:
                _flag_volume(qb, "comp_pct", rate, 0.75, f"{comp:.1f}/{att:.1f} = {rate:.1%} above 75%")
                qb["_cal_comp"] = float(att) * 0.75
                comp = qb["_cal_comp"]
        if comp not in (None, 0) and pyd is not None:
            ypc = float(pyd) / float(comp)
            if ypc < 8.0:
                _flag_volume(qb, "yards_per_comp", ypc, 8.0, f"{pyd:.1f}/{comp:.1f} = {ypc:.1f} below 8")
                qb["_cal_pyd"] = float(comp) * 8.0
            elif ypc > 14.0:
                _flag_volume(qb, "yards_per_comp", ypc, 14.0, f"{pyd:.1f}/{comp:.1f} = {ypc:.1f} above 14")
                qb["_cal_pyd"] = float(comp) * 14.0
    for player in players:
        # RB receiving YPR often sits under 8; this clamp is for pass catchers.
        if player.get("pos") not in {"WR", "TE"}:
            continue
        rec = player.get("_cal_rec")
        yds = player.get("_cal_yds")
        if rec not in (None, 0) and yds is not None:
            ypr = float(yds) / float(rec)
            if ypr < 8.0:
                _flag_volume(player, "yards_per_rec", ypr, 8.0, f"{yds:.1f}/{rec:.1f} = {ypr:.1f} below 8")
                player["_cal_yds"] = float(rec) * 8.0
            elif ypr > 14.0:
                _flag_volume(player, "yards_per_rec", ypr, 14.0, f"{yds:.1f}/{rec:.1f} = {ypr:.1f} above 14")
                player["_cal_yds"] = float(rec) * 14.0



def audit_pass_volume(payload: dict) -> list[dict]:
    """Log any QB or pass-catcher means that still sit outside a real NFL range."""
    flags = []
    for player in payload.get("players") or []:
        stats = player.get("stats") or {}
        def mean(stat):
            block = stats.get(stat) or {}
            return block.get("mean")
        if player.get("pos") == "QB" and player.get("qb1"):
            att, comp, pyd = mean("pass_att"), mean("completions"), mean("pass_yds")
            if att and att > 0 and comp is not None:
                rate = float(comp) / float(att)
                if rate < 0.55 or rate > 0.75:
                    flags.append({"player": player.get("name"), "team": player.get("team"), "kind": "comp_pct", "value": round(rate, 3), "detail": f"{comp:.1f} comps / {att:.1f} att"})
            if comp and comp > 0 and pyd is not None:
                ypc = float(pyd) / float(comp)
                if ypc < 8.0 or ypc > 14.0:
                    flags.append({"player": player.get("name"), "team": player.get("team"), "kind": "yards_per_comp", "value": round(ypc, 2), "detail": f"{pyd:.1f} yds / {comp:.1f} comps"})
        if player.get("pos") in {"WR", "TE"}:
            rec, yds = mean("receptions"), mean("rec_yds")
            if rec and rec > 0 and yds is not None:
                ypr = float(yds) / float(rec)
                if ypr < 8.0 or ypr > 14.0:
                    flags.append({"player": player.get("name"), "team": player.get("team"), "kind": "yards_per_rec", "value": round(ypr, 2), "detail": f"{yds:.1f} yds / {rec:.1f} rec"})
    for row in flags:
        print("volume audit:", row["player"], row["kind"], row["detail"], "value", row["value"], flush=True)
    return flags


def _dvp(player: dict, key: str) -> float:
    try:
        return min(1.15, max(0.85, float(player.get(key) or 1.0)))
    except (TypeError, ValueError):
        return 1.0


def _set_market_means(players: list[dict], qb: dict | None) -> None:
    """Pin every listed market to the player's rate. Vacated targets already sit in _base_tgt.

    v48: receptions price off a negative binomial and yards off a gamma (backtested 2024-2026),
    and a Questionable tag scales the season rate by the practice-graded snap haircut.
    """
    from hub.model_v48 import REC_CV, practice_mult, rec_lambda, yard_center
    skill = [player for player in players if player.get("pos") in {"WR", "TE", "RB"} and player.get("status") != "out"]
    for player in skill:
        base_tgt = player.get("_base_tgt")
        if base_tgt is None:
            base_tgt = player.get("_weight")
        season_rec = player.get("rec_g")
        if season_rec is None and base_tgt is not None:
            season_rec = float(base_tgt) * max(0.45, float(player.get("catch") or 0.64)) * 0.85
        season_yds = player.get("rec_pg")
        if season_yds is None and season_rec is not None:
            season_yds = float(season_rec) * float(player.get("ypr") or player.get("_ypr") or 10.0)
        # Defense vs position: what this defense allows to his position, opponent-adjusted (0.85-1.15).
        if season_rec is not None:
            season_rec = float(season_rec) * _dvp(player, "dvp_rec")
        if season_yds is not None:
            season_yds = float(season_yds) * _dvp(player, "dvp_yds")
        haircut = practice_mult(player)
        if season_rec is not None:
            season_rec = float(season_rec) * haircut
        if season_yds is not None:
            season_yds = float(season_yds) * haircut
        rec_lams = [
            rec_lambda(float(season_rec), offer["line"], offer["over"])
            for offer in (player.get("rec_offers") or [])
            if season_rec is not None
        ]
        yard_means = [
            yard_center(season_yds, offer["line"], offer["over"], REC_CV)
            for offer in (player.get("yard_offers") or [])
        ]
        player["_cal_rec"] = sum(rec_lams) / len(rec_lams) if rec_lams else _prop_mean(season_rec, player.get("bookRecs"), abs_band=0.0)
        player["_cal_yds"] = sum(yard_means) / len(yard_means) if yard_means else _prop_mean(season_yds, player.get("bookRec"), pct_band=0.05)
        td_rate = player.get("td_pg")
        if td_rate is None:
            td_rate = float(player.get("rtd") or 0.0) + float(player.get("ptd") or 0.0)
        book = player.get("bookTd")
        model_p = 1.0 - math.exp(-max(float(td_rate or 0.0), 0.0))
        if book is not None:
            blended = 0.45 * model_p + 0.55 * float(book)
            player["_cal_any"] = min(max(blended, float(book) * 0.90), float(book) * 1.10)
        else:
            player["_cal_any"] = model_p
    if qb is None:
        return
    att = qb.get("att_pg")
    comp = qb.get("comp_pg")
    pyd = qb.get("pass_yds_pg")
    ptd = qb.get("pass_td_pg")
    # A relief-sized attempt rate is ignored; missing starter fields get shrinkage floors.
    if att is not None and float(att) < 15.0:
        att = comp = pyd = ptd = None
    att, comp, pyd, ptd = passing_priors(qb, att, comp, pyd, ptd)
    if pyd is None and att is not None:
        pyd = float(att) * float(qb.get("ypa") or 6.5)
    if pyd is not None:
        pyd = float(pyd) * _dvp(qb, "dvp_pass")
    qb_cut = practice_mult(qb)
    if qb_cut < 1.0:
        att = None if att is None else float(att) * qb_cut
        comp = None if comp is None else float(comp) * qb_cut
        pyd = None if pyd is None else float(pyd) * qb_cut
    qb["_cal_att"] = _prop_mean(att, None)
    qb["_cal_comp"] = _prop_mean(comp, qb.get("bookComp"), abs_band=0.40)
    qb["_cal_pyd"] = _prop_mean(pyd, qb.get("bookPass"), pct_band=0.05)
    line = qb.get("bookPassTd")
    price = qb.get("td_over")
    lams = []
    if ptd is not None:
        for offer in qb.get("td_offers") or []:
            lams.append(_td_lambda(float(ptd), offer["line"], offer["over"]))
    if lams:
        qb["_cal_ptd"] = sum(lams) / len(lams)
    elif line is not None and price not in (None, "") and ptd is not None:
        qb["_cal_ptd"] = _td_lambda(float(ptd), line, price)
    else:
        center = 0.85 if line is not None and float(line) <= 0.5 else line
        qb["_cal_ptd"] = _prop_mean(ptd, center, abs_band=0.25)
    skill_rec = sum(float(player.get("_cal_rec") or 0.0) for player in skill)
    skill_yds = sum(float(player.get("_cal_yds") or 0.0) for player in skill)
    if qb.get("_cal_comp") is None:
        qb["_cal_comp"] = skill_rec or None
    if qb.get("_cal_pyd") is None:
        qb["_cal_pyd"] = skill_yds or None
    if qb.get("_cal_att") is not None:
        qb["_cal_att"] = min(42.0, max(24.0, float(qb["_cal_att"])))
        # v88: fewer attempts, more yards per attempt. Completions keep their rate.
        before = float(qb["_cal_att"])
        after = max(24.0, before - float(V88["qb_att_delta"]))
        ratio = after / before
        qb["_cal_att"] = after
        if qb.get("_cal_comp") is not None:
            qb["_cal_comp"] = float(qb["_cal_comp"]) * ratio
        if qb.get("_cal_pyd") is not None:
            qb["_cal_pyd"] = float(qb["_cal_pyd"]) * ratio * float(V88["qb_ypa_mult"])
    _clamp_calibrated_volume(skill, qb)
    comp_target = qb.get("_cal_comp")
    yard_target = qb.get("_cal_pyd")
    _fit_skill(skill, "bookRecs", "_cal_rec", comp_target, skill_rec)
    _fit_skill(skill, "bookRec", "_cal_yds", yard_target, skill_yds)
    _clamp_calibrated_volume(skill, qb)


def _apportion(total: int, weights: list[float]) -> list[int]:
    if total <= 0 or not weights:
        return [0 for _ in weights]
    pool = sum(weights) or 1.0
    exact = [total * weight / pool for weight in weights]
    base = [int(value) for value in exact]
    left = total - sum(base)
    order = sorted(range(len(weights)), key=lambda index: (exact[index] - base[index], -index), reverse=True)
    for index in order[:left]:
        base[index] += 1
    return base


def _set_touchdowns(players: list[dict], implied: float) -> None:
    """Rush and receiving touchdowns from each player's own rate, then the anytime price."""
    import math
    scale = _clamp(float(implied) / 22.5, 0.72, 1.35)
    live = []
    for player in players:
        if player.get("status") == "out":
            player["_lam_rtd"] = 0.0
            player["_lam_ctd"] = 0.0
            continue
        carries = float(player.get("_gadget") or 0.0)
        if carries <= 0 and player.get("pos") == "QB":
            carries = float(player.get("qb_rush_pg") or 0.0)
        recs = player.get("_cal_rec")
        if recs is None:
            recs = player.get("rec_g") or 0.0
        if player.get("pos") == "QB":
            recs = 0.0
        rush_per = player.get("rush_td_per")
        if rush_per is None:
            rush_per = player.get("rtd") or 0.0
        rec_per = player.get("rec_td_per")
        if rec_per is None:
            rec_per = player.get("ptd") or 0.0
        player["_lam_rtd"] = max(0.0, carries * float(rush_per) * scale) * _zone_td_mult(player, "car")
        player["_lam_ctd"] = max(0.0, float(recs) * float(rec_per) * scale) * _zone_td_mult(player, "tgt")
        live.append(player)
    total = sum(float(player["_lam_rtd"]) + float(player["_lam_ctd"]) for player in live)
    target = max(0.8, float(implied) / 7.0)
    if total > 0:
        factor = _clamp(target / total, 0.45, 1.7)
        for player in live:
            player["_lam_rtd"] = float(player["_lam_rtd"]) * factor
            player["_lam_ctd"] = float(player["_lam_ctd"]) * factor
    for player in live:
        _anchor_anytime(player)


def _anchor_anytime(player: dict) -> None:
    import math
    rush = float(player.get("_lam_rtd") or 0.0)
    rec = float(player.get("_lam_ctd") or 0.0)
    have = rush + rec
    model = 1.0 - math.exp(-have) if have > 0 else 0.0
    price = player.get("any_yes")
    if price not in (None, ""):
        american = float(price)
        market = 100.0 / (american + 100.0) if american > 0 else abs(american) / (abs(american) + 100.0)
    elif player.get("bookTd") is not None:
        market = float(player["bookTd"])
    else:
        # No book price: lift the raw model before it is used (v88).
        if have > 0:
            factor = -math.log(max(1e-6, 1.0 - v88_td(model, player.get("pos")))) / have
            player["_lam_rtd"] = rush * factor
            player["_lam_ctd"] = rec * factor
        return
    blended = 0.45 * model + 0.55 * market
    blended = min(max(blended, market - 0.03), market + 0.03)
    blended = v88_td(blended, player.get("pos"))
    # Week 9: anytime yes of +150 or longer hit well below the price. Do not publish a probability above that price.
    if price not in (None, "") and float(price) >= 150:
        blended = min(blended, market)
    blended = min(max(blended, 0.005), 0.85)
    want = -math.log(max(1e-6, 1.0 - blended))
    if have <= 0:
        if player.get("pos") == "QB":
            player["_lam_rtd"] = want
            player["_lam_ctd"] = 0.0
        elif player.get("pos") == "RB":
            player["_lam_rtd"] = want * 0.72
            player["_lam_ctd"] = want * 0.28
        else:
            player["_lam_rtd"] = want * 0.08
            player["_lam_ctd"] = want * 0.92
        return
    factor = want / have
    player["_lam_rtd"] = rush * factor
    player["_lam_ctd"] = rec * factor


def _redraw_markets(side: dict, rng, trials: int, team_pass: list[float], own_score=None, opp_score=None, favored_by=None, total=None, snap_volume: bool = True) -> None:
    """Replace pass and receiving boxes with draws centered on each player's own rate."""
    from hub.nfl_volume import draw_frac, expected_frac, scale_trial
    from hub.model_v48 import ATT_R, CAR_R, COMP_R, PASS_CV, REC_CV, REC_R, RUSH_CV, nb_draw, skew_yards
    import math
    players = side.get("players") or []
    qb = side.get("qb")
    skill = [player for player in players if player.get("_cal_rec") is not None or player.get("_cal_yds") is not None]
    if qb is None and not skill:
        return
    own_pass = qb is not None and (qb.get("_cal_comp") is not None or qb.get("_cal_pyd") is not None)
    backs = [player for player in players if player.get("pos") == "RB" and float(player.get("_gadget") or 0.0) > 0]
    for trial in range(trials):
        for player in backs:
            carries = nb_draw(rng, float(player["_gadget"]), CAR_R)
            yards = skew_yards(rng, float(player["_gadget"]) * float(player.get("_ypc") or 4.4), RUSH_CV, align="mean")
            player["box"]["car"][trial] = float(carries)
            player["box"]["ryd"][trial] = yards
        caught = 0
        gained = 0.0
        for player in skill:
            rec_mean = float(player.get("_cal_rec") or 0.0)
            count = nb_draw(rng, rec_mean, REC_R)
            yard_mean = float(player.get("_cal_yds") or 0.0)
            yards = skew_yards(rng, yard_mean, REC_CV)
            player["box"]["rec"][trial] = float(count)
            player["box"]["cyd"][trial] = yards
            player["box"]["tgt"][trial] = float(_poisson(rng, max(rec_mean / 0.62, count)))
            player["box"]["rtd"][trial] = float(_poisson(rng, float(player.get("_lam_rtd") or 0.0)))
            player["box"]["ctd"][trial] = float(_poisson(rng, float(player.get("_lam_ctd") or 0.0)))
            caught += count
            gained += yards
        if qb is None:
            continue
        qb["box"]["rtd"][trial] = float(_poisson(rng, float(qb.get("_lam_rtd") or 0.0)))
        if own_pass:
            qb["box"]["comp"][trial] = float(nb_draw(rng, float(qb.get("_cal_comp") or caught), COMP_R))
            qb["box"]["pyd"][trial] = skew_yards(rng, float(qb.get("_cal_pyd") or gained), PASS_CV, 700.0)
        else:
            qb["box"]["comp"][trial] = float(caught)
            qb["box"]["pyd"][trial] = gained
        att = qb.get("_cal_att")
        if att is None:
            qb["box"]["att"][trial] = float(max(qb["box"]["att"][trial], qb["box"]["comp"][trial]))
        else:
            # Draw the misses on top of the completions so the mean stays on the attempts line.
            gap = max(0.5, float(att) - float(qb.get("_cal_comp") or 0.0))
            qb["box"]["att"][trial] = float(int(qb["box"]["comp"][trial]) + nb_draw(rng, gap, ATT_R / 2.5))
        ptd = qb.get("_cal_ptd")
        # Keep the drive-loop total when no prior exists. Never force a starter to 0 TDs.
        if ptd is not None:
            qb["box"]["ptd"][trial] = float(_poisson(rng, float(ptd)))
        if snap_volume:
            margin = None if own_score is None or opp_score is None else float(own_score[trial]) - float(opp_score[trial])
            from hub.role_cap import apply_script_trial
            apply_script_trial(players, qb, trial, margin, favored_by)
            fracs = {}
            expected = {}
            for player in players:
                fracs[id(player)] = draw_frac(player, rng, margin=margin, favored_by=favored_by, total=total, typical=player.get("snap_pct"))
                expected[id(player)] = expected_frac(player.get("pos"), favored_by, total)
            scale_trial(players, fracs, trial, qb=qb, expected=expected)
        from hub.role_cap import clamp_depth_trial
        clamp_depth_trial(players, trial)
        if qb is not None and own_pass:
            from hub.sim_guard import SKILL, reconcile_receiving_trial
            reconcile_receiving_trial([player for player in skill if player.get("pos") in SKILL], qb, trial, rng)
        team_pass[trial] = qb["box"]["pyd"][trial] if qb and qb.get("box") and qb["box"].get("pyd") else team_pass[trial]


# Gaussian-copula loadings. pass, margin, total, compete, player, noise.
# Tuned so simulated Pearson matches nflverse 2021-2025 within about 0.05.
# Marginals are only reordered, never resampled.
COUPLE_W = {
    "qb_pyd": (1.05, 0.28, 0.62, 0.00, 0.00, 0.48),
    "qb_att": (0.95, 0.10, 0.25, 0.00, 0.00, 0.55),
    "qb_comp": (1.00, 0.16, 0.30, 0.00, 0.00, 0.45),
    "qb_ptd": (0.70, 0.12, 0.35, 0.00, 0.00, 0.70),
    "wr1_yds": (0.82, 0.16, 0.34, 0.78, 0.95, 0.62),
    "wr1_rec": (0.66, 0.10, 0.26, 0.48, 0.95, 0.72),
    "wr2_yds": (0.74, 0.12, 0.30, -0.82, 0.95, 0.62),
    "wr2_rec": (0.48, 0.06, 0.14, -0.50, 0.95, 0.84),
    "te_yds": (0.48, 0.09, 0.20, 0.08, 0.95, 0.80),
    "te_rec": (0.38, 0.07, 0.15, 0.05, 0.95, 0.84),
    "rb_rush": (-0.16, 0.32, 0.00, 0.00, 0.00, 0.94),
    "rb_rec_yds": (0.48, 0.06, 0.18, 0.00, 0.90, 0.70),
    "rb_rec": (0.40, 0.04, 0.14, 0.00, 0.90, 0.78),
    "other_yds": (0.40, 0.06, 0.16, 0.00, 0.85, 0.75),
    "other_rec": (0.32, 0.04, 0.12, 0.00, 0.85, 0.82),
}
EMPIRICAL_CORR = {
    "qb_wr1_yds": 0.498,
    "qb_wr1_rec": 0.404,
    "qb_wr2_yds": 0.433,
    "qb_wr2_rec": 0.339,
    "qb_te_yds": 0.353,
    "qb_te_rec": 0.284,
    "qb_rb_rush": -0.090,
    "opp_qb": 0.146,
    "wr_wr_yds": 0.037,
    "wr_wr_rec": 0.078,
    "same_rec_yds": 0.777,
    "rb_margin": 0.314,
    "qb_margin": 0.184,
}


def _gauss(rng) -> float:
    u = max(1e-12, rng())
    v = rng()
    return math.sqrt(-2.0 * math.log(u)) * math.cos(math.tau * v)


def _standard(values: list[float]) -> list[float]:
    n = len(values)
    if not n:
        return []
    mean = sum(values) / n
    var = sum((value - mean) ** 2 for value in values) / n
    sd = math.sqrt(var)
    if sd < 1e-9:
        return [0.0] * n
    return [(value - mean) / sd for value in values]


def _reorder(series: list[float], latent: list[float]) -> None:
    if max(series) - min(series) < 1e-9:
        return
    order = sorted(range(len(series)), key=lambda index: (latent[index], index))
    ranked = sorted(series)
    paired = [0.0] * len(series)
    for rank, index in enumerate(order):
        paired[index] = ranked[rank]
    series[:] = paired


def _mix(n: int, parts: list[tuple[float, list[float]]]) -> list[float]:
    out = [0.0] * n
    for weight, vector in parts:
        if not weight:
            continue
        for index in range(n):
            out[index] += weight * vector[index]
    return out


def _noise(rng, n: int) -> list[float]:
    return [_gauss(rng) for _ in range(n)]


def _roles(side: dict) -> tuple[list[dict], list[dict], list[dict]]:
    def live(pos: str) -> list[dict]:
        group = [player for player in side["players"] if player.get("pos") == pos and player.get("status") != "out"]
        group.sort(key=lambda player: player.get("depth") if player.get("depth") is not None else 99)
        return group
    return live("WR"), live("TE"), live("RB")


def _couple_side(side: dict, margin: list[float], total: list[float], rng) -> None:
    n = len(margin)
    if n < 8:
        return
    volume = _noise(rng, n)
    compete = _noise(rng, n)
    players = {}
    for player in side["players"]:
        players[id(player)] = _noise(rng, n)

    def latent(kind: str, player: dict) -> list[float]:
        w = COUPLE_W[kind]
        return _mix(n, (
            (w[0], volume),
            (w[1], margin),
            (w[2], total),
            (w[3], compete),
            (w[4], players[id(player)]),
            (w[5], _noise(rng, n)),
        ))

    qb = side.get("qb")
    if qb is not None:
        for key, kind in (("pyd", "qb_pyd"), ("att", "qb_att"), ("comp", "qb_comp"), ("ptd", "qb_ptd")):
            _reorder(qb["box"][key], latent(kind, qb))
    wrs, tes, rbs = _roles(side)
    assigned = set()
    for index, player in enumerate(wrs[:2]):
        kind = "wr1" if index == 0 else "wr2"
        _reorder(player["box"]["cyd"], latent(kind + "_yds", player))
        _reorder(player["box"]["rec"], latent(kind + "_rec", player))
        assigned.add(id(player))
    if tes:
        _reorder(tes[0]["box"]["cyd"], latent("te_yds", tes[0]))
        _reorder(tes[0]["box"]["rec"], latent("te_rec", tes[0]))
        assigned.add(id(tes[0]))
    if rbs:
        _reorder(rbs[0]["box"]["ryd"], latent("rb_rush", rbs[0]))
        _reorder(rbs[0]["box"]["cyd"], latent("rb_rec_yds", rbs[0]))
        _reorder(rbs[0]["box"]["rec"], latent("rb_rec", rbs[0]))
        assigned.add(id(rbs[0]))
    for player in side["players"]:
        if id(player) in assigned or player is qb:
            continue
        if player.get("pos") not in {"WR", "TE", "RB"}:
            continue
        _reorder(player["box"]["cyd"], latent("other_yds", player))
        _reorder(player["box"]["rec"], latent("other_rec", player))


def _couple_game(away: dict, home: dict, score_away: list[float], score_home: list[float], rng) -> None:
    n = len(score_away)
    if n < 8:
        return
    total = _standard([score_away[index] + score_home[index] for index in range(n)])
    margin = _standard([score_home[index] - score_away[index] for index in range(n)])
    _couple_side(away, [-value for value in margin], total, rng)
    _couple_side(home, margin, total, rng)


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 8 or n != len(ys):
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx < 1e-9 or dy < 1e-9:
        return None
    return num / (dx * dy)


def _side_corr(side: dict, margin: list[float]) -> dict[str, float]:
    found = {}
    qb = side.get("qb")
    wrs, tes, rbs = _roles(side)
    if qb is not None and wrs:
        found["qb_wr1_yds"] = _pearson(qb["box"]["pyd"], wrs[0]["box"]["cyd"])
        found["qb_wr1_rec"] = _pearson(qb["box"]["pyd"], wrs[0]["box"]["rec"])
        found["same_rec_yds"] = _pearson(wrs[0]["box"]["rec"], wrs[0]["box"]["cyd"])
    if qb is not None and len(wrs) > 1:
        found["qb_wr2_yds"] = _pearson(qb["box"]["pyd"], wrs[1]["box"]["cyd"])
        found["qb_wr2_rec"] = _pearson(qb["box"]["pyd"], wrs[1]["box"]["rec"])
        found["wr_wr_yds"] = _pearson(wrs[0]["box"]["cyd"], wrs[1]["box"]["cyd"])
        found["wr_wr_rec"] = _pearson(wrs[0]["box"]["rec"], wrs[1]["box"]["rec"])
    if qb is not None and tes:
        found["qb_te_yds"] = _pearson(qb["box"]["pyd"], tes[0]["box"]["cyd"])
        found["qb_te_rec"] = _pearson(qb["box"]["pyd"], tes[0]["box"]["rec"])
    if qb is not None and rbs:
        found["qb_rb_rush"] = _pearson(qb["box"]["pyd"], rbs[0]["box"]["ryd"])
        found["rb_margin"] = _pearson(rbs[0]["box"]["ryd"], margin)
    if qb is not None:
        found["qb_margin"] = _pearson(qb["box"]["pyd"], margin)
    return {key: value for key, value in found.items() if value is not None}


def _measured_corr(away: dict, home: dict, score_away: list[float], score_home: list[float]) -> dict[str, float]:
    margin = _standard([score_home[index] - score_away[index] for index in range(len(score_away))])
    buckets: dict[str, list[float]] = {}
    for side, own in ((away, [-value for value in margin]), (home, margin)):
        for key, value in _side_corr(side, own).items():
            buckets.setdefault(key, []).append(value)
    away_qb = away.get("qb")
    home_qb = home.get("qb")
    if away_qb is not None and home_qb is not None:
        opp = _pearson(away_qb["box"]["pyd"], home_qb["box"]["pyd"])
        if opp is not None:
            buckets["opp_qb"] = [opp]
    return {key: round(sum(values) / len(values), 3) for key, values in buckets.items() if values}


def _add_gadget_carries(players: list[dict], rng, trials: int) -> None:
    """Season rush rate for receivers, drawn on top of the RB carry pool."""
    for player in players:
        rate = float(player.get("_gadget") or 0.0)
        if rate <= 0:
            continue
        ypc = float(player.get("_ypc") or player.get("ypc") or 4.2)
        box = player["box"]
        for trial in range(trials):
            count = _poisson(rng, rate)
            for _draw in range(count):
                box["car"][trial] += 1.0
                box["ryd"][trial] += _lognorm(rng, max(2.5, ypc))


def _shrink_touchdowns(players: list[dict], rng) -> None:
    """Pull each priced player's anytime rate 58 percent of the way to the no-vig book."""
    for player in players:
        market = player.get("bookTd")
        if market is None:
            continue
        rtd = player["box"]["rtd"]
        ctd = player["box"]["ctd"]
        scored = [index for index, rush in enumerate(rtd) if rush + ctd[index] >= 1]
        model = len(scored) / len(rtd) if rtd else 0.0
        target = _clamp(0.42 * model + 0.58 * float(market), 0.0, 0.85)
        if model <= 0 or abs(target - model) < 0.015:
            continue
        if target < model:
            keep = target / model
            for index in scored:
                if rng() > keep:
                    if rtd[index] >= ctd[index]:
                        rtd[index] = 0.0
                    else:
                        ctd[index] = 0.0
            continue
        quiet = [index for index in range(len(rtd)) if rtd[index] + ctd[index] < 1]
        if not quiet:
            continue
        rate = min(1.0, (target - model) / (len(quiet) / len(rtd)))
        for index in quiet:
            if rng() < rate:
                if player.get("pos") == "RB":
                    rtd[index] = 1.0
                else:
                    ctd[index] = 1.0


def _concentrate(players: list[dict]) -> None:
    """Keep the skill rotation. Bench players do not get a floor share."""
    windows = {"WR": 4, "TE": 2, "RB": 3, "QB": 2}
    for pos, keep in windows.items():
        group = sorted([player for player in players if player["pos"] == pos], key=lambda player: player["depth"])
        active = [player for player in group if player["status"] != "out"]
        for player in active[keep:]:
            if pos == "WR" and player.get("kept_extra"):
                continue  # ESPN-active WR kept past the 4-WR cut keeps his own route/target share
            player["route_pct"] = 0.0
            player["tprr"] = 0.0
            player["target"] = 0.0
            if pos != "QB":
                player["carry"] = 0.0 if pos != "RB" or player["depth"] >= 3 else player.get("carry") or 0.0
            if pos == "RB" and active.index(player) >= 3:
                player["carry"] = 0.0
        for player in active[keep:]:
            if pos == "RB":
                player["carry"] = 0.0


def _shape_carries(players: list[dict]) -> None:
    """Cap the lead back. Receiver rushes stay on their own season rate."""
    from hub.nfl_sim import park_skill_carries
    park_skill_carries(players)
    backs = [player for player in players if player["pos"] == "RB" and player["status"] != "out"]
    backs.sort(key=lambda player: player["depth"])
    if not backs:
        return
    if sum(player["_carry"] for player in backs) <= 0:
        backs[0]["_carry"] = 0.68
    for quarterback in players:
        if quarterback["pos"] == "QB":
            quarterback["_carry"] = 0.0
    from hub.nfl_sim import cap_rush_share, apply_qb_rush
    cap_rush_share(players)
    apply_qb_rush(players)


def _lift_alpha(catchers: list[dict]) -> None:
    total = sum(player["_weight"] for player in catchers)
    if total <= 0:
        return
    for player in catchers:
        if player["pos"] != "WR" or player["depth"] != 0 or float(player.get("route_pct") or 0) < 0.85:
            continue
        share = player["_weight"] / total
        target = min(0.32, max(0.26, share))
        others = total - player["_weight"]
        if others <= 0 or target >= 0.95:
            continue
        player["_weight"] = target * others / (1.0 - target)
        total = others + player["_weight"]


def _promote(players: list[dict]) -> None:
    for pos in ("QB", "RB", "WR", "TE"):
        group = [player for player in players if player["pos"] == pos]
        active = [player for player in group if player["status"] != "out"]
        if not active:
            continue
        for key, cap in (("carry", 0.72), ("target", 0.45), ("route_pct", 0.96)):
            pool = sum(float(player.get(key) or 0.0) for player in group)
            if pool <= 0:
                continue
            weights = [max(float(player.get(key) or 0.0), 0.01) for player in active]
            total = sum(weights)
            raw = [pool * weight / total for weight in weights]
            for _ in range(3):
                overflow = 0.0
                room = []
                for index, value in enumerate(raw):
                    if value > cap:
                        overflow += value - cap
                        raw[index] = cap
                    else:
                        room.append(index)
                if overflow <= 0 or not room:
                    break
                room_sum = sum(raw[index] for index in room) or 1.0
                for index in room:
                    raw[index] += overflow * raw[index] / room_sum
            for index, player in enumerate(active):
                player[key] = raw[index]


def _unit(players: list[dict], key: str, count: int, fallback):
    live = [player for player in players if not _is_out(player) and player.get(key) is not None]
    live.sort(key=lambda player: player.get("depth") if player.get("depth") is not None else 99)
    live = live[:count]
    if not live:
        return None if fallback is None else float(fallback)
    return sum(float(player[key]) for player in live) / len(live)


_BOX = {
    "pass_yds": "pyd",
    "pass_td": "ptd",
    "completions": "comp",
    "pass_att": "att",
    "interceptions": "int",
    "rush_yds": "ryd",
    "rush_att": "car",
    "rush_td": "rtd",
    "receptions": "rec",
    "rec_yds": "cyd",
    "rec_td": "ctd",
}


def _leg_hits(away: dict, home: dict, legs: list[dict], trials: int) -> tuple[dict[str, int], dict[str, list[float]]]:
    """Bitset and raw values per leg. Same index is the same simulated game. A missing player is omitted."""
    by_team = {}
    for side in (away, home):
        team = side.get("team")
        for player in side.get("players") or []:
            by_team[(team, player.get("name"))] = player
    hits = {}
    values_out = {}
    for leg in legs:
        player = by_team.get((leg.get("team"), leg.get("name") or leg.get("player")))
        if player is None:
            continue
        box = player.get("box") or {}
        stat = leg.get("stat")
        side = leg.get("side") or "over"
        line = float(leg.get("line") or 0.5)
        bits = 0
        series = []
        for index in range(trials):
            if stat == "anytime_td":
                value = float((box.get("rtd") or [0.0] * trials)[index]) + float((box.get("ctd") or [0.0] * trials)[index])
                won = value >= 1.0
            else:
                key = _BOX.get(stat)
                if key is None or key not in box:
                    value = 0.0
                    won = False
                else:
                    value = float(box[key][index])
                    won = value < line if side == "under" else value > line
            series.append(value)
            if won:
                bits |= 1 << index
        hits[leg["id"]] = bits
        values_out[leg["id"]] = series
    return hits, values_out


def _pack(side: dict, score: list[float], team_pass: list[float], team_rush: list[float]) -> dict:
    def pack_player(player: dict) -> dict:
        box = player["box"]
        anytime = [1.0 if box["rtd"][i] + box["ctd"][i] >= 1 else 0.0 for i in range(len(score))]
        return {
            "name": player["name"],
            "pos": player["pos"],
            "depth": player["depth"],
            "comp": _mean(box["comp"]),
            "att": _mean(box["att"]),
            "passYds": _mean(box["pyd"]),
            "passTd": _mean(box["ptd"]),
            "int": _mean(box["int"]),
            "carries": _mean(box["car"]),
            "rushYds": _mean(box["ryd"]),
            "rushTd": _mean(box["rtd"]),
            "targets": _mean(box["tgt"]),
            "rec": _mean(box["rec"]),
            "recYds": _mean(box["cyd"]),
            "recTd": _mean(box["ctd"]),
            "anytime": _mean(anytime),
            "q": {
                "pass_yds": _curve(box["pyd"]),
                "pass_td": _curve(box["ptd"]),
                "completions": _curve(box["comp"]),
                "pass_att": _curve(box["att"]),
                "interceptions": _curve(box["int"]),
                "rush_yds": _curve(box["ryd"]),
                "rush_att": _curve(box["car"]),
                "rush_td": _curve(box["rtd"]),
                "rec_yds": _curve(box["cyd"]),
                "rec_td": _curve(box["ctd"]),
                "receptions": _curve(box["rec"]),
                "rush_rec_yds": _curve([box["ryd"][i] + box["cyd"][i] for i in range(len(score))]),
                "anytime_td": _curve(anytime),
            },
            "splits": player.get("splits"),
            "role": player.get("role"),
            "slot_rate": player.get("slot_rate"),
            "adot": player.get("adot"),
            "usage_flag": player.get("usage_flag"),
            "usage_reason": player.get("usage_reason"),
            "usage_cap": player.get("usage_cap"),
            "role_carries": player.get("role_carries"),
            "role_targets": player.get("role_targets"),
            "role_n": player.get("role_n"),
        }
    return {
        "score": _mean(score),
        "passYds": _mean(team_pass),
        "rushYds": sum(_mean(player["box"]["ryd"]) for player in side["players"]),
        "players": [pack_player(player) for player in side["players"]],
    }


def _mean(values: list[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def _curve(values: list[float]) -> list[float]:
    ordered = sorted(values)
    if not ordered:
        return [0.0] * 101
    last = len(ordered) - 1
    return [round(ordered[min(last, max(0, round(step / 100 * last)))], 2) for step in range(101)]


def _pick(rng, players: list[dict], key: str) -> dict:
    total = sum(max(player[key], 0.001) for player in players)
    mark = rng() * total
    for player in players:
        mark -= max(player[key], 0.001)
        if mark <= 0:
            return player
    return players[-1]


def _lognorm(rng, mean: float) -> float:
    target = mean / YARD_MEAN_FIX
    mu = math.log(target) - 0.5 * YARD_SIGMA * YARD_SIGMA
    u1 = max(rng(), 1e-12)
    u2 = rng()
    z = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
    yards = math.exp(mu + YARD_SIGMA * z)
    if rng() < EXPLOSIVE_P:
        yards *= EXPLOSIVE_MULT
    return yards


def _negbin(rng, mean: float) -> int:
    scale = mean / 4.0
    gamma = 0.0
    for _ in range(4):
        gamma += -math.log(max(rng(), 1e-12)) * scale
    return _poisson(rng, gamma)


def _poisson(rng, mean: float) -> int:
    if mean <= 0:
        return 0
    limit = math.exp(-mean)
    count = 0
    product = 1.0
    while product > limit and count < 40:
        count += 1
        product *= rng()
    return count - 1


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _u32(value: int) -> int:
    return value & 0xFFFFFFFF


def _i32(value: int) -> int:
    value &= 0xFFFFFFFF
    if value >= 0x80000000:
        return value - 0x100000000
    return value


def mulberry32(seed: int):
    state = _i32(int(seed))

    def rng() -> float:
        nonlocal state
        state = _i32(state + 0x6D2B79F5)
        mixed = _i32(_imul(state ^ _u32(state) >> 15, _i32(1 | state)))
        mixed = _i32(_i32(mixed + _imul(mixed ^ (_u32(mixed) >> 7), _i32(61 | mixed))) ^ mixed)
        return (_u32(mixed) ^ (_u32(mixed) >> 14)) / 4294967296

    return rng


def _imul(left: int, right: int) -> int:
    return _i32(_i32(left) * _i32(right))
