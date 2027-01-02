/* Lean in-browser bankroll & drawdown simulator (Kelly / flat / $5 challenge). */
(function (global) {
  "use strict";

  function decimalFromAmerican(odds) {
    const a = Number(odds);
    if (!isFinite(a) || a === 0) return 1.91;
    return a > 0 ? 1 + a / 100 : 1 + 100 / Math.abs(a);
  }
  function americanFromDecimal(d) {
    if (!isFinite(d) || d <= 1) return -110;
    return d >= 2 ? Math.round((d - 1) * 100) : Math.round(-100 / (d - 1));
  }
  function edge(p, decimal) {
    return p * (decimal - 1) - (1 - p);
  }
  function fullKelly(p, decimal) {
    const b = decimal - 1;
    if (b <= 0) return 0;
    return Math.max(0, (p * b - (1 - p)) / b);
  }
  function quantile(sorted, q) {
    if (!sorted.length) return 0;
    const i = Math.min(sorted.length - 1, Math.max(0, Math.floor(q * (sorted.length - 1))));
    return sorted[i];
  }
  function mulberry32(seed) {
    let t = seed >>> 0;
    return function () {
      t += 0x6D2B79F5;
      let r = Math.imul(t ^ t >>> 15, 1 | t);
      r ^= r + Math.imul(r ^ r >>> 7, 61 | r);
      return ((r ^ r >>> 14) >>> 0) / 4294967296;
    };
  }

  function runSim(opt) {
    const start = Math.max(0.01, +opt.start || 100);
    const p = Math.min(0.95, Math.max(0.05, +opt.winP || 0.54));
    const decimal = decimalFromAmerican(opt.odds);
    const ev = edge(p, decimal);
    const kelly = fullKelly(p, decimal);
    const mult = Math.max(0, +opt.kellyMult || 0);
    const cap = Math.max(0, (+opt.capPct || 0) / 100);
    const bets = Math.max(1, Math.min(5000, +opt.bets || 1000));
    const paths = Math.max(50, Math.min(2000, +opt.paths || 300));
    const flatPct = Math.max(0, (+opt.flatPct || 0) / 100);
    const allIn = !!opt.allIn;
    const staking = opt.staking || "kelly";
    const ruinFloor = opt.ruinFloor != null ? +opt.ruinFloor : Math.min(5, start * 0.05);
    const seed = (opt.seed == null ? (Date.now() & 0xfffffff) : +opt.seed) >>> 0;
    const rand = mulberry32(seed);

    function stakeOf(br) {
      if (br <= ruinFloor) return 0;
      if (allIn || staking === "allin") return br;
      if (staking === "flat") {
        let amt = opt.flatOfCurrent ? flatPct * br : flatPct * start;
        if (cap > 0) amt = Math.min(amt, cap * br);
        return Math.min(br, Math.max(0, amt));
      }
      let frac = kelly * mult;
      if (cap > 0) frac = Math.min(frac, cap);
      return Math.min(br, Math.max(0, frac * br));
    }

    const steps = 40;
    const markEvery = Math.max(1, Math.round(bets / steps));
    const marks = [0];
    for (let t = markEvery; t < bets; t += markEvery) marks.push(t);
    if (marks[marks.length - 1] !== bets) marks.push(bets);
    const nMarks = marks.length;
    const atMark = [];
    for (let i = 0; i <= bets; i++) atMark[i] = -1;
    marks.forEach((t, i) => { atMark[t] = i; });

    const band = marks.map(() => []);
    const endings = [];
    const drawdowns = [];
    let ruin = 0;
    let profit = 0;
    const samples = [];
    const sampleN = 12;

    for (let s = 0; s < paths; s++) {
      let br = start;
      let peak = start;
      let maxDd = 0;
      let busted = false;
      const path = sampleN && s < sampleN ? new Array(nMarks) : null;
      if (path) path[0] = br;
      for (let t = 1; t <= bets; t++) {
        if (!busted) {
          const st = stakeOf(br);
          if (st > 0 && br > ruinFloor) {
            if (rand() < p) br += st * (decimal - 1);
            else br -= st;
            if (br < 0) br = 0;
          }
          if (br > peak) peak = br;
          const dd = peak > 0 ? (peak - br) / peak : 0;
          if (dd > maxDd) maxDd = dd;
          if (br <= ruinFloor) {
            br = Math.max(0, br);
            busted = true;
          }
        }
        const mi = atMark[t];
        if (mi >= 0) {
          band[mi].push(br);
          if (path) path[mi] = br;
        }
      }
      endings.push(br);
      drawdowns.push(maxDd);
      if (busted || br <= ruinFloor) ruin += 1;
      if (br > start) profit += 1;
      if (path) samples.push(path);
    }

    function pctBand(q) {
      return band.map((col) => {
        const copy = col.slice().sort((a, b) => a - b);
        return quantile(copy, q);
      });
    }
    endings.sort((a, b) => a - b);
    drawdowns.sort((a, b) => a - b);
    const medEnd = quantile(endings, 0.5);
    const logG = medEnd > 0 && start > 0 ? Math.log(medEnd / start) / bets : 0;
    const doubling = logG > 0 ? Math.log(2) / logG : null;
    const effective = allIn || staking === "allin" ? 1 : (staking === "flat" ? Math.min(flatPct, cap || flatPct) : Math.min(kelly * mult, cap || kelly * mult));

    return {
      start, p, decimal, odds: +opt.odds, ev, kelly, effective, bets, paths, seed, ruinFloor,
      median: medEnd,
      p10: quantile(endings, 0.1),
      p90: quantile(endings, 0.9),
      ddMed: quantile(drawdowns, 0.5),
      ddP95: quantile(drawdowns, 0.95),
      ruin: ruin / paths,
      profit: profit / paths,
      logG, doubling,
      marks,
      fan: { p10: pctBand(0.1), p25: pctBand(0.25), med: pctBand(0.5), p75: pctBand(0.75), p90: pctBand(0.9) },
      samples
    };
  }

  function fmtU(n, money) {
    if (n == null || !isFinite(n)) return "—";
    const sign = n < 0 ? "-" : "";
    const abs = Math.abs(n);
    const body = abs >= 100 ? abs.toFixed(0) : abs >= 10 ? abs.toFixed(1) : abs.toFixed(2);
    return money ? sign + "$" + body : sign + body + "u";
  }
  function fmtPct(n, digits) {
    if (n == null || !isFinite(n)) return "—";
    return (n >= 0 ? "" : "−") + (Math.abs(n) * 100).toFixed(digits == null ? 1 : digits) + "%";
  }
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function drawFan(svg, result, money) {
    const w = 640, h = 260, pad = { l: 44, r: 12, t: 12, b: 28 };
    const iw = w - pad.l - pad.r, ih = h - pad.t - pad.b;
    const marks = result.marks;
    const series = [result.fan.p10, result.fan.p90, result.fan.p25, result.fan.p75, result.fan.med];
    let ymin = 0, ymax = result.start;
    series.forEach((arr) => arr.forEach((v) => { if (v < ymin) ymin = v; if (v > ymax) ymax = v; }));
    result.samples.forEach((arr) => arr.forEach((v) => { if (v > ymax) ymax = v; }));
    if (ymax <= ymin) ymax = ymin + 1;
    ymax *= 1.04;
    const x = (t) => pad.l + (t / result.bets) * iw;
    const y = (v) => pad.t + (1 - (v - ymin) / (ymax - ymin)) * ih;
    function area(lo, hi) {
      let d = "M" + x(marks[0]) + "," + y(lo[0]);
      for (let i = 1; i < marks.length; i++) d += "L" + x(marks[i]) + "," + y(hi[i]);
      for (let i = marks.length - 1; i >= 0; i--) d += "L" + x(marks[i]) + "," + y(lo[i]);
      return d + "Z";
    }
    function line(arr) {
      return arr.map((v, i) => (i ? "L" : "M") + x(marks[i]) + "," + y(v)).join("");
    }
    const ticks = [0, 0.25, 0.5, 0.75, 1].map((q) => Math.round(q * result.bets));
    let grid = "";
    ticks.forEach((t) => {
      grid += '<line x1="' + x(t) + '" y1="' + pad.t + '" x2="' + x(t) + '" y2="' + (pad.t + ih) + '" stroke="rgba(255,255,255,0.08)"/>';
      grid += '<text x="' + x(t) + '" y="' + (h - 8) + '" text-anchor="middle" fill="#94A3B8" font-size="11">' + t + "</text>";
    });
    [ymin, (ymin + ymax) / 2, ymax].forEach((v) => {
      grid += '<text x="' + (pad.l - 6) + '" y="' + (y(v) + 4) + '" text-anchor="end" fill="#94A3B8" font-size="11">' + fmtU(v, money).replace("u", "") + "</text>";
    });
    let paths = "";
    result.samples.forEach((arr) => {
      paths += '<path d="' + line(arr) + '" fill="none" stroke="rgba(125,211,252,0.28)" stroke-width="1"/>';
    });
    svg.setAttribute("viewBox", "0 0 " + w + " " + h);
    svg.innerHTML = grid
      + '<path d="' + area(result.fan.p10, result.fan.p90) + '" fill="rgba(56,189,248,0.12)"/>'
      + '<path d="' + area(result.fan.p25, result.fan.p75) + '" fill="rgba(56,189,248,0.22)"/>'
      + paths
      + '<path d="' + line(result.fan.med) + '" fill="none" stroke="#7DD3FC" stroke-width="2.2"/>';
  }

  function defaults() {
    return {
      start: 100,
      winPct: 54,
      odds: -110,
      staking: "kelly",
      kellyMult: 0.25,
      capPct: 5,
      flatPct: 1,
      bets: 1000,
      paths: 300,
      allIn: false,
      money: false,
      preset: "default",
      note: ""
    };
  }

  function applyRecord(cfg, rec) {
    if (!rec) return cfg;
    cfg.winPct = Math.round(rec.winRate * 1000) / 10;
    cfg.odds = rec.odds;
    cfg.staking = "flat";
    cfg.kellyMult = 0.25;
    cfg.allIn = false;
    cfg.money = false;
    cfg.start = 100;
    const unit = rec.avgStake != null ? rec.avgStake : 0.03;
    cfg.start = 100;
    if (rec.source === "nick_bets") {
      cfg.money = true;
      cfg.flatPct = Math.max(0.05, Math.round((unit / cfg.start) * 10000) / 100);
    } else {
      cfg.money = false;
      cfg.flatPct = Math.max(0.01, Math.round((unit / cfg.start) * 10000) / 100);
    }
    cfg.capPct = 5;
    cfg.bets = 1000;
    cfg.paths = 300;
    cfg.preset = "record";
    cfg.note = rec.note || "";
    return cfg;
  }

  function applyFive(cfg) {
    cfg.start = 5;
    cfg.winPct = 54;
    cfg.odds = -110;
    cfg.staking = "kelly";
    cfg.kellyMult = 1;
    cfg.capPct = 100;
    cfg.allIn = true;
    cfg.money = true;
    cfg.bets = 12;
    cfg.paths = 500;
    cfg.preset = "five";
    cfg.note = "$5 Challenge: all-in compounding for 12 bets. Fun side game, not the main bankroll plan — this busts often.";
    return cfg;
  }

  function averageOdds(prices) {
    if (!prices.length) return -110;
    const d = prices.reduce((s, a) => s + decimalFromAmerican(a), 0) / prices.length;
    return americanFromDecimal(d);
  }

  function recordFromNickBets(doc) {
    const bets = (doc && doc.bets) || [];
    const settled = bets.filter((b) => b.result === "win" || b.result === "loss");
    if (!settled.length) return null;
    const wins = settled.filter((b) => b.result === "win").length;
    const prices = settled.map((b) => b.odds).filter((x) => x != null && isFinite(Number(x)));
    const stakes = settled.filter((b) => !b.bonus && b.stake != null).map((b) => Number(b.stake));
    const avgStake = stakes.length ? stakes.reduce((a, b) => a + b, 0) / stakes.length : null;
    return {
      source: "nick_bets",
      wins, losses: settled.length - wins, n: settled.length,
      winRate: wins / settled.length,
      odds: averageOdds(prices),
      avgStake: avgStake,
      // nick_bets stakes are dollars; if we have them, use $ start later — still map to 100u % via avg/typical
      clv: null,
      note: "Your logged slips: " + wins + "-" + (settled.length - wins) + " on " + settled.length + " settled. Average odds " + (averageOdds(prices) > 0 ? "+" : "") + averageOdds(prices) + (avgStake != null ? ", average stake $" + avgStake.toFixed(2) : "") + "."
    };
  }

  function recordFromReviews(index, weeks) {
    const rows = [];
    const clvs = [];
    (index && index.weeks || []).forEach((w) => {
      const data = weeks && weeks[w.week];
      if (!data) return;
      (data.botn || []).forEach((x) => {
        if (x.superseded) return;
        const res = String(x.result || "").toLowerCase();
        if (res !== "win" && res !== "loss") return;
        rows.push(x);
        if (x.clv && x.clv.pts != null) clvs.push(Number(x.clv.pts));
      });
    });
    if (!rows.length) return null;
    const wins = rows.filter((x) => String(x.result).toLowerCase() === "win").length;
    const prices = rows.map((x) => x.price).filter((x) => x != null && isFinite(Number(x)));
    const stakes = rows.map((x) => Number(x.stake != null ? x.stake : x.units_staked)).filter((x) => isFinite(x));
    const avgStake = stakes.length ? stakes.reduce((a, b) => a + b, 0) / stakes.length : 0.03;
    const clv = clvs.length ? clvs.reduce((a, b) => a + b, 0) / clvs.length : null;
    const odds = averageOdds(prices);
    const weeksUsed = Array.from(new Set(rows.map((x) => x.week).filter(Boolean)));
    return {
      source: "botn",
      wins, losses: rows.length - wins, n: rows.length,
      winRate: wins / rows.length,
      odds, avgStake, clv,
      note: "Published Bets of the Night, weeks 10–12: " + wins + "-" + (rows.length - wins) + " (n=" + rows.length + ", small sample). Avg odds " + (odds > 0 ? "+" : "") + odds + ", avg stake " + (Math.round(avgStake * 1000) / 1000) + "u" + (clv == null ? "" : ", CLV " + (clv > 0 ? "+" : "") + clv.toFixed(1) + " pts") + ". A short card is a noisy win rate — don't size up on it."
    };
  }

  async function loadRecord(state) {
    if (state.bankrollRecord && state.bankrollRecord.ready) return state.bankrollRecord;
    const rec = { ready: true, value: null };
    try {
      const betsRes = await fetch("data/nick_bets.json", { cache: "no-store" });
      if (betsRes.ok) rec.value = recordFromNickBets(await betsRes.json());
    } catch (e) { /* no slips file yet */ }
    if (!rec.value) {
      try {
        const idx = state.reviewIndex || await fetch("data/reviews.json", { cache: "no-store" }).then((r) => r.ok ? r.json() : null);
        const weeks = state.reviews || {};
        if (idx && idx.weeks) {
          await Promise.all(idx.weeks.map(async (w) => {
            if (weeks[w.week]) return;
            try {
              const js = await fetch("data/" + w.file, { cache: "no-store" }).then((r) => r.ok ? r.json() : null);
              if (js) weeks[w.week] = js;
            } catch (e) { /* skip */ }
          }));
          state.reviews = weeks;
          rec.value = recordFromReviews(idx, weeks);
        }
      } catch (e) { /* leave empty */ }
    }
    state.bankrollRecord = rec;
    return rec;
  }

  function field(label, input) {
    const wrap = el("label", "br-field");
    wrap.append(el("span", "meta", label), input);
    return wrap;
  }
  function numInput(cfg, key, step, min, max) {
    const i = document.createElement("input");
    i.type = "number";
    i.step = String(step);
    if (min != null) i.min = String(min);
    if (max != null) i.max = String(max);
    i.value = cfg[key];
    i.oninput = () => { cfg[key] = i.value === "" ? cfg[key] : Number(i.value); cfg.preset = "custom"; };
    return i;
  }

  function render(app, state) {
    if (!state.bankroll) state.bankroll = defaults();
    const cfg = state.bankroll;
    const card = el("article", "slip br-sim");
    const title = el("strong", "", "Bankroll sim");
    const lead = el("p", "meta", "Monte Carlo paths for Kelly and flat staking. This does not place bets. You place every bet yourself.");
    card.append(title, lead);

    const presets = el("div", "br-presets");
    function presetBtn(id, label) {
      const b = el("button", "chip" + (cfg.preset === id ? " on" : ""), label);
      b.type = "button";
      return b;
    }
    const pDefault = presetBtn("default", "Quarter Kelly");
    const pRecord = presetBtn("record", "Use my record");
    const pFive = presetBtn("five", "$5 Challenge");
    pDefault.onclick = () => { state.bankroll = defaults(); render(app, state); };
    pFive.onclick = () => { applyFive(state.bankroll = defaults()); render(app, state); };
    pRecord.onclick = async () => {
      pRecord.textContent = "Loading record…";
      const rec = await loadRecord(state);
      state.bankroll = defaults();
      if (rec && rec.value) applyRecord(state.bankroll, rec.value);
      else state.bankroll.note = "No logged slips or published Bets of the Night were found yet.";
      // Re-render the tab only
      app.innerHTML = "";
      render(app, state);
    };
    presets.append(pDefault, pRecord, pFive);
    card.append(presets);
    if (cfg.note) card.append(el("p", "meta", cfg.note));

    const form = el("div", "br-form");
    const start = numInput(cfg, "start", cfg.money ? 1 : 1, 1, 100000);
    const win = numInput(cfg, "winPct", 0.1, 30, 75);
    const odds = numInput(cfg, "odds", 1, -1000, 5000);
    const mult = numInput(cfg, "kellyMult", 0.05, 0, 2);
    const cap = numInput(cfg, "capPct", 0.25, 0, 100);
    const flat = numInput(cfg, "flatPct", 0.05, 0, 100);
    const bets = numInput(cfg, "bets", 1, 1, 5000);
    const paths = numInput(cfg, "paths", 50, 50, 2000);
    const stakeSel = document.createElement("select");
    [["kelly", "Fractional Kelly"], ["flat", "Flat unit %"], ["allin", "All-in"]].forEach(([v, l]) => {
      const o = document.createElement("option"); o.value = v; o.textContent = l; if (cfg.staking === v || (cfg.allIn && v === "allin")) o.selected = true; stakeSel.append(o);
    });
    stakeSel.onchange = () => { cfg.staking = stakeSel.value; cfg.allIn = stakeSel.value === "allin"; cfg.preset = "custom"; };
    const oddsBar = el("div", "pills-inline");
    [-150, -110, 120, 165].forEach((v) => {
      const b = el("button", "chip", v > 0 ? "+" + v : String(v));
      b.type = "button";
      b.onclick = () => { cfg.odds = v; odds.value = v; cfg.preset = "custom"; };
      oddsBar.append(b);
    });
    const kellyBar = el("div", "pills-inline");
    [["Quarter", 0.25], ["Half", 0.5], ["Full", 1]].forEach(([l, v]) => {
      const b = el("button", "chip", l);
      b.type = "button";
      b.onclick = () => { cfg.kellyMult = v; mult.value = v; cfg.preset = "custom"; };
      kellyBar.append(b);
    });
    form.append(
      field(cfg.money ? "Starting bankroll ($)" : "Starting bankroll (u)", start),
      field("True win %", win),
      field("American odds", odds),
      oddsBar,
      field("Staking", stakeSel),
      field("Kelly multiplier", mult),
      kellyBar,
      field("Max bet cap %", cap),
      field("Flat unit % of start", flat),
      field("Number of bets", bets),
      field("Monte Carlo paths", paths)
    );
    const run = el("button", "br-run", "Resimulate paths");
    run.type = "button";
    card.append(form, run);

    const out = el("div", "br-out");
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "br-fan");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Bankroll fan chart");
    card.append(out, svg);
    const foot = el("p", "meta", "Kelly f* = (p·b − q) / b. Quarter Kelly keeps most of the growth with much smaller drawdowns. Results assume the win rate is known; a fake edge is the real risk.");
    card.append(foot);
    app.append(card);

    function paint(result) {
      const money = cfg.money;
      out.innerHTML = "";
      const tiles = [
        ["Edge / stake", (result.ev >= 0 ? "+" : "") + (result.ev * 100).toFixed(2) + "% EV", "Stake " + fmtPct(result.effective) + " · full Kelly " + fmtPct(result.kelly)],
        ["Median ending", fmtU(result.median, money) + " (" + (result.median / result.start).toFixed(2) + "x)", "P10–P90 " + fmtU(result.p10, money) + " – " + fmtU(result.p90, money)],
        ["Max drawdown", "Median " + fmtPct(-result.ddMed), "P95 tail " + fmtPct(-result.ddP95)],
        ["Ruin / profit", fmtPct(result.ruin) + " ruin", fmtPct(result.profit) + " finish above start" + (result.doubling ? " · doubling ~" + Math.round(result.doubling) + " bets" : "")]
      ];
      tiles.forEach(([k, v, sub]) => {
        const t = el("div", "statcard");
        t.append(el("div", "k", k), el("div", "v", v), el("div", "meta", sub));
        out.append(t);
      });
      drawFan(svg, result, money);
    }

    function go() {
      cfg.start = Number(start.value); cfg.winPct = Number(win.value); cfg.odds = Number(odds.value);
      cfg.kellyMult = Number(mult.value); cfg.capPct = Number(cap.value); cfg.flatPct = Number(flat.value);
      cfg.bets = Number(bets.value); cfg.paths = Number(paths.value);
      const result = runSim({
        start: cfg.start,
        winP: cfg.winPct / 100,
        odds: cfg.odds,
        staking: cfg.allIn ? "allin" : cfg.staking,
        kellyMult: cfg.kellyMult,
        capPct: cfg.capPct,
        flatPct: cfg.flatPct,
        bets: cfg.bets,
        paths: cfg.paths,
        allIn: cfg.allIn,
        ruinFloor: cfg.money ? 0.05 : Math.min(5, cfg.start * 0.05)
      });
      state.bankrollLast = result;
      paint(result);
    }
    run.onclick = go;
    go();
    loadRecord(state).then((rec) => {
      if (rec && rec.value && cfg.preset === "default" && pRecord) {
        pRecord.title = rec.value.note || "Load your logged record";
      }
    });
  }

  global.KongBankroll = { runSim, render, loadRecord, defaults, applyRecord, applyFive };
})(window);
