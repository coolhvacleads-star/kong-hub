/* Same matchup draws as hub/nfl_engine.py. Lognormal yards, route x TPRR targets. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  root.KongSim = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  const TD_BASE = 0.211;
  const TD_EPA = 0.35;
  const FG_RATE = 0.135;
  const EXPLOSIVE_P = 0.08;
  const EXPLOSIVE_MULT = 2.15;
  const YARD_SIGMA = 0.55;
  const YARD_MEAN_FIX = 1 + EXPLOSIVE_P * (EXPLOSIVE_MULT - 1);

  // v88 calibration from the 2026 Week 9-13 backtest. Same numbers as hub/v88.py.
  const V88 = {
    qb_att_delta: 1.5, qb_ypa_mult: 1.035,
    te_target: 0.94, rb_target: 0.96, te_ypr: 0.92, rb_ypr: 0.95,
    td_a: { QB: 0.9, RB: 0.15, WR: 0.8, TE: 0.6 }, td_cap: 0.9,
    max_w: { pass_yds: 0.30, completions: 0.50, pass_td: 0.60, rush_yds: 0.15, receptions: 0.20, rec_yds: 0.30, rush_rec_yds: 0.20, rush_att: 0.40, pass_att: 0.40 },
    p_cap: 0.62
  };
  function v88Td(prob, pos) {
    const a = V88.td_a[pos] != null ? V88.td_a[pos] : 0.5;
    const p = Math.max(0, +prob);
    return Math.min(V88.td_cap, p * (1 + a * (1 - p)));
  }

  function mulberry32(seed) {
    let a = seed | 0;
    return function () {
      a = (a + 0x6d2b79f5) | 0;
      let mixed = Math.imul(a ^ (a >>> 15), 1 | a) | 0;
      mixed = (((mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) | 0) ^ mixed) | 0;
      return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296;
    };
  }

  function clamp(value, low, high) {
    return Math.max(low, Math.min(high, value));
  }

  function poisson(rng, mean) {
    if (mean <= 0) return 0;
    const limit = Math.exp(-mean);
    let count = 0;
    let product = 1;
    while (product > limit && count < 40) {
      count += 1;
      product *= rng();
    }
    return count - 1;
  }

  function negbin(rng, mean) {
    const scale = mean / 4;
    let gamma = 0;
    for (let i = 0; i < 4; i++) gamma += -Math.log(Math.max(rng(), 1e-12)) * scale;
    return poisson(rng, gamma);
  }

  /* v48 skewed prop draws (mirrors hub/model_v48.py): NB counts, gamma yards, median kept on center. */
  const REC_R = 10, CAR_R = 6, ATT_R = 16, COMP_R = 16, REC_CV = 0.85, RUSH_CV = 0.75, PASS_CV = 0.35;

  function stdNormal(rng) {
    const u1 = Math.max(rng(), 1e-12);
    const u2 = rng();
    return Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
  }

  function gammaP(shape, x) {
    if (x <= 0) return 0;
    if (x < shape + 1) {
      let term = 1 / shape;
      let total = term;
      for (let k = 1; k < 500; k++) {
        term *= x / (shape + k);
        total += term;
        if (Math.abs(term) < Math.abs(total) * 1e-13) break;
      }
      return Math.min(1, total * Math.exp(-x + shape * Math.log(x) - lgamma(shape)));
    }
    const tiny = 1e-300;
    let b = x + 1 - shape;
    let c = 1 / tiny;
    let d = 1 / b;
    let h = d;
    for (let i = 1; i < 500; i++) {
      const an = -i * (i - shape);
      b += 2;
      d = an * d + b;
      if (Math.abs(d) < tiny) d = tiny;
      c = b + an / c;
      if (Math.abs(c) < tiny) c = tiny;
      d = 1 / d;
      const delta = d * c;
      h *= delta;
      if (Math.abs(delta - 1) < 1e-13) break;
    }
    return Math.max(0, 1 - h * Math.exp(-x + shape * Math.log(x) - lgamma(shape)));
  }

  function lgamma(z) {
    const g = 7;
    const coef = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
    if (z < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * z)) - lgamma(1 - z);
    z -= 1;
    let x = coef[0];
    for (let i = 1; i < g + 2; i++) x += coef[i] / (z + i);
    const t = z + g + 0.5;
    return 0.5 * Math.log(2 * Math.PI) + (z + 0.5) * Math.log(t) - t + Math.log(x);
  }

  const QCACHE = {};
  function gammaQuantileUnit(k, p) {
    const key = k.toFixed(6) + "|" + p.toFixed(6);
    if (QCACHE[key] != null) return QCACHE[key];
    let lo = 0, hi = 1;
    while (gammaP(k, k * hi) < p && hi < 64) hi *= 2;
    for (let i = 0; i < 70; i++) {
      const mid = 0.5 * (lo + hi);
      if (gammaP(k, k * mid) < p) lo = mid; else hi = mid;
    }
    QCACHE[key] = 0.5 * (lo + hi);
    return QCACHE[key];
  }

  function gammaSfMean(x, mean, cv) {
    if (mean <= 0) return 0;
    const k = 1 / (cv * cv);
    return 1 - gammaP(k, k * Math.max(x, 0) / mean);
  }

  function gammaUnit(rng, k) {
    const k0 = k;
    let boost = 1;
    if (k < 1) { boost = Math.pow(Math.max(rng(), 1e-12), 1 / k); k += 1; }
    const d = k - 1 / 3;
    const c = 1 / Math.sqrt(9 * d);
    for (let i = 0; i < 64; i++) {
      const x = stdNormal(rng);
      let v = 1 + c * x;
      if (v <= 0) continue;
      v = v * v * v;
      const u = Math.max(rng(), 1e-12);
      if (Math.log(u) < 0.5 * x * x + d - d * v + d * Math.log(v)) return d * v * boost / k0;
    }
    return 1;
  }

  function poissonBig(rng, mean) {
    if (mean <= 0) return 0;
    if (mean >= 30) return Math.max(0, Math.round(mean + Math.sqrt(mean) * stdNormal(rng)));
    const limit = Math.exp(-mean);
    let count = 0;
    let product = 1;
    while (product > limit && count < 120) { count += 1; product *= rng(); }
    return count - 1;
  }

  function nbDraw(rng, mean, r) {
    if (mean <= 0) return 0;
    return poissonBig(rng, mean * gammaUnit(rng, r));
  }

  function skewYards(rng, center, cv, cap, align) {
    if (center <= 0) return 0;
    const k = 1 / (cv * cv);
    const unit = gammaUnit(rng, k);
    const denom = align === "mean" ? 1 : gammaQuantileUnit(k, 0.5);
    return Math.min(cap || 260, center * unit / denom);
  }

  function nbSf(mean, r, threshold) {
    if (threshold <= 0) return 1;
    if (mean <= 0) return 0;
    const p = r / (r + mean);
    const lp = Math.log(p), lq = Math.log(1 - p);
    let total = 0;
    for (let k = 0; k < threshold; k++) total += Math.exp(lgamma(k + r) - lgamma(k + 1) - lgamma(r) + r * lp + k * lq);
    return Math.max(0, Math.min(1, 1 - total));
  }

  function nbMeanFor(threshold, probability, r) {
    let lo = 0.02, hi = 40;
    for (let i = 0; i < 40; i++) {
      const mid = 0.5 * (lo + hi);
      if (nbSf(mid, r, threshold) > probability) hi = mid; else lo = mid;
    }
    return 0.5 * (lo + hi);
  }

  function marketProb(price) {
    const american = +price;
    return american > 0 ? 100 / (american + 100) : Math.abs(american) / (Math.abs(american) + 100);
  }

  function yardCenter(season, line, price, cv) {
    cv = cv || REC_CV;
    const marketP = marketProb(price);
    const modelP = season != null && +season > 0 ? gammaSfMean(+line, +season, cv) : marketP;
    let blended = 0.45 * modelP + 0.55 * marketP;
    blended = Math.min(Math.max(blended, marketP - 0.03), marketP + 0.03);
    blended = Math.min(Math.max(blended, 0.04), 0.96);
    const k = 1 / (cv * cv);
    const q = gammaQuantileUnit(k, 1 - blended);
    if (q <= 0) return +line;
    return Math.max(0, +line * gammaQuantileUnit(k, 0.5) / q);
  }

  function recLambda(rate, line, price) {
    const threshold = Math.floor(+line) + 1;
    const marketP = marketProb(price);
    const modelP = nbSf(+rate, REC_R, threshold);
    let blended = 0.45 * modelP + 0.55 * marketP;
    blended = Math.min(Math.max(blended, marketP - 0.03), marketP + 0.03);
    return nbMeanFor(threshold, Math.min(Math.max(blended, 0.02), 0.95), REC_R);
  }

  function practiceMult(player) {
    const blob = player && player.practice;
    if (!blob || blob.status !== "Questionable") return 1;
    const mult = +blob.snap_mult;
    return Number.isFinite(mult) ? Math.max(0.85, Math.min(1, mult)) : 1;
  }

  function applyPracticeUsage(player) {
    const mult = practiceMult(player);
    if (mult >= 0.999) return;
    player.target = (+player.target || 0) * mult;
    player.carry = (+player.carry || 0) * mult;
    if (player.route_pct != null) player.route_pct = +player.route_pct * mult;
  }

  function lognorm(rng, mean) {
    const target = mean / YARD_MEAN_FIX;
    const mu = Math.log(target) - 0.5 * YARD_SIGMA * YARD_SIGMA;
    const u1 = Math.max(rng(), 1e-12);
    const u2 = rng();
    const z = Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
    let yards = Math.exp(mu + YARD_SIGMA * z);
    if (rng() < EXPLOSIVE_P) yards *= EXPLOSIVE_MULT;
    return yards;
  }

  function pick(rng, players, key) {
    let total = 0;
    for (let i = 0; i < players.length; i++) total += Math.max(players[i][key], 0.001);
    let mark = rng() * total;
    for (let i = 0; i < players.length; i++) {
      mark -= Math.max(players[i][key], 0.001);
      if (mark <= 0) return players[i];
    }
    return players[players.length - 1];
  }


  const ROLE_HIGH = 1.6;
  const ROLE_WEIGHTS = [4, 2, 1];

  function roleBlend(values) {
    const usable = (values || []).filter(function (v) { return v != null; }).map(Number);
    if (!usable.length) return 0;
    const w = ROLE_WEIGHTS.slice(0, usable.length);
    const tot = w.reduce(function (a, b) { return a + b; }, 0);
    return usable.reduce(function (sum, v, i) { return sum + v * w[i]; }, 0) / tot;
  }

  function roleSnapScale(snaps) {
    const found = (snaps || []).filter(function (s) { return s != null; });
    if (!found.length) return 1;
    const mean = found.reduce(function (a, b) { return a + b; }, 0) / found.length;
    if (mean <= 0.04) return 1;
    return Math.max(0.55, Math.min(1.2, 0.65 + 0.35 * (found[0] / mean)));
  }

  function roleRates(games) {
    if (!games || !games.length) return { n: 0, carries: null, targets: null };
    const scale = roleSnapScale(games.map(function (g) { return g.snap; }));
    return {
      n: games.length,
      carries: Math.round(roleBlend(games.map(function (g) { return g.carries; })) * scale * 100) / 100,
      targets: Math.round(roleBlend(games.map(function (g) { return g.targets; })) * scale * 100) / 100,
    };
  }

  function roleFlagged(projected, role, games) {
    if (role == null || games < 2 || role < 0.4) return false;
    return projected > ROLE_HIGH * role && projected - role >= 1;
  }

  function roleMateWeight(player, kind) {
    const games = player.role_log || [];
    const snap = games.length ? roleBlend(games.map(function (g) { return g.snap || 0; })) : (+player.snap_pct || 0);
    let touch = games.length ? roleBlend(games.map(function (g) { return g[kind] || 0; })) : 0;
    if (touch <= 0) touch = +(kind === "carries" ? player.role_carries : player.role_targets) || 0;
    if (touch <= 0) touch = +(kind === "carries" ? player._gadget : player._weight) || 0;
    return Math.max(0.05, 0.4 * Math.max(snap, 0) * 20 + 0.6 * Math.max(touch, 0));
  }

  function skillOuts(players) {
    return (players || []).filter(function (player) {
      return player.status === "out" && (player.pos === "RB" || player.pos === "WR" || player.pos === "TE");
    });
  }

  function vacatedKind(players, kind) {
    return skillOuts(players).some(function (player) {
      if (kind === "carries") {
        if (player.pos !== "RB") return false;
        return (+player.role_carries || 0) >= 4 || (+player.rush_recent || 0) >= 5 || (+player.carry || 0) >= 0.12;
      }
      return (+player.role_targets || 0) >= 4 || (+player.tgt_pg || 0) >= 4 || (+player.target || 0) >= 0.12;
    });
  }

  function applyHighUsageCap(players) {
    const all = players || [];
    const live = all.filter(function (p) { return p.status !== "out"; });
    const skipCar = vacatedKind(all, "carries");
    const skipTgt = vacatedKind(all, "targets");
    function capGroup(group, field, roleKey, kind) {
      if (!group.length) return;
      // Last-3 "role" is the backup workload. When a teammate at that role is out,
      // do not slice the replacement back down and let the vacated carries vanish.
      if (kind === "carries" && skipCar) return;
      if (kind === "targets" && skipTgt) return;
      const before = new Map();
      group.forEach(function (p) { before.set(p, +p[field] || 0); });
      const cuts = [];
      group.forEach(function (player) {
        const role = player[roleKey];
        const proj = before.get(player);
        const n = +player.role_n || (player.role_log || []).length;
        if (!roleFlagged(proj, role, n)) return;
        const cap = Math.max(0, +role);
        const excess = proj - cap;
        player[field] = cap;
        player.usage_flag = "high";
        player.usage_reason = "above 160% of the last 3 active games";
        player.usage_cap = player.usage_cap || {};
        player.usage_cap[kind] = { before: Math.round(proj * 100) / 100, after: Math.round(cap * 100) / 100, role: Math.round(+role * 100) / 100 };
        cuts.push({ player: player, excess: excess });
      });
      if (!cuts.length) return;
      const pool = cuts.reduce(function (s, c) { return s + c.excess; }, 0);
      const receivers = group.filter(function (p) { return cuts.every(function (c) { return c.player !== p; }); });
      if (!receivers.length) {
        cuts.forEach(function (c) { c.player[field] = before.get(c.player); delete c.player.usage_cap; });
        return;
      }
      const weights = receivers.map(function (p) { return roleMateWeight(p, kind); });
      const totalW = weights.reduce(function (a, b) { return a + b; }, 0) || 1;
      receivers.forEach(function (player, i) {
        const share = pool * weights[i] / totalW;
        if (kind === "carries") {
          const cap = depthCarryCap(player);
          const room = cap == null ? share : Math.max(0, cap - (+player[field] || 0));
          player[field] = (+player[field] || 0) + Math.min(share, room);
        } else {
          player[field] = (+player[field] || 0) + share;
        }
      });
    }
    capGroup(live.filter(function (p) { return p.pos === "RB"; }), "_gadget", "role_carries", "carries");
    capGroup(live.filter(function (p) { return p.pos === "RB" || p.pos === "WR" || p.pos === "TE"; }), "_weight", "role_targets", "targets");
    live.forEach(function (player) {
      if (!player.usage_cap) return;
      if (player.usage_cap.carries) {
        player.rush_recent = player.usage_cap.carries.after;
        player.rush_pg = player.usage_cap.carries.after;
      }
      if (player.usage_cap.targets) player.tgt_pg = player.usage_cap.targets.after;
    });
  }

  function scriptMults(margin, favoredBy, residual) {
    function raw(score) {
      if (score == null) return [1, 1, 1];
      // trail > 0 means this team is behind. About +0.8% pass volume per point
      // of deficit, capped like NFL game script (neutral ~55% pass, down 14 ~62%).
      const trail = Math.max(-21, Math.min(21, -Number(score)));
      let passM = Math.max(0.86, Math.min(1.18, 1 + trail * 0.008));
      const rushM = Math.max(0.84, Math.min(1.16, 2 - passM));
      const rbTgt = Math.max(0.92, Math.min(1.22, 1 + Math.max(0, passM - 1) * 1.3));
      return [passM, rushM, rbTgt];
    }
    const realized = raw(margin);
    if (!residual) return realized;
    const expected = raw(favoredBy);
    return [
      Math.max(0.86, Math.min(1.18, realized[0] / expected[0])),
      Math.max(0.84, Math.min(1.16, realized[1] / expected[1])),
      Math.max(0.90, Math.min(1.22, realized[2] / expected[2])),
    ];
  }

  function applyScriptMeans(players, qb, favoredBy) {
    const m = scriptMults(favoredBy, null, false);
    const passM = m[0], rushM = m[1], rbTgt = m[2];
    if (Math.abs(passM - 1) < 0.004 && Math.abs(rushM - 1) < 0.004) return;
    if (qb) {
      if (qb._cal_att != null) qb._cal_att = Math.max(24, Math.min(42, +qb._cal_att * passM));
      if (qb._cal_comp != null) qb._cal_comp = +qb._cal_comp * passM;
      if (qb._cal_pyd != null) qb._cal_pyd = +qb._cal_pyd * passM;
      if (qb._cal_ptd != null) qb._cal_ptd = +qb._cal_ptd * (0.5 + 0.5 * passM);
    }
    (players || []).forEach(function (player) {
      if (player.pos === "RB") {
        if (player._gadget) player._gadget = +player._gadget * rushM;
        if (player._cal_rec != null) player._cal_rec = +player._cal_rec * rbTgt;
        if (player._cal_yds != null) player._cal_yds = +player._cal_yds * rbTgt;
        if (player._weight) player._weight = +player._weight * rbTgt;
      } else if (player.pos === "WR" || player.pos === "TE") {
        if (player._cal_rec != null) player._cal_rec = +player._cal_rec * passM;
        if (player._cal_yds != null) player._cal_yds = +player._cal_yds * passM;
        if (player._weight) player._weight = +player._weight * passM;
      }
    });
  }

  function applyScriptTrial(players, qb, trial, margin, favoredBy) {
    const m = scriptMults(margin, favoredBy, true);
    const passM = m[0], rushM = m[1], rbTgt = m[2];
    if (Math.abs(passM - 1) < 0.004 && Math.abs(rushM - 1) < 0.004 && Math.abs(rbTgt - 1) < 0.004) return;
    function scale(box, keys, mult) {
      if (!box) return;
      keys.forEach(function (key) {
        if (box[key]) box[key][trial] = +box[key][trial] * mult;
      });
    }
    if (qb) scale(qb.box, ["att", "comp", "pyd", "ptd"], passM);
    (players || []).forEach(function (player) {
      if (player.pos === "RB") {
        scale(player.box, ["car", "ryd", "rtd"], rushM);
        scale(player.box, ["tgt", "rec", "cyd", "ctd"], rbTgt);
      } else if (player.pos === "WR" || player.pos === "TE") {
        scale(player.box, ["tgt", "rec", "cyd", "ctd"], passM);
      }
    });
  }

  function applyEnvMeans(players, qb, env) {
    // Efficiency only (YPA, catch rate, deep-ball, passing TDs). Attempt
    // and carry volume is applied later in applyWeatherVolume so the lost
    // dropbacks can actually move onto the ground game.
    const boost = +(env && env.pass_boost) || 1;
    const compPen = +(env && env.comp_pen) || 0;
    const deep = 1 - Math.min(0.10, Math.max(0, (1 - boost) * 0.5 + compPen * 0.4));
    const recM = 1 - Math.min(0.06, Math.max(0, compPen * 0.6));
    if (qb) {
      if (qb._cal_comp != null) qb._cal_comp = +qb._cal_comp * recM;
      if (qb._cal_pyd != null) qb._cal_pyd = +qb._cal_pyd * boost * deep;
      if (qb._cal_ptd != null) qb._cal_ptd = +qb._cal_ptd * boost;
      if (qb._ypa_abs != null) qb._ypa_abs = +qb._ypa_abs * boost * deep;
    }
    (players || []).forEach(function (player) {
      const adot = player.adot == null ? 10 : +player.adot;
      const extra = 1 - Math.min(0.10, Math.max(0, (adot - 8) / 20) * Math.max(0, 1 - deep) * 2);
      if (player._cal_yds != null) player._cal_yds = +player._cal_yds * boost * extra;
      if (player._cal_rec != null) player._cal_rec = +player._cal_rec * recM;
    });
  }

  function wxNum() {
    for (let i = 0; i < arguments.length; i++) {
      const n = +arguments[i];
      if (arguments[i] != null && isFinite(n)) return n;
    }
    return 0;
  }

  function wxObject(spec) {
    const raw = spec && spec.weather;
    if (raw && typeof raw === "object" && !Array.isArray(raw)) return raw;
    return {};
  }

  function hoursSlice(hours, startFrac, endFrac) {
    if (!hours || !hours.length) return null;
    const start = Math.floor(startFrac * hours.length);
    const end = Math.max(start + 1, Math.ceil(endFrac * hours.length));
    const slice = hours.slice(start, end);
    if (!slice.length) return null;
    function avg(key) {
      return slice.reduce(function (sum, row) { return sum + (+row[key] || 0); }, 0) / slice.length;
    }
    function mx(key) {
      return slice.reduce(function (sum, row) { return Math.max(sum, +row[key] || 0); }, 0);
    }
    return {
      wind: avg("wind_mph"),
      gust: mx("gust_mph"),
      precip: avg("precip_probability") || avg("precip"),
      precipIn: avg("precip_in"),
    };
  }

  function readWeatherHalf(spec, which) {
    const wx = wxObject(spec);
    const hours = wx.hours || spec.hours || [];
    const early = hoursSlice(hours, 0, 0.5);
    const late = hoursSlice(hours, 0.5, 1);
    let wind = wxNum(spec.wind_mph, wx.wind_mph, spec.wind_game, wx.wind_game_mph, spec.wind);
    let gust = wxNum(spec.gust_mph, wx.gust_mph, spec.gust);
    // Prefer the first-hour gust when the card says G28 but the game max is 33.
    if (early && early.gust > 0 && !(spec.gust_mph != null || wx.gust_mph != null && which === "h2")) {
      if (which === "h1") gust = early.gust || gust;
    }
    if (which === "h1" && early && early.gust > 0) gust = early.gust;
    let precip = wxNum(spec.precip, wx.precip_probability, wx.precip);
    let precipIn = wxNum(spec.precip_in, wx.precip_in);
    const wet = !!(spec.wet || wx.wet);
    if (which === "h2") {
      wind = wxNum(spec.wind_late_mph, wx.wind_late_mph, wind);
      gust = wxNum(spec.gust_late_mph, wx.gust_late_mph, gust);
      if (late) {
        if (late.precipIn || late.precip) {
          precipIn = late.precipIn;
          if (late.precip) precip = late.precip;
        }
      }
    } else if (which === "h1" && early && early.precipIn > precipIn && precipIn <= 0) {
      precipIn = early.precipIn;
      if (early.precip) precip = early.precip;
    }
    return { wind: wind, gust: gust, precip: precip, precipIn: precipIn, wet: wet };
  }

  function weatherFactors(half, altitude, snow) {
    const sus = Math.max(0, +half.wind || 0);
    const gust = Math.max(0, +half.gust || 0);
    const eff = gust > sus ? sus + 0.40 * Math.min(gust - sus, 20) : sus;
    let prob = +half.precip || 0;
    if (prob > 1) prob = prob / 100;
    prob = Math.max(0, Math.min(1, prob));
    const precipIn = Math.max(0, +half.precipIn || 0);
    const wet = !!half.wet || precipIn >= 0.02 || prob >= 0.50;

    let windCut = 0;
    if (eff >= 12) {
      windCut = Math.min(0.10, 0.005 * (eff - 12) + (eff >= 15 ? 0.02 : 0));
    }
    let rainCut = 0;
    if (precipIn >= 0.015 || wet || prob >= 0.40) {
      const intensity = Math.min(1, precipIn / 0.18);
      rainCut = (0.02 + 0.06 * intensity) * Math.max(prob, wet && precipIn >= 0.05 ? 0.70 : prob);
    }
    if (snow) rainCut += 0.04;
    rainCut = Math.min(0.12, rainCut);

    let passCut = 1 - (1 - windCut) * (1 - rainCut);
    passCut = Math.min(0.16, Math.max(0, passCut));

    // Split the pass-yard cut between fewer attempts and shorter YPA so the
    // product lands in the 8–15% range for 17 G28 + heavy rain.
    const attM = 1 - Math.min(0.12, 0.55 * passCut + (eff >= 18 || gust >= 25 ? 0.025 : 0) + (rainCut >= 0.05 ? 0.015 : 0));
    const ypaM = 1 - Math.min(0.08, 0.40 * passCut);
    let boost = ypaM;
    if (altitude >= 3000) boost *= 1 + Math.min(0.03, 0.01 * (altitude - 3000) / 1000);

    const compPen = Math.min(0.05, Math.max(0, 0.003 * Math.max(0, eff - 12) + 0.03 * rainCut / 0.08));
    const fgPen = Math.min(0.28,
      (eff >= 12 ? 0.01 * (eff - 12) : 0) + (gust >= 22 ? 0.04 : 0) + (gust >= 30 ? 0.03 : 0) + rainCut * 0.6
    );
    const runNudge = Math.max(0, 1 - attM);
    const paceM = 1 - Math.min(0.025, passCut * 0.15);
    const passYdsM = attM * boost;
    const fumbleMult = wet || precipIn >= 0.02 || prob >= 0.50 ? 1.25 : 1;
    return {
      wind: +eff.toFixed(2),
      gust: gust,
      pass_boost: +boost.toFixed(4),
      att_m: +attM.toFixed(4),
      pace_m: +paceM.toFixed(4),
      pass_yds_m: +passYdsM.toFixed(4),
      comp_pen: +compPen.toFixed(4),
      fg_pen: +fgPen.toFixed(4),
      run_nudge: +runNudge.toFixed(4),
      fumble_mult: fumbleMult,
      pass_cut: +passCut.toFixed(4),
    };
  }

  function mixWeatherHalves(a, b) {
    const keys = ["wind", "gust", "pass_boost", "att_m", "pace_m", "pass_yds_m", "comp_pen", "fg_pen", "run_nudge", "fumble_mult", "pass_cut"];
    const out = {};
    keys.forEach(function (key) {
      out[key] = ((+a[key] || 0) + (+b[key] || 0)) / 2;
    });
    return out;
  }

  function formatWeatherAdj(env, rushAdd) {
    if (!env || env.indoor || !env.applied) return "";
    const cut = Math.round((1 - (env.pass_yds_m || env.pass_boost || 1)) * 100);
    const rush = +rushAdd || 0;
    if (cut < 2 && Math.abs(rush) < 0.4) return "";
    const rushTxt = (rush >= 0 ? "+" : "") + (Math.round(rush * 10) / 10);
    return "Weather adj: pass −" + cut + "%, rush " + rushTxt + " carries";
  }

  function teamRushVolume(players, qb) {
    let rush = 0;
    (players || []).forEach(function (player) {
      if (player.status === "out") return;
      if (player.pos === "RB") rush += +player._gadget || 0;
      else if (player.pos === "QB" && (player._qbStarter || (qb && player === qb))) rush += +player._gadget || 0;
    });
    return rush;
  }

  function applyWeatherVolume(players, qb, env) {
    if (!env || env.indoor) return 0;
    const attM = env.att_m != null ? +env.att_m : 1;
    const paceM = env.pace_m != null ? +env.pace_m : 1;
    if (Math.abs(1 - attM) < 0.004 && Math.abs(1 - paceM) < 0.002) return 0;
    const attBefore = qb && qb._cal_att != null ? +qb._cal_att : 0;
    const rushBefore = teamRushVolume(players, qb);
    if (qb) {
      if (qb._cal_att != null) qb._cal_att = Math.max(18, Math.min(42, +qb._cal_att * attM));
      if (qb._cal_comp != null) qb._cal_comp = +qb._cal_comp * attM;
      if (qb._cal_pyd != null) qb._cal_pyd = +qb._cal_pyd * attM;
      if (qb._cal_ptd != null) qb._cal_ptd = +qb._cal_ptd * attM;
    }
    const attAfter = qb && qb._cal_att != null ? +qb._cal_att : attBefore * attM;
    const totalAfter = (attBefore + rushBefore) * paceM;
    const rushAfter = Math.max(0, totalAfter - attAfter);
    const rushAdd = rushAfter - rushBefore;
    const backs = (players || []).filter(function (player) {
      return player.pos === "RB" && player.status !== "out";
    });
    const rbBefore = backs.reduce(function (sum, player) { return sum + (+player._gadget || 0); }, 0);
    if (backs.length && Math.abs(rushAdd) >= 0.05) {
      const basis = rbBefore > 0.2 ? rbBefore : backs.length;
      backs.forEach(function (player) {
        const share = rbBefore > 0.2 ? (+player._gadget || 0) / basis : 1 / backs.length;
        player._gadget = Math.max(0, (+player._gadget || 0) + rushAdd * share);
      });
      const qbRush = rushBefore - rbBefore;
      const rbNow = backs.reduce(function (sum, player) { return sum + (+player._gadget || 0); }, 0);
      if (rbNow + qbRush > 34 && rbNow > 0) {
        const scale = Math.max(0.05, (34 - qbRush) / rbNow);
        backs.forEach(function (player) { player._gadget = +player._gadget * scale; });
      }
    }
    return rushAfter - rushBefore > -0.01 ? teamRushVolume(players, qb) - rushBefore : rushAdd;
  }

  function environment(spec) {
    const roof = String((spec && spec.roof) || "");
    const indoor = /indoor|dome|canopy|closed|retractable/i.test(roof);
    const wx = wxObject(spec);
    const altitude = indoor ? 0 : wxNum(spec && spec.altitude, wx.altitude);
    const snow = !indoor && !!(spec && (spec.snow || wx.snow || /snow/i.test(String(spec.wx || wx.precip_type || spec.precip_type || ""))));
    if (indoor) {
      let boost = 1.025;
      if (altitude >= 3000) boost *= 1 + Math.min(0.03, 0.01 * (altitude - 3000) / 1000);
      return {
        indoor: true, wind: 0, gust: 0, pass_boost: boost, att_m: 1, pace_m: 1, pass_yds_m: boost,
        comp_pen: 0, fg_pen: 0, run_nudge: 0, fumble_mult: 1, applied: false, weather_adj: "", h1: null, h2: null,
      };
    }
    const h1 = weatherFactors(readWeatherHalf(spec, "h1"), altitude, snow);
    const h2 = weatherFactors(readWeatherHalf(spec, "h2"), altitude, snow);
    const mixed = mixWeatherHalves(h1, h2);
    mixed.indoor = false;
    mixed.h1 = h1;
    mixed.h2 = h2;
    mixed.applied = mixed.pass_yds_m < 0.985 || mixed.att_m < 0.99;
    mixed.weather_adj = "";
    return mixed;
  }

  function copyPlayer(player) {
    const row = {
      name: player.name,
      pos: player.pos || "WR",
      depth: player.depth == null ? 9 : player.depth | 0,
      status: isOut(player) ? "out" : (player.status || "active"),
      forcedOut: !!player.forcedOut,
      target: +player.target || 0,
      carry: +player.carry || 0,
      route_pct: player.route_pct,
      tprr: player.tprr,
      ypr: player.ypr,
      ypt: player.ypt,
      ypc: player.ypc,
      ypa: player.ypa,
      comp: player.comp,
      catch: player.catch,
      ptd: player.ptd,
      intr: player.intr,
      rtd: player.rtd,
      skill_index: player.skill_index,
      opp_pos_mult: player.opp_pos_mult,
      vs_opp_mult: player.vs_opp_mult,
      dvp_rec: player.dvp_rec == null ? 1 : +player.dvp_rec,
      dvp_yds: player.dvp_yds == null ? 1 : +player.dvp_yds,
      dvp_rush: player.dvp_rush == null ? 1 : +player.dvp_rush,
      dvp_pass: player.dvp_pass == null ? 1 : +player.dvp_pass,
      env_mult: player.env_mult,
      success_mult: player.success_mult,
      open_pct: player.open_pct,
      sep: player.sep,
      yac_oe: player.yac_oe,
      cmp_mult: player.cmp_mult,
      rzCarry: player.rzCarry,
      rzTarget: player.rzTarget,
      madden_skill: player.madden_skill,
      dropbacks: player.dropbacks,
      splits: player.splits || null,
      espn_id: player.espn_id || "",
      bookPass: player.bookPass == null ? null : +player.bookPass,
      bookComp: player.bookComp == null ? null : +player.bookComp,
      bookPassTd: player.bookPassTd == null ? null : +player.bookPassTd,
      td_over: player.td_over == null ? null : +player.td_over,
      td_offers: pricedOffers(player.td_offers),
      rec_offers: pricedOffers(player.rec_offers),
      yard_offers: pricedOffers(player.yard_offers),
      rec_g: player.rec_g == null ? null : +player.rec_g,
      att_pg: player.att_pg == null ? null : +player.att_pg,
      comp_pg: player.comp_pg == null ? null : +player.comp_pg,
      pass_yds_pg: player.pass_yds_pg == null ? null : +player.pass_yds_pg,
      pass_td_pg: player.pass_td_pg == null ? null : +player.pass_td_pg,
      td_pg: player.td_pg == null ? null : +player.td_pg,
      bookRush: player.bookRush == null ? null : +player.bookRush,
      bookRec: player.bookRec == null ? null : +player.bookRec,
      bookTd: player.bookTd == null ? null : +player.bookTd,
      rush_td_per: player.rush_td_per == null ? null : +player.rush_td_per,
      rec_td_per: player.rec_td_per == null ? null : +player.rec_td_per,
      any_yes: player.any_yes == null ? null : +player.any_yes,
      rush_pg: +player.rush_pg || 0,
      rec_pg: player.rec_pg == null ? null : +player.rec_pg,
      tgt_pg: player.tgt_pg == null ? null : +player.tgt_pg,
      bookRecs: player.bookRecs == null ? null : +player.bookRecs,
      untargeted_rate: player.untargeted_rate == null ? null : +player.untargeted_rate,
      qb_rush_pg: player.qb_rush_pg == null ? null : +player.qb_rush_pg,
      qb_rush_ypc: player.qb_rush_ypc == null ? null : +player.qb_rush_ypc,
      usage_actual: player.usage_actual || null,
      rush_recent: player.rush_recent == null ? null : +player.rush_recent,
      role_log: player.role_log || [],
      role_carries: player.role_carries == null ? null : +player.role_carries,
      role_targets: player.role_targets == null ? null : +player.role_targets,
      role_n: player.role_n || 0,
      return_ramp: player.return_ramp == null ? null : +player.return_ramp,
      slot_rate: player.slot_rate == null ? null : +player.slot_rate,
      adot: player.adot == null ? null : +player.adot,
      role: player.role || null,
      man_ypt: player.man_ypt == null ? null : +player.man_ypt,
      zone_ypt: player.zone_ypt == null ? null : +player.zone_ypt,
      split_n: player.split_n == null ? null : +player.split_n,
      qb_base_comp: player.qb_base_comp == null ? null : +player.qb_base_comp,
      qb_base_ypa: player.qb_base_ypa == null ? null : +player.qb_base_ypa,
      qb_base_sack: player.qb_base_sack == null ? null : +player.qb_base_sack,
      qb_base_int: player.qb_base_int == null ? null : +player.qb_base_int,
      qb_blitz_comp: player.qb_blitz_comp == null ? null : +player.qb_blitz_comp,
      qb_blitz_ypa: player.qb_blitz_ypa == null ? null : +player.qb_blitz_ypa,
      qb_blitz_sack: player.qb_blitz_sack == null ? null : +player.qb_blitz_sack,
      qb_blitz_td: player.qb_blitz_td == null ? null : +player.qb_blitz_td,
      qb_blitz_int: player.qb_blitz_int == null ? null : +player.qb_blitz_int,
      qb_blitz_n: player.qb_blitz_n == null ? null : +player.qb_blitz_n,
      qb_press_comp: player.qb_press_comp == null ? null : +player.qb_press_comp,
      qb_press_ypa: player.qb_press_ypa == null ? null : +player.qb_press_ypa,
      qb_press_sack: player.qb_press_sack == null ? null : +player.qb_press_sack,
      qb_press_int: player.qb_press_int == null ? null : +player.qb_press_int,
      qb_press_scr: player.qb_press_scr == null ? null : +player.qb_press_scr,
      qb_clean_comp: player.qb_clean_comp == null ? null : +player.qb_clean_comp,
      qb_clean_ypa: player.qb_clean_ypa == null ? null : +player.qb_clean_ypa,
      qb_clean_sack: player.qb_clean_sack == null ? null : +player.qb_clean_sack,
      qb_clean_int: player.qb_clean_int == null ? null : +player.qb_clean_int,
      qb_clean_scr: player.qb_clean_scr == null ? null : +player.qb_clean_scr,
      qb_press_n: player.qb_press_n == null ? null : +player.qb_press_n,
      qb_press_n_2026: player.qb_press_n_2026 == null ? null : +player.qb_press_n_2026,
      qb_press_faced_pct: player.qb_press_faced_pct == null ? null : +player.qb_press_faced_pct,
      qb_press_faced_n: player.qb_press_faced_n == null ? null : +player.qb_press_faced_n,
      press_source: player.press_source || null,
      unit: player.unit || null,
      edge_side: player.edge_side || null,
      time_to_throw: player.time_to_throw == null ? null : +player.time_to_throw,
      time_to_throw_n: player.time_to_throw_n == null ? null : +player.time_to_throw_n,
      time_to_throw_source: player.time_to_throw_source || null,
      rz_tgt_share: player.rz_tgt_share == null ? null : +player.rz_tgt_share,
      rz_car_share: player.rz_car_share == null ? null : +player.rz_car_share,
      gl_tgt_share: player.gl_tgt_share == null ? null : +player.gl_tgt_share,
      gl_car_share: player.gl_car_share == null ? null : +player.gl_car_share,
      trend: player.trend || null,
      tgt_share_szn: player.tgt_share_szn == null ? null : +player.tgt_share_szn,
      tgt_share_l3: player.tgt_share_l3 == null ? null : +player.tgt_share_l3,
      car_share_szn: player.car_share_szn == null ? null : +player.car_share_szn,
      car_share_l3: player.car_share_l3 == null ? null : +player.car_share_l3,
      snap_pct_szn: player.snap_pct_szn == null ? null : +player.snap_pct_szn,
      snap_pct_l3: player.snap_pct_l3 == null ? null : +player.snap_pct_l3,
      ngs_aggr: player.ngs_aggr == null ? null : +player.ngs_aggr,
      ngs_cpoe: player.ngs_cpoe == null ? null : +player.ngs_cpoe,
      ngs_air_yards: player.ngs_air_yards == null ? null : +player.ngs_air_yards,
      ngs_sep: player.ngs_sep == null ? null : +player.ngs_sep,
      ngs_cushion: player.ngs_cushion == null ? null : +player.ngs_cushion,
      ngs_yac_oe: player.ngs_yac_oe == null ? null : +player.ngs_yac_oe,
      ngs_catch_pct: player.ngs_catch_pct == null ? null : +player.ngs_catch_pct,
      ngs_ryoe: player.ngs_ryoe == null ? null : +player.ngs_ryoe,
      ngs_rush_eff: player.ngs_rush_eff == null ? null : +player.ngs_rush_eff,
      ngs_box8: player.ngs_box8 == null ? null : +player.ngs_box8,
      qb_man_ypa: player.qb_man_ypa == null ? null : +player.qb_man_ypa,
      qb_zone_ypa: player.qb_zone_ypa == null ? null : +player.qb_zone_ypa,
      qb_man_n: player.qb_man_n == null ? null : +player.qb_man_n,
      team: player.team || null,
      locker_room: player.locker_room || null,
      practice: player.practice || null,
    };
    applyLockerUsage(row);
    applyPracticeUsage(row);
    return row;
  }

  function applyLockerUsage(player) {
    const raw = player.locker_room && player.locker_room.usage_mult;
    const mult = Math.max(0.94, Math.min(1.06, raw == null || raw === "" ? 1 : +raw));
    if (!Number.isFinite(mult) || Math.abs(mult - 1) < 1e-9) return;
    player.target = (+player.target || 0) * mult;
    player.carry = (+player.carry || 0) * mult;
    if (player.route_pct != null) player.route_pct = +player.route_pct * mult;
  }

  function promote(players) {
    ["QB", "RB", "WR", "TE"].forEach(function (pos) {
      const group = players.filter(function (player) { return player.pos === pos; });
      const active = group.filter(function (player) { return player.status !== "out"; });
      if (!active.length) return;
      [["carry", 0.72], ["target", 0.45], ["route_pct", 0.96]].forEach(function (pair) {
        const key = pair[0];
        const cap = pair[1];
        const pool = group.reduce(function (sum, player) { return sum + (+player[key] || 0); }, 0);
        if (pool <= 0) return;
        const weights = active.map(function (player) { return Math.max(+player[key] || 0, 0.01); });
        const total = weights.reduce(function (sum, value) { return sum + value; }, 0);
        const raw = weights.map(function (weight) { return pool * weight / total; });
        for (let pass = 0; pass < 3; pass++) {
          let overflow = 0;
          const room = [];
          raw.forEach(function (value, index) {
            if (value > cap) {
              overflow += value - cap;
              raw[index] = cap;
            } else room.push(index);
          });
          if (overflow <= 0 || !room.length) break;
          const roomSum = room.reduce(function (sum, index) { return sum + raw[index]; }, 0) || 1;
          room.forEach(function (index) { raw[index] += overflow * raw[index] / roomSum; });
        }
        active.forEach(function (player, index) { player[key] = raw[index]; });
      });
    });
  }

  function isOut(player) {
    const status = String((player && player.status) || "").toLowerCase();
    return !!(player && (player.out || status === "out" || status === "ir" || status === "doubtful" || status === "inactive" || status === "suspended" || status.indexOf("reserve") >= 0));
  }

  function unit(list, key, count, fallback) {
    const live = (list || []).filter(function (player) { return !isOut(player) && player[key] != null; })
      .sort(function (a, b) { return (a.depth == null ? 99 : a.depth) - (b.depth == null ? 99 : b.depth); })
      .slice(0, count);
    if (!live.length) return fallback == null ? null : +fallback;
    return live.reduce(function (sum, player) { return sum + (+player[key]); }, 0) / live.length;
  }

  function prepareSide(side, opp, spec, env, home) {
    const league = spec.league || {};
    const players = (side.players || []).map(copyPlayer);
    concentrate(players);
    const olPb = unit(side.ol, "pb", 5, side.madden_ol_pb);
    const olRb = unit(side.ol, "rb", 5, side.madden_ol_rb);
    const dlPr = unit(opp.dl, "pr", 4, opp.madden_dl_pr);
    const runDef = unit(opp.dl, "run", 4, opp.madden_run_def);
    const cov = unit(opp.cb, "cov", 3, opp.madden_cov);
    const leagueCov = +(league.cov || cov || 0);
    const passGap = olPb == null || dlPr == null ? 0 : +olPb - +dlPr;
    const runGap = olRb == null || runDef == null ? 0 : +olRb - +runDef;
    const passTrench = clamp(1 + passGap / 350, 0.9, 1.1);
    const runTrench = clamp(1 + runGap / 350, 0.9, 1.1);
    const corners = coverageMults(opp, leagueCov);
    const safety = safetyBump(opp);
    corners.outside *= safety;
    corners.nickel *= safety;
    const covMult = cov == null ? 1 : clamp(1 - (cov - leagueCov) / 400, 0.93, 1.07);
    const lbGrade = unit(opp.lb, "cov", 3, null);
    const lbMult = lbGrade == null ? covMult : clamp(1 - (lbGrade - leagueCov) / 400, 0.93, 1.07);
    const removed = new Set((side.removed || []).map(function (row) { return row.name; }));
    function toggled(player) {
      if (!player) return false;
      if (player.forcedOut) return true;
      return player.status === "out" && !removed.has(player.name);
    }
    const qbs = players.filter(function (player) { return player.pos === "QB"; }).sort(function (a, b) { return a.depth - b.depth; });
    const wrs = players.filter(function (player) { return player.pos === "WR"; }).sort(function (a, b) { return a.depth - b.depth; });
    const rbs = players.filter(function (player) { return player.pos === "RB"; }).sort(function (a, b) { return a.depth - b.depth; });
    const starter = qbs[0] || null;
    let activeQb = qbs.find(function (player) { return player.status !== "out"; }) || null;
    let drop = 0;
    if (toggled(starter)) {
      const starterOvr = +((starter && starter.madden_skill) || 78);
      const backupOvr = +(((activeQb || starter) && (activeQb || starter).madden_skill) || 66);
      drop += clamp(5 + Math.max(0, starterOvr - backupOvr) * 0.05, 5, 6.5);
      activeQb = null;
    } else if (activeQb && +(activeQb.dropbacks || 0) < 80) {
      activeQb.ypa = Math.min(+(activeQb.ypa || 6.4), 6.4);
      activeQb.comp = Math.min(+(activeQb.comp || 0.62), 0.62);
    }
    if (toggled(wrs[0])) drop += 1.3;
    if (toggled(rbs[0])) drop += 1.2;
    const homeSpread = +spec.homeSpread || 0;
    const total = spec.total;
    let implied = total == null ? 22 : (home ? (+total - homeSpread) / 2 : (+total + homeSpread) / 2);
    implied = Math.max(9, implied - drop);
    const pFg = clamp(0.18 * (1 - env.fg_pen), 0.08, 0.24);
    const pTd = clamp((implied / 11 - 3 * pFg) / (7 - 3 * pFg), 0.04, 0.4);
    const leagueCatch = +(league.catch || 0.64);
    const leagueOpen = +(league.open || 0.72);
    const leagueSep = +(league.sep || 2.9);
    const live = players.filter(function (player) { return player.status !== "out"; });
    let pace = side.pace;
    if (!pace) pace = (+side.plays || 5.6) * 11;
    const teamPlays = clamp(+pace, 56, 62);
    live.forEach(function (player) {
      const skill = +(player.skill_index || 1);
      const oppMult = +(player.opp_pos_mult || 1);
      const hist = +(player.vs_opp_mult || 1);
      const envMult = +(player.env_mult || 1);
      const passEff = 0.45 * skill + 0.30 * oppMult + 0.15 * passTrench + 0.10 * hist;
      const runEff = 0.45 * skill + 0.30 * oppMult + 0.15 * runTrench + 0.10 * hist;
      let ypr = +(player.ypr || player.ypt || 11);
      ypr *= clamp(passEff, 0.92, 1.08) * clamp(envMult, 0.94, 1.06);
      player._ypr = clamp(ypr, 8, 14.5);
      if (player.ngs_yac_oe != null && (player.pos === "WR" || player.pos === "TE")) {
        const base = league.ngs_yac_oe == null ? 0 : +league.ngs_yac_oe;
        player._ypr = clamp(player._ypr * clamp(1 + 0.04 * clamp(+player.ngs_yac_oe - base, -2, 2), 0.94, 1.10), 7.5, 15);
      }
      const rawYpc = +(player.ypc || 4.3) * clamp(runEff, 0.92, 1.08);
      const sample = (player.role_log || []).reduce(function (sum, game) { return sum + (+game.carries || 0); }, 0);
      const ypcWeight = sample < 15 ? 0.20 : 0.35;
      player._ypc = clamp(ypcWeight * rawYpc + (1 - ypcWeight) * 4.35, 3.7, 5.05);
      player._ypc = clamp(player._ypc * clamp(1 + runGap * 0.004, 0.97, 1.03), 3.55, 5.05);
      if (player.ngs_ryoe != null) {
        const base = league.ngs_ryoe == null ? 0 : +league.ngs_ryoe;
        player._ypc = clamp(player._ypc * clamp(1 + 0.05 * clamp(+player.ngs_ryoe - base, -1.5, 1.5), 0.94, 1.10), 3.4, 5.3);
      }
      const olRbwr = (side.unit_ol || {}).rbwr;
      if (olRbwr != null && league.rbwr) {
        player._ypc = clamp(player._ypc * clamp(1 + 0.05 * clamp((+olRbwr - +league.rbwr) / 0.08, -1, 1), 0.94, 1.08), 3.4, 5.3);
      }
      player._carry = Math.max(+player.carry || 0, 0) * recencyMult(player, "car");
      const coverBase = player.pos === "WR" ? (slotHeavy(player) ? corners.nickel : corners.outside) : (player.pos === "TE" || player.pos === "RB" ? lbMult : covMult);
      const cover = coverBase * (+player.cmp_mult || 1);
      if ((player.pos === "WR" || player.pos === "TE") && player.open_pct != null) {
        const sep = +(player.sep || leagueSep);
        player._open = clamp((0.85 + 0.15 * (+player.open_pct / leagueOpen)) * (1 + (sep - leagueSep) * 0.03) * cover, 0.85, 1.2);
      } else player._open = cover;
      player.catch = +(player.catch || leagueCatch);
      let weight = (+player.route_pct || 0) * (+player.tprr || 0);
      if (weight <= 0) weight = +player.target || 0;
      if (weight < 0.02) weight = 0;
      player._weight = weight * clamp(hist, 0.94, 1.06) * recencyMult(player, "tgt");
    });
    restoreDepth(live);
    live.forEach(function (player) {
      if (player.pos !== "QB") return;
      player._qbStarter = player === activeQb;
      if (player !== activeQb) player._carry = 0;
    });
    const proven = activeQb && +(activeQb.dropbacks || 0) >= 80;
    if (activeQb) {
      const envMult = +(activeQb.env_mult || 1);
      activeQb._comp = clamp(+(activeQb.comp || 0.64) * clamp(envMult, 0.96, 1.04) - env.comp_pen, 0.56, proven ? 0.68 : 0.62);
      activeQb._int = clamp(+(activeQb.intr || 0.022), 0.012, 0.045);
      const cap = proven ? 7.2 : 6.05;
      activeQb._ypa_abs = clamp(+(activeQb.ypa || (proven ? 7.1 : 6.0)), 5.6, cap);
      activeQb._ypa_abs = clamp(activeQb._ypa_abs * clamp(1 + passGap * 0.003, 0.97, 1.03), 5.4, cap + 0.25);
    }
    const sackAdj = qbCoverage(activeQb, opp, league, side);
    let sack = (drop ? 0.07 : 0.055) + clamp(-passGap * 0.0015, -0.012, 0.012) + sackAdj;
    ensureLiveUsage(live);
    const catchers = live.filter(function (player) { return player.pos !== "QB" && player._weight > 0; });
    liftAlpha(catchers);
    shapeCarries(live);
    let baseRate = clamp((+side.passRate || 0.56) + (+side.proe || 0) * 0.5, 0.5, 0.58);
    if (activeQb && !proven) baseRate = clamp(baseRate - 0.06, 0.46, 0.52);
    const favored = home ? -homeSpread : homeSpread;
    const rushTarget = clamp(25 + favored * 0.28, 24, 29);
    const passPlays = clamp(teamPlays * baseRate, 30, 37);
    const totalPlays = passPlays + rushTarget;
    blendMarketRole(players, passPlays, rushTarget, activeQb, drop ? 0.07 : 0.055, side.team_rush_ypg, runGap);
    const throwaway = anchorTargets(players, passPlays, activeQb && activeQb.untargeted_rate);
    applyHighUsageCap(players);
    live.forEach(function (player) { player._base_tgt = +player._weight || 0; });
    pullReceivingYards(live);
    setMarketMeans(live, activeQb);
    applyEnvMeans(live, activeQb, env);
    applyScriptMeans(live, activeQb, favored);
    clampDepthCarries(live);
    tiltManZone(live, opp, league);
    applyQbRush(players);
    if (activeQb && activeQb._scr_add && activeQb._qbStarter) activeQb._gadget = Math.max(0, (+activeQb._gadget || 0) + clamp(activeQb._scr_add * passPlays, -0.8, 0.8));
    clampTeamCarries(live, rushTarget);
    const weatherRush = applyWeatherVolume(live, activeQb, env);
    anchorTeamTargets(players, live, side, activeQb, passPlays, throwaway);
    setTouchdowns(live, implied);
    const aimed = live.filter(function (player) { return player.pos !== "QB" && player._weight > 0; });
    const inj = injuryImpact(side, opp);
    sack = applyInjuryImpact(live, activeQb, inj, sack);
    let unitImp = { lines: [] };
    try {
      unitImp = unitImpact(side, opp, league);
      sack = applyUnitImpact(live, activeQb, unitImp, sack, league);
    } catch (err) {
      unitImp = { lines: [] };
    }
    const guardLog = enforcePassingGuardrails(live, activeQb, side.team || "");
    if (guardLog.length && typeof console !== "undefined" && console.debug) console.debug("sim guard:", guardLog.join("; "));
    const wxVol = sideVolume({ players: live, qb: activeQb });
    return {
      guard_log: guardLog,
      players: live,
      qb: activeQb,
      catchers: aimed,
      rushers: live.filter(function (player) { return player.pos === "RB" && player._carry > 0; }),
      pass_rate: wxVol.plays > 0 ? wxVol.att / wxVol.plays : passPlays / totalPlays,
      plays: (wxVol.plays > 0 ? wxVol.plays : totalPlays) / 11,
      weather_rush_add: weatherRush,
      sack: clamp(sack, 0.035, 0.085),
      throwaway: throwaway,
      p_td: pTd,
      p_fg: pFg,
      league_catch: leagueCatch,
      implied: implied,
      favored: favored,
      injury_impact: inj,
      unit_impact: unitImp,
    };
  }

  const BELLCOW = { "jahmyr gibbs": 1, "saquon barkley": 1, "bijan robinson": 1, "christian mccaffrey": 1 };

  function normName(name) {
    return String(name || "").toLowerCase().replace(/[.'’]/g, "").replace(/[^a-z0-9 ]+/g, " ").replace(/\s+/g, " ").trim();
  }

  function carryCap(player) {
    if (BELLCOW[normName(player.name)]) return 0.74;
    if (player.bookRush != null && +player.bookRush >= 85) return 0.70;
    return 0.68;
  }

  function skillRushRate(player) {
    if (!player || player.status === "out") return 0;
    const season = Math.max(0, +player.rush_pg || 0);
    const logs = player.role_log || [];
    const recent = logs.length ? logs.reduce(function (sum, game) { return sum + (+game.carries || 0); }, 0) / logs.length : null;
    let actual = recent == null ? season : 0.5 * season + 0.5 * recent;
    if (actual < 0.08) return 0;
    return Math.min(actual, 1.5);
  }

  function parkSkillCarries(players) {
    const backs = players.filter(function (player) { return player.pos === "RB" && player.status !== "out"; });
    let freed = 0;
    players.forEach(function (player) {
      if (player.pos !== "WR" && player.pos !== "TE") return;
      if (player.status === "out") {
        player._gadget = 0;
        player._carry = 0;
        return;
      }
      player._gadget = skillRushRate(player);
      freed += +player._carry || 0;
      player._carry = 0;
    });
    if (freed <= 0 || !backs.length) return;
    const total = backs.reduce(function (sum, player) { return sum + +player._carry; }, 0);
    if (total <= 0) {
      const share = freed / backs.length;
      backs.forEach(function (player) { player._carry += share; });
      return;
    }
    backs.forEach(function (player) { player._carry += freed * player._carry / total; });
  }

  function capRushShare(players) {
    parkSkillCarries(players);
    const backs = players.filter(function (player) { return player.pos === "RB" && player.status !== "out"; });
    if (!backs.length) return;
    const rushers = backs.concat(players.filter(function (player) { return player.pos === "QB" && player.status !== "out"; }));
    const total = rushers.reduce(function (sum, player) { return sum + +player._carry; }, 0);
    if (total <= 0) return;
    const lead = backs.slice().sort(function (a, b) { return b._carry - a._carry; })[0];
    const cap = carryCap(lead);
    if (lead._carry / total <= cap) return;
    const removed = lead._carry - cap * total;
    lead._carry = cap * total;
    const others = backs.filter(function (player) { return player !== lead; });
    if (!others.length) { lead._carry += removed; return; }
    const raw = others.map(function (player) { return Math.max(+player._carry, 0.05); });
    const rawSum = raw.reduce(function (sum, value) { return sum + value; }, 0);
    others.forEach(function (player, index) {
      const share = removed * raw[index] / rawSum;
      const cap = depthCarryCap(player);
      const room = cap == null ? share : Math.max(0, cap - (+player._carry || 0));
      player._carry += Math.min(share, room);
    });
  }

  function restoreDepth(players) {
    [["RB", "_carry", "bookRush"], ["WR", "_weight", "bookRec"], ["TE", "_weight", "bookRec"]].forEach(function (pair) {
      const pos = pair[0], key = pair[1], market = pair[2];
      const group = players.filter(function (player) { return player.pos === pos && player.status !== "out"; });
      const priced = group.filter(function (player) { return player[market] != null; });
      const starter = priced.length >= 2
        ? priced.slice().sort(function (a, b) { return +b[market] - +a[market]; })[0]
        : group.find(function (player) { return (player.depth | 0) === 0; });
      if (!starter) return;
      group.forEach(function (other) {
        if (other === starter) return;
        if (+other[key] > +starter[key]) {
          const held = starter[key];
          starter[key] = other[key];
          other[key] = held;
        }
      });
    });
  }

  function blendMarketRole(players, passPlays, rushTarget, qb, sack, teamRushYpg, runGap) {
    assignRbCarries(players, rushTarget, teamRushYpg, runGap || 0);
  }

  function nearLine(value, line) {
    if (line == null || +line <= 0) return value;
    return Math.min(Math.max(value, +line * 0.94), +line * 1.06);
  }

  function recentRate(player) {
    if (player.rush_recent != null) return Math.max(0, +player.rush_recent);
    return Math.max(0, +player.rush_pg || 0);
  }

  function returnRamp(player) {
    const value = player.return_ramp == null ? 1 : +player.return_ramp;
    return Math.max(0.45, Math.min(1, value));
  }

  function lastNCarryMax(player) {
    const games = player.role_log || [];
    let mx = 0;
    for (let i = 0; i < games.length; i++) mx = Math.max(mx, +games[i].carries || 0);
    return mx;
  }

  function clampDepthTrial(players, trial) {
    (players || []).forEach(function (player) {
      if (player.pos !== "RB" || !player.box || !player.box.car) return;
      const cap = depthCarryCap(player);
      if (cap == null) return;
      const car = player.box.car[trial];
      if (car > cap && car > 0) {
        player.box.ryd[trial] *= cap / car;
        player.box.car[trial] = cap;
      }
    });
  }

  function clampDepthCarries(players) {
    (players || []).forEach(function (player) {
      if (player.pos !== "RB" || player.status === "out") return;
      const cap = depthCarryCap(player);
      if (cap == null) return;
      if (+player._gadget > cap) player._gadget = cap;
    });
  }

  function depthCarryCap(player) {
    const depth = player.depth | 0;
    const recentMax = lastNCarryMax(player);
    const role = +(player.role_carries || 0);
    const pg = +(player.rush_recent || player.rush_pg || 0);
    if (depth >= 2) return recentMax > 0 ? recentMax : Math.min(3, Math.max(role, pg, 0));
    if (depth === 1) {
      const cap = Math.max(recentMax, role, pg);
      return cap > 0 ? cap : null;
    }
    return null;
  }

  function assignRbCarries(players, rushTarget, teamRushYpg, runGap) {
    const backs = players.filter(function (player) { return player.pos === "RB" && player.status !== "out"; })
      .sort(function (a, b) { return a.depth - b.depth || recentRate(b) - recentRate(a); });
    if (!backs.length) return;
    const plans = backs.map(function (player, index) {
      let recent = recentRate(player) * returnRamp(player);
      let ypc = +(player._ypc || player.ypc || 4.4) || 4.4;
      ypc = Math.max(3.4, Math.min(5.3, ypc));
      let seasonYards = recent * ypc;
      const line = player.bookRush;
      const higher = backs.some(function (other) {
        return other !== player && other.bookRush != null && line != null && +other.bookRush >= +line * 1.5;
      });
      if (higher && line != null) {
        seasonYards = Math.min(seasonYards, +line * 1.35);
        recent = Math.min(recent, seasonYards / ypc);
      }
      let yards = seasonYards;
      let carries = recent;
      if (index < 2 && line != null && ypc > 0) {
        yards = nearLine(0.45 * seasonYards + 0.55 * +line, line);
        carries = yards / ypc;
      }
      if (index >= 2) {
        const own = recentRate(player);
        carries = Math.min(carries, own);
        yards = Math.min(yards, own * ypc);
      }
      const cap = depthCarryCap(player);
      if (cap != null) {
        carries = Math.min(carries, cap);
        yards = Math.min(yards, carries * ypc);
      }
      return [player, Math.max(0, carries), Math.max(0, yards)];
    });
    const priced = backs.map(function (player, index) { return index < 2 && player.bookRush != null ? index : -1; }).filter(function (index) { return index >= 0; });
    if (priced.length >= 2) {
      const left = priced[0], right = priced[1];
      const leftLine = +backs[left].bookRush, rightLine = +backs[right].bookRush;
      if (Math.min(leftLine, rightLine) > 0 && Math.max(leftLine, rightLine) / Math.min(leftLine, rightLine) <= 1.2) {
        const pair = plans[left][2] + plans[right][2];
        const lineShare = leftLine / (leftLine + rightLine);
        const formShare = pair ? plans[left][2] / pair : lineShare;
        const mixed = 0.5 * formShare + 0.5 * lineShare;
        [[left, mixed], [right, 1 - mixed]].forEach(function (pairShare) {
          const index = pairShare[0];
          const share = pairShare[1];
          const plan = plans[index];
          const newYards = pair * share;
          const ratio = plan[2] ? newYards / plan[2] : 1;
          plans[index] = [plan[0], plan[1] * ratio, newYards];
        });
      }
    }
    if (teamRushYpg) {
      const cap = +teamRushYpg * Math.max(0.92, Math.min(1.08, 1 + (+runGap || 0) * 0.004));
      const total = plans.reduce(function (sum, plan) { return sum + plan[2]; }, 0);
      if (total > cap && cap > 0) {
        const scale = cap / total;
        for (let index = 0; index < plans.length; index++) plans[index] = [plans[index][0], plans[index][1] * scale, plans[index][2] * scale];
      }
    }
    plans.forEach(function (plan, index) {
      if (index < 2 && plan[0].bookRush != null) {
        const yards = nearLine(plan[2], plan[0].bookRush);
        const ypc = Math.max(3.4, Math.min(5.3, +(plan[0]._ypc || 4.4)));
        plans[index] = [plan[0], ypc ? yards / ypc : plan[1], yards];
      }
    });
    plans.forEach(function (plan) {
      const player = plan[0];
      player._carry = 0;
      if (plan[1] < 0.15) { player._gadget = 0; return; }
      player._gadget = Math.min(plan[1], 22);
      if (!player._ypc) player._ypc = Math.max(3.55, Math.min(5.05, plan[2] / plan[1]));
    });
    fillRushTarget(backs, players, rushTarget);
  }

  function qbRushEstimate(players) {
    let n = 0;
    (players || []).forEach(function (player) {
      if (player.pos !== "QB" || player.status === "out") return;
      if (player._qbStarter === false) return;
      if (player._qbStarter || player.qb_rush_pg != null) n = Math.max(n, +player.qb_rush_pg || 0);
    });
    return n;
  }

  function fillRushTarget(backs, players, rushTarget) {
    if (!backs || !backs.length || !(+rushTarget > 0)) return;
    const need = Math.max(0, +rushTarget - qbRushEstimate(players));
    const total = backs.reduce(function (sum, player) { return sum + (+player._gadget || 0); }, 0);
    const deficit = need - total;
    if (deficit <= 0.75) return;
    const team = total + qbRushEstimate(players);
    // Always repair a collapsed backfield. Otherwise only refill when a real
    // RB role was vacated (including backs who never made the skill list's share).
    if (!vacatedKind(players, "carries") && team >= 20 && deficit < 6) return;
    function capFor(index) {
      if (index === 0) return 22;
      if (index === 1) return 12;
      return 6;
    }
    let left = deficit;
    const leadAdd = Math.min(left * 0.8, Math.max(0, capFor(0) - (+backs[0]._gadget || 0)));
    backs[0]._gadget = (+backs[0]._gadget || 0) + leadAdd;
    left -= leadAdd;
    for (let pass = 0; pass < 2 && left > 0.05; pass++) {
      for (let i = 0; i < backs.length && left > 0.05; i++) {
        const room = Math.max(0, capFor(i) - (+backs[i]._gadget || 0));
        if (room <= 0) continue;
        const take = Math.min(room, pass === 0 && i > 0 ? left / Math.max(1, backs.length - i) : left);
        backs[i]._gadget = (+backs[i]._gadget || 0) + take;
        left -= take;
      }
    }
  }

  function rosterTgtRate(row) {
    const unit = (row && row.unit) || {};
    const games = Math.max(0, +unit.g || 0);
    const tgts = Math.max(0, +unit.tgt_n || 0);
    if (games > 0 && tgts > 0) return tgts / games;
    return 0;
  }

  function ensureUsageKeys(player) {
    if (!player) return;
    if (player._carry == null) player._carry = 0;
    if (player._weight == null) player._weight = 0;
    if (player._gadget == null) player._gadget = 0;
  }

  function ensureLiveUsage(players) {
    (players || []).forEach(ensureUsageKeys);
  }

  function adoptRosterCatchers(side, live) {
    const players = (side && side.players) || [];
    const have = {};
    players.forEach(function (player) { have[normName(player.name)] = true; });
    (side && side.roster || []).forEach(function (row) {
      if (!row || row.status === "out") return;
      if (row.pos !== "WR" && row.pos !== "TE" && row.pos !== "RB") return;
      if (have[normName(row.name)]) return;
      const rate = rosterTgtRate(row);
      const games = +((row.unit || {}).g || 0);
      const tgts = +((row.unit || {}).tgt_n || 0);
      if (games < 4 && tgts < 20) return;
      if (rate < 1.5) return;
      const share = Math.min(0.08, rate / 32);
      const player = {
        name: row.name,
        pos: row.pos,
        status: row.status || "active",
        depth: 4,
        target: share,
        tgt_pg: rate || null,
        catch: 0.62,
        _ypr: 10,
        _open: 1,
        _weight: 0,
        from_roster: true,
      };
      players.push(player);
      live.push(player);
      have[normName(player.name)] = true;
    });
  }

  function catcherShare(player) {
    let share = Math.max(0, +player.target || 0);
    const route = (+player.route_pct || 0) * (+player.tprr || 0);
    if (route > share) share = route;
    if (share < 0.01 && +player.tgt_pg > 0) share = Math.max(share, +player.tgt_pg / 32);
    if (share < 0.005 && +player._weight > 0) share = Math.max(share, +player._weight / 32);
    if (player.pos === "TE") share *= V88.te_target;
    else if (player.pos === "RB") share *= V88.rb_target;
    return share;
  }

  function targetAttemptBudget(qb, passPlays, throwaway) {
    const att = qb && qb._cal_att != null ? +qb._cal_att : +passPlays;
    if (!(att > 0)) return 0;
    // Attempts already exclude sacks. Hold back typical throwaways so team
    // targets land at 0.93–0.95 of the QB's projected attempts.
    const raw = throwaway == null ? 0.06 : +throwaway;
    const keep = clamp(raw > 0 && raw < 0.12 ? 1 - raw : 0.94, 0.93, 0.95);
    return att * keep;
  }

  function anchorTeamTargets(players, live, side, qb, passPlays, throwaway) {
    // Team targets follow the QB's projected attempts (attempts minus
    // throwaways, about 0.93–0.95 of attempts). Book receiving yards must
    // not shrink the pool below that.
    adoptRosterCatchers(side, live);
    ensureLiveUsage(live);
    const skill = (live || []).filter(function (player) {
      return (player.pos === "RB" || player.pos === "WR" || player.pos === "TE") && player.status !== "out";
    });
    if (!skill.length) return;
    const budget = targetAttemptBudget(qb, passPlays, throwaway);
    if (!(budget > 0)) return;
    const weights = skill.map(catcherShare);
    let total = weights.reduce(function (sum, value) { return sum + value; }, 0);
    if (total <= 0) {
      skill.forEach(function (player, index) {
        weights[index] = player.pos === "WR" ? 1 : player.pos === "TE" ? 0.6 : 0.3;
      });
      total = weights.reduce(function (sum, value) { return sum + value; }, 0);
    }
    skill.forEach(function (player, index) {
      const next = budget * weights[index] / total;
      const prev = +player._weight || 0;
      const ratio = prev > 0.15 ? next / prev : null;
      player._weight = next;
      const catchRate = Math.max(0.45, Math.min(0.85, +(player.catch || 0.64)));
      if (ratio) {
        if (player._cal_rec != null) player._cal_rec = Math.max(0, +player._cal_rec * ratio);
        if (player._cal_yds != null) player._cal_yds = Math.max(0, +player._cal_yds * ratio);
      } else {
        if (player._cal_rec == null || +player._cal_rec < 0.05) player._cal_rec = next * catchRate;
        if (player._cal_yds == null || +player._cal_yds < 0.5) player._cal_yds = (+player._cal_rec || 0) * +(player._ypr || player.ypr || 11);
      }
      if (player._cal_rec != null) player._cal_rec = Math.min(+player._cal_rec, next * catchRate);
      if (player._cal_yds != null && +player._cal_rec > 0) {
        const ypr = +player._cal_yds / Math.max(0.2, +player._cal_rec || next * catchRate);
        player._cal_yds = (+player._cal_rec) * Math.max(4, Math.min(18, ypr || +(player._ypr || 11)));
      }
    });
  }

  function clampTeamCarries(players, rushTarget) {
    const live = (players || []).filter(function (player) { return player.status !== "out"; });
    const backs = live.filter(function (player) { return player.pos === "RB"; });
    let qbRush = 0;
    live.forEach(function (player) {
      if (player.pos === "QB" && (player._qbStarter || player === live.find(function (row) { return row.pos === "QB" && row._qbStarter; }))) {
        if (player._qbStarter) qbRush += +player._gadget || 0;
      }
    });
    let rb = backs.reduce(function (sum, player) { return sum + (+player._gadget || 0); }, 0);
    let team = rb + qbRush;
    if (team > 32 && rb > 0) {
      const scale = Math.max(0.05, (31.9 - qbRush) / rb);
      backs.forEach(function (player) {
        if (player._gadget) player._gadget = +player._gadget * scale;
      });
    }
    const floor = Math.max(20, Math.min(32, +rushTarget || 20));
    if (team < 20 && backs.length) {
      fillRushTarget(backs, live, floor);
    }
  }

  function pullReceivingYards(players) {
    players.forEach(function (player) {
      if ((player.pos !== "WR" && player.pos !== "TE" && player.pos !== "RB") || player.status === "out") return;
      const season = player.rec_pg;
      const line = player.bookRec;
      if (season == null && line == null) return;
      let yards = season == null ? +line : line == null ? +season : 0.45 * +season + 0.55 * +line;
      let catches = null;
      if (player.bookRecs != null) {
        const seasonRec = season == null ? null : +season / 11;
        catches = seasonRec == null ? +player.bookRecs : 0.45 * seasonRec + 0.55 * +player.bookRecs;
        catches = nearLine(catches, player.bookRecs);
      }
      if (line != null) yards = nearLine(yards, line);
      const ypt = Math.max(8, +(player._ypr || 11));
      let desired = Math.max(0, yards) / ypt;
      if (catches != null) desired = Math.min(desired, catches / 0.70);
      const cap = player.tgt_pg == null ? desired * 1.15 : +player.tgt_pg * 1.35;
      player._weight = Math.min(Math.max(0, desired), Math.max(0, cap));
    });
  }

  function poissonSf(lam, threshold) {
    if (threshold <= 0) return 1;
    let term = Math.exp(-lam);
    let total = term;
    for (let index = 1; index < threshold; index++) {
      term *= lam / index;
      total += term;
    }
    return Math.max(0, Math.min(1, 1 - total));
  }

  function lamFor(threshold, probability) {
    let lo = 0.02, hi = 16;
    for (let step = 0; step < 28; step++) {
      const mid = (lo + hi) / 2;
      if (poissonSf(mid, threshold) > probability) hi = mid;
      else lo = mid;
    }
    return (lo + hi) / 2;
  }

  function propMean(season, line, absBand, pctBand) {
    if (season == null && line == null) return null;
    let value = season != null && line != null ? 0.45 * +season + 0.55 * +line : line != null ? +line : +season;
    if (line != null && +line > 0) {
      if (absBand != null) value = Math.min(Math.max(value, +line - absBand), +line + absBand);
      else if (pctBand != null) value = Math.min(Math.max(value, +line * (1 - pctBand)), +line * (1 + pctBand));
    }
    return Math.max(0, value);
  }

  function spreadDraw(rng, mean, cv) {
    if (mean <= 0) return 0;
    const u1 = Math.max(rng(), 1e-12);
    const u2 = rng();
    const z = Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
    return Math.max(0, mean + z * mean * cv);
  }

  function pricedOffers(offers) {
    return (offers || []).filter(function (offer) {
      return offer && offer.line != null && offer.over != null;
    }).map(function (offer) { return { line: +offer.line, over: +offer.over }; });
  }

  function phi(z) {
    const sign = z < 0 ? -1 : 1;
    const a = Math.abs(z);
    const t = 1 / (1 + 0.3275911 * a);
    const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-a * a);
    return 0.5 * (1 + sign * y);
  }

  function normsinv(p) {
    p = Math.min(Math.max(+p, 1e-6), 1 - 1e-6);
    const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.3577518672690, -30.66479806614716, 2.506628277459239];
    const b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572];
    const c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
    const d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
    if (p < 0.02425) {
      const q = Math.sqrt(-2 * Math.log(p));
      return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
    }
    if (p > 0.97575) {
      const q = Math.sqrt(-2 * Math.log(1 - p));
      return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
    }
    const q = p - 0.5;
    const r = q * q;
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
  }

  function yardMean(season, line, price, cv) {
    cv = cv || 0.42;
    const american = +price;
    const marketP = american > 0 ? 100 / (american + 100) : Math.abs(american) / (Math.abs(american) + 100);
    const modelP = season != null && +season > 0 ? 1 - phi((+line - +season) / (cv * +season)) : marketP;
    let blended = 0.45 * modelP + 0.55 * marketP;
    blended = Math.min(Math.max(blended, marketP - 0.03), marketP + 0.03);
    blended = Math.min(Math.max(blended, 0.04), 0.96);
    const z = normsinv(1 - blended);
    const denom = 1 + z * cv;
    if (Math.abs(denom) < 0.08) return +line;
    return Math.max(0, +line / denom);
  }

  function tdLambda(rate, line, price) {
    const threshold = Math.floor(+line) + 1;
    let american = +price;
    if (american > -100 && american < 100) american = american >= 0 ? 100 : -100;
    const marketP = american > 0 ? 100 / (american + 100) : Math.abs(american) / (Math.abs(american) + 100);
    const modelP = poissonSf(+rate, threshold);
    let blended = 0.45 * modelP + 0.55 * marketP;
    blended = Math.min(Math.max(blended, marketP - 0.03), marketP + 0.03);
    return lamFor(threshold, Math.min(Math.max(blended, 0.02), 0.95));
  }

  function fitSkill(skill, bookKey, calKey, target, total) {
    if (target == null || !(+target > 0 && total > 0)) return;
    const flexible = skill.filter(function (player) { return player[bookKey] == null && player[calKey]; });
    const flex = flexible.reduce(function (sum, player) { return sum + +player[calKey]; }, 0);
    const pinned = total - flex;
    if (flex <= 0) return;
    // Unpriced players absorb only a modest share of the gap (mirrors Python FIT_SCALE_MIN/MAX).
    const scale = Math.min(1.3, Math.max(0.6, (+target - pinned) / flex));
    flexible.forEach(function (player) { player[calKey] = +player[calKey] * scale; });
  }

  function recencyMult(player, kind) {
    const trend = (player && player.trend) || {};
    const blob = trend[kind] || {};
    let l3 = blob.l3, szn = blob.szn, games = trend.games || 0;
    if (l3 == null || !szn) {
      l3 = player[kind === "tgt" ? "tgt_share_l3" : "car_share_l3"];
      szn = player[kind === "tgt" ? "tgt_share_szn" : "car_share_szn"];
      games = player.trend_games_l3 || games;
    }
    if (l3 == null || !szn || games < 2) return 1;
    return clamp(1 + 0.35 * clamp(+l3 / +szn - 1, -0.4, 0.5), 0.85, 1.18);
  }

  function zoneTdMult(player, kind) {
    const rz = player[kind === "tgt" ? "rz_tgt_share" : "rz_car_share"];
    const gl = player[kind === "tgt" ? "gl_tgt_share" : "gl_car_share"];
    let vol = player[kind === "tgt" ? "tgt_share_szn" : "car_share_szn"];
    if (vol == null) vol = ((player.trend || {})[kind] || {}).szn;
    if (rz == null && gl == null) return 1;
    vol = +vol || 0;
    let lift = 1;
    if (rz != null) lift += 0.25 * (+rz - vol);
    if (gl != null) lift += 0.20 * (+gl - vol);
    return clamp(lift, 0.8, 1.35);
  }

  function setTouchdowns(players, implied) {
    const scale = clamp(+implied / 22.5, 0.72, 1.35);
    const live = [];
    players.forEach(function (player) {
      if (player.status === "out") {
        player._lam_rtd = 0;
        player._lam_ctd = 0;
        return;
      }
      let carries = +player._gadget || 0;
      if (carries <= 0 && player.pos === "QB") carries = +player.qb_rush_pg || 0;
      let recs = player._cal_rec == null ? (+player.rec_g || 0) : +player._cal_rec;
      if (player.pos === "QB") recs = 0;
      const rushPer = player.rush_td_per == null ? (+player.rtd || 0) : +player.rush_td_per;
      const recPer = player.rec_td_per == null ? (+player.ptd || 0) : +player.rec_td_per;
      player._lam_rtd = Math.max(0, carries * rushPer * scale) * zoneTdMult(player, "car");
      player._lam_ctd = Math.max(0, recs * recPer * scale) * zoneTdMult(player, "tgt");
      live.push(player);
    });
    const total = live.reduce(function (sum, player) { return sum + player._lam_rtd + player._lam_ctd; }, 0);
    const target = Math.max(0.8, +implied / 7);
    if (total > 0) {
      const factor = clamp(target / total, 0.45, 1.7);
      live.forEach(function (player) {
        player._lam_rtd *= factor;
        player._lam_ctd *= factor;
      });
    }
    live.forEach(anchorAnytime);
  }

  function anchorAnytime(player) {
    const rush = +player._lam_rtd || 0;
    const rec = +player._lam_ctd || 0;
    const have = rush + rec;
    const model = have > 0 ? 1 - Math.exp(-have) : 0;
    let market = null;
    if (player.any_yes != null) {
      const american = +player.any_yes;
      market = american > 0 ? 100 / (american + 100) : Math.abs(american) / (Math.abs(american) + 100);
    } else if (player.bookTd != null) market = +player.bookTd;
    if (market == null) {
      // No book price: lift the raw model before it is used (v88).
      if (have > 0) {
        const f = -Math.log(Math.max(1e-6, 1 - v88Td(model, player.pos))) / have;
        player._lam_rtd = rush * f;
        player._lam_ctd = rec * f;
      }
      return;
    }
    let blended = 0.45 * model + 0.55 * market;
    blended = Math.min(Math.max(blended, market - 0.03), market + 0.03);
    blended = v88Td(blended, player.pos);
    if (player.any_yes != null && +player.any_yes >= 150) blended = Math.min(blended, market);
    blended = Math.min(Math.max(blended, 0.005), 0.85);
    const want = -Math.log(Math.max(1e-6, 1 - blended));
    if (have <= 0) {
      if (player.pos === "QB") { player._lam_rtd = want; player._lam_ctd = 0; }
      else if (player.pos === "RB") { player._lam_rtd = want * 0.72; player._lam_ctd = want * 0.28; }
      else { player._lam_rtd = want * 0.08; player._lam_ctd = want * 0.92; }
      return;
    }
    const factor = want / have;
    player._lam_rtd = rush * factor;
    player._lam_ctd = rec * factor;
  }

  
  function starterVolume(qb, att) {
    if (!qb) return false;
    if (att != null) return +att >= 15;
    return +(qb.dropbacks || 0) >= 80;
  }

  function passingPriors(qb, att, comp, pyd, ptd) {
    const leagueAtt = 32, leagueCmp = 0.645, leagueYpa = 7, leagueTda = 0.046, minCmp = 0.55;
    const cmpRt = Math.min(0.75, Math.max(minCmp, +(qb.comp || qb.qb_base_comp || leagueCmp)));
    const ypa = Math.min(8.5, Math.max(6.0, +(qb.ypa || qb.qb_base_ypa || leagueYpa)));
    const tda = Math.min(0.08, Math.max(0.035, +(qb.ptd || leagueTda)));
    let filledComp = false;
    if (att == null) att = leagueAtt;
    att = Math.min(42, Math.max(24, +att));
    if (comp == null) { comp = att * cmpRt; filledComp = true; }
    if (pyd == null) pyd = att * ypa;
    if (ptd == null || +ptd < 0.15) ptd = Math.min(2.2, Math.max(1.0, att * tda));
    if (filledComp && att > 0 && +comp / att < minCmp) comp = att * minCmp;
    return { att, comp, pyd, ptd };
  }

  function flagVolume(player, kind, value, bound, detail) {
    if (typeof console !== "undefined" && console.warn) {
      console.warn("volume clamp:", player && player.name, kind, detail);
    }
  }

  function clampCalibratedVolume(players, qb) {
    if (qb) {
      let att = qb._cal_att;
      let comp = qb._cal_comp;
      let pyd = qb._cal_pyd;
      if (att && att > 0 && comp != null) {
        const rate = +comp / +att;
        if (rate < 0.55) {
          flagVolume(qb, "comp_pct", rate, 0.55, comp.toFixed(1) + "/" + att.toFixed(1) + " below 55%");
          qb._cal_comp = +att * 0.55;
          comp = qb._cal_comp;
        } else if (rate > 0.75) {
          flagVolume(qb, "comp_pct", rate, 0.75, comp.toFixed(1) + "/" + att.toFixed(1) + " above 75%");
          qb._cal_comp = +att * 0.75;
          comp = qb._cal_comp;
        }
      }
      if (comp && comp > 0 && pyd != null) {
        const ypc = +pyd / +comp;
        if (ypc < 8) {
          flagVolume(qb, "yards_per_comp", ypc, 8, pyd.toFixed(1) + "/" + comp.toFixed(1) + " below 8");
          qb._cal_pyd = +comp * 8;
        } else if (ypc > 14) {
          flagVolume(qb, "yards_per_comp", ypc, 14, pyd.toFixed(1) + "/" + comp.toFixed(1) + " above 14");
          qb._cal_pyd = +comp * 14;
        }
      }
    }
    (players || []).forEach(function (player) {
      if (["WR", "TE"].indexOf(player.pos) < 0) return;
      const rec = player._cal_rec;
      const yds = player._cal_yds;
      if (rec && rec > 0 && yds != null) {
        const ypr = +yds / +rec;
        if (ypr < 8) {
          flagVolume(player, "yards_per_rec", ypr, 8, yds.toFixed(1) + "/" + rec.toFixed(1) + " below 8");
          player._cal_yds = +rec * 8;
        } else if (ypr > 14) {
          flagVolume(player, "yards_per_rec", ypr, 14, yds.toFixed(1) + "/" + rec.toFixed(1) + " above 14");
          player._cal_yds = +rec * 14;
        }
      }
    });
  }

  function dvpMult(player, key) {
    const value = +(player && player[key]);
    return Number.isFinite(value) && value > 0 ? Math.min(1.15, Math.max(0.85, value)) : 1;
  }

  function setMarketMeans(players, qb) {
    const skill = players.filter(function (player) { return (player.pos === "WR" || player.pos === "TE" || player.pos === "RB") && player.status !== "out"; });
    skill.forEach(function (player) {
      const base = player._base_tgt == null ? +player._weight || 0 : +player._base_tgt;
      let seasonRec = player.rec_g == null ? null : +player.rec_g;
      if (seasonRec == null) seasonRec = base * Math.max(0.45, +(player.catch || 0.64)) * 0.85;
      let seasonYds = player.rec_pg == null ? null : +player.rec_pg;
      if (seasonYds == null && seasonRec != null) seasonYds = seasonRec * +(player.ypr || player._ypr || 10);
      if (seasonRec != null) seasonRec *= dvpMult(player, "dvp_rec");
      if (seasonYds != null) seasonYds *= dvpMult(player, "dvp_yds");
      const haircut = practiceMult(player);
      if (seasonRec != null) seasonRec *= haircut;
      if (seasonYds != null) seasonYds *= haircut;
      const recLams = [];
      if (seasonRec != null) (player.rec_offers || []).forEach(function (offer) { recLams.push(recLambda(+seasonRec, offer.line, offer.over)); });
      const yardMeans = [];
      (player.yard_offers || []).forEach(function (offer) { yardMeans.push(yardCenter(seasonYds, offer.line, offer.over, REC_CV)); });
      player._cal_rec = recLams.length ? recLams.reduce(function (sum, value) { return sum + value; }, 0) / recLams.length : propMean(seasonRec, player.bookRecs, 0, null);
      player._cal_yds = yardMeans.length ? yardMeans.reduce(function (sum, value) { return sum + value; }, 0) / yardMeans.length : propMean(seasonYds, player.bookRec, null, 0.05);
      let tdRate = player.td_pg == null ? (+player.rtd || 0) + (+player.ptd || 0) : +player.td_pg;
      const modelP = 1 - Math.exp(-Math.max(tdRate || 0, 0));
      if (player.bookTd != null) {
        const blended = 0.45 * modelP + 0.55 * +player.bookTd;
        player._cal_any = Math.min(Math.max(blended, +player.bookTd * 0.90), +player.bookTd * 1.10);
      } else player._cal_any = modelP;
    });
    if (!qb) return;
    let att = qb.att_pg == null ? null : +qb.att_pg;
    let comp = qb.comp_pg == null ? null : +qb.comp_pg;
    let pyd = qb.pass_yds_pg == null ? null : +qb.pass_yds_pg;
    let ptd = qb.pass_td_pg == null ? null : +qb.pass_td_pg;
    if (att != null && att < 15) att = comp = pyd = ptd = null;
    const filled = passingPriors(qb, att, comp, pyd, ptd);
    att = filled.att; comp = filled.comp; pyd = filled.pyd; ptd = filled.ptd;
    if (pyd == null && att != null) pyd = att * +(qb.ypa || 6.5);
    if (pyd != null) pyd *= dvpMult(qb, "dvp_pass");
    const qbCut = practiceMult(qb);
    if (qbCut < 1) {
      if (att != null) att *= qbCut;
      if (comp != null) comp *= qbCut;
      if (pyd != null) pyd *= qbCut;
    }
    qb._cal_att = propMean(att, null, null, null);
    qb._cal_comp = propMean(comp, qb.bookComp, 0.40, null);
    qb._cal_pyd = propMean(pyd, qb.bookPass, null, 0.05);
    const tdLams = [];
    if (ptd != null) (qb.td_offers || []).forEach(function (offer) { tdLams.push(tdLambda(+ptd, offer.line, offer.over)); });
    if (tdLams.length) qb._cal_ptd = tdLams.reduce(function (sum, value) { return sum + value; }, 0) / tdLams.length;
    else if (qb.bookPassTd != null && qb.td_over != null && ptd != null) qb._cal_ptd = tdLambda(+ptd, qb.bookPassTd, qb.td_over);
    else {
      const center = qb.bookPassTd != null && +qb.bookPassTd <= 0.5 ? 0.85 : qb.bookPassTd;
      qb._cal_ptd = propMean(ptd, center, 0.25, null);
    }
    if (qb._cal_att != null) qb._cal_att = Math.min(42, Math.max(24, +qb._cal_att));
    if (qb._cal_att != null) {
      // v88: fewer attempts, more yards per attempt. Completions keep their rate.
      const before = +qb._cal_att;
      const after = Math.max(24, before - V88.qb_att_delta);
      const ratio = after / before;
      qb._cal_att = after;
      if (qb._cal_comp != null) qb._cal_comp = +qb._cal_comp * ratio;
      if (qb._cal_pyd != null) qb._cal_pyd = +qb._cal_pyd * ratio * V88.qb_ypa_mult;
    }
    const skillRec = skill.reduce(function (sum, player) { return sum + (+player._cal_rec || 0); }, 0);
    const skillYds = skill.reduce(function (sum, player) { return sum + (+player._cal_yds || 0); }, 0);
    if (qb._cal_comp == null) qb._cal_comp = skillRec || null;
    if (qb._cal_pyd == null) qb._cal_pyd = skillYds || null;
    clampCalibratedVolume(skill, qb);
    fitSkill(skill, "bookRecs", "_cal_rec", qb._cal_comp, skillRec);
    fitSkill(skill, "bookRec", "_cal_yds", qb._cal_pyd, skillYds);
    clampCalibratedVolume(skill, qb);
  }

  function apportion(total, weights) {
    if (total <= 0 || !weights.length) return weights.map(function () { return 0; });
    const pool = weights.reduce(function (sum, value) { return sum + value; }, 0) || 1;
    const exact = weights.map(function (value) { return total * value / pool; });
    const base = exact.map(function (value) { return Math.floor(value); });
    let left = total - base.reduce(function (sum, value) { return sum + value; }, 0);
    const order = exact.map(function (value, index) { return index; }).sort(function (a, b) {
      const frac = (exact[b] - base[b]) - (exact[a] - base[a]);
      return frac || a - b;
    });
    for (let i = 0; i < left; i++) base[order[i]] += 1;
    return base;
  }


  function expectedFrac(pos, favoredBy, total) {
    const p = injuryP(pos);
    const eInj = 1 - 0.5 * p;
    let pBlow = 0.08;
    if (favoredBy != null && +favoredBy >= 6) pBlow += 0.07;
    if (total != null && +total >= 51) pBlow += 0.03;
    return Math.max(0.80, eInj * (1 - pBlow * 0.22));
  }

  function injuryP(pos) {
    if (pos === "QB") return 0.04;
    if (pos === "RB") return 0.045;
    if (pos === "WR" || pos === "TE") return 0.03;
    return 0;
  }

  function blowoutKeep(margin, favoredBy, total, rng, forced) {
    const gate = forced ? 14 : 21;
    if (margin == null || +margin < gate) return 1;
    let extra = Math.min(1, (+margin - gate) / 14);
    let prob = 0.25 + 0.55 * extra;
    if (favoredBy != null && +favoredBy >= 6) prob += 0.15;
    if (total != null && +total >= 51) prob += 0.05;
    if (forced) prob += 0.20;
    if (rng() < Math.min(0.92, prob)) return 0.72 + 0.12 * rng();
    return 1;
  }

  function drawFrac(player, rng, margin, favoredBy, total, forced) {
    let frac = Math.max(0.88, Math.min(1, 1 + 0.05 * gauss(rng)));
    if (rng() < injuryP(player.pos)) frac *= rng();
    frac *= blowoutKeep(margin, favoredBy, total, rng, forced);
    return Math.max(0, Math.min(1, frac));
  }

  function gauss(rng) {
    const u1 = Math.max(rng(), 1e-12);
    const u2 = rng();
    return Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
  }

  function backupsFor(players, starter) {
    return players.filter(function (player) {
      return player !== starter && player.pos === starter.pos && player.status !== "out" && player.status !== "ir" && player.status !== "IR";
    }).sort(function (a, b) { return (+a.depth || 8) - (+b.depth || 8); });
  }

  function ensureBox(player, key, length) {
    player.box = player.box || {};
    if (!player.box[key] || player.box[key].length < length) {
      const next = new Array(length).fill(0);
      if (player.box[key]) for (let i = 0; i < player.box[key].length; i++) next[i] = player.box[key][i];
      player.box[key] = next;
    }
    return player.box[key];
  }

  function scaleTrial(players, fracs, trial, expected) {
    expected = expected || new Map();
    players.forEach(function (player) {
      const e = +(expected.get(player) || 1);
      const keys = player.pos === "QB" ? ["att","comp","pyd","ptd","int","rtd"] : ["rec","cyd","tgt","ctd","car","ryd","rtd"];
      if (e < 0.999 && player.box) {
        keys.forEach(function (key) { if (player.box[key]) player.box[key][trial] = +player.box[key][trial] / e; });
      }
      const frac = fracs.get(player);
      if (frac == null || frac >= 0.995) return;
      const lost = 1 - frac;
      const dests = backupsFor(players, player);
      const box = player.box || {};
      if (player.pos === "QB") {
        const att = +((box.att && box.att[trial]) || 0);
        const lostAtt = att * lost;
        ["att", "comp", "pyd", "ptd", "int", "rtd"].forEach(function (key) {
          if (box[key]) box[key][trial] = +box[key][trial] * frac;
        });
        if (dests.length && lostAtt > 0) {
          const backup = dests[0];
          const n = (box.att && box.att.length) || (trial + 1);
          const comp = Math.min(Math.max(+(backup.comp || 0.60), 0.50), 0.70);
          const ypa = Math.min(+(backup.ypa || 6.4), 6.4);
          ensureBox(backup, "att", n)[trial] += lostAtt;
          ensureBox(backup, "comp", n)[trial] += lostAtt * comp;
          ensureBox(backup, "pyd", n)[trial] += lostAtt * ypa;
          ensureBox(backup, "ptd", n)[trial] += lostAtt * +(backup.ptd || 0.035);
        }
        return;
      }
      const shares = dests.length > 1 ? [0.7, 0.3] : dests.length ? [1] : [];
      ["rec", "cyd", "tgt", "ctd", "car", "ryd", "rtd"].forEach(function (key) {
        if (!box[key]) return;
        const amount = +box[key][trial] * lost;
        box[key][trial] = +box[key][trial] * frac;
        dests.slice(0, 2).forEach(function (dest, index) {
          ensureBox(dest, key, box[key].length)[trial] += amount * shares[index];
        });
      });
    });
  }

  // Passing-game guardrails. The QB's line is the reference; receivers split it up and never add to it.
  // Python twin: hub/sim_guard.py. Keep the bands identical.
  const GUARD_KEEP = 0.94;
  const GUARD_SHARE_SD = 0.6;
  // The mean-level fit stays inside each band by this much; per-game noise moves simulated averages a little.
  const GUARD_YPR_MARGIN = 1.0;
  const GUARD_CATCH_MARGIN = 0.02;
  const GUARD_SLACK_YPR = 1.5;
  const GUARD_SLACK_CATCH = 0.08;
  const GUARD_YPR = { WR: [8, 17], TE: [7, 14], RB: [4, 11] };
  const GUARD_CATCH = { WR: [0.55, 0.82], TE: [0.58, 0.85], RB: [0.65, 0.92] };
  const GUARD_COMP = [0.55, 0.75];
  const GUARD_YPC = [8, 14];
  const GUARD_PASS = [120, 420];
  const GUARD_CARRIES = [18, 35];
  const GUARD_TGT = [0.92, 0.96];
  const GUARD_POS = { WR: 1, TE: 1, RB: 1 };

  function guardBand(table, pos) { return table[pos] || table.WR; }
  function guardInner(table, pos) {
    const band = guardBand(table, pos);
    return table === GUARD_CATCH ? [band[0] + GUARD_CATCH_MARGIN, band[1]] : [band[0], band[1] - GUARD_YPR_MARGIN];
  }
  function guardNum(value, fallback) {
    const n = +value;
    return value == null || value === "" || !isFinite(n) ? fallback : n;
  }

  function enforcePassingGuardrails(live, qb, label) {
    const log = [];
    if (!qb || qb._cal_att == null) return log;
    const att = +qb._cal_att;
    if (!(att > 0)) return log;
    let comp = guardNum(qb._cal_comp, att * 0.645);
    const rate = comp / att;
    if (rate < GUARD_COMP[0] || rate > GUARD_COMP[1]) {
      const fixed = att * clamp(rate, GUARD_COMP[0], GUARD_COMP[1]);
      log.push(label + " QB comp " + comp.toFixed(1) + "/" + att.toFixed(1) + " outside band -> " + fixed.toFixed(1));
      comp = fixed;
    }
    let pyd = guardNum(qb._cal_pyd, comp * 11.5);
    const ypc = comp > 0 ? pyd / comp : 0;
    if (comp > 0 && (ypc < GUARD_YPC[0] || ypc > GUARD_YPC[1])) {
      const fixed = comp * clamp(ypc, GUARD_YPC[0], GUARD_YPC[1]);
      log.push(label + " QB yds/comp " + ypc.toFixed(1) + " outside band -> pass yds " + fixed.toFixed(1));
      pyd = fixed;
    }
    if (pyd < GUARD_PASS[0] || pyd > GUARD_PASS[1]) {
      const fixed = clamp(pyd, GUARD_PASS[0], GUARD_PASS[1]);
      log.push(label + " QB pass yds " + pyd.toFixed(1) + " -> " + fixed.toFixed(1));
      pyd = fixed;
    }
    qb._cal_comp = comp;
    qb._cal_pyd = pyd;
    const pool = (live || []).filter(function (player) {
      return GUARD_POS[player.pos] && !isOut(player) && (+player._weight > 0 || +player._cal_rec > 0);
    });
    if (pool.length) fitReceivers(pool, qb, att, comp, pyd, label, log);
    guardCarries(live, qb, label, log);
    return log;
  }

  function fitReceivers(pool, qb, att, comp, pyd, label, log) {
    const budget = att * GUARD_KEEP;
    let weights = pool.map(function (player) {
      let w = +player._weight || 0;
      if (!(w > 0)) w = (+player._cal_rec || 0) / Math.max(0.5, guardNum(player.catch, 0.64));
      return Math.max(0, w);
    });
    const totalW = weights.reduce(function (a, b) { return a + b; }, 0);
    if (!(totalW > 0)) return;
    weights = weights.map(function (w) { return w * budget / totalW; });
    const catches = pool.map(function (player) {
      const band = guardInner(GUARD_CATCH, player.pos);
      return clamp(guardNum(player.catch, 0.64), band[0], band[1]);
    });
    let scale = 1;
    let recs = weights.map(function (w, i) { return w * catches[i]; });
    for (let pass = 0; pass < 8; pass++) {
      let raw = 0;
      weights.forEach(function (w, i) { raw += w * catches[i]; });
      raw *= scale;
      if (!(raw > 0)) break;
      scale *= comp / raw;
      recs = weights.map(function (w, i) {
        const band = guardInner(GUARD_CATCH, pool[i].pos);
        return clamp(w * catches[i] * scale, w * band[0], w * band[1]);
      });
      const got = recs.reduce(function (a, b) { return a + b; }, 0);
      if (Math.abs(got - comp) < 1e-3) break;
      scale *= comp / got;
    }
    const gotRec = recs.reduce(function (a, b) { return a + b; }, 0);
    if (Math.abs(gotRec - comp) > 0.05) {
      log.push(label + " receptions " + gotRec.toFixed(1) + " cannot reach completions " + comp.toFixed(1));
      comp = gotRec;
      qb._cal_comp = comp;
    }
    const basis = pool.map(function (player) {
      const band = guardInner(GUARD_YPR, player.pos);
      const calRec = +player._cal_rec || 0;
      const calYds = +player._cal_yds || 0;
      const fromCal = calRec > 0.05 && calYds > 0 ? clamp(calYds / calRec, band[0], band[1]) : null;
      const yprTrim = player.pos === "TE" ? V88.te_ypr : player.pos === "RB" ? V88.rb_ypr : 1;
      const model = clamp(guardNum(player._ypr, 11) * yprTrim, band[0], band[1]);
      return fromCal == null ? model : clamp(0.8 * model + 0.2 * fromCal, band[0], band[1]);
    });
    let sy = 1;
    let yprs = basis.slice();
    for (let pass = 0; pass < 8; pass++) {
      let raw = 0;
      recs.forEach(function (r, i) { raw += r * basis[i]; });
      raw *= sy;
      if (!(raw > 0)) break;
      sy *= pyd / raw;
      yprs = basis.map(function (b, i) {
        const band = guardInner(GUARD_YPR, pool[i].pos);
        return clamp(b * sy, band[0], band[1]);
      });
      let got = 0;
      recs.forEach(function (r, i) { got += r * yprs[i]; });
      if (Math.abs(got - pyd) < 1e-2) break;
      sy *= pyd / got;
    }
    let gotY = 0;
    recs.forEach(function (r, i) { gotY += r * yprs[i]; });
    if (Math.abs(gotY - pyd) > 0.5) {
      log.push(label + " receiver yards " + gotY.toFixed(1) + " cannot reach QB pass yards " + pyd.toFixed(1));
      qb._cal_pyd = gotY;
    }
    let before = 0;
    pool.forEach(function (player) { before += +player._cal_yds || 0; });
    if (Math.abs(before - pyd) > 0.06 * pyd) log.push(label + " receiver yards " + Math.round(before) + " vs QB " + Math.round(pyd) + ": normalized");
    pool.forEach(function (player, i) {
      player._weight = weights[i];
      player._cal_rec = recs[i];
      player._cal_yds = recs[i] * yprs[i];
    });
  }

  function guardCarries(live, qb, label, log) {
    const backs = (live || []).filter(function (player) { return player.pos === "RB" && !isOut(player); });
    const qbRush = +(qb && qb._gadget) || 0;
    const rb = backs.reduce(function (sum, player) { return sum + (+player._gadget || 0); }, 0);
    const team = rb + qbRush;
    if (!(rb > 0) || (team >= GUARD_CARRIES[0] && team <= GUARD_CARRIES[1])) return;
    const want = clamp(team, GUARD_CARRIES[0], GUARD_CARRIES[1]);
    const scale = Math.max(0.05, (want - qbRush) / rb);
    log.push(label + " team carries " + team.toFixed(1) + " -> " + want.toFixed(1));
    backs.forEach(function (player) { if (player._gadget) player._gadget = +player._gadget * scale; });
  }

  function apportionInt(total, weights) {
    const out = weights.map(function () { return 0; });
    if (!(total > 0) || !weights.length) return out;
    let pool = weights.reduce(function (a, b) { return a + b; }, 0);
    if (!(pool > 0)) { weights = weights.map(function () { return 1; }); pool = weights.length; }
    const exact = weights.map(function (w) { return total * w / pool; });
    let left = total;
    exact.forEach(function (v, i) { out[i] = Math.floor(v); left -= out[i]; });
    const order = exact.map(function (v, i) { return i; }).sort(function (a, b) {
      const fa = exact[a] - Math.floor(exact[a]);
      const fb = exact[b] - Math.floor(exact[b]);
      return fb - fa || a - b;
    });
    for (let k = 0; k < left; k++) out[order[k]] += 1;
    return out;
  }

  // Make one simulated game add up: receptions to completions, yards to the QB, targets to attempts.
  function reconcileReceivingTrial(skill, qb, trial, rng) {
    if (!qb || !skill.length || !qb.box) return;
    const comp = Math.round(qb.box.comp[trial]);
    const pyd = qb.box.pyd[trial];
    const att = Math.round(qb.box.att[trial]);
    const means = skill.map(function (player) { return Math.max(0, +player._cal_rec || 0); });
    // Who catches the ball this game: each player's share moves around his own mean.
    const shares = means.map(function (mean) {
      const z = Math.sqrt(-2 * Math.log(Math.max(1e-12, rng()))) * Math.cos(2 * Math.PI * rng());
      return mean * Math.exp(GUARD_SHARE_SD * z - 0.5 * GUARD_SHARE_SD * GUARD_SHARE_SD);
    });
    const sumShare = shares.reduce(function (a, b) { return a + b; }, 0);
    const newRec = apportionInt(comp, sumShare > 0 ? shares : means);
    let yds = skill.map(function (player, i) {
      const count = newRec[i];
      if (count <= 0) return 0;
      const calRec = +player._cal_rec || 0;
      const ypr = calRec > 0.05 ? (+player._cal_yds || 0) / calRec : 11;
      const sd = 0.55 / Math.sqrt(Math.max(1, count));
      const z = Math.sqrt(-2 * Math.log(Math.max(1e-12, rng()))) * Math.cos(2 * Math.PI * rng());
      return count * ypr * Math.exp(sd * z - 0.5 * sd * sd);
    });
    let totalY = yds.reduce(function (a, b) { return a + b; }, 0);
    if (!(totalY > 0) && pyd > 0 && comp > 0) {
      yds = newRec.map(function (v) { return v; });
      totalY = yds.reduce(function (a, b) { return a + b; }, 0);
    }
    const scale = totalY > 0 ? pyd / totalY : 0;
    const misses = Math.max(0, Math.round(att * GUARD_KEEP) - comp);
    const missW = skill.map(function (player, i) {
      const w = +player._weight || 0, r = +player._cal_rec || 0;
      const c = w > 0 && r > 0 ? clamp(r / w, 0.3, 0.95) : 0.62;
      return newRec[i] * (1 - c) / c + 0.05 * Math.max(0, w - r) + 1e-6;
    });
    const extra = skill.map(function () { return 0; });
    if (misses) {
      const pool = missW.reduce(function (a, b) { return a + b; }, 0);
      for (let k = 0; k < misses; k++) {
        const pick = rng() * pool;
        let acc = 0;
        let chosen = skill.length - 1;
        for (let i = 0; i < missW.length; i++) {
          acc += missW[i];
          if (pick <= acc) { chosen = i; break; }
        }
        extra[chosen] += 1;
      }
    }
    skill.forEach(function (player, i) {
      player.box.rec[trial] = newRec[i];
      player.box.cyd[trial] = yds[i] * scale;
      player.box.tgt[trial] = newRec[i] + extra[i];
    });
  }

  function validateSim(sim, label) {
    const bad = [];
    ["away", "home"].forEach(function (key) {
      const side = (sim || {})[key] || {};
      const tag = ((label || "") + " " + key).trim();
      const players = side.players || [];
      const qbs = players.filter(function (player) { return player.pos === "QB"; });
      const qb = qbs.sort(function (a, b) { return (b.att || 0) - (a.att || 0); })[0];
      if (!qb || (qb.att || 0) < 5) return;
      const att = +qb.att, comp = +qb.comp, pyd = +qb.passYds;
      const skill = players.filter(function (player) { return GUARD_POS[player.pos]; });
      let tgt = 0, rec = 0, yds = 0, car = 0;
      skill.forEach(function (player) { tgt += +player.targets || 0; rec += +player.rec || 0; yds += +player.recYds || 0; });
      players.forEach(function (player) { if (player.pos === "RB" || player.pos === "QB") car += +player.carries || 0; });
      if (Math.abs(yds - pyd) > Math.max(3, 0.03 * pyd)) bad.push(tag + ": receivers " + yds.toFixed(1) + " yds vs QB " + pyd.toFixed(1));
      if (Math.abs(rec - comp) > Math.max(0.3, 0.03 * comp)) bad.push(tag + ": receptions " + rec.toFixed(1) + " vs completions " + comp.toFixed(1));
      const ratio = att ? tgt / att : 0;
      if (ratio < GUARD_TGT[0] - 0.02 || ratio > GUARD_TGT[1] + 0.02) bad.push(tag + ": targets " + tgt.toFixed(1) + " / attempts " + att.toFixed(1) + " = " + ratio.toFixed(3));
      if (pyd < GUARD_PASS[0] || pyd > GUARD_PASS[1]) bad.push(tag + ": pass yards " + pyd.toFixed(1));
      if (car < GUARD_CARRIES[0] - 0.5 || car > GUARD_CARRIES[1] + 0.5) bad.push(tag + ": carries " + car.toFixed(1));
      skill.forEach(function (player) {
        const r = +player.rec || 0, t = +player.targets || 0, y = +player.recYds || 0;
        if (r >= 1) {
          const band = guardBand(GUARD_YPR, player.pos);
          const ypr = y / r;
          if (ypr < band[0] - GUARD_SLACK_YPR || ypr > band[1] + GUARD_SLACK_YPR) bad.push(tag + ": " + player.name + " " + player.pos + " " + ypr.toFixed(1) + " yds/rec");
        }
        if (t >= 1.5) {
          const band = guardBand(GUARD_CATCH, player.pos);
          const cr = r / t;
          if (cr < band[0] - GUARD_SLACK_CATCH || cr > band[1] + GUARD_SLACK_CATCH) bad.push(tag + ": " + player.name + " " + player.pos + " catch " + Math.round(cr * 100) + "%");
        }
      });
    });
    return bad;
  }


  function redrawMarkets(side, rng, trials, teamPass, ownScore, oppScore, favoredBy, total, snapVolume) {
    const players = side.players || [];
    const qb = side.qb;
    const skill = players.filter(function (player) { return player._cal_rec != null || player._cal_yds != null; });
    if (!qb && !skill.length) return;
    const ownPass = qb && (qb._cal_comp != null || qb._cal_pyd != null);
    const backs = players.filter(function (player) { return player.pos === "RB" && +player._gadget > 0; });
    for (let trial = 0; trial < trials; trial++) {
      backs.forEach(function (player) {
        player.box.car[trial] = nbDraw(rng, +player._gadget, CAR_R);
        player.box.ryd[trial] = skewYards(rng, +player._gadget * +(player._ypc || 4.4), RUSH_CV, null, "mean");
      });
      if (qb && +qb._gadget > 0) {
        qb.box.car[trial] = nbDraw(rng, +qb._gadget, CAR_R);
        const rushMean = qb._cal_ryd != null ? +qb._cal_ryd : (+qb._gadget * +(qb._ypc || 4.2));
        qb.box.ryd[trial] = skewYards(rng, rushMean, RUSH_CV, null, "mean");
      }
      let caught = 0;
      let gained = 0;
      skill.forEach(function (player) {
        const recMean = +player._cal_rec || 0;
        const count = nbDraw(rng, recMean, REC_R);
        const yardMean = +player._cal_yds || 0;
        const yards = skewYards(rng, yardMean, REC_CV, null, hasYardPin(player, "cyd") ? "mean" : undefined);
        player.box.rec[trial] = count;
        player.box.cyd[trial] = yards;
        player.box.tgt[trial] = poisson(rng, Math.max(recMean / 0.62, count));
        player.box.rtd[trial] = poisson(rng, +player._lam_rtd || 0);
        player.box.ctd[trial] = poisson(rng, +player._lam_ctd || 0);
        caught += count;
        gained += yards;
      });
      if (!qb) continue;
      qb.box.rtd[trial] = poisson(rng, +qb._lam_rtd || 0);
      if (ownPass) {
        qb.box.comp[trial] = nbDraw(rng, +(qb._cal_comp || caught), COMP_R);
        qb.box.pyd[trial] = skewYards(rng, +(qb._cal_pyd || gained), PASS_CV, 700, hasYardPin(qb, "pyd") ? "mean" : undefined);
      } else {
        qb.box.comp[trial] = caught;
        qb.box.pyd[trial] = gained;
      }
      if (qb._cal_att == null) qb.box.att[trial] = Math.max(qb.box.att[trial], qb.box.comp[trial]);
      else qb.box.att[trial] = qb.box.comp[trial] + nbDraw(rng, Math.max(0.5, +qb._cal_att - (+qb._cal_comp || 0)), ATT_R / 2.5);
      if (qb._cal_ptd != null) qb.box.ptd[trial] = poisson(rng, +qb._cal_ptd);
      if (snapVolume !== false) {
        const margin = (ownScore && oppScore) ? (+ownScore[trial] - +oppScore[trial]) : null;
        if (!side._splitLocked) applyScriptTrial(players, qb, trial, margin, favoredBy);
        const fracs = new Map();
        const expected = new Map();
        players.forEach(function (player) {
          fracs.set(player, drawFrac(player, rng, margin, favoredBy, total, side._blowout));
          expected.set(player, expectedFrac(player.pos, favoredBy, total));
        });
        scaleTrial(players, fracs, trial, expected);
      }
      clampDepthTrial(players, trial);
      if (ownPass) reconcileReceivingTrial(skill.filter(function (player) { return GUARD_POS[player.pos]; }), qb, trial, rng);
      teamPass[trial] = qb.box.pyd[trial];
    }
  }

  function slotHeavy(player) {
    if (player.role === "Slot") return true;
    return player.slot_rate != null && +player.slot_rate >= 0.28 && (player.adot == null || +player.adot < 9);
  }

  function coverageMults(opp, leagueCov) {
    const corners = (opp.cb || []).filter(function (player) { return !isOut(player) && player.cov != null; })
      .sort(function (a, b) { return (a.depth == null ? 99 : a.depth) - (b.depth == null ? 99 : b.depth); });
    function mult(grade) { return grade == null ? 1 : clamp(1 - (grade - leagueCov) / 400, 0.93, 1.07); }
    if (!corners.length) return { outside: 1, nickel: 1 };
    const outside = corners.slice(0, 2).reduce(function (sum, player) { return sum + +player.cov; }, 0) / Math.min(2, corners.length);
    const nickel = corners.length > 2 ? +corners[2].cov : outside;
    return { outside: mult(outside), nickel: mult(nickel) };
  }

  function sampleShrink(sample, prior) {
    const size = +sample || 0;
    return size > 0 ? size / (size + (prior || 80)) : 0;
  }

  function rushCut(opp) {
    const front = (opp.dl || []).slice().sort(function (a, b) { return (a.depth == null ? 99 : a.depth) - (b.depth == null ? 99 : b.depth); });
    const gone = front.slice(0, 4).filter(isOut).length;
    return Math.min(0.18, 0.06 * gone);
  }

  function safetyBump(opp) {
    // Replaced by injuryImpact, which uses roster pos and a starter/star weight.
    return 1;
  }

  function injuryNameKey(name) {
    return String(name || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9 ]+/g, " ").replace(/\b(jr|sr|ii|iii|iv|v)\b/g, "").replace(/\s+/g, " ").trim();
  }

  function injuryRosterPos(player, side) {
    let pos = String(player.pos || player.group || player.group_name || "").toUpperCase();
    if (pos) return pos;
    const want = injuryNameKey(player.name);
    const roster = (side && side.roster) || [];
    for (let i = 0; i < roster.length; i++) {
      if (injuryNameKey(roster[i].name) === want) {
        return String(roster[i].pos || roster[i].group || "").toUpperCase();
      }
    }
    return "";
  }

  function injuryRole(player, side, source) {
    const pos = injuryRosterPos(player, side);
    if (["S", "SS", "FS", "SAF"].indexOf(pos) >= 0 || pos === "S") return "S";
    if (["CB", "DB", "NB", "NCB"].indexOf(pos) >= 0) return "CB";
    if (["LT", "LG", "C", "RG", "RT", "OT", "OG", "G", "T", "OL", "IOL"].indexOf(pos) >= 0) return "OL";
    if (["DE", "DT", "NT", "EDGE", "DL", "IDL", "LE", "RE"].indexOf(pos) >= 0) return "DL";
    if (["LB", "ILB", "OLB", "MLB"].indexOf(pos) >= 0) return "LB";
    if (source === "cb") return "CB";
    if (source === "dl") return "DL";
    if (source === "ol") return "OL";
    if (source === "s") return "S";
    if (source === "lb") return "LB";
    return null;
  }

  function injuryStatusWeight(player) {
    const status = String((player && player.status) || "").toLowerCase();
    if (player && (player.out || status === "out" || status === "ir" || status === "doubtful" || status === "inactive" || status === "suspended" || status.indexOf("reserve") >= 0)) return 1;
    if (status === "q" || status === "questionable" || status === "gtd" || status.indexOf("game time") >= 0 || status === "day-to-day") return 0.45;
    return 0;
  }

  function injuryStarterWeight(player) {
    const snap = player.snap_share != null ? +player.snap_share : (player.snap != null ? +player.snap : null);
    if (snap != null && snap > 0) return clamp(snap > 1 ? snap / 100 : snap, 0.1, 1);
    const ovr = +player.overall || 0;
    if (ovr >= 88) return 1;
    if (ovr >= 80) return 0.75;
    if (ovr >= 75) return 0.45;
    const depth = player.depth == null ? 9 : +player.depth;
    if (depth <= 1) return 0.7;
    if (depth === 2) return 0.4;
    return 0.2;
  }

  function injuryStarBoost(player, role) {
    const ovr = +player.overall || 0;
    if (ovr >= 92) return 1.4;
    if (ovr >= 86) return 1.2;
    if (role === "S" && ovr >= 88) return 1.35;
    return 1;
  }

  function collectInjuryUnit(side) {
    const rows = [];
    const seen = {};
    function add(player, source) {
      if (!player || !player.name) return;
      const key = injuryNameKey(player.name);
      if (seen[key]) {
        if (!seen[key].pos && player.pos) seen[key].pos = player.pos;
        if (!seen[key].overall && player.overall) seen[key].overall = player.overall;
        return;
      }
      const row = {
        name: player.name,
        pos: player.pos,
        group: player.group || player.group_name,
        status: player.status,
        depth: player.depth,
        overall: player.overall || 0,
        snap: player.snap,
        snap_share: player.snap_share,
        source: source,
        out: player.out
      };
      row.role = injuryRole(row, side, source);
      if (!row.role) return;
      seen[key] = row;
      rows.push(row);
    }
    ["ol", "dl", "cb", "lb", "s"].forEach(function (key) {
      (side[key] || []).forEach(function (player) { add(player, key); });
    });
    (side.roster || []).forEach(function (player) { add(player, player.group || "roster"); });
    return rows;
  }

  function injuryImpact(side, opp) {
    const empty = { passEff: 1, passComp: 1, passSuccess: 1, passExpl: 1, rushYpc: 1, sack: 1, lines: [], absences: [] };
    try {
      const SCALE = { CB: 0.025, S: 0.035, LB: 0.02, DL: 0.03, OL: 0.03 };
      function weigh(unitSide, role) {
        const rows = collectInjuryUnit(unitSide).filter(function (row) { return row.role === role; });
        const hits = [];
        let raw = 0;
        rows.forEach(function (row) {
          const gone = injuryStatusWeight(row);
          if (gone <= 0) return;
          const w = gone * injuryStarterWeight(row) * injuryStarBoost(row, role);
          if (w < 0.12) return;
          raw += w;
          hits.push({ name: row.name, role: role, weight: w, status: row.status, overall: +row.overall || 0 });
        });
        hits.sort(function (a, b) { return b.weight - a.weight; });
        return { raw: raw, hits: hits, pts: raw * (SCALE[role] || 0.025) };
      }
      const cb = weigh(opp, "CB");
      const saf = weigh(opp, "S");
      const lb = weigh(opp, "LB");
      const dl = weigh(opp, "DL");
      const ol = weigh(side, "OL");
      const passPts = clamp(cb.pts + saf.pts, -0.12, 0.12);
      const rushPts = clamp(dl.pts + lb.pts - 0.6 * ol.pts, -0.12, 0.12);
      const sackPts = clamp(ol.pts - dl.pts, -0.12, 0.12);
      function lineFor(team, label, hits, text) {
        const names = hits.filter(function (row) { return row.weight >= 0.25 || row.overall >= 75; }).slice(0, 4);
        if (!names.length) return null;
        const who = names.map(function (row) { return row.role + " " + row.name.replace(/\s+Jr\.?$/i, " Jr"); }).join(", ");
        const verb = names.every(function (row) { return String(row.status || "").toLowerCase().indexOf("q") === 0; }) ? "Q" : "out";
        return team + " " + label + ": " + who + " " + verb + ", " + text;
      }
      const team = (opp && opp.team) || "Opp";
      const own = (side && side.team) || "Offense";
      const lines = [];
      const secHits = saf.hits.concat(cb.hits).sort(function (a, b) { return b.weight - a.weight; });
      const passLine = lineFor(team, "secondary", secHits, "opp pass eff " + (passPts >= 0 ? "+" : "") + Math.round(passPts * 100) + "%");
      if (passLine && Math.abs(passPts) >= 0.015) lines.push(passLine);
      const frontHits = dl.hits.concat(lb.hits).sort(function (a, b) { return b.weight - a.weight; });
      const rushLine = lineFor(team, "front seven", frontHits, "opp rush YPC " + (rushPts >= 0 ? "+" : "") + Math.round(rushPts * 100) + "%");
      if (rushLine && Math.abs(rushPts) >= 0.015 && (dl.raw + lb.raw) >= 0.4) lines.push(rushLine);
      const olLine = lineFor(own, "OL", ol.hits, "sack rate " + (sackPts >= 0 ? "+" : "") + Math.round(sackPts * 100) + "%");
      if (olLine && Math.abs(sackPts) >= 0.015 && ol.raw >= 0.4) lines.push(olLine);
      return {
        passEff: 1 + passPts,
        passComp: 1 + 0.4 * passPts,
        passSuccess: 1 + 0.7 * passPts,
        passExpl: 1 + 0.6 * passPts,
        rushYpc: 1 + rushPts,
        sack: 1 + sackPts,
        lines: lines,
        absences: secHits.concat(frontHits, ol.hits)
      };
    } catch (err) {
      return empty;
    }
  }

  function applyInjuryImpact(live, qb, inj, sack) {
    if (!inj) return sack;
    if (qb) {
      if (qb._ypa_abs) qb._ypa_abs = clamp(+qb._ypa_abs * inj.passEff, 5.2, 8.0);
      if (qb._comp) qb._comp = clamp(+qb._comp * inj.passComp, 0.54, 0.72);
      if (qb._cal_pyd != null) qb._cal_pyd = +qb._cal_pyd * inj.passEff;
    }
    (live || []).forEach(function (player) {
      if (player._ypc) player._ypc = clamp(+player._ypc * inj.rushYpc, 2.4, 6.8);
      if (player._open) player._open = clamp(+player._open * inj.passSuccess, 0.8, 1.28);
      if (player._ypr && (player.pos === "WR" || player.pos === "TE")) {
        player._ypr = clamp(+player._ypr * inj.passExpl, 7.5, 16);
      }
      if (player._cal_yds != null && (player.pos === "WR" || player.pos === "TE")) {
        player._cal_yds = +player._cal_yds * inj.passEff;
      }
    });
    return sack * (inj.sack || 1);
  }

  function unitNameKey(name) {
    return String(name || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9 ]+/g, " ").replace(/\b(jr|sr|ii|iii|iv|v)\b/g, "").replace(/\s+/g, " ").trim();
  }

  const LEFT_EDGE = { LEDG: 1, LDE: 1, LOLB: 1, LE: 1, WLB: 1 };
  const RIGHT_EDGE = { REDG: 1, RDE: 1, ROLB: 1, RE: 1, SLB: 1 };
  const INT_POS = { DT: 1, NT: 1, IDL: 1, LDT: 1, RDT: 1, DI: 1, NG: 1 };
  const LB_POS = { LB: 1, ILB: 1, OLB: 1, MLB: 1, WILL: 1, MIKE: 1, SAM: 1, WLB: 1, SLB: 1, LOLB: 1, ROLB: 1 };
  const S_POS = { S: 1, SS: 1, FS: 1, SAF: 1, SAFETY: 1 };
  const CB_POS = { CB: 1, DB: 1, NB: 1, NCB: 1 };
  const UNIT_CAP = 0.12;
  const BLITZ_CAP = 0.06;

  function unitPos(row) {
    return String((row && (row.pos || row.position)) || "").toUpperCase().replace(/[-\s]/g, "");
  }

  function unitGroup(row) {
    return String((row && (row.group || row.group_name)) || "").toLowerCase();
  }

  function unitRole(row) {
    const pos = unitPos(row);
    const group = unitGroup(row);
    if (S_POS[pos] || group === "s") return "S";
    if (CB_POS[pos] || group === "cb") return "CB";
    if (LEFT_EDGE[pos] || RIGHT_EDGE[pos] || group === "edge" || pos === "DE" || pos === "EDGE") return "EDGE";
    if (INT_POS[pos] || group === "interior") return "INT";
    if (LB_POS[pos] || group === "lb") return "LB";
    if (pos === "LT") return "LT";
    if (pos === "RT") return "RT";
    if (pos === "LG") return "LG";
    if (pos === "RG") return "RG";
    if (pos === "C") return "C";
    if (pos === "OT" || pos === "T") return "T";
    if (pos === "G" || pos === "OG" || pos === "IOL") return "G";
    if (pos === "QB") return "QB";
    if (pos === "RB" || pos === "FB") return "RB";
    if (pos === "WR") return "WR";
    if (pos === "TE") return "TE";
    return null;
  }

  function edgeSide(row) {
    if (row && (row.edge_side === "L" || row.edge_side === "R")) return row.edge_side;
    const pos = unitPos(row);
    if (LEFT_EDGE[pos]) return "L";
    if (RIGHT_EDGE[pos]) return "R";
    return null;
  }

  function unitBlob(row) {
    return row && row.unit && typeof row.unit === "object" ? row.unit : {};
  }

  function vsLeague(value, league, scale) {
    if (value == null || league == null || !scale) return 0;
    return clamp((+value - +league) / +scale, -1, 1);
  }

  function collectUnitPeople(side) {
    const best = {};
    ["players", "ol", "dl", "cb", "lb", "s", "roster"].forEach(function (key) {
      (side && side[key] || []).forEach(function (row) {
        if (!row) return;
        const id = unitNameKey(row.name);
        if (!id) return;
        const role = unitRole(row);
        const score = (unitBlob(row) && Object.keys(unitBlob(row)).length ? 2 : 0) + (role && "EDGE INT LT RT LG RG C S CB LB".indexOf(role) >= 0 ? 2 : role ? 1 : 0) + (edgeSide(row) ? 1 : 0);
        const prev = best[id];
        let prevScore = -1;
        if (prev) {
          const prevRole = unitRole(prev);
          prevScore = (unitBlob(prev) && Object.keys(unitBlob(prev)).length ? 2 : 0) + (prevRole && "EDGE INT LT RT LG RG C S CB LB".indexOf(prevRole) >= 0 ? 2 : prevRole ? 1 : 0);
        }
        if (!prev || score > prevScore) {
          const item = Object.assign({}, row);
          item._role = role;
          best[id] = item;
        } else {
          if (unitBlob(row) && Object.keys(unitBlob(row)).length && !Object.keys(unitBlob(prev)).length) prev.unit = row.unit;
          if (edgeSide(row) && !edgeSide(prev)) prev.edge_side = row.edge_side;
        }
      });
    });
    const buckets = {};
    Object.keys(best).forEach(function (id) {
      const item = best[id];
      if (!item._role) return;
      (buckets[item._role] = buckets[item._role] || []).push(item);
    });
    return buckets;
  }

  function rushScore(row, league) {
    const unit = unitBlob(row);
    if (unit.splash_pg == null && unit.press_pg == null && unit.press_rate == null) return null;
    let score = 0, w = 0;
    if (unit.splash_pg != null) { score += 0.45 * vsLeague(unit.splash_pg, league.splash_pg, 2); w += 0.45; }
    if (unit.press_rate != null) { score += 0.35 * vsLeague(unit.press_rate, league.press_rate, 0.04); w += 0.35; }
    else if (unit.press_pg != null) { score += 0.35 * vsLeague(unit.press_pg, league.press_pg, 1.6); w += 0.35; }
    if (unit.press_pg != null && unit.press_rate != null) { score += 0.20 * vsLeague(unit.press_pg, league.press_pg, 1.6); w += 0.20; }
    return w ? score : null;
  }

  function olScore(row, teamOl, league) {
    const unit = unitBlob(row);
    const press = unit.press_allow != null ? unit.press_allow : (teamOl || {}).press_allow;
    const sack = unit.sack_allow != null ? unit.sack_allow : (teamOl || {}).sack_allow;
    const parts = [];
    if (press != null && league.press_allow != null) parts.push(-vsLeague(press, league.press_allow, 0.08));
    if (sack != null && league.sack_allow != null) parts.push(-vsLeague(sack, league.sack_allow, 0.03));
    if (!parts.length) return 0;
    return parts.reduce(function (a, b) { return a + b; }, 0) / parts.length;
  }

  function bestActive(rows) {
    const live = (rows || []).filter(function (row) { return !isOut(row); });
    if (!live.length) return null;
    live.sort(function (a, b) {
      const da = a.depth == null ? 99 : +a.depth;
      const db = b.depth == null ? 99 : +b.depth;
      return da - db;
    });
    return live[0];
  }

  function lastName(row) {
    const parts = String((row && row.name) || "").replace(/\./g, " ").split(" ").filter(function (part) {
      return part && !/^(jr|sr|ii|iii|iv|v)$/i.test(part);
    });
    return parts.length ? parts[parts.length - 1] : "";
  }

  function unitImpact(side, opp, leagueBlob) {
    const empty = { sack: 1, comp: 1, ypa: 1, int: 1, ypt: 1, expl: 1, td: 1, hot_tgt: 1, hot_catch: 1, lines: [], blitz: [] };
    try {
      let league = (leagueBlob && leagueBlob.unit) || (side && side._league && side._league.unit) || leagueBlob || {};
      if (league.unit && league.unit.press_pg != null) league = league.unit;
      const off = collectUnitPeople(side || {});
      const defn = collectUnitPeople(opp || {});
      const teamOl = (side && side.unit_ol) || {};
      const oppName = (opp && opp.team) || "Opp";
      const ownName = (side && side.team) || "Off";
      const lines = [];

      function matchup(rushers, olRow) {
        const scores = [];
        const names = [];
        (rushers || []).forEach(function (row) {
          if (isOut(row)) return;
          const rush = rushScore(row, league);
          if (rush == null) return;
          const prot = olScore(olRow, teamOl, league);
          scores.push(clamp(rush - 0.65 * prot, -1, 1));
          names.push(row);
        });
        if (!scores.length) return { score: 0, names: [] };
        return { score: scores.slice(0, 2).reduce(function (a, b) { return a + b; }, 0) / Math.min(2, scores.length), names: names.slice(0, 2) };
      }

      const leftEdges = (defn.EDGE || []).filter(function (row) { return edgeSide(row) === "L"; });
      const rightEdges = (defn.EDGE || []).filter(function (row) { return edgeSide(row) === "R"; });
      const unknownEdges = (defn.EDGE || []).filter(function (row) { return edgeSide(row) !== "L" && edgeSide(row) !== "R"; });
      const lt = bestActive((off.LT || []).concat(off.T || []));
      let rtPool = off.RT || [];
      if (!rtPool.length && (off.T || []).length) rtPool = (off.T || []).filter(function (row) { return row !== lt; });
      const rt = bestActive(rtPool.length ? rtPool : (off.T || []));
      const left = matchup(leftEdges, rt);
      const right = matchup(rightEdges, lt);
      let unk = { score: 0, names: [] };
      if (unknownEdges.length) {
        const a = matchup(unknownEdges, lt);
        const b = matchup(unknownEdges, rt);
        unk = { score: (a.score + b.score) / 2, names: unknownEdges.slice(0, 2) };
      }
      const edgeVals = [];
      if (left.names.length) edgeVals.push(left.score);
      if (right.names.length) edgeVals.push(right.score);
      if (unk.names.length) edgeVals.push(unk.score);
      const edge = edgeVals.length ? edgeVals.reduce(function (a, b) { return a + b; }, 0) / edgeVals.length : 0;
      const guards = (off.LG || []).concat(off.RG || [], off.G || [], off.C || []).filter(function (row) { return !isOut(row); });
      const center = bestActive(off.C || []);
      const interior = (defn.INT || []).filter(function (row) { return !isOut(row); });
      const inside = matchup(interior, center || guards[0] || null);
      const trench = clamp(0.65 * edge + 0.35 * inside.score, -1, 1);
      const sackPts = clamp(trench * UNIT_CAP, -UNIT_CAP, UNIT_CAP);
      const compPts = clamp(-trench * 0.7 * UNIT_CAP, -UNIT_CAP, UNIT_CAP);
      const ypaPts = clamp(-trench * 0.8 * UNIT_CAP, -UNIT_CAP, UNIT_CAP);
      const intPts = clamp(trench * 0.5 * UNIT_CAP, -UNIT_CAP, UNIT_CAP);
      function namesOf(rows) {
        return (rows || []).slice(0, 2).map(function (row) {
          const n = lastName(row);
          if (!n) return "";
          const rate = unitBlob(row).press_rate;
          return rate != null ? n + " (" + Math.round(+rate * 100) + "% prss)" : n;
        }).filter(Boolean).join(", ");
      }
      if (left.names.length && Math.abs(left.score) >= 0.12) lines.push(oppName + " LDE/LOLB " + namesOf(left.names) + " vs " + ownName + " RT: sack " + pctSigned(left.score * UNIT_CAP));
      if (right.names.length && Math.abs(right.score) >= 0.12) lines.push(oppName + " RDE/ROLB " + namesOf(right.names) + " vs " + ownName + " LT: sack " + pctSigned(right.score * UNIT_CAP));
      if (unk.names.length && Math.abs(unk.score) >= 0.12 && !left.names.length && !right.names.length) lines.push(oppName + " edge " + namesOf(unk.names) + " vs " + ownName + " tackles: sack " + pctSigned(unk.score * UNIT_CAP));
      if (inside.names.length && Math.abs(inside.score) >= 0.12) lines.push(oppName + " interior " + namesOf(inside.names) + " vs " + ownName + " G/C: sack " + pctSigned(inside.score * UNIT_CAP));
      const olBlob = (side && side.unit_ol) || {};
      const lgPbwr = league.pbwr;
      if (olBlob.pbwr != null && lgPbwr) {
        const z = clamp((+olBlob.pbwr - +lgPbwr) / 0.08, -1, 1);
        if (Math.abs(z) >= 0.25) {
          const tagged = (olBlob.line || []).filter(function (row) { return !row.out && row.pbwr != null && row.pbwr_source === "individual"; })
            .sort(function (a, b) { return b.pbwr - a.pbwr; }).slice(0, 2);
          const who = tagged.length ? tagged.map(function (row) { return row.name + " " + Math.round(row.pbwr * 100) + "%"; }).join(", ") : "line";
          lines.push(ownName + " pass block " + Math.round(olBlob.pbwr * 100) + "% (" + who + (olBlob.pbwr_source === "team_estimated" ? ", team est." : "") + ") · pressure " + pctSigned(-z * 0.08));
        }
      }
      if (olBlob.rbwr != null && league.rbwr) {
        const z = clamp((+olBlob.rbwr - +league.rbwr) / 0.08, -1, 1);
        if (Math.abs(z) >= 0.25) lines.push(ownName + " run block " + Math.round(olBlob.rbwr * 100) + "% · YPC " + pctSigned(z * 0.06));
      }

      function covScore(row) {
        const unit = unitBlob(row);
        if (unit.cov_tgt == null || +unit.cov_tgt < 8) return null;
        const ypt = -vsLeague(unit.cov_ypt, league.cov_ypt, 2.4);
        const rating = -vsLeague(unit.cov_rating, league.cov_rating, 25);
        if (unit.cov_ypt == null && unit.cov_rating == null) return null;
        return 0.55 * (unit.cov_ypt != null ? ypt : rating) + 0.45 * (unit.cov_rating != null ? rating : ypt);
      }
      function covAvg(role) {
        const scored = (defn[role] || []).filter(function (row) { return !isOut(row) && covScore(row) != null; })
          .sort(function (a, b) { return (a.depth == null ? 99 : +a.depth) - (b.depth == null ? 99 : +b.depth); })
          .slice(0, 2)
          .map(function (row) { return [row, covScore(row)]; });
        if (!scored.length) return { score: 0, names: [] };
        return { score: scored.reduce(function (a, b) { return a + b[1]; }, 0) / scored.length, names: scored.map(function (x) { return x[0]; }) };
      }
      const saf = covAvg("S");
      const cb = covAvg("CB");
      const lbCov = covAvg("LB");
      const cover = clamp(0.4 * saf.score + 0.4 * cb.score + 0.2 * lbCov.score, -1, 1);
      const yptPts = clamp(-cover * UNIT_CAP, -UNIT_CAP, UNIT_CAP);
      const explPts = clamp(-cover * 0.8 * UNIT_CAP, -UNIT_CAP, UNIT_CAP);
      const tdPts = clamp(-cover * 0.9 * UNIT_CAP, -UNIT_CAP, UNIT_CAP);
      if (saf.names.length && Math.abs(saf.score) >= 0.12) lines.push(oppName + " S " + namesOf(saf.names) + " coverage: WR/TE YPT " + pctSigned(-saf.score * UNIT_CAP));
      if (cb.names.length && Math.abs(cb.score) >= 0.12) lines.push(oppName + " CB " + namesOf(cb.names) + " coverage: WR/TE YPT " + pctSigned(-cb.score * UNIT_CAP));
      if (lbCov.names.length && Math.abs(lbCov.score) >= 0.15) lines.push(oppName + " LB " + namesOf(lbCov.names) + " coverage: WR/TE YPT " + pctSigned(-lbCov.score * UNIT_CAP));

      ((side && side.players) || []).forEach(function (row) {
        if (isOut(row)) return;
        const unit = unitBlob(row);
        const pos = unitPos(row);
        if ((pos === "WR" || pos === "TE") && (unit.tgt_n || 0) >= 25) {
          const z = 0.55 * vsLeague(unit.tgt_epa, league.tgt_epa, 0.35) + 0.45 * vsLeague(unit.tgt_sr, league.tgt_sr, 0.12);
          if (Math.abs(z) >= 0.18) {
            const epa = unit.tgt_epa == null ? "—" : (unit.tgt_epa >= 0 ? "+" : "") + Number(unit.tgt_epa).toFixed(2);
            const sr = unit.tgt_sr == null ? "—" : Math.round(unit.tgt_sr * 100) + "%";
            lines.push(ownName + " " + row.name + ": " + epa + " EPA/tgt, " + sr + " success · catch " + pctSigned(z * 0.08));
          }
        }
        if (pos === "QB" && (unit.qb_n || 0) >= 80) {
          const z = 0.4 * vsLeague(unit.qb_epa, league.qb_epa, 0.16) + 0.3 * vsLeague(unit.qb_sr, league.qb_sr, 0.08) + 0.3 * vsLeague(unit.qb_cpoe, league.qb_cpoe, 3.5);
          if (Math.abs(z) >= 0.18) lines.push(ownName + " " + row.name + ": " + (unit.qb_cpoe >= 0 ? "+" : "") + Number(unit.qb_cpoe || 0).toFixed(1) + " CPOE · pass " + pctSigned(z * UNIT_CAP));
        }
        if (pos === "RB" && (unit.rush_n || 0) >= 40) {
          const z = 0.6 * vsLeague(unit.rush_epa, league.rush_epa, 0.12) + 0.4 * vsLeague(unit.rush_sr, league.rush_sr, 0.08);
          if (Math.abs(z) >= 0.18) lines.push(ownName + " " + row.name + ": rush EPA " + (unit.rush_epa >= 0 ? "+" : "") + Number(unit.rush_epa || 0).toFixed(2) + " · YPC " + pctSigned(z * UNIT_CAP));
        }
      });

      const blitzRows = [];
      (defn.LB || []).forEach(function (row) {
        if (isOut(row) || unitRole(row) === "S" || S_POS[unitPos(row)]) return;
        const unit = unitBlob(row);
        if (unit.blitz_rate == null) return;
        blitzRows.push({ row: row, rate: +unit.blitz_rate, pg: unit.blitz_pg });
      });
      blitzRows.sort(function (a, b) { return b.rate - a.rate; });
      const teamBlitz = blitzRows.length ? blitzRows.reduce(function (a, b) { return a + b.rate; }, 0) / blitzRows.length : null;
      const blitzZ = teamBlitz == null ? 0 : vsLeague(teamBlitz, league.blitz_rate, 0.12);
      const blitzPts = clamp(blitzZ * BLITZ_CAP, -BLITZ_CAP, BLITZ_CAP);
      if (blitzRows.length && teamBlitz != null) {
        const who = blitzRows.slice(0, 3).map(function (item) {
          return lastName(item.row) + " " + Math.round(item.rate * 100) + "%" + (item.pg != null ? " (" + Number(item.pg).toFixed(1) + "/g)" : "");
        }).join(", ");
        lines.push(oppName + " LB blitz " + Math.round(teamBlitz * 100) + "% (" + who + ") · sack " + pctSigned(blitzPts) + ", RB/TE hot routes " + pctSigned(blitzPts));
      }

      return {
        sack: 1 + sackPts + blitzPts,
        comp: 1 + compPts,
        ypa: 1 + ypaPts - 0.5 * blitzPts,
        int: 1 + intPts,
        ypt: 1 + yptPts,
        expl: 1 + explPts,
        td: 1 + tdPts,
        hot_tgt: 1 + blitzPts,
        hot_catch: 1 + blitzPts,
        lines: lines,
        blitz: blitzRows.map(function (item) { return { name: item.row.name, rate: item.rate, pg: item.pg }; })
      };
    } catch (err) {
      return empty;
    }
  }

  function pctSigned(value) {
    const n = Math.round((value || 0) * 100);
    return (n >= 0 ? "+" : "") + n + "%";
  }

  function applyUnitImpact(live, qb, impact, sack, leagueBlob) {
    if (!impact) return sack;
    const league = (leagueBlob && leagueBlob.unit) || leagueBlob || {};
    if (qb) {
      const unit = unitBlob(qb);
      let skill = 0;
      if ((unit.qb_n || 0) >= 80) {
        skill = clamp((0.4 * vsLeague(unit.qb_epa, league.qb_epa, 0.16) + 0.3 * vsLeague(unit.qb_sr, league.qb_sr, 0.08) + 0.3 * vsLeague(unit.qb_cpoe, league.qb_cpoe, 3.5)) * UNIT_CAP, -UNIT_CAP, UNIT_CAP);
      }
      let pts = 0;
      if (unit.qb_press_to_sack != null && league.qb_press_to_sack != null) {
        pts = clamp(vsLeague(unit.qb_press_to_sack, league.qb_press_to_sack, 0.15) * UNIT_CAP, -UNIT_CAP, UNIT_CAP);
      }
      if (qb._ypa_abs) qb._ypa_abs = clamp(+qb._ypa_abs * impact.ypa * (1 + skill), 5.2, 8);
      if (qb._comp) qb._comp = clamp(+qb._comp * impact.comp * (1 + 0.8 * skill), 0.54, 0.72);
      if (qb._int) qb._int = clamp(+qb._int * impact.int, 0.012, 0.05);
      if (qb._cal_pyd != null) qb._cal_pyd = +qb._cal_pyd * impact.ypa * (1 + skill);
      sack = sack * impact.sack * (1 + 0.6 * pts);
    }
    (live || []).forEach(function (player) {
      const pos = String(player.pos || "").toUpperCase();
      const unit = unitBlob(player);
      if (pos === "WR" || pos === "TE") {
        let z = 0;
        if ((unit.tgt_n || 0) >= 25) {
          z = clamp((0.55 * vsLeague(unit.tgt_epa, league.tgt_epa, 0.35) + 0.45 * vsLeague(unit.tgt_sr, league.tgt_sr, 0.12)) * UNIT_CAP, -UNIT_CAP, UNIT_CAP);
        }
        if (player._ypr) player._ypr = clamp(+player._ypr * impact.ypt * impact.expl * (1 + z), 7.5, 16);
        if (player._open) player._open = clamp(+player._open * (1 + 0.6 * z), 0.8, 1.28);
        if (player.catch) player.catch = clamp(+player.catch * (1 + 0.7 * z), 0.55, 0.82);
        if (player._cal_yds != null) player._cal_yds = +player._cal_yds * impact.ypt * (1 + z);
        if (player._td_boost) player._td_boost = clamp(+player._td_boost * impact.td * (1 + 0.8 * z), 0.6, 1.8);
        if (player._weight && z) player._weight = +player._weight * (1 + 0.35 * z);
        if (pos === "TE" && player._weight) {
          player._weight = +player._weight * (impact.hot_tgt || 1);
          if (player.catch) player.catch = clamp(+player.catch * (impact.hot_catch || 1), 0.55, 0.85);
        }
      }
      if (pos === "RB") {
        let z = 0;
        if ((unit.rush_n || 0) >= 40) {
          z = clamp((0.6 * vsLeague(unit.rush_epa, league.rush_epa, 0.12) + 0.4 * vsLeague(unit.rush_sr, league.rush_sr, 0.08)) * UNIT_CAP, -UNIT_CAP, UNIT_CAP);
        }
        let rec = 0;
        if ((unit.tgt_n || 0) >= 15) rec = clamp(vsLeague(unit.tgt_epa, league.tgt_epa, 0.3) * UNIT_CAP, -UNIT_CAP, UNIT_CAP);
        if (player._ypc) player._ypc = clamp(+player._ypc * (1 + z), 2.4, 6.8);
        if (player._ypr && rec) player._ypr = clamp(+player._ypr * (1 + rec), 5, 14);
        if (player._weight) player._weight = +player._weight * (impact.hot_tgt || 1);
        if (player.catch) player.catch = clamp(+player.catch * (impact.hot_catch || 1), 0.55, 0.88);
      }
    });
    return sack;
  }

  function rusherPressSum(opp) {
    const seen = {};
    const rows = [];
    (opp.players || []).concat(opp.dl || [], opp.lb || [], opp.roster || []).forEach(function (row) {
      if (!row || !row.name || isOut(row) || seen[row.name]) return;
      const unit = unitBlob(row);
      if (unit.press_rate == null) return;
      const pos = String(row.pos || row.position || row.group || "").toUpperCase().replace(/[\s-]/g, "");
      const rusher = /^(DE|DT|NT|OLB|LOLB|ROLB|EDGE|LDE|RDE|DL|IDL|LB)$/.test(pos) || unit.press_pg != null;
      if (!rusher) return;
      seen[row.name] = 1;
      rows.push({ rate: +unit.press_rate, depth: row.depth == null ? 99 : +row.depth, g: +(unit.g || 0) });
    });
    rows.sort(function (a, b) { return (a.depth - b.depth) || (b.g - a.g) || (b.rate - a.rate); });
    const used = rows.filter(function (row, i) { return row.depth <= 2 || i < 5; }).slice(0, 5);
    if (!used.length) return null;
    return used.reduce(function (sum, row) { return sum + row.rate; }, 0);
  }

  function matchupPressureRate(side, opp, league) {
    const cut = rushCut(opp);
    const teamRate = opp.pressure_rate == null ? null : +opp.pressure_rate;
    const rusherSum = rusherPressSum(opp);
    let rate = teamRate;
    if (teamRate != null && rusherSum != null) rate = 0.55 * teamRate + 0.45 * clamp(rusherSum, 0.04, 0.50);
    else if (rusherSum != null) rate = clamp(rusherSum, 0.04, 0.50);
    if (rate == null) return null;
    const ol = (side && side.unit_ol) || {};
    const allow = ol.press_allow;
    const lgAllow = league.press_allow != null ? league.press_allow : (league.unit && league.unit.press_allow);
    if (allow != null && lgAllow) rate *= clamp(1 + 0.25 * (allow - lgAllow) / 0.08, 0.94, 1.06);
    if (ol.pbwr != null && league.pbwr) rate *= clamp(1 - 0.30 * clamp((+ol.pbwr - +league.pbwr) / 0.08, -1, 1), 0.90, 1.10);
    return rate * (1 - cut);
  }

  function qbCoverage(qb, opp, league, side) {
    if (!qb) return 0;
    let compAdj = 0, ypaAdj = 0, sackAdj = 0, intAdj = 0;
    const cut = rushCut(opp);
    const rawBlitz = opp.dc_blitz_rate != null ? +opp.dc_blitz_rate : opp.blitz_rate;
    const blitzRate = rawBlitz == null ? null : +rawBlitz * (1 - cut);
    const blitzLg = league.dc_blitz != null ? league.dc_blitz : league.blitz;
    if (blitzRate != null && blitzLg != null && qb.qb_blitz_comp != null && qb.qb_base_comp != null) {
      const extra = clamp(blitzRate - +blitzLg, -0.1, 0.1);
      const scale = sampleShrink(qb.qb_blitz_n, 80) * (extra ? extra / 0.1 : 0) * (league.w_blitz == null ? 1 : +league.w_blitz);
      compAdj += scale * (+qb.qb_blitz_comp - +qb.qb_base_comp);
      if (qb.qb_blitz_ypa != null && qb.qb_base_ypa != null) ypaAdj += scale * (+qb.qb_blitz_ypa - +qb.qb_base_ypa);
      if (qb.qb_blitz_sack != null && qb.qb_base_sack != null) sackAdj += scale * (+qb.qb_blitz_sack - +qb.qb_base_sack);
      if (qb.qb_blitz_int != null && qb.qb_base_int != null) intAdj += scale * (+qb.qb_blitz_int - +qb.qb_base_int);
    }
    const pressureRate = matchupPressureRate(side || {}, opp, league);
    qb._scr_add = 0;
    if (pressureRate != null && league.pressure != null) {
      // Pressure matchup: extra pressure share x this QB's pressured-minus-clean rates.
      let extra = clamp(pressureRate - +league.pressure, -0.1, 0.1) * sampleShrink(opp.pressure_n, 150);
      extra *= league.w_press == null ? 1 : +league.w_press;
      const ttt = qb.time_to_throw, lgTtt = league.time_to_throw;
      if (ttt != null && lgTtt) {
        const damp = clamp(1 - 0.45 * clamp((+lgTtt - +ttt) / 0.4, -0.5, 1), 0.7, 1.15);
        extra *= damp;
        qb._ttt_damp = Math.round(damp * 1000) / 1000;
      }
      const lp = league.press || {}, lc = league.clean || {};
      const qbWeight = league.w_press_qb == null ? 1 : +league.w_press_qb;
      const partWeight = league.w_press_parts || {};
      const gap = function (stat) {
        const base = lp[stat] == null || lc[stat] == null ? null : +lp[stat] - +lc[stat];
        const hi = qb["qb_press_" + stat], lo = qb["qb_clean_" + stat];
        const own = hi == null || lo == null ? null : +hi - +lo;
        let value = own == null ? base : base == null ? own : qbWeight * own + (1 - qbWeight) * base;
        return value == null ? null : value * (partWeight[stat] == null ? 1 : +partWeight[stat]);
      };
      if (extra) {
        const comp = gap("comp"), ypa = gap("ypa"), sk = gap("sack"), scr = gap("scr"), inter = gap("int");
        if (comp != null) compAdj += clamp(extra * comp, -0.02, 0.02);
        if (ypa != null) ypaAdj += clamp(extra * ypa, -0.3, 0.3);
        if (sk != null) sackAdj += clamp(extra * sk, -0.012, 0.012);
        if (inter != null) intAdj += clamp(extra * inter, -0.003, 0.003);
        if (scr != null) qb._scr_add = clamp(extra * scr, -0.02, 0.02);
      }
    }
    const manRate = opp.dc_man_rate != null ? +opp.dc_man_rate : opp.man_rate;
    const manLg = league.dc_man != null ? +league.dc_man : league.man;
    if (manRate != null && manLg != null && qb.qb_man_ypa != null && qb.qb_zone_ypa != null) {
      const extra = clamp(+manRate - +manLg, -0.15, 0.15);
      ypaAdj += sampleShrink(qb.qb_man_n, 80) * (extra ? extra / 0.15 : 0) * (+qb.qb_man_ypa - +qb.qb_zone_ypa) * 0.5;
    }
    qb._comp = clamp(+(qb._comp || 0.62) + clamp(compAdj, -0.025, 0.025), 0.54, 0.7);
    qb._ypa_abs = clamp(+(qb._ypa_abs || 6.4) + clamp(ypaAdj, -0.35, 0.35), 5.3, 7.7);
    qb._int = clamp(+(qb._int || 0.022) + clamp(intAdj, -0.004, 0.004), 0.012, 0.045);
    if (qb.ngs_air_yards != null && league.ngs_air_yards) {
      qb._ypa_abs = clamp(+(qb._ypa_abs || 6.4) * clamp(1 + 0.05 * clamp((+qb.ngs_air_yards - +league.ngs_air_yards) / 2, -1, 1), 0.94, 1.08), 5.3, 7.9);
    }
    if (qb.ngs_aggr != null && league.ngs_aggr) {
      qb._int = clamp(qb._int * clamp(1 + 0.10 * clamp((+qb.ngs_aggr - +league.ngs_aggr) / 0.10, -1, 1), 0.90, 1.12), 0.012, 0.048);
    }
    return clamp(sackAdj, -0.015, 0.015);
  }

  function tiltManZone(players, opp, league) {
    const manRate = opp.dc_man_rate != null ? +opp.dc_man_rate : opp.man_rate;
    const manLg = league.dc_man != null ? +league.dc_man : league.man;
    if (manRate == null || manLg == null) return;
    const extra = clamp(+manRate - +manLg, -0.15, 0.15);
    if (!extra) return;
    players.forEach(function (player) {
      if ((player.pos !== "WR" && player.pos !== "TE") || player.status === "out") return;
      if (player.man_ypt == null || player.zone_ypt == null) return;
      const shrink = sampleShrink(player.split_n, 40);
      const zone = Math.max(+player.zone_ypt, 6);
      const edge = (+player.man_ypt - +player.zone_ypt) / zone;
      const tilt = shrink * (extra / 0.15) * edge;
      player._weight = (+player._weight || 0) * clamp(1 + 0.22 * tilt, 0.94, 1.06);
      player._ypr = clamp(+(player._ypr || 11) * clamp(1 + 0.18 * tilt, 0.96, 1.04), 8, 14.5);
    });
  }

  function mixRole(player, expected, market) {
    return 0.42 * expected + 0.58 * market;
  }

  function blendCarries(players, rushTarget) {
    const backs = players.filter(function (player) { return player.pos === "RB" && player.status !== "out"; });
    const qbWeight = players.reduce(function (sum, player) {
      return sum + (player.pos === "QB" && player.status !== "out" ? +player._carry : 0);
    }, 0);
    const total = backs.reduce(function (sum, player) { return sum + +player._carry; }, 0) + qbWeight;
    if (total <= 0) return;
    const scales = [];
    backs.forEach(function (player) {
      if (player.bookRush == null) return;
      const expected = (+player._carry / total) * rushTarget * (+player._ypc || 4.4);
      if (expected < 1) return;
      scales.push([player, mixRole(player, expected, +player.bookRush) / expected]);
    });
    scales.forEach(function (pair) { pair[0]._carry = +pair[0]._carry * pair[1]; });
  }

  function baseTargets(player) {
    const season = player.tgt_pg == null ? null : +player.tgt_pg;
    const book = player.bookRecs == null ? null : +player.bookRecs;
    const catchRate = Math.max(+(player.catch || 0.7), 0.45);
    const implied = book == null ? null : book / catchRate;
    if (season != null && implied != null) return Math.max(0, 0.45 * season + 0.55 * implied);
    if (season != null) return Math.max(0, season);
    if (implied != null) return Math.max(0, implied);
    return 0;
  }

  function capTargets(player, value) {
    const season = player.tgt_pg == null ? null : +player.tgt_pg;
    if (player.pos === "RB") {
      if (season != null && season > 4) return Math.min(value, season * 1.25);
      return Math.min(value, 4);
    }
    if (season != null) return Math.min(value, season * 1.4);
    return Math.max(0, value);
  }

  function setRbCatchLength(player, targets) {
    if (targets <= 0.2) return;
    const season = player.rec_pg == null ? null : +player.rec_pg;
    const book = player.bookRec == null ? null : +player.bookRec;
    let yards = null;
    if (season != null && book != null) yards = 0.45 * season + 0.55 * book;
    else if (season != null) yards = season;
    else if (book != null) yards = book;
    if (yards == null) return;
    const catchRate = Math.max(+(player.catch || 0.7), 0.45);
    const receptions = Math.max(targets * catchRate * 0.85, 0.35);
    player._ypr = Math.max(2.5, Math.min(14.5, yards / receptions));
  }

  function anchorTargets(players, passPlays, untargetedRate) {
    const skill = players.filter(function (player) { return player.pos === "RB" || player.pos === "WR" || player.pos === "TE"; });
    const bases = skill.map(baseTargets);
    const active = [];
    let vacated = 0;
    let activeSum = 0;
    skill.forEach(function (player, index) {
      if (player.status === "out") vacated += bases[index];
      else { active.push([player, bases[index]]); activeSum += bases[index]; }
    });
    active.forEach(function (pair) {
      const extra = activeSum > 0 ? vacated * (pair[1] / activeSum) : 0;
      pair[0]._weight = capTargets(pair[0], pair[1] + extra);
      if (pair[0].pos === "RB") setRbCatchLength(pair[0], pair[0]._weight);
    });
    skill.forEach(function (player) { if (player.status === "out") player._weight = 0; });
    const allocated = active.reduce(function (sum, pair) { return sum + (+pair[0]._weight || 0); }, 0);
    let rate = untargetedRate == null ? 0.109 : clamp(+untargetedRate, 0, 0.4);
    if (passPlays <= 0) return rate;
    const budget = passPlays * (1 - rate);
    if (allocated > budget && budget > 0) {
      const scale = budget / allocated;
      active.forEach(function (pair) { pair[0]._weight = (+pair[0]._weight || 0) * scale; });
      return rate;
    }
    return Math.max(rate, Math.min(0.9, 1 - allocated / passPlays));
  }

  function expectedRec(player, share, passPlays, qb, sack) {
    if (!qb || share <= 0) return 0;
    const comp = +(qb._comp || 0.64);
    const ypa = +(qb._ypa_abs || 7);
    const opened = +(player._open || 1);
    const completeP = clamp(comp * (0.82 + 0.18 * opened), 0.52, 0.71);
    const rel = clamp(+(player._ypr || 11) / 11, 0.88, 1.18);
    const perCatch = (ypa / Math.max(comp, 0.55)) * rel;
    return share * passPlays * (1 - sack) * completeP * perCatch;
  }

  function desiredRec(player, expected) {
    const season = player.rec_pg == null ? null : +player.rec_pg;
    const book = player.bookRec == null ? null : +player.bookRec;
    if (player.pos === "TE") {
      if (season != null && book != null) return 0.45 * season + 0.55 * book;
      if (season != null) return season;
      if (book != null) return 0.42 * expected + 0.58 * book;
      return null;
    }
    if (season != null && book != null) {
      const blend = 0.45 * season + 0.55 * book;
      if (expected <= blend) return null;
      return 0.82 * blend;
    }
    if (season != null && expected > 1.25 * season) return 0.82 * season;
    return null;
  }

  function blendTargets(players, passPlays, qb, sack) {
    const pool = players.filter(function (player) { return player.pos !== "QB" && player._weight > 0; });
    if (!pool.length || !qb) return;
    for (let pass = 0; pass < 5; pass++) {
      let total = pool.reduce(function (sum, player) { return sum + +player._weight; }, 0) || 1;
      pool.forEach(function (player) {
        if (player.pos !== "WR" && player.pos !== "TE") return;
        const share = player._weight / total;
        const expected = expectedRec(player, share, passPlays, qb, sack);
        const desired = desiredRec(player, expected);
        if (desired == null || expected < 1) return;
        const newShare = clamp(share * desired / expected, 0.02, 0.42);
        if (Math.abs(newShare - share) < 0.004) return;
        const others = total - player._weight;
        player._weight = others * newShare / (1 - newShare);
        total = others + player._weight;
      });
    }
  }

  function shrinkTouchdowns(players, rng) {
    players.forEach(function (player) {
      if (player.bookTd == null) return;
      const rtd = player.box.rtd;
      const ctd = player.box.ctd;
      const scored = [];
      for (let i = 0; i < rtd.length; i++) if (rtd[i] + ctd[i] >= 1) scored.push(i);
      const model = rtd.length ? scored.length / rtd.length : 0;
      const target = clamp(0.42 * model + 0.58 * +player.bookTd, 0, 0.85);
      if (model <= 0 || Math.abs(target - model) < 0.015) return;
      if (target < model) {
        const keep = target / model;
        scored.forEach(function (index) {
          if (rng() > keep) {
            if (rtd[index] >= ctd[index]) rtd[index] = 0;
            else ctd[index] = 0;
          }
        });
        return;
      }
      const quiet = [];
      for (let i = 0; i < rtd.length; i++) if (rtd[i] + ctd[i] < 1) quiet.push(i);
      if (!quiet.length) return;
      const rate = Math.min(1, (target - model) / (quiet.length / rtd.length));
      quiet.forEach(function (index) {
        if (rng() < rate) {
          if (player.pos === "RB") rtd[index] = 1;
          else ctd[index] = 1;
        }
      });
    });
  }

  function concentrate(players) {
    const windows = { WR: 4, TE: 2, RB: 3, QB: 2 };
    Object.keys(windows).forEach(function (pos) {
      const keep = windows[pos];
      const group = players.filter(function (player) { return player.pos === pos; }).sort(function (a, b) { return a.depth - b.depth; });
      const active = group.filter(function (player) { return player.status !== "out"; });
      active.slice(keep).forEach(function (player) {
        player.route_pct = 0;
        player.tprr = 0;
        player.target = 0;
        if (pos === "RB" || pos === "WR" || pos === "TE") player.carry = 0;
      });
    });
  }

  function addGadgetCarries(players, rng, trials) {
    players.forEach(function (player) {
      const rate = +player._gadget || 0;
      if (rate <= 0) return;
      const ypc = +(player._ypc || player.ypc || 4.2);
      for (let trial = 0; trial < trials; trial++) {
        const count = poisson(rng, rate);
        for (let draw = 0; draw < count; draw++) {
          player.box.car[trial] += 1;
          player.box.ryd[trial] += lognorm(rng, Math.max(2.5, ypc));
        }
      }
    });
  }

  function shapeCarries(players) {
    parkSkillCarries(players);
    const backs = players.filter(function (player) { return player.pos === "RB" && player.status !== "out"; })
      .sort(function (a, b) { return a.depth - b.depth; });
    if (!backs.length) return;
    if (backs.every(function (player) { return player._carry <= 0; })) backs[0]._carry = 0.68;
    players.forEach(function (player) { if (player.pos === "QB") player._carry = 0; });
    capRushShare(players);
    applyQbRush(players);
  }

  function applyQbRush(players) {
    players.forEach(function (player) {
      if (player.pos !== "QB") return;
      player._carry = 0;
      if (!player._qbStarter || player.qb_rush_pg == null) {
        player._gadget = 0;
        return;
      }
      let carries = Math.max(0, +player.qb_rush_pg);
      let ypc = player.qb_rush_ypc == null ? 4.0 : +player.qb_rush_ypc;
      const recent = (player.role_log || []).map(function (game) { return +game.carries || 0; }).filter(function (val) { return val > 0; });
      if (recent.length) {
        const rec = recent.reduce(function (sum, val) { return sum + val; }, 0) / recent.length;
        if (carries > rec + 0.75) carries = 0.35 * carries + 0.65 * rec;
      }
      carries = Math.max(0, Math.min(8, carries));
      ypc = Math.max(1.5, Math.min(6.2, ypc));
      if (player.bookRush != null && ypc > 0) {
        let yards = carries * ypc;
        const bookCar = Math.min(carries + 1, +player.bookRush / ypc);
        carries = 0.60 * carries + 0.40 * bookCar;
        yards = 0.60 * yards + 0.40 * Math.min(+player.bookRush, 40);
        ypc = carries ? yards / carries : ypc;
      }
      player._gadget = carries;
      player._ypc = ypc;
    });
  }

  function liftAlpha(catchers) {
    let total = catchers.reduce(function (sum, player) { return sum + player._weight; }, 0);
    catchers.forEach(function (player) {
      if (player.pos !== "WR" || player.depth !== 0 || +(player.route_pct || 0) < 0.85 || total <= 0) return;
      const share = player._weight / total;
      const target = Math.min(0.32, Math.max(0.26, share));
      const others = total - player._weight;
      if (others <= 0 || target >= 0.95) return;
      player._weight = target * others / (1 - target);
      total = others + player._weight;
    });
  }

  function mean(values) {
    let sum = 0;
    for (let i = 0; i < values.length; i++) sum += values[i];
    return values.length ? sum / values.length : 0;
  }

  function curve(values) {
    const ordered = Array.from(values).sort(function (a, b) { return a - b; });
    const last = ordered.length - 1;
    const points = new Array(101);
    for (let step = 0; step <= 100; step++) {
      const index = Math.min(last, Math.max(0, Math.round(step / 100 * last)));
      points[step] = Math.round(ordered[index] * 100) / 100;
    }
    return points;
  }

  function meanW(values, weights) {
    if (!weights) return mean(values);
    let sum = 0, weight = 0;
    for (let i = 0; i < values.length; i++) {
      const w = +weights[i] || 0;
      sum += values[i] * w;
      weight += w;
    }
    return weight ? sum / weight : mean(values);
  }

  function curveW(values, weights) {
    if (!weights) return curve(values);
    const rows = Array.from(values).map(function (value, index) { return { v: value, w: +weights[index] || 0 }; });
    rows.sort(function (a, b) { return a.v - b.v; });
    const total = rows.reduce(function (sum, row) { return sum + row.w; }, 0);
    if (total <= 0) return curve(values);
    const points = new Array(101);
    let acc = 0, index = 0;
    for (let step = 0; step <= 100; step++) {
      const target = step / 100 * total;
      while (index < rows.length - 1 && acc + rows[index].w < target) {
        acc += rows[index].w;
        index += 1;
      }
      points[step] = Math.round(rows[index].v * 100) / 100;
    }
    return points;
  }

  function sideVolume(side) {
    const att = side.qb && side.qb._cal_att != null ? +side.qb._cal_att : 0;
    const car = (side.players || []).reduce(function (sum, player) {
      return sum + (player.pos === "RB" ? (+player._gadget || 0) : 0);
    }, 0);
    return { att: att, car: car, plays: att + car };
  }

  function sideSplit(side) {
    const vol = sideVolume(side);
    const pass = vol.plays > 0 ? vol.att / vol.plays : side.pass_rate;
    return { passPct: pass, runPct: 1 - pass, att: vol.att, car: vol.car, plays: vol.plays };
  }

  function modelWeatherFlags(spec, env) {
    env = env || environment(spec);
    const indoor = !!(env && env.indoor);
    const snow = !indoor && !!(spec.snow || /snow/i.test(String(spec.wx || spec.weather || spec.precip_type || "")));
    return {
      rain: !indoor && !!(spec.wet || +spec.precip >= 40 || +spec.precip_in >= 0.05),
      wind15: !indoor && +((env && env.wind) || 0) >= 15,
      snow: snow,
    };
  }

  function scalePassVolume(side, scale) {
    if (Math.abs(scale - 1) < 0.002) return;
    const qb = side.qb;
    if (qb) {
      if (qb._cal_att != null) qb._cal_att = Math.max(18, Math.min(48, +qb._cal_att * scale));
      if (qb._cal_comp != null) qb._cal_comp = +qb._cal_comp * scale;
      if (qb._cal_pyd != null) qb._cal_pyd = +qb._cal_pyd * scale;
      if (qb._cal_ptd != null) qb._cal_ptd = +qb._cal_ptd * (0.5 + 0.5 * scale);
    }
    (side.players || []).forEach(function (player) {
      if (player.pos === "WR" || player.pos === "TE" || player.pos === "RB") {
        if (player._cal_rec != null) player._cal_rec = +player._cal_rec * scale;
        if (player._cal_yds != null) player._cal_yds = +player._cal_yds * scale;
        if (player._weight) player._weight = +player._weight * scale;
        if (player._lam_ctd) player._lam_ctd = +player._lam_ctd * (0.5 + 0.5 * scale);
      }
    });
  }

  function scaleRushVolume(side, scale) {
    if (Math.abs(scale - 1) < 0.002) return;
    (side.players || []).forEach(function (player) {
      if (player.pos === "RB") {
        if (player._gadget) player._gadget = +player._gadget * scale;
        if (player._carry) player._carry = +player._carry * scale;
        if (player._lam_rtd) player._lam_rtd = +player._lam_rtd * (0.5 + 0.5 * scale);
      }
    });
    clampDepthCarries(side.players || []);
  }

  function applySplitOverride(side, userRunPct) {
    const raw = +userRunPct;
    const userRun = clamp(raw > 1 ? raw / 100 : raw, 0.30, 0.75);
    const userPass = 1 - userRun;
    const vol = sideVolume(side);
    if (vol.plays <= 0) {
      side.pass_rate = userPass;
      side._splitLocked = true;
      return;
    }
    scalePassVolume(side, (userPass * vol.plays) / Math.max(0.5, vol.att));
    scaleRushVolume(side, (userRun * vol.plays) / Math.max(0.5, vol.car));
    side.pass_rate = userPass;
    side._splitLocked = true;
  }

  function applyScriptToMeans(side, fromFavored, toFavored) {
    const oldM = scriptMults(fromFavored, null, false);
    const newM = scriptMults(toFavored, null, false);
    scalePassVolume(side, newM[0] / Math.max(0.5, oldM[0]));
    scaleRushVolume(side, newM[1] / Math.max(0.5, oldM[1]));
    const tgtScale = newM[2] / Math.max(0.5, oldM[2]);
    if (Math.abs(tgtScale - 1) >= 0.002) {
      (side.players || []).forEach(function (player) {
        if (player.pos !== "RB") return;
        if (player._cal_rec != null) player._cal_rec = +player._cal_rec * tgtScale;
        if (player._cal_yds != null) player._cal_yds = +player._cal_yds * tgtScale;
        if (player._weight) player._weight = +player._weight * tgtScale;
      });
    }
    const vol = sideVolume(side);
    if (vol.plays) side.pass_rate = vol.att / vol.plays;
  }

  function retargetScore(side, target) {
    const wanted = clamp(+target, 3, 55);
    const oldExp = 11 * (7 * side.p_td + 3 * side.p_fg);
    const pFg = side.p_fg;
    side.p_td = clamp((wanted / 11 - 3 * pFg) / Math.max(0.5, 7 - 3 * pFg), 0.04, 0.45);
    const scale = wanted / Math.max(6, oldExp);
    const tdScale = clamp(0.5 + 0.5 * scale, 0.55, 1.7);
    (side.players || []).forEach(function (player) {
      if (player._cal_ptd != null) player._cal_ptd = +player._cal_ptd * tdScale;
      if (player._lam_rtd) player._lam_rtd = +player._lam_rtd * tdScale;
      if (player._lam_ctd) player._lam_ctd = +player._lam_ctd * tdScale;
    });
    side.implied = wanted;
  }

  function applyPace(side, playsMult) {
    const mult = clamp(+playsMult, 0.85, 1.18);
    if (Math.abs(mult - 1) < 0.002) return;
    side.plays = +side.plays * mult;
    scalePassVolume(side, mult);
    scaleRushVolume(side, mult);
    const scoreScale = 1 + 0.35 * (mult - 1);
    side.p_td = clamp(side.p_td * scoreScale, 0.04, 0.45);
    (side.players || []).forEach(function (player) {
      if (player._cal_ptd != null) player._cal_ptd = +player._cal_ptd * scoreScale;
      if (player._lam_rtd) player._lam_rtd *= scoreScale;
      if (player._lam_ctd) player._lam_ctd *= scoreScale;
    });
  }

  function envFromToggles(spec, toggles) {
    const wind0 = +(spec.wind_game != null ? spec.wind_game : spec.wind) || 0;
    const forcedWind = toggles.wind15 ? Math.max(wind0, 18) : Math.min(wind0, 10);
    const fake = Object.assign({}, spec, {
      precip: toggles.rain || toggles.snow ? 80 : 0,
      precip_in: toggles.rain || toggles.snow ? 0.12 : 0,
      wet: !!(toggles.rain || toggles.snow),
      wind: forcedWind,
      wind_game: forcedWind,
      wind_mph: forcedWind,
      wind_late_mph: forcedWind,
      gust: toggles.wind15 ? Math.max(+spec.gust || 0, 24) : 0,
      gust_mph: toggles.wind15 ? Math.max(+spec.gust || 0, 24) : 0,
      gust_late_mph: toggles.wind15 ? Math.max(+spec.gust || 0, 24) : 0,
      weather: null,
      hours: null,
    });
    const env = environment(fake);
    if (toggles.snow && !env.indoor) {
      env.pass_boost *= 0.96;
      env.comp_pen += 0.02;
      env.run_nudge += 0.03;
      env.fg_pen = Math.min(0.28, (+env.fg_pen || 0) + 0.06);
      env.fumble_mult = Math.max(+env.fumble_mult || 1, 1.3);
    }
    return env;
  }

  function applyEnvRatio(side, oldEnv, newEnv) {
    const boost = (+newEnv.pass_boost || 1) / Math.max(0.5, +oldEnv.pass_boost || 1);
    const compShift = (+newEnv.comp_pen || 0) - (+oldEnv.comp_pen || 0);
    const recM = 1 - Math.min(0.06, Math.max(-0.06, compShift * 0.6));
    const attM = (+newEnv.att_m || 1) / Math.max(0.5, +oldEnv.att_m || 1);
    const paceM = (+newEnv.pace_m || 1) / Math.max(0.5, +oldEnv.pace_m || 1);
    const deep = 1 - Math.min(0.10, Math.max(0, (1 - boost) * 0.5 + Math.max(0, compShift) * 0.4));
    const qb = side.qb;
    if (qb) {
      if (qb._cal_comp != null) qb._cal_comp = +qb._cal_comp * recM;
      if (qb._cal_pyd != null) qb._cal_pyd = +qb._cal_pyd * boost * deep;
      if (qb._cal_ptd != null) qb._cal_ptd = +qb._cal_ptd * boost;
      if (qb._ypa_abs != null) qb._ypa_abs = +qb._ypa_abs * boost * deep;
      if (qb._comp != null) qb._comp = clamp(+qb._comp - compShift, 0.52, 0.70);
    }
    (side.players || []).forEach(function (player) {
      const adot = player.adot == null ? 10 : +player.adot;
      const extra = 1 - Math.min(0.10, Math.max(0, (adot - 8) / 20) * Math.max(0, 1 - deep) * 2);
      if (player._cal_yds != null) player._cal_yds = +player._cal_yds * boost * extra;
      if (player._cal_rec != null) player._cal_rec = +player._cal_rec * recM;
    });
    const ratioEnv = { indoor: !!(newEnv && newEnv.indoor), att_m: attM, pace_m: paceM, pass_boost: boost };
    const rushAdd = applyWeatherVolume(side.players || [], qb, ratioEnv);
    side.weather_rush_add = (side.weather_rush_add || 0) + rushAdd;
    const vol = sideVolume(side);
    if (vol.plays) side.pass_rate = vol.att / vol.plays;
    if (vol.plays) side.plays = vol.plays / 11;
    side.p_fg = clamp(0.18 * (1 - (+newEnv.fg_pen || 0)), 0.08, 0.24);
    clampDepthCarries(side.players || []);
  }

  function shiftBlowoutVolume(side, share) {
    const cut = clamp(share, 0.04, 0.16);
    function move(group, field) {
      const ordered = group.slice().sort(function (a, b) { return (a.depth == null ? 99 : a.depth) - (b.depth == null ? 99 : b.depth); });
      const star = ordered[0];
      const depth = ordered.slice(1);
      if (!star || !depth.length || !(+star[field] > 0)) return;
      const pool = +star[field] * cut;
      star[field] = +star[field] - pool;
      const weights = depth.map(function (player) { return Math.max(+player[field] || 0.01, 0.01); });
      const total = weights.reduce(function (a, b) { return a + b; }, 0) || 1;
      depth.forEach(function (player, i) { player[field] = (+player[field] || 0) + pool * weights[i] / total; });
    }
    const rbs = (side.players || []).filter(function (player) { return player.pos === "RB"; });
    const skill = (side.players || []).filter(function (player) { return player.pos === "WR" || player.pos === "TE"; });
    move(rbs, "_gadget");
    move(rbs, "_carry");
    move(skill, "_weight");
    move(skill, "_cal_rec");
    move(skill, "_cal_yds");
    clampDepthCarries(side.players || []);
  }

  function finiteNum(value) {
    if (value == null || value === "") return null;
    const n = +value;
    return Number.isFinite(n) ? n : null;
  }

  function pctMap(shares) {
    const raw = {};
    Object.keys(shares || {}).forEach(function (name) {
      const n = +shares[name];
      if (!Number.isFinite(n) || n < 0) return;
      raw[name] = n;
    });
    const vals = Object.keys(raw).map(function (name) { return raw[name]; });
    if (!vals.length) return {};
    const max = Math.max.apply(null, vals);
    const sum = vals.reduce(function (total, value) { return total + value; }, 0);
    // usagePack and the sliders store 0-100 percents, including 0.6 and 1.0.
    // Only treat the map as 0-1 fractions when it already looks like a full allocation.
    const asPercent = !(max <= 1 && sum <= 1.05 && sum >= 0.5);
    const out = {};
    Object.keys(raw).forEach(function (name) {
      out[name] = asPercent ? raw[name] / 100 : raw[name];
    });
    return out;
  }

  function usagePack(side) {
    const players = (side.players || []).filter(function (player) { return player.status !== "out"; });
    const rbs = players.filter(function (player) { return player.pos === "RB"; });
    const catchers = players.filter(function (player) {
      return (player.pos === "WR" || player.pos === "TE" || player.pos === "RB") && ((+player._weight || 0) > 0 || (+player._cal_rec || 0) > 0 || player.pos !== "RB");
    });
    const qbs = players.filter(function (player) { return player.pos === "QB"; });
    const carTot = rbs.reduce(function (sum, player) { return sum + (+player._gadget || 0); }, 0);
    const tgtTot = catchers.reduce(function (sum, player) { return sum + (+player._weight || 0); }, 0);
    const attTot = qbs.reduce(function (sum, player) { return sum + (player === side.qb ? (+player._cal_att || 0) : 0); }, 0);
    function shares(list, total, get) {
      const map = {};
      list.forEach(function (player) {
        map[player.name] = total > 0 ? Math.round(get(player) / total * 1000) / 10 : 0;
      });
      return map;
    }
    function meta(list) {
      return list.map(function (player) {
        const ypc = player._ypc != null ? Math.round(+player._ypc * 100) / 100 : null;
        const tgt = +player._weight || 0;
        const ypt = tgt > 0 && player._cal_yds != null ? Math.round((+player._cal_yds / tgt) * 100) / 100 : (player._ypr != null ? Math.round(+player._ypr * 100) / 100 : null);
        const rushYds = player._cal_ryd != null ? +player._cal_ryd : ((+player._gadget || +player._carry || 0) * (+player._ypc || 0));
        return {
          name: player.name, pos: player.pos, depth: player.depth, espn_id: player.espn_id || "",
          sr: 100,
          ypc: ypc, ypt: ypt, usage_actual: player.usage_actual || null,
          passYds: player._cal_pyd != null ? Math.round(+player._cal_pyd * 10) / 10 : null,
          rushYds: rushYds ? Math.round(rushYds * 10) / 10 : null,
          recYds: player._cal_yds != null ? Math.round(+player._cal_yds * 10) / 10 : null,
          att: player._cal_att != null ? Math.round(+player._cal_att * 10) / 10 : null,
          carries: Math.round((+player._gadget || +player._carry || 0) * 10) / 10,
          targets: Math.round(tgt * 10) / 10,
          rec: player._cal_rec != null ? Math.round(+player._cal_rec * 10) / 10 : null,
        };
      });
    }
    const qbAtt = {};
    qbs.forEach(function (player) {
      qbAtt[player.name] = player === side.qb && (attTot > 0 || qbs.length === 1) ? 100 : 0;
    });
    const qbRush = {};
    qbs.forEach(function (player) {
      qbRush[player.name] = Math.round((+player._gadget || 0) * 10) / 10;
    });
    return {
      carries: shares(rbs, carTot, function (player) { return +player._gadget || 0; }),
      targets: shares(catchers, tgtTot, function (player) { return +player._weight || 0; }),
      qbAtt: qbAtt,
      qbRush: qbRush,
      players: meta(players),
    };
  }

  function applyCarryShares(side, shares) {
    const map = pctMap(shares);
    if (!Object.keys(map).length) return false;
    const rbs = (side.players || []).filter(function (player) { return player.pos === "RB"; });
    const total = rbs.reduce(function (sum, player) { return sum + (+player._gadget || 0); }, 0);
    if (total <= 0) return false;
    const base = {};
    rbs.forEach(function (player) { base[player.name] = +player._gadget || 0; });
    let listed = 0;
    rbs.forEach(function (player) {
      if (map[player.name] == null) return;
      listed += map[player.name];
    });
    const leftover = Math.max(0, 1 - listed);
    const unlistedBase = rbs.reduce(function (sum, player) {
      return sum + (map[player.name] == null ? (base[player.name] || 0) : 0);
    }, 0);
    rbs.forEach(function (player) {
      let sh = map[player.name];
      if (sh == null) {
        sh = leftover > 0 && unlistedBase > 0 ? leftover * (base[player.name] || 0) / unlistedBase : 0;
      }
      const cap = shareCap(player, sh, (base[player.name] || 0) / total, "carries");
      sh = cap;
      const target = total * sh;
      const cur = +player._gadget || 0;
      const scale = cur > 0.01 ? target / cur : 0;
      player._gadget = target;
      if (cur > 0.01) {
        if (player._carry) player._carry = +player._carry * scale;
        if (player._lam_rtd) player._lam_rtd = +player._lam_rtd * (0.5 + 0.5 * scale);
      } else if (target > 0) {
        player._carry = target;
      }
    });
    renormalizeField(rbs, "_gadget", total);
    clampDepthCarries(side.players || []);
    return true;
  }

  function isBackupSkill(player) {
    const depth = +player.depth || 0;
    if (player.pos === "TE") return depth >= 1;
    if (player.pos === "WR") return depth >= 3;
    if (player.pos === "RB") return depth >= 2;
    return false;
  }

  function shareCap(player, requested, baseShare, kind) {
    const ceiling = kind === "targets" ? 0.50 : 0.85;
    const want = Math.max(0, Math.min(ceiling, +requested || 0));
    return want;
  }

  function renormalizeField(players, field, targetTot) {
    const got = players.reduce(function (sum, player) { return sum + (+player[field] || 0); }, 0);
    if (got <= 0 || targetTot <= 0 || Math.abs(got - targetTot) < 0.01) return;
    const scale = targetTot / got;
    players.forEach(function (player) {
      if (player[field]) player[field] = +player[field] * scale;
    });
  }

  function applyTargetShares(side, shares) {
    const map = pctMap(shares);
    if (!Object.keys(map).length) return false;
    const catchers = (side.players || []).filter(function (player) {
      return player.pos === "WR" || player.pos === "TE" || player.pos === "RB";
    });
    const weightTot = catchers.reduce(function (sum, player) { return sum + (+player._weight || 0); }, 0);
    const recTot = catchers.reduce(function (sum, player) { return sum + (+player._cal_rec || 0); }, 0);
    const ydsTot = catchers.reduce(function (sum, player) { return sum + (+player._cal_yds || 0); }, 0);
    if (weightTot <= 0) return false;
    const base = {};
    catchers.forEach(function (player) { base[player.name] = +player._weight || 0; });
    let listed = 0;
    catchers.forEach(function (player) {
      if (map[player.name] == null) return;
      listed += map[player.name];
    });
    const leftover = Math.max(0, 1 - listed);
    const unlistedBase = catchers.reduce(function (sum, player) {
      return sum + (map[player.name] == null ? (base[player.name] || 0) : 0);
    }, 0);
    catchers.forEach(function (player) {
      let sh = map[player.name];
      if (sh == null) {
        sh = leftover > 0 && unlistedBase > 0 ? leftover * (base[player.name] || 0) / unlistedBase : 0;
      }
      sh = shareCap(player, sh, (base[player.name] || 0) / weightTot, "targets");
      const curW = +player._weight || 0;
      const scaleW = curW > 0.01 ? (weightTot * sh) / curW : 0;
      player._weight = weightTot * sh;
      if (player._cal_rec != null) player._cal_rec = recTot * sh;
      if (player._cal_yds != null) player._cal_yds = ydsTot * sh;
      if (player._lam_ctd && scaleW) player._lam_ctd = +player._lam_ctd * (0.5 + 0.5 * scaleW);
      else if (player._lam_ctd && sh === 0) player._lam_ctd = 0;
    });
    renormalizeField(catchers, "_weight", weightTot);
    renormalizeField(catchers, "_cal_rec", recTot);
    renormalizeField(catchers, "_cal_yds", ydsTot);
    return true;
  }

  function applyQbShares(side, shares) {
    const map = pctMap(shares);
    if (!Object.keys(map).length || !side.qb) return false;
    const qbs = (side.players || []).filter(function (player) { return player.pos === "QB"; });
    const total = +side.qb._cal_att || 0;
    if (total <= 0 || qbs.length <= 1) return false;
    const starterShare = map[side.qb.name];
    if (starterShare == null) return false;
    const scale = starterShare / Math.max(0.01, 1);
    // We only scale the starter's means down and do not invent a full backup passing line
    // unless a second QB already has calibrated attempts. Team attempts stay constant
    // by leaving leftover with the starter when no backup volume exists.
    const backup = qbs.find(function (player) { return player !== side.qb; });
    if (!backup || starterShare >= 0.995) return false;
    const keep = total * starterShare;
    const move = total - keep;
    const ratio = keep / total;
    side.qb._cal_att = keep;
    if (side.qb._cal_comp != null) side.qb._cal_comp *= ratio;
    if (side.qb._cal_pyd != null) side.qb._cal_pyd *= ratio;
    if (side.qb._cal_ptd != null) side.qb._cal_ptd *= (0.5 + 0.5 * ratio);
    backup._cal_att = (backup._cal_att || 0) + move;
    backup._cal_comp = (backup._cal_comp || 0) + move * Math.min(Math.max(+(backup.comp || 0.60), 0.50), 0.70);
    backup._cal_pyd = (backup._cal_pyd || 0) + move * Math.min(+(backup.ypa || 6.4), 6.4);
    return true;
  }

  function playerBaselineSr(player) {
    const s = (player && player.splits && player.splits.success) || {};
    const v = s.matchup != null ? +s.matchup : s.player != null ? +s.player : s.league != null ? +s.league : 0.45;
    return clamp(v > 1 ? v / 100 : v, 0.15, 0.75);
  }

  function successFactor(userPct, baseline) {
    // Slider is 0-100. Never treat 1 as "100%".
    const user = clamp(+userPct, 0, 100) / 100;
    const baseRaw = +baseline || 0.45;
    const base = clamp(baseRaw > 1 ? baseRaw / 100 : baseRaw, 0.08, 0.85);
    return clamp(Math.pow(Math.max(0.04, user) / base, 1.7), 0.30, 1.80);
  }

  function successYardsMonotonic() {
    const base = 0.42;
    let prev = -1;
    let rose = 0;
    for (let s = 0; s <= 100; s += 1) {
      const y = 100 * successFactor(s, base);
      if (y < prev - 1e-9) return false;
      if (y > prev + 1e-9) rose++;
      prev = y;
    }
    // Floor/ceiling clamps can flatten the tails; the mid range must still climb.
    return rose >= 30 && successFactor(60, base) > successFactor(39, base);
  }

  function scalePlayerEfficiency(player, m, scoreLocked, only) {
    const volM = clamp(0.55 + 0.45 * m, 0.70, 1.30);
    const rush = !only || only === "rush";
    const rec = !only || only === "rec";
    const pas = !only || only === "pass";
    if (rush && player._ypc && (player.pos === "RB" || player.pos === "QB" || (+player._gadget || 0) > 0 || (+player._carry || 0) > 0)) player._ypc = clamp(+player._ypc * m, 1.0, 7.5);
    if (rec && player._ypr) player._ypr = clamp(+player._ypr * m, 3, 20);
    if (pas && player._ypa_abs != null) player._ypa_abs = +player._ypa_abs * m;
    if (pas && player._cal_pyd != null) player._cal_pyd = +player._cal_pyd * m;
    if (rec && player._cal_yds != null) player._cal_yds = +player._cal_yds * m;
    if (rush && player._cal_ryd != null) player._cal_ryd = +player._cal_ryd * m;
    if (rec && player._cal_rec != null) player._cal_rec = +player._cal_rec * volM;
    if (pas && player._cal_comp != null) player._cal_comp = +player._cal_comp * volM;
    if (pas && player._comp != null) player._comp = clamp(+player._comp * clamp(1 + 0.25 * (m - 1), 0.85, 1.15), 0.50, 0.78);
    if (!scoreLocked) {
      if (rush && player._lam_rtd) player._lam_rtd = +player._lam_rtd * volM;
      if (rec && player._lam_ctd) player._lam_ctd = +player._lam_ctd * volM;
      if (pas && player._cal_ptd != null) player._cal_ptd = +player._cal_ptd * volM;
    }
  }

  function primarySuccessChannel(player) {
    if (player.pos === "QB") return "pass";
    if (player.pos === "RB") return "rush";
    return "rec";
  }

  function applyChannelSuccess(side, shares, scoreLocked, only) {
    if (!shares) return false;
    let used = false;
    (side.players || []).forEach(function (player) {
      if (shares[player.name] == null) return;
      const user = +shares[player.name];
      if (!Number.isFinite(user)) return;
      const m = clamp(user / 100, 0.25, 3.00);
      if (Math.abs(m - 1) < 0.008) return;
      const channel = only || primarySuccessChannel(player);
      if (hasYardPin(player, channel === "pass" ? "pyd" : channel === "rush" ? "ryd" : "cyd")) return;
      scalePlayerEfficiency(player, m, scoreLocked, channel);
      used = true;
    });
    return used;
  }

  function applyPlayerSuccess(side, shares, scoreLocked) {
    return applyChannelSuccess(side, shares, scoreLocked, null);
  }

  function applyGradedBlowout(trailer, leader, by, opts) {
    const margin = clamp(+by, 0, 28);
    if (margin < 1) return false;
    const intensity = margin / 28;
    const splitsDone = !!(opts && opts.splitsDone);
    // If projected scores already set the pass/run script, only add pace
    // and late-game sitting. Otherwise move the split here too.
    if (!splitsDone) {
      if (!trailer._splitLocked) {
        const vol = sideVolume(trailer);
        if (vol.plays > 0) {
          const pass = clamp(vol.att / vol.plays + 0.04 + 0.12 * intensity, 0.30, 0.75);
          applySplitOverride(trailer, (1 - pass) * 100);
          trailer._splitLocked = false;
        }
      }
      if (!leader._splitLocked) {
        const vol = sideVolume(leader);
        if (vol.plays > 0) {
          const pass = clamp(vol.att / vol.plays - 0.03 - 0.10 * intensity, 0.30, 0.75);
          applySplitOverride(leader, (1 - pass) * 100);
          leader._splitLocked = false;
        }
      }
    }
    applyPace(trailer, 1 + 0.03 + 0.08 * intensity);
    applyPace(leader, 1 - 0.02 - 0.06 * intensity);
    if (margin >= 14) {
      const share = clamp(0.06 + 0.12 * ((margin - 14) / 14), 0.06, 0.18);
      shiftBlowoutVolume(leader, share);
      leader._blowout = true;
      trailer._blowout = true;
    }
    return true;
  }

  function applySuccessMult(side, pct, scoreLocked) {
    const m = 1 + clamp(+pct, -25, 25) / 100;
    if (Math.abs(m - 1) < 0.002) return false;
    if (side.qb) {
      if (side.qb._ypa_abs != null) side.qb._ypa_abs = +side.qb._ypa_abs * m;
      if (side.qb._cal_pyd != null) side.qb._cal_pyd = +side.qb._cal_pyd * m;
      if (!scoreLocked && side.qb._cal_ptd != null) side.qb._cal_ptd = +side.qb._cal_ptd * m;
    }
    (side.players || []).forEach(function (player) {
      if (player._ypc) player._ypc = +player._ypc * m;
      if (player._ypr) player._ypr = +player._ypr * m;
      if (player._cal_yds != null) player._cal_yds = +player._cal_yds * m;
      if (!scoreLocked) {
        if (player._lam_rtd) player._lam_rtd = +player._lam_rtd * m;
        if (player._lam_ctd) player._lam_ctd = +player._lam_ctd * m;
      }
    });
    if (!scoreLocked) side.p_td = clamp(side.p_td * m, 0.04, 0.45);
    return true;
  }

  function refreshSidePools(side) {
    side.rushers = (side.players || []).filter(function (player) { return player.pos === "RB" && ((+player._carry || 0) > 0 || (+player._gadget || 0) > 0); });
    side.catchers = (side.players || []).filter(function (player) { return player.pos !== "QB" && (+player._weight || 0) > 0; });
  }

  function applyQbRushShares(side, shares) {
    if (!shares) return false;
    let used = false;
    (side.players || []).forEach(function (player) {
      if (player.pos !== "QB" || shares[player.name] == null) return;
      const want = +shares[player.name];
      if (!Number.isFinite(want) || want < 0) return;
      player._gadget = want;
      player._qbRushLocked = true;
      if ((+player._ypc || 0) <= 0) player._ypc = player.qb_rush_ypc == null ? 4.2 : +player.qb_rush_ypc;
      if (player._cal_ryd != null && want > 0) player._cal_ryd = want * +player._ypc;
      used = true;
    });
    return used;
  }

  function applyUsage(side, usage) {
    if (!usage) return false;
    let used = false;
    if (usage.carries) used = applyCarryShares(side, usage.carries) || used;
    if (usage.targets) used = applyTargetShares(side, usage.targets) || used;
    if (usage.qbAtt) used = applyQbShares(side, usage.qbAtt) || used;
    if (usage.qbRush) used = applyQbRushShares(side, usage.qbRush) || used;
    if (used) refreshSidePools(side);
    return used;
  }

  function setYardPin(player, key, want) {
    player._userYardPins = player._userYardPins || {};
    player._userYardPins[key] = want;
    if (!player._userYardStat) {
      player._userYards = want;
      player._userYardStat = key;
    }
  }

  function hasYardPin(player, key) {
    if (!player) return false;
    if (player._userYardPins && player._userYardPins[key] != null) return true;
    return player._userYards != null && (player._userYardStat || (player.pos === "QB" ? "pyd" : "cyd")) === key;
  }

  function setRecYards(player, want, scoreLocked) {
    player._cal_yds = Math.max(0, want);
    setYardPin(player, "cyd", want);
    if ((+player._cal_rec || 0) > 0.05) player._ypr = Math.max(2.5, want / +player._cal_rec);
  }

  function setRushYards(player, want) {
    const cars = +player._gadget || +player._carry || 0;
    if (cars > 0.2) player._ypc = want / cars;
    else if ((+player._ypc || 0) > 0) {
      const need = Math.max(0.5, want / +player._ypc);
      player._gadget = need;
    }
    player._cal_ryd = want;
    setYardPin(player, "ryd", want);
  }

  function applyNamedYards(side, yards, setter) {
    if (!yards) return false;
    let used = false;
    (side.players || []).forEach(function (player) {
      if (yards[player.name] == null) return;
      const want = +yards[player.name];
      if (!Number.isFinite(want) || want < 0) return;
      setter(player, want);
      used = true;
    });
    return used;
  }

  function applyPlayerYards(side, yards, scoreLocked) {
    return applyNamedYards(side, yards, function (player, want) {
      if (player.pos === "QB") {
        player._cal_pyd = want;
        setYardPin(player, "pyd", want);
      } else if (player.pos === "RB") {
        setRushYards(player, want);
      } else {
        setRecYards(player, want, scoreLocked);
      }
    });
  }

  function applyPlayerRecYards(side, yards, scoreLocked) {
    return applyNamedYards(side, yards, function (player, want) { setRecYards(player, want, scoreLocked); });
  }

  function applyPlayerRushYards(side, yards) {
    return applyNamedYards(side, yards, function (player, want) { setRushYards(player, want); });
  }

  function pinUserYardMeans(sides, trials, weights, teamPass) {
    sides.forEach(function (side, sideIndex) {
      (side.players || []).forEach(function (player) {
        if (!player.box) return;
        const pins = Object.assign({}, player._userYardPins || {});
        if (player._userYards != null) {
          const key = player._userYardStat || (player.pos === "QB" ? "pyd" : "cyd");
          if (pins[key] == null) pins[key] = +player._userYards;
        }
        Object.keys(pins).forEach(function (key) {
          const want = +pins[key];
          if (!Number.isFinite(want) || want < 0) return;
          const arr = player.box[key];
          if (!arr) return;
          const cur = meanW(arr, weights);
          if (cur > 0.05) {
            const scale = want / cur;
            for (let i = 0; i < trials; i++) arr[i] *= scale;
          } else {
            for (let i = 0; i < trials; i++) arr[i] = want;
          }
          if (key === "pyd" && teamPass && teamPass[sideIndex]) {
            for (let i = 0; i < trials; i++) teamPass[sideIndex][i] = arr[i];
          }
        });
        if (player._qbRushLocked && player.box.car && player._gadget != null) {
          const wantCar = +player._gadget;
          if (Number.isFinite(wantCar) && wantCar >= 0) {
            const curCar = meanW(player.box.car, weights);
            if (curCar > 0.05) {
              const scale = wantCar / curCar;
              for (let i = 0; i < trials; i++) player.box.car[i] *= scale;
            } else {
              for (let i = 0; i < trials; i++) player.box.car[i] = wantCar;
            }
          }
        }
      });
    });
  }

  // A user scenario that changes receivers (success, usage, rec volume) changes the QB's line with them,
  // so the receivers still add up to the QB. Yard pins are applied last and stay exact.
  function syncQbToReceivers(side) {
    const qb = side.qb;
    if (!qb || qb._cal_comp == null) return;
    const pool = (side.players || []).filter(function (player) {
      return GUARD_POS[player.pos] && !isOut(player) && (+player._cal_rec > 0 || +player._cal_yds > 0);
    });
    if (!pool.length) return;
    let rec = 0, yds = 0;
    pool.forEach(function (player) { rec += +player._cal_rec || 0; yds += +player._cal_yds || 0; });
    if (rec > 0.5) qb._cal_comp = rec;
    if (yds > 20 && !hasYardPin(qb, "pyd")) qb._cal_pyd = yds;
    if (qb._cal_att != null && qb._cal_comp > 0.75 * +qb._cal_att) qb._cal_att = qb._cal_comp / 0.72;
  }

  function applyUserScenario(scenario, away, home, env, spec) {
    if (!scenario || typeof scenario !== "object") return false;
    let used = false;
    const wx = scenario.weather;
    if (wx && (wx.rain != null || wx.wind15 != null || wx.snow != null)) {
      const next = envFromToggles(spec, { rain: !!wx.rain, wind15: !!wx.wind15, snow: !!wx.snow });
      applyEnvRatio(away, env, next);
      applyEnvRatio(home, env, next);
      env.pass_boost = next.pass_boost;
      env.comp_pen = next.comp_pen;
      env.run_nudge = next.run_nudge;
      env.fg_pen = next.fg_pen;
      env.fumble_mult = next.fumble_mult;
      env.wind = next.wind;
      env.att_m = next.att_m;
      env.pace_m = next.pace_m;
      env.pass_yds_m = next.pass_yds_m;
      env.applied = next.applied;
      env.h1 = next.h1;
      env.h2 = next.h2;
      env.indoor = next.indoor;
      used = true;
    }
    let playsMult = 1;
    if (scenario.playsMult != null) playsMult = +scenario.playsMult;
    else if (scenario.pace === "slow") playsMult = 0.92;
    else if (scenario.pace === "fast") playsMult = 1.10;
    if (Math.abs(playsMult - 1) >= 0.002) {
      applyPace(away, playsMult);
      applyPace(home, playsMult);
      used = true;
    }
    const awayScore = finiteNum(scenario.awayScore);
    const homeScore = finiteNum(scenario.homeScore);
    const awaySucc = finiteNum(scenario.awaySuccess);
    const homeSucc = finiteNum(scenario.homeSuccess);
    if (awaySucc) { if (applySuccessMult(away, awaySucc, awayScore != null)) used = true; }
    if (homeSucc) { if (applySuccessMult(home, homeSucc, homeScore != null)) used = true; }
    if (scenario.usage) {
      if (applyUsage(away, scenario.usage.away)) used = true;
      if (applyUsage(home, scenario.usage.home)) used = true;
    }
    const awayScoreLocked = awayScore != null;
    const homeScoreLocked = homeScore != null;
    // Success % of the projected sim first, then game script stacks on top.
    if (scenario.playerSuccess) {
      if (applyPlayerSuccess(away, scenario.playerSuccess.away, awayScoreLocked)) used = true;
      if (applyPlayerSuccess(home, scenario.playerSuccess.home, homeScoreLocked)) used = true;
    }
    if (scenario.playerRecSuccess) {
      if (applyChannelSuccess(away, scenario.playerRecSuccess.away, awayScoreLocked, "rec")) used = true;
      if (applyChannelSuccess(home, scenario.playerRecSuccess.home, homeScoreLocked, "rec")) used = true;
    }
    if (scenario.playerRushSuccess) {
      if (applyChannelSuccess(away, scenario.playerRushSuccess.away, awayScoreLocked, "rush")) used = true;
      if (applyChannelSuccess(home, scenario.playerRushSuccess.home, homeScoreLocked, "rush")) used = true;
    }
    const awayRun = finiteNum(scenario.awayRunPct);
    const homeRun = finiteNum(scenario.homeRunPct);
    if (awayRun != null) { applySplitOverride(away, awayRun); used = true; }
    if (homeRun != null) { applySplitOverride(home, homeRun); used = true; }
    const scored = awayScore != null && homeScore != null;
    if (scored) {
      if (!away._splitLocked) {
        applyScriptToMeans(away, away.favored, awayScore - homeScore);
        used = true;
      }
      if (!home._splitLocked) {
        applyScriptToMeans(home, home.favored, homeScore - awayScore);
        used = true;
      }
    }
    if (awayScore != null) { retargetScore(away, awayScore); used = true; }
    if (homeScore != null) { retargetScore(home, homeScore); used = true; }
    const trail = scenario.blowoutTrail;
    const blowBy = finiteNum(scenario.blowoutBy);
    if (trail && blowBy && blowBy >= 1) {
      const trailer = trail === "home" ? home : away;
      const leader = trail === "home" ? away : home;
      if (applyGradedBlowout(trailer, leader, blowBy, { splitsDone: scored })) used = true;
    } else if (scenario.blowout) {
      shiftBlowoutVolume(away, 0.10);
      shiftBlowoutVolume(home, 0.10);
      away._blowout = true;
      home._blowout = true;
      used = true;
    }
    // Direct yards overrides land last so the number Nick types is the one that sticks.
    if (scenario.playerYards) {
      if (applyPlayerYards(away, scenario.playerYards.away, awayScoreLocked)) used = true;
      if (applyPlayerYards(home, scenario.playerYards.home, homeScoreLocked)) used = true;
    }
    if (scenario.playerRecYards) {
      if (applyPlayerRecYards(away, scenario.playerRecYards.away, awayScoreLocked)) used = true;
      if (applyPlayerRecYards(home, scenario.playerRecYards.home, homeScoreLocked)) used = true;
    }
    if (scenario.playerRushYards) {
      if (applyPlayerRushYards(away, scenario.playerRushYards.away)) used = true;
      if (applyPlayerRushYards(home, scenario.playerRushYards.home)) used = true;
    }
    return used;
  }

  function inspectMatchup(spec) {
    const env = environment(spec);
    const away = prepareSide(spec.away || {}, spec.home || {}, spec, env, false);
    const home = prepareSide(spec.home || {}, spec.away || {}, spec, env, true);
    function pack(side) {
      const split = sideSplit(side);
      return {
        runPct: split.runPct,
        passPct: split.passPct,
        plays: split.plays,
        score: +side.implied,
        att: split.att,
        car: split.car,
        usage: usagePack(side),
        injury_impact: side.injury_impact || null,
      };
    }
    const rushAvg = ((away.weather_rush_add || 0) + (home.weather_rush_add || 0)) / 2;
    env.weather_adj = formatWeatherAdj(env, rushAvg);
    return { away: pack(away), home: pack(home), weather: modelWeatherFlags(spec, env), indoor: !!env.indoor, weather_adj: env.weather_adj };
  }


  function volumeCap(player, stat) {
    const floor = { rec_yds: 112, rush_yds: 108, rush_att: 23, targets: 14 }[stat] || 0;
    const ceiling = { rec_yds: 200, rush_yds: 250, rush_att: 35, targets: 22 }[stat] || floor;
    const logs = [];
    (player && player.role_log || []).forEach(function (row) { if (row) logs.push(row); });
    const splits = (player && player.splits) || {};
    ["vs_opp", "receiving", "rushing"].forEach(function (key) {
      const block = splits[key] || {};
      (block.log || []).forEach(function (row) { if (row) logs.push(row); });
      ((block.vs_opp || {}).log || []).forEach(function (row) { if (row) logs.push(row); });
    });
    function logVal(row) {
      if (stat === "rec_yds") return +(row.yds != null ? row.yds : (row.rec_yds != null ? row.rec_yds : row.recYds)) || 0;
      if (stat === "rush_yds") return +(row.rush_yds != null ? row.rush_yds : row.rushYds) || 0;
      if (stat === "rush_att") return +(row.att != null ? row.att : (row.carries != null ? row.carries : row.car)) || 0;
      if (stat === "targets") return +(row.tgt != null ? row.tgt : row.targets) || 0;
      return 0;
    }
    let high = 0;
    logs.forEach(function (row) { high = Math.max(high, logVal(row)); });
    let avg = 0;
    if (stat === "rec_yds") avg = +(player && player.rec_pg) || 0;
    else if (stat === "rush_yds") avg = +(player && player.rush_pg) || 0;
    else if (stat === "rush_att") avg = +(player && player.role_carries) || 0;
    else if (stat === "targets") avg = +(player && (player.tgt_pg || player.role_targets)) || 0;
    return Math.min(ceiling, Math.max(floor, 1.35 * high, 2 * avg));
  }

  function recGameCap(player) {
    let cap = 200;
    try { cap = volumeCap(player, "rec_yds"); } catch (err) { cap = 200; }
    if (player && (player._userYards != null || (player._userYardPins && (player._userYardPins.cyd != null || player._userYardPins.ryd != null || player._userYardPins.pyd != null)))) {
      const pinned = player._userYards != null ? +player._userYards : Math.max(+player._userYardPins.pyd || 0, +player._userYardPins.ryd || 0, +player._userYardPins.cyd || 0);
      cap = Math.max(cap, pinned * 2.5, 80);
    }
    return cap;
  }

  function carryGameCap(player) {
    try { return volumeCap(player, "rush_att"); } catch (err) { return 35; }
  }

  function simulateMatchup(spec, n, seed) {
    const started = typeof performance !== "undefined" ? performance.now() : Date.now();
    const trials = Math.max(1, n | 0);
    const rng = mulberry32(seed == null ? 1 : seed | 0);
    const env = environment(spec);
    const away = prepareSide(spec.away || {}, spec.home || {}, spec, env, false);
    const home = prepareSide(spec.home || {}, spec.away || {}, spec, env, true);
    const scenario = spec.scenario || null;
    applyUserScenario(scenario, away, home, env, spec);
    if (scenario) { syncQbToReceivers(away); syncQbToReceivers(home); }
    const sides = [away, home];
    const score = [new Float64Array(trials), new Float64Array(trials)];
    const teamPass = [new Float64Array(trials), new Float64Array(trials)];
    const teamRush = [new Float64Array(trials), new Float64Array(trials)];
    sides.forEach(function (side) {
      side.players.forEach(function (player) {
        player.box = {
          att: new Float64Array(trials), comp: new Float64Array(trials), pyd: new Float64Array(trials),
          ptd: new Float64Array(trials), int: new Float64Array(trials), car: new Float64Array(trials),
          ryd: new Float64Array(trials), rtd: new Float64Array(trials), tgt: new Float64Array(trials),
          rec: new Float64Array(trials), cyd: new Float64Array(trials), ctd: new Float64Array(trials),
        };
      });
    });
    for (let t = 0; t < trials; t++) {
      const points = [0, 0];
      for (let drive = 0; drive < 22; drive++) {
        const offI = drive % 2;
        const off = sides[offI];
        const margin = points[offI] - points[1 - offI];
        let script = clamp(-margin, -14, 14) * 0.006;
        if (drive >= 11) script += clamp(-margin, -14, 14) * 0.005;
        script = clamp(script, -0.10, 0.12);
        const envNow = (drive >= 11 && env.h2) ? env.h2 : (env.h1 || env);
        let rate = off.pass_rate + script;
        if (envNow && env && envNow.run_nudge != null && env.run_nudge != null) {
          rate -= (+envNow.run_nudge - +env.run_nudge);
        }
        if (drive >= 16 && margin > 8) rate -= 0.04;
        rate = clamp(rate, 0.42, 0.72);
        const plays = Math.max(4, negbin(rng, off.plays));
        const wetExtra = 0.006 * ((+env.fumble_mult || 1) - 1);
        let lost = false;
        for (let play = 0; play < plays; play++) {
          if (rng() < rate) {
            const qb = off.qb;
            const catchers = off.catchers;
            if (!qb || !catchers.length) continue;
            if (rng() < off.sack) continue;
            qb.box.att[t] += 1;
            if (rng() < (+off.throwaway || 0)) continue;
            let catchPool = catchers;
            if (drive >= 11 && margin < 0 && catchers.length) {
              const boost = 1 + clamp(-margin, 0, 14) / 14 * 0.20;
              if (boost > 1.01) catchPool = catchers.map(function (c) {
                if (c.pos !== "RB") return c;
                const row = Object.assign({}, c);
                row._weight = (+c._weight || 0) * boost;
                return row;
              });
            }
            const targetRow = pick(rng, catchPool, "_weight");
            const target = catchers.find(function (c) { return c.name === targetRow.name && c.pos === targetRow.pos; }) || targetRow;
            target.box.tgt[t] += 1;
            const completeP = clamp(qb._comp * (0.82 + 0.18 * target._open), 0.52, 0.71);
            if (rng() < completeP) {
              qb.box.comp[t] += 1;
              target.box.rec[t] += 1;
              const rel = clamp((target._ypr || 11) / 11, target.pos === "RB" ? 0.25 : 0.88, 1.18);
              const ypaScale = (envNow && env && envNow.pass_boost && env.pass_boost) ? (+envNow.pass_boost / +env.pass_boost) : 1;
              let yards = lognorm(rng, Math.max(4, qb._ypa_abs * ypaScale / Math.max(qb._comp, 0.55) * rel * 1.07));
            yards = Math.min(yards, Math.max(0, recGameCap(target) - target.box.cyd[t]));
              qb.box.pyd[t] += yards;
              target.box.cyd[t] += yards;
              teamPass[offI][t] += yards;
              if (wetExtra > 0 && rng() < wetExtra) { lost = true; break; }
            } else if (rng() < clamp(qb._int / Math.max(0.25, 1 - qb._comp), 0.02, 0.12)) {
              qb.box.int[t] += 1;
            }
          } else {
            const rushers = (off.rushers || []).filter(function (player) { return player.pos === "RB"; });
            if (!rushers.length) continue;
            const rusher = pick(rng, rushers, "_carry");
            if (rusher.box.car[t] >= carryGameCap(rusher)) continue;
            rusher.box.car[t] += 1;
            const yards = lognorm(rng, Math.max(2.5, rusher._ypc));
            rusher.box.ryd[t] += yards;
            teamRush[offI][t] += yards;
            if (wetExtra > 0 && rng() < wetExtra) { lost = true; break; }
          }
        }
        if (lost) continue;
        if (rng() < off.p_td) {
          points[offI] += 7;
          if (rng() < rate && off.qb && off.catchers.length) {
            off.qb.box.ptd[t] += 1;
            pick(rng, off.catchers, "_weight").box.ctd[t] += 1;
          } else if ((off.rushers || []).some(function (player) { return player.pos === "RB"; })) {
            pick(rng, off.rushers.filter(function (player) { return player.pos === "RB"; }), "_carry").box.rtd[t] += 1;
          }
        } else if (rng() < off.p_fg) points[offI] += 3;
      }
      score[0][t] = points[0];
      score[1][t] = points[1];
    }
    addGadgetCarries(away.players, rng, trials);
    addGadgetCarries(home.players, rng, trials);
    shrinkTouchdowns(away.players, rng);
    shrinkTouchdowns(home.players, rng);
    const hs = spec.homeSpread != null ? +spec.homeSpread : (spec.home_spread != null ? +spec.home_spread : null);
    const gameTotal = spec.total != null ? +spec.total : null;
    const awayScore = scenario ? finiteNum(scenario.awayScore) : null;
    const homeScore = scenario ? finiteNum(scenario.homeScore) : null;
    let awayFav = hs;
    let homeFav = hs == null ? null : -hs;
    if (awayScore != null && homeScore != null) {
      awayFav = awayScore - homeScore;
      homeFav = homeScore - awayScore;
    }
    redrawMarkets(away, rng, trials, teamPass[0], score[0], score[1], awayFav, gameTotal, spec.snapVolume !== false);
    redrawMarkets(home, rng, trials, teamPass[1], score[1], score[0], homeFav, gameTotal, spec.snapVolume !== false);
    let weights = null;
    let ess = trials;
    if (awayScore != null || homeScore != null) {
      weights = new Float64Array(trials);
      let wSum = 0, wSq = 0;
      const sig = 6;
      for (let i = 0; i < trials; i++) {
        const da = awayScore == null ? 0 : (score[0][i] - awayScore);
        const dh = homeScore == null ? 0 : (score[1][i] - homeScore);
        const w = Math.exp(-(da * da + dh * dh) / (2 * sig * sig));
        weights[i] = w;
        wSum += w;
        wSq += w * w;
      }
      ess = wSq > 0 ? (wSum * wSum) / wSq : trials;
    }
    pinUserYardMeans([away, home], trials, weights, teamPass);
    function pack(side, sideScore, pass, rush) {
      return {
        score: meanW(sideScore, weights),
        passYds: meanW(pass, weights),
        rushYds: side.players.reduce(function (sum, player) { return sum + meanW(player.box.ryd, weights); }, 0),
        players: side.players.map(function (player) {
          const anytime = new Float64Array(trials);
          for (let i = 0; i < trials; i++) anytime[i] = player.box.rtd[i] + player.box.ctd[i] >= 1 ? 1 : 0;
          return {
            name: player.name,
            pos: player.pos,
            depth: player.depth,
            espn_id: player.espn_id || "",
            comp: meanW(player.box.comp, weights),
            att: meanW(player.box.att, weights),
            passYds: meanW(player.box.pyd, weights),
            passTd: meanW(player.box.ptd, weights),
            int: meanW(player.box.int, weights),
            carries: meanW(player.box.car, weights),
            rushYds: meanW(player.box.ryd, weights),
            rushTd: meanW(player.box.rtd, weights),
            targets: meanW(player.box.tgt, weights),
            rec: meanW(player.box.rec, weights),
            recYds: meanW(player.box.cyd, weights),
            recTd: meanW(player.box.ctd, weights),
            anytime: meanW(anytime, weights),
            q: {
              pass_yds: curveW(player.box.pyd, weights),
              pass_td: curveW(player.box.ptd, weights),
              completions: curveW(player.box.comp, weights),
              pass_att: curveW(player.box.att, weights),
              interceptions: curveW(player.box.int, weights),
              rush_yds: curveW(player.box.ryd, weights),
              rush_td: curveW(player.box.rtd, weights),
              rush_att: curveW(player.box.car, weights),
              rec_yds: curveW(player.box.cyd, weights),
              rec_td: curveW(player.box.ctd, weights),
              receptions: curveW(player.box.rec, weights),
              rush_rec_yds: curveW(Array.from(player.box.ryd).map(function (value, index) { return value + player.box.cyd[index]; }), weights),
              anytime_td: curveW(anytime, weights),
            },
            splits: player.splits,
            role: player.role || null,
            slot_rate: player.slot_rate == null ? null : +player.slot_rate,
            adot: player.adot == null ? null : +player.adot,
            usage_flag: player.usage_flag || null,
            usage_reason: player.usage_reason || null,
            usage_cap: player.usage_cap || null,
            role_carries: player.role_carries == null ? null : +player.role_carries,
            role_targets: player.role_targets == null ? null : +player.role_targets,
            role_n: player.role_n || 0,
          };
        }),
      };
    }
    let wins = 0;
    for (let i = 0; i < trials; i++) if (score[1][i] > score[0][i]) wins += 1;
    const elapsed = (typeof performance !== "undefined" ? performance.now() : Date.now()) - started;
    let homeWins = 0;
    if (weights) {
      let wSum = 0;
      for (let i = 0; i < trials; i++) {
        wSum += weights[i];
        if (score[1][i] > score[0][i]) homeWins += weights[i];
      }
      wins = wSum ? homeWins : wins;
      if (wSum) homeWins = homeWins / wSum;
      else homeWins = wins / trials;
    } else homeWins = wins / trials;
    const rushAvg = ((away.weather_rush_add || 0) + (home.weather_rush_add || 0)) / 2;
    env.weather_adj = formatWeatherAdj(env, rushAvg);
    const packed = {
      n: trials,
      ms: Math.round(elapsed),
      away: pack(away, score[0], teamPass[0], teamRush[0]),
      home: pack(home, score[1], teamPass[1], teamRush[1]),
      homeWin: homeWins,
      total: meanW(Array.from(score[0]).map(function (value, index) { return value + score[1][index]; }), weights),
      ess: Math.round(ess),
      scenario: scenario || null,
      weather_adj: env.weather_adj,
    };
    if (spec.parlayMarkets && spec.parlayMarkets.length) {
      packed.parlay = buildParlayBoard(sides, trials, weights, spec.parlayMarkets);
    }
    return packed;
  }

  const BOX_STAT = {
    pass_yds: "pyd", pass_td: "ptd", completions: "comp", pass_att: "att",
    rush_yds: "ryd", rush_att: "car", rush_td: "rtd",
    receptions: "rec", rec_yds: "cyd", rec_td: "ctd",
    anytime_td: "atd", rush_rec_yds: "rr"
  };

  function parlayPlayerKey(name) {
    return String(name || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9 ]+/g, " ").replace(/\b(jr|sr|ii|iii|iv|v)\b/g, "").replace(/\s+/g, " ").trim();
  }

  function findBoxedPlayer(sides, market) {
    const want = parlayPlayerKey(market.name);
    const team = (market.team || "").toUpperCase();
    let loose = null;
    for (let s = 0; s < sides.length; s++) {
      const roster = sides[s].players || [];
      for (let i = 0; i < roster.length; i++) {
        const row = roster[i];
        if (parlayPlayerKey(row.name) !== want) continue;
        if (team && row.team && row.team !== team) continue;
        return row;
      }
      if (!loose) {
        for (let i = 0; i < roster.length; i++) {
          if (parlayPlayerKey(roster[i].name) === want) { loose = roster[i]; break; }
        }
      }
    }
    return loose;
  }

  function drawValue(player, stat, i) {
    const box = player && player.box;
    if (!box) return 0;
    if (stat === "anytime_td") return (box.rtd[i] || 0) + (box.ctd[i] || 0);
    if (stat === "rush_rec_yds") return (box.ryd[i] || 0) + (box.cyd[i] || 0);
    const key = BOX_STAT[stat];
    if (!key || !box[key]) return 0;
    return box[key][i] || 0;
  }

  function parlayDecimal(odds) {
    if (odds == null || !isFinite(odds) || odds === 0) return null;
    return odds > 0 ? 1 + odds / 100 : 1 + 100 / Math.abs(odds);
  }

  function parlayAmerican(decimal) {
    if (decimal == null || decimal <= 1) return null;
    if (Math.abs(decimal - 2) < 1e-9) return 100;
    if (decimal > 2) {
      const price = Math.round((decimal - 1) * 100);
      return price < 100 ? 100 : price;
    }
    const price = Math.round(-100 / (decimal - 1));
    return price > -100 ? -100 : price;
  }

  function parlayEv(win, odds, push) {
    if (odds == null || win == null) return null;
    const decimal = parlayDecimal(odds);
    if (!decimal) return null;
    const loss = Math.max(0, 1 - win - (push || 0));
    return win * (decimal - 1) - loss;
  }

  function rateFromHits(hits, weights, n, want) {
    let win = 0, wsum = 0, push = 0;
    for (let i = 0; i < n; i++) {
      const w = weights ? weights[i] : 1;
      wsum += w;
      if (hits[i] === 1) win += w;
      else if (hits[i] === 0) push += w;
    }
    if (!wsum) return { hit: 0, push: 0 };
    return { hit: win / wsum, push: push / wsum };
  }

  function scoreLegHits(player, market, n) {
    const hits = new Int8Array(n);
    if (!player || !player.box) return hits;
    const line = +market.line;
    const under = market.side === "under";
    for (let i = 0; i < n; i++) {
      const value = drawValue(player, market.stat, i);
      if (value === line) hits[i] = 0;
      else if (under) hits[i] = value < line ? 1 : -1;
      else hits[i] = value > line ? 1 : -1;
    }
    return hits;
  }

  function legsContradict(a, b) {
    if (parlayPlayerKey(a.name) !== parlayPlayerKey(b.name)) return false;
    if (a.stat !== b.stat) return false;
    if (a.side === b.side) return false;
    const overLine = a.side === "over" ? +a.line : +b.line;
    const underLine = a.side === "under" ? +a.line : +b.line;
    return overLine >= underLine;
  }

  function jointParlayRate(legs, weights, n) {
    if (!legs || !legs.length) return 0;
    const trials = n || (legs[0].hits && legs[0].hits.length) || 0;
    let win = 0, wsum = 0;
    for (let i = 0; i < trials; i++) {
      const w = weights ? weights[i] : 1;
      wsum += w;
      let ok = true;
      for (let j = 0; j < legs.length; j++) {
        if (!legs[j].hits || legs[j].hits[i] !== 1) { ok = false; break; }
      }
      if (ok) win += w;
    }
    return wsum ? win / wsum : 0;
  }

  function combinedParlayPrice(legs) {
    let decimal = 1;
    for (let i = 0; i < legs.length; i++) {
      const d = parlayDecimal(legs[i].sgpPrice != null ? legs[i].sgpPrice : null);
      // per-leg SGP is rare; use posted price
      const use = parlayDecimal(legs[i].price);
      if (!use) return { price: null, estimate: true, decimal: null, source: "none" };
      decimal *= use;
    }
    return { price: parlayAmerican(decimal), estimate: true, decimal: decimal, source: "estimate" };
  }

  function comboIllegal(legs) {
    let longshots = 0;
    for (let i = 0; i < legs.length; i++) {
      if (legs[i].smallStake) longshots += 1;
      for (let j = i + 1; j < legs.length; j++) {
        if (legsContradict(legs[i], legs[j])) return true;
      }
    }
    return longshots > 1;
  }

  function combinations(arr, k) {
    const out = [];
    const n = arr.length;
    const idx = [];
    for (let i = 0; i < k; i++) idx.push(i);
    function take() { out.push(idx.map(function (i) { return arr[i]; })); }
    if (k <= 0 || k > n) return out;
    while (true) {
      take();
      let i = k - 1;
      while (i >= 0 && idx[i] === n - k + i) i -= 1;
      if (i < 0) break;
      idx[i] += 1;
      for (let j = i + 1; j < k; j++) idx[j] = idx[j - 1] + 1;
    }
    return out;
  }

  function autoParlays(legs, weights, n) {
    const pool = (legs || []).filter(function (leg) {
      return leg.price != null && leg.side !== "under" && !leg.smallStake && leg.hit >= 0.08 && leg.hit <= 0.92 && leg.hits;
    });
    pool.sort(function (a, b) {
      const evA = a.ev == null ? -9 : a.ev;
      const evB = b.ev == null ? -9 : b.ev;
      return evB - evA || b.hit - a.hit;
    });
    const counts = {};
    const picks = [];
    for (let i = 0; i < pool.length && picks.length < 12; i++) {
      const key = parlayPlayerKey(pool[i].name);
      counts[key] = (counts[key] || 0) + 1;
      if (counts[key] <= 2) picks.push(pool[i]);
    }
    const autos = { 2: [], 3: [], 4: [] };
    [2, 3, 4].forEach(function (k) {
      if (picks.length < k) return;
      const ranked = [];
      combinations(picks, k).forEach(function (combo) {
        if (comboIllegal(combo)) return;
        const hit = jointParlayRate(combo, weights, n);
        if (hit <= 0) return;
        const booked = combinedParlayPrice(combo);
        if (booked.price == null) return;
        const ev = parlayEv(hit, booked.price, 0);
        ranked.push({
          ids: combo.map(function (leg) { return leg.id; }),
          labels: combo.map(function (leg) { return parlayLabel(leg); }),
          names: combo.map(function (leg) { return leg.name; }),
          hit: hit,
          fair: parlayAmerican(hit > 0 ? 1 / hit : null),
          price: booked.price,
          priceSource: booked.source,
          ev: ev,
          smallStake: combo.some(function (leg) { return leg.smallStake; })
        });
      });
      ranked.sort(function (a, b) { return (b.ev || -9) - (a.ev || -9) || b.hit - a.hit; });
      autos[k] = ranked.slice(0, 3);
    });
    return autos;
  }

  function parlayLabel(leg) {
    const market = STAT_MARKET[leg.stat] || leg.stat;
    if (leg.stat === "anytime_td") return leg.name + " anytime TD";
    if (leg.alt) return leg.name + " " + Math.round(+leg.line + 0.5) + "+ " + market;
    const side = leg.side === "under" ? "U" : "O";
    return leg.name + " " + side + leg.line + " " + market;
  }

  const STAT_MARKET = {
    pass_yds: "pass yds", pass_td: "pass TDs", completions: "completions", pass_att: "pass att",
    rush_yds: "rush yds", rush_att: "carries", rush_td: "rush TDs",
    receptions: "rec", rec_yds: "rec yds", rec_td: "rec TDs",
    anytime_td: "anytime TD", rush_rec_yds: "rush+rec yds"
  };

  function buildParlayBoard(sides, trials, weights, markets) {
    const legs = [];
    (markets || []).forEach(function (market) {
      const player = findBoxedPlayer(sides, market);
      const hits = scoreLegHits(player, market, trials);
      const rates = rateFromHits(hits, weights, trials);
      const ev = market.price != null ? parlayEv(rates.hit, market.price, rates.push) : null;
      const fair = parlayAmerican(rates.hit > 0 ? (1 - rates.push) / rates.hit : null);
      const smallStake = market.stat === "anytime_td" && market.price != null && market.price >= 150;
      legs.push({
        id: market.id,
        name: market.name,
        team: market.team || (player && player.team) || "",
        pos: market.pos || (player && player.pos) || "",
        stat: market.stat,
        market: STAT_MARKET[market.stat] || market.stat,
        line: market.line,
        side: market.side,
        book: market.book || null,
        price: market.price != null ? market.price : null,
        alt: !!market.alt,
        smallStake: smallStake,
        hit: rates.hit,
        push: rates.push,
        modelHit: null,
        fair: fair,
        ev: ev,
        hits: hits,
        missing: !player
      });
    });
    return {
      n: trials,
      weights: weights || null,
      legs: legs,
      autos: autoParlays(legs, weights, trials)
    };
  }

  function attachModelHits(scenarioBoard, modelBoard) {
    if (!scenarioBoard || !modelBoard) return scenarioBoard;
    const map = {};
    (modelBoard.legs || []).forEach(function (leg) { map[leg.id] = leg.hit; });
    (scenarioBoard.legs || []).forEach(function (leg) {
      if (map[leg.id] != null) leg.modelHit = map[leg.id];
    });
    return scenarioBoard;
  }

  function rebuildAutos(board) {
    if (!board) return board;
    board.autos = autoParlays(board.legs || [], board.weights, board.n);
    return board;
  }

  return { V88: V88, v88Td: v88Td, simulateMatchup: simulateMatchup, validateSim: validateSim, inspectMatchup: inspectMatchup, mulberry32: mulberry32, successFactor: successFactor, successYardsMonotonic: successYardsMonotonic, injuryImpact: injuryImpact, unitImpact: unitImpact, buildParlayBoard: buildParlayBoard, jointParlayRate: jointParlayRate, legsContradict: legsContradict, autoParlays: autoParlays, attachModelHits: attachModelHits, rebuildAutos: rebuildAutos, parlayLabel: parlayLabel, parlayAmerican: parlayAmerican, parlayEv: parlayEv };
});
