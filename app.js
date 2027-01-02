const STATS = ["pass_yds","pass_td","completions","pass_att","interceptions","rush_yds","rush_att","rush_td","rec_yds","receptions","rec_td","rush_rec_yds","anytime_td"];
const MARKET = {
  anytime_td: "ANYTIME TD", pass_yds: "PASS YDS", pass_td: "PASS TDs", completions: "COMPLETIONS",
  pass_att: "PASS ATT", interceptions: "INTs", rush_yds: "RUSH YDS", rush_att: "RUSH ATT",
  rush_td: "RUSH TDs", rec_yds: "REC YDS", receptions: "RECEPTIONS", rec_td: "REC TDs", rush_rec_yds: "RUSH+REC YDS"
};
const TEAM_STYLE = {
  ARI: ["#97233F", "#000000"], ATL: ["#A71930", "#000000"], BAL: ["#241773", "#9E7C0C"], BUF: ["#00338D", "#C60C30"],
  CAR: ["#0085CA", "#101820"], CHI: ["#0B162A", "#C83803"], CIN: ["#FB4F14", "#000000"], CLE: ["#311D00", "#FF3C00"],
  DAL: ["#003594", "#869397"], DEN: ["#FB4F14", "#002244"], DET: ["#0076B6", "#B0B7BC"], GB: ["#203731", "#FFB612"],
  HOU: ["#03202F", "#A71930"], IND: ["#002C5F", "#A2AAAD"], JAX: ["#006778", "#D7A22A"], KC: ["#E31837", "#FFB81C"],
  LV: ["#000000", "#A5ACAF"], LAC: ["#0080C6", "#FFC20E"], LAR: ["#003594", "#FFA300"], MIA: ["#008E97", "#FC4C02"],
  MIN: ["#4F2683", "#FFC62F"], NE: ["#002244", "#C60C30"], NO: ["#D3BC8D", "#101820"], NYG: ["#0B2265", "#A71930"],
  NYJ: ["#125740", "#000000"], PHI: ["#004C54", "#A5ACAF"], PIT: ["#FFB612", "#101820"], SEA: ["#002244", "#69BE28"],
  SF: ["#AA0000", "#B3995D"], TB: ["#D50A0A", "#0A0A08"], TEN: ["#0C2340", "#4B92DB"], WSH: ["#5A1414", "#FFB612"],
  WAS: ["#5A1414", "#FFB612"]
};

function club(abbr) {
  const raw = String(abbr || "").toUpperCase();
  const key = raw === "WAS" ? "WSH" : raw;
  const pair = TEAM_STYLE[key] || ["#3B82F6", "#0F172A"];
  const file = (key === "WSH" ? "wsh" : key.toLowerCase());
  return { key, primary: pair[0], secondary: pair[1], logo: "https://a.espncdn.com/i/teamlogos/nfl/500/" + file + ".png" };
}
function marketLabel(stat) {
  return MARKET[stat] || String(stat || "").replace(/_/g, " ").toUpperCase();
}
function initials(name) {
  return String(name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map(part => part[0]).join("").toUpperCase();
}
function avatarEl(player, size) {
  const wrap = document.createElement("span");
  wrap.className = "avatar" + (size ? " " + size : "");
  wrap.style.setProperty("--ring", club(player.team).primary);
  if (!player.espn_id) {
    wrap.textContent = initials(player.name);
    return wrap;
  }
  const img = document.createElement("img");
  img.alt = "";
  img.src = "https://a.espncdn.com/combiner/i?img=/i/headshots/nfl/players/full/" + player.espn_id + ".png&w=120&h=88";
  img.onerror = () => { img.remove(); wrap.textContent = initials(player.name); };
  wrap.append(img);
  return wrap;
}
function logoEl(abbr, extra) {
  const img = document.createElement("img");
  img.className = "logo" + (extra ? " " + extra : "");
  img.alt = abbr || "";
  img.src = club(abbr).logo;
  img.onerror = () => img.remove();
  return img;
}
function toneClass(hit) {
  if (hit >= 0.65) return "tone-hot";
  if (hit >= 0.55) return "tone-mid";
  if (hit >= 0.45) return "tone-warm";
  return "tone-cold";
}
function attachEngineWeather(spec, game) {
  if (!spec || !game) return spec;
  const w = game.weather;
  if (w && typeof w === "object") {
    spec.weather = w;
    if (spec.wind_mph == null && w.wind_mph != null) spec.wind_mph = w.wind_mph;
    if (spec.wind_late_mph == null && w.wind_late_mph != null) spec.wind_late_mph = w.wind_late_mph;
    if (spec.gust_mph == null && w.gust_mph != null) spec.gust_mph = w.gust_mph;
    if (spec.gust_late_mph == null && w.gust_late_mph != null) spec.gust_late_mph = w.gust_late_mph;
    if (w.hours) spec.hours = w.hours;
  }
  return spec;
}

function weatherBadge(game) {
  const roof = String((game && game.roof) || "");
  const indoor = /indoor|dome|canopy|closed/i.test(roof);
  const label = weatherCompact((game.weather && game.weather.label) || "");
  if (indoor && !label) return "🏟️ Dome";
  if (indoor) return "🏟️ " + label;
  const w = game.weather || {};
  const icon = w.wet ? "🌧️" : ((+w.gust_mph || 0) >= 22 || (+w.wind_mph || 0) >= 15 ? "💨" : "☀️");
  const shift = game.weather_shift ? " ⚠️ changed since sim" : "";
  const gustBit = (w.gust_mph && !/[gG]\s*\d/.test(label)) ? " g" + w.gust_mph : "";
  return icon + " " + (label || roof || "Outdoor") + gustBit + forecastAsOf(w) + shift;
}
const EARLY_DAYS = ["thursday", "friday", "saturday", "wednesday", "tuesday"];
function dayTabs(sundayN) {
  const tabs = [["sunday", "Sunday Slate (" + sundayN + ")"], ["monday", "MNF"], ["all", "All Week " + state.data.week]];
  const early = (state.data.games || []).filter(game => !game.completed && EARLY_DAYS.includes(game.day)).length;
  if (early) tabs.unshift(["early", "🦃 Thu/Fri (" + early + ")"]);
  return tabs;
}
function forecastAsOf(w) {
  const stamp = w && (w.checked_at || (w.observed && w.observed.observed_at));
  if (!stamp) return " · forecast time unknown";
  const d = new Date(stamp);
  if (isNaN(d)) return "";
  const t = d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "America/Chicago" });
  const day = d.toLocaleDateString("en-US", { weekday: "short", timeZone: "America/Chicago" });
  return " · forecast as of " + day + " " + t + " CT";
}
function weatherCompact(label) {
  return String(label || "").replace(/\s*wind\b/gi, "").replace(/\s*·\s*/g, " ").replace(/\s+/g, " ").trim();
}
function paintTeam(node, abbr) {
  const style = club(abbr);
  node.style.setProperty("--team", style.primary);
  node.style.setProperty("--team2", style.secondary);
}
const KONG_SHELL = "v90";
const state = { tab: "home", data: null, meta: null, player: null, stat: "rush_yds", line: 59, odds: "", side: "over", gameId: null, matchPane: "sim", sim: null, simModel: null, modelSplits: null, scenario: null, scenarioActive: false, outs: {}, sort: { key: "name", dir: 1 }, filters: { q: "", game: "", team: "", pos: "", stat: "", min: 0, day: "sunday" }, refs: null, refsLoading: false, refName: "", teamStats: null };

function fmtLine(n) {
  const x = Number(n);
  if (!Number.isFinite(x)) return "—";
  const doubled = Math.round(x * 2);
  if (Math.abs(x * 2 - doubled) < 1e-6 && Math.abs(x - Math.round(x)) > 0.01) return (doubled / 2).toFixed(1);
  if (Math.abs(x - Math.round(x)) < 1e-6) return String(Math.round(x));
  return x.toFixed(1);
}

function probs(q, line) {
  let underAt = -1, leAt = -1;
  for (let i = 0; i < q.length; i++) {
    if (q[i] < line) underAt = i;
    if (q[i] <= line) leAt = i;
  }
  const pUnder = underAt < 0 ? 0 : underAt / 100;
  const pLe = leAt < 0 ? 0 : leAt / 100;
  return { over: Math.max(0, 1 - pLe), under: pUnder, push: Math.max(0, pLe - pUnder) };
}

function fairAmerican(win, push = 0) {
  if (win <= 0 || win + push > 1.0000001) return null;
  const decimal = (1 - push) / win;
  if (decimal <= 1) return null;
  if (Math.abs(decimal - 2) < 1e-9) return 100;
  if (decimal > 2) {
    const price = Math.round((decimal - 1) * 100);
    return price < 100 ? 100 : price;
  }
  const price = Math.round(-100 / (decimal - 1));
  return price > -100 ? -100 : price;
}

function priceText(price) {
  if (price == null) return "—";
  return price > 0 ? "+" + price : String(price);
}

function quarterKelly(hit, odds) {
  if (hit == null || odds == null || hit <= 0 || hit >= 1) return 0;
  const b = odds > 0 ? odds / 100 : 100 / Math.abs(odds);
  const full = (b * hit - (1 - hit)) / b;
  return Math.max(0, Math.min(1, Math.round(full * 25) / 100));
}

function evPerUnit(win, odds, push = 0) {
  const decimal = odds > 0 ? 1 + odds / 100 : 1 + 100 / Math.abs(odds);
  const loss = Math.max(0, 1 - win - push);
  return win * (decimal - 1) - loss;
}

function parseOdds(text) {
  const raw = String(text || "").trim().replace("−", "-");
  if (!raw) return null;
  const n = Number(raw);
  return Number.isFinite(n) && n !== 0 ? n : null;
}

function normPerson(name) {
  return String(name || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9 ]+/g, " ").replace(/\b(jr|sr|ii|iii|iv|v)\b/g, "").replace(/\s+/g, " ").trim();
}

function streakBlocked() {
  const names = new Set();
  const audit = (state.data && state.data.roster_audit) || {};
  (audit.dropped_out || []).forEach(row => {
    const who = row && (row.name || row.player);
    if (who) names.add(normPerson(who));
  });
  (audit.espn_fixed || []).forEach(row => {
    const to = String((row && row.status_to) || "").toLowerCase();
    const where = String((row && row.where) || "");
    if (where === "removed" || /^(out|ir|doubtful|inactive|suspended|injured reserve|pup)$/.test(to)) {
      if (row && row.player) names.add(normPerson(row.player));
    }
  });
  Object.keys(state.outs || {}).forEach(name => { if (state.outs[name]) names.add(normPerson(name)); });
  ((state.data && state.data.players) || []).forEach(player => {
    const st = String(player.injury_status || "").toUpperCase();
    if (["O", "OUT", "IR", "D", "PUP", "DOUBTFUL"].includes(st)) names.add(normPerson(player.name));
  });
  return names;
}

function renderStreaks(app) {
  if (!state.streakFilters) state.streakFilters = { game: "", market: "", min: "8", value: false };
  if (!state.streakPicks) state.streakPicks = [];
  if (!state.streaks) {
    const note = document.createElement("p");
    note.className = "meta";
    note.textContent = "Loading alt-line streaks…";
    app.append(note);
    if (!state.streaksLoading) {
      state.streaksLoading = true;
      fetch("data/streaks.json", { cache: "no-store" }).then(res => res.json()).then(data => {
        state.streaks = data;
        state.streaksLoading = false;
        render();
      }).catch(err => { state.streaksLoading = false; note.textContent = String(err); });
    }
    return;
  }
  const data = state.streaks;
  const f = state.streakFilters;
  const intro = document.createElement("article");
  intro.className = "slip";
  intro.innerHTML = "<strong>Week " + data.week + " alt streaks</strong>"
    + "<p class='meta'>A streak shows the pattern happened. Edge tells you whether the price is still worth it.</p>"
    + "<p class='meta'>" + (data.price_note || "") + "</p>"
    + "<p class='meta'>" + (data.true_note || "") + "</p>"
    + "<p class='caution'>Stacking juiced alt legs multiplies the risk of one blowup. A same-game parlay is one outcome, not four.</p>";
  app.append(intro);
  const filters = document.createElement("div");
  filters.className = "filters";
  const game = document.createElement("select");
  game.innerHTML = "<option value=''>All games</option>" + (data.games || []).map(item => "<option value='" + item.id + "'>" + item.id + "</option>").join("");
  game.value = f.game;
  const market = document.createElement("select");
  market.innerHTML = "<option value=''>All markets</option><option value='pass_yds'>Pass yds</option><option value='rush_yds'>Rush yds</option><option value='rec_yds'>Rec yds</option><option value='receptions'>Receptions</option><option value='rush_rec_yds'>Rush+rec</option>";
  market.value = f.market;
  const min = document.createElement("select");
  min.innerHTML = "<option value='5'>5+ straight</option><option value='8'>8+ straight</option><option value='10'>10+ straight</option><option value='15'>15+ straight</option>";
  min.value = f.min;
  const value = document.createElement("button");
  value.type = "button";
  value.textContent = f.value ? "Value only" : "All prices";
  value.className = f.value ? "on" : "";
  const bindFilter = (el, ev, fn) => {
    // Update the list in place so iOS does not tear down the open <select>.
    el.addEventListener(ev, () => { fn(); paintStreakResults(); });
  };
  bindFilter(game, "change", () => { f.game = game.value; });
  bindFilter(game, "input", () => { f.game = game.value; });
  bindFilter(market, "change", () => { f.market = market.value; });
  bindFilter(market, "input", () => { f.market = market.value; });
  bindFilter(min, "change", () => { f.min = String(min.value); });
  bindFilter(min, "input", () => { f.min = String(min.value); });
  value.addEventListener("click", () => { f.value = !f.value; value.textContent = f.value ? "Value only" : "All prices"; value.className = f.value ? "on" : ""; paintStreakResults(); });
  filters.append(game, market, min, value);
  const toolbar = document.createElement("div");
  toolbar.className = "streak-toolbar";
  const count = document.createElement("p");
  count.className = "meta streak-count";
  toolbar.append(filters, count);
  app.append(toolbar);
  const results = document.createElement("div");
  results.id = "streak-results";
  app.append(results);
  function filteredStreaks() {
    const blocked = streakBlocked();
    const minN = Number(f.min);
    const floor = Number.isFinite(minN) && minN > 0 ? minN : 8;
    return (data.rows || []).filter(row => {
      if (blocked.has(normPerson(row.player))) return false;
      if ((+row.streak || 0) < floor) return false;
      if (f.game && row.game !== f.game) return false;
      if (f.market && row.market !== f.market) return false;
      if (f.value && row.state !== "value") return false;
      return true;
    }).slice().sort((a, b) => (b.edge == null ? -9 : b.edge) - (a.edge == null ? -9 : a.edge) || b.streak - a.streak);
  }
  function paintStreakResults() {
    const shown = filteredStreaks();
    const floor = Number(f.min) > 0 ? Number(f.min) : 8;
    results.innerHTML = "";
    const eight = data.counts ? data.counts.eight_plus : 0;
    count.textContent = shown.length + " rungs at " + floor + "+ straight · " + eight + " at 8+ on the board";
    if (!shown.length) {
      const empty = document.createElement("p");
      empty.className = "meta";
      empty.textContent = f.value
        ? "No priced value streaks at " + floor + "+ with the current filters."
        : "No streaks at " + floor + "+ with the current filters.";
      results.append(empty);
    }
    shown.slice(0, 80).forEach(row => results.append(streakCard(row)));
    const picks = (data.rows || []).filter(row => state.streakPicks.includes(row.id));
    if (picks.length) results.append(streakParlay(picks));
  }
  paintStreakResults();
}

function streakCard(row) {
  const card = document.createElement("article");
  card.className = "slip streak-card " + (row.state || "unpriced");
  const head = document.createElement("button");
  head.type = "button";
  head.className = "home-streak";
  const who = document.createElement("div");
  who.className = "streak-who";
  who.append(avatarEl({ name: row.player, team: row.team, espn_id: row.espn_id }));
  const name = document.createElement("strong");
  name.className = "streak-name";
  name.textContent = " " + row.player + " · " + row.team + (row.home ? " vs " : " @ ") + row.opp;
  who.append(name);
  const meta = document.createElement("div");
  meta.className = "meta";
  const price = row.price == null ? "not posted" : (row.book + " " + (row.price > 0 ? "+" + row.price : row.price));
  meta.textContent = row.market_label + " " + row.rung + "+ · " + row.streak + " straight · " + price
    + (row.edge == null ? "" : " · edge " + Math.round(row.edge * 1000) / 10 + "%")
    + (row.kelly ? " · " + row.kelly.toFixed(2) + "u qK" : "");
  who.append(meta);
  head.append(who, sparkline(row.spark, row.rung));
  head.onclick = () => { state.streakOpen = state.streakOpen === row.id ? "" : row.id; render(); };
  card.append(head);
  const bars = document.createElement("p");
  bars.className = "meta";
  bars.textContent = "L" + row.l10_n + " " + row.l10 + "/" + row.l10_n
    + " · season " + row.season_hits + "/" + row.season_n
    + " · in DB " + row.career_hits + "/" + row.career_n
    + " · true " + Math.round(row.true_p * 1000) / 10 + "%"
    + (row.implied == null ? " · breakeven " + (row.breakeven > 0 ? "+" + row.breakeven : row.breakeven) : " · implied " + Math.round(row.implied * 1000) / 10 + "%")
    + (row.ev10 == null ? "" : " · EV $" + row.ev10.toFixed(2) + " per $10");
  card.append(bars);
  (row.flags || []).forEach(flag => {
    const p = document.createElement("p");
    p.className = "caution";
    p.textContent = flag;
    card.append(p);
  });
  if (row.note) {
    const p = document.createElement("p");
    p.className = "meta";
    p.textContent = row.note;
    card.append(p);
  }
  if (row.state === "value") {
    const add = document.createElement("button");
    add.type = "button";
    add.textContent = state.streakPicks.includes(row.id) ? "Remove from parlay" : "Add to parlay";
    add.onclick = () => {
      if (state.streakPicks.includes(row.id)) state.streakPicks = state.streakPicks.filter(id => id !== row.id);
      else if (state.streakPicks.length < 4) state.streakPicks.push(row.id);
      render();
    };
    card.append(add);
  }
  if (state.streakOpen === row.id) card.append(streakLog(row));
  return card;
}

function sparkline(values, line) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 88 28");
  svg.setAttribute("class", "spark");
  const nums = values && values.length ? values : [line];
  const lo = Math.min(line, ...nums);
  const hi = Math.max(line, ...nums);
  const y = value => 24 - ((value - lo) / (hi - lo || 1)) * 20;
  const step = 80 / Math.max(1, nums.length - 1);
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", nums.map((value, index) => (index ? "L" : "M") + (4 + index * step).toFixed(1) + " " + y(value).toFixed(1)).join(" "));
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "#34D399");
  path.setAttribute("stroke-width", "1.6");
  const rule = document.createElementNS("http://www.w3.org/2000/svg", "line");
  rule.setAttribute("x1", "2");
  rule.setAttribute("x2", "86");
  rule.setAttribute("y1", y(line).toFixed(1));
  rule.setAttribute("y2", y(line).toFixed(1));
  rule.setAttribute("stroke", "#F59E0B");
  rule.setAttribute("stroke-dasharray", "3 2");
  svg.append(rule, path);
  return svg;
}

function streakLog(row) {
  const wrap = document.createElement("div");
  const summary = document.createElement("p");
  summary.className = "meta";
  summary.textContent = "Low " + row.low + " · avg " + row.avg + " · closest call " + row.closest + " (" + row.closest_margin + " over the rung). Oldest is on the left of the sparkline.";
  wrap.append(summary);
  const table = document.createElement("table");
  table.className = "streak-log";
  table.innerHTML = "<thead><tr><th>Date</th><th>Wk</th><th>Opp</th><th>Actual</th><th></th></tr></thead>";
  const body = document.createElement("tbody");
  (row.log || []).slice().reverse().forEach(game => {
    const tr = document.createElement("tr");
    const opp = document.createElement("td");
    opp.append(logoEl(game.opp, "sm"), document.createTextNode(" " + (game.home ? "vs " : "@ ") + (game.opp || "—")));
    [game.date || "—", "W" + game.week].forEach(text => {
      const td = document.createElement("td");
      td.textContent = text;
      tr.append(td);
    });
    tr.append(opp);
    const actual = document.createElement("td");
    actual.textContent = String(game.actual);
    const ctx = document.createElement("td");
    ctx.textContent = game.context + " " + game.context_label;
    tr.append(actual, ctx);
    body.append(tr);
  });
  table.append(body);
  wrap.append(table);
  if (row.previous_miss) {
    const miss = row.previous_miss;
    const p = document.createElement("p");
    p.className = "meta";
    p.textContent = "Previous run ended " + (miss.date || ("week " + miss.week)) + " " + (miss.home ? "vs " : "@ ") + (miss.opp || "—") + " with " + miss.actual + ".";
    wrap.append(p);
  }
  return wrap;
}

function streakParlay(picks) {
  const card = document.createElement("article");
  card.className = "slip";
  const same = new Set(picks.map(row => row.game)).size < picks.length;
  let decimal = 1;
  let trueP = 1;
  picks.forEach(row => {
    const odds = row.price;
    decimal *= odds == null ? 1 : (odds > 0 ? 1 + odds / 100 : 1 + 100 / Math.abs(odds));
    trueP *= row.true_p;
  });
  const priced = picks.every(row => row.price != null);
  card.innerHTML = "<strong>Streak parlay · " + picks.length + " legs</strong>"
    + "<p class='meta'>Combined true " + Math.round(trueP * 1000) / 10 + "% assuming the legs are separate."
    + (priced ? " Combined decimal " + decimal.toFixed(2) + "." : " A leg has no posted price.") + "</p>";
  if (same) {
    const warn = document.createElement("p");
    warn.className = "caution";
    warn.textContent = "Same-game correlation: these legs move together. The combined true % is too high if you treat them as independent.";
    card.append(warn);
  }
  return card;
}

function renderModelLab(app) {
  if (!state.lab) {
    const note = document.createElement("p");
    note.className = "meta";
    note.textContent = "Loading the model lab…";
    app.append(note);
    if (!state.labLoading) {
      state.labLoading = true;
      fetch("data/model-lab.json", { cache: "no-store" }).then(res => res.json()).then(data => {
        state.lab = data;
        state.labLoading = false;
        render();
      }).catch(() => { state.labLoading = false; note.textContent = "Model lab file is not on this build."; });
    }
    return;
  }
  const lab = state.lab;
  const card = document.createElement("article");
  card.className = "slip";
  card.innerHTML = "<strong>Model lab</strong><p class='meta'>Data: " + (lab.freshness || "—") + "</p>";
  (lab.credits || []).forEach(line => {
    const p = document.createElement("p");
    p.className = "meta";
    p.textContent = line;
    card.append(p);
  });
  (lab.active || []).forEach(row => {
    const p = document.createElement("p");
    p.textContent = row.market + ": " + row.model + (row.shipped ? "" : " — not shipped");
    card.append(p);
  });
  (lab.tests || []).forEach(row => {
    const p = document.createElement("p");
    p.className = "meta";
    p.textContent = row.name + ": " + row.result;
    card.append(p);
  });
  app.append(card);
}

function renderParlayDesk(app, data) {
  const desk = data && data.parlays;
  if (!desk || !desk.parlay_of_the_night) return;
  const card = document.createElement("article");
  card.className = "slip";
  const title = document.createElement("strong");
  title.textContent = "Parlay of the Night";
  card.append(title);
  const bookie = desk.bookie || {};
  const who = document.createElement("p");
  who.className = "meta";
  who.textContent = (bookie.name || "The Bookie") + " — " + (bookie.personality || "")
    + " · w " + (bookie.weight == null ? "1" : bookie.weight) + " · " + (bookie.record || "0-0");
  card.append(who);
  card.append(parlayBlock(desk.parlay_of_the_night, true));
  (desk.alternates || []).forEach(ticket => card.append(parlayBlock(ticket, false)));
  if ((desk.votes || []).some(vote => vote.why)) {
    const box = document.createElement("details");
    const sum = document.createElement("summary");
    sum.textContent = "Why the bots voted";
    box.append(sum);
    const names = { professor: "The Professor", alpha: "Big Buck Hunter", actuary: "The Actuary", coordinator: "The Coordinator", nick_notes: "Nick's Notes" };
    desk.votes.forEach(vote => { if (vote.why) box.append(whyEl(vote.why, (names[vote.who] || vote.who) + ":")); });
    card.append(box);
  }
  if (bookie.quote) {
    const quote = document.createElement("p");
    quote.className = "meta";
    quote.textContent = "Bookie: " + bookie.quote;
    card.append(quote);
  }
  const heat = desk.parlay_of_the_night.heatmap;
  if (heat && heat.matrix) {
    const grid = document.createElement("div");
    grid.className = "heat";
    heat.labels.forEach((label, row) => {
      heat.labels.forEach((other, col) => {
        const cell = document.createElement("b");
        const value = heat.matrix[row][col];
        cell.textContent = (row === col ? label : label.split(" ")[0] + " / " + other.split(" ")[0]) + " " + value;
        const tone = value < 0 ? "rgba(244,63,94,0.45)" : "rgba(16,185,129," + Math.min(0.75, 0.15 + Math.abs(value)) + ")";
        cell.style.background = tone;
        grid.append(cell);
      });
    });
    card.append(grid);
  }
  app.append(card);
}

function whyEl(text, label) {
  const p = document.createElement("p");
  p.className = "why";
  if (label) {
    const b = document.createElement("b");
    b.textContent = label + " ";
    p.append(b);
  }
  p.append(document.createTextNode(text));
  return p;
}

function parlayBlock(ticket, night) {
  const block = document.createElement("div");
  const head = document.createElement("p");
  head.className = "meta";
  const price = ticket.payout_american > 0 ? "+" + ticket.payout_american : ticket.payout_american;
  const fair = ticket.fair_american > 0 ? "+" + ticket.fair_american : ticket.fair_american;
  head.textContent = (night ? "" : "Alternate · ") + ticket.legs.length + "-leg · joint "
    + Math.round(ticket.joint_p * 1000) / 10 + "% · fair " + fair + " · book " + price
    + " · " + (ticket.stake || 0) + "u" + (ticket.thin ? " thin" : "") + " · " + (ticket.label || "");
  block.append(head);
  if (ticket.why) block.append(whyEl(ticket.why, night ? "Why:" : ""));
  ticket.legs.forEach(leg => {
    const row = document.createElement("div");
    row.className = "leg";
    row.append(avatarEl({ name: leg.player, team: leg.team, espn_id: leg.espn_id }, "sm"));
    const text = document.createElement("span");
    const american = leg.price > 0 ? "+" + leg.price : leg.price;
    text.textContent = leg.player + " " + leg.side + " " + leg.line + " " + leg.stat + " " + american + " " + (leg.book || "");
    if (leg.guard) text.textContent += kgBadge(leg);
    row.append(text);
    block.append(row);
    if (leg.why) block.append(whyEl(leg.why));
  });
  if (ticket.sgp) {
    const need = document.createElement("p");
    need.className = "meta";
    const ask = ticket.need_american > 0 ? "+" + ticket.need_american : ticket.need_american;
    need.textContent = ticket.plus_ev
      ? "SGP. The singles product is +EV. On the builder, need >= " + ask
      : "check SGP price, need >= " + ask;
    block.append(need);
  }
  if (ticket.corr_note) {
    const note = document.createElement("p");
    note.className = "meta";
    note.textContent = ticket.corr_note;
    block.append(note);
  }
  return block;
}

function renderWarRoom(app) {
  if (!state.warroom && !state.warLoading) {
    state.warLoading = true;
    fetch("data/warroom.json", { cache: "no-store" }).then(res => res.ok ? res.json() : null).then(data => {
      state.warroom = data || { status: "skipped", message: "War Room runs on the next scheduled GitHub job", props: [] };
      state.warLoading = false;
      render();
    }).catch(() => {
      state.warroom = { status: "skipped", message: "War Room runs on the next scheduled GitHub job", props: [] };
      state.warLoading = false;
      render();
    });
  }
  const data = state.warroom;
  const banner = document.createElement("article");
  banner.className = "slip";
  if (!data) {
    banner.textContent = "War Room runs on the next scheduled GitHub job";
    app.append(banner);
    return;
  }
  banner.innerHTML = "<strong>" + (data.status === "gemini" ? "Gemini desk" : "Rules desk") + "</strong><p class='meta'>"
    + (data.message || "War Room runs on the next scheduled GitHub job") + "</p>";
  app.append(postFinalSection());
  renderParlayDesk(app, data);
  app.append(banner);
  const refsStrip = refsWarStrip(data);
  if (refsStrip) app.append(refsStrip);
  const m48 = m48Strip();
  if (m48) app.append(m48);
  app.append(picksOfWeek(data));
  app.append(contestSection(data));
  if (data.backtest) {
    const bt = data.backtest;
    const card = document.createElement("article");
    card.className = "slip";
    card.innerHTML = "<strong>Week " + bt.week + " backtest</strong><p class='meta'>" + bt.note + "</p>"
      + "<p class='meta'>Plain sim " + bt.plain_sim.wins + "-" + bt.plain_sim.losses + " " + bt.plain_sim.units + "u. "
      + "War Room gate " + bt.war_room.wins + "-" + bt.war_room.losses + " " + bt.war_room.units + "u. "
      + "CLV " + (bt.war_room.clv == null ? "not tracked yet" : bt.war_room.clv) + ".</p>";
    app.append(card);
  }
  const night = (data.props || []).find(row => data.bet_of_the_night && row.packet.id === data.bet_of_the_night.id);
  if (night) app.append(warCard(night, true));
  (data.props || []).forEach(row => {
    if (night && row.packet.id === night.packet.id) return;
    app.append(warCard(row, false));
  });
}

// ---- After-final update (War Room): stamp, review, contest results, weight log, pick and parlay changes ----
function pfEl(tag, text, cls) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}
function ensurePostfinal() {
  if (state.postfinal !== undefined || state.pfLoading) return;
  state.pfLoading = true;
  fetch("data/postfinal.json", { cache: "no-store" }).then(res => res.ok ? res.json() : null).then(data => {
    state.postfinal = data || null;
    state.pfLoading = false;
    render();
  }).catch(() => { state.postfinal = null; state.pfLoading = false; });
}
function pfPick(row) {
  const res = row.result === "win" ? " ✅" : row.result === "loss" ? " ❌" : row.result ? " ·" + row.result : "";
  return (row.persona ? row.persona + ": " : "") + row.player + " " + (row.side || "") + " " + row.line + " " + marketLabel(row.stat)
    + (row.actual != null ? " (got " + row.actual + ")" : "") + res;
}
function pfSigned(n) { return n == null ? "—" : (n > 0 ? "+" : "") + n; }
function postFinalSection() {
  ensurePostfinal();
  const data = state.postfinal;
  const wrap = pfEl("section", null, "potw pf-update");
  wrap.append(pfEl("h2", "🔔 After-final update"));
  if (!data || !data.latest) {
    wrap.append(pfEl("p", "Each game that goes final triggers a review, contest settle, weight refit and pick refresh. The first one posts here.", "meta"));
    return wrap;
  }
  const ev = data.latest;
  wrap.append(pfEl("p", "Last updated after " + (ev.after || []).join(" · ") + " · " + (ev.at_ct || ev.at) + " · "
    + ev.finals_total + " of " + ev.games_total + " games final this week", "meta pf-stamp"));
  const rv = ev.review || {};
  const rbox = document.createElement("details");
  rbox.open = false;
  rbox.append(pfEl("summary", "📋 Review of the finished games (" + (rv.games || []).length + ")"));
  (rv.games || []).forEach(g => {
    const row = pfEl("div", null, "pf-game");
    const b = g.board;
    row.append(pfEl("strong", g.score + (b ? " · board " + b.wins + "-" + b.losses + " (" + Math.round(b.hit * 1000) / 10 + "%) " + pfSigned(b.units) + "u" : "")));
    (g.bets || []).forEach(x => row.append(pfEl("div", "Bet of the Night: " + pfPick(x), "meta")));
    (g.picks_of_week || []).forEach(x => row.append(pfEl("div", "Pick: " + pfPick(x), "meta")));
    (g.parlays || []).forEach(p => row.append(pfEl("div", "Parlay of the Night " + (p.result === "win" ? "✅ hit" : p.result === "loss" ? "❌ missed" : p.result) + ": " + (p.legs || []).map(l => l.player + " " + l.side + " " + l.line).join(" + "), "meta")));
    if (g.note) row.append(pfEl("div", g.note, "meta"));
    rbox.append(row);
  });
  if (rv.week) {
    const w = rv.week;
    rbox.append(pfEl("p", "Week so far: " + (w.board ? "board " + w.board.wins + "-" + w.board.losses + " " + pfSigned(w.board.units) + "u. " : "") + (w.takeaways || []).slice(0, 2).join(" "), "meta"));
  }
  wrap.append(rbox);
  const ct = ev.contest || {};
  const cbox = document.createElement("details");
  cbox.open = false;
  cbox.append(pfEl("summary", "🏆 Contest results (" + ((ct.settled || []).length) + " settled this update)"));
  (ct.settled || []).forEach(s => cbox.append(pfEl("div", (s.icon || "") + " " + s.name + " · " + s.game + " · " + (s.result === "win" ? "✅ HIT " : s.result === "loss" ? "❌ " : s.result + " ")
    + s.legs_hit + "/" + s.legs + " legs · " + pfSigned(s.units) + "u", "meta")));
  if (!(ct.settled || []).length) cbox.append(pfEl("div", "Nothing new to settle in this update.", "meta"));
  if ((ct.after || []).length) {
    const before = {};
    (ct.before || []).forEach(r => { before[r.entrant] = r.units; });
    cbox.append(pfEl("div", "Leaderboard: " + ct.after.map((r, i) => (i + 1) + ". " + r.name + " " + pfSigned(r.units) + "u" + (before[r.entrant] != null && before[r.entrant] !== r.units ? " (was " + pfSigned(before[r.entrant]) + ")" : "")).join(" · "), "meta"));
  }
  if (ct.rules) cbox.append(pfEl("div", ct.rules, "meta"));
  wrap.append(cbox);
  const wbox = document.createElement("details");
  wbox.open = false;
  const wl = data.weight_log || [];
  wbox.append(pfEl("summary", "⚖️ Weight changes (" + ((wl[0] && (wl[0].markets || []).length + (wl[0].personas || []).length) || 0) + " moved last update; before → after, capped per update)"));
  if (!wl.length) wbox.append(pfEl("div", "No weight has moved yet.", "meta"));
  wl.slice(0, 6).forEach(entry => {
    wbox.append(pfEl("h4", "After " + (entry.after || []).join(" · ") + " · " + (entry.at_ct || entry.at) + (entry.capped ? " · capped" : "")));
    const lines = [];
    (entry.markets || []).forEach(m => lines.push("Market " + marketLabel(m.stat) + " trust in the sim " + m.before + " → " + m.after + (m.capped ? " (fit wanted " + m.fit + ", capped)" : "")));
    if (entry.over_shift) lines.push("Over give-back " + entry.over_shift.before + " → " + entry.over_shift.after + (entry.over_shift.capped ? " (fit wanted " + entry.over_shift.fit + ", capped)" : ""));
    (entry.personas || []).forEach(p => lines.push((PERSONA_ICON[p.persona] || "") + " " + p.persona + " on " + marketLabel(p.stat) + " " + p.before + " → " + p.after + (p.capped ? " (capped)" : "")));
    if (!lines.length) lines.push("No weight moved.");
    lines.forEach(t => wbox.append(pfEl("div", t, "meta")));
  });
  wrap.append(wbox);
  const pk = (ev.picks || {});
  const kbox = document.createElement("details");
  kbox.open = false;
  kbox.append(pfEl("summary", "🎯 Picks of the day for the games left (" + (ev.remaining || []).length + " games, " + ((pk.changes || []).length) + " changed)"));
  if (pk.bet_of_the_night) kbox.append(pfEl("div", "Bet of the Night: " + pk.bet_of_the_night.player + " " + pk.bet_of_the_night.side + (pk.bet_of_the_night.thin ? " (thin 0.03u)" : ""), "meta"));
  if (!(pk.changes || []).length) kbox.append(pfEl("div", "No pick changed in this update.", "meta"));
  (pk.changes || []).forEach(c => kbox.append(pfEl("div", (c.persona ? c.persona + ": " : c.kind + ": ") + (c.from || "—") + " → " + (c.to || "—") + ". Why: " + c.why, "meta")));
  wrap.append(kbox);
  const pbox = document.createElement("details");
  pbox.open = false;
  const pl = data.parlay_log || [];
  pbox.append(pfEl("summary", "🔀 Parlay pick changes for the remaining slate (" + pl.length + " logged)"));
  if (ev.parlays && ev.parlays.note) pbox.append(pfEl("div", ev.parlays.note, "meta"));
  if (!pl.length && !(ev.parlays && ev.parlays.note)) pbox.append(pfEl("div", "No bot parlay changed yet.", "meta"));
  pl.slice(0, 12).forEach(c => {
    const t = (c.icon || "") + " " + (c.name || c.entrant) + " · " + c.game + " · " + (c.at_ct || "") + (c.change ? " · " + c.change : "")
      + (c.removed && c.removed.length ? " · out: " + c.removed.join(", ") : "") + (c.added && c.added.length ? " · in: " + c.added.join(", ") : "")
      + (c.price_before != null ? " · " + fmtPrice(c.price_before) + " → " + fmtPrice(c.price_after) : "") + ". Why: " + c.why;
    pbox.append(pfEl("div", t, "meta"));
  });
  wrap.append(pbox);
  if (ev.notes && ev.notes.length) wrap.append(pfEl("p", ev.notes.join(" "), "meta"));
  return wrap;
}

function ensureWarroom() {
  if (state.warroom || state.warLoading) return;
  state.warLoading = true;
  fetch("data/warroom.json", { cache: "no-store" }).then(res => res.ok ? res.json() : null).then(data => {
    state.warroom = data || { props: [] };
    state.warLoading = false;
    render();
  }).catch(() => { state.warLoading = false; });
}
function fmtPrice(p) { return p == null ? "—" : (p > 0 ? "+" + p : String(p)); }
function formBadge(form) {
  const tag = form && form.tag;
  if (tag === "hot") return " 🔥";
  if (tag === "cold") return " 🧊";
  return "";
}
function parlayEntryEl(entry, compact) {
  const card = document.createElement("article");
  card.className = "slip bp-entry " + (entry.entrant || "");
  const head = document.createElement("div");
  head.className = "potw-head";
  const name = document.createElement("strong");
  name.textContent = (entry.icon || "") + " " + (entry.name || entry.entrant);
  head.append(name);
  if (entry.skip) {
    const em = document.createElement("em");
    em.textContent = "Sits out: " + entry.skip;
    head.append(em);
    card.append(head);
    return card;
  }
  const price = document.createElement("span");
  price.className = "chip";
  price.textContent = entry.singles
    ? ((entry.legs || []).length === 1 ? "1 single" : (entry.legs || []).length + " singles") + " · no 3-leg parlay"
    : fmtPrice(entry.price) + (entry.p_indep != null ? " · sim " + Math.round(entry.p_indep * 1000) / 10 + "%" : "")
    + (entry.result === "win" ? " · ✅ HIT " + (entry.units > 0 ? "+" : "") + entry.units + "u" : entry.result === "loss" ? " · ❌ -1u" : entry.locked ? " · 🔒 locked" : "");
  head.append(price);
  card.append(head);
  (entry.legs || []).forEach(leg => {
    const row = document.createElement("div");
    row.className = "leg" + (leg.guard && leg.guard.action === "pulled" ? " kg-leg-pulled" : "");
    if (!compact) row.append(avatarEl({ name: leg.player, team: leg.team }, "sm"));
    const text = document.createElement("span");
    const res = leg.result ? (leg.result === "win" ? " ✅" : leg.result === "loss" ? " ❌" : " ·" + leg.result) : "";
    text.textContent = leg.player + " o" + leg.line + " " + marketLabel(leg.stat) + " " + fmtPrice(leg.price) + " " + (leg.book || "")
      + (entry.singles && leg.p != null ? " · hit " + Math.round(leg.p * 100) + "%" : "")
      + (leg.sim_mean != null ? " · proj " + leg.sim_mean : "") + formBadge(leg.form) + kgBadge(leg) + (leg.dvp && leg.dvp.rank <= 8 ? " 🛡️#" + leg.dvp.rank : "") + res;
    if (leg.form && leg.form.l3 != null) text.title = "Last 3: " + leg.form.l3 + " vs season " + leg.form.season;
    row.append(text);
    card.append(row);
  });
  if (entry.why && !compact) {
    const why = document.createElement("p");
    why.className = "meta";
    why.textContent = entry.why;
    card.append(why);
  }
  return card;
}
function contestSection(data) {
  const wrap = document.createElement("section");
  wrap.className = "potw bp-contest";
  const h = document.createElement("h2");
  h.textContent = "🏆 Bot Parlay Contest";
  wrap.append(h);
  const block = data.bot_parlays || {};
  const board = block.leaderboard || [];
  if (board.length) {
    const table = document.createElement("table");
    table.className = "vs-log bp-board";
    table.innerHTML = "<tr><th>#</th><th>Entrant</th><th>Hits</th><th>Legs</th><th>Units</th><th>Open</th></tr>";
    board.forEach((row, i) => {
      const tr = document.createElement("tr");
      tr.innerHTML = "<td>" + (i + 1) + "</td><td>" + (row.icon || "") + " " + row.name + "</td><td>" + row.wins + "/" + row.graded
        + "</td><td>" + row.legs_hit + "/" + row.legs + "</td><td>" + (row.units > 0 ? "+" : "") + row.units + "u</td><td>" + row.pending + "</td>";
      table.append(tr);
    });
    wrap.append(table);
  }
  const games = Object.values(block.games || {});
  if (!games.length) {
    const p = document.createElement("p");
    p.className = "meta";
    p.textContent = "Each bot and Kong post a 3-leg parlay per game on the next War Room run (overs only).";
    wrap.append(p);
  }
  games.forEach(game => {
    const g = document.createElement("h3");
    g.textContent = game.game + " · " + (game.kickoff_ct || "");
    wrap.append(g);
    const grid = document.createElement("div");
    grid.className = "potw-grid";
    Object.values(game.entries || {}).forEach(entry => grid.append(parlayEntryEl(entry, false)));
    wrap.append(grid);
  });
  if (block.note) {
    const note = document.createElement("p");
    note.className = "meta";
    note.textContent = block.note + " 🔥 hot = last 3 games 20%+ above season; 🧊 cold = 20%+ below.";
    wrap.append(note);
  }
  return wrap;
}
function gameParlays(gameId) {
  ensureWarroom();
  const block = state.warroom && state.warroom.bot_parlays;
  const game = block && block.games && block.games[gameId];
  if (!game) return null;
  const box = document.createElement("details");
  box.className = "bp-game";
  const sum = document.createElement("summary");
  sum.textContent = "🏆 Best 3-leg parlays (6 entrants)";
  box.append(sum);
  box.onclick = (event) => event.stopPropagation();
  Object.values(game.entries || {}).forEach(entry => box.append(parlayEntryEl(entry, true)));
  return box;
}
const PERSONA_ICON = { professor: "🎓", alpha: "🦌", actuary: "🧮", coordinator: "🏈", nick_notes: "🧠" };
function picksOfWeek(data) {
  const wrap = document.createElement("section");
  wrap.className = "potw";
  const h = document.createElement("h2");
  h.textContent = "Picks of the Week";
  wrap.append(h);
  const picks = data.picks_of_week || {};
  const keys = ["professor", "alpha", "actuary", "coordinator", "nick_notes"].filter(key => picks[key]).concat(Object.keys(picks).filter(k => !["professor", "alpha", "actuary", "coordinator", "nick_notes"].includes(k)));
  if (!keys.length) {
    const p = document.createElement("p");
    p.className = "meta";
    p.textContent = "The bots post their Picks of the Week on the next War Room run.";
    wrap.append(p);
    return wrap;
  }
  const grid = document.createElement("div");
  grid.className = "potw-grid";
  keys.forEach(key => {
    const pick = picks[key];
    const card = document.createElement("article");
    card.className = "slip potw-card " + key + (pick.forced ? " forced" : "");
    const top = document.createElement("div");
    top.className = "potw-head";
    const name = document.createElement("strong");
    name.textContent = (PERSONA_ICON[key] || "") + " " + (pick.name || key);
    top.append(name);
    if (pick.motto) {
      const motto = document.createElement("em");
      motto.textContent = "“" + pick.motto + "”";
      top.append(motto);
    }
    card.append(top);
    const leg = document.createElement("div");
    leg.className = "leg";
    leg.append(avatarEl({ name: pick.player, team: pick.team }, "sm"));
    const text = document.createElement("span");
    const price = pick.price == null ? "—" : (pick.price > 0 ? "+" + pick.price : pick.price);
    text.textContent = (pick.forced ? "Lean · " : "") + pick.player + " " + (pick.stat === "anytime_td" ? "anytime TD" : (pick.side || "") + " " + pick.line + " " + marketLabel(pick.stat)) + " " + price + " " + (pick.book || "") + kgBadge(pick);
    leg.append(text);
    card.append(leg);
    const nums = document.createElement("p");
    nums.className = "meta";
    const bits = [];
    if (pick.p != null) bits.push("my p " + pct(pick.p));
    if (pick.novig != null) bits.push("no-vig " + pct(pick.novig));
    if (pick.sim_p != null) bits.push("sim hit " + pct(pick.sim_p));
    if (pick.sim_mean != null) bits.push("sim mean " + pick.sim_mean);
    if (pick.ev != null) bits.push("EV " + (pick.ev > 0 ? "+" : "") + pct(pick.ev));
    if (pick.forced) bits.push("max 0.03u");
    nums.textContent = bits.join(" · ");
    card.append(nums);
    if (pick.why) card.append(whyEl(pick.why));
    grid.append(card);
  });
  wrap.append(grid);
  return wrap;
}

function warCard(row, night) {
  const card = document.createElement("article");
  card.className = "slip";
  const decision = row.decision || {};
  const packet = row.packet || {};
  if (packet.game) { card.dataset.wrGame = packet.game; if (night) card.dataset.wrNight = "1"; }
  const head = document.createElement("button");
  head.type = "button";
  head.className = "home-streak";
  const price = decision.price == null ? "—" : (decision.price > 0 ? "+" + decision.price : decision.price);
  head.innerHTML = "<div><strong>" + (night ? "Bet of the Night · " : "") + (packet.player || "") + "</strong><div class='meta'>"
    + decision.verdict + " " + (decision.side || "") + " " + (packet.stat || "") + " " + (packet.line ?? "")
    + " " + price + " · " + (decision.stake || 0) + "u" + (decision.thin ? " thin" : "") + " · " + (decision.agree || 0) + "/4 · " + (decision.why || "") + kgBadge(row)
    + "</div></div><span>" + (state.warOpen === packet.id ? "Hide" : "Notes") + "</span>";
  head.onclick = () => { state.warOpen = state.warOpen === packet.id ? "" : packet.id; render(); };
  card.append(head);
  if (packet.ref && packet.ref.name) {
    const refLine = document.createElement("p");
    refLine.className = "meta";
    const flags = packet.ref.flags_pg != null ? packet.ref.flags_pg + " flags/g" : "";
    const over = packet.ref.over_rate != null ? "over " + Math.round(packet.ref.over_rate * 1000) / 10 + "%" : "";
    const ats = packet.ref.home_ats != null ? "home ATS " + Math.round(packet.ref.home_ats * 1000) / 10 + "%" : "";
    const verdict = packet.ref.feeds_sim ? "in the sim, capped at 2%" : "info only, not in the sim";
    refLine.textContent = "Ref " + packet.ref.name + " · " + [flags, over, ats].filter(Boolean).join(" · ") + " · " + verdict;
    card.append(refLine);
  }
  const kongWhy = row.why || (row.consensus && row.consensus.why);
  if (kongWhy && (night || state.warOpen === packet.id)) card.append(whyEl(kongWhy, "Kong:"));
  if (state.warOpen !== packet.id) return card;
  const people = row.personas || row.analysts || {};
  Object.keys(people).forEach(role => {
    const note = people[role] || {};
    const p = document.createElement("p");
    p.className = "meta";
    const who = note.name || role;
    const prob = note.p == null ? "" : " p " + Math.round(note.p * 1000) / 10 + "%";
    const weight = note.weight == null ? "" : " · w " + note.weight;
    const record = note.record ? " · " + note.record : "";
    p.textContent = who + (note.personality ? " — " + note.personality : "") + prob + weight + record
      + " · " + (note.stance || "pass") + " — " + (note.quote || note.note || "no data");
    card.append(p);
    if (note.why) card.append(whyEl(note.why, who + ":"));
  });
  if (row.consensus) {
    const line = document.createElement("p");
    line.className = "meta";
    line.textContent = "Meeting ground p " + Math.round(row.consensus.p * 1000) / 10 + "% · spread "
      + row.consensus.spread + " · " + row.consensus.verdict + " " + (row.consensus.stake || 0) + "u";
    card.append(line);
  }
  if ((row.debate || []).length) {
    const squabble = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = "Squabble";
    squabble.append(summary);
    row.debate.forEach(note => {
      const p = document.createElement("p");
      p.className = "meta";
      const who = note.who || "debate";
      p.textContent = who + " " + (note.stance || "") + " — " + (note.quote || note.note || "");
      squabble.append(p);
    });
    card.append(squabble);
  }
  const risk = row.risk || {};
  const riskLine = document.createElement("p");
  riskLine.className = "meta";
  riskLine.textContent = "risk: " + (risk.verdict || "—") + " — " + (risk.note || "");
  card.append(riskLine);
  if (row.devil) {
    const devil = document.createElement("p");
    devil.className = "meta";
    devil.textContent = "devil's advocate: " + (row.devil.hold === false ? "killed the bet" : "held") + " — " + (row.devil.note || "");
    card.append(devil);
  }
  return card;
}

function renderReview(app) {
  if (!state.reviewIndex) {
    const note = document.createElement("p");
    note.className = "meta";
    note.textContent = "Loading graded weeks…";
    app.append(note);
    if (!state.reviewIndexLoading) {
      state.reviewIndexLoading = true;
      fetch("data/reviews.json", { cache: "no-store" }).then(res => res.ok ? res.json() : null).catch(() => null).then(data => {
        state.reviewIndex = (data && data.weeks && data.weeks.length) ? data : { weeks: [{ week: 9, file: "week-2026-09-review.json", version: 1, label: "Week 9" }] };
        state.reviewIndexLoading = false;
        render();
      });
    }
    return;
  }
  const weeks = state.reviewIndex.weeks;
  const pick = weeks.find(w => w.week === state.reviewWeek) || weeks[0];
  const bar = document.createElement("div");
  bar.className = "review-weeks";
  weeks.forEach(w => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "ghost" + (w.week === pick.week ? " on" : "");
    b.textContent = w.label || ("Week " + w.week);
    b.onclick = () => { if (w.week === pick.week) return; pushNav(); state.reviewWeek = w.week; render(); };
    bar.append(b);
  });
  app.append(bar);
  renderReviewExtras(app);
  state.reviews = state.reviews || {};
  const data = state.reviews[pick.week];
  if (!data) {
    const note = document.createElement("p");
    note.className = "meta";
    note.textContent = "Loading Week " + pick.week + "…";
    app.append(note);
    if (state.reviewLoadingWeek !== pick.week) {
      state.reviewLoadingWeek = pick.week;
      fetch("data/" + pick.file, { cache: "no-store" }).then(res => res.json()).then(json => {
        state.reviews[pick.week] = json;
        state.reviewLoadingWeek = null;
        render();
      }).catch(err => { state.reviewLoadingWeek = null; note.textContent = String(err); });
    }
    return;
  }
  state.review = data;
  if (data.version === 2) renderReviewV2(app, data);
  else renderReviewV1(app);
}

function loadReviewExtra(key, file) {
  state.reviewExtra = state.reviewExtra || {};
  if (key in state.reviewExtra) return state.reviewExtra[key];
  state.reviewExtra[key] = undefined;
  fetch("data/" + file, { cache: "no-store" }).then(res => res.ok ? res.json() : null).catch(() => null).then(json => {
    state.reviewExtra[key] = json || null;
    if (json && state.tab === "review") render();
  });
  return undefined;
}
const PERSONA_NAMES = { professor: "The Professor", alpha: "Big Buck Hunter", actuary: "The Actuary", coordinator: "The Coordinator", nick_notes: "Nick's Notes" };
function pct(x) { return x == null ? "—" : Math.round(x * 1000) / 10 + "%"; }
function reviewTable(cols, rows) {
  const wrap = document.createElement("div");
  wrap.className = "gamelog-scroll";
  const t = document.createElement("table");
  t.className = "gamelog";
  const hr = document.createElement("tr");
  cols.forEach(c => { const th = document.createElement("th"); th.textContent = c; hr.append(th); });
  const thead = document.createElement("thead"); thead.append(hr); t.append(thead);
  const tb = document.createElement("tbody");
  rows.forEach(r => { const tr = document.createElement("tr"); r.forEach(c => { const td = document.createElement("td"); td.textContent = c == null ? "—" : String(c); tr.append(td); }); tb.append(tr); });
  t.append(tb); wrap.append(t);
  return wrap;
}
function renderReviewExtras(app) {
  const rep = loadReviewExtra("personas", "persona_report.json");
  if (rep && rep.overall) {
    const card = reviewCard("🧠 War Room leaderboard · graded weeks " + (rep.graded_weeks || []).join(", "), rep.rows + " pre-kick props graded vs final box scores. Weights are earned: each bot's share of the consensus moves with how well its probabilities graded.");
    const keys = Object.keys(rep.overall).sort((a, b) => (rep.overall[a].brier || 1) - (rep.overall[b].brier || 1));
    const w = rep.consensus_weights || {};
    const avgW = k => { const ms = Object.values(w); return ms.length ? pct(ms.reduce((s, m) => s + (m[k] || 0), 0) / ms.length) : "—"; };
    card.append(reviewTable(["Bot", "Leans W-L", "Hit %", "Brier", "Units (1u)", "CLV", "Avg weight"], keys.map(k => {
      const o = rep.overall[k];
      return [PERSONA_NAMES[k] || k, o.hits + "-" + (o.leans - o.hits), pct(o.hit_pct), o.brier, o.units_n === 0 ? "—" : units(o.units), o.clv_pts == null ? "—" : (o.clv_pts > 0 ? "+" : "") + o.clv_pts + " pts", avgW(k)];
    })));
    const mk = Object.keys(rep.by_market || {});
    if (mk.length) {
      const p = document.createElement("p"); p.className = "meta"; p.textContent = "Hit % when leaning, by market:"; card.append(p);
      card.append(reviewTable(["Market"].concat(keys.map(k => PERSONA_NAMES[k] || k)), mk.map(m => [m.replace(/_/g, " ")].concat(keys.map(k => { const x = rep.by_market[m][k]; return x && x.leans ? pct(x.hit_pct) + " (" + x.leans + ")" : "—"; })))));
    }
    if (rep.holdout) {
      const p = document.createElement("p"); p.className = "meta";
      p.textContent = "Out-of-sample check, Week " + rep.holdout.week + ": learned weights Brier " + rep.holdout.brier_learned + " vs equal weights " + rep.holdout.brier_equal + " (lower is better).";
      card.append(p);
    }
    const n = document.createElement("p"); n.className = "meta"; n.textContent = rep.note || ""; card.append(n);
    app.append(card);
  }
  const vb = loadReviewExtra("vacuum", "vacuum-backtest.json");
  if (vb && vb.targets && vb.carries) {
    const t = vb.targets.test_2026, c = vb.carries.test_2026;
    const card = reviewCard("🔁 Role-vacuum engine · who fills in when a starter sits", "When a real contributor is out, his targets and carries are re-split using the games his club actually played without him, instead of handing them to the other starters by share. Fit on 2025, tested on 2026 games it never saw.");
    card.append(reviewTable(["Method (2026 held out)", "Targets error", "Targets bias", "Carries error", "Carries bias"], [
      ["Old rule: split by share", t.t_prorata.rmse, (t.t_prorata.bias > 0 ? "+" : "") + t.t_prorata.bias, c.c_prorata.rmse, (c.c_prorata.bias > 0 ? "+" : "") + c.c_prorata.bias],
      ["New: games without him", t.t_vacuum.rmse, (t.t_vacuum.bias > 0 ? "+" : "") + t.t_vacuum.bias, c.c_vacuum.rmse, (c.c_vacuum.bias > 0 ? "+" : "") + c.c_vacuum.bias]]));
    const p = document.createElement("p"); p.className = "meta";
    p.textContent = t.t_vacuum.n + " teammate-games for targets, " + c.c_vacuum.n + " for carries. Error = RMSE per game; bias = average over(+)/under(-) projection.";
    card.append(p);
    app.append(card);
  }
  const bets = loadReviewExtra("bets", "nick_bets.json");
  if (bets && bets.summary) {
    const s = bets.summary;
    const card = reviewCard("🎟️ Your Bets · " + s.slips + " slips", "Every slip you handed over, deduped by bet ID. Cash stakes only count as risk; bonus bets count winnings only.");
    const top = document.createElement("div"); top.className = "review-kpis";
    const money = n => n == null ? "—" : (n < 0 ? "-$" : "$") + Math.abs(n).toFixed(2);
    [["Record", (s.record.win || 0) + "-" + (s.record.loss || 0) + (s.record.void ? "-" + s.record.void : ""), s.open ? s.open + " open" : "all settled"],
     ["Cash staked", money(s.cash_staked), "returned " + money(s.cash_returned)],
     ["Net", money(s.net), s.roi == null ? "" : "ROI " + pct(s.roi)],
     ["One leg away", String(s.one_leg_away || 0), "losing tickets that missed by one leg"]].forEach(([k, v, sub]) => {
      const tile = document.createElement("div"); tile.className = "statcard";
      tile.innerHTML = "<div class='k'></div><div class='v'></div><div class='meta'></div>";
      tile.children[0].textContent = k; tile.children[1].textContent = v; tile.children[2].textContent = sub; top.append(tile);
    });
    card.append(top);
    const bl = s.by_leg_count || {};
    card.append(reviewTable(["Legs", "Tickets", "Cashed", "Staked", "Net"], ["1", "2-3", "4-6", "7+"].filter(k => bl[k]).map(k => [k, bl[k].bets, bl[k].won, money(bl[k].staked), money(bl[k].net)])));
    const lm = s.leg_hit_by_market || {};
    card.append(reviewTable(["Leg market", "Legs", "Hit", "Hit %"], Object.keys(lm).map(k => [k.replace(/_/g, " "), lm[k].legs, lm[k].hit, pct(lm[k].hit_pct)])));
    if ((s.leaks || []).length) {
      const ul = document.createElement("ul");
      s.leaks.forEach(t => { const li = document.createElement("li"); li.textContent = t; ul.append(li); });
      card.append(ul);
    }
    app.append(card);
  }
}

function units(n) { return n == null ? "—" : (n > 0 ? "+" : "") + (Math.round(n * 1000) / 1000) + "u"; }
function american(n) { return n == null ? "—" : (n > 0 ? "+" + n : String(n)); }
function resultClass(r) { return r === "win" ? "hit" : r === "loss" ? "miss" : "void"; }
function reviewCard(title, html) {
  const card = document.createElement("article");
  card.className = "slip";
  const h = document.createElement("strong");
  h.textContent = title;
  card.append(h);
  if (html) { const p = document.createElement("p"); p.className = "meta"; p.textContent = html; card.append(p); }
  return card;
}
function legText(l) {
  const stat = { rec_yds: "rec yds", rush_yds: "rush yds", pass_yds: "pass yds", receptions: "receptions", completions: "completions", rush_rec_yds: "rush+rec yds" }[l.stat] || l.stat;
  return l.player + " " + l.side + " " + l.line + " " + stat;
}
function ctTime(iso) {
  try { return new Date(iso).toLocaleString("en-US", { timeZone: "America/Chicago", weekday: "short", month: "numeric", day: "numeric", hour: "numeric", minute: "2-digit" }) + " CT"; } catch (err) { return iso; }
}

function renderReviewV2(app, d) {
  const h = d.headline;
  const top = document.createElement("div");
  top.className = "review-kpis";
  const games = h.botn.wins + h.botn.losses;
  [["Bets of the Night", h.botn.wins + "-" + h.botn.losses, units(h.botn.units_staked) + " staked · " + units(h.botn.units_flat) + " at 1u"],
   ["Parlays of the Night", h.potn.wins + "-" + h.potn.losses, units(h.potn.units_staked) + " staked · " + units(h.potn.units_flat) + " at 1u"],
   ["Win rate (BOTN + POTN)", Math.round(100 * (h.botn.wins + h.potn.wins) / Math.max(1, games + h.potn.wins + h.potn.losses)) + "%", (h.botn.wins + h.potn.wins) + " of " + (games + h.potn.wins + h.potn.losses) + " graded"],
   ["CLV (BOTN)", h.botn.clv_avg_pts == null ? "—" : (h.botn.clv_avg_pts > 0 ? "+" : "") + h.botn.clv_avg_pts + " pts", h.botn.clv_n + " of " + games + " had a later pre-kick capture"],
   h.ticket ? ["Your FD ticket", h.ticket.hit + "/" + h.ticket.legs + " legs", h.ticket.result.toUpperCase()] : null,
   !h.board ? null : ["Full board", h.board.wins + "-" + h.board.losses + " (" + Math.round(h.board.hit * 1000) / 10 + "%)", units(h.board.units) + " on " + h.board.priced + " priced"]].filter(Boolean).forEach(([k, v, sub]) => {
    const tile = document.createElement("div");
    tile.className = "statcard";
    tile.innerHTML = "<div class='k'></div><div class='v'></div><div class='meta'></div>";
    tile.children[0].textContent = k; tile.children[1].textContent = v; tile.children[2].textContent = sub;
    top.append(tile);
  });
  app.append(reviewCard("Week " + d.week + " Review" + (d.dates ? " · " + d.dates : "") + (d.auto ? " · auto-built" : ""), d.sources));
  app.append(top);
  const take = reviewCard("Weekly takeaways");
  const ul = document.createElement("ul");
  (d.takeaways || []).forEach(t => { const li = document.createElement("li"); li.textContent = t; ul.append(li); });
  take.append(ul);
  app.append(take);
  const imp = reviewCard("What needs to improve, and what changed");
  (d.improvements || []).forEach(x => { const p = document.createElement("p"); p.className = "meta"; p.innerHTML = "<b></b> "; p.firstChild.textContent = x.what + ":"; p.append(document.createTextNode(x.done)); imp.append(p); });
  app.append(imp);
  const botn = reviewCard("Bets of the Night (as published)");
  d.botn.forEach(x => {
    const p = document.createElement("p");
    p.className = resultClass(x.result);
    const clv = !x.clv ? "CLV n/a (no later capture)" : x.clv.type === "price" ? "CLV " + (x.clv.pts > 0 ? "+" : "") + x.clv.pts + " pts (last capture " + american(x.clv.close_price) + ")" : "line moved " + x.clv.line_move;
    p.textContent = (x.superseded ? "REPLACED (not counted)  " : x.result.toUpperCase() + "  ") + legText(x) + " " + american(x.price) + " · " + x.stake + "u · actual " + (x.actual == null ? "—" : x.actual) + (x.superseded ? "" : " · " + units(x.units_staked) + " · " + clv) + " · posted " + ctTime(x.published);
    if (x.superseded) p.style.opacity = "0.55";
    botn.append(p);
  });
  app.append(botn);
  const potn = reviewCard("Parlays of the Night (as published)");
  d.potn.forEach(x => {
    const p = document.createElement("p");
    p.className = resultClass(x.result);
    p.textContent = x.result.toUpperCase() + "  " + american(x.price) + " · " + x.stake + "u · " + units(x.units_staked) + " · posted " + ctTime(x.published);
    potn.append(p);
    x.legs.forEach(l => { const q = document.createElement("p"); q.className = "meta " + resultClass(l.result); q.textContent = "   " + (l.result === "win" ? "✓ " : "✗ ") + legText(l) + " · actual " + (l.actual == null ? "—" : l.actual); potn.append(q); });
  });
  (d.journal || []).forEach(x => {
    const p = document.createElement("p");
    p.className = resultClass(x.result);
    p.textContent = x.result.toUpperCase() + "  " + (x.label || "Journal parlay") + ": " + x.legs.map(l => legText(l) + " (" + l.actual + ")").join(" + ") + ". " + (x.note || "");
    potn.append(p);
  });
  app.append(potn);
  if (d.pow && d.pow.length) {
    const pw = reviewCard("War Room Picks of the Week (as published)");
    d.pow.forEach(x => { const p = document.createElement("p"); p.className = resultClass(x.result); p.textContent = (x.superseded ? "REPLACED (not counted)  " : x.result.toUpperCase() + "  ") + x.persona + ": " + legText(x) + " " + american(x.price) + " · actual " + (x.actual == null ? "—" : x.actual) + (x.superseded ? "" : " · " + units(x.units_flat) + " at 1u") + " · posted " + ctTime(x.published); if (x.superseded) p.style.opacity = "0.55"; pw.append(p); });
    app.append(pw);
  }
  if (h.ticket && d.ticket && d.ticket.length) {
    const tk = reviewCard("Your " + h.ticket.legs + "-leg ticket", h.ticket.hit + " of " + h.ticket.legs + " legs hit · " + h.ticket.result.toUpperCase() + ". Price and stake weren't saved, so no units.");
    d.ticket.forEach(l => { const p = document.createElement("p"); p.className = resultClass(l.result); p.textContent = (l.result === "win" ? "✓ " : "✗ ") + l.player + " " + (l.leg || "") + " · had " + (l.actual == null ? "—" : l.actual) + " · " + (l.game || ""); tk.append(p); });
    app.append(tk);
  }
  const fac = reviewCard("Sim factors: keep, reweight, or drop");
  (d.factors || []).forEach(f => {
    const p = document.createElement("p"); p.className = "meta"; p.innerHTML = "<b></b> ";
    p.firstChild.textContent = f.factor + " → " + f.verdict + ".";
    p.append(document.createTextNode(" " + f.numbers + " " + f.why));
    fac.append(p);
  });
  app.append(fac);
  const bars = reviewCard("Sim hit % vs actual by confidence band (board)");
  (d.buckets || []).forEach(b => {
    const line = document.createElement("div"); line.className = "bar";
    const pred = document.createElement("i"); pred.className = "pred"; pred.style.width = Math.round(b.pred * 160) + "px";
    const act = document.createElement("i"); act.className = "act"; act.style.width = Math.round(b.hit * 160) + "px";
    const lab = document.createElement("span"); lab.textContent = b.band + " · n " + b.n + " · sim " + Math.round(b.pred * 100) + "% · actual " + Math.round(b.hit * 100) + "% · " + units(b.units);
    line.append(pred, act, lab); bars.append(line);
  });
  const legend = document.createElement("p"); legend.className = "meta"; legend.textContent = "Cyan is the sim. Gold is what happened.";
  bars.append(legend);
  app.append(bars);
  const t = document.createElement("table"); t.className = "box season";
  const cap = document.createElement("caption"); cap.textContent = "Board by market: sim vs line"; t.append(cap);
  const head = document.createElement("tr");
  ["Market", "Record", "Hit", "Units", "MAE sim", "MAE line", "Sim bias", "Brier sim"].forEach(x => { const th = document.createElement("th"); th.textContent = x; head.append(th); });
  t.append(head);
  Object.entries(Object.assign({}, d.by_stat, { "all overs": d.by_side.over, "all unders": d.by_side.under })).forEach(([k, r]) => {
    if (!r) return;
    const tr = document.createElement("tr");
    [k, r.wins + "-" + r.losses, Math.round(r.hit * 1000) / 10 + "%", units(r.units), r.mae_sim, r.mae_line, r.bias_sim, r.brier_sim].forEach(v => { const td = document.createElement("td"); td.textContent = v; tr.append(td); });
    t.append(tr);
  });
  const wrap = document.createElement("div"); wrap.className = "table-scroll"; wrap.append(t); app.append(wrap);
  const gaps = reviewCard("Gaps (marked, not guessed)");
  const ul2 = document.createElement("ul");
  d.gaps.forEach(g => { const li = document.createElement("li"); li.textContent = g; ul2.append(li); });
  gaps.append(ul2);
  app.append(gaps);
  const games2 = reviewCard("Final scores (ESPN)", Object.entries(d.games).map(([k, g]) => g.away + " " + g.away_score + " – " + g.home_score + " " + g.home).join(" · "));
  app.append(games2);
}

function renderReviewV1(app) {
  if (!state.review) {
    const note = document.createElement("p");
    note.className = "meta";
    note.textContent = "Loading the last graded week…";
    app.append(note);
    if (!state.reviewLoading) {
      state.reviewLoading = true;
      fetch("data/week-2026-09-review.json", { cache: "no-store" }).then(res => res.json()).then(data => {
        state.review = data;
        state.reviewLoading = false;
        render();
      }).catch(err => {
        state.reviewLoading = false;
        note.textContent = String(err);
      });
    }
    return;
  }
  const data = state.review;
  const s = data.summary.graded;
  const head = document.createElement("article");
  head.className = "slip";
  head.innerHTML = "<strong>Week 9 finished " + s.wins + "-" + s.losses + "</strong>"
    + "<p class='meta'>1 unit risk at the posted American price. " + s.units + " units, " + Math.round(s.roi * 1000) / 10 + "% ROI. "
    + "Flat −110 on the same sides would have been " + data.summary.flat_110_units + " units. "
    + "Voids " + data.summary.voids + " (player not in the ESPN box score). Pushes " + data.summary.pushes + ".</p>"
    + "<p class='meta'>" + data.summary.mnf_note + " " + data.summary.madrid_note + "</p>"
    + "<p class='meta'>" + data.summary.clv_note + "</p>";
  app.append(head);
  renderWarRoomGrade(app);
  renderModelLab(app);
  const change = document.createElement("article");
  change.className = "slip";
  const cal = data.calibration[0];
  change.innerHTML = "<strong>What changed for next week</strong><p class='meta'>" + cal.change + " " + cal.week9_evidence + " " + cal.not_changed + "</p>";
  app.append(change);
  data.lessons.forEach(text => {
    const p = document.createElement("p");
    p.className = "meta";
    p.textContent = text;
    app.append(p);
  });
  const bars = document.createElement("article");
  bars.className = "slip";
  bars.innerHTML = "<strong>Sim hit% vs actual, by the edge we showed</strong>";
  Object.keys(data.by_bucket).forEach(key => {
    const row = data.by_bucket[key];
    if (!row.n) return;
    const line = document.createElement("div");
    line.className = "bar";
    const pred = document.createElement("i");
    pred.className = "pred";
    pred.style.width = Math.round((row.pred || 0) * 160) + "px";
    const act = document.createElement("i");
    act.className = "act";
    act.style.width = Math.round(row.hit * 160) + "px";
    const lab = document.createElement("span");
    lab.textContent = key + "% EV  sim " + Math.round((row.pred || 0) * 100) + "%  actual " + Math.round(row.hit * 100) + "%  " + row.units + "u";
    line.append(pred, act, lab);
    bars.append(line);
  });
  const legend = document.createElement("p");
  legend.className = "meta";
  legend.textContent = "Cyan is the sim. Gold is what happened.";
  bars.append(legend);
  app.append(bars);
  app.append(metricTable("By market", data.by_market));
  app.append(metricTable("By book and position", Object.assign({}, data.by_book, data.by_pos)));
  const lists = document.createElement("article");
  lists.className = "slip";
  lists.innerHTML = "<strong>Lists sent on Sunday</strong>";
  [["7:05 AM top 5", data.lists.run50_0705], ["10:37 AM top 5", data.lists.run51_1037], ["Bears–Bucs parlay", data.lists.sgp_bears_bucs]].forEach(([title, pack]) => {
    const h = document.createElement("p");
    h.className = "meta";
    h.textContent = title + ". " + pack.note;
    lists.append(h);
    pack.legs.forEach(leg => {
      const line = document.createElement("p");
      line.className = leg.result === "hit" ? "hit" : leg.result === "miss" ? "miss" : "void";
      line.textContent = leg.result.toUpperCase() + "  " + leg.book + " " + leg.player + " " + leg.side + " " + leg.line + " " + (leg.odds > 0 ? "+" + leg.odds : leg.odds)
        + "  actual " + (leg.actual == null ? "—" : leg.actual) + (leg.detail ? "  " + leg.detail : "");
      lists.append(line);
    });
  });
  app.append(lists);
  data.games.forEach(game => {
    const card = document.createElement("article");
    card.className = "slip";
    const rec = game.record || {};
    card.innerHTML = "<strong>" + game.id + "  " + game.away_score + "–" + game.home_score + "</strong>"
      + "<p class='meta'>Implied " + (game.implied ? game.implied.join("–") : "—") + " · total " + (game.total ?? "—")
      + " · board " + (rec.wins || 0) + "-" + (rec.losses || 0) + " " + (rec.units || 0) + "u</p>"
      + "<p class='meta'>" + game.why + "</p>";
    (game.misses || []).forEach(row => {
      const p = document.createElement("p");
      p.className = "miss";
      p.textContent = "Miss  " + row.player + " " + row.side + " " + row.stat.replace("_", " ") + " " + row.line + "  sim " + row.mean + "  actual " + row.actual + "  " + row.units + "u";
      card.append(p);
    });
    app.append(card);
  });
  const search = document.createElement("input");
  search.placeholder = "Search a player";
  search.value = state.reviewQuery || "";
  search.oninput = () => { state.reviewQuery = search.value; drawRows(); };
  app.append(search);
  const wrap = document.createElement("div");
  wrap.className = "review-scroll";
  const table = document.createElement("table");
  table.className = "review-table";
  wrap.append(table);
  app.append(wrap);
  function drawRows() {
    const q = (state.reviewQuery || "").toLowerCase();
    const shown = data.rows.filter(row => !q || row.player.toLowerCase().includes(q) || row.team.toLowerCase().includes(q) || row.game.toLowerCase().includes(q));
    table.innerHTML = "<thead><tr><th>Player</th><th>Market</th><th>Side</th><th>Line</th><th>Price</th><th>Sim</th><th>Actual</th><th>Result</th><th>EV</th><th>Units</th></tr></thead>";
    const body = document.createElement("tbody");
    shown.slice(0, 400).forEach(row => {
      const tr = document.createElement("tr");
      tr.className = row.result;
      const price = row.odds == null ? "—" : (row.odds > 0 ? "+" + row.odds : String(row.odds));
      [row.player, row.stat, row.side, row.line, price, row.mean, row.actual == null ? "—" : row.actual, row.result, row.ev == null ? "—" : Math.round(row.ev * 1000) / 10 + "%", row.units == null ? "—" : row.units]
        .forEach(value => { const td = document.createElement("td"); td.textContent = value; tr.append(td); });
      body.append(tr);
    });
    table.append(body);
  }
  drawRows();
}

function renderWarRoomGrade(app) {
  if (!state.warBacktest && !state.warBacktestLoading) {
    state.warBacktestLoading = true;
    fetch("data/warroom-backtest.json", { cache: "no-store" }).then(res => res.ok ? res.json() : null).then(data => {
      state.warBacktest = data;
      state.warBacktestLoading = false;
      if (state.tab === "review") render();
    }).catch(() => { state.warBacktestLoading = false; });
  }
  const data = state.warBacktest;
  if (!data) return;
  const card = document.createElement("article");
  card.className = "slip";
  card.innerHTML = "<strong>War Room vs the plain sim</strong><p class='meta'>" + data.note + "</p>"
    + "<p class='meta'>Plain sim " + data.plain_sim.wins + "-" + data.plain_sim.losses + ", " + data.plain_sim.units + "u, ROI "
    + Math.round(data.plain_sim.roi * 1000) / 10 + "%. War Room " + data.war_room.wins + "-" + data.war_room.losses + ", "
    + data.war_room.units + "u, ROI " + Math.round((data.war_room.roi || 0) * 1000) / 10
    + "%. Hit " + Math.round((data.war_room.hit || 0) * 1000) / 10 + "%. CLV " + (data.war_room.clv == null ? "not tracked yet" : data.war_room.clv) + ".</p>";
  const parlays = data.parlays;
  if (parlays && parlays.desk) {
    const line = document.createElement("p");
    line.className = "meta";
    const naive = parlays.naive_stack || {};
    line.textContent = "Parlay desk " + parlays.desk.wins + "-" + parlays.desk.losses + ", " + parlays.desk.units
      + "u. Naive stack " + (naive.wins || 0) + "-" + (naive.losses || 0) + ", " + (naive.units || 0) + "u. " + (parlays.note || "");
    card.append(line);
  }
  app.append(card);
}

function metricTable(title, map) {
  const card = document.createElement("article");
  card.className = "slip";
  card.innerHTML = "<strong>" + title + "</strong>";
  const table = document.createElement("table");
  table.className = "review-table";
  table.innerHTML = "<thead><tr><th></th><th>Record</th><th>Hit</th><th>Units</th><th>MAE</th><th>Bias</th></tr></thead>";
  const body = document.createElement("tbody");
  Object.keys(map).forEach(key => {
    const row = map[key];
    if (!row || !row.n) return;
    const tr = document.createElement("tr");
    [key, row.wins + "-" + row.losses, Math.round(row.hit * 100) + "%", row.units, row.mae == null ? "—" : row.mae, row.bias == null ? "—" : row.bias]
      .forEach(value => { const td = document.createElement("td"); td.textContent = value; tr.append(td); });
    body.append(tr);
  });
  table.append(body);
  card.append(table);
  return card;
}

async function load(force) {
  const stamp = force ? "?t=" + Date.now() : "";
  const latest = await fetch("data/latest.json" + stamp, { cache: force ? "no-store" : "default" });
  if (!latest.ok) throw new Error("latest.json " + latest.status);
  state.meta = await latest.json();
  const week = await fetch("data/" + state.meta.file + stamp, { cache: force ? "no-store" : "default" });
  if (!week.ok) throw new Error(state.meta.file + " " + week.status);
  state.data = await week.json();
  const cache = await caches.open("kong-data");
  cache.put("data/latest.json", new Response(JSON.stringify(state.meta)));
  cache.put("data/" + state.meta.file, new Response(JSON.stringify(state.data)));
  await loadLockerRoom(force);
  await loadRefs(force);
  await loadModel48(force);
  await loadTeamStats(force);
}

async function loadTeamStats(force) {
  const stamp = force ? "?t=" + Date.now() : "";
  try {
    const res = await fetch("data/team-stats.json" + stamp, { cache: force ? "no-store" : "default" });
    state.teamStats = res.ok ? await res.json() : null;
  } catch (err) {
    state.teamStats = null;
  }
}

async function loadLockerRoom(force) {
  const stamp = force ? "?t=" + Date.now() : "";
  const opts = { cache: force ? "no-store" : "default" };
  try {
    const res = await fetch("data/locker-room.json" + stamp, opts);
    state.locker = res.ok ? await res.json() : { teams: {}, status: "missing" };
  } catch (err) {
    state.locker = { teams: {}, status: "missing" };
  }
  try {
    const xres = await fetch("data/beat-x.json" + stamp, opts);
    if (xres.ok) mergeBeatX(await xres.json());
  } catch (err) {}
  stampLockerOnData();
}

async function loadRefs(force) {
  const stamp = force ? "?t=" + Date.now() : "";
  try {
    const res = await fetch("data/referees.json" + stamp, { cache: force ? "no-store" : "default" });
    state.refs = res.ok ? await res.json() : { refs: [], assignments: [], status: "missing" };
  } catch (err) {
    state.refs = { refs: [], assignments: [], status: "missing" };
  }
}

function mergeBeatX(beatx) {
  if (!beatx || !state.locker) return;
  state.locker.teams = state.locker.teams || {};
  if (beatx.updated_ct) state.locker.beat_x_ct = beatx.updated_ct;
  const incoming = beatx.teams || {};
  Object.keys(incoming).forEach(abbr => {
    const key = String(abbr || "").toUpperCase().replace("WAS", "WSH");
    const posts = incoming[abbr] || [];
    const team = state.locker.teams[key] || (state.locker.teams[key] = { abbr: key, name: key, items: [], item_count: 0, status: "no_fresh_chatter" });
    const seen = new Set((team.items || []).map(item => item.source_url || item.id || ""));
    posts.forEach(post => {
      const url = post.url || post.source_url || "";
      const text = post.text || post.headline || "";
      const id = post.id || url || text.slice(0, 40);
      if ((url && seen.has(url)) || (id && seen.has(id))) return;
      const handle = String(post.handle || "beat").replace(/^@/, "");
      const item = {
        team: key,
        player: (post.players && post.players[0]) || post.player || null,
        headline: text.slice(0, 180),
        summary: text.slice(0, 400),
        body: text.slice(0, 1800),
        source: "@" + handle,
        source_url: url,
        published_at: post.published_at || null,
        published_ct: post.published_ct || null,
        kind: "beat",
        channel: "x",
        score: Number(post.score || 0),
        impact: post.impact || "",
        id: id
      };
      team.items = team.items || [];
      team.items.push(item);
      if (url) seen.add(url);
      if (id) seen.add(id);
    });
    team.items.sort((a, b) => String(b.published_at || "").localeCompare(String(a.published_at || "")));
    team.item_count = (team.items || []).length;
    if (team.item_count) team.status = "fresh";
  });
}

function lockerMatches(item, filter) {
  if (!filter || filter === "all") return true;
  const channel = item.channel || "";
  const kind = item.kind || "";
  const source = String(item.source || "");
  const headline = String(item.headline || "");
  if (filter === "x") return channel === "x" || source.charAt(0) === "@";
  if (filter === "injury") return channel === "injury" || /injur/i.test(source) || /\b(injury|questionable|doubtful|limited|inactive|ruled out)\b/i.test(headline);
  if (filter === "presser") return kind === "presser" || !!item.presser || channel === "presser";
  if (filter === "practice") return kind === "practice" || channel === "practice";
  if (filter === "beat") return (kind === "beat" || kind === "usage" || kind === "gameplan") && channel !== "x" && source.charAt(0) !== "@";
  return true;
}

function stampLockerOnData() {
  const impacts = (state.locker && state.locker.impacts) || {};
  const attach = (player, team) => {
    if (!player || !player.name) return;
    const key = normPerson(player.name) + "|" + String(team || player.team || "").toUpperCase().replace("WAS", "WSH");
    const alt = normPerson(player.name);
    const row = impacts[key] || impacts[alt];
    if (row) player.locker_room = row;
  };
  (state.data && state.data.players || []).forEach(player => attach(player, player.team));
  (state.data && state.data.games || []).forEach(game => {
    const engine = game.engine || {};
    ["home", "away"].forEach(side => {
      const blob = engine[side] || {};
      (blob.players || []).forEach(player => attach(player, blob.team || player.team));
    });
  });
}

function lockerTitle() {
  if (state.lockerTeam) {
    const team = lockerTeam(state.lockerTeam);
    return team && team.name ? team.name : state.lockerTeam;
  }
  return "Locker Room";
}

function lockerTeam(abbr) {
  const key = String(abbr || "").toUpperCase().replace("WAS", "WSH");
  const teams = (state.locker && state.locker.teams) || {};
  return teams[key] || { abbr: key, name: key, status: "no_fresh_chatter", items: [], item_count: 0 };
}

function slateTeams() {
  const found = new Set();
  (state.data && state.data.games || []).forEach(game => {
    if (game.away) found.add(String(game.away).toUpperCase().replace("WAS", "WSH"));
    if (game.home) found.add(String(game.home).toUpperCase().replace("WAS", "WSH"));
  });
  return found;
}

function refsTitle() {
  if (state.refName) return state.refName;
  return "Refs";
}

function loadRefsIfNeeded() {
  if (state.refs || state.refsLoading) return;
  state.refsLoading = true;
  loadRefs(true).then(() => { state.refsLoading = false; render(); });
}

function refProfile(name) {
  const list = (state.refs && state.refs.refs) || [];
  return list.find(row => row.name === name) || null;
}

function fmtPct(value, digits) {
  if (value == null || Number.isNaN(Number(value))) return "—";
  return (Math.round(Number(value) * 1000) / 10).toFixed(digits == null ? 1 : digits) + "%";
}

function fmtNum(value, digits) {
  if (value == null || Number.isNaN(Number(value))) return "—";
  const n = Number(value);
  const text = n.toFixed(digits == null ? 1 : digits);
  return (n > 0 && digits !== 0 ? "" : "") + text;
}

function fmtSigned(value, digits, suffix) {
  if (value == null || Number.isNaN(Number(value))) return "—";
  const n = Number(value);
  const sign = n > 0 ? "+" : "";
  return sign + n.toFixed(digits == null ? 1 : digits) + (suffix || "");
}

/* ---------- v48 model layer: key numbers, practice grades, team EPA, alt ladders ---------- */
async function loadModel48(force) {
  const stamp = force ? "?t=" + Date.now() : "";
  try {
    const res = await fetch("data/model-v48.json" + stamp, { cache: force ? "no-store" : "default" });
    state.m48 = res.ok ? await res.json() : null;
  } catch (err) {
    state.m48 = null;
  }
  stampPracticeOnData();
}

function m48Key(name, team) {
  const n = String(name || "").toLowerCase().replace(/[^a-z ]/g, "").replace(/\b(jr|sr|ii|iii|iv|v)\b/g, "").split(/\s+/).filter(Boolean).join(" ");
  const fix = { LA: "LAR", WSH: "WAS", JAC: "JAX", OAK: "LV", SD: "LAC" };
  const t = String(team || "").toUpperCase();
  return n + "|" + (fix[t] || t);
}

function stampPracticeOnData() {
  const rows = state.m48 && state.m48.practice && state.m48.practice.players;
  if (!rows || !state.data) return;
  (state.data.players || []).forEach(player => {
    if (!player.practice) {
      const hit = rows[m48Key(player.name, player.team)];
      if (hit) player.practice = hit;
    }
  });
}

function practiceText(p) {
  if (!p || !p.status) return "";
  const trend = (p.trend || []).join("→");
  return p.status + (p.practice ? " · " + (trend || p.practice) : "") + " · plays " + Math.round((p.play_prob || 0) * 100) + "%"
    + (p.status === "Questionable" && p.snap_mult < 0.999 ? " · snaps ×" + p.snap_mult.toFixed(2) : "");
}

function m48Band(value, bands) {
  for (const row of bands || []) if (value >= row[0] && value <= row[1]) return row[2];
  return null;
}

function halfPointMath(p, kind) {
  /* kind "pw" = push becomes win (integer line); "lp" = loss becomes push (half line). Base is a 50/50 line. */
  let w, l;
  if (kind === "pw") { w = (1 + p) / 2; l = (1 - p) / 2; } else { w = 0.5; l = 0.5 - p; }
  const breakeven = l > 0 ? -Math.round(100 * w / l) : null;
  const base = kind === "pw" ? ((1 - p) / 2) * (100 / 110) - (1 - p) / 2 : 0.5 * (100 / 110) - 0.5;
  const ev120 = w * (100 / 120) - l;
  return { breakeven: breakeven, gain: Math.round((ev120 - base) * 1000) / 10 };
}

function keyNumberRows(game) {
  const kn = state.m48 && state.m48.key_numbers;
  if (!kn || game.home_spread == null) return null;
  const s = Math.abs(+game.home_spread);
  const fav = +game.home_spread < 0 ? game.home : game.away;
  const dog = fav === game.home ? game.away : game.home;
  const band = kn.margin[m48Band(s, kn.bands)] || {};
  const favP = band.fav || {};
  const out = [];
  const whole = Math.abs(s - Math.round(s)) < 1e-9;
  if (s > 0) {
    const favNum = whole ? s : Math.floor(s);
    const pFav = +(favP[String(favNum)] || 0);
    const mf = halfPointMath(pFav, whole ? "pw" : "lp");
    out.push({ side: fav + " -" + s + " → -" + (s - 0.5), num: favNum, p: pFav, be: mf.breakeven, gain: mf.gain });
    const dogNum = whole ? s : Math.ceil(s);
    const pDog = +(favP[String(dogNum)] || 0);
    const md = halfPointMath(pDog, whole ? "pw" : "lp");
    out.push({ side: dog + " +" + s + " → +" + (s + 0.5), num: dogNum, p: pDog, be: md.breakeven, gain: md.gain });
  }
  if (game.total != null) {
    const t = +game.total;
    const tb = kn.totals[m48Band(t, kn.total_bands)] || {};
    const tw = Math.abs(t - Math.round(t)) < 1e-9;
    const overNum = tw ? t : Math.ceil(t) - 1;
    const pO = +((tb.p || {})[String(overNum)] || 0);
    const mo = halfPointMath(pO, tw ? "pw" : "lp");
    out.push({ side: "Over " + t + " → " + (t - 0.5), num: overNum, p: pO, be: mo.breakeven, gain: mo.gain, total: true });
  }
  out.forEach(row => {
    const key = !row.total && (row.num === 3 || row.num === 7);
    row.verdict = row.total ? (row.gain > 0 ? "Info: small edge, thin sample" : "Info: totals pushes are thin")
      : (key && row.gain > 0 ? "BUY if it costs -120 or less" : "Skip: not worth the juice");
  });
  return out;
}

function keyNumbersEl(game, open) {
  const rows = keyNumberRows(game);
  if (!rows || !rows.length) return null;
  const box = document.createElement("details");
  box.className = "bp-game";
  if (open) box.open = true;
  const sum = document.createElement("summary");
  const best = rows.find(row => row.verdict.indexOf("BUY") === 0);
  sum.textContent = "🔑 Key numbers" + (best ? " · buy the hook: " + best.side.split(" →")[0] : "");
  box.append(sum);
  box.onclick = (event) => event.stopPropagation();
  const table = document.createElement("table");
  table.className = "vs-log";
  table.innerHTML = "<tr><th>Half-point</th><th>Lands on #</th><th>Pure break-even</th><th>Buy at -120 vs -110</th><th>Call</th></tr>";
  rows.forEach(row => {
    const tr = document.createElement("tr");
    tr.innerHTML = "<td>" + row.side + "</td><td>" + row.num + " (" + (row.p * 100).toFixed(1) + "%)</td><td>" + (row.be == null ? "—" : row.be)
      + "</td><td>" + (row.gain > 0 ? "+" : "") + row.gain + "¢</td><td>" + row.verdict + "</td>";
    table.append(tr);
  });
  box.append(table);
  const bt = (state.m48.key_numbers.backtest || {}).half_point_backtest || {};
  const n3 = bt["onto/off 3"], n7 = bt["onto/off 7"], other = bt["other numbers"];
  const note = document.createElement("p");
  note.className = "meta";
  note.textContent = "Backtest 2022-26 (fit 2015-21): buying onto/off 3 at -120 moved ROI " + (n3 ? (n3["roi_base_-110"] * 100).toFixed(1) + "% → " + (n3["roi_buy_-120"] * 100).toFixed(1) + "%" : "—")
    + "; 7: " + (n7 ? (n7["roi_base_-110"] * 100).toFixed(1) + "% → " + (n7["roi_buy_-120"] * 100).toFixed(1) + "%" : "—")
    + "; other numbers got worse (" + (other ? (other["roi_buy_-120"] * 100).toFixed(1) + "%" : "—") + "). Pure break-even = price where the bought line is +EV on its own; the next column is cents per $1 gained vs just laying -110.";
  box.append(note);
  return box;
}

function rankText(r) { return r == null ? "" : " (#" + r + ")"; }

function m48Team(code) {
  return ({ LA: "LAR", WSH: "WAS", JAC: "JAX" })[code] || code;
}

function qbNamesMatch(left, right) {
  const norm = s => String(s || "").toLowerCase().replace(/[^a-z ]/g, " ").replace(/\b(jr|sr|ii|iii|iv|v)\b/g, " ").replace(/\s+/g, " ").trim();
  if (!left || !right) return false;
  if (norm(left) === norm(right)) return true;
  const parts = s => {
    const bits = String(s || "").toLowerCase().replace(/[^a-z. ]/g, " ").replace(/\b(jr|sr|ii|iii|iv|v)\b/g, " ").replace(/\./g, " ").split(/\s+/).filter(Boolean);
    return bits.length ? [bits.slice(0, -1).join(""), bits[bits.length - 1]] : ["", ""];
  };
  const [fa, la] = parts(left), [fb, lb] = parts(right);
  if (!la || la !== lb) return false;
  if (fa && fb && (fa === fb || fa.startsWith(fb) || fb.startsWith(fa))) return true;
  return !!(fa && fb && fa[0] === fb[0]);
}

function weekQb1Name(team) {
  const code = m48Team(team);
  const players = (state.data && state.data.players) || [];
  const hit = players.find(p => p.qb1 && p.pos === "QB" && m48Team(p.team) === code);
  return hit ? hit.name : null;
}

function teamQb(teamCode, block) {
  const starter = weekQb1Name(teamCode) || (block && block.qb1 && block.qb1.name) || null;
  const listed = (block && block.qbs) || [];
  const fromField = block && block.qb1 && (!starter || qbNamesMatch(block.qb1.name, starter)) ? block.qb1 : null;
  const hit = (fromField && (fromField.dropbacks || fromField.epa_db != null || fromField.cpoe != null))
    ? fromField
    : (starter ? listed.find(q => qbNamesMatch(q.name, starter)) : null);
  if (starter) {
    const n = (hit && hit.dropbacks) || 0;
    const small = !!(hit && hit.small_sample) || n < 60;
    const note = (hit && hit.sample_note) || (n <= 0 ? "No 2026 dropbacks on this team yet" : (small ? ("Small sample: " + n + " dropbacks") : null));
    return { name: starter, epa_db: hit && hit.epa_db, sr: hit && hit.sr, cpoe: hit && hit.cpoe, pressure_rate: hit && hit.pressure_rate, dropbacks: n, small_sample: small, sample_note: note };
  }
  return fromField || {};
}

function qbLabel(q) {
  if (!q || !q.name) return "—";
  if (q.small_sample) return q.name + (q.dropbacks ? " (" + q.dropbacks + " snaps)" : " (no 2026 snaps)");
  return q.name;
}

function qbCpoe(q) {
  if (!q || q.cpoe == null) return "—";
  return (q.cpoe > 0 ? "+" : "") + q.cpoe;
}

function teamMetricsEl(game) {
  const teams = state.m48 && state.m48.epa && state.m48.epa.teams;
  if (!teams) return null;
  const a = teams[m48Team(game.away)], h = teams[m48Team(game.home)];
  if (!a || !h) return null;
  const card = document.createElement("article");
  card.className = "slip";
  const f = v => v == null ? "—" : (v > 0 ? "+" : "") + v.toFixed(2);
  const pct = v => v == null ? "—" : (v * 100).toFixed(1) + "%";
  const qa = teamQb(game.away, a), qh = teamQb(game.home, h);
  const rows = [
    ["Off EPA/dropback", f(a.off && a.off.epa_db) + rankText(a.off && a.off.epa_db_rank), f(h.off && h.off.epa_db) + rankText(h.off && h.off.epa_db_rank)],
    ["Off EPA/rush", f(a.off && a.off.epa_rush) + rankText(a.off && a.off.epa_rush_rank), f(h.off && h.off.epa_rush) + rankText(h.off && h.off.epa_rush_rank)],
    ["Off success rate", pct(a.off && a.off.sr) + rankText(a.off && a.off.sr_rank), pct(h.off && h.off.sr) + rankText(h.off && h.off.sr_rank)],
    ["Def EPA/dropback", f(a.def && a.def.epa_db) + rankText(a.def && a.def.epa_db_rank), f(h.def && h.def.epa_db) + rankText(h.def && h.def.epa_db_rank)],
    ["Def EPA/rush", f(a.def && a.def.epa_rush) + rankText(a.def && a.def.epa_rush_rank), f(h.def && h.def.epa_rush) + rankText(h.def && h.def.epa_rush_rank)],
    ["Def success rate", pct(a.def && a.def.sr) + rankText(a.def && a.def.sr_rank), pct(h.def && h.def.sr) + rankText(h.def && h.def.sr_rank)],
    ["Pressure rate (D)", pct(a.pressure_rate) + rankText(a.pressure_rate_rank), pct(h.pressure_rate) + rankText(h.pressure_rate_rank)],
    ["Pressure allowed (O)", pct(a.pressure_allowed) + rankText(a.pressure_allowed_rank), pct(h.pressure_allowed) + rankText(h.pressure_allowed_rank)],
    ["QB", qbLabel(qa), qbLabel(qh)],
    ["QB EPA/play", f(qa.epa_db), f(qh.epa_db)],
    ["QB success rate", pct(qa.sr), pct(qh.sr)],
    ["QB CPOE", qbCpoe(qa), qbCpoe(qh)],
    ["QB pressured", pct(qa.pressure_rate), pct(qh.pressure_rate)],
  ];
  const table = document.createElement("table");
  table.className = "vs-log";
  table.innerHTML = "<tr><th>Advanced (non-garbage)</th><th>" + game.away + "</th><th>" + game.home + "</th></tr>"
    + rows.map(r => "<tr><td>" + r[0] + "</td><td>" + r[1] + "</td><td>" + r[2] + "</td></tr>").join("");
  markSection(card, "sec-metrics");
  const title = document.createElement("strong");
  title.textContent = "📊 EPA, success rate, CPOE, pressure";
  const note = document.createElement("p");
  note.className = "meta";
  const sample = [qa, qh].filter(q => q && q.small_sample && q.sample_note).map(q => q.name + ": " + q.sample_note).join(" · ");
  note.textContent = "QB rows use this week's verified starters and their 2026 dropbacks on the current team only. Ranks 1 = best. Info only: out of sample (2023-26) these did not beat closing spreads or totals, so they do not move the sim. Garbage time (Q4, win prob under 5% or over 95%) is filtered out."
    + (sample ? " " + sample + "." : "");
  card.append(title, table, note);
  const keys = keyNumbersEl(game, true);
  if (keys) card.append(keys);
  return card;
}

function altLadderEl(stat, block) {
  const rungs = { receptions: [2, 3, 4, 5, 6, 7], rec_yds: [25, 40, 50, 60, 75, 100], rush_yds: [25, 40, 50, 60, 75, 100], pass_yds: [175, 200, 225, 250, 275, 300], rush_rec_yds: [50, 60, 75, 100, 125], completions: [15, 18, 20, 22, 25], pass_att: [25, 30, 35, 40], rush_att: [8, 10, 12, 15, 18, 20] }[stat];
  if (!rungs || !block || !block.q) return null;
  const wrap = document.createElement("div");
  wrap.className = "pills-inline";
  const label = document.createElement("span");
  label.className = "meta";
  label.textContent = "Alt overs (skewed sim): ";
  wrap.append(label);
  rungs.forEach(rung => {
    const p = probs(block.q, rung - 0.5).over;
    if (p < 0.03 || p > 0.97) return;
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.textContent = rung + "+ " + Math.round(p * 100) + "% (" + priceText(fairAmerican(p, 0)) + ")";
    wrap.append(chip);
  });
  return wrap;
}

function m48Strip() {
  const m = state.m48;
  if (!m) return null;
  const card = document.createElement("article");
  card.className = "slip refs-verdict info";
  const sk = (m.skew && m.skew.backtest && m.skew.backtest.overall) || {};
  const pr = (m.practice && m.practice.backtest && m.practice.backtest.test_play) || {};
  const lines = [
    "<strong>Model v48</strong>",
    "Skewed props (NB counts, gamma yards): ADOPTED. Out of sample 2024-26 log loss " + (sk.current ? sk.current.logloss : "—") + " → " + (sk.skewed ? sk.skewed.logloss : "—") + ", calibration error " + (sk.current ? (sk.current.ece * 100).toFixed(1) : "—") + "% → " + (sk.skewed ? (sk.skewed.ece * 100).toFixed(1) : "—") + "%.",
    "Practice grades: ADOPTED for Questionable tags. Play/no-play Brier " + (pr.current_brier || "—") + " → " + (pr.graded_brier || "—") + ".",
    "Key numbers: ADOPTED as card guidance. Buy onto/off 3 and 7 only.",
    "Garbage-time filter and EPA/CPOE/pressure: INFO ONLY. No out-of-sample gain.",
  ];
  card.innerHTML = lines.map((line, i) => i === 0 ? line : "<p class='meta'>" + line + "</p>").join("");
  const q = Object.values((m.practice && m.practice.players) || {}).filter(p => p.status === "Questionable" && ["QB", "RB", "WR", "TE"].indexOf(p.pos) >= 0);
  if (q.length) {
    const p = document.createElement("p");
    p.className = "meta";
    p.textContent = "Questionable skill players: " + q.slice(0, 14).map(row => row.name + " " + row.team + " (" + (row.practice || "—") + ", " + Math.round(row.play_prob * 100) + "%)").join(" · ");
    card.append(p);
  }
  return card;
}

function refsWarStrip(data) {
  const block = (data && data.refs) || (state.refs || {});
  const games = block.assignments || (state.refs && state.refs.assignments) || [];
  if (!games.length && !block.note && !(state.refs && state.refs.sim_note)) return null;
  const card = document.createElement("article");
  card.className = "slip refs-verdict info";
  const feeds = block.feeds_sim || (state.refs && state.refs.feeds_sim);
  const verdict = feeds ? "In the sim, capped at ±2%" : "Info only. Not in the sim.";
  const note = block.note || (state.refs && state.refs.sim_note) || "";
  const remaining = games.filter(row => row.status !== "post" && row.status !== "final");
  const sample = (remaining.length ? remaining : games).slice(0, 6).map(row => row.game + " " + row.referee).join(" · ");
  card.innerHTML = "<strong>Refs · " + verdict + "</strong><p class='meta'>" + note + (sample ? "</p><p class='meta'>" + sample + "</p>" : "</p>");
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "home-streak";
  btn.innerHTML = "<span>Open the Refs tab</span>";
  btn.onclick = () => navTo("refs");
  card.append(btn);
  return card;
}

function renderRefs(app) {
  loadRefsIfNeeded();
  const data = state.refs;
  if (!data) {
    const note = document.createElement("p");
    note.className = "meta";
    note.textContent = "Loading referee profiles…";
    app.append(note);
    return;
  }
  if (state.refName) {
    renderRefProfile(app, state.refName);
    return;
  }
  const backtest = data.backtest || {};
  const markets = backtest.markets || {};
  const ou = markets.over_under || {};
  const ats = markets.ats || {};
  const pen = markets.penalty_totals || {};
  const verdict = document.createElement("article");
  verdict.className = "slip refs-verdict " + (data.feeds_sim ? "feeds" : "info");
  verdict.innerHTML = "<strong>" + (data.feeds_sim ? "Backtest cleared the close" : "Backtest did not beat the close") + "</strong>"
    + "<p class='meta'>" + (data.sim_note || backtest.verdict || "Info only.") + "</p>";
  app.append(verdict);
  const kpis = document.createElement("div");
  kpis.className = "refs-kpis";
  [
    ["O/U " + fmtPct(ou.hit_rate), (ou.bets || 0) + " bets · ROI " + fmtSigned((ou.roi_110 || 0) * 100, 1, "%") + " at -110"],
    ["ATS " + fmtPct(ats.hit_rate), (ats.bets || 0) + " bets · ROI " + fmtSigned((ats.roi_110 || 0) * 100, 1, "%") + " at -110"],
    ["Flags " + (pen.diff == null ? "—" : fmtSigned(pen.diff, 2)), (pen.note || "Penalty totals are informational.")],
    [String((data.refs || []).length) + " refs", "2018–2026 regular season · week " + (data.week || "") + " crews"]
  ].forEach(pair => {
    const el = document.createElement("div");
    el.className = "refs-kpi";
    el.innerHTML = "<b>" + pair[0] + "</b><span>" + pair[1] + "</span>";
    kpis.append(el);
  });
  app.append(kpis);
  const heading = document.createElement("h2");
  heading.textContent = data.week ? ("Week " + data.week + " assignments") : "This week's assignments";
  app.append(heading);
  const source = document.createElement("p");
  source.className = "meta";
  source.textContent = (data.assignments_source || "Assignments") + (data.off && data.off.length ? " · Off: " + data.off.join(", ") : "") + (data.generated_at_ct ? " · Built " + data.generated_at_ct : "");
  app.append(source);
  const grid = document.createElement("div");
  grid.className = "refs-grid";
  (data.assignments || []).forEach(row => {
    const card = document.createElement("article");
    const tba = !row.referee || row.referee === "TBA";
    card.className = "slip refs-card" + (tba ? " refs-tba" : "");
    const ref = row.ref || {};
    const bias = ref.bias || {};
    if (tba) {
      card.innerHTML = "<div class='potw-head'><strong>" + row.away + " @ " + row.home + "</strong><span class='chip'>" + (row.kickoff_ct || row.day || "") + "</span></div>"
        + "<p class='ref-name'>Ref: TBA, assignments post Wed/Thu</p>"
        + "<p class='meta'>Football Zebras usually posts the crews midweek.</p>";
    } else {
      card.innerHTML = "<div class='potw-head'><strong>" + row.away + " @ " + row.home + "</strong><span class='chip'>" + (row.kickoff_ct || row.day || "") + "</span></div>"
        + "<p class='ref-name'>" + row.referee + " · <span class='ref-conf " + (ref.confidence || "") + "'>" + (ref.confidence || "") + " confidence</span> · " + (ref.games || 0) + " games</p>"
        + "<div class='refs-split'><span>Flags " + fmtNum(ref.flags_pg, 2) + "/g (" + fmtSigned(bias.flags_pct, 1, "% vs lg") + ")</span>"
        + "<span>Pen yds " + fmtNum(ref.penalty_yards_pg, 1) + "</span>"
        + "<span>Over " + fmtPct(ref.over_rate) + " (" + fmtSigned(bias.over_pp, 1, " pp") + ")</span>"
        + "<span>Home ATS " + fmtPct(ref.home_ats) + " (" + fmtSigned(bias.home_ats_pp, 1, " pp") + ")</span>"
        + "<span>Home/away flags " + fmtNum(ref.home_flags_pg, 2) + " / " + fmtNum(ref.away_flags_pg, 2) + "</span>"
        + "<span>Total vs close " + fmtSigned(ref.total_vs_close, 2) + "</span></div>"
        + "<p class='meta'>" + (data.feeds_sim ? "Sim nudge cap ±2%." : "Info only. No sim adjustment.") + "</p>";
      card.onclick = () => { state.refName = row.referee; state.tab = "refs"; render(); };
    }
    grid.append(card);
  });
  app.append(grid);
  const allHead = document.createElement("h2");
  allHead.textContent = "All 2026 head referees";
  allHead.style.marginTop = "18px";
  app.append(allHead);
  const all = document.createElement("div");
  all.className = "refs-grid";
  (data.refs || []).forEach(row => {
    const card = document.createElement("article");
    card.className = "slip refs-card";
    const bias = row.bias || {};
    card.innerHTML = "<div class='potw-head'><strong>" + row.name + "</strong><span class='chip ref-conf " + row.confidence + "'>" + row.confidence + " · " + row.games + " g</span></div>"
      + "<div class='refs-split'><span>Flags " + fmtNum(row.flags_pg, 2) + "/g</span><span>Over " + fmtPct(row.over) + "</span>"
      + "<span>Home ATS " + fmtPct(row.home_ats) + "</span><span>Flags bias " + fmtSigned(bias.flags_pct, 1, "%") + "</span></div>";
    card.onclick = () => { state.refName = row.name; render(); };
    all.append(card);
  });
  app.append(all);
}

function renderRefProfile(app, name) {
  const row = refProfile(name);
  const back = document.createElement("button");
  back.type = "button";
  back.className = "home-streak refs-back";
  back.innerHTML = "<span>All refs</span>";
  back.onclick = () => { state.refName = ""; render(); };
  app.append(back);
  if (!row) {
    const note = document.createElement("p");
    note.className = "meta";
    note.textContent = "No profile for " + name + ".";
    app.append(note);
    return;
  }
  const bias = row.bias || {};
  const card = document.createElement("article");
  card.className = "slip";
  const span = (row.seasons && row.seasons.length) ? (" · " + row.seasons[0] + "–" + row.seasons[1]) : "";
  card.innerHTML = "<strong>" + row.name + "</strong><p class='meta'>" + row.games + " regular-season games" + span
    + " · <span class='ref-conf " + row.confidence + "'>" + row.confidence + " confidence</span>. Bayesian shrinkage with a prior of 40 games. "
    + ((state.refs && state.refs.feeds_sim) ? "This crew can nudge the sim by at most 2%." : "Shown as info only. Not in the sim.") + "</p>";
  app.append(card);
  const kpis = document.createElement("div");
  kpis.className = "refs-kpis";
  [
    [fmtNum(row.flags_pg, 2) + " flags/g", "Home " + fmtNum(row.home_flags_pg, 2) + " · away " + fmtNum(row.away_flags_pg, 2) + " · " + fmtSigned(bias.flags_pct, 1, "% vs league")],
    [fmtNum(row.penalty_yards_pg, 1) + " pen yds/g", fmtSigned(bias.penalty_yards_pct, 1, "% vs league")],
    [fmtPct(row.over) + " overs", fmtSigned(bias.over_pp, 1, " pp") + " · totals " + fmtSigned(row.total_vs_close, 2) + " vs close"],
    [fmtPct(row.home_ats) + " home ATS", fmtSigned(bias.home_ats_pp, 1, " pp") + " · home wins " + fmtPct(row.home_win)],
    [fmtNum(row.points, 1) + " pts/g", fmtNum(row.plays_pg, 1) + " plays/g · " + fmtSigned(bias.plays_pct, 1, "%")],
    [fmtSigned(bias.pass_yds_pct, 1, "%") + " pass yds", "Rush " + fmtSigned(bias.rush_yds_pct, 1, "%") + " · WR/TE " + fmtSigned(bias.rec_yds_pct, 1, "%")]
  ].forEach(pair => {
    const el = document.createElement("div");
    el.className = "refs-kpi";
    el.innerHTML = "<b>" + pair[0] + "</b><span>" + pair[1] + "</span>";
    kpis.append(el);
  });
  app.append(kpis);
  if ((row.types || []).length) {
    const typ = document.createElement("article");
    typ.className = "slip";
    typ.innerHTML = "<strong>Penalty mix</strong>";
    const wrap = document.createElement("div");
    wrap.className = "refs-types";
    row.types.slice(0, 10).forEach(item => {
      const el = document.createElement("span");
      el.textContent = String(item.type).replace(/_/g, " ") + " " + fmtNum(item.per_game, 2) + "/g";
      wrap.append(el);
    });
    typ.append(wrap);
    app.append(typ);
  }
  const players = (row.players && row.players.top_players) || [];
  if (players.length) {
    const art = document.createElement("article");
    art.className = "slip";
    art.innerHTML = "<strong>Player yards vs their own baseline</strong><p class='meta'>5+ games under this crew, compared with the rest of that player's games. Small samples stay shrunk.</p>";
    const table = document.createElement("table");
    table.className = "refs-table";
    table.innerHTML = "<tr><th>Player</th><th>Pos</th><th>G</th><th>Under ref</th><th>Career</th><th>Bias</th></tr>";
    players.forEach(item => {
      const tr = document.createElement("tr");
      tr.innerHTML = "<td>" + item.player + "</td><td>" + item.position + "</td><td>" + item.games + "</td><td>" + fmtNum(item.avg, 1) + "</td><td>" + fmtNum(item.career_avg, 1) + "</td><td>" + fmtSigned(item.bias_pct, 1, "%") + "</td>";
      table.append(tr);
    });
    art.append(table);
    app.append(art);
  }
  const teams = (row.players && row.players.teams) || [];
  if (teams.length) {
    const art = document.createElement("article");
    art.className = "slip";
    art.innerHTML = "<strong>Team yards under this crew</strong>";
    const table = document.createElement("table");
    table.className = "refs-table";
    table.innerHTML = "<tr><th>Team</th><th>G</th><th>Pass</th><th>Rush</th><th>Pass bias</th></tr>";
    teams.forEach(item => {
      const tr = document.createElement("tr");
      tr.innerHTML = "<td>" + item.team + "</td><td>" + item.games + "</td><td>" + fmtNum(item.pass_yds, 1) + "</td><td>" + fmtNum(item.rush_yds, 1) + "</td><td>" + fmtSigned(item.pass_bias_pct, 1, "%") + "</td>";
      table.append(tr);
    });
    art.append(table);
    app.append(art);
  }
}

function renderLocker(app) {
  if (!state.locker) {
    const p = document.createElement("p");
    p.className = "meta";
    p.textContent = "Loading locker room…";
    app.append(p);
    loadLockerRoom(true).then(render);
    return;
  }
  if (state.lockerTeam) {
    renderLockerTeam(app, state.lockerTeam);
    return;
  }
  const intro = document.createElement("p");
  intro.className = "meta";
  const when = state.locker.updated_ct || "";
  const fresh = state.locker.fresh_teams != null ? state.locker.fresh_teams : "—";
  intro.textContent = "Beat notes, coach pressers, practice reports, and usage cues — open a note to read the article in the app. " + fresh + " teams have fresh chatter" + (when ? " · updated " + when : "") + (state.locker.beat_x_ct ? " · Beat (X) " + state.locker.beat_x_ct : "") + ".";
  app.append(intro);
  const playing = slateTeams();
  const all = Object.keys((state.locker.teams) || {});
  const order = ["ARI","ATL","BAL","BUF","CAR","CHI","CIN","CLE","DAL","DEN","DET","GB","HOU","IND","JAX","KC","LAC","LAR","LV","MIA","MIN","NE","NO","NYG","NYJ","PHI","PIT","SEA","SF","TB","TEN","WSH"];
  const abbrs = (all.length ? order.filter(a => all.includes(a)).concat(all.filter(a => !order.includes(a))) : order);
  const thisWeek = abbrs.filter(a => playing.has(a));
  const rest = abbrs.filter(a => !playing.has(a));
  if (thisWeek.length) {
    const h = document.createElement("h2");
    h.style.cssText = "font-size:14px;margin:12px 0 8px;color:#94A3B8;letter-spacing:.08em;text-transform:uppercase";
    h.textContent = "This week's slate";
    app.append(h);
    app.append(lockerGrid(thisWeek));
  }
  if (rest.length) {
    const h = document.createElement("h2");
    h.style.cssText = "font-size:14px;margin:16px 0 8px;color:#94A3B8;letter-spacing:.08em;text-transform:uppercase";
    h.textContent = thisWeek.length ? "Rest of the league" : "All 32 teams";
    app.append(h);
    app.append(lockerGrid(rest));
  }
}

function lockerGrid(abbrs) {
  const grid = document.createElement("div");
  grid.className = "lrc-grid";
  abbrs.forEach(abbr => {
    const team = lockerTeam(abbr);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "card lrc-team" + (team.status === "fresh" ? "" : " quiet");
    paintTeam(btn, abbr);
    const count = team.item_count || (team.items || []).length || 0;
    const label = document.createElement("strong");
    label.textContent = club(abbr).key;
    const name = document.createElement("div");
    name.className = "meta";
    name.textContent = team.nick || team.name || abbr;
    const badge = document.createElement("div");
    badge.className = "lrc-count";
    badge.textContent = count ? count + " notes" : "No fresh chatter";
    btn.append(logoEl(abbr, "lg"), label, name, badge);
    btn.onclick = () => {
      pushNav();
      state.tab = "locker";
      state.lockerTeam = abbr;
      render();
      window.scrollTo(0, 0);
    };
    grid.append(btn);
  });
  return grid;
}

function renderLockerTeam(app, abbr) {
  const team = lockerTeam(abbr);
  const hero = document.createElement("div");
  hero.className = "card";
  paintTeam(hero, abbr);
  hero.style.marginBottom = "12px";
  const who = document.createElement("div");
  who.className = "who";
  const names = document.createElement("div");
  names.innerHTML = "<div class='name'>" + (team.name || abbr) + "</div><div class='meta'>" + (state.locker && state.locker.updated_ct ? "Updated " + state.locker.updated_ct : "Locker Room Chatter") + "</div>";
  who.append(logoEl(abbr, "lg"), names);
  hero.append(who);
  app.append(hero);
  const items = team.items || [];
  const filter = state.lockerFilter || "all";
  const hasX = items.some(item => item.channel === "x" || String(item.source || "").charAt(0) === "@");
  const filters = [["all", "All"], ["injury", "Injuries"], ["presser", "Pressers"], ["beat", "Beat"], ["practice", "Practice"]];
  if (hasX) filters.push(["x", "Beat (X)"]);
  const bar = document.createElement("div");
  bar.className = "lrc-filters";
  filters.forEach(([key, label]) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = key === filter ? "on" : "";
    const count = key === "all" ? items.length : items.filter(item => lockerMatches(item, key)).length;
    btn.textContent = label + " " + count;
    btn.onclick = () => { state.lockerFilter = key; render(); };
    bar.append(btn);
  });
  app.append(bar);
  if (!items.length) {
    const empty = document.createElement("div");
    empty.className = "card lrc-empty";
    empty.innerHTML = "<strong>No fresh chatter</strong><p class='meta'>Sources were quiet or unavailable for this club. The report will fill in on the next hub publish.</p>";
    app.append(empty);
    return;
  }
  const shown = items.filter(item => lockerMatches(item, filter));
  if (!shown.length) {
    const empty = document.createElement("div");
    empty.className = "card lrc-empty";
    empty.innerHTML = "<strong>No notes in this filter</strong><p class='meta'>Try All, or another category.</p>";
    app.append(empty);
    return;
  }
  shown.forEach(item => app.append(lockerItem(item, abbr)));
}

function lockerItem(item, abbr) {
  const card = document.createElement("article");
  card.className = "card lrc-item";
  paintTeam(card, item.team || abbr);
  const top = document.createElement("div");
  top.className = "lrc-top";
  if (item.player) {
    const player = document.createElement("span");
    player.className = "chip";
    player.textContent = item.player;
    top.append(player);
  }
  const kind = document.createElement("span");
  kind.className = "chip";
  kind.textContent = ({ practice: "Practice", presser: "Presser", usage: "Usage", gameplan: "Game plan", beat: "Beat" })[item.kind] || item.kind || "Beat";
  top.append(kind);
  const teamChip = document.createElement("span");
  teamChip.className = "chip";
  teamChip.textContent = item.team || abbr;
  top.append(logoEl(item.team || abbr), teamChip);
  const score = Number(item.score || 0);
  const sc = document.createElement("span");
  sc.className = "lrc-score" + (score > 0 ? " up" : score < 0 ? " down" : "");
  sc.textContent = (score > 0 ? "+" : "") + score;
  top.append(sc);
  const h = document.createElement("h3");
  h.textContent = item.headline || "Note";
  const meta = document.createElement("div");
  meta.className = "meta";
  const source = item.source || "Source";
  if (item.source_url) {
    const a = document.createElement("a");
    a.href = item.source_url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = source;
    meta.append(a);
  } else {
    meta.append(document.createTextNode(source));
  }
  if (item.published_ct) meta.append(document.createTextNode(" · " + item.published_ct));
  if (item.channel === "x" || String(item.source || "").charAt(0) === "@") {
    kind.textContent = "Beat (X)";
  }
  if (item.summary && item.summary !== item.headline && !item.body) {
    const sum = document.createElement("p");
    sum.className = "meta";
    sum.textContent = item.summary;
    card.append(top, h, meta, sum);
  } else {
    card.append(top, h, meta);
  }
  if (item.presser && (item.presser.said || []).length) {
    const box = document.createElement("div");
    box.className = "lrc-presser";
    const title = document.createElement("strong");
    title.textContent = "What the coach said";
    const list = document.createElement("ul");
    (item.presser.said || []).forEach(line => {
      const li = document.createElement("li");
      li.textContent = line;
      list.append(li);
    });
    box.append(title, list);
    if ((item.presser.players || []).length) {
      const who = document.createElement("div");
      who.className = "lrc-players";
      who.textContent = "Players: " + item.presser.players.join(", ");
      box.append(who);
    }
    if (item.presser.read) {
      const read = document.createElement("div");
      read.className = "lrc-read";
      read.textContent = "Betting read: " + item.presser.read;
      box.append(read);
    }
    card.append(box);
  }
  if (item.body) {
    const det = document.createElement("details");
    det.className = "lrc-body";
    const sum = document.createElement("summary");
    sum.textContent = "Read the article";
    const p = document.createElement("p");
    p.textContent = item.body;
    det.append(sum, p);
    card.append(det);
  } else if (item.body_status === "paywall") {
    const note = document.createElement("div");
    note.className = "lrc-paywall";
    note.textContent = "Full article is behind a paywall. The link above is the source.";
    card.append(note);
  }
  if (item.impact) {
    const impact = document.createElement("div");
    impact.className = "lrc-impact";
    impact.textContent = item.impact;
    card.append(impact);
  }
  return card;
}

// Week-review learning loop: blend the sim toward the no-vig price per market, give back the over shift.
function impliedProb(odds) { return odds > 0 ? 100 / (odds + 100) : -odds / (-odds + 100); }
function learnAdjust(stat, p, block) {
  const L = state.learning;
  const V = (typeof KongSim !== "undefined" && KongSim.V88) || null;
  const ceil = V && V.max_w && V.max_w[stat] != null ? +V.max_w[stat] : null;
  const learned = L && L.w && L.w[stat] != null ? +L.w[stat] : null;
  if (learned == null && ceil == null) return p;
  const live = 1 - (p.push || 0);
  if (live <= 0) return p;
  // v88: blend toward the no-vig price (0.5 when the line is one-sided), cap the sim's weight per stat, cap either side at p_cap.
  let nv = 0.5;
  if (block.over != null && block.under != null) {
    const io = impliedProb(+block.over), iu = impliedProb(+block.under);
    nv = io / (io + iu);
  } else if (!V) {
    return p; // old engine without the v88 constants: keep the pre-v88 behaviour for one-sided lines
  }
  let w = Math.max(0, Math.min(1, learned != null ? learned : ceil));
  if (ceil != null) w = Math.min(w, ceil);
  const shift = Math.max(0, Math.min(0.04, +((L && L.over_shift) || 0)));
  let over = nv + w * (p.over / live - nv) - shift;
  over = Math.max(0.02, Math.min(0.98, over));
  const cap = V && V.p_cap ? +V.p_cap : 1;
  over = Math.max(1 - cap, Math.min(cap, over));
  return { over: over * live, under: (1 - over) * live, push: p.push || 0, raw: p };
}

function rows() {
  const out = [];
  for (const player of state.data.players) {
    for (const stat of Object.keys(player.stats)) {
      const block = player.stats[stat];
      if (stat === "anytime_td") {
        // A 101-point curve turns a 2% longshot into 3% and a fake plus-EV price.
        const yes = block.mean != null && block.mean < 0.15 ? 1 - Math.exp(-block.mean) : probs(block.q, 0.5).over;
        const fair = fairAmerican(yes, 0);
        out.push({ player, stat, block, line: 0.5, p: { over: yes, under: 0, push: 0 }, hit: yes, side: "yes", odds: block.over, edge: block.over == null ? null : evPerUnit(yes, block.over, 0), fair });
        continue;
      }
      if (block.line == null) continue;
      const line = block.line;
      const p = learnAdjust(stat, probs(block.q, line), block);
      const side = block.board_side === "under" ? "under" : "over";
      const hit = side === "under" ? p.under : p.over;
      const odds = side === "over" ? block.over : block.under;
      const edge = odds == null ? null : evPerUnit(hit, odds, p.push);
      out.push({ player, stat, block, line, p, hit, side, odds, edge, fair: fairAmerican(hit, p.push) });
    }
  }
  const f = state.filters;
  return out.filter(row => {
    if (f.q && !row.player.name.toLowerCase().includes(f.q.toLowerCase())) return false;
    if (f.game && row.player.game !== f.game) return false;
    if (f.team && row.player.team !== f.team) return false;
    if (f.pos && row.player.pos !== f.pos) return false;
    const showcase = { pass_yds: 1, rush_yds: 1, rec_yds: 1, receptions: 1, completions: 1, pass_td: 1, anytime_td: 1 };
    if (!f.stat && !showcase[row.stat]) return false;
    if (row.player.pos !== "QB" && (row.player.depth ?? 0) >= 3) return false;
    if (row.block.board !== true) return false;
    if (row.stat === "anytime_td") {
      const floor = f.stat === "anytime_td" ? 0.22 : 0.30;
      if (row.hit < floor) return false;
      if ((row.player.depth ?? 9) >= 2 && row.hit < 0.45) return false;
      if (row.odds != null && row.odds >= 800 && row.hit < 0.45) return false;
    }
    if (f.stat && row.stat !== f.stat) return false;
    if (row.stat !== "anytime_td" && row.hit * 100 < Number(f.min || 0)) return false;
    const game = (state.data.games || []).find(item => item.id === row.player.game);
    if (game && game.completed) return false;
    if (f.day && f.day !== "all") {
      const day = game && game.day;
      if (f.day === "sunday" && day !== "sunday") return false;
      if (f.day === "monday" && day !== "monday") return false;
      if (f.day === "early" && !EARLY_DAYS.includes(day)) return false;
    }
    return true;
  }).sort((a, b) => (b.edge == null ? -999 : b.edge) - (a.edge == null ? -999 : a.edge) || b.hit - a.hit);
}

function edgeGroup(row) {
  const ev = row.edge;
  if (ev != null && ev > 0.35) return 2;
  if (ev != null && ev >= 0.04 && ev <= 0.22) return 0;
  if (ev != null && ev > 0) return 1;
  return 3;
}

function formatUpdatedCt(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  const t = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/Chicago",
    hour: "numeric",
    minute: "2-digit",
    hour12: true
  }).format(d);
  return "Updated " + t + " CT";
}


const NOTE_CATS = ["Sim/Model", "UI", "Data", "Picks/War Room", "Other"];
const NOTES_DRAFT_KEY = "kong-notes-draft";
const NOTES_DRAFTS_KEY = "kong-notes-drafts-v2";
const NOTES_SENT_KEY = "kong-notes-sent";
const NOTES_ISSUE_NEW = "https://github.com/coolhvacleads-star/kong-hub/issues/new";
const NOTE_TAGS = [["trust", "Trust"], ["watch", "Watch"], ["fade", "Fade"], ["streaky", "Streaky"]];
const NOTE_POS_ORDER = ["QB", "RB", "WR", "TE", "K"];
const NFL_TEAM_NAMES = {
  ARI: "Cardinals", ATL: "Falcons", BAL: "Ravens", BUF: "Bills", CAR: "Panthers", CHI: "Bears", CIN: "Bengals", CLE: "Browns",
  DAL: "Cowboys", DEN: "Broncos", DET: "Lions", GB: "Packers", HOU: "Texans", IND: "Colts", JAX: "Jaguars", KC: "Chiefs",
  LAC: "Chargers", LAR: "Rams", LV: "Raiders", MIA: "Dolphins", MIN: "Vikings", NE: "Patriots", NO: "Saints", NYG: "Giants",
  NYJ: "Jets", PHI: "Eagles", PIT: "Steelers", SEA: "Seahawks", SF: "49ers", TB: "Buccaneers", TEN: "Titans", WSH: "Commanders"
};
const NOTES_NAV = { team: "", player: "", q: "" };

function notesNowCt() {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/Chicago",
    weekday: "short", month: "short", day: "numeric", year: "numeric",
    hour: "numeric", minute: "2-digit", hour12: true
  }).formatToParts(new Date());
  const get = (t) => (parts.find((p) => p.type === t) || {}).value || "";
  return get("weekday") + " " + get("month") + " " + get("day") + ", " + get("year") + ", " + get("hour") + ":" + get("minute") + " " + get("dayPeriod") + " CT";
}

// Drafts live in localStorage, one per team + player ("DET|Jahmyr Gibbs"), "DET|" for a team note, "|" for a general note.
function noteKey(team, player) { return (team || "") + "|" + (player || ""); }
function loadNoteDrafts() {
  let all = {};
  try {
    const raw = JSON.parse(localStorage.getItem(NOTES_DRAFTS_KEY) || "null");
    if (raw && typeof raw === "object") all = raw;
  } catch (err) { all = {}; }
  if (!all["|"]) {
    try {
      const old = JSON.parse(localStorage.getItem(NOTES_DRAFT_KEY) || "null");
      if (old && old.text) all["|"] = { text: old.text, category: old.category || "", tag: "" };
    } catch (err) { /* ignore */ }
  }
  return all;
}
function saveNoteDraft(key, draft) {
  const all = loadNoteDrafts();
  if (draft && (draft.text || draft.tag)) all[key] = draft; else delete all[key];
  try { localStorage.setItem(NOTES_DRAFTS_KEY, JSON.stringify(all)); } catch (err) { /* private mode */ }
  if (key === "|") { try { localStorage.removeItem(NOTES_DRAFT_KEY); } catch (err) { /* ignore */ } }
}
function loadSentNotes() {
  try {
    const rows = JSON.parse(localStorage.getItem(NOTES_SENT_KEY) || "[]");
    return Array.isArray(rows) ? rows : [];
  } catch (err) { return []; }
}
function saveSentNotes(rows) {
  localStorage.setItem(NOTES_SENT_KEY, JSON.stringify(rows.slice(0, 80)));
}

function loadHubNotes(force) {
  if (state.notes && !force) return Promise.resolve(state.notes);
  if (state.notesLoading) return state.notesLoading;
  state.notesLoading = fetch("data/notes.json", { cache: "no-store" })
    .then((res) => res.ok ? res.json() : { notes: [] })
    .then((data) => {
      state.notes = data && Array.isArray(data.notes) ? data : { notes: [] };
      state.notesLoading = null;
      return state.notes;
    })
    .catch(() => {
      state.notes = state.notes || { notes: [] };
      state.notesLoading = null;
      return state.notes;
    });
  return state.notesLoading;
}

function noteStatusClass(status) {
  const s = String(status || "New").toLowerCase();
  if (s.indexOf("waiting") >= 0) return "waiting";
  if (s.indexOf("build") >= 0) return "building";
  if (s.indexOf("won't") >= 0 || s.indexOf("wont") >= 0) return "wont";
  if (s.indexOf("done") >= 0) return "done";
  return "new";
}

// Issue body. Team, Player, Kind and Tag lines let scripts/ingest_note.py file the note under the right team and player.
function formatNoteBody(text, category, scope) {
  const sc = scope || {};
  const lines = [];
  if (sc.team) lines.push("**Team:** " + sc.team);
  if (sc.player) lines.push("**Player:** " + sc.player + (sc.pos ? " (" + sc.pos + ")" : ""));
  lines.push("**Kind:** " + (sc.player ? "player" : sc.team ? "team" : "general"));
  if (sc.tag) lines.push("**Tag:** " + sc.tag);
  lines.push("**Category:** " + (category || "Other"));
  lines.push("**Sent:** " + notesNowCt());
  lines.push("**App:** kong-shell-" + KONG_SHELL);
  return lines.join("\n") + "\n\n" + text + "\n\n---\nSent from Kong Hub Notes";
}
function noteTitle(text, scope) {
  const sc = scope || {};
  const head = sc.player ? sc.team + " " + sc.player : sc.team ? sc.team + " team" : "";
  const snip = String(text || "").replace(/\s+/g, " ").slice(0, 60);
  return head ? "Note: " + head + " — " + snip : snip;
}

function copyNoteText(text) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    return navigator.clipboard.writeText(text);
  }
  return new Promise((resolve, reject) => {
    const node = document.createElement("textarea");
    node.value = text;
    node.setAttribute("readonly", "");
    node.style.position = "fixed";
    node.style.left = "-9999px";
    document.body.appendChild(node);
    node.select();
    try {
      if (!document.execCommand("copy")) throw new Error("copy failed");
      resolve();
    } catch (err) { reject(err); }
    node.remove();
  });
}

function sameNoteText(a, b) {
  return String(a || "").replace(/\s+/g, " ").trim().toLowerCase() === String(b || "").replace(/\s+/g, " ").trim().toLowerCase();
}
function noteName(s) { return String(s || "").toLowerCase().replace(/[^a-z0-9 ]+/g, "").replace(/\s+/g, " ").trim(); }
function noteTeam(t) {
  const x = String(t || "").toUpperCase().trim();
  return x === "WAS" ? "WSH" : x;
}
// Old notes (v1) have no team, player or kind. They count as general.
function noteScope(n) {
  const team = noteTeam(n.team);
  const player = String(n.player || "").trim();
  return { team: team, player: player, kind: n.kind || (player ? "player" : team ? "team" : "general") };
}

function mergedNotesList() {
  const saved = ((state.notes && state.notes.notes) || []).slice();
  const sent = loadSentNotes();
  const extra = sent.filter((row) => !saved.some((n) => sameNoteText(n.text, row.text) || (row.id && n.id === row.id)));
  extra.forEach((row) => {
    saved.push({
      id: row.id,
      date: row.date,
      category: row.category || "",
      text: row.text,
      team: row.team || "",
      player: row.player || "",
      kind: row.kind || "",
      tag: row.tag || "",
      status: "Sent, waiting on Kong",
      version_done: "",
      kong_reply: ""
    });
  });
  saved.sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")));
  return saved;
}

// Roster: the skill players (QB, RB, WR, TE) in this week's file, plus each club's kicker, plus every player already named in a note.
function notesRoster() {
  const out = {};
  Object.keys(NFL_TEAM_NAMES).forEach((t) => { out[t] = []; });
  function put(team, name, pos, depth) {
    const t = noteTeam(team);
    if (!out[t] || !name) return;
    const key = noteName(name);
    const hit = out[t].find((p) => p.key === key);
    if (hit) { if (!hit.pos && pos) hit.pos = pos; return; }
    out[t].push({ key: key, name: name, pos: pos || "", depth: depth == null ? 9 : depth });
  }
  const data = state.data || {};
  (data.players || []).forEach((p) => {
    const pos = String(p.pos || "").toUpperCase();
    if (NOTE_POS_ORDER.indexOf(pos) >= 0) put(p.team, p.name, pos, p.depth);
  });
  (data.games || []).forEach((g) => {
    ["away", "home"].forEach((side) => {
      const blob = g.engine && g.engine[side];
      const team = noteTeam(g[side]);
      if (!blob) return;
      (blob.specialists || []).concat(blob.roster || []).forEach((p) => {
        const pos = String(p.pos || "").toUpperCase();
        if (pos === "PK" || pos === "K") put(team, p.name, "K", 0);
      });
    });
  });
  ((state.notes && state.notes.notes) || []).concat(loadSentNotes()).forEach((n) => {
    const sc = noteScope(n);
    if (!sc.team || !sc.player || !out[sc.team]) return;
    const key = noteName(sc.player);
    const last = key.split(" ").pop();
    const hit = out[sc.team].find((p) => p.key === key || p.key.indexOf(key + " ") === 0 || key.indexOf(p.key + " ") === 0 || (key.indexOf(" ") < 0 && p.key.split(" ").pop() === last));
    if (!hit) put(sc.team, sc.player, "", 20);
  });
  Object.keys(out).forEach((t) => {
    out[t].sort((a, b) => {
      const pa = NOTE_POS_ORDER.indexOf(a.pos), pb = NOTE_POS_ORDER.indexOf(b.pos);
      return (pa < 0 ? 9 : pa) - (pb < 0 ? 9 : pb) || a.depth - b.depth || a.name.localeCompare(b.name);
    });
  });
  return out;
}

function nel(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}
function noteCounts() {
  const byTeam = {}, byPlayer = {};
  mergedNotesList().forEach((n) => {
    const sc = noteScope(n);
    if (!sc.team) return;
    byTeam[sc.team] = (byTeam[sc.team] || 0) + 1;
    if (sc.player) byPlayer[sc.team + "|" + noteName(sc.player)] = (byPlayer[sc.team + "|" + noteName(sc.player)] || 0) + 1;
  });
  return { byTeam: byTeam, byPlayer: byPlayer };
}

function noteRow(row) {
  const item = nel("article", "notes-item");
  const meta = nel("div", "notes-meta");
  meta.append(nel("span", "note-st " + noteStatusClass(row.status), row.status || "New"));
  if (row.tag) meta.append(nel("span", "note-tag " + row.tag, String(row.tag)));
  if (row.category) meta.append(nel("span", "meta", row.category));
  if (row.date) meta.append(nel("span", "meta", row.date));
  if (row.version_done) meta.append(nel("span", "meta", "Done in " + row.version_done));
  item.append(meta, nel("p", "notes-text", row.text || ""));
  if (row.kong_reply) item.append(nel("p", "notes-reply meta", "Kong: " + row.kong_reply));
  return item;
}

// Saved Notes log, grouped by team, then player (team notes first). Each team folds open.
function renderNotesLog(filter, openAll) {
  const log = nel("div", "notes-log");
  const rows = mergedNotesList().filter((n) => !filter || filter(noteScope(n), n));
  if (!rows.length) {
    log.append(nel("p", "meta", "Nothing saved here yet. The first note you send will show up here."));
    return log;
  }
  const groups = {};
  rows.forEach((n) => {
    const sc = noteScope(n);
    const t = sc.team || "";
    const p = sc.player || "";
    groups[t] = groups[t] || {};
    (groups[t][p] = groups[t][p] || []).push(n);
  });
  Object.keys(groups).sort((a, b) => (a === "" ? 1 : b === "" ? -1 : a.localeCompare(b))).forEach((t) => {
    const total = Object.keys(groups[t]).reduce((s, p) => s + groups[t][p].length, 0);
    const box = document.createElement("details");
    box.className = "notes-group";
    if (openAll) box.open = true;
    const sum = document.createElement("summary");
    sum.textContent = (t ? t + " · " + (NFL_TEAM_NAMES[t] || "") : "General") + "  (" + total + ")";
    box.append(sum);
    Object.keys(groups[t]).sort((a, b) => (a === "" ? -1 : b === "" ? 1 : a.localeCompare(b))).forEach((p) => {
      if (t) box.append(nel("h3", "notes-who", p ? p : "Team notes"));
      groups[t][p].forEach((n) => box.append(noteRow(n)));
    });
    log.append(box);
  });
  return log;
}

// Composer for one scope: {team, player, pos}. Empty team = a general note.
function renderNoteComposer(scope, onSaved) {
  const key = noteKey(scope.team, scope.player);
  const draft = loadNoteDrafts()[key] || { text: "", category: "", tag: "" };
  const isPlayer = !!scope.player;
  const composer = nel("section", "notes-composer");
  const who = scope.player ? scope.player + " · " + scope.team : scope.team ? (NFL_TEAM_NAMES[scope.team] || scope.team) + " team note" : "General note";
  composer.append(nel("h2", "", (NOTES_EDIT ? "Edit: " : "") + (scope.player || scope.team ? "Note on " + who : "Send a note to Kong")));
  if (NOTES_EDIT) {
    const cancel = nel("button", "notes-back", "‹ Cancel edit");
    cancel.type = "button";
    cancel.onclick = () => { NOTES_EDIT = null; saveNoteDraft(key, null); if (NOTES_NAV.back) NOTES_NAV.back(); };
    composer.append(cancel);
  }
  const box = nel("textarea", "notes-box");
  box.rows = 7;
  box.maxLength = 8000;
  box.placeholder = isPlayer ? "What do you think of " + scope.player + "? Role, matchup, trust, injury…"
    : scope.team ? "Anything on this team: the offense, the line, the coach, the scheme…"
    : "What's on your mind? A sim number, a layout tweak, a pick idea…";
  box.value = draft.text || "";
  box.setAttribute("aria-label", "Note");
  composer.append(box);
  let category = scope.team ? (isPlayer ? "Players" : "Teams") : (draft.category || "");
  let tag = draft.tag || "";
  const chips = nel("div", "notes-cats");
  function paintChips() { chips.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.v === (scope.team ? tag : category))); }
  function persist() { saveNoteDraft(key, { text: box.value, category: scope.team ? "" : category, tag: tag }); }
  if (scope.team) {
    NOTE_TAGS.forEach((pair) => {
      const b = nel("button", "", pair[1]);
      b.type = "button";
      b.dataset.v = pair[0];
      b.onclick = () => { tag = tag === pair[0] ? "" : pair[0]; persist(); paintChips(); };
      chips.append(b);
    });
  } else {
    NOTE_CATS.forEach((label) => {
      const b = nel("button", "", label);
      b.type = "button";
      b.dataset.v = label;
      b.onclick = () => { category = category === label ? "" : label; persist(); paintChips(); };
      chips.append(b);
    });
  }
  paintChips();
  composer.append(chips);
  if (scope.team) composer.append(nel("p", "notes-hint meta", "Optional tag. Nick's Notes plays overs only, so Fade means skip him, never an under."));
  let timer = null;
  box.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(persist, 200); });
  const actions = nel("div", "notes-actions");
  // v89: notes pile up in the pending log. One "Send all" at the bottom ships the whole batch.
  const add = nel("button", "notes-send", NOTES_EDIT ? "Save changes" : "Add to log");
  add.type = "button";
  actions.append(add);
  const hint = nel("p", "notes-hint meta", NOTES_EDIT ? "Editing a note in your pending log." : "Adds it to the pending log at the bottom of Notes. Send them all to Kong in one go from there.");
  const flash = nel("p", "notes-flash");
  flash.hidden = true;
  function showFlash(msg, isErr) { flash.hidden = false; flash.classList.toggle("err", !!isErr); flash.textContent = msg; }
  add.onclick = () => {
    const text = box.value.trim();
    if (!text) { showFlash("Type a note first.", true); return; }
    const cat = scope.team ? category : (category || "Other");
    const q = loadPendingNotes();
    if (NOTES_EDIT) {
      const i = q.findIndex((n) => n.id === NOTES_EDIT.id);
      if (i >= 0) {
        Object.assign(q[i], { text: text, tag: tag, category: cat, team: scope.team || "", player: scope.player || "",
          kind: scope.player ? "player" : scope.team ? "team" : "general" });
      }
      savePendingNotes(q);
      box.value = ""; tag = ""; saveNoteDraft(key, null);
      NOTES_EDIT = null;
      updatePendingBadge();
      NOTES_PENDING_OPEN.editing = null;
      notesToast("Saved");
      if (NOTES_NAV.back) NOTES_NAV.back(); else { state.tab = "notes"; render(); }
      return;
    }
    q.push({ id: "p-" + Date.now() + "-" + Math.floor(Math.random() * 1e4), date: notesNowCt(), category: cat, text: text,
      team: scope.team || "", player: scope.player || "", pos: scope.pos || "", kind: scope.player ? "player" : scope.team ? "team" : "general", tag: tag });
    savePendingNotes(q);
    box.value = "";
    tag = "";
    saveNoteDraft(key, null);
    paintChips();
    updatePendingBadge();
    notesToast("Added to log (" + q.length + " pending)");
  };
  composer.append(actions, hint, flash);
  return composer;
}

// v89: pending notes queue. Notes wait here until one "Send all" ships the batch to GitHub.
const NOTES_PENDING_KEY = "kong-notes-pending";
const NOTES_URL_MAX = 7800;
const NOTES_PENDING_OPEN = { ask: null, part: 0 };
let NOTES_EDIT = null; // the queued note being edited in the composer

function loadPendingNotes() {
  try {
    const rows = JSON.parse(localStorage.getItem(NOTES_PENDING_KEY) || "[]");
    return Array.isArray(rows) ? rows.filter((r) => r && r.text) : [];
  } catch (err) { return []; }
}
function savePendingNotes(rows) {
  try { localStorage.setItem(NOTES_PENDING_KEY, JSON.stringify(rows)); } catch (err) { /* private mode */ }
}
function updatePendingBadge() {
  const btn = document.querySelector('nav button[data-tab="notes"]');
  if (!btn) return;
  let badge = btn.querySelector(".notes-badge");
  const n = loadPendingNotes().length;
  if (!badge) {
    badge = nel("b", "notes-badge");
    btn.append(badge);
  }
  badge.textContent = String(n);
  badge.hidden = n === 0;
}
function notesToast(msg) {
  let t = document.getElementById("notes-toast");
  if (!t) { t = nel("div", "notes-toast"); t.id = "notes-toast"; t.setAttribute("role", "status"); document.body.append(t); }
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(notesToast.timer);
  notesToast.timer = setTimeout(() => t.classList.remove("show"), 1800);
}
function pendingWho(n) {
  if (n.player) return (n.team ? n.team + " · " : "") + n.player;
  if (n.team) return n.team + " · team note";
  return "General";
}
function batchDate() {
  const p = new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", month: "numeric", day: "numeric" }).formatToParts(new Date());
  return (p.find((x) => x.type === "month") || {}).value + "/" + (p.find((x) => x.type === "day") || {}).value;
}
// One structured block per note. scripts/ingest_note.py splits on the "### Note k" lines.
function batchBlock(n, k) {
  const lines = ["### Note " + k];
  if (n.team) lines.push("**Team:** " + n.team);
  if (n.player) lines.push("**Player:** " + n.player + (n.pos ? " (" + n.pos + ")" : ""));
  lines.push("**Kind:** " + (n.kind || (n.player ? "player" : n.team ? "team" : "general")));
  if (n.tag) lines.push("**Tag:** " + n.tag);
  lines.push("**Category:** " + (n.category || "Other"));
  lines.push("**Sent:** " + (n.date || notesNowCt()));
  lines.push("", String(n.text || "").trim());
  return lines.join("\n");
}
function batchTitle(count, part, parts) {
  return "Notes batch " + batchDate() + ": " + count + (count === 1 ? " note" : " notes") + (parts > 1 ? " (part " + part + " of " + parts + ")" : "");
}
function batchBody(notes, part, parts) {
  const head = "**Batch:** " + notes.length + (notes.length === 1 ? " note" : " notes") + (parts > 1 ? " (part " + part + " of " + parts + ")" : "") +
    "\n**Sent:** " + notesNowCt() + "\n**App:** kong-shell-" + KONG_SHELL + "\n\n";
  return head + notes.map((n, i) => batchBlock(n, i + 1)).join("\n\n") + "\n\n---\nSent from Kong Hub Notes";
}
function batchUrl(notes, part, parts) {
  return NOTES_ISSUE_NEW + "?title=" + encodeURIComponent(batchTitle(notes.length, part, parts)) + "&body=" + encodeURIComponent(batchBody(notes, part, parts)) + "&labels=kong-note";
}
// Split the queue into the fewest parts whose GitHub URLs fit under the length limit.
function batchParts(queue) {
  if (!queue.length) return [];
  for (let parts = 1; parts <= queue.length; parts++) {
    const size = Math.ceil(queue.length / parts);
    const chunks = [];
    for (let i = 0; i < queue.length; i += size) chunks.push(queue.slice(i, i + size));
    if (chunks.every((c) => batchUrl(c, 1, chunks.length).length <= NOTES_URL_MAX) || chunks.length === queue.length) return chunks;
  }
  return [queue];
}
function batchText(queue) {
  const parts = batchParts(queue);
  return parts.map((c, i) => batchTitle(c.length, i + 1, parts.length) + "\n\n" + batchBody(c, i + 1, parts.length)).join("\n\n========\n\n");
}

function renderPendingLog(redraw) {
  const box = nel("section", "notes-pending");
  box.id = "notes-pending";
  const queue = loadPendingNotes();
  const head = nel("div", "notes-pending-head");
  head.append(nel("h2", "", "Pending log"), nel("span", "np-pill", queue.length + " pending"));
  box.append(head);
  if (!queue.length) {
    box.append(nel("p", "meta", "Nothing waiting. Notes you add on a player, team or general note collect here, and one Send all ships them together."));
    return box;
  }
  const parts = batchParts(queue);
  let part = Math.min(NOTES_PENDING_OPEN.part, parts.length - 1);
  const list = nel("div", "notes-pending-list");
  queue.forEach((n, idx) => {
    const item = nel("article", "notes-item");
    const meta = nel("div", "notes-meta");
    meta.append(nel("span", "note-who-chip", pendingWho(n)));
    if (n.tag) meta.append(nel("span", "note-tag " + n.tag, String(n.tag)));
    if (n.category && !n.team) meta.append(nel("span", "meta", n.category));
    if (parts.length > 1) {
      const pi = parts.findIndex((c) => c.some((x) => x.id === n.id));
      meta.append(nel("span", "meta", "part " + (pi + 1)));
    }
    item.append(meta, nel("p", "notes-text", n.text));
    const row = nel("div", "notes-row");
    const edit = nel("button", "notes-mini", "Edit");
    edit.type = "button";
    const del = nel("button", "notes-mini danger", "Delete");
    del.type = "button";
    edit.onclick = () => {
      NOTES_EDIT = { id: n.id };
      NOTES_NAV.team = n.player || n.team ? (n.team || "*") : "*";
      if (n.team) NOTES_NAV.player = n.player || "\u0000team"; else NOTES_NAV.player = "";
      NOTES_NAV.back = () => { NOTES_NAV.back = null; NOTES_NAV.team = ""; NOTES_NAV.player = ""; redraw(); window.scrollTo(0, document.body.scrollHeight); };
      const drafts = {};
      saveNoteDraft(noteKey(n.team, n.player), { text: n.text, category: n.category || "", tag: n.tag || "" });
      redraw();
      window.scrollTo(0, 0);
    };
    del.onclick = () => {
      if (del.dataset.sure !== "1") { del.dataset.sure = "1"; del.textContent = "Tap again to delete"; setTimeout(() => { del.dataset.sure = ""; del.textContent = "Delete"; }, 3000); return; }
      savePendingNotes(loadPendingNotes().filter((x) => x.id !== n.id));
      NOTES_PENDING_OPEN.ask = null;
      updatePendingBadge();
      notesToast("Deleted");
      redraw();
    };
    row.append(edit, del);
    item.append(row);
    list.append(item);
  });
  box.append(list);

  const actions = nel("div", "notes-actions");
  const send = nel("button", "notes-send notes-sendall", "");
  send.type = "button";
  const copy = nel("button", "notes-copy", "Copy all");
  copy.type = "button";
  actions.append(send, copy);
  const flash = nel("p", "notes-flash");
  flash.hidden = true;
  function showFlash(msg, isErr) { flash.hidden = false; flash.classList.toggle("err", !!isErr); flash.textContent = msg; }
  const chunk = parts[part] || [];
  send.textContent = parts.length > 1 ? "Send part " + (part + 1) + " of " + parts.length + " (" + chunk.length + " notes)" : "Send all (" + queue.length + ")";
  const ask = nel("div", "notes-ask");
  ask.hidden = true;
  function paintAsk() {
    ask.textContent = "";
    const a = NOTES_PENDING_OPEN.ask;
    if (!a) { ask.hidden = true; return; }
    ask.hidden = false;
    ask.append(nel("p", "notes-ask-q", "Did it submit?"));
    const yes = nel("button", "notes-send", "Yes, it went through");
    yes.type = "button";
    const no = nel("button", "notes-copy", "No, keep them");
    no.type = "button";
    const r = nel("div", "notes-actions");
    r.append(yes, no);
    ask.append(r);
    yes.onclick = () => {
      const ids = new Set(a.ids);
      const sent = loadSentNotes();
      const q = loadPendingNotes();
      q.filter((x) => ids.has(x.id)).reverse().forEach((x) => sent.unshift({ id: "local-" + x.id, date: notesNowCt(), category: x.category || "", text: x.text,
        team: x.team || "", player: x.player || "", kind: x.kind || "", tag: x.tag || "" }));
      saveSentNotes(sent);
      savePendingNotes(q.filter((x) => !ids.has(x.id)));
      NOTES_PENDING_OPEN.ask = null;
      NOTES_PENDING_OPEN.part = 0;
      updatePendingBadge();
      notesToast("Moved " + ids.size + (ids.size === 1 ? " note" : " notes") + " to Saved Notes");
      redraw();
    };
    no.onclick = () => { NOTES_PENDING_OPEN.ask = null; paintAsk(); showFlash("Kept in the pending log. Tap Send all again, or use Copy all and paste them to Kong in chat."); };
  }
  send.onclick = () => {
    const q = loadPendingNotes();
    const ps = batchParts(q);
    const i = Math.min(part, ps.length - 1);
    const c = ps[i] || [];
    if (!c.length) return;
    const url = batchUrl(c, i + 1, ps.length);
    const start = () => { NOTES_PENDING_OPEN.ask = { ids: c.map((x) => x.id), part: i }; paintAsk(); };
    if (url.length > NOTES_URL_MAX) {
      copyNoteText(batchBody(c, i + 1, ps.length)).then(() => { start(); showFlash("That batch is too long to open in GitHub, even on its own. It is copied — paste it to Kong in chat."); })
        .catch(() => showFlash("Could not open GitHub or copy. Use Copy all.", true));
      return;
    }
    const opened = window.open(url, "_blank", "noopener");
    start();
    if (!opened) {
      copyNoteText(batchBody(c, i + 1, ps.length)).then(() => showFlash("The new tab was blocked. The batch is copied — paste it into GitHub, or send it to Kong in chat.")).catch(() => showFlash("Pop-up blocked. Use Copy all.", true));
      return;
    }
    showFlash(ps.length > 1 ? "GitHub opened with part " + (i + 1) + " of " + ps.length + ". Tap Submit issue there, then answer below." : "GitHub opened in a new tab. Tap Submit issue there, then answer below.");
  };
  copy.onclick = () => {
    const q = loadPendingNotes();
    if (!q.length) return;
    copyNoteText(batchText(q)).then(() => showFlash("Copied all " + q.length + " notes. Paste them to Kong in chat.")).catch(() => showFlash("Copy failed. Try again.", true));
  };
  box.append(actions, ask, flash);
  if (parts.length > 1) box.append(nel("p", "notes-hint meta", "This batch is too long for one GitHub link, so it is split into " + parts.length + " parts. Send each part."));
  box.append(nel("p", "notes-hint meta", "If GitHub asks you to sign in, sign in once and tap Submit issue. Or use Copy all and paste them to Kong in chat."));
  paintAsk();
  return box;
}

function renderNotes(app) {
  const page = nel("div", "notes-page");
  const roster = notesRoster();
  const counts = noteCounts();
  function go(team, player) { if (NOTES_EDIT) { NOTES_EDIT = null; } NOTES_NAV.back = null; NOTES_NAV.team = team || ""; NOTES_NAV.player = player || ""; NOTES_NAV.q = ""; draw(); window.scrollTo(0, 0); }
  function backBar(label, fn) {
    if (NOTES_EDIT && NOTES_NAV.back) return nel("span");
    const b = nel("button", "notes-back", "‹ " + label);
    b.type = "button";
    b.onclick = fn;
    return b;
  }
  function teamHeader(team) {
    const c = club(team);
    const head = nel("div", "notes-teamhead");
    const logo = nel("img", "notes-logo");
    logo.src = c.logo; logo.alt = ""; logo.loading = "lazy";
    logo.onerror = () => { logo.style.visibility = "hidden"; };
    head.append(logo, nel("h2", "", team + " · " + (NFL_TEAM_NAMES[team] || "")));
    head.style.setProperty("--tc", c.primary);
    return head;
  }
  function draw() {
    page.textContent = "";
    const team = NOTES_NAV.team, player = NOTES_NAV.player;
    drawViews();
    if (!NOTES_EDIT) page.append(renderPendingLog(draw));
    updatePendingBadge();
  }
  function drawViews() {
    const team = NOTES_NAV.team, player = NOTES_NAV.player;
    if (team && player) { drawPlayer(team, player); return; }
    if (team === "*") {
      const host = nel("div");
      const paintLog = () => { host.textContent = ""; host.append(renderNotesLog((sc) => !sc.team, true)); };
      paintLog();
      page.append(backBar("All teams", () => go()), renderNoteComposer({ team: "", player: "" }, paintLog), nel("h2", "", "General notes"), host);
      return;
    }
    if (team) { drawTeam(team); return; }
    drawHome();
  }
  function playerButton(team, p) {
    const n = counts.byPlayer[team + "|" + p.key] || 0;
    const b = nel("button", "notes-player");
    b.type = "button";
    b.append(nel("span", "np-pos", p.pos || "—"), nel("span", "np-name", p.name));
    if (n) b.append(nel("span", "np-count", String(n)));
    b.onclick = () => go(team, p.name);
    return b;
  }
  function drawHome() {
    page.append(nel("p", "lead meta", "Pick a team, then a player, and add your note. Everything you send also lands in the Saved Notes log below."));
    const search = nel("input", "notes-search");
    search.type = "search";
    search.placeholder = "Search a player or team…";
    search.setAttribute("aria-label", "Search players or teams");
    search.autocomplete = "off";
    search.value = NOTES_NAV.q || "";
    const results = nel("div", "notes-results");
    const grid = nel("div", "notes-teams");
    const general = nel("button", "notes-general", "General note (not tied to a team)");
    general.type = "button";
    general.onclick = () => go("*");
    Object.keys(NFL_TEAM_NAMES).forEach((t) => {
      const c = club(t);
      const b = nel("button", "notes-team");
      b.type = "button";
      b.style.setProperty("--tc", c.primary);
      const logo = nel("img", "notes-logo");
      logo.src = c.logo; logo.alt = ""; logo.loading = "lazy";
      logo.onerror = () => { logo.style.visibility = "hidden"; };
      b.append(logo, nel("span", "nt-abbr", t), nel("span", "nt-name", NFL_TEAM_NAMES[t]));
      if (counts.byTeam[t]) b.append(nel("span", "np-count", String(counts.byTeam[t])));
      b.onclick = () => go(t);
      grid.append(b);
    });
    function paintSearch() {
      NOTES_NAV.q = search.value;
      const q = noteName(search.value);
      results.textContent = "";
      grid.hidden = !!q;
      if (!q) return;
      const hits = [];
      Object.keys(roster).forEach((t) => {
        if (t.toLowerCase() === q || noteName(NFL_TEAM_NAMES[t]).indexOf(q) === 0) {
          const b = nel("button", "notes-player");
          b.type = "button";
          b.append(nel("span", "np-pos", t), nel("span", "np-name", (NFL_TEAM_NAMES[t] || "") + " — open the team"));
          b.onclick = () => go(t);
          results.append(b);
        }
        roster[t].forEach((p) => { if (p.key.indexOf(q) >= 0) hits.push([t, p]); });
      });
      hits.slice(0, 40).forEach((h) => {
        const b = playerButton(h[0], h[1]);
        b.append(nel("span", "np-team", h[0]));
        results.append(b);
      });
      if (!results.children.length) {
        const add = nel("button", "notes-player");
        add.type = "button";
        add.append(nel("span", "np-pos", "+"), nel("span", "np-name", "No match. Open a team and add \"" + search.value.trim() + "\" there."));
        results.append(add);
      }
    }
    search.addEventListener("input", paintSearch);
    page.append(search, results, grid, general);
    paintSearch();
    page.append(nel("h2", "", "Saved Notes"), renderNotesLog(null, false));
  }
  function drawTeam(team) {
    page.append(backBar("All teams", () => go()), teamHeader(team));
    const teamBtn = nel("button", "notes-teamnote", "Team note: offense, line, coach, scheme" + (counts.byPlayer[team + "|"] ? "" : ""));
    teamBtn.type = "button";
    teamBtn.onclick = () => go(team, "\u0000team");
    page.append(teamBtn);
    const search = nel("input", "notes-search");
    search.type = "search";
    search.placeholder = "Search " + team + " players…";
    search.autocomplete = "off";
    search.setAttribute("aria-label", "Search this team's players");
    const list = nel("div", "notes-roster");
    function paint() {
      const q = noteName(search.value);
      list.textContent = "";
      let any = false;
      NOTE_POS_ORDER.concat([""]).forEach((pos) => {
        const rows = roster[team].filter((p) => (pos ? p.pos === pos : NOTE_POS_ORDER.indexOf(p.pos) < 0) && (!q || p.key.indexOf(q) >= 0));
        if (!rows.length) return;
        any = true;
        list.append(nel("h3", "notes-who", pos ? ({ QB: "Quarterbacks", RB: "Running backs", WR: "Receivers", TE: "Tight ends", K: "Kicker" })[pos] : "Others"));
        rows.forEach((p) => list.append(playerButton(team, p)));
      });
      if (!any) list.append(nel("p", "meta", roster[team].length ? "No player matches." : "No roster in this week's file for " + team + " (bye week?). Add a player below."));
    }
    search.addEventListener("input", paint);
    const addRow = nel("div", "notes-addrow");
    const addIn = nel("input", "notes-search");
    addIn.type = "text";
    addIn.placeholder = "Player not listed? Type the name";
    addIn.setAttribute("aria-label", "Add a player by name");
    const addBtn = nel("button", "notes-send", "Add note");
    addBtn.type = "button";
    addBtn.onclick = () => { const name = addIn.value.trim(); if (name) go(team, name); };
    addRow.append(addIn, addBtn);
    page.append(search, list, nel("h3", "notes-who", "Add a player"), addRow);
    paint();
    page.append(nel("h2", "", team + " notes"), renderNotesLog((sc) => sc.team === team, true));
  }
  function drawPlayer(team, player) {
    const isTeamNote = player === "\u0000team";
    page.append(backBar(team + " players", () => go(team)), teamHeader(team));
    const pname = isTeamNote ? "" : player;
    const found = (roster[team] || []).find((p) => p.key === noteName(pname));
    const key = noteName(pname);
    const host = nel("div");
    const paintLog = () => { host.textContent = ""; host.append(renderNotesLog((sc) => sc.team === team && (pname ? noteName(sc.player) === key : !sc.player), true)); };
    paintLog();
    page.append(renderNoteComposer({ team: team, player: pname, pos: found ? found.pos : "" }, paintLog),
      nel("h2", "", pname ? pname + " notes" : team + " team notes"), host);
  }
  draw();
  loadHubNotes().then(() => {
    if (state.tab !== "notes") return;
    const c = noteCounts();
    counts.byTeam = c.byTeam; counts.byPlayer = c.byPlayer;
    Object.assign(roster, notesRoster());
    const active = document.activeElement;
    if (!(active && active.tagName === "TEXTAREA")) draw();
  });
  app.append(page);
}

function render() {
  wrcTabWatch(); // War Room shout: once per entry into the War Room tab.
  lrcTabWatch(); // Locker Room Chatter clip: once per entry into the Locker Room tab.
  if (typeof closeAllTips === "function") closeAllTips();
  setTimeout(updateBackBtn, 0);
  const reviewWeek = state.review && state.review.week ? state.review.week : "";
  const title = { home: "Home", scriptpick: "Game Script", statspick: "Team & Player Stats", stats: (state.statsFor && state.statsFor.name ? state.statsFor.name + " · Season stats" : "Season stats"), board: "Board", games: "Matchups", match: "Matchup", calc: "Calculator", bankroll: "Bankroll", slip: "Bet slip", review: reviewWeek ? ("Week " + reviewWeek + " Review") : "Review", streaks: "Alt streaks", warroom: "War Room", juicy: "Juicy Matchup", locker: lockerTitle(), refs: refsTitle(), notes: "Notes", shame: "Hall of Shame", player: state.player || "Player" };
  const live = document.getElementById("week-live");
  if (live && state.data) live.textContent = "WEEK " + state.data.week + " LIVE SIM";
  document.getElementById("title").textContent = title[state.tab] || "Board";
  const slipN = loadSlip().length;
  const badge = document.getElementById("slip-count");
  if (badge) {
    badge.textContent = String(slipN);
    badge.hidden = slipN === 0;
  }
  const when = state.data ? state.data.generated_at : "no file yet";
  document.getElementById("stamp").textContent = state.data
    ? "Week " + state.data.week + " · " + (state.data.n_sims ? state.data.n_sims.toLocaleString() + " draws · " : "") + formatUpdatedCt(when)
      + (state.sync ? " · " + state.sync : "")
    : "No published week. Run nfl-publish.";
  const navTab = state.tab === "home" ? "home" : state.tab === "player" || state.tab === "stats" ? "board" : state.tab === "match" ? (state.matchPane === "script" ? "scriptpick" : state.matchPane === "stats" ? "statspick" : "games") : state.tab;
  document.body.dataset.tab = state.tab;
  document.body.dataset.pane = state.tab === "match" ? (state.matchPane || "sim") : "";
  if (state.tab === "match" && state.matchPane === "script") document.getElementById("title").textContent = "Game Script";
  if (state.tab === "match" && state.matchPane === "stats") document.getElementById("title").textContent = "Team & Player Stats";
  if (state.tab === "match" && state.matchPane === "last") document.getElementById("title").textContent = "Last Meeting";
  if (state.tab === "match" && state.matchPane === "pocket") document.getElementById("title").textContent = "Pocket Clock";
  if (state.tab === "match" && state.matchPane === "line") document.getElementById("title").textContent = "Line Matchup";
  document.querySelectorAll("nav button").forEach(btn => btn.classList.toggle("on", btn.dataset.tab === navTab));
  const app = document.getElementById("app");
  app.innerHTML = "";
  if (state.tab === "home") {
    renderHome(app);
    scrubText(app);
    syncStickyVars();
    updateHomeBtn();
    return;
  }
  if (!state.data && state.tab !== "notes" && state.tab !== "shame") {
    app.textContent = "The week file did not load. Use Refresh when a new JSON is published.";
    return;
  }
  if (state.tab === "notes") {
    renderNotes(app);
    scrubText(app);
    syncStickyVars();
    return;
  }
  if (state.tab === "board" || state.tab === "games" || state.tab === "calc" || state.tab === "player") app.append(rosterPill());
  if (state.tab === "board") renderBoard(app);
  else if (state.tab === "games") renderGames(app);
  else if (state.tab === "match") renderMatch(app);
  else if (state.tab === "calc") renderCalc(app);
  else if (state.tab === "bankroll") renderBankroll(app);
  else if (state.tab === "slip") renderSlip(app);
  else if (state.tab === "review") renderReview(app);
  else if (state.tab === "streaks") renderStreaks(app);
  else if (state.tab === "warroom") renderWarRoom(app);
  else if (state.tab === "locker") renderLocker(app);
  else if (state.tab === "refs") renderRefs(app);
  else if (state.tab === "shame") renderShame(app);
  else if (state.tab === "juicy") renderJuicy(app);
  else if (state.tab === "stats") renderStats(app);
  else if (state.tab === "scriptpick" || state.tab === "statspick") renderGamePicker(app, state.tab === "scriptpick" ? "script" : "stats");
  else renderPlayer(app);
  if (state.tab !== "stats" && !app.querySelector(".jump-nav")) insertJumpNav(app, [], null);
  if (state.tab === "warroom") enhanceWarRoom(app);
  scrubText(app);
  if (typeof linkifyPlayerNames === "function") linkifyPlayerNames(app);
  syncStickyVars();
  updateHomeBtn();
}

// v79: safety net so a stray null/NaN from a data file never shows up as raw text.
// Injury/news notes: never cut mid-word. Older week files were capped at 80
// characters in the pipeline; tidy the stump. After the next publish the
// full ESPN recap is stored, and long notes get a more/less toggle.
const NOTE_CLAMP = 150;
function tidyNote(text, cap) {
  const t = String(text == null ? "" : text).replace(/\s+/g, " ").trim();
  if (!t) return "";
  const limit = cap == null ? Infinity : cap;
  const unfinished = !/[.!?…)"”']$/.test(t);
  let out = t;
  if (out.length > limit) {
    const slice = out.slice(0, limit);
    const cut = slice.replace(/\s+\S*$/, "").trim() || slice.trim();
    out = cut;
  } else if (unfinished && /\s\S+$/.test(out)) {
    // Source was sliced mid-word (often at 80 chars). Drop the stump.
    out = out.replace(/\s+\S+$/, "").trim();
  }
  if (out.length < t.length && !/[.!?…]$/.test(out)) out += "…";
  return out;
}
function noteBlock(text, longText) {
  const short = String(text == null ? "" : text).replace(/\s+/g, " ").trim();
  const longer = String(longText == null ? "" : longText).replace(/\s+/g, " ").trim();
  const full = longer && longer.length > short.length ? (short && longer.indexOf(short) !== 0 ? short + " " + longer : longer) : short;
  const wrap = document.createElement("span");
  wrap.className = "note-block";
  if (!full) return wrap;
  const body = document.createElement("span");
  body.className = "note-body";
  // Need a more/less only when we actually have more text to show.
  const needsToggle = full.length > NOTE_CLAMP && tidyNote(full, NOTE_CLAMP) !== full;
  if (!needsToggle) {
    body.textContent = tidyNote(full);
    wrap.append(body);
    return wrap;
  }
  let open = false;
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "note-more";
  const paint = () => {
    body.textContent = open ? full : tidyNote(full, NOTE_CLAMP);
    btn.textContent = open ? "less" : "more";
    btn.setAttribute("aria-expanded", open ? "true" : "false");
  };
  btn.onclick = (event) => { event.preventDefault(); event.stopPropagation(); open = !open; paint(); };
  paint();
  wrap.append(body, " ", btn);
  return wrap;
}
function fillNote(el, prefix, text, longText) {
  el.textContent = "";
  if (prefix) el.append(document.createTextNode(prefix));
  const block = noteBlock(text, longText);
  if (block.textContent) el.append(block);
  return el;
}

function scrubText(root) {
  // Bye weeks and missed games leave blank cells in game logs; show a dash instead of a hole.
  root.querySelectorAll("td").forEach(td => { if (!td.children.length && !td.textContent.trim()) td.textContent = "–"; });
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const hits = [];
  let node;
  while ((node = walker.nextNode())) {
    if (/CLV (is )?null|\bNaN\b|\bundefined\b|\[object Object\]/.test(node.nodeValue)) hits.push(node);
  }
  hits.forEach(n => {
    n.nodeValue = n.nodeValue.replace(/CLV is null/g, "CLV is not tracked yet").replace(/CLV null/g, "CLV not tracked yet").replace(/\bNaN\b|\bundefined\b|\[object Object\]/g, "—");
  });
}

// v79: measure the sticky bars so the jump bar and Sim/Coaches tabs stack under the header exactly.
function syncStickyVars() {
  const root = document.documentElement.style;
  const h = document.querySelector("header");
  const panes = document.querySelector(".match-panes");
  root.setProperty("--hdr-h", (h ? Math.round(h.getBoundingClientRect().height) : 64) + "px");
  root.setProperty("--panes-h", (panes ? Math.round(panes.getBoundingClientRect().height) : 0) + "px");
}
// v79: the title and update stamp scroll away; only the button bar stays pinned, so the header is slim.
(function slimHeader() {
  const hdr = document.querySelector("header");
  const titles = hdr && hdr.querySelector(".titles");
  if (hdr && titles && hdr.parentNode) {
    titles.classList.add("page-titles");
    hdr.parentNode.insertBefore(titles, hdr.nextSibling);
  }
})();
window.addEventListener("resize", () => { if (typeof syncStickyVars === "function") syncStickyVars(); });
window.addEventListener("orientationchange", () => setTimeout(syncStickyVars, 250));

function qPill(player) {
  if (player.injury_status !== "Q") return "";
  return " <span class='q'>Q" + (player.injury_note ? " " + tidyNote(player.injury_note, NOTE_CLAMP) : "") + "</span>";
}

function renderBoard(app) {
  const promo = document.createElement("button");
  promo.type = "button";
  promo.className = "slip home-streak";
  promo.innerHTML = "<div><strong>Alt line streaks</strong><div class='meta'>10 straight only matters if the price still pays.</div></div><span>Open</span>";
  promo.onclick = () => navTo("streaks");
  app.append(promo);
  const war = document.createElement("button");
  war.type = "button";
  war.className = "slip home-streak";
  war.innerHTML = "<div><strong>War Room</strong><div class='meta'>Four personas, one meeting ground, one Bet of the Night.</div></div><span>Open</span>";
  war.onclick = () => navTo("warroom");
  app.append(war);
  const locker = document.createElement("button");
  locker.type = "button";
  locker.className = "slip home-streak";
  locker.innerHTML = "<div><strong>Locker Room Chatter</strong><div class='meta'>32 teams. Tap a club for beat notes, pressers, and usage.</div></div><span>Open</span>";
  locker.onclick = () => navTo("locker");
  app.append(locker);
  const notesHome = document.createElement("button");
  notesHome.type = "button";
  notesHome.className = "slip home-streak";
  notesHome.innerHTML = "<div><strong>Notes</strong><div class='meta'>Send Kong a note or idea from this iPad. Everything stays saved in the hub.</div></div><span>Open</span>";
  notesHome.onclick = () => navTo("notes");
  app.append(notesHome);
  const f = state.filters;
  const sundayN = state.data.games.filter(game => game.day === "sunday" && !game.completed).length;
  const days = document.createElement("div");
  days.className = "seg";
  dayTabs(sundayN).forEach(([id, label]) => {
    const btn = document.createElement("button");
    btn.textContent = label;
    if (f.day === id) btn.className = "on";
    btn.onclick = () => { f.day = id; render(); };
    days.append(btn);
  });
  app.append(days);
  const cats = document.createElement("div");
  cats.className = "pills";
  [["", "🔥 All Props"], ["pass_yds", "🎯 Pass Yds"], ["rush_yds", "🏃 Rush Yds"], ["rec_yds", "🙌 Rec Yds"], ["receptions", "🧤 Receptions"], ["pass_td", "🚀 Pass TDs"], ["anytime_td", "🏈 Anytime TD"]].forEach(([id, label]) => {
    const btn = document.createElement("button");
    btn.textContent = label;
    if ((f.stat || "") === id) btn.className = id === "anytime_td" ? "on hot" : "on";
    btn.onclick = () => { f.stat = id; render(); };
    cats.append(btn);
  });
  app.append(cats);
  const box = document.createElement("div");
  box.className = "filters";
  box.append(field("search", f.q, v => { f.q = v; render(); }, "Search players"));
  box.append(select(games(), f.game, v => { f.game = v; render(); }, "All games"));
  box.append(select(teams(), f.team, v => { f.team = v; render(); }, "All teams"));
  box.append(select(["QB","RB","WR","TE","FB"], f.pos, v => { f.pos = v; render(); }, "All positions"));
  box.append(select(STATS, f.stat, v => { f.stat = v; render(); }, "All markets", MARKET));
  box.append(field("number", f.min, v => { f.min = v; render(); }, "Min %"));
  app.append(box);
  const list = document.createElement("div");
  list.className = "board";
  const found = rows();
  if (!found.length) {
    const empty = document.createElement("p");
    empty.className = "meta";
    empty.textContent = "No props match these filters.";
    app.append(empty);
  }
  found.slice(0, 80).forEach(row => list.append(propCard(row)));
  app.append(list);
}

function propCard(row) {
  const card = document.createElement("button");
  card.className = "card";
  paintTeam(card, row.player.team);
  card.append(logoEl(row.player.team, "wm"));
  const who = document.createElement("div");
  who.className = "who";
  who.append(avatarEl(row.player));
  const id = document.createElement("div");
  const title = document.createElement("div");
  title.className = "name";
  title.textContent = row.player.name;
  const chips = document.createElement("div");
  chips.className = "chips";
  chips.append(logoEl(row.player.team));
  const pos = document.createElement("span");
  pos.className = "pos " + (row.player.pos || "");
  pos.textContent = row.player.pos || "";
  const game = document.createElement("span");
  game.className = "chip";
  game.textContent = row.player.game || "";
  chips.append(pos, game);
  const dvp = row.player.dvp;
  if (dvp && dvp.rank) {
    const badge = document.createElement("span");
    const group = String(dvp.group || "").replace("_REC", "").replace("_RUSH", " rush").replace("_PASS", " pass");
    badge.className = "chip dvp " + (dvp.rank <= 8 ? "dvp-soft" : dvp.rank >= 25 ? "dvp-tough" : "");
    badge.textContent = "🛡️ " + (dvp.opp || "") + " #" + dvp.rank + " vs " + group;
    badge.title = (dvp.note || "") + " · rank 1 = most allowed";
    chips.append(badge);
  }
  if (row.player.injury_status === "Q") {
    const q = document.createElement("span");
    q.className = "q";
    fillNote(q, "Q · ", row.player.injury_note);
    chips.append(q);
  }
  id.append(title, chips);
  who.append(id);
  const hero = document.createElement("div");
  hero.className = "hero-box";
  const left = document.createElement("div");
  const market = document.createElement("div");
  market.className = "market";
  market.textContent = marketLabel(row.stat);
  const line = document.createElement("div");
  line.className = "line";
  line.textContent = bestLine(row);
  const fair = document.createElement("div");
  fair.className = "fair";
  fair.textContent = row.fair == null ? "Fair —" : "Fair " + priceText(row.fair);
  left.append(market, line, fair);
  const ring = document.createElement("div");
  ring.className = "ring " + toneClass(row.hit);
  ring.style.setProperty("--p", String(Math.max(4, Math.round(row.hit * 100))));
  const pct = document.createElement("span");
  pct.textContent = (Math.round(row.hit * 1000) / 10).toFixed(1) + "%";
  ring.append(pct);
  hero.append(left, ring);
  const foot = document.createElement("div");
  foot.className = "foot";
  const books = bookStrip(row);
  if (books) foot.append(books);
  else {
    const source = document.createElement("span");
    source.className = "meta";
    source.textContent = row.stat === "anytime_td" ? "YES only · enter a book price for EV" : "Proj .5 line · enter DK/FD line";
    foot.append(source);
  }
  const kelly = quarterKelly(row.hit, row.odds);
  if (kelly > 0) {
    const unit = document.createElement("span");
    unit.className = "meta";
    unit.textContent = kelly.toFixed(2) + "u quarter-Kelly · cap 1u";
    foot.append(unit);
  }
  if (row.edge != null && row.edge > 0.35) {
    const role = document.createElement("span");
    role.className = "caution";
    role.textContent = "Role/news discrepancy";
    foot.append(role);
  } else if (row.player.usage_flag) {
    const caution = document.createElement("span");
    caution.className = "caution";
    caution.textContent = row.player.usage_flag === "high" ? "Hot usage" : "Usage caution";
    foot.append(caution);
  }
  card.append(who, hero, foot);
  card.onclick = () => openPlayer(row.player.name, row.stat, row.line);
  return card;
}

function bestLine(row) {
  if (row.stat === "anytime_td") return "1+ TD";
  const side = row.side === "under" ? "UNDER " : "OVER ";
  return side + fmtLine(row.line);
}

function bookLabel(key, offer, row, best) {
  const tag = key.toUpperCase();
  if (row.stat === "anytime_td") return (best ? "BEST: " : "") + tag + " YES " + priceText(offer.yes);
  if (best) {
    const price = row.side === "under" ? offer.under : offer.over;
    return "BEST: " + tag + " " + row.side.toUpperCase() + " " + fmtLine(offer.line) + " (" + priceText(price) + ")";
  }
  return tag + " " + fmtLine(offer.line) + " (" + priceText(offer.over) + ")";
}

function bookStrip(row) {
  const books = row.block.books;
  if (!books) return null;
  const wrap = document.createElement("div");
  wrap.className = "books";
  ["dk", "fd"].forEach(key => {
    const offer = books[key];
    if (!offer) return;
    const best = (row.block.best_book || "").toLowerCase() === key;
    const pill = document.createElement("span");
    pill.className = "book " + key + (best ? " best" : "");
    pill.textContent = bookLabel(key, offer, row, best);
    if (offer.move != null && offer.open != null && Number(offer.move) !== 0) {
      const mv = document.createElement("span");
      mv.className = "chip line-move " + (offer.move > 0 ? "up" : "down");
      const arrow = offer.move > 0 ? "↑" : "↓";
      mv.textContent = arrow + Math.abs(+offer.move) + " from " + offer.open;
      mv.append(" ", tipBtn("line_move"));
      wrap.append(mv);
    } else if (offer.clv != null) {
      const mv = document.createElement("span");
      mv.className = "chip line-move " + (offer.clv > 0 ? "up" : "down");
      mv.textContent = "CLV " + (offer.clv > 0 ? "+" : "") + offer.clv;
      mv.append(" ", tipBtn("clv"));
      wrap.append(mv);
    }
    wrap.append(pill);
  });
  if (row.edge != null) {
    const badge = document.createElement("span");
    badge.className = "evbadge" + (row.edge > 0 ? " up" : "");
    badge.textContent = (row.edge >= 0 ? "+" : "") + (row.edge * 100).toFixed(1) + "% EV";
    wrap.append(badge);
  }
  const sim = document.createElement("span");
  sim.className = "chip";
  sim.textContent = row.stat === "anytime_td"
    ? "Sim " + (Math.round(row.block.mean * 1000) / 10).toFixed(1) + "%"
    : "Sim " + row.block.mean;
  wrap.append(sim);
  return wrap;
}

function fillBook(player, stat) {
  const block = player && player.stats && player.stats[stat];
  if (!block || !block.books) return;
  const offer = block.books[(block.best_book || "dk").toLowerCase()] || block.books.dk || block.books.fd;
  if (!offer) return;
  state.line = offer.line != null ? offer.line : block.line;
  if (stat === "anytime_td") {
    state.side = "over";
    if (offer.yes != null) state.odds = String(offer.yes);
    return;
  }
  state.side = block.board_side === "under" ? "under" : "over";
  const price = state.side === "under" ? offer.under : offer.over;
  if (price != null) state.odds = String(price);
}

function bookPicks(player, stat) {
  const books = player.stats[stat] && player.stats[stat].books;
  if (!books) return null;
  const row = document.createElement("div");
  row.className = "pills";
  ["dk", "fd"].forEach(key => {
    const offer = books[key];
    if (!offer) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "book " + key;
    const price = stat === "anytime_td" ? offer.yes : offer.over;
    btn.textContent = key.toUpperCase() + " " + fmtLine(offer.line) + " (" + priceText(price) + ")";
    btn.onclick = () => {
      state.line = offer.line;
      state.side = "over";
      if (price != null) state.odds = String(price);
      render();
    };
    row.append(btn);
  });
  return row;
}

function renderGames(app) {
  const f = state.filters;
  const sundayN = state.data.games.filter(game => game.day === "sunday" && !game.completed).length;
  const days = document.createElement("div");
  days.className = "seg";
  dayTabs(sundayN).forEach(([id, label]) => {
    const btn = document.createElement("button");
    btn.textContent = label;
    if (f.day === id) btn.className = "on";
    btn.onclick = () => { f.day = id; render(); };
    days.append(btn);
  });
  app.append(days);
  const grid = document.createElement("div");
  grid.className = "games";
  state.data.games.forEach(game => {
    if (game.completed) return;
    if (state.filters.day === "sunday" && game.day !== "sunday") return;
    if (state.filters.day === "monday" && game.day !== "monday") return;
    if (state.filters.day === "early" && !EARLY_DAYS.includes(game.day)) return;
    const card = document.createElement("article");
    card.className = "slip match-card";
    const away = club(game.away);
    const home = club(game.home);
    const split = document.createElement("div");
    split.className = "split";
    split.style.setProperty("--away", away.primary);
    split.style.setProperty("--home", home.primary);
    const left = document.createElement("div");
    left.className = "side";
    left.append(logoEl(game.away, "lg"), document.createTextNode(game.away));
    const right = document.createElement("div");
    right.className = "side right";
    right.append(document.createTextNode(game.home), logoEl(game.home, "lg"));
    split.append(left, right);
    const body = document.createElement("div");
    body.className = "match-body";
    const when = document.createElement("div");
    when.textContent = game.kickoff_ct || game.date || "";
    const pills = document.createElement("div");
    pills.className = "pills-inline";
    [game.spread_label || ("Spread " + (game.spread ?? "—")), "O/U " + (game.total ?? "—"), weatherBadge(game)].forEach(text => {
      const pill = document.createElement("span");
      pill.className = "chip";
      pill.textContent = text;
      pills.append(pill);
    });
    if (game.house_label) {
      const house = document.createElement("span");
      house.className = "chip house-line" + (game.house_flag ? " flag" : "");
      house.textContent = game.house_label + (game.house_flag ? "  ·  agrees with sim vs Vegas" : "");
      house.append(" ", tipBtn("house_line"));
      pills.append(house);
    }
    const go = document.createElement("button");
    go.className = "go";
    go.type = "button";
    go.textContent = "Simulate Matchup →";
    go.onclick = (event) => { event.stopPropagation(); openMatch(game.id); };
    const lmBtn = document.createElement("button");
    lmBtn.className = "lm-btn";
    lmBtn.type = "button";
    lmBtn.textContent = "📅 Last Meeting";
    lmBtn.onclick = (event) => { event.stopPropagation(); openMatch(game.id); state.matchPane = "last"; render(); window.scrollTo(0, 0); };
    body.append(when, pills, go, lmBtn);
    const pcB = pcBadge(game);
    if (pcB) body.append(pcB);
    const bp = gameParlays(game.id);
    if (bp) body.append(bp);
    const kn = keyNumbersEl(game, false);
    if (kn) body.append(kn);
    card.append(split, body);
    card.onclick = () => openMatch(game.id);
    grid.append(card);
  });
  app.append(grid);
}

function renderBankroll(app) {
  if (window.KongBankroll && KongBankroll.render) KongBankroll.render(app, state);
  else {
    const p = document.createElement("p");
    p.className = "meta";
    p.textContent = "Bankroll sim failed to load. Close the app and reopen it.";
    app.append(p);
  }
}

function renderCalc(app) {
  const names = state.data.players.filter(player => {
    const game = state.data.games.find(item => item.id === player.game);
    return !(game && game.completed);
  }).map(p => p.name).sort();
  const player = (state.override && state.override.name === state.player)
    ? state.override
    : (state.data.players.find(p => p.name === state.player) || state.data.players[0]);
  state.player = player.name;
  const stat = player.stats[state.stat] ? state.stat : Object.keys(player.stats)[0];
  state.stat = stat;
  const block = player.stats[stat];
  if (state.line == null) state.line = block.line ?? block.mean;
  if (!state.odds && block.books) fillBook(player, stat);
  const box = document.createElement("div");
  box.className = "filters";
  box.append(select(names, player.name, v => {
    state.override = null;
    state.player = v;
    const next = state.data.players.find(item => item.name === v);
    const nextStat = next && next.stats[state.stat] ? state.stat : Object.keys((next && next.stats) || {})[0];
    state.stat = nextStat;
    state.line = null;
    fillBook(next, nextStat);
    render();
  }, ""));
  box.append(select(Object.keys(player.stats), stat, v => { state.stat = v; state.line = null; fillBook(player, v); render(); }, "", MARKET));
  const stepper = document.createElement("div");
  stepper.className = "stepper";
  const down = document.createElement("button");
  down.type = "button";
  down.textContent = "−0.5";
  down.onclick = () => { state.line = Math.round((Number(state.line) - 0.5) * 2) / 2; render(); };
  const line = document.createElement("input");
  line.type = "number";
  line.step = "0.5";
  line.value = state.line;
  line.setAttribute("aria-label", "Line");
  line.onblur = () => { state.line = Number(line.value); render(); };
  const up = document.createElement("button");
  up.type = "button";
  up.textContent = "+0.5";
  up.onclick = () => { state.line = Math.round((Number(state.line) + 0.5) * 2) / 2; render(); };
  stepper.append(down, line, up);
  const odds = document.createElement("input");
  odds.placeholder = "Book odds";
  odds.value = state.odds;
  odds.setAttribute("aria-label", "Book odds");
  odds.onblur = () => { state.odds = odds.value; render(); };
  box.append(stepper, odds);
  const picks = bookPicks(player, stat);
  if (picks) box.append(picks);
  app.append(box);
  drawQuote(app, player, stat, block, Number(state.line));
}

function renderPlayer(app) {
  const player = state.data.players.find(p => p.name === state.player);
  if (!player) { state.tab = "board"; render(); return; }
  const head = document.createElement("p");
  head.innerHTML = "<strong>" + player.name + "</strong> " + player.pos + " " + player.team + " vs " + player.opp
    + "<br><span class='meta'>" + (player.move ? "Roster move: " + player.move + ". " : "") + (player.defense || "No defense rank") + ". Out: " + ((player.out || []).join(", ") || "none on the latest report") + "</span>";
  app.append(head);
  app.append(statsButton(player));
  const grid = splitsGrid(player);
  if (grid) app.append(grid);
  Object.keys(player.stats).forEach(stat => {
    const btn = document.createElement("button");
    btn.className = "ghost";
    btn.textContent = marketLabel(stat);
    btn.onclick = () => { pushNav(); state.stat = stat; state.line = player.stats[stat].line ?? player.stats[stat].mean; state.tab = "calc"; render(); };
    app.append(btn);
  });
  const block = player.stats[state.stat] || player.stats[Object.keys(player.stats)[0]];
  const stat = player.stats[state.stat] ? state.stat : Object.keys(player.stats)[0];
  drawQuote(app, player, stat, block, Number(state.line ?? block.line ?? block.mean));
}

function drawQuote(app, player, stat, block, line) {
  const p = block.line != null && Number(line) === Number(block.line) ? learnAdjust(stat, probs(block.q, line), block) : probs(block.q, line);
  const card = document.createElement("article");
  card.className = "calc-hero";
  paintTeam(card, player.team);
  card.style.background = "linear-gradient(120deg, " + club(player.team).primary + " 0%, rgba(7,11,20,0.2) 46%, " + club(player.team).secondary + " 140%), rgba(17,25,42,0.82)";
  card.append(logoEl(player.team, "wm"));
  const who = document.createElement("div");
  who.className = "who";
  who.append(avatarEl(player, "lg"), logoEl(player.team, "lg"));
  const id = document.createElement("div");
  const title = document.createElement("div");
  title.className = "name";
  title.textContent = player.name;
  const sub = document.createElement("div");
  sub.className = "chips";
  const pos = document.createElement("span");
  pos.className = "pos " + (player.pos || "");
  pos.textContent = player.pos || "";
  const mk = document.createElement("span");
  mk.className = "market";
  mk.textContent = marketLabel(stat) + " " + fmtLine(line);
  sub.append(pos, mk);
  if (player.injury_status === "Q") {
    const q = document.createElement("span");
    q.className = "q";
    q.textContent = "Q";
    sub.append(q);
  }
  if (player.practice && player.practice.status) {
    const pr = document.createElement("span");
    pr.className = "chip";
    pr.textContent = "🩺 " + practiceText(player.practice);
    sub.append(pr);
  }
  const mean = document.createElement("div");
  mean.className = "meta";
  mean.textContent = "Median " + (block.q ? block.q[50] : "—") + " · Mean " + block.mean + (player.defense ? " · " + player.defense : "") + (weatherFor(player) ? " · " + weatherFor(player) : "");
  if (player.pos === "QB" && player.untargeted_rate != null) {
    mean.textContent += " · Untargeted " + (Math.round(player.untargeted_rate * 1000) / 10).toFixed(1) + "%";
  }
  id.append(title, sub, mean);
  who.append(id);
  const fairOver = fairAmerican(p.over, p.push);
  const fairUnder = fairAmerican(p.under, p.push);
  const dual = document.createElement("div");
  dual.className = "dual";
  [["over", "OVER", p.over, fairOver], ["under", "UNDER", p.under, fairUnder]].forEach(([cls, label, prob, fair]) => {
    const tile = document.createElement("button");
    tile.type = "button";
    tile.className = "statcard " + cls + (state.side === cls ? " on" : "");
    tile.innerHTML = "<div class='k'>" + label + " " + Math.round(prob * 100) + "%</div><div class='v'>" + priceText(fair) + "</div><div class='meta'>Fair " + priceText(fair) + "</div>";
    tile.onclick = () => { state.side = cls; render(); };
    dual.append(tile);
  });
  card.append(who, dual);
  const note = document.createElement("div");
  note.className = "meta";
  note.textContent = block.line_source === "live" && block.line != null
    ? "Live DK line " + fmtLine(block.line)
    : "No live DK line posted yet — enter your DraftKings/FanDuel line above";
  if (p.push) note.textContent += " · Push " + pct(p.push);
  if (p.raw) note.textContent += " · Review-adjusted (raw sim over " + pct(p.raw.over) + ")";
  card.append(note);
  const ladder = altLadderEl(stat, block);
  if (ladder) card.append(ladder);
  const odds = parseOdds(state.odds);
  if (odds != null) {
    const win = state.side === "under" ? p.under : p.over;
    const ev = evPerUnit(win, odds, p.push);
    const badge = document.createElement("div");
    badge.className = "ev";
    badge.textContent = "EV " + pct(ev) + " at " + priceText(odds) + " " + state.side.toUpperCase();
    card.append(badge);
  }
  const grid = splitsGrid(player);
  if (grid) card.append(grid);
  card.append(statsButton(player));
  const save = document.createElement("button");
  save.className = "primary";
  save.textContent = "Save to slip";
  save.onclick = () => {
    const slip = loadSlip();
    slip.unshift({ id: Date.now(), player: player.name, game: player.game, stat, line, side: state.side, odds, p: state.side === "under" ? p.under : p.over, result: null });
    localStorage.setItem("kong-nfl-slip", JSON.stringify(slip.slice(0, 100)));
    navTo("slip");
  };
  card.append(save);
  app.append(card);
  app.append(chart(block.q, line));
  const slider = document.createElement("input");
  slider.type = "range";
  const lo = block.q[5], hi = block.q[95];
  slider.min = String(lo);
  slider.max = String(Math.max(hi, lo + 0.5));
  slider.step = "0.5";
  slider.value = String(line);
  slider.setAttribute("aria-label", "Line slider");
  slider.oninput = () => { state.line = Number(slider.value); state.tab = state.tab === "player" ? "player" : "calc"; render(); };
  app.append(slider);
}

function renderSlip(app) {
  renderSlipReviews(app);
  const savedHead = document.createElement("p");
  savedHead.className = "sr-h sr-saved";
  savedHead.textContent = "Saved legs (this device)";
  app.append(savedHead);
  const slip = loadSlip();
  const graded = slip.filter(row => row.result);
  const wins = graded.filter(row => row.result === "win").length;
  let units = 0;
  graded.forEach(row => {
    if (row.result === "push") return;
    if (row.result === "loss") { units -= 1; return; }
    const odds = row.odds || -110;
    units += odds > 0 ? odds / 100 : 100 / Math.abs(odds);
  });
  const summary = document.createElement("p");
  summary.textContent = graded.length
    ? "Record " + wins + "-" + graded.filter(r => r.result === "loss").length + ", " + units.toFixed(2) + " units"
    : "No graded picks yet. Saved picks stay on this iPad.";
  app.append(summary);
  const gameKeys = slip.map(row => row.game).filter(Boolean);
  if (gameKeys.some((game, index) => gameKeys.indexOf(game) !== index)) {
    const warn = document.createElement("p");
    warn.className = "caution";
    warn.textContent = "Same-game parlay: these legs are one game, not separate bets. Do not add the quarter-Kelly sizes together.";
    app.append(warn);
  }
  slip.forEach(row => {
    const card = document.createElement("article");
    card.className = "slip";
    card.innerHTML = "<strong>" + row.player + "</strong> " + marketLabel(row.stat) + " " + row.line + " " + String(row.side || "").toUpperCase()
      + "<div class='meta'>" + pct(row.p) + (row.result ? " · " + row.result : "") + "</div>";
    ["win", "loss", "push"].forEach(result => {
      const btn = document.createElement("button");
      btn.textContent = result;
      btn.onclick = () => { row.result = result; saveSlip(slip); render(); };
      card.append(btn);
    });
    app.append(card);
  });
}

function chart(q, line) {
  const wrap = document.createElement("div");
  wrap.className = "chart";
  const lo = q[2], hi = q[98];
  const bins = 12;
  const width = (hi - lo) / bins || 1;
  const counts = Array(bins).fill(0);
  for (let i = 0; i <= 100; i++) {
    const idx = Math.min(bins - 1, Math.max(0, Math.floor((q[i] - lo) / width)));
    counts[idx] += 1;
  }
  const max = Math.max(...counts, 1);
  counts.forEach((count, idx) => {
    const left = lo + idx * width;
    const row = document.createElement("div");
    row.className = "bar";
    const label = document.createElement("span");
    label.textContent = left.toFixed(0);
    const track = document.createElement("span");
    const bar = document.createElement("i");
    if (left <= line && line < left + width) {
      bar.className = "mark";
      row.classList.add("threshold");
    } else if (left + width <= line) bar.className = "under";
    else bar.className = "over";
    bar.style.width = Math.round(100 * count / max) + "%";
    track.append(bar);
    const n = document.createElement("span");
    n.textContent = String(count);
    row.append(label, track, n);
    wrap.append(row);
  });
  return wrap;
}


const navStack = [];
const NAV_KEYS = ["tab", "matchPane", "pickPane", "player", "stat", "line", "odds", "side", "gameId", "override", "sim", "live", "statsFor", "warOpen", "reviewWeek", "statsYear", "lockerTeam", "lockerFilter", "refName"];
function snapNav() {
  const snap = { y: window.scrollY, outs: Object.assign({}, state.outs || {}) };
  NAV_KEYS.forEach(key => { snap[key] = state[key]; });
  return snap;
}
function pushNav() {
  navStack.push(snapNav());
  try { history.pushState({ kong: navStack.length }, ""); } catch (err) {}
}
function goBack() {
  const s = navStack.pop();
  if (!s) return;
  // Restore the exact view, including the sim that was already run. No re-sim.
  NAV_KEYS.forEach(key => { state[key] = s[key]; });
  state.outs = s.outs || {};
  render();
  requestAnimationFrame(() => window.scrollTo(0, s.y || 0));
}
window.addEventListener("popstate", () => { if (navStack.length) goBack(); });
function updateBackBtn() {
  let btn = document.getElementById("kong-back");
  if (!btn) {
    btn = document.createElement("button");
    btn.id = "kong-back";
    btn.type = "button";
    btn.className = "kong-back";
    btn.textContent = "\u2190 Back";
    btn.setAttribute("aria-label", "Back to previous page");
    btn.onclick = () => { if (history.state && history.state.kong) history.back(); else goBack(); };
    const top = document.querySelector("header .top");
    if (top) top.insertBefore(btn, top.firstChild);
    else document.body.appendChild(btn);
  }
  btn.hidden = !navStack.length;
  btn.style.display = navStack.length ? "inline-flex" : "none";
}

function navTo(tab) {
  if (state.tab === tab && !(tab === "locker" && state.lockerTeam) && !(tab === "refs" && state.refName)) { render(); return; }
  pushNav();
  state.tab = tab;
  if (tab === "locker") state.lockerTeam = null;
  if (tab === "refs") state.refName = "";
  render();
  window.scrollTo(0, 0);
}

function openPlayer(name, stat, line) {
  const player = state.data && state.data.players.find(item => item.name === name);
  if (stat) {
    state.player = name;
    state.stat = stat;
    state.line = line;
    if (player) fillBook(player, stat);
  }
  openPlayerDossier({ name, pos: player && player.pos, team: player && player.team, espn_id: player && player.espn_id, game: player && player.game }, player && player.team);
}

function games() { return state.data.games.map(g => g.id); }
function teams() { return [...new Set(state.data.players.map(p => p.team))].sort(); }
function select(options, value, on, blank, labels) {
  const node = document.createElement("select");
  if (blank) node.append(new Option(blank, ""));
  options.forEach(opt => node.append(new Option(labels && labels[opt] ? labels[opt] : opt, opt)));
  node.value = value || "";
  node.onchange = () => on(node.value);
  return node;
}
function field(type, value, on, label) {
  const node = document.createElement("input");
  node.type = type;
  node.placeholder = label;
  node.setAttribute("aria-label", label);
  node.value = value ?? "";
  node.oninput = () => on(node.value);
  return node;
}
function pct(n) { return (Math.round(n * 1000) / 10) + "%"; }
function loadSlip() { try { return JSON.parse(localStorage.getItem("kong-nfl-slip") || "[]"); } catch (err) { return []; } }
function saveSlip(rows) { localStorage.setItem("kong-nfl-slip", JSON.stringify(rows)); }

function weatherFor(player) {
  const game = (state.data.games || []).find(item => item.id === player.game);
  if (!game) return "";
  if (game.weather && game.weather.label) return weatherCompact((game.roof || "Outdoor") + " · " + game.weather.label);
  return game.roof || "";
}

function openMatch(id) {
  pushNav();
  state.matchPane = "sim";
  const same = state.sim && state.sim.gameId === id;
  state.gameId = id;
  state.tab = "match";
  if (!same) {
    state.sim = null;
    state.simModel = null;
    state.modelSplits = null;
    state.scenario = null;
    state.scenarioActive = false;
  }
  render();
}

function splitsGrid(player) {
  const splits = player && player.splits;
  if (!splits) return null;
  const wrap = document.createElement("div");
  wrap.className = "tiles";
  const success = splits.success && splits.success.matchup;
  const openPct = splits.open && splits.open.open_pct;
  const cards = [
    ["⚔️", "Vs Opponent", (splits.vs_opp && splits.vs_opp.log && splits.vs_opp.log.length && splits.vs_opp.line) || splits.last_vs || (splits.vs_opp && splits.vs_opp.line) || "No history", null],
    ["🛡️", "Defense vs Position", player.dvp && player.dvp.note ? player.dvp.note + (player.dvp.mult ? " · sim factor ×" + (+player.dvp.mult).toFixed(2) : "") : null, null],
    ["🏟️", "Indoor vs Outdoor", envLine(splits.env), null],
    ["🌤️", "Live Kickoff Weather", weatherCompact((splits.env && splits.env.sunday) || weatherFor(player)), null],
    ["📈", "Matchup Success Rate", (splits.success && splits.success.label) || "—", success],
    ["🔀", "Routes & Usage", routeLine(splits.routes), splits.routes && splits.routes.route_pct],
    ["📡", "Open % & Separation", openLine(splits.open), openPct],
  ];
  cards.forEach(([icon, title, body, meter]) => {
    if (!body) return;
    const card = document.createElement("article");
    card.className = "tile";
    const heading = document.createElement("h3");
    heading.textContent = icon + " " + title;
    const copy = document.createElement("div");
    copy.textContent = body;
    card.append(heading, copy);
    if (meter != null && Number.isFinite(+meter)) {
      const bar = document.createElement("div");
      bar.className = "mini";
      const fill = document.createElement("i");
      fill.style.width = Math.round(Math.max(0, Math.min(1, +meter)) * 100) + "%";
      bar.append(fill);
      card.append(bar);
    }
    wrap.append(card);
  });
  const history = vsHistory(splits.vs_opp);
  if (history) wrap.append(history);
  return wrap;
}

function vsHistory(versus) {
  const log = versus && Array.isArray(versus.log) ? versus.log : [];
  if (!log.length) return null;
  const card = document.createElement("article");
  card.className = "tile vs-history";
  const heading = document.createElement("h3");
  heading.textContent = "⚔️ Every game vs " + (log[0].opp || "this opponent") + " (" + log.length + ")";
  const table = document.createElement("table");
  table.className = "vs-log";
  const fmtDate = (row) => {
    if (!row.date) return "";
    const d = new Date(row.date + "T12:00:00");
    return isNaN(d) ? row.date : d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  };
  log.forEach(row => {
    const tr = document.createElement("tr");
    [fmtDate(row) || "—", row.season + " W" + row.week, row.line || ""].forEach(text => {
      const td = document.createElement("td");
      td.textContent = text;
      tr.append(td);
    });
    table.append(tr);
  });
  if (versus.line) {
    const tr = document.createElement("tr");
    tr.className = "avg";
    const td = document.createElement("td");
    td.colSpan = 3;
    td.textContent = "Average · " + versus.line;
    tr.append(td);
    table.append(tr);
  }
  card.append(heading, table);
  return card;
}

function envLine(env) {
  if (!env) return "";
  const inn = env.in_yds == null ? "n/a" : env.in_yds;
  const out = env.out_yds == null ? "n/a" : env.out_yds;
  return "Indoor " + inn + " (" + env.n_in + "g) · Outdoor " + out + " (" + env.n_out + "g)";
}

function routeLine(routes) {
  if (!routes || routes.routes_per_game == null) return "";
  return routes.routes_per_game + " routes/g · " + Math.round(routes.route_pct * 100) + "% route share · " + (routes.yprr == null ? "—" : routes.yprr) + " YPRR · " + (routes.tprr == null ? "—" : Math.round(routes.tprr * 1000) / 10 + "%") + " TPRR";
}

function openLine(open) {
  if (!open || open.open_pct == null) return "";
  const sep = open.sep == null ? "—" : open.sep;
  const delta = open.league_sep == null || open.sep == null ? "" : " (" + (open.sep - open.league_sep >= 0 ? "+" : "") + (Math.round((open.sep - open.league_sep) * 10) / 10) + " vs NFL)";
  const cushion = open.cushion == null ? "" : " · " + open.cushion + " yds cushion";
  return Math.round(open.open_pct * 1000) / 10 + "% Open · " + sep + " yds Sep" + delta + cushion;
}


function matchPaneBar(game) {
  const bar = document.createElement("div");
  bar.className = "match-panes";
  [["sim", "Sim"], ["script", "Game Script"], ["stats", "Team & Player Stats"], ["coaches", "Coaches"], ["last", "Last Meeting"], ["pocket", "⏱ Pocket Clock"], ["line", "⚔️ Line Matchup"]].forEach(([id, label]) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pane-tab" + (state.matchPane === id ? " on" : "");
    btn.textContent = label;
    btn.onclick = () => { state.matchPane = id; render(); window.scrollTo(0, 0); };
    bar.append(btn);
  });
  return bar;
}

function fmtCoach(value, kind) {
  if (value == null || value === "" || (typeof value === "number" && !Number.isFinite(value))) return "—";
  if (kind === "pct") return (Math.round(+value * 1000) / 10).toFixed(1) + "%";
  if (kind === "proe") return (value > 0 ? "+" : "") + Number(value).toFixed(1);
  if (kind === "epa") return (value > 0 ? "+" : "") + Number(value).toFixed(2);
  if (kind === "n") return String(Math.round(+value));
  return Number(value).toFixed(1);
}

function coachTable(title, id, rows, windows, guides) {
  const card = document.createElement("article");
  card.className = "slip coach-card";
  markSection(card, id);
  const h = document.createElement("h3");
  h.textContent = title;
  card.append(h);
  const table = document.createElement("table");
  table.className = "box coach-table";
  const head = document.createElement("thead");
  const hr = document.createElement("tr");
  ["Stat", "This season", "Last 3", "All time"].forEach(label => {
    const th = document.createElement("th");
    th.textContent = label;
    hr.append(th);
  });
  head.append(hr);
  table.append(head);
  const body = document.createElement("tbody");
  const szn = windows.season || {};
  const l3 = windows.last3 || {};
  const all = windows.all || {};
  rows.forEach(([key, label, kind, guide]) => {
    const a = szn[key], b = l3[key], c = all[key];
    if (a == null && b == null && c == null) return;
    const tr = document.createElement("tr");
    const name = document.createElement("td");
    name.textContent = label;
    if (guide) name.append(" ", tipBtn(guide));
    tr.append(name);
    [szn, l3, all].forEach(win => {
      const val = win[key];
      const td = document.createElement("td");
      td.className = "num";
      let text = fmtCoach(val, kind);
      if (key === "fourth_agg" && win.fourth_n) {
        text += " · " + (win.fourth_go != null ? win.fourth_go + "/" : "") + win.fourth_n;
      }
      td.textContent = text;
      tr.append(td);
    });
    body.append(tr);
  });
  table.append(body);
  const scroll = document.createElement("div");
  scroll.className = "table-scroll";
  scroll.append(table);
  card.append(scroll);
  const notes = [];
  if (all.stint) notes.push("All time is this stint (" + all.stint + "), this team only.");
  if (all.tenure_note) notes.push(all.tenure_note);
  if (all.tendency_note) notes.push(all.tendency_note);
  if (all.coverage_note) notes.push(all.coverage_note);
  if (all.sample && all.sample !== "current stint with this team only") notes.push(all.sample);
  if (all.points_from && all.tendency_from) notes.push("Points go back to " + all.points_from + ". Play tendencies start in " + all.tendency_from + ".");
  if (szn.games != null) notes.push("Sample: " + (szn.games || 0) + " season games, " + (l3.games || 0) + " last-3, " + (all.games || 0) + " all-time.");
  if (notes.length) {
    const p = document.createElement("p");
    p.className = "hint";
    p.textContent = notes.join(" ");
    card.append(p);
  }
  return card;
}

const HC_OFF_ROWS = [
  ["pts_for", "Pts scored / g", null, null],
  ["yds_pg", "Yards / g", null, null],
  ["proe", "PROE", "proe", "proe"],
  ["pass_rate", "Pass rate", "pct", null],
  ["early_down_pass", "Early-down pass", "pct", "early_down_pass"],
  ["fourth_agg", "4th-down go rate", "pct", "fourth_agg"],
  ["plays_pg", "Plays / g", null, "pace"],
  ["no_huddle", "No-huddle", "pct", "no_huddle"],
  ["motion", "Motion", "pct", "motion"],
  ["play_action", "Play action", "pct", "play_action"],
  ["shotgun", "Shotgun", "pct", "shotgun"],
  ["rz_pass", "RZ pass", "pct", "rz_pass"],
  ["epa_play", "EPA / play", "epa", "epa_split"],
  ["success", "Success rate", "pct", "epa_split"],
];
const HC_DEF_ROWS = [
  ["pts_against", "Pts allowed / g", null, null],
  ["yds_pg", "Yards allowed / g", "n", null],
  ["epa_play", "EPA / play allowed", "epa", "epa_split"],
  ["success", "Success allowed", "pct", "epa_split"],
  ["epa_pass", "EPA vs pass", "epa", "epa_split"],
  ["success_pass", "Success vs pass", "pct", "epa_split"],
  ["ypa", "YPA allowed", null, "epa_split"],
  ["epa_run", "EPA vs run", "epa", "epa_split"],
  ["success_run", "Success vs run", "pct", "epa_split"],
  ["ypc", "YPC allowed", null, "epa_split"],
];
const OC_ROWS = [
  ["proe", "PROE", "proe", "proe"],
  ["pass_rate", "Pass rate", "pct", null],
  ["play_action", "Play action", "pct", "play_action"],
  ["motion", "Motion", "pct", "motion"],
  ["shotgun", "Shotgun", "pct", "shotgun"],
  ["rz_pass", "RZ pass", "pct", "rz_pass"],
  ["personnel", "Top personnel", "raw", null],
  ["sack_rate", "Sack rate allowed", "pct", "press_allow"],
  ["pressure", "Pressure allowed", "pct", "press_allow"],
  ["plays_pg", "Plays / g", null, "pace"],
  ["epa_play", "EPA / play", "epa", "epa_split"],
  ["pts_for", "Pts / g", "n", null],
  ["yds_pg", "Yards / g", null, null],
];
const DC_ROWS = [
  ["blitz", "Blitz rate", "pct", "coach_blitz"],
  ["rushers", "Rushers / dropback", null, "coach_blitz"],
  ["plus_rush", "5+ rushers", "pct", "coach_blitz"],
  ["man", "Man coverage", "pct", "coach_man"],
  ["zone", "Zone coverage", "pct", "coach_man"],
  ["pressure", "Pressure rate", "pct", "press_allow"],
  ["epa_pass", "EPA vs pass", "epa", "epa_split"],
  ["success_pass", "Success vs pass", "pct", "epa_split"],
  ["ypa", "YPA allowed", null, "epa_split"],
  ["epa_run", "EPA vs run", "epa", "epa_split"],
  ["success_run", "Success vs run", "pct", "epa_split"],
  ["ypc", "YPC allowed", null, "epa_split"],
  ["pts_against", "Pts allowed / g", null, null],
  ["yds_pg", "Yards allowed / g", "n", null],
];

function fmtPersonnel(value) {
  if (!value || typeof value !== "object") return "—";
  return Object.entries(value).slice(0, 3).map(([k, v]) => k + " " + Math.round(+v * 100) + "%").join(" · ") || "—";
}

function coachTableWithPersonnel(title, id, rows, windows) {
  const card = coachTable(title, id, rows.filter(r => r[0] !== "personnel"), windows);
  const szn = (windows.season || {}).personnel;
  const l3 = (windows.last3 || {}).personnel;
  const all = (windows.all || {}).personnel;
  if (!szn && !l3 && !all) return card;
  const p = document.createElement("p");
  p.className = "meta";
  p.textContent = "Personnel  ·  season " + fmtPersonnel(szn) + "  ·  last 3 " + fmtPersonnel(l3) + "  ·  all " + fmtPersonnel(all);
  card.append(p);
  return card;
}

function renderCoaches(app, game) {
  const hint = document.createElement("p");
  hint.className = "hint";
  const meta = (state.data && state.data.v76) || {};
  const checked = meta.staff_checked ? " Staff table checked " + meta.staff_checked + "." : "";
  hint.textContent = "Head coaches are from nflverse game files. Coordinators are a curated 2026 table, current stint only." + checked + " Play tendencies start in 2018. Coverage labels are used in the sim only when this season's participation file loaded.";
  app.append(hint);
  const ids = [];
  ["away", "home"].forEach(key => {
    const side = game.engine && game.engine[key];
    if (!side) return;
    const pack = side.coaches || {};
    const team = side.team || game[key];
    const wrap = document.createElement("div");
    wrap.className = "coach-team";
    const h = document.createElement("h2");
    h.textContent = team + " coaches";
    wrap.append(h);
    const hc = pack.hc || {};
    const oc = pack.oc || {};
    const dc = pack.dc || {};
    const hcId = "sec-coach-" + key + "-hc";
    const ocId = "sec-coach-" + key + "-oc";
    const dcId = "sec-coach-" + key + "-dc";
    ids.push([hcId, team + " HC"], [ocId, team + " OC"], [dcId, team + " DC"]);
    const hcTitle = (hc.name || "Head coach") + "  ·  Head coach";
    wrap.append(coachTable(hcTitle + "  ·  offense", hcId, HC_OFF_ROWS, hc.offense || {}, null));
    wrap.append(coachTable((hc.name || "Head coach") + "  ·  defense", hcId + "-def", HC_DEF_ROWS, hc.defense || {}, null));
    let ocTitle = (oc.name || "Offensive coordinator") + "  ·  OC";
    if (oc.since) ocTitle += "  ·  since " + oc.since;
    if (oc.hc_calls_plays) ocTitle += "  ·  HC calls the offense";
    else if (oc.calls_plays) ocTitle += "  ·  play-caller";
    wrap.append(coachTableWithPersonnel(ocTitle, ocId, OC_ROWS, oc.stats || {}));
    let dcTitle = (dc.name || "Defensive coordinator") + "  ·  DC";
    if (dc.since) dcTitle += "  ·  since " + dc.since;
    if (dc.hc_calls_plays) dcTitle += "  ·  HC calls the defense";
    else if (dc.calls_plays) dcTitle += "  ·  play-caller";
    wrap.append(coachTable(dcTitle, dcId, DC_ROWS, dc.stats || {}));
    if (pack.note) {
      const n = document.createElement("p");
      n.className = "hint";
      n.textContent = pack.note;
      wrap.append(n);
    }
    app.append(wrap);
  });
  const jump = insertJumpNav(app, ids, app.querySelector(".match-panes"));
  addPaneJump(jump, "sim", "Sim");
}


function renderMatch(app) {
  const game = (state.data.games || []).find(item => item.id === state.gameId);
  if (!game || !game.engine) {
    app.textContent = "This game has no sim factors yet. Publish a new week file.";
    return;
  }
  const back = document.createElement("button");
  back.className = "ghost";
  back.textContent = state.matchPane === "script" ? "← All games · Game Script" : state.matchPane === "stats" ? "← All games · Team & Player Stats" : "← All matchups";
  back.onclick = () => navTo(state.matchPane === "script" ? "scriptpick" : state.matchPane === "stats" ? "statspick" : "games");
  app.append(back);
  if (!state.matchPane) state.matchPane = "sim";
  app.append(matchPaneBar(game));
  if (state.matchPane === "coaches") {
    renderCoaches(app, game);
    return;
  }
  if (state.matchPane === "last") {
    renderLastMeeting(app, game);
    return;
  }
  if (state.matchPane === "pocket") {
    renderPocketClock(app, game);
    return;
  }
  if (state.matchPane === "line") {
    renderLineMatchup(app, game);
    return;
  }
  const head = document.createElement("article");
  head.className = "scoreboard";
  const awayStyle = club(game.away);
  const homeStyle = club(game.home);
  head.style.background = "linear-gradient(90deg, " + awayStyle.primary + " 0%, " + awayStyle.primary + " 46%, " + homeStyle.primary + " 54%, " + homeStyle.primary + " 100%)";
  const split = document.createElement("div");
  split.className = "score-split";
  const left = document.createElement("div");
  left.className = "club";
  left.append(logoEl(game.away, "lg"), document.createTextNode(game.away));
  const mid = document.createElement("div");
  mid.className = "score";
  const simmed = state.sim && state.sim.gameId === game.id;
  const awayScore = simmed ? state.sim.away.score : ((+game.engine.total + +game.engine.homeSpread) / 2);
  const homeScore = simmed ? state.sim.home.score : ((+game.engine.total - +game.engine.homeSpread) / 2);
  mid.textContent = game.away + " " + Number(awayScore).toFixed(1) + " – " + Number(homeScore).toFixed(1) + " " + game.home;
  const right = document.createElement("div");
  right.className = "club right";
  right.append(document.createTextNode(game.home), logoEl(game.home, "lg"));
  split.append(left, mid, right);
  const homeWin = simmed ? state.sim.homeWin : null;
  const tug = document.createElement("div");
  tug.className = "tug";
  tug.style.setProperty("--away", awayStyle.primary);
  tug.style.setProperty("--home", homeStyle.primary);
  const awayBar = document.createElement("i");
  awayBar.className = "away";
  const homeBar = document.createElement("i");
  homeBar.className = "home";
  const homePct = homeWin == null ? 50 : Math.round(homeWin * 1000) / 10;
  awayBar.style.width = (100 - homePct) + "%";
  homeBar.style.width = homePct + "%";
  tug.append(awayBar, homeBar);
  const meta = document.createElement("div");
  meta.className = "meta";
  meta.style.padding = "0 16px 8px";
  meta.textContent = (game.kickoff_ct || "") + " · " + (game.spread_label || "spread " + (game.spread ?? "—"))
    + " · Total " + (simmed ? state.sim.total.toFixed(1) : (game.total ?? "—"))
    + " · " + weatherBadge(game)
    + (simmed ? " · Home win " + homePct + "% · " + state.sim.n.toLocaleString() + " draws" : " · Vegas implied");
  const weatherAdj = simmed ? (state.sim && state.sim.weather_adj) : (state.modelSplits && state.modelSplits.gameId === game.id && state.modelSplits.weather_adj);
  let wxAdj = null;
  if (weatherAdj) {
    wxAdj = document.createElement("div");
    wxAdj.className = "meta weather-adj";
    wxAdj.textContent = weatherAdj;
  }
  let houseMeta = null;
  if (game.house_label) {
    houseMeta = document.createElement("div");
    houseMeta.className = "meta house-line" + (game.house_flag ? " flag" : "");
    markSection(houseMeta, "sec-house");
    houseMeta.textContent = game.house_label + (game.house_flag ? "  ·  house and sim both disagree with Vegas by 3+ points" : "");
    houseMeta.append(" ", tipBtn("house_line"));
  }
  const row = document.createElement("div");
  row.className = "sim-row";
  [[1000, "⚡ Sim 1,000×", "k"], [10000, "🔥 Sim 10,000×", "hot"]].forEach(([n, label, cls]) => {
    const btn = document.createElement("button");
    btn.className = cls;
    btn.textContent = label;
    btn.onclick = () => {
      playDinoDna(); // "Bingo, Dino DNA!" starts inside the tap so iPhone/iPad Safari allows it.
      // Show "Simulating…" and let the browser paint it before the sim locks the page.
      const label = btn.textContent;
      const row = btn.parentElement;
      const btns = row ? [...row.querySelectorAll("button")] : [btn];
      btns.forEach(b => { b.disabled = true; });
      btn.textContent = "Simulating…";
      setTimeout(() => {
        try {
          runSim(game, n);
        } catch (err) {
          btns.forEach(b => { b.disabled = false; });
          btn.textContent = label;
          alert("Sim error: " + (err && err.message ? err.message : err));
        }
      }, 30);
    };
    row.append(btn);
  });
  head.append(split, tug, meta);
  if (wxAdj) head.append(wxAdj);
  const refInfo = (game.engine && game.engine.ref) || game.ref;
  if (refInfo) {
    const refEl = document.createElement("div");
    refEl.className = "meta";
    markSection(refEl, "sec-refs");
    const refName = typeof refInfo === "string" ? refInfo : (refInfo.name || refInfo.referee || "TBA");
    const conf = typeof refInfo === "object" && refInfo.confidence ? " · " + refInfo.confidence + " confidence" : "";
    const verdict = typeof refInfo === "object" && refInfo.verdict ? " · " + String(refInfo.verdict).replace("_", " ") : "";
    refEl.textContent = "Referee  " + refName + conf + verdict;
    head.append(refEl);
  }
  if (houseMeta) head.append(houseMeta);
  head.append(row);
  app.append(head);
  app.append(weightStrip(game));
  const statsEl = teamStatsPanel(game);
  if (statsEl) app.append(statsEl);
  const adv = teamMetricsEl(game);
  if (adv) app.append(adv);
  ["away", "home"].forEach(key => {
    const side = game.engine[key];
    (side.removed || []).forEach(item => {
      const banner = document.createElement("div");
      banner.className = "banner";
      const out = document.createElement("span");
      out.className = "out-chip";
      out.textContent = item.name + " " + String(item.status || "out").toUpperCase();
      banner.append(logoEl(side.team), out);
      const inn = document.createElement("span");
      inn.className = "in-chip";
      inn.textContent = item.replaced_by ? item.replaced_by + " inserted at " + item.pos : "snaps redistributed";
      banner.append(inn);
      app.append(banner);
    });
  });
  app.append(lineupToggles(game));
  try {
    const injEl = injuryImpactPanel(game);
    if (injEl) app.append(injEl);
  } catch (err) {}
  try {
    app.append(scenarioPanel(game));
  } catch (err) {}
  if (state.sim && state.sim.gameId === game.id) {
    try {
      if (state.scenarioActive && state.simModel) app.append(scenarioCompare(game));
    } catch (err) {}
    try {
      const parlayEl = scenarioParlayPanel(game);
      if (parlayEl) app.append(parlayEl);
    } catch (err) {}
    try {
      const boxes = document.createElement("div");
      markSection(boxes, "sec-box");
      ["away", "home"].forEach(key => renderBox(boxes, game, key));
      app.append(boxes);
    } catch (err) {}
  }
  const jump = insertJumpNav(app, [
    ["sec-script", "Game script"],
    ["sec-pos-QB", "QB"],
    ["sec-pos-RB", "RB"],
    ["sec-pos-WR", "WR"],
    ["sec-pos-TE", "TE"],
    ["sec-trenches", "OL / DL"],
    ["sec-unit-edge", "Unit edge"],
    ["sec-lineup", "Lineup"],
    ["sec-team-stats", "Team stats"],
    ["sec-metrics", "EPA / pressure"],
    ["sec-house", "House line"],
    ["sec-refs", "Refs"],
    ["sec-compare", "Scenario"],
    ["sec-box", "Box score"],
  ], app.querySelector(".match-panes"));
  addPaneJump(jump, "coaches", "Coaches");
  splitMatchPane(app, game);
}

function addPaneJump(nav, pane, label) {
  if (!nav) return;
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "pane-jump";
  btn.textContent = label;
  btn.onclick = () => { state.matchPane = pane; render(); window.scrollTo(0, 0); };
  nav.insertBefore(btn, nav.firstChild);
}

function injuryImpactPanel(game) {
  if (typeof KongSim === "undefined" || !game || !game.engine) return null;
  let lines = [];
  let unitLines = [];
  try {
    if (typeof KongSim.injuryImpact === "function") {
      const away = KongSim.injuryImpact(game.engine.away, game.engine.home) || {};
      const home = KongSim.injuryImpact(game.engine.home, game.engine.away) || {};
      lines = (away.lines || []).concat(home.lines || []);
    }
  } catch (err) {}
  try {
    if (typeof KongSim.unitImpact === "function") {
      const league = game.engine.league || {};
      const awayU = KongSim.unitImpact(game.engine.away, game.engine.home, league) || {};
      const homeU = KongSim.unitImpact(game.engine.home, game.engine.away, league) || {};
      unitLines = (awayU.lines || []).concat(homeU.lines || []);
    }
  } catch (err) {}
  if (!lines.length && !unitLines.length) return null;
  try {
    const card = document.createElement("article");
    card.className = "injury-impact";
    markSection(card, "sec-unit-edge");
    const title = document.createElement("h3");
    title.textContent = unitLines.length ? "Injury & unit edges" : "Injury impact";
    card.append(title);
    if (lines.length) {
      const list = document.createElement("ul");
      lines.forEach(function (line) {
        const li = document.createElement("li");
        li.textContent = line;
        list.append(li);
      });
      card.append(list);
    }
    if (unitLines.length) {
      const sub = document.createElement("h4");
      sub.className = "unit-edges-label";
      sub.textContent = "Pass rush / Coverage / WR efficiency ";
      sub.append(tipBtn("unit_edge"));
      card.append(sub);
      const unitList = document.createElement("ul");
      unitLines.forEach(function (line) {
        const li = document.createElement("li");
        li.textContent = line;
        unitList.append(li);
      });
      card.append(unitList);
    }
    return card;
  } catch (err) {
    return null;
  }
}

function weightStrip(game) {
  const card = document.createElement("article");
  card.className = "slip";
  markSection(card, "sec-trenches");
  const away = game.engine.away;
  const home = game.engine.home;
  const spread = +game.engine.homeSpread || 0;
  const total = +game.engine.total || 0;
  const homePts = total ? ((total - spread) / 2).toFixed(1) : "—";
  const awayPts = total ? ((total + spread) / 2).toFixed(1) : "—";
  const title = document.createElement("strong");
  title.textContent = "Trench & coverage edge";
  card.append(title);
  card.append(edgeMeter(game.away + " pass block vs " + game.home + " pass rush", away.madden_ol_pb, home.madden_dl_pr));
  card.append(edgeMeter(game.home + " pass block vs " + game.away + " pass rush", home.madden_ol_pb, away.madden_dl_pr));
  card.append(edgeMeter(game.away + " run block vs " + game.home + " front", away.madden_ol_rb, home.madden_run_def));
  card.append(edgeMeter(game.home + " run block vs " + game.away + " front", home.madden_ol_rb, away.madden_run_def));
  const note = document.createElement("div");
  note.className = "meta";
  note.textContent = "Coverage " + (home.madden_cov ?? "—") + " / " + (away.madden_cov ?? "—")
    + " · Pace " + (away.pace ?? "—") + " / " + (home.pace ?? "—")
    + " · PROE " + (away.proe ?? "—") + " / " + (home.proe ?? "—")
    + " · Vegas " + awayPts + " – " + homePts;
  card.append(note);
  card.append(coverageLine(game));
  const legend = document.createElement("p");
  legend.className = "meta";
  legend.textContent = "Line edge is the offensive grade minus the defensive grade. +6 means the line grades 6 points higher than the front. That is about +2.4% yards per carry on a run edge, and +1.8% pass yards with about −0.9 points of sack rate on a pass edge. It does not change who gets the carries. A blitz or man-coverage tilt then nudges the quarterback by at most 2.5 completion points, 0.35 YPA, and 1.5 sack points, shrunk when the sample is small.";
  card.append(legend);
  return card;
}

function pct(value) {
  return value == null ? "—" : Math.round(value * 1000) / 10 + "%";
}

function coverageLine(game) {
  const line = document.createElement("p");
  line.className = "meta";
  const bits = ["away", "home"].map(key => {
    const side = game.engine[key];
    const qb = (side.players || []).find(player => player.pos === "QB" && player.status !== "out");
    const blitz = pct(side.blitz_rate);
    const man = pct(side.man_rate);
    const zone = pct(side.zone_rate);
    let counter = "";
    if (qb && qb.qb_blitz_comp != null) {
      counter = " " + qb.name.split(" ").slice(-1)[0] + " vs blitz " + pct(qb.qb_blitz_comp) + " comp, " + Number(qb.qb_blitz_ypa).toFixed(1) + " YPA";
      if (qb.qb_blitz_td != null && qb.qb_blitz_int != null) counter += ", TD/INT " + Number(qb.qb_blitz_td).toFixed(1) + "/" + Number(qb.qb_blitz_int).toFixed(1) + "%";
    }
    return side.team + " blitz " + blitz + " · man " + man + " / zone " + zone + counter;
  });
  line.textContent = bits.join("  ·  ");
  return line;
}

function edgeMeter(label, left, right) {
  const wrap = document.createElement("div");
  wrap.className = "edge";
  const lab = document.createElement("div");
  lab.className = "lab";
  const gap = left == null || right == null ? null : Math.round((left - right) * 10) / 10;
  lab.title = "Offensive grade minus defensive grade. +6 is about +2.4% yards per carry or −0.9 points of sack rate. Carry counts stay with the backfield roles.";
  lab.innerHTML = "<span>" + label + "</span><span>" + (left ?? "—") + " vs " + (right ?? "—") + (gap == null ? "" : " (" + (gap > 0 ? "+" : "") + gap + ")") + "</span>";
  const track = document.createElement("div");
  track.className = "track";
  const a = document.createElement("b");
  const b = document.createElement("b");
  const scale = (Number(left) || 0) + (Number(right) || 0) || 1;
  a.style.width = Math.round(100 * (Number(left) || 0) / scale) + "%";
  b.style.width = Math.round(100 * (Number(right) || 0) / scale) + "%";
  a.className = gap != null && gap >= 0 ? "good" : "l";
  b.className = "r";
  track.append(a, b);
  wrap.append(lab, track);
  return wrap;
}

function lineupToggles(game) {
  const wrap = document.createElement("div");
  wrap.className = "row";
  markSection(wrap, "sec-lineup");
  ["away", "home"].forEach(key => {
    const side = game.engine[key];
    ["players", "ol", "dl", "cb", "lb", "s", "k"].forEach(group => (side[group] || []).forEach(player => {
      if (!player || !player.name) return;
      if (player.status === "out" && !state.outs[player.name]) return;
      const label = document.createElement("label");
      const active = !state.outs[player.name] && player.status !== "out";
      label.className = "toggle" + (active ? "" : " off");
      const input = document.createElement("input");
      input.type = "checkbox";
      input.checked = active;
      input.onchange = () => {
        state.outs[player.name] = !input.checked;
        state.sim = null;
        state.simModel = null;
        state.modelSplits = null;
        render();
      };
      const person = { name: player.name, team: side.team, espn_id: player.espn_id };
      label.append(input, avatarEl(person, "sm"), document.createTextNode(player.name + " " + (player.pos || group) + (player.status === "Q" ? " Q" : "")));
      wrap.append(label);
    }));
  });
  return wrap;
}

function outsKey() {
  return Object.keys(state.outs || {}).filter(name => state.outs[name]).sort().join(",");
}

function applyOuts(spec) {
  ["away", "home"].forEach(key => {
    (spec[key].players || []).forEach(player => {
      if (state.outs[player.name]) { player.status = "out"; player.forcedOut = true; }
    });
    ["ol", "dl", "cb", "lb", "s", "k"].forEach(group => {
      (spec[key][group] || []).forEach(player => { if (state.outs[player.name]) player.status = "out"; });
    });
  });
  return spec;
}

function loadScenarios() {
  try {
    const v2 = JSON.parse(localStorage.getItem("kong-scenario-v2") || "null");
    if (v2 && typeof v2 === "object") return v2;
  } catch (err) {}
  // v1 stored play-level success (~45). That is not "% of projected sim".
  try {
    const v1 = JSON.parse(localStorage.getItem("kong-scenario-v1") || "{}");
    Object.keys(v1 || {}).forEach(id => { if (v1[id]) delete v1[id].playerSuccess; });
    return v1 || {};
  } catch (err) { return {}; }
}

function saveScenario(gameId, row) {
  const all = loadScenarios();
  all[gameId] = row;
  localStorage.setItem("kong-scenario-v2", JSON.stringify(all));
}

function ensureInspect(game) {
  const key = game.id + "|" + outsKey();
  if (state.modelSplits && state.modelSplits._key === key) return state.modelSplits;
  const fallback = {
    away: { runPct: 0.5, passPct: 0.5, score: 22 },
    home: { runPct: 0.5, passPct: 0.5, score: 22 },
    weather: { rain: false, wind15: false, snow: false },
  };
  let split = fallback;
  try {
    const spec = attachEngineWeather(applyOuts(JSON.parse(JSON.stringify(game.engine))), game);
    if (typeof KongSim !== "undefined" && typeof KongSim.inspectMatchup === "function") {
      split = KongSim.inspectMatchup(spec) || fallback;
    }
  } catch (err) {
    split = fallback;
  }
  split._key = key;
  split.gameId = game.id;
  state.modelSplits = split;
  return split;
}

function defaultScenario(game) {
  const model = ensureInspect(game);
  const wx = model.weather || {};
  return {
    awayRunPct: Math.round((model.away.runPct || 0.5) * 100),
    homeRunPct: Math.round((model.home.runPct || 0.5) * 100),
    awayScore: "",
    homeScore: "",
    pace: "normal",
    weather: { rain: !!wx.rain, wind15: !!wx.wind15, snow: !!wx.snow },
    blowout: false,
    blowoutTrail: "",
    blowoutBy: 0,
    blowoutManual: false,
    awaySuccess: 0,
    homeSuccess: 0,
    usage: cloneUsage(model),
    playerSuccess: clonePlayerSuccess(model),
    playerYards: { away: {}, home: {} },
    playerRecYards: { away: {}, home: {} },
    playerRushYards: { away: {}, home: {} },
    playerRecSuccess: { away: {}, home: {} },
    playerRushSuccess: { away: {}, home: {} },
  };
}

function cloneUsage(model) {
  const out = { away: emptyUsage(), home: emptyUsage() };
  ["away", "home"].forEach(key => {
    const src = model[key] && model[key].usage;
    if (!src) return;
    const qbRush = Object.assign({}, src.qbRush || {});
    if (!Object.keys(qbRush).length) {
      (src.players || []).forEach(player => {
        if (player && player.pos === "QB") qbRush[player.name] = +player.carries || 0;
      });
    }
    out[key] = {
      carries: Object.assign({}, src.carries || {}),
      targets: Object.assign({}, src.targets || {}),
      qbAtt: Object.assign({}, src.qbAtt || {}),
      qbRush: qbRush,
    };
  });
  return out;
}

function emptyUsage() {
  return { carries: {}, targets: {}, qbAtt: {}, qbRush: {} };
}

function clonePlayerSuccess(model) {
  const out = { away: {}, home: {} };
  ["away", "home"].forEach(key => {
    const list = (model[key] && model[key].usage && model[key].usage.players) || [];
    list.forEach(player => {
      if (player && player.name) out[key][player.name] = 100;
    });
  });
  return out;
}

function mergePlayerSuccess(baseS, savedS) {
  const out = JSON.parse(JSON.stringify(baseS || { away: {}, home: {} }));
  if (!savedS) return out;
  ["away", "home"].forEach(side => {
    const src = savedS[side] || {};
    Object.keys(out[side] || {}).forEach(name => {
      if (src[name] != null && Number.isFinite(+src[name])) out[side][name] = +src[name];
    });
  });
  return out;
}

function mergePlayerYards(baseY, savedY) {
  const out = JSON.parse(JSON.stringify(baseY || { away: {}, home: {} }));
  if (!savedY) return out;
  ["away", "home"].forEach(side => {
    const src = savedY[side] || {};
    out[side] = out[side] || {};
    Object.keys(src).forEach(name => {
      if (src[name] != null && Number.isFinite(+src[name])) out[side][name] = +src[name];
    });
  });
  return out;
}

function ensureScenario(game) {
  if (state.scenario && state.scenario.gameId === game.id) return state.scenario;
  const saved = loadScenarios()[game.id];
  const base = defaultScenario(game);
  const row = saved ? Object.assign(base, saved, {
    weather: Object.assign({}, base.weather, saved.weather || {}),
    usage: mergeUsage(base.usage, saved.usage),
    playerSuccess: mergePlayerSuccess(base.playerSuccess, saved.playerSuccess),
    playerYards: mergePlayerYards(base.playerYards, saved.playerYards),
    playerRecYards: mergePlayerYards(base.playerRecYards, saved.playerRecYards),
    playerRushYards: mergePlayerYards(base.playerRushYards, saved.playerRushYards),
    playerRecSuccess: mergePlayerSuccess(base.playerRecSuccess || { away: {}, home: {} }, saved.playerRecSuccess),
    playerRushSuccess: mergePlayerSuccess(base.playerRushSuccess || { away: {}, home: {} }, saved.playerRushSuccess),
  }) : base;
  if (row.awaySuccess == null) row.awaySuccess = 0;
  if (row.homeSuccess == null) row.homeSuccess = 0;
  if (row.blowoutTrail == null) row.blowoutTrail = "";
  if (row.blowoutBy == null) row.blowoutBy = 0;
  if (row.blowoutManual == null) row.blowoutManual = false;
  if (!row.blowoutManual) syncBlowoutFromScore(row);
  row.gameId = game.id;
  state.scenario = row;
  return row;
}

function mergeUsage(baseU, savedU) {
  const out = JSON.parse(JSON.stringify(baseU || { away: emptyUsage(), home: emptyUsage() }));
  if (!savedU) return out;
  ["away", "home"].forEach(side => {
    ["carries", "targets", "qbAtt", "qbRush"].forEach(kind => {
      const src = savedU[side] && savedU[side][kind];
      if (!src) return;
      out[side][kind] = out[side][kind] || {};
      const names = new Set([...Object.keys(out[side][kind] || {}), ...Object.keys(src)]);
      names.forEach(name => {
        if (src[name] != null) out[side][kind][name] = src[name];
      });
    });
  });
  return out;
}

function qbRushFromPack(pack) {
  if (pack && pack.qbRush && Object.keys(pack.qbRush).length) return pack.qbRush;
  const out = {};
  ((pack && pack.players) || []).forEach(player => {
    if (player && player.pos === "QB") out[player.name] = +player.carries || 0;
  });
  return out;
}

function usageDirty(sc, model) {
  if (!sc || !sc.usage || !model) return false;
  return ["away", "home"].some(side => {
    const have = sc.usage[side] || {};
    const want = (model[side] && model[side].usage) || {};
    const kinds = ["carries", "targets", "qbAtt"].some(kind => shareDirty(have[kind], want[kind]));
    const rushDirty = shareDirty(have.qbRush, want.qbRush || qbRushFromPack(want));
    return kinds || rushDirty;
  });
}

function shareDirty(have, want) {
  have = have || {};
  want = want || {};
  const names = new Set([...Object.keys(have), ...Object.keys(want)]);
  for (const name of names) {
    if (Math.abs((+have[name] || 0) - (+want[name] || 0)) >= 1) return true;
  }
  return false;
}

function bumpShare(map, name, nextPct) {
  const names = Object.keys(map);
  if (!names.includes(name)) return map;
  const next = Math.max(0, Math.min(85, Math.round(+nextPct * 10) / 10));
  const others = names.filter(item => item !== name);
  const oldRest = others.reduce((sum, item) => sum + (+map[item] || 0), 0);
  const rest = Math.max(0, 100 - next);
  if (!others.length) {
    map[name] = 100;
    return map;
  }
  if (oldRest <= 0.05) {
    const each = rest / others.length;
    others.forEach(item => { map[item] = each; });
  } else {
    others.forEach(item => { map[item] = rest * ((+map[item] || 0) / oldRest); });
  }
  map[name] = next;
  const sum = names.reduce((s, item) => s + (+map[item] || 0), 0);
  if (Math.abs(sum - 100) >= 0.05) map[name] = Math.round((next + (100 - sum)) * 10) / 10;
  names.forEach(item => { map[item] = Math.round((+map[item] || 0) * 10) / 10; });
  return map;
}

function scenarioDirty(game, sc, model) {
  if (!sc || !model) return false;
  if (Math.abs(+sc.awayRunPct - Math.round((model.away.runPct || 0.5) * 100)) >= 1) return true;
  if (Math.abs(+sc.homeRunPct - Math.round((model.home.runPct || 0.5) * 100)) >= 1) return true;
  if (sc.awayScore !== "" && sc.awayScore != null) return true;
  if (sc.homeScore !== "" && sc.homeScore != null) return true;
  if (sc.pace && sc.pace !== "normal") return true;
  const wx = model.weather || {};
  if (!!sc.weather.rain !== !!wx.rain) return true;
  if (!!sc.weather.wind15 !== !!wx.wind15) return true;
  if (!!sc.weather.snow !== !!wx.snow) return true;
  if (sc.blowout) return true;
  if (+sc.awaySuccess) return true;
  if (+sc.homeSuccess) return true;
  if (usageDirty(sc, model)) return true;
  if (playerSuccessDirty(sc, model)) return true;
  if (playerYardsDirty(sc)) return true;
  if (playerYardsDirty({ playerYards: sc.playerRecYards })) return true;
  if (playerYardsDirty({ playerYards: sc.playerRushYards })) return true;
  if (playerSuccessDirty({ playerSuccess: sc.playerRecSuccess }, model) && sc.playerRecSuccess) {
    const dirty = ["away", "home"].some(side => Object.values((sc.playerRecSuccess && sc.playerRecSuccess[side]) || {}).some(v => Math.abs((+v || 0) - 100) >= 1));
    if (dirty) return true;
  }
  if (sc.playerRushSuccess && ["away", "home"].some(side => Object.values((sc.playerRushSuccess[side]) || {}).some(v => Math.abs((+v || 0) - 100) >= 1))) return true;
  if (sc.blowoutTrail && +sc.blowoutBy >= 1) return true;
  return false;
}

function scenarioPayload(game, sc, model) {
  if (!scenarioDirty(game, sc, model)) return null;
  const payload = {};
  if (Math.abs(+sc.awayRunPct - Math.round((model.away.runPct || 0.5) * 100)) >= 1) payload.awayRunPct = +sc.awayRunPct;
  if (Math.abs(+sc.homeRunPct - Math.round((model.home.runPct || 0.5) * 100)) >= 1) payload.homeRunPct = +sc.homeRunPct;
  if (sc.awayScore !== "" && sc.awayScore != null && Number.isFinite(+sc.awayScore)) payload.awayScore = +sc.awayScore;
  if (sc.homeScore !== "" && sc.homeScore != null && Number.isFinite(+sc.homeScore)) payload.homeScore = +sc.homeScore;
  if (sc.pace && sc.pace !== "normal") payload.pace = sc.pace;
  const wx = model.weather || {};
  if (!!sc.weather.rain !== !!wx.rain || !!sc.weather.wind15 !== !!wx.wind15 || !!sc.weather.snow !== !!wx.snow) {
    payload.weather = { rain: !!sc.weather.rain, wind15: !!sc.weather.wind15, snow: !!sc.weather.snow };
  }
  if (sc.blowout) payload.blowout = true;
  if (+sc.awaySuccess) payload.awaySuccess = +sc.awaySuccess;
  if (+sc.homeSuccess) payload.homeSuccess = +sc.homeSuccess;
  if (usageDirty(sc, model)) {
    payload.usage = {};
    ["away", "home"].forEach(side => {
      const have = (sc.usage && sc.usage[side]) || {};
      const want = (model[side] && model[side].usage) || {};
      const row = {};
      ["carries", "targets", "qbAtt"].forEach(kind => {
        if (shareDirty(have[kind], want[kind])) row[kind] = Object.assign({}, have[kind]);
      });
      if (shareDirty(have.qbRush, want.qbRush || qbRushFromPack(want))) row.qbRush = Object.assign({}, have.qbRush);
      if (Object.keys(row).length) payload.usage[side] = row;
    });
    if (!Object.keys(payload.usage).length) delete payload.usage;
  }
  if (playerSuccessDirty(sc, model)) {
    payload.playerSuccess = {};
    ["away", "home"].forEach(side => {
      const have = (sc.playerSuccess && sc.playerSuccess[side]) || {};
      const modelMap = modelSuccessMap(model, side);
      const row = {};
      Object.keys(modelMap).forEach(name => {
        if (Math.abs((+have[name] || 0) - modelMap[name]) >= 1) row[name] = +have[name];
      });
      if (Object.keys(row).length) payload.playerSuccess[side] = row;
    });
    if (!Object.keys(payload.playerSuccess).length) delete payload.playerSuccess;
  }
  function packYardMap(src) {
    const out = {};
    ["away", "home"].forEach(side => {
      const row = {};
      Object.entries((src && src[side]) || {}).forEach(([name, val]) => {
        if (val != null && Number.isFinite(+val)) row[name] = +val;
      });
      if (Object.keys(row).length) out[side] = row;
    });
    return Object.keys(out).length ? out : null;
  }
  if (playerYardsDirty(sc)) {
    const packed = packYardMap(sc.playerYards);
    if (packed) payload.playerYards = packed;
  }
  if (playerYardsDirty({ playerYards: sc.playerRecYards })) {
    const packed = packYardMap(sc.playerRecYards);
    if (packed) payload.playerRecYards = packed;
  }
  if (playerYardsDirty({ playerYards: sc.playerRushYards })) {
    const packed = packYardMap(sc.playerRushYards);
    if (packed) payload.playerRushYards = packed;
  }
  function packSuccess(src, fallback100) {
    const out = {};
    ["away", "home"].forEach(side => {
      const row = {};
      Object.entries((src && src[side]) || {}).forEach(([name, val]) => {
        if (val != null && Number.isFinite(+val) && Math.abs(+val - (fallback100 ? 100 : 0)) >= 1) row[name] = +val;
      });
      if (Object.keys(row).length) out[side] = row;
    });
    return Object.keys(out).length ? out : null;
  }
  const recS = packSuccess(sc.playerRecSuccess, true);
  if (recS) payload.playerRecSuccess = recS;
  const rushS = packSuccess(sc.playerRushSuccess, true);
  if (rushS) payload.playerRushSuccess = rushS;
  if (sc.blowoutTrail && +sc.blowoutBy >= 1) {
    payload.blowoutTrail = sc.blowoutTrail;
    payload.blowoutBy = +sc.blowoutBy;
  }
  return payload;
}

function modelSuccessMap(model, side) {
  const out = {};
  (((model[side] && model[side].usage && model[side].usage.players) || [])).forEach(player => {
    out[player.name] = 100;
  });
  return out;
}

function playerYardsDirty(sc) {
  if (!sc || !sc.playerYards) return false;
  return ["away", "home"].some(side => Object.keys(sc.playerYards[side] || {}).some(name => sc.playerYards[side][name] != null));
}

function playerSuccessDirty(sc, model) {
  if (!sc || !sc.playerSuccess || !model) return false;
  return ["away", "home"].some(side => {
    const have = sc.playerSuccess[side] || {};
    const want = modelSuccessMap(model, side);
    return Object.keys(want).some(name => Math.abs((+have[name] || 0) - want[name]) >= 1);
  });
}

function syncBlowoutFromScore(sc) {
  if (!sc || sc.blowoutManual) return;
  const a = sc.awayScore;
  const h = sc.homeScore;
  if (a === "" || a == null || h === "" || h == null || !Number.isFinite(+a) || !Number.isFinite(+h)) return;
  const diff = +h - +a;
  if (Math.abs(diff) < 1) {
    sc.blowoutTrail = "";
    sc.blowoutBy = 0;
    return;
  }
  sc.blowoutTrail = diff > 0 ? "away" : "home";
  sc.blowoutBy = Math.max(1, Math.min(28, Math.round(Math.abs(diff))));
}

function splitLabel(runPct) {
  const run = Math.round(runPct);
  return run + "% run / " + (100 - run) + "% pass";
}

function scriptPreview(game, sc) {
  const a = sc.awayScore;
  const h = sc.homeScore;
  if (a === "" || a == null || h === "" || h == null || !Number.isFinite(+a) || !Number.isFinite(+h)) {
    return "Enter both scores. The team that is behind gets a pass-heavy bump (attempts, targets, pass yards) sized off the margin. The leader runs more and throws less late. That stacks on top of each player's success %.";
  }
  function bump(margin) {
    const trail = Math.max(-21, Math.min(21, -Number(margin)));
    const passM = Math.max(0.86, Math.min(1.18, 1 + trail * 0.008));
    const rushM = Math.max(0.84, Math.min(1.16, 2 - passM));
    return { pass: Math.round((passM - 1) * 100), rush: Math.round((rushM - 1) * 100) };
  }
  const ba = bump(+a - +h);
  const bh = bump(+h - +a);
  const fmt = (team, b) => team + " " + (b.pass >= 0 ? "+" : "") + b.pass + "% pass, " + (b.rush >= 0 ? "+" : "") + b.rush + "% rush";
  return "Your score  " + game.away + " " + a + " – " + h + " " + game.home + ".  " + fmt(game.away, ba) + "; " + fmt(game.home, bh) + ". Applied on top of success %.";
}

function scenarioPanel(game) {
  const model = ensureInspect(game);
  const sc = ensureScenario(game);
  const dirty = scenarioDirty(game, sc, model);
  const card = document.createElement("article");
  card.className = "slip scenario";
  const head = document.createElement("h2");
  const title = document.createElement("span");
  title.textContent = "Scenario";
  head.append(title);
  const tools = document.createElement("span");
  tools.className = "sc-tools";
  if (dirty) {
    const badge = document.createElement("span");
    badge.className = "script-on";
    badge.textContent = "Your script is on";
    tools.append(badge);
  }
  const reset = document.createElement("button");
  reset.className = "reset";
  reset.type = "button";
  reset.textContent = "Reset to model";
  reset.onclick = () => {
    state.scenario = Object.assign(defaultScenario(game), { gameId: game.id });
    saveScenario(game.id, state.scenario);
    render();
  };
  tools.append(reset);
  head.append(tools);
  card.append(head);

  const script = document.createElement("div");
  script.className = "sc-block";
  markSection(script, "sec-script");
  const scriptH = document.createElement("h3");
  scriptH.textContent = "Game Script";
  const scriptHint = document.createElement("p");
  scriptHint.className = "hint";
  scriptHint.textContent = "Your projected score drives the script. A deficit means more passing; a lead means more rushing late. Leave the pass/run lean on the model unless you want to lock it.";
  script.append(scriptH, scriptHint);

  const scores = document.createElement("div");
  scores.className = "sc-score";
  function scoreBox(key, side) {
    const box = document.createElement("div");
    box.className = "club-in" + (side === "home" ? " right" : "");
    const lab = document.createElement("label");
    lab.append(logoEl(game[side], "sm"), document.createTextNode(" " + game[side] + " score"));
    const input = document.createElement("input");
    input.type = "number";
    input.min = "0";
    input.max = "55";
    input.inputMode = "numeric";
    input.placeholder = model[side].score != null ? String(Math.round(model[side].score)) : "—";
    input.value = sc[key] === "" || sc[key] == null ? "" : sc[key];
    input.setAttribute("aria-label", game[side] + " predicted score");
    input.oninput = () => {
      sc[key] = input.value === "" ? "" : +input.value;
      if (!sc.blowoutManual) syncBlowoutFromScore(sc);
      saveScenario(game.id, sc);
      preview.textContent = scriptPreview(game, sc);
    };
    input.onchange = () => { if (!sc.blowoutManual) { syncBlowoutFromScore(sc); saveScenario(game.id, sc); render(); } };
    box.append(lab, input);
    return box;
  }
  const dash = document.createElement("div");
  dash.className = "dash";
  dash.textContent = "–";
  scores.append(scoreBox("awayScore", "away"), dash, scoreBox("homeScore", "home"));
  script.append(scores);

  const preview = document.createElement("p");
  preview.className = "script-preview";
  preview.textContent = scriptPreview(game, sc);
  script.append(preview);

  script.append(blowoutPanel(game, sc, model));

  const leanHead = document.createElement("h4");
  leanHead.className = "ctrl-subhead";
  leanHead.textContent = "Pass / run lean";
  script.append(leanHead);
  const leanHint = document.createElement("p");
  leanHint.className = "hint";
  leanHint.textContent = "Optional lock. Leave it on the model unless you want to force a pass-heavy or run-heavy script.";
  script.append(leanHint);
  ["away", "home"].forEach(key => {
    const team = game[key];
    const field = key + "RunPct";
    const range = document.createElement("input");
    range.type = "range";
    range.min = "30";
    range.max = "75";
    range.step = "1";
    range.value = String(sc[field]);
    range.setAttribute("aria-label", team + " run percentage");
    const row = controlRow({
      label: team + " pass / run",
      valueText: splitLabel(sc[field]),
      hintText: "model " + splitLabel(Math.round((model[key].runPct || 0.5) * 100)),
      input: range,
    });
    range.oninput = () => {
      sc[field] = +range.value;
      row.paint(splitLabel(sc[field]));
      saveScenario(game.id, sc);
    };
    script.append(row);
  });

  const paceRow = document.createElement("div");
  paceRow.className = "sc-row";
  [["slow", "Slow"], ["normal", "Normal"], ["fast", "Fast"]].forEach(([value, label]) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = label + " pace";
    if (sc.pace === value) btn.className = "on";
    btn.onclick = () => { sc.pace = value; saveScenario(game.id, sc); render(); };
    paceRow.append(btn);
  });
  script.append(paceRow);
  const wxRow = document.createElement("div");
  wxRow.className = "sc-row";
  [["rain", "Rain"], ["wind15", "Wind 15+"], ["snow", "Snow"]].forEach(([key, label]) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "chip wx" + (sc.weather[key] ? " on" : "");
    btn.textContent = label;
    btn.onclick = () => { sc.weather[key] = !sc.weather[key]; saveScenario(game.id, sc); render(); };
    wxRow.append(btn);
  });
  script.append(wxRow);

  const teamEff = document.createElement("details");
  teamEff.className = "sc-advanced";
  const teamEffSum = document.createElement("summary");
  teamEffSum.textContent = "Team efficiency vs opponent";
  teamEff.append(teamEffSum);
  ["away", "home"].forEach(key => {
    const wrap = document.createElement("div");
    wrap.className = "sc-team";
    paintTeam(wrap, game[key]);
    const lab = document.createElement("div");
    lab.className = "lab";
    const strong = document.createElement("strong");
    const field = key + "Success";
    const signed = (n) => (n > 0 ? "+" : "") + n + "%";
    strong.textContent = game[key] + " success vs " + game[key === "away" ? "home" : "away"] + "  " + signed(+sc[field] || 0);
    const modelHint = document.createElement("span");
    modelHint.className = "hint";
    modelHint.textContent = "Model 0%";
    lab.append(strong, modelHint);
    const range = document.createElement("input");
    range.type = "range";
    range.min = "-25";
    range.max = "25";
    range.step = "1";
    range.value = String(+sc[field] || 0);
    range.setAttribute("aria-label", game[key] + " success rate versus opponent");
    range.oninput = () => {
      sc[field] = +range.value;
      strong.textContent = game[key] + " success vs " + game[key === "away" ? "home" : "away"] + "  " + signed(sc[field]);
      saveScenario(game.id, sc);
    };
    wrap.append(lab, range);
    teamEff.append(wrap);
  });
  script.append(teamEff);
  card.append(script);

  card.append(usagePanel(game, sc, model));
  const foot = document.createElement("p");
  foot.className = "meta";
  foot.textContent = "Last script is saved on this device for this matchup. Hit Sim 1,000× or 10,000× to run it. Out and injured players stay out; backups stay in.";
  card.append(foot);
  return card;
}

function blowoutPanel(game, sc, model) {
  const wrap = document.createElement("div");
  wrap.className = "sc-team blowout";
  const lab = document.createElement("div");
  lab.className = "lab";
  const strong = document.createElement("strong");
  function label() {
    if (!sc.blowoutTrail || +sc.blowoutBy < 1) return "Blowout  none";
    return "Blowout  " + game[sc.blowoutTrail] + " trails by " + Math.round(+sc.blowoutBy) + (sc.blowoutManual ? "" : "  (from your score)");
  }
  strong.textContent = label();
  const hint = document.createElement("span");
  hint.className = "hint";
  hint.textContent = "Trailer throws more; leader runs and sits starters late.";
  lab.append(strong, hint);
  wrap.append(lab);
  const chips = document.createElement("div");
  chips.className = "sc-row";
  [["", "None"], ["away", game.away + " trails"], ["home", game.home + " trails"]].forEach(([value, text]) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = text;
    if ((sc.blowoutTrail || "") === value) btn.className = "on";
    btn.onclick = () => {
      sc.blowoutManual = true;
      sc.blowoutTrail = value;
      if (value && +sc.blowoutBy < 1) sc.blowoutBy = 14;
      if (!value) sc.blowoutBy = 0;
      saveScenario(game.id, sc);
      render();
    };
    chips.append(btn);
  });
  wrap.append(chips);
  const range = document.createElement("input");
  range.type = "range";
  range.min = "0";
  range.max = "28";
  range.step = "1";
  range.value = String(+sc.blowoutBy || 0);
  range.setAttribute("aria-label", "Blowout margin");
  range.oninput = () => {
    sc.blowoutManual = true;
    sc.blowoutBy = +range.value;
    if (sc.blowoutBy >= 1 && !sc.blowoutTrail) sc.blowoutTrail = "away";
    if (sc.blowoutBy < 1) sc.blowoutTrail = "";
    strong.textContent = label();
    saveScenario(game.id, sc);
  };
  wrap.append(range);
  return wrap;
}


function actualUsageText(player, teammates, kind) {
  if (!player || player.pos === "QB") return "";
  const stamped = player.usage_actual;
  if (stamped) {
    if (player.pos === "RB") {
      return "Actual: " + (stamped.car_share ?? 0) + "% car / " + (stamped.tgt_share ?? 0) + "% tgt, L3 " + (stamped.l3_car_share ?? 0) + "%";
    }
    return "Actual: " + (stamped.tgt_share ?? 0) + "% tgt, L3 " + (stamped.l3_tgt_share ?? 0) + "%";
  }
  const logs = teammates || [];
  const weekTot = {};
  logs.forEach(row => {
    (row.role_log || []).forEach(game => {
      const wk = game.week;
      if (wk == null) return;
      weekTot[wk] = weekTot[wk] || { car: 0, tgt: 0 };
      weekTot[wk].car += +game.carries || 0;
      weekTot[wk].tgt += +game.targets || 0;
    });
  });
  const own = {};
  (player.role_log || []).forEach(game => {
    if (game.week == null) return;
    own[game.week] = { car: +game.carries || 0, tgt: +game.targets || 0 };
  });
  const weeks = Object.keys(weekTot).map(Number).sort((a, b) => a - b);
  if (!weeks.length || !Object.keys(own).length) return "";
  const last3 = weeks.slice(-3);
  const pct = (part, whole) => whole ? Math.round(part / whole * 1000) / 10 : 0;
  const l3car = last3.reduce((s, w) => s + ((weekTot[w] && weekTot[w].car) || 0), 0);
  const l3tgt = last3.reduce((s, w) => s + ((weekTot[w] && weekTot[w].tgt) || 0), 0);
  const pcar = last3.reduce((s, w) => s + ((own[w] && own[w].car) || 0), 0);
  const ptgt = last3.reduce((s, w) => s + ((own[w] && own[w].tgt) || 0), 0);
  if (player.pos === "RB") return "Actual L3: " + pct(pcar, l3car) + "% car / " + pct(ptgt, l3tgt) + "% tgt";
  return "Actual L3: " + pct(ptgt, l3tgt) + "% tgt";
}

function enginePlayer(name, team) {
  const games = (state.data && state.data.games) || [];
  for (let i = 0; i < games.length; i++) {
    const game = games[i];
    for (const key of ["away", "home"]) {
      const side = game.engine && game.engine[key];
      if (!side) continue;
      if (team && side.team !== team && game[key] !== team) continue;
      const hit = (side.players || []).find(player => player.name === name);
      if (hit) return Object.assign({ team: side.team, gameId: game.id }, hit);
    }
  }
  return null;
}

function seasonAverages(player) {
  if (player && player.season && (player.season.games || player.season.tgt_pg != null || player.season.att_pg != null)) {
    return player.season;
  }
  const ua = (player && player.usage_actual) || {};
  const routes = (player && player.splits && (player.splits.routes || (player.splits.receiving && player.splits.receiving.routes))) || {};
  const recYds = player && player.rec_pg != null ? +player.rec_pg : null;
  const recs = player && player.rec_g != null ? +player.rec_g : (recYds && player.ypr ? recYds / +player.ypr : null);
  const rushYds = player && player.pos === "RB" && player.rush_pg != null && player.ypc ? +player.rush_pg * +player.ypc : null;
  const env = player && player.splits && player.splits.env || {};
  return {
    games: ua.games || null,
    tgt_share: ua.tgt_share,
    car_share: ua.car_share,
    tgt_pg: player && player.tgt_pg,
    rec_pg: recs,
    rec_yds_pg: recYds,
    rec_yds_high: Math.max(+env.in_yds || 0, +env.out_yds || 0, +env.weather_yds || 0) || null,
    routes_pg: routes.routes_per_game,
    route_pct: (player && player.route_pct) || routes.route_pct,
    carries_pg: player && player.rush_pg,
    rush_yds_pg: rushYds,
    att_pg: player && player.att_pg,
    comp_pg: player && player.comp_pg,
    pass_yds_pg: player && player.pass_yds_pg,
  };
}

function yardsMaxFor(player, modelYds, kind) {
  const s = seasonAverages(player);
  const channel = kind || (player && player.pos === "QB" ? "pass" : player && player.pos === "RB" ? "rush" : "rec");
  const high = channel === "pass" ? (+s.pass_yds_high || 0) : channel === "rush" ? (+s.rush_yds_high || 0) : (+s.rec_yds_high || 0);
  const seasonYds = channel === "pass" ? (+s.pass_yds_pg || 0) : channel === "rush" ? (+s.rush_yds_pg || 0) : (+s.rec_yds_pg || 0);
  const floor = channel === "rec" && player && player.pos === "RB" ? 25 : channel === "rush" && player && player.pos === "QB" ? 25 : 40;
  return Math.max(floor, Math.ceil(Math.max(high, seasonYds * 2, 3 * (modelYds || 0), floor)));
}

function primaryYards(player) {
  if (!player) return 0;
  if (player.pos === "QB") return +player.passYds || 0;
  if (player.pos === "RB") return +player.rushYds || +player.recYds || 0;
  return +player.recYds || 0;
}

function yardsLabel(player) {
  if (player && player.pos === "QB") return "pass yds";
  if (player && player.pos === "RB") return "rush yds";
  return "rec yds";
}

function openPlayerDossier(playerLike, team) {
  const name = typeof playerLike === "string" ? playerLike : playerLike.name;
  const board = state.data && (state.data.players || []).find(item => item.name === name);
  const engine = enginePlayer(name, team || (playerLike && playerLike.team) || (board && board.team));
  const espn = (playerLike && playerLike.espn_id) || (board && board.espn_id) || (engine && engine.espn_id) || null;
  pushNav();
  state.statsYearBy = state.statsYearBy || {};
  state.statsYear = state.statsYearBy[espn] || null;
  state.statsFor = {
    name,
    team: team || (playerLike && playerLike.team) || (board && board.team) || (engine && engine.team) || "",
    pos: (playerLike && playerLike.pos) || (board && board.pos) || (engine && engine.pos) || "",
    espn_id: espn,
    gameId: (board && board.game) || (engine && engine.gameId) || state.gameId || null,
  };
  state.tab = "stats";
  render();
  window.scrollTo(0, 0);
}

function playerLink(player, team, className) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "player-link" + (className ? " " + className : "");
  btn.textContent = player.name || player;
  btn.setAttribute("aria-label", "Open " + (player.name || player) + " stats");
  btn.onclick = (event) => {
    event.stopPropagation();
    if (typeof openPlayerModal === "function") {
      openPlayerModal(typeof player === "string" ? { name: player } : player, team);
    } else {
      openPlayerDossier(typeof player === "string" ? { name: player } : player, team);
    }
  };
  return btn;
}


function catchPct(targets, rec) {
  const t = +targets || 0, r = +rec || 0;
  if (t <= 0) return null;
  return Math.round((r / t) * 1000) / 10;
}

function targetsRecLine(targets, rec) {
  const t = +targets || 0, r = +rec || 0;
  const pct = catchPct(t, r);
  return "Targets " + t.toFixed(1) + " · Rec " + r.toFixed(1) + (pct == null ? "" : " · Catch " + pct + "%");
}

function targetsRecEl(targets, rec, className) {
  const el = document.createElement("div");
  if (className) el.className = className;
  el.textContent = targetsRecLine(targets, rec);
  return el;
}

function seasonChips(player, modelYds, kind) {
  const s = seasonAverages(player);
  const wrap = document.createElement("div");
  wrap.className = "sz-chips";
  const games = s.games ? " (" + s.games + "g)" : "";
  const bits = [];
  const add = (label, seasonVal, simVal, suffix) => {
    if (seasonVal == null && simVal == null) return;
    const sv = seasonVal == null ? "—" : (typeof seasonVal === "number" ? (Math.abs(seasonVal) >= 10 ? seasonVal.toFixed(1) : seasonVal.toFixed(2)) : seasonVal);
    const line = { label, season: sv + (suffix || "") };
    if (simVal != null && Number.isFinite(+simVal)) line.sim = (Math.abs(simVal) >= 10 ? (+simVal).toFixed(1) : (+simVal).toFixed(2)) + (suffix || "");
    bits.push(line);
  };
  if (player.pos === "QB") {
    add("Att/g", s.att_pg, player.att);
    add("Comp/g", s.comp_pg, player.comp);
    add("Pass yds/g", s.pass_yds_pg, modelYds || player.passYds);
    add("Car/g", s.carries_pg, player.carries);
    add("Rush yds/g", s.rush_yds_pg, player.rushYds);
  } else {
    if (player.pos === "RB") {
      if (s.car_share != null) add("Car shr", s.car_share, null, "%");
      add("Car/g", s.carries_pg, player.carries);
      add("Rush yds/g", s.rush_yds_pg, modelYds || player.rushYds);
    }
    if (s.tgt_share != null) add("Tgt shr", s.tgt_share, null, "%");
    add("Tgt/g", s.tgt_pg, player.targets);
    add("Rec/g", s.rec_pg, player.rec);
    add("Rec yds/g", s.rec_yds_pg, player.pos === "RB" ? player.recYds : (modelYds || player.recYds));
    const seasonCatch = catchPct(s.tgt_pg, s.rec_pg);
    const simCatch = catchPct(player.targets, player.rec);
    if (seasonCatch != null || simCatch != null) add("Catch", seasonCatch, simCatch, "%");
    if (s.routes_pg != null) add("Routes/g", s.routes_pg);
    else if (s.route_pct != null) add("Route %", Math.round(+s.route_pct * 1000) / 10, null, "%");
  }
  bits.forEach(bit => {
    const chip = document.createElement("span");
    chip.className = "sz-chip";
    const seasonLow = bit.label.indexOf("yds") >= 0 && bit.sim && bit.season !== "—" && +bit.sim < +bit.season * 0.7;
    if (seasonLow) chip.classList.add("low");
    chip.innerHTML = "<em>" + bit.label + "</em> " + bit.season + (bit.sim != null ? " <span class='sz-sim'>sim " + bit.sim + "</span>" : "") + (bit === bits[0] ? "<span class='sz-g'>" + games + "</span>" : "");
    wrap.append(chip);
  });
  if (!wrap.childNodes.length) {
    const empty = document.createElement("span");
    empty.className = "hint";
    empty.textContent = "No season sample yet";
    wrap.append(empty);
  }
  return wrap;
}

function usagePanel(game, sc, model) {
  const box = document.createElement("div");
  box.className = "sc-block players";
  markSection(box, "sec-players");
  const head = document.createElement("h3");
  head.textContent = "Players";
  const hint = document.createElement("p");
  hint.className = "hint";
  hint.textContent = "Season averages sit next to the sim. Usage moves his share and rebalances teammates. RBs also have receiving sliders, QBs have a rush slider. Yards is a direct projection — it is not capped at 160% of the sim. Tap a name for the full stat page.";
  box.append(head, hint);
  if (!sc.playerSuccess) sc.playerSuccess = { away: {}, home: {} };
  if (!sc.playerYards) sc.playerYards = { away: {}, home: {} };
  if (!sc.playerRecYards) sc.playerRecYards = { away: {}, home: {} };
  if (!sc.playerRushYards) sc.playerRushYards = { away: {}, home: {} };
  if (!sc.playerRecSuccess) sc.playerRecSuccess = { away: {}, home: {} };
  if (!sc.playerRushSuccess) sc.playerRushSuccess = { away: {}, home: {} };
  if (!sc.usage) sc.usage = { away: emptyUsage(), home: emptyUsage() };

  ["away", "home"].forEach(key => {
    const team = game[key];
    const pack = (model[key] && model[key].usage) || { carries: {}, targets: {}, qbAtt: {}, players: [] };
    const usage = sc.usage[key] || emptyUsage();
    const modelU = pack;
    const players = (pack.players || []).slice();
    const rank = { QB: 0, RB: 1, WR: 2, TE: 3 };
    players.sort((a, b) => (rank[a.pos] ?? 9) - (rank[b.pos] ?? 9) || ((b.targets || 0) + (b.carries || 0) + (b.att || 0)) - ((a.targets || 0) + (a.carries || 0) + (a.att || 0)));
    const teammates = (game.engine[key].players || []);
    const rates = sc.playerSuccess[key] || (sc.playerSuccess[key] = {});
    const yardsMap = sc.playerYards[key] || (sc.playerYards[key] = {});
    const recYardsMap = sc.playerRecYards[key] || (sc.playerRecYards[key] = {});
    const rushYardsMap = sc.playerRushYards[key] || (sc.playerRushYards[key] = {});
    const recRates = sc.playerRecSuccess[key] || (sc.playerRecSuccess[key] = {});
    const rushRates = sc.playerRushSuccess[key] || (sc.playerRushSuccess[key] = {});

    const teamBox = document.createElement("details");
    teamBox.className = "sc-team-list";
    teamBox.open = true;
    const sum = document.createElement("summary");
    paintTeam(sum, team);
    sum.append(document.createTextNode(" " + team));
    teamBox.append(sum);

    ["QB", "RB", "WR", "TE"].forEach(pos => {
      const group = players.filter(player => player.pos === pos);
      if (!group.length) return;
      const posBox = document.createElement("details");
      posBox.className = "sc-pos-list";
      posBox.open = pos === "QB" || pos === "RB" || pos === "WR" || pos === "TE";
      markSection(posBox, pos === "TE" ? "sec-pos-TE" : ("sec-pos-" + pos));
      const posSum = document.createElement("summary");
      posSum.textContent = pos + "s";
      posBox.append(posSum);

      group.forEach(player => {
        if (!player || !player.name) return;
        const full = teammates.find(item => item.name === player.name) || player;
        // v79: the usage pack's "targets" is a relative weight, not a count, which made catch % read 100%.
        // After a sim run, use the sim's own box-score means. Before one, derive targets from the
        // projected receptions and the player's own season catch rate so the three numbers add up.
        const simSide = state.sim && state.sim[key];
        const simP = simSide && (simSide.players || []).find(item => item.name === player.name);
        let simTargets, simRec, simComp;
        if (simP) {
          simTargets = simP.targets; simRec = simP.rec; simComp = simP.comp;
        } else {
          const sAvg = seasonAverages(full) || {};
          const seasonCatch = +sAvg.tgt_pg > 0 && sAvg.rec_pg != null ? Math.max(0.5, Math.min(0.9, +sAvg.rec_pg / +sAvg.tgt_pg)) : 0.65;
          simRec = player.rec == null ? null : +player.rec;
          simTargets = simRec == null ? null : simRec / seasonCatch;
          const attN = +player.att, rateN = +full.comp;
          simComp = Number.isFinite(attN) && rateN > 0 && rateN < 1 ? attN * rateN : null;
        }
        const chipSrc = Object.assign({}, full, {
          att: simP ? simP.att : player.att, comp: simComp, passYds: simP ? simP.passYds : player.passYds,
          carries: simP ? simP.carries : player.carries, rushYds: simP ? simP.rushYds : player.rushYds,
          targets: simTargets, rec: simRec, recYds: simP ? simP.recYds : player.recYds,
        });
        player = Object.assign({}, player, { targets: simTargets, rec: simRec });
        if (rates[player.name] == null) rates[player.name] = 100;
        const modelY = primaryYards(player);
        const kind = player.pos === "QB" ? "qbAtt" : player.pos === "RB" ? "carries" : "targets";
        const shareKind = player.pos === "RB" ? "carries" : (player.pos === "QB" ? "qbAtt" : "targets");
        if (!usage[shareKind]) usage[shareKind] = Object.assign({}, modelU[shareKind] || {});
        const modelShare = +((modelU[shareKind] || {})[player.name]) || 0;
        const liveShare = () => Math.round(+((usage[shareKind] || {})[player.name]) || 0);
        const yMax = yardsMaxFor(full, modelY);
        const yMin = 0;

        const card = document.createElement("div");
        card.className = "sz-card";
        paintTeam(card, team);
        const top = document.createElement("div");
        top.className = "sz-top";
        top.append(avatarEl({ name: player.name, team, espn_id: player.espn_id || full.espn_id }, "sm"));
        const id = document.createElement("div");
        id.className = "sz-id";
        const nameBtn = playerLink(Object.assign({}, player, { espn_id: player.espn_id || full.espn_id }), team);
        const posEl = document.createElement("span");
        posEl.className = "sz-pos";
        posEl.textContent = player.pos || "";
        id.append(nameBtn, posEl);
        top.append(id);
        card.append(top);
        card.append(seasonChips(chipSrc, modelY, shareKind));
        if (player.pos === "WR" || player.pos === "TE" || player.pos === "RB") {
          const simLine = targetsRecEl(player.targets, player.rec, "sz-sim-line");
          simLine.style.margin = "4px 0 2px";
          simLine.style.fontWeight = "600";
          card.append(simLine);
        }


        const shareName = shareKind === "qbAtt" ? "dropback share" : shareKind === "carries" ? "carry share" : "target share";
        // Usage slider — one row: label, slider, value, season/model average
        if (shareKind !== "qbAtt" || (modelU.qbAtt && Object.keys(modelU.qbAtt).length)) {
          const usageRange = document.createElement("input");
          usageRange.type = "range";
          usageRange.min = "0";
          const usageCeil = shareKind === "targets" ? Math.max(45, Math.min(50, Math.round(Math.max(modelShare, 1) * 3))) : Math.max(30, Math.min(85, Math.round(Math.max(modelShare, 1) * 3)));
          usageRange.max = String(usageCeil);
          usageRange.step = "1";
          usageRange.value = String(liveShare());
          usageRange.setAttribute("aria-label", player.name + " " + shareName);
          usageRange.setAttribute("data-share", shareKind);
          usageRange.setAttribute("data-name", player.name);
          const usageRow = controlRow({
            label: shareName.charAt(0).toUpperCase() + shareName.slice(1),
            valueText: liveShare() + "%",
            hintText: (shareKind === "targets" ? "controls targets, not receptions · " : "") + "sim " + Math.round(modelShare) + "%",
            input: usageRange,
          });
          const paintUsage = () => usageRow.paint(liveShare() + "%", (shareKind === "targets" ? "controls targets, not receptions · " : "") + "sim " + Math.round(modelShare) + "%");
          usageRange.oninput = () => {
            bumpShare(usage[shareKind], player.name, +usageRange.value);
            sc.usage[key] = usage;
            paintUsage();
            posBox.querySelectorAll("input[data-share='" + shareKind + "']").forEach(el => {
              const nm = el.getAttribute("data-name");
              if (usage[shareKind][nm] != null) el.value = String(Math.round(+usage[shareKind][nm] || 0));
              const other = el.closest(".ctrl-row");
              if (other && other.paint) {
                const v = Math.round(+(usage[shareKind][nm]) || 0);
                other.paint(v + "%");
              }
            });
            saveScenario(game.id, sc);
          };
          card.append(usageRow);
        }

        // Yards slider + stepper
        const currentY = () => {
          if (yardsMap[player.name] != null) return +yardsMap[player.name];
          const pct = +rates[player.name] || 100;
          return Math.round((modelY * pct / 100) * 10) / 10;
        };
        const yardsRange = document.createElement("input");
        yardsRange.type = "range";
        yardsRange.min = String(yMin);
        yardsRange.max = String(yMax);
        yardsRange.step = "1";
        yardsRange.value = String(Math.round(currentY()));
        yardsRange.setAttribute("aria-label", player.name + " yards slider");
        const stepWrap = document.createElement("div");
        stepWrap.className = "sz-step";
        const minus = document.createElement("button");
        minus.type = "button";
        minus.textContent = "–";
        minus.setAttribute("aria-label", "Decrease " + player.name + " yards");
        const plus = document.createElement("button");
        plus.type = "button";
        plus.textContent = "+";
        plus.setAttribute("aria-label", "Increase " + player.name + " yards");
        const num = document.createElement("input");
        num.type = "number";
        num.min = "0";
        num.max = String(yMax);
        num.step = "1";
        num.value = String(Math.round(currentY()));
        num.setAttribute("aria-label", player.name + " projected yards");
        stepWrap.append(minus, num, plus);
        const yardsRow = controlRow({
          cls: "yards",
          label: yardsLabel(player),
          valueText: "",
          hintText: "",
          input: yardsRange,
          extra: stepWrap,
        });
        const paintYards = () => {
          const y = currentY();
          const pct = modelY > 0.2 ? Math.round(y / modelY * 100) : 100;
          yardsRow.paint(
            Number.isFinite(y) ? (y >= 10 ? y.toFixed(0) : y.toFixed(1)) : "—",
            "sim " + (modelY ? modelY.toFixed(1) : "—") + "  ·  " + pct + "% of sim"
          );
        };
        paintYards();
        const setY = (val) => {
          const y = Math.max(0, Math.min(yMax, Math.round(+val)));
          yardsMap[player.name] = y;
          sc.playerYards[key] = yardsMap;
          if (modelY > 0.2) rates[player.name] = Math.round(y / modelY * 100);
          sc.playerSuccess[key] = rates;
          num.value = String(y);
          yardsRange.value = String(y);
          paintYards();
          saveScenario(game.id, sc);
        };
        minus.onclick = () => setY(currentY() - 1);
        plus.onclick = () => setY(currentY() + 1);
        num.oninput = () => { if (num.value !== "") setY(num.value); };
        yardsRange.oninput = () => setY(yardsRange.value);
        card.append(yardsRow);

        function addYardsBlock(map, rateMap, modelVal, label, kind, cls) {
          if (rateMap[player.name] == null) rateMap[player.name] = 100;
          const cap = yardsMaxFor(full, modelVal, kind);
          const cur = () => {
            if (map[player.name] != null) return +map[player.name];
            const pct = +rateMap[player.name] || 100;
            return Math.round((modelVal * pct / 100) * 10) / 10;
          };
          const rangeB = document.createElement("input");
          rangeB.type = "range"; rangeB.min = "0"; rangeB.max = String(cap); rangeB.step = "1";
          rangeB.value = String(Math.round(cur()));
          const wrap = document.createElement("div");
          wrap.className = "sz-step";
          const minusB = document.createElement("button");
          minusB.type = "button"; minusB.textContent = "–";
          const plusB = document.createElement("button");
          plusB.type = "button"; plusB.textContent = "+";
          const numB = document.createElement("input");
          numB.type = "number"; numB.min = "0"; numB.max = String(cap); numB.step = "1";
          numB.value = String(Math.round(cur()));
          wrap.append(minusB, numB, plusB);
          const row = controlRow({
            cls: "yards" + (cls ? " " + cls : ""),
            label: label,
            valueText: "",
            hintText: "",
            input: rangeB,
            extra: wrap,
          });
          const paint = () => {
            const y = cur();
            const pct = modelVal > 0.2 ? Math.round(y / modelVal * 100) : 100;
            row.paint(
              Number.isFinite(y) ? (y >= 10 ? y.toFixed(0) : y.toFixed(1)) : "—",
              "sim " + (modelVal ? modelVal.toFixed(1) : "—") + "  ·  " + pct + "% of sim"
            );
          };
          paint();
          const setVal = (val) => {
            const y = Math.max(0, Math.min(cap, Math.round(+val)));
            map[player.name] = y;
            if (modelVal > 0.2) rateMap[player.name] = Math.round(y / modelVal * 100);
            numB.value = String(y);
            rangeB.value = String(y);
            paint();
            saveScenario(game.id, sc);
          };
          minusB.onclick = () => setVal(cur() - 1);
          plusB.onclick = () => setVal(cur() + 1);
          numB.oninput = () => { if (numB.value !== "") setVal(numB.value); };
          rangeB.oninput = () => setVal(rangeB.value);
          card.append(row);
        }

        function addShareBlock(kind, shareName, cls) {
          if (!usage[kind]) usage[kind] = Object.assign({}, modelU[kind] || {});
          const modelShare2 = +((modelU[kind] || {})[player.name]) || 0;
          const live = () => Math.round(+((usage[kind] || {})[player.name]) || 0);
          const ceil = kind === "targets" ? Math.max(45, Math.min(50, Math.round(Math.max(modelShare2, 1) * 3))) : Math.max(30, Math.min(85, Math.round(Math.max(modelShare2, 1) * 3)));
          const rangeB = document.createElement("input");
          rangeB.type = "range"; rangeB.min = "0"; rangeB.max = String(ceil); rangeB.step = "1";
          rangeB.value = String(live());
          rangeB.setAttribute("data-share", kind);
          rangeB.setAttribute("data-name", player.name);
          const row = controlRow({
            cls: cls,
            label: shareName.charAt(0).toUpperCase() + shareName.slice(1),
            valueText: live() + "%",
            hintText: (kind === "targets" ? "controls targets, not receptions · " : "") + "sim " + Math.round(modelShare2) + "%",
            input: rangeB,
          });
          const paint = () => row.paint(live() + "%", (kind === "targets" ? "controls targets, not receptions · " : "") + "sim " + Math.round(modelShare2) + "%");
          rangeB.oninput = () => {
            bumpShare(usage[kind], player.name, +rangeB.value);
            sc.usage[key] = usage;
            paint();
            teamBox.querySelectorAll("input[data-share='" + kind + "']").forEach(inp => {
              const nm = inp.getAttribute("data-name");
              const v = Math.round(+(usage[kind][nm]) || 0);
              inp.value = String(v);
              const other = inp.closest(".ctrl-row");
              if (other && other.paint) other.paint(v + "%");
            });
            saveScenario(game.id, sc);
          };
          card.append(row);
        }

        function addCountBlock(map, modelVal, label, cls, capCeil) {
          if (map[player.name] == null) map[player.name] = modelVal;
          const cap = Math.max(capCeil, Math.ceil(Math.max(modelVal * 3, 8)));
          const cur = () => +map[player.name] || 0;
          const rangeB = document.createElement("input");
          rangeB.type = "range"; rangeB.min = "0"; rangeB.max = String(cap); rangeB.step = "0.5";
          rangeB.value = String(cur());
          const row = controlRow({
            cls: cls,
            label: label,
            valueText: cur().toFixed(1),
            hintText: "sim " + (modelVal || 0).toFixed(1),
            input: rangeB,
          });
          rangeB.oninput = () => {
            map[player.name] = Math.max(0, +rangeB.value);
            sc.usage[key] = usage;
            row.paint(cur().toFixed(1));
            saveScenario(game.id, sc);
          };
          card.append(row);
        }

        if (player.pos === "RB") {
          const sub = document.createElement("div");
          sub.className = "sz-subhead";
          sub.textContent = "Receiving";
          card.append(sub);
          addShareBlock("targets", "target share", "alt");
          addYardsBlock(recYardsMap, recRates, +player.recYds || 0, "rec yds", "rec", "alt");
        }
        if (player.pos === "QB") {
          if (!usage.qbRush) usage.qbRush = Object.assign({}, modelU.qbRush || qbRushFromPack(modelU));
          const sub = document.createElement("div");
          sub.className = "sz-subhead";
          sub.textContent = "Rushing";
          card.append(sub);
          addCountBlock(usage.qbRush, +player.carries || 0, "Rush att", "alt", 16);
          addYardsBlock(rushYardsMap, rushRates, +player.rushYds || 0, "rush yds", "rush", "alt");
        }

        posBox.append(card);
      });
      teamBox.append(posBox);
    });
    box.append(teamBox);
  });
  return box;
}

function fmtRank(n) {
  if (n == null) return "—";
  const v = Number(n);
  const suffix = v % 10 === 1 && v % 100 !== 11 ? "st" : v % 10 === 2 && v % 100 !== 12 ? "nd" : v % 10 === 3 && v % 100 !== 13 ? "rd" : "th";
  return v + suffix;
}

function rankClass(n) {
  if (n == null) return "rank";
  if (n <= 10) return "rank good";
  if (n <= 20) return "rank mid";
  return "rank";
}


function gameLogEl(team, games) {
  const details = document.createElement("details");
  details.className = "game-log";
  const sum = document.createElement("summary");
  sum.textContent = "Game log  (" + games.length + ")";
  details.append(sum);
  const scroller = document.createElement("div");
  scroller.className = "game-log-scroll";
  const table = document.createElement("table");
  const head = document.createElement("tr");
  ["Wk", "Opp", "H/A", "Score", "Run-Pass", "Run%", "Q1", "Q2", "Q3", "Q4", "OT"].forEach(label => {
    const th = document.createElement("th");
    th.textContent = label;
    head.append(th);
  });
  table.append(head);
  const qcell = (pair) => !pair ? "—" : pair[0] + "-" + pair[1];
  games.forEach(game => {
    const tr = document.createElement("tr");
    const result = game.result || "";
    tr.className = result === "W" ? "win" : result === "L" ? "loss" : "";
    const opp = (game.at === "away" ? "@" : "vs ") + (game.opp || "");
    const score = result + " " + (game.pts ?? "") + "-" + (game.opp_pts ?? "");
    const mix = (game.run_plays ?? "—") + "-" + (game.pass_plays ?? "—");
    const runp = game.run_pct == null ? "—" : game.run_pct.toFixed(1) + "%";
    [game.week ?? "—", opp, game.at === "away" ? "A" : "H", score, mix, runp, qcell(game.q1), qcell(game.q2), qcell(game.q3), qcell(game.q4), qcell(game.ot)].forEach(text => {
      const td = document.createElement("td");
      td.textContent = text;
      tr.append(td);
    });
    table.append(tr);
  });
  scroller.append(table);
  details.append(scroller);
  return details;
}

function teamStatsPanel(game) {
  const pack = state.teamStats;
  if (!pack || !pack.teams) return null;
  const away = pack.teams[game.away];
  const home = pack.teams[game.home];
  if (!away && !home) return null;
  const card = document.createElement("article");
  card.className = "slip team-stats";
  markSection(card, "sec-team-stats");
  const title = document.createElement("h2");
  title.textContent = "Team stats";
  card.append(title);
  const asof = document.createElement("p");
  asof.className = "asof";
  const week = pack.through_week != null ? " through week " + pack.through_week : "";
  const day = pack.as_of ? " · as of " + pack.as_of : "";
  asof.textContent = (pack.source || "nflverse") + week + day;
  card.append(asof);
  const grid = document.createElement("div");
  grid.className = "grid";
  ["away", "home"].forEach(key => {
    const row = pack.teams[game[key]];
    if (!row) return;
    const el = document.createElement("div");
    el.className = "ts-card";
    paintTeam(el, game[key]);
    const head = document.createElement("header");
    const who = document.createElement("strong");
    who.append(logoEl(game[key], "sm"), document.createTextNode(" " + game[key] + "  " + row.games + "g"));
    const ranks = document.createElement("div");
    ranks.className = "ranks";
    [["Off yds", row.off && row.off.yds_rank], ["Off pass", row.off && row.off.pass_ypg_rank], ["Off rush", row.off && row.off.rush_ypg_rank], ["Off pts", row.off && row.off.pts_rank], ["Def yds", row.def && row.def.yds_rank], ["Def pass", row.def && row.def.pass_ypg_rank], ["Def rush", row.def && row.def.rush_ypg_rank], ["Def pts", row.def && row.def.pts_rank]].forEach(([label, rank]) => {
      const chip = document.createElement("span");
      chip.className = rankClass(rank);
      chip.textContent = label + " " + fmtRank(rank);
      ranks.append(chip);
    });
    head.append(who, ranks);
    el.append(head);
    function section(title, pairs) {
      const h = document.createElement("h3");
      h.textContent = title;
      el.append(h);
      const dl = document.createElement("dl");
      pairs.forEach(([k, v]) => {
        const dt = document.createElement("dt");
        dt.textContent = k;
        const dd = document.createElement("dd");
        dd.textContent = v;
        dl.append(dt, dd);
      });
      el.append(dl);
    }
    const o = row.off || {};
    const d = row.def || {};
    const pct = (v) => v == null ? "—" : Math.round(v * 1000) / 10 + "%";
    const withRank = (val, rank) => (val ?? "—") + (rank != null ? "  (" + fmtRank(rank) + ")" : "");
    section("Offense", [
      ["Yds/g", withRank(o.ypg, o.yds_rank)],
      ["Pass yds/g", withRank(o.pass_ypg, o.pass_ypg_rank)],
      ["Rush yds/g", withRank(o.rush_ypg, o.rush_ypg_rank)],
      ["Pts/g", withRank(o.ppg, o.pts_rank)],
      ["Giveaways", (o.giveaways ?? "—") + (o.giveaways_pg != null ? "  (" + o.giveaways_pg + "/g)" : "")],
      ["3rd down", pct(o.third_down_pct)],
    ]);
    section("Defense", [
      ["Yds/g", withRank(d.ypg, d.yds_rank)],
      ["Pass yds/g", withRank(d.pass_ypg, d.pass_ypg_rank)],
      ["Rush yds/g", withRank(d.rush_ypg, d.rush_ypg_rank)],
      ["Pts/g", d.ppg ?? "—"],
      ["Sacks", d.sacks ?? "—"],
      ["INTs", d.ints ?? "—"],
      ["Forced fumbles", d.forced_fumbles ?? "—"],
      ["Takeaways", (d.takeaways ?? "—") + (d.takeaways_pg != null ? "  (" + d.takeaways_pg + "/g)" : "")],
      ["3rd down allowed", pct(d.third_down_pct)],
      ["TO diff", row.to_diff ?? "—"],
    ]);
    const pace = row.pace || {};
    section("Pace & possession", [
      ["Plays/g", withRank(pace.plays_pg, pace.plays_pg_rank)],
      ["Sec/play", withRank(pace.sec_per_play, pace.sec_per_play_rank)],
      ["Neutral plays/g", withRank(pace.neutral_plays_pg, pace.neutral_plays_pg_rank)],
      ["Neutral sec/play", withRank(pace.neutral_sec_per_play, pace.neutral_sec_per_play_rank)],
      ["Time of poss", withRank(pace.top, pace.top_rank)],
    ]);
    const split = row.split || {};
    const pctPts = (v) => v == null ? "—" : v.toFixed(1) + "%";
    section("Run vs pass", [
      ["Season run", withRank(pctPts(split.run_pct), split.run_pct_rank)],
      ["Season pass", withRank(pctPts(split.pass_pct), split.pass_pct_rank)],
      ["Run / pass plays", (split.run_plays ?? "—") + " / " + (split.pass_plays ?? "—")],
      ["Neutral run", withRank(pctPts(split.neutral_run_pct), split.neutral_run_pct_rank)],
      ["Neutral pass", pctPts(split.neutral_pass_pct)],
    ]);
    if (row.game_log && row.game_log.length) {
      el.append(gameLogEl(game[key], row.game_log));
    }
    grid.append(el);
  });
  card.append(grid);
  return card;
}

function boardOffer(name, stat) {
  const board = (state.data.players || []).find(item => item.name === name);
  const block = board && board.stats && board.stats[stat];
  if (!block || block.line == null) return null;
  if (block.line_source !== "live" && !block.books) return null;
  const books = block.books || {};
  const book = books.dk ? "DK" : books.fd ? "FD" : "line";
  return { line: block.line, book, odds: (books.dk || books.fd || {}).over };
}

function lineChips(player) {
  const map = player.pos === "QB"
    ? [["pass_att", "att", "Att"], ["completions", "comp", "Comp"], ["pass_yds", "passYds", "Pass yds"], ["pass_td", "passTd", "Pass TD"]]
    : [["rush_att", "carries", "Car"], ["rush_yds", "rushYds", "Rush yds"], ["receptions", "rec", "Rec"], ["rec_yds", "recYds", "Rec yds"], ["anytime_td", "anytime", "ATD"]];
  const chips = [];
  map.forEach(([stat, key, label]) => {
    const offer = boardOffer(player.name, stat);
    if (!offer || !player.q || !player.q[stat]) return;
    const over = probs(player.q[stat], offer.line).over;
    chips.push(label + " O " + fmtLine(offer.line) + " " + offer.book + " " + Math.round(over * 1000) / 10 + "%");
  });
  return chips;
}

function cmpDelta(next, prev) {
  const d = next - prev;
  const span = document.createElement("div");
  span.className = "delta " + (Math.abs(d) < 0.05 ? "" : d > 0 ? "up" : "down");
  const shown = (value) => Math.abs(value) >= 10 ? value.toFixed(1) : value.toFixed(2);
  span.textContent = shown(next) + (Math.abs(d) < 0.05 ? "" : (d > 0 ? " ▲" : " ▼") + Math.abs(d).toFixed(1));
  return span;
}

function scenarioCompare(game) {
  const card = document.createElement("article");
  card.className = "slip scenario-compare";
  markSection(card, "sec-compare");
  const title = document.createElement("h2");
  title.textContent = "Model vs Your Scenario";
  card.append(title);
  const scoreline = document.createElement("div");
  scoreline.className = "scoreline";
  const model = state.simModel;
  const scen = state.sim;
  scoreline.innerHTML = "<span>Model " + game.away + " " + model.away.score.toFixed(1) + " – " + model.home.score.toFixed(1) + " " + game.home + "</span>"
    + "<span>Scenario " + game.away + " " + scen.away.score.toFixed(1) + " – " + scen.home.score.toFixed(1) + " " + game.home + "</span>";
  card.append(scoreline);

  function sideTotals(side) {
    const tgt = side.players.reduce((s, p) => s + (p.pos === "QB" ? 0 : (+p.targets || 0)), 0);
    const car = side.players.reduce((s, p) => s + (+p.carries || 0), 0);
    return { tgt, car };
  }
  function index(side) {
    const map = {};
    side.players.forEach(player => { map[player.name] = player; });
    return map;
  }
  const modelMap = Object.assign(index(model.away), index(model.home));
  const modelTot = { away: sideTotals(model.away), home: sideTotals(model.home) };
  const scenTot = { away: sideTotals(scen.away), home: sideTotals(scen.home) };

  function pct(part, whole) {
    if (!whole) return 0;
    return Math.round((part / whole) * 1000) / 10;
  }
  function shareCell(next, prev) {
    const td = document.createElement("td");
    td.className = "num";
    const wrap = document.createElement("div");
    wrap.className = "share-cell";
    const now = document.createElement("div");
    now.textContent = next.toFixed(1) + "%";
    const was = document.createElement("div");
    was.className = "base";
    was.textContent = "model " + prev.toFixed(1) + "%";
    wrap.append(now, was);
    const d = next - prev;
    if (Math.abs(d) >= 0.4) {
      const delta = document.createElement("div");
      delta.className = "delta " + (d > 0 ? "up" : "down");
      delta.textContent = (d > 0 ? "▲" : "▼") + Math.abs(d).toFixed(1);
      wrap.append(delta);
    }
    td.append(wrap);
    return td;
  }
  function statCell(next, prev) {
    const td = document.createElement("td");
    td.className = "num";
    td.append(cmpDelta(next || 0, prev || 0));
    const was = document.createElement("div");
    was.className = "base";
    was.textContent = "model " + (Math.abs(prev) >= 10 ? (prev || 0).toFixed(1) : (prev || 0).toFixed(2));
    td.append(was);
    return td;
  }

  const table = document.createElement("table");
  const head = document.createElement("tr");
  ["Player", "C/ATT", "Car", "Rush yds", "Targets · Rec · Catch", "Rec yds", "Pass yds", "TDs", "Tgt %", "Carry %", "Over vs posted"].forEach(label => {
    const th = document.createElement("th");
    th.textContent = label;
    if (label !== "Player" && label !== "Over vs posted") th.className = "num";
    head.append(th);
  });
  table.append(head);

  ["away", "home"].forEach(key => {
    const teamRow = document.createElement("tr");
    teamRow.className = "team-row";
    const teamCell = document.createElement("td");
    teamCell.colSpan = 11;
    const who = document.createElement("div");
    who.className = "player-cell";
    who.append(logoEl(game[key], "sm"), document.createTextNode(" " + game[key]));
    teamCell.append(who);
    teamRow.append(teamCell);
    table.append(teamRow);

    const rows = [];
    scen[key].players.forEach(player => {
      const prior = modelMap[player.name];
      if (!prior) return;
      const notable = player.pos === "QB" ? player.att >= 1 || prior.att >= 1
        : player.carries >= 0.8 || prior.carries >= 0.8 || player.targets >= 1 || prior.targets >= 1;
      if (!notable) return;
      rows.push({ player, prior });
    });
    rows.sort((a, b) => {
      const ra = a.player.pos === "QB" ? 0 : a.player.pos === "RB" ? 1 : 2;
      const rb = b.player.pos === "QB" ? 0 : b.player.pos === "RB" ? 1 : 2;
      return ra - rb || (b.player.att + b.player.carries + b.player.targets) - (a.player.att + a.player.carries + a.player.targets);
    });
    rows.forEach(row => {
      const tr = document.createElement("tr");
      const name = document.createElement("td");
      const cell = document.createElement("div");
      cell.className = "player-cell";
      cell.append(avatarEl({ name: row.player.name, team: game[key], espn_id: row.player.espn_id }, "sm"));
      cell.append(playerLink(row.player, game[key]));
      const posEl = document.createElement("span");
      posEl.className = "sz-pos";
      posEl.textContent = "  " + (row.player.pos || "");
      cell.append(posEl);
      name.append(cell);
      tr.append(name);

      const isCatcher = row.player.pos !== "QB";
      const isRusher = row.player.pos === "RB" || (row.player.carries || 0) >= 1 || (row.prior.carries || 0) >= 1;
      const dash = () => { const empty = document.createElement("td"); empty.className = "num"; empty.textContent = "—"; return empty; };
      const tgtShare = () => isCatcher ? shareCell(
        pct(+row.player.targets || 0, scenTot[key].tgt),
        pct(+row.prior.targets || 0, modelTot[key].tgt)
      ) : dash();
      const carShare = () => isRusher ? shareCell(
        pct(+row.player.carries || 0, scenTot[key].car),
        pct(+row.prior.carries || 0, modelTot[key].car)
      ) : dash();
      const vol = document.createElement("td");
      vol.className = "num";
      if (isCatcher) {
        const now = document.createElement("div");
        now.className = "delta";
        now.textContent = targetsRecLine(row.player.targets, row.player.rec);
        vol.append(now);
        const was = document.createElement("div");
        was.className = "base";
        was.textContent = "model " + targetsRecLine(row.prior.targets, row.prior.rec);
        vol.append(was);
      } else {
        vol.textContent = "—";
      }
      const tds = row.player.pos === "QB" ? row.player.passTd : (row.player.rushTd + row.player.recTd);
      const priorTds = row.prior.pos === "QB" ? row.prior.passTd : (row.prior.rushTd + row.prior.recTd);
      const cAttCell = document.createElement("td");
      cAttCell.className = "num";
      if (row.player.pos === "QB" && ((row.player.att || 0) >= 1 || (row.prior.att || 0) >= 1)) {
        const curC = Number(row.player.comp || 0), curA = Number(row.player.att || 0);
        const prevC = Number(row.prior.comp || 0), prevA = Number(row.prior.att || 0);
        const topLine = document.createElement("div");
        topLine.textContent = curC.toFixed(1) + " / " + curA.toFixed(1);
        const pctLine = document.createElement("div");
        pctLine.className = "base";
        pctLine.textContent = "model " + prevC.toFixed(1) + " / " + prevA.toFixed(1) + (curA > 0 ? " (" + Math.round((curC / curA) * 1000) / 10 + "%)" : "");
        cAttCell.append(topLine, pctLine);
      } else {
        cAttCell.textContent = "—";
      }
      tr.append(cAttCell);
      tr.append(statCell(row.player.carries || 0, row.prior.carries || 0));
      tr.append(statCell(row.player.rushYds || 0, row.prior.rushYds || 0));
      tr.append(vol);
      tr.append(statCell(row.player.recYds || 0, row.prior.recYds || 0));
      tr.append(statCell(row.player.passYds || 0, row.prior.passYds || 0));
      tr.append(statCell(tds, priorTds));
      tr.append(tgtShare());
      tr.append(carShare());

      const lineCell = document.createElement("td");
      const wrap = document.createElement("div");
      wrap.className = "lines";
      lineChips(row.player).forEach(text => {
        const chip = document.createElement("span");
        chip.className = "line-chip";
        chip.textContent = text;
        wrap.append(chip);
      });
      if (!wrap.childNodes.length) wrap.textContent = "—";
      lineCell.append(wrap);
      tr.append(lineCell);
      table.append(tr);
    });
  });
  const scHint = document.createElement("p");
  scHint.className = "hint sc-scroll-hint";
  scHint.textContent = "Swipe table sideways to see all stats (C/ATT, Rush, Rec, Pass, TDs, Shares, Lines).";
  const scWrap = document.createElement("div");
  scWrap.className = "table-scroll sc-table-scroll";
  scWrap.append(table);
  card.append(scHint, scWrap);
  const note = document.createElement("p");
  note.className = "hint";
  note.textContent = "Tgt % and carry % are each player's share of that team's scenario volume. Scenario numbers are in the box scores below. Over % uses your scenario draws against the posted live line.";
  card.append(note);
  return card;
}



const ALT_OVERS = { receptions: [2, 3, 4], rec_yds: [40, 60], rush_yds: [40, 60] };
const STAT_MARKET_LABEL = {
  pass_yds: "pass yds", pass_td: "pass TDs", completions: "completions", pass_att: "pass att",
  rush_yds: "rush yds", rush_att: "carries", rush_td: "rush TDs",
  receptions: "rec", rec_yds: "rec yds", rec_td: "rec TDs",
  anytime_td: "anytime TD", rush_rec_yds: "rush+rec yds"
};

function betterAmerican(a, b) {
  if (a == null) return b;
  if (b == null) return a;
  const da = a > 0 ? 1 + a / 100 : 1 + 100 / Math.abs(a);
  const db = b > 0 ? 1 + b / 100 : 1 + 100 / Math.abs(b);
  return da >= db ? a : b;
}

function bookPriceFor(block, stat, side) {
  const books = (block && block.books) || {};
  let best = null, book = null, line = block && block.line != null ? +block.line : null;
  ["dk", "fd"].forEach(key => {
    const row = books[key];
    if (!row) return;
    let price = null;
    if (stat === "anytime_td") price = row.yes != null ? row.yes : row.over;
    else price = side === "under" ? row.under : row.over;
    if (price == null) return;
    if (best == null || betterAmerican(price, best) === price) {
      best = price;
      book = key.toUpperCase();
      if (row.line != null) line = +row.line;
    }
  });
  if (best == null) {
    if (stat === "anytime_td" && block && block.over != null) { best = +block.over; book = block.best_book || "DK"; }
    else if (side === "under" && block && block.under != null) { best = +block.under; book = block.best_book || "DK"; }
    else if (side !== "under" && block && block.over != null && stat !== "anytime_td") { best = +block.over; book = block.best_book || "DK"; }
  }
  return best == null ? null : { price: best, book, line };
}

function collectGameMarkets(game) {
  const out = [];
  const seen = new Set();
  function add(row) {
    const id = [row.name, row.stat, row.side, row.line].join("|");
    if (seen.has(id)) return;
    seen.add(id);
    row.id = id;
    out.push(row);
  }
  (state.data.players || []).forEach(player => {
    if (player.game !== game.id) return;
    Object.keys(player.stats || {}).forEach(stat => {
      const block = player.stats[stat];
      if (!block || !STAT_MARKET_LABEL[stat]) return;
      if (block.line_source && block.line_source !== "live") return;
      const sides = stat === "anytime_td" ? ["over"] : ["over", "under"];
      sides.forEach(side => {
        const offer = bookPriceFor(block, stat, side);
        if (!offer || offer.line == null) return;
        add({
          name: player.name,
          team: player.team,
          pos: player.pos,
          stat,
          side,
          line: offer.line,
          book: offer.book,
          price: offer.price,
          alt: false
        });
      });
      (ALT_OVERS[stat] || []).forEach(rung => {
        const line = rung - 0.5;
        if (block.line != null && Math.abs(+block.line - line) < 1e-6) return;
        add({
          name: player.name,
          team: player.team,
          pos: player.pos,
          stat,
          side: "over",
          line,
          book: null,
          price: null,
          alt: true
        });
      });
    });
  });
  return out;
}

function ensureParlaySel(game) {
  if (!state.parlaySel || state.parlaySel.gameId !== game.id) {
    state.parlaySel = { gameId: game.id, ids: [] };
  }
  return state.parlaySel;
}

function toggleParlayLeg(game, id) {
  const sel = ensureParlaySel(game);
  const at = sel.ids.indexOf(id);
  if (at >= 0) sel.ids.splice(at, 1);
  else {
    const board = state.sim && state.sim.parlay;
    const leg = ((board && board.legs) || []).find(row => row.id === id);
    const picked = (sel.ids.map(pid => ((board && board.legs) || []).find(row => row.id === pid)).filter(Boolean));
    if (leg && picked.some(row => KongSim.legsContradict(row, leg))) return;
    sel.ids.push(id);
  }
  render();
}

function pct(value) {
  if (value == null || !isFinite(value)) return "—";
  return (Math.round(value * 1000) / 10).toFixed(1) + "%";
}

function evText(ev) {
  if (ev == null || !isFinite(ev)) return "—";
  const sign = ev > 0 ? "+" : "";
  return sign + (ev * 100).toFixed(1) + "%";
}

function scenarioParlayPanel(game) {
  const board = state.sim && state.sim.parlay;
  const card = document.createElement("article");
  card.className = "slip scenario-parlay";
  const title = document.createElement("h2");
  title.textContent = "Scenario Parlay";
  card.append(title);
  const hint = document.createElement("p");
  hint.className = "hint";
  hint.textContent = "Hit % is the share of your script's sim draws that clear the number. Joint % uses the same draws, so correlation is real, not multiplied. Unders only show when they carry a real edge. Anytime TDs at +150 or longer are small stakes.";
  card.append(hint);
  if (!board || !(board.legs || []).length) {
    const empty = document.createElement("p");
    empty.className = "meta";
    empty.textContent = state.sim ? "No posted DK/FD props for this matchup." : "Run a sim to build parlays from this script.";
    card.append(empty);
    return card;
  }
  const sel = ensureParlaySel(game);
  const byId = {};
  board.legs.forEach(leg => { byId[leg.id] = leg; });
  const picked = sel.ids.map(id => byId[id]).filter(Boolean);
  sel.ids = picked.map(leg => leg.id);

  if (picked.length) {
    const slip = document.createElement("div");
    slip.className = "parlay-custom";
    const head = document.createElement("strong");
    head.textContent = "Your parlay · " + picked.length + " legs";
    slip.append(head);
    const list = document.createElement("div");
    list.className = "parlay-legs";
    picked.forEach(leg => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "parlay-chip on";
      chip.textContent = KongSim.parlayLabel(leg) + (leg.price != null ? " " + (leg.book ? leg.book + " " : "") + priceText(leg.price) : "");
      chip.onclick = () => toggleParlayLeg(game, leg.id);
      list.append(chip);
    });
    slip.append(list);
    const hit = KongSim.jointParlayRate(picked, board.weights, board.n);
    const booked = picked.every(leg => leg.price != null) ? picked.reduce((d, leg) => d * (leg.price > 0 ? 1 + leg.price / 100 : 1 + 100 / Math.abs(leg.price)), 1) : null;
    const price = booked != null ? KongSim.parlayAmerican(booked) : null;
    const ev = price != null ? KongSim.parlayEv(hit, price, 0) : null;
    const fair = KongSim.parlayAmerican(hit > 0 ? 1 / hit : null);
    const meta = document.createElement("p");
    meta.className = "parlay-joint";
    meta.innerHTML = "Joint hit <strong>" + pct(hit) + "</strong> · Fair " + priceText(fair)
      + (price != null ? " · Est. price " + priceText(price) + " · EV " + evText(ev) : " · No combined book price")
      + (picked.some(leg => leg.smallStake) ? " · <span class='stake-tag'>small stake</span>" : "");
    slip.append(meta);
    const clear = document.createElement("button");
    clear.type = "button";
    clear.className = "parlay-clear";
    clear.textContent = "Clear slip";
    clear.onclick = () => { state.parlaySel = { gameId: game.id, ids: [] }; render(); };
    slip.append(clear);
    card.append(slip);
  } else {
    const tip = document.createElement("p");
    tip.className = "meta";
    tip.textContent = "Tap legs to build a custom parlay and see the joint hit % live.";
    card.append(tip);
  }

  const autos = board.autos || {};
  [2, 3, 4].forEach(k => {
    const rows = autos[k] || [];
    if (!rows.length) return;
    const block = document.createElement("div");
    block.className = "parlay-auto";
    const lab = document.createElement("strong");
    lab.textContent = k + "-leg auto";
    block.append(lab);
    rows.forEach(row => {
      const item = document.createElement("button");
      item.type = "button";
      item.className = "parlay-auto-row";
      const evCls = (row.ev || 0) > 0 ? "up" : "down";
      item.innerHTML = "<span class='legs'>" + (row.labels || []).join(" + ") + "</span>"
        + "<span class='odds'>Joint " + pct(row.hit) + " · Fair " + priceText(row.fair)
        + " · " + (row.priceSource === "sgp" ? "SGP " : "Est. ") + priceText(row.price)
        + " · <em class='" + evCls + "'>EV " + evText(row.ev) + "</em>"
        + (row.smallStake ? " · <span class='stake-tag'>small stake</span>" : "") + "</span>";
      item.onclick = () => { state.parlaySel = { gameId: game.id, ids: row.ids.slice() }; render(); };
      block.append(item);
    });
    card.append(block);
  });

  const overs = board.legs.filter(leg => !leg.missing && leg.side !== "under");
  const unders = board.legs.filter(leg => !leg.missing && leg.side === "under" && leg.ev != null && leg.ev >= 0.03);
  overs.sort((a, b) => (b.ev == null ? -9 : b.ev) - (a.ev == null ? -9 : a.ev) || b.hit - a.hit);
  unders.sort((a, b) => (b.ev || 0) - (a.ev || 0));
  const rows = overs.concat(unders);

  const wrap = document.createElement("div");
  wrap.className = "parlay-table-wrap";
  const table = document.createElement("table");
  table.className = "parlay-table";
  const betText = (leg) => leg.stat === "anytime_td" ? "Anytime TD"
    : (leg.alt ? (Math.round(+leg.line + 0.5) + "+ " + (leg.market || "")) : ((leg.side === "under" ? "U" : "O") + leg.line + " " + (leg.market || "")));
  // American odds -> decimal payout, so Price and Fair sort the same way (bigger payout = higher).
  const payout = (a) => { const x = Number(a); if (!Number.isFinite(x) || x === 0) return null; return x > 0 ? 1 + x / 100 : 1 + 100 / Math.abs(x); };
  const SORTS = {
    name: (leg) => String(leg.name || "").toLowerCase(),
    bet: (leg) => betText(leg).toLowerCase(),
    price: (leg) => payout(leg.price),
    hit: (leg) => (leg.hit == null ? null : +leg.hit),
    modelHit: (leg) => (leg.modelHit == null ? null : +leg.modelHit),
    fair: (leg) => payout(leg.fair),
    ev: (leg) => (leg.ev == null ? null : +leg.ev),
  };
  const COLS = [["name", "Player"], ["bet", "Bet"], ["price", "Price"], ["hit", "Scenario"], ["modelHit", "Model"], ["fair", "Fair"], ["ev", "EV"]];
  const head = document.createElement("thead");
  const headRow = document.createElement("tr");
  headRow.append(document.createElement("th"));
  const body = document.createElement("tbody");
  const ps = () => state.parlaySort || { key: null, dir: "desc" };
  function sortedRows() {
    const cur = ps();
    if (!cur.key) return rows.slice();
    const get = SORTS[cur.key];
    const mul = cur.dir === "asc" ? 1 : -1;
    return rows.slice().sort((x, y) => {
      const ax = get(x), ay = get(y);
      if (ax == null && ay == null) return 0;
      if (ax == null) return 1;
      if (ay == null) return -1;
      if (typeof ax === "string") return ax.localeCompare(ay) * mul;
      return (ax - ay) * mul;
    });
  }
  function paintHeads() {
    const cur = ps();
    COLS.forEach(([key], i) => {
      const th = headRow.children[i + 1];
      const on = cur.key === key;
      th.setAttribute("aria-sort", on ? (cur.dir === "asc" ? "ascending" : "descending") : "none");
      th.firstChild.querySelector(".sort-arrow").textContent = on ? (cur.dir === "asc" ? "▲" : "▼") : "↕";
      th.classList.toggle("sorted", on);
    });
  }
  function fillBody() {
    body.innerHTML = "";
    sortedRows().forEach(leg => {
      const tr = document.createElement("tr");
      if (sel.ids.indexOf(leg.id) >= 0) tr.classList.add("picked");
      if (leg.side === "under") tr.classList.add("under");
      const bet = betText(leg);
      const tags = [];
      if (leg.side === "under") tags.push("<span class='under-tag'>UNDER</span>");
      if (leg.smallStake) tags.push("<span class='stake-tag'>small stake</span>");
      if (leg.alt && leg.price == null) tags.push("<span class='alt-tag'>alt</span>");
      tr.innerHTML = "<td class='check'>" + (sel.ids.indexOf(leg.id) >= 0 ? "✓" : "") + "</td>"
        + "<td>" + leg.name + "</td>"
        + "<td>" + bet + " " + tags.join(" ") + "</td>"
        + "<td>" + (leg.price != null ? (leg.book ? leg.book + " " : "") + priceText(leg.price) : "—") + "</td>"
        + "<td>" + pct(leg.hit) + "</td>"
        + "<td>" + pct(leg.modelHit) + "</td>"
        + "<td>" + priceText(leg.fair) + "</td>"
        + "<td class='" + (leg.ev != null && leg.ev > 0 ? "up" : (leg.ev != null && leg.ev < 0 ? "down" : "")) + "'>" + evText(leg.ev) + "</td>";
      tr.onclick = () => toggleParlayLeg(game, leg.id);
      body.append(tr);
    });
  }
  COLS.forEach(([key, label]) => {
    const th = document.createElement("th");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "sort-btn";
    btn.setAttribute("aria-label", "Sort by " + label);
    btn.innerHTML = "<span>" + label + "</span> <span class='sort-arrow' aria-hidden='true'>↕</span>";
    btn.onclick = (event) => {
      event.stopPropagation();
      const cur = ps();
      // First tap: high to low (A to Z for names). Second tap flips it.
      const dir = cur.key === key ? (cur.dir === "desc" ? "asc" : "desc") : (key === "name" || key === "bet" ? "asc" : "desc");
      state.parlaySort = { key, dir };
      paintHeads();
      fillBody();
    };
    th.append(btn);
    headRow.append(th);
  });
  head.append(headRow);
  table.append(head);
  paintHeads();
  fillBody();
  table.append(body);
  wrap.append(table);
  card.append(wrap);
  const foot = document.createElement("p");
  foot.className = "hint";
  foot.textContent = "Est. parlay prices are the multiplied DK/FD prices, not a booked SGP. " + board.n.toLocaleString() + " draws.";
  card.append(foot);
  return card;
}

function runSim(game, n) {
  const spec = attachEngineWeather(applyOuts(JSON.parse(JSON.stringify(game.engine))), game);
  const modelSplit = ensureInspect(game);
  const sc = ensureScenario(game);
  const payload = scenarioPayload(game, sc, modelSplit);
  const markets = collectGameMarkets(game);
  const started = performance.now();
  const key = game.id + "|" + n + "|" + outsKey() + "|p" + markets.length;
  if (!state.simModel || state.simModel._key !== key) {
    const baseSpec = JSON.parse(JSON.stringify(spec));
    baseSpec.parlayMarkets = markets;
    const base = KongSim.simulateMatchup(baseSpec, n, 20261108);
    base._key = key;
    state.simModel = base;
  }
  let result;
  if (payload) {
    spec.scenario = payload;
    spec.parlayMarkets = markets;
    result = KongSim.simulateMatchup(spec, n, 20261108);
    if (result.parlay && state.simModel && state.simModel.parlay) {
      KongSim.attachModelHits(result.parlay, state.simModel.parlay);
    }
    state.scenarioActive = true;
  } else {
    result = state.simModel;
    if (result.parlay) {
      (result.parlay.legs || []).forEach(leg => { if (leg.modelHit == null) leg.modelHit = leg.hit; });
    }
    state.scenarioActive = false;
  }
  result.ms = Math.round(performance.now() - started);
  result.gameId = game.id;
  state.sim = result;
  state.live = {};
  ["away", "home"].forEach(key => {
    result[key].players.forEach(player => { state.live[player.name] = player; });
  });
  render();
}

function renderBox(app, game, key) {
  const side = state.sim[key];
  const title = document.createElement("h2");
  title.className = "who";
  title.append(logoEl(game.engine[key].team, "lg"), document.createTextNode(game.engine[key].team));
  app.append(title);
  const starter = (game.engine[key].players || []).find(player => player.pos === "QB" && player.status !== "out");
  if (starter && starter.untargeted_rate != null) {
    const note = document.createElement("p");
    note.className = "meta";
    const pct = (Math.round(starter.untargeted_rate * 1000) / 10).toFixed(1);
    note.textContent = starter.untargeted_sample >= 80
      ? "Untargeted attempts " + pct + "% of " + starter.name + "'s 2026 dropbacks. Team targets = attempts × " + (100 - Number(pct)).toFixed(1) + "%."
      : "Untargeted attempts " + pct + "% (league average; small 2026 sample).";
    app.append(note);
  }
  const passing = side.players.filter(player => player.pos === "QB" && player.att >= 1);
  const rushing = side.players.filter(player => player.carries >= 0.5);
  const receiving = side.players.filter(player => player.pos !== "QB" && player.targets >= 0.5);
  app.append(statTable("Passing", passing, [
    ["name", "Player"], ["att", "Att"], ["comp", "Cmp"], ["compPct", "Comp%"], ["passYds", "Pass Yds"], ["passTd", "Pass TDs"], ["int", "INTs"], ["why", "Vs / In-Out / Succ"],
  ], game));
  app.append(statTable("Rushing", rushing, [
    ["name", "Player"], ["carries", "Carries"], ["rushYds", "Rush Yds"], ["ypc", "Yds/Carry"], ["rushTd", "Rush TDs"], ["why", "Vs / Succ"],
  ], game));
  app.append(statTable("Receiving", receiving, [
    ["name", "Player"], ["targets", "Targets"], ["rec", "Rec"], ["recYds", "Rec Yds"], ["catchPct", "Catch %"], ["ypr", "Yds/Rec"], ["recTd", "Rec TDs"], ["why", "Routes / Open / Succ"],
  ], game));
  app.append(statTable("Touchdowns", side.players.filter(player => player.pos !== "QB" || player.carries >= 0.5), [
    ["name", "Player"], ["anytime", "Anytime TD %"], ["scoreTd", "Avg rush+rec TDs"],
  ], game));
}

function statTable(caption, players, columns, game) {
  const table = document.createElement("table");
  table.className = "box";
  const cap = document.createElement("caption");
  cap.textContent = caption;
  table.append(cap);
  const head = document.createElement("tr");
  columns.forEach(col => {
    const cell = document.createElement("th");
    cell.textContent = col[1];
    cell.onclick = () => {
      state.sort = { key: col[0], dir: state.sort.key === col[0] ? -state.sort.dir : 1 };
      render();
    };
    head.append(cell);
  });
  table.append(head);
  const rows = players.slice().sort((a, b) => (num(a, state.sort.key) - num(b, state.sort.key)) * state.sort.dir);
  rows.forEach(player => {
    const tr = document.createElement("tr");
    columns.forEach(col => {
      const td = document.createElement("td");
      if (col[0] === "name") {
        const cell = document.createElement("div");
        cell.className = "player-cell";
        cell.append(avatarEl({ name: player.name, team: teamFor(game, player.name), espn_id: player.espn_id }, "sm"));
        cell.append(playerLink(player, teamFor(game, player.name)));
        td.append(cell);
      } else if (col[0] === "anytime") {
        const rate = player.anytime || 0;
        const pill = document.createElement("span");
        pill.className = "tdpill " + (rate >= 0.5 ? "hot" : rate >= 0.3 ? "mid" : "cool");
        pill.textContent = Math.round(rate * 1000) / 10 + "%";
        td.append(pill);
      } else td.textContent = cellText(player, col[0], caption);
      tr.append(td);
    });
    tr.onclick = () => openSimPlayer(player, caption);
    tr.style.cursor = "pointer";
    table.append(tr);
  });
  const wrap = document.createElement("div");
  wrap.className = "table-scroll";
  wrap.append(table);
  return wrap;
}

function teamFor(game, name) {
  for (const key of ["away", "home"]) {
    const side = game.engine && game.engine[key];
    if (side && (side.players || []).some(player => player.name === name)) return side.team;
  }
  return "";
}

function num(player, key) {
  if (key === "name") return player.name;
  if (key === "compAtt") return player.att;
  if (key === "compPct") return player.att ? player.comp / player.att : 0;
  if (key === "ypc") return player.carries ? player.rushYds / player.carries : 0;
  if (key === "ypr") return player.rec ? player.recYds / player.rec : 0;
  if (key === "catchPct") return catchPct(player.targets, player.rec) || 0;
  if (key === "scoreTd") return player.rushTd + player.recTd;
  if (key === "why") return player.targets || player.carries || 0;
  return player[key] || 0;
}

function cellText(player, key, caption) {
  const splits = player.splits || {};
  if (key === "name") return player.name + (caption === "Receiving" && player.role ? " · " + player.role : "");
  if (key === "compAtt") return player.comp.toFixed(1) + " / " + player.att.toFixed(1);
  if (key === "att") return player.att != null ? Number(player.att).toFixed(1) : "—";
  if (key === "comp") return player.comp != null ? Number(player.comp).toFixed(1) : "—";
  if (key === "compPct") return player.att ? Math.round(1000 * player.comp / player.att) / 10 + "%" : "—";
  if (key === "ypc") return player.carries ? (player.rushYds / player.carries).toFixed(2) : "—";
  if (key === "ypr") return player.rec ? (player.recYds / player.rec).toFixed(2) : "—";
  if (key === "catchPct") { const pct = catchPct(player.targets, player.rec); return pct == null ? "—" : pct.toFixed(1) + "%"; }
  if (key === "anytime") return Math.round(player.anytime * 1000) / 10 + "%";
  if (key === "scoreTd") return (player.rushTd + player.recTd).toFixed(2);
  if (key === "why") return whyText(splits, caption, player);
  if (typeof player[key] === "number") return player[key].toFixed(1);
  return "—";
}

function whyText(splits, caption, player) {
  const bits = [];
  const receiving = caption === "Receiving";
  const rushing = caption === "Rushing";
  const pack = receiving ? (splits.receiving || {}) : rushing ? (splits.rushing || {}) : {};
  const env = receiving || rushing ? (pack.env || {}) : (splits.env || {});
  const versus = receiving || rushing ? (pack.vs_opp || {}) : (splits.vs_opp || {});
  const routes = receiving ? ((pack.routes) || splits.routes) : null;
  const open = receiving ? ((pack.open) || splits.open) : null;
  const person = player || {};
  if (receiving && person.role) bits.push(person.role);
  if (receiving && person.slot_rate != null) bits.push(Math.round(person.slot_rate * 100) + "% slot");
  if (receiving && person.adot != null) bits.push(person.adot + " aDOT");
  if (routes && routes.routes_per_game != null) bits.push(routes.routes_per_game + " rte");
  if (open && open.open_pct != null) bits.push(Math.round(open.open_pct * 100) + "% open");
  if (open && open.sep != null) bits.push(open.sep + " sep");
  if (!receiving && !rushing && splits.success && splits.success.matchup != null) bits.push(Math.round(splits.success.matchup * 1000) / 10 + "% succ");
  if (env && (env.in_yds != null || env.out_yds != null)) {
    const inn = env.in_yds == null ? "n/a" : Math.round(env.in_yds) + "y";
    const outY = env.out_yds == null ? "n/a" : Math.round(env.out_yds) + "y";
    const place = weatherCompact(env.sunday || (splits.env && splits.env.sunday) || "");
    bits.push("In " + inn + " / Out " + outY + (place ? " · " + place : ""));
  }
  if (splits.last_vs) bits.push(splits.last_vs);
  else if (versus && versus.games) bits.push(versus.line);
  return bits.join(" · ");
}

function openSimPlayer(player, caption) {
  const stat = caption === "Passing" ? "pass_yds" : caption === "Rushing" ? "rush_yds" : caption === "Touchdowns" ? "anytime_td" : "rec_yds";
  const block = player.q && player.q[stat] ? { q: player.q[stat], mean: player[stat === "pass_yds" ? "passYds" : stat === "rush_yds" ? "rushYds" : stat === "anytime_td" ? "anytime" : "recYds"], line: null, over: null, under: null } : null;
  const board = state.data.players.find(item => item.name === player.name) || { name: player.name, pos: player.pos, team: "", opp: "", stats: {}, splits: player.splits, game: state.gameId };
  if (block) {
    board.stats = Object.assign({}, board.stats);
    board.stats[stat] = block;
  }
  board.splits = player.splits || board.splits;
  if (!board.espn_id && player.espn_id) board.espn_id = player.espn_id;
  if (stat) {
    state.player = player.name;
    state.stat = stat;
    state.line = block ? block.mean : state.line;
    state.override = board;
  }
  openPlayerDossier(player, board.team);
}

function rosterPill() {
  const moves = (state.data.roster_moves || []).filter(row => row.from !== row.to);
  const wrap = document.createElement("details");
  wrap.className = "moves";
  const summary = document.createElement("summary");
  summary.textContent = "Roster & Injury Sync: 32 teams verified · Tap to view moves";
  wrap.append(summary);
  const body = document.createElement("p");
  body.className = "meta";
  body.textContent = moves.length ? moves.map(row => row.player + " " + (row.from || "—") + " → " + (row.to || "off")).join("; ") : "No team changes on the latest roster pull.";
  wrap.append(body);
  return wrap;
}

function applyScoreboard(payload) {
  const games = state.data && state.data.games || [];
  (payload.events || []).forEach(event => {
    const comp = (event.competitions || [])[0] || {};
    const teams = {};
    (comp.competitors || []).forEach(side => {
      const abbr = ((side.team || {}).abbreviation || "").toUpperCase().replace("WSH", "WSH").replace("WAS", "WSH");
      teams[side.homeAway] = abbr === "WAS" ? "WSH" : abbr;
    });
    if (!teams.away || !teams.home) return;
    const game = games.find(item => item.id === teams.away + "@" + teams.home || item.away === teams.away && item.home === teams.home);
    if (!game) return;
    const odds = (comp.odds || [])[0] || {};
    if (odds.details) game.spread_label = String(odds.details);
    if (odds.overUnder != null) {
      game.total = Number(odds.overUnder);
      if (game.engine) game.engine.total = game.total;
    }
    const homeOdds = odds.homeTeamOdds || {};
    if (odds.spread != null && homeOdds.favorite != null) {
      const number = Math.abs(Number(odds.spread));
      const homeSpread = homeOdds.favorite === true ? -number : number;
      game.home_spread = homeSpread;
      game.spread = homeSpread;
      if (game.engine) game.engine.homeSpread = homeSpread;
    }
    const type = ((comp.status || event.status || {}).type) || {};
    if (type.completed === true || type.state === "post") {
      game.completed = true;
      (state.data.players || []).forEach(player => {
        if (player.game !== game.id) return;
        Object.keys(player.stats || {}).forEach(stat => {
          player.stats[stat].board = false;
          player.stats[stat].board_side = null;
        });
      });
    }
  });
}

async function refreshLive() {
  await load(true);
  const clock = new Date().toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "America/Chicago" });
  const scoreboard = await fetch("https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates=2026&seasontype=2&week=9", { cache: "no-store" });
  const injuries = await fetch("https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries", { cache: "no-store" });
  if (!scoreboard.ok || !injuries.ok) {
    state.sync = "ESPN scoreboard or injuries unavailable";
    render();
    return;
  }
  applyScoreboard(await scoreboard.json());
  const payload = await injuries.json();
  const hard = /out|injured reserve|doubtful|suspended|inactive/i;
  (payload.injuries || []).forEach(team => {
    (team.injuries || []).forEach(item => {
      const name = item.athlete && item.athlete.displayName;
      if (name && hard.test(item.status || "")) state.outs[name] = true;
    });
  });
  state.sync = "Synced live ESPN lines & injuries · " + clock + " CT";
  render();
}

document.getElementById("refresh").onclick = () => refreshLive().catch(err => { document.getElementById("stamp").textContent = String(err); });
(function installButton() {
  const button = document.getElementById("install");
  const modal = document.getElementById("install-modal");
  if (!button || !modal) return;
  const standalone = window.navigator.standalone === true || window.matchMedia("(display-mode: standalone)").matches;
  if (standalone) { button.hidden = true; return; }
  let promptEvent = null;
  window.addEventListener("beforeinstallprompt", (event) => { event.preventDefault(); promptEvent = event; });
  const installNow = document.getElementById("install-now");
  button.onclick = () => {
    modal.hidden = false;
    if (installNow) installNow.hidden = !promptEvent;
  };
  if (installNow) installNow.onclick = () => {
    if (!promptEvent) return;
    const pending = promptEvent;
    promptEvent = null;
    installNow.hidden = true;
    pending.prompt();
  };
  document.getElementById("install-close").onclick = () => { modal.hidden = true; };
  modal.onclick = (event) => { if (event.target === modal) modal.hidden = true; };
})();
document.querySelectorAll("nav button").forEach(btn => btn.onclick = () => { if (btn.dataset.tab === "notes" && state.tab === "notes") { NOTES_NAV.team = ""; NOTES_NAV.player = ""; NOTES_NAV.q = ""; NOTES_NAV.back = null; NOTES_EDIT = null; } navTo(btn.dataset.tab); });
updatePendingBadge();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("./sw.js", { scope: "./" });
fetch("data/learning.json", { cache: "no-store" }).then(res => res.ok ? res.json() : null).then(data => { if (data && data.w) { state.learning = data; if (state.data) render(); } }).catch(() => {});
load(false).then(render).catch(err => { document.getElementById("stamp").textContent = String(err); });

// ---- Season stats (ESPN free athlete endpoint, cached per player for the session) ----
const STATS_CATS = { QB: ["passing", "rushing", "scoring"], RB: ["rushing", "receiving", "scoring"], WR: ["receiving", "rushing", "scoring"], TE: ["receiving", "rushing", "scoring"], K: ["kicking", "scoring"] };

function statsButton(player) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "stats-btn";
  btn.textContent = "📊 Stats & game log";
  btn.setAttribute("aria-label", "Open " + player.name + " season stats");
  btn.onclick = (event) => {
    event.stopPropagation();
    const board = state.data && state.data.players.find(item => item.name === player.name);
    pushNav();
    state.statsYearBy = state.statsYearBy || {};
    state.statsYear = state.statsYearBy[player.espn_id || (board && board.espn_id) || ""] || null;
    state.statsFor = { name: player.name, team: player.team || (board && board.team) || "", pos: player.pos || (board && board.pos) || "", espn_id: player.espn_id || (board && board.espn_id) || null };
    state.tab = "stats";
    render();
    window.scrollTo(0, 0);
  };
  return btn;
}

// ---------- Game log (one row per game, any season) ----------
const GAMELOG_COLS = {
  QB: [["C/ATT", ["completions", "passingAttempts"], "/"], ["PASS YDS", ["passingYards"]], ["TD", ["passingTouchdowns"]], ["INT", ["interceptions", "passingInterceptions"]], ["SACK", ["sacks"]], ["CAR", ["rushingAttempts"]], ["RUSH YDS", ["rushingYards"]]],
  RB: [["CAR", ["rushingAttempts"]], ["RUSH YDS", ["rushingYards"]], ["RUSH TD", ["rushingTouchdowns"]], ["TGT", ["receivingTargets"]], ["REC", ["receptions"]], ["REC YDS", ["receivingYards"]]],
  WR: [["TGT", ["receivingTargets"]], ["REC", ["receptions"]], ["REC YDS", ["receivingYards"]], ["TD", ["receivingTouchdowns"]], ["LNG", ["longReception"]]],
  K: [["FG", ["fieldGoalsMade-fieldGoalAttempts"]], ["LNG", ["longFieldGoalMade"]], ["XP", ["extraPointsMade-extraPointAttempts"]], ["PTS", ["totalKickingPoints"]]],
};
GAMELOG_COLS.FB = GAMELOG_COLS.RB;
GAMELOG_COLS.TE = GAMELOG_COLS.WR;
GAMELOG_COLS.PK = GAMELOG_COLS.K;

function loadGameLog(id, year) {
  state.gameLogCache = state.gameLogCache || {};
  const key = id + "|" + (year || "");
  if (state.gameLogCache[key]) return;
  state.gameLogCache[key] = { loading: true };
  const url = "https://site.web.api.espn.com/apis/common/v3/sports/football/nfl/athletes/" + encodeURIComponent(id) + "/gamelog" + (year ? "?season=" + encodeURIComponent(year) : "");
  const ctrl = typeof AbortController === "function" ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), 12000) : null;
  fetch(url, ctrl ? { signal: ctrl.signal } : {})
    .then(res => { if (!res.ok) throw new Error("ESPN " + res.status); return res.json(); })
    .then(json => { state.gameLogCache[key] = { data: json }; })
    .catch(err => { state.gameLogCache[key] = { error: String(err && err.name === "AbortError" ? "ESPN timed out" : err) }; })
    .finally(() => { if (timer) clearTimeout(timer); if (state.tab === "stats") render(); });
}

function gameLogYears(json, fallback) {
  const filter = ((json && json.filters) || []).find(f => f.name === "season");
  const years = filter ? (filter.options || []).map(o => Number(o.value)).filter(Boolean) : [];
  return years.length ? years.sort((a, b) => b - a) : [fallback];
}

function renderGameLog(app, who, season) {
  const id = who.espn_id;
  const year = Number(state.statsYear) || season;
  // The current season's log also tells us every year he's played (the chip row).
  loadGameLog(id, season);
  if (year !== season) loadGameLog(id, year);
  const base = state.gameLogCache[id + "|" + season] || {};
  const entry = state.gameLogCache[id + "|" + year] || {};
  const card = document.createElement("article");
  card.className = "slip gamelog-card";
  const title = document.createElement("strong");
  title.textContent = "Game log";
  card.append(title);
  const chips = document.createElement("div");
  chips.className = "year-chips";
  gameLogYears(base.data || entry.data, season).forEach(y => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "year-chip" + (y === year ? " on" : "");
    chip.textContent = y;
    chip.setAttribute("aria-pressed", y === year ? "true" : "false");
    chip.onclick = () => {
      state.statsYear = y === season ? null : y;
      state.statsYearBy = state.statsYearBy || {};
      state.statsYearBy[id] = state.statsYear;
      render();
    };
    chips.append(chip);
  });
  card.append(chips);
  app.append(card);
  if (entry.loading || (!entry.data && !entry.error)) {
    const wait = document.createElement("p");
    wait.className = "meta";
    wait.textContent = "Loading the " + year + " game log from ESPN…";
    card.append(wait);
    return;
  }
  if (entry.error) {
    const err = document.createElement("p");
    err.className = "caution";
    err.textContent = "ESPN game log didn't load (" + entry.error + "). Tap Stats again to retry.";
    card.append(err);
    delete state.gameLogCache[id + "|" + year];
    return;
  }
  const json = entry.data;
  const names = json.names || [];
  const events = json.events || {};
  const cols = GAMELOG_COLS[who.pos] || GAMELOG_COLS.RB;
  const types = (json.seasonTypes || []).filter(t => /Regular|Postseason/.test(t.displayName || "")).sort((a, b) => (/Post/.test(b.displayName) ? 1 : 0) - (/Post/.test(a.displayName) ? 1 : 0));
  const value = (stats, keys, join) => {
    const vals = keys.map(k => { const i = names.indexOf(k); return i < 0 ? null : stats[i]; });
    if (vals.some(v => v == null)) return "—";
    return vals.join(join || "");
  };
  let shown = 0;
  types.forEach(type => {
    const post = /Post/.test(type.displayName || "");
    const rows = [];
    (type.categories || []).forEach(cat => (cat.events || []).forEach(ev => { if (events[ev.eventId]) rows.push({ ev: events[ev.eventId], stats: ev.stats || [] }); }));
    if (!rows.length) return;
    rows.sort((a, b) => String(b.ev.gameDate).localeCompare(String(a.ev.gameDate)));
    if (!post) {
      // Weeks with no game in the log: a bye, or he didn't play.
      const weeks = new Set(rows.map(r => Number(r.ev.week)));
      const hi = Math.max(...weeks);
      for (let w = hi - 1; w >= 1; w--) if (!weeks.has(w)) rows.push({ gap: w });
      rows.sort((a, b) => Number(b.gap || b.ev.week) - Number(a.gap || a.ev.week));
    }
    const table = document.createElement("table");
    table.className = "box season gamelog";
    const cap = document.createElement("caption");
    cap.textContent = type.displayName || (year + (post ? " Postseason" : " Regular Season"));
    table.append(cap);
    const head = document.createElement("tr");
    ["WK", "OPP", "RESULT"].concat(cols.map(c => c[0])).forEach(label => { const th = document.createElement("th"); th.textContent = label; head.append(th); });
    const thead = document.createElement("thead");
    thead.append(head);
    table.append(thead);
    const body = document.createElement("tbody");
    rows.forEach(r => {
      const tr = document.createElement("tr");
      if (r.gap) {
        tr.className = "bye";
        [String(r.gap), "Bye / did not play", ""].concat(cols.map(() => "")).forEach(v => { const td = document.createElement("td"); td.textContent = v; tr.append(td); });
      } else {
        const ev = r.ev;
        const opp = (ev.atVs === "@" ? "@ " : "vs ") + ((ev.opponent && ev.opponent.abbreviation) || "?");
        const result = (ev.gameResult || "") + " " + (ev.score || "");
        [String(ev.week != null ? (post ? "P" + ev.week : ev.week) : "—"), opp, result.trim()].concat(cols.map(c => value(r.stats, c[1], c[2]))).forEach(v => { const td = document.createElement("td"); td.textContent = v; tr.append(td); });
        if (ev.gameResult === "W") tr.children[2].className = "win";
        if (ev.gameResult === "L") tr.children[2].className = "loss";
      }
      body.append(tr);
    });
    table.append(body);
    const wrap = document.createElement("div");
    wrap.className = "table-scroll gamelog-scroll";
    wrap.append(table);
    card.append(wrap);
    shown += 1;
  });
  if (!shown) {
    const none = document.createElement("p");
    none.className = "meta";
    none.textContent = "ESPN has no " + year + " games logged for " + who.name + ".";
    card.append(none);
  }
}

function loadSeasonStats(id) {
  state.statsCache = state.statsCache || {};
  if (state.statsCache[id]) return;
  state.statsCache[id] = { loading: true };
  const url = "https://site.web.api.espn.com/apis/common/v3/sports/football/nfl/athletes/" + encodeURIComponent(id) + "/stats";
  const ctrl = typeof AbortController === "function" ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), 12000) : null;
  fetch(url, ctrl ? { signal: ctrl.signal } : {})
    .then(res => { if (!res.ok) throw new Error("ESPN " + res.status); return res.json(); })
    .then(json => { state.statsCache[id] = { data: json }; })
    .catch(err => { state.statsCache[id] = { error: String(err && err.name === "AbortError" ? "ESPN timed out" : err) }; })
    .finally(() => { if (timer) clearTimeout(timer); if (state.tab === "stats") render(); });
}


const STAT_GUIDE = {
  press_rate: { title: "Pressure rate", body: "Pressures divided by the team's dropbacks faced, not per pass-rush snap (that snap count is not in the 2026 file). Higher is better for a rusher. A rate a few points above the league tilts sack rate and the quarterback's pressured splits a little, capped around a couple of points of completion and 0.3 Y/A." },
  hurry: { title: "Hurries (Hrry)", body: "PFR hurries: the rusher forced a throw without recording a hit or sack. They count toward pressures. More hurries means more disrupted throws, but sacks still move the sim more than hurries do." },
  qbkd: { title: "QB knockdowns (QBKD)", body: "PFR hits on the quarterback. They count in splash plays with sacks. A rusher who hits the QB a lot grades as a stronger pass-rush threat in the unit-edge matchup." },
  press_to_sack: { title: "Press-to-sack", body: "Sacks divided by pressures. A high rate means pressures finish. The sim uses this as a secondary pass-rush signal, shrunk when the sample is small." },
  blitz: { title: "Blitz rate", body: "How often this linebacker (or the defense) sends an extra rusher. Extra blitz versus the league nudges the quarterback's blitz splits: completion, Y/A, sacks and INTs, capped at about 2.5 completion points." },
  cov_ypt: { title: "Yards/target allowed", body: "Yards the defender allows per target in coverage. Lower is better. Strong coverage (low YPT / rating) can cut opposing WR/TE yards per target by up to about 12% in the unit-edge cap." },
  cov_rating: { title: "Passer rating allowed", body: "The rating QBs put up when targeting this defender. Lower is better for the defense. Combined with yards/target in the coverage grade." },
  cov_cmp: { title: "Completion % allowed", body: "Catch rate allowed when this defender is targeted. Lower is better. It is shown on the page; the sim leans more on yards/target and rating." },
  cpoe: { title: "CPOE", body: "Completion percentage over expected, from the play-by-play model. Positive means the quarterback completes more than the throw difficulty predicts. A strong CPOE can lift pass yards and completion a few percent, shrunk if the sample is thin." },
  qboe: { title: "QBOE / EPA", body: "Quarterback efficiency over the baseline (EPA per dropback, and CPOE). Positive is good. It modestly lifts that QB's pass efficiency in the sim, capped with the other unit grades." },
  success: { title: "Success rate", body: "The share of plays that stay on schedule (typically 40/60/100% of needed yards by down). Higher is better. A player's success rate vs the opponent or his own baseline slightly tilts yards in that matchup." },
  ttt: { title: "Time to throw", body: "NFL Next Gen Stats average time to throw, in seconds. A quick release (well under the league average, around 2.7s) damps how much the pass rush affects this QB — down to about 70% of the usual pressure effect. A long-holding QB can see up to a 15% bump." },
  yprr: { title: "YPRR", body: "Yards per route run. It is an efficiency stat, not a volume stat. High YPRR supports a stronger yards-per-target assumption when the route volume is already set." },
  tgt_share: { title: "Target share", body: "The share of his team's targets this player sees. The usage slider moves this, and teammates rebalance. Last-3-week target share versus the season also modestly tilts usage (about ±15%) when the role is changing." },
  route_pct: { title: "Route %", body: "How often he runs a route on dropbacks. High route participation with a strong TPRR (targets per route) is the main volume input for WR/TE targets." },
  rz: { title: "Red-zone share", body: "Share of his team's targets or carries inside the 20, and inside the 5 (goal line). If that share is higher than his regular usage, anytime TD odds go up modestly (capped around +35%). This is the biggest TD-specific input besides volume." },
  unit_edge: { title: "Unit edge", body: "The matchup grade from rushers vs this tackle, coverage vs this offense, and skill efficiency. Each unit is capped near ±12%. It moves sacks, completion, Y/A, and WR/TE yards, not who gets the touches." },
  clv: { title: "CLV (closing line value)", body: "Whether Kong's pick beat the closing number. For an over, if the line rises after you bet it, you got a better number than the close (positive CLV). We store the first DK/FD line we see each week as the open, the latest as current, and freeze the close at kickoff." },
  line_move: { title: "Line movement", body: "Current DK or FD number minus the first line we logged this week. A rising yardage line (↑) means the market is going over; a falling line (↓) is going under. This is our own sync history, not a paid steam feed." },
  snap: { title: "Snap %", body: "Offensive snap share. The last-3-week snap rate versus the season shows whether a role is growing or shrinking. A clear jump tilts usage up a little in the sim." },
  trend: { title: "Last 3 weeks", body: "Snap, target, and carry share over the last three games versus the season. An up arrow means the recent role is clearly bigger. We blend about a third of that gap into this week's usage, capped." },
  ol_press: { title: "OL pressures allowed", body: "Free sources do not publish pressures allowed by each LT/LG/C/RG/RT for 2026. The sim uses the team's pressures allowed per dropback, split across the active starting line. A weak individual tackle does not get his own number." },
  ngs_aggr: { title: "Aggressiveness %", body: "Next Gen Stats share of attempts thrown into a tight window (defender within a yard of the receiver). Higher means more contested shots. A rate well above the league slightly raises INT rate in the sim (about ±10%, capped). It does not change attempt volume." },
  ngs_cpoe: { title: "CPOE (NGS)", body: "Next Gen Stats completion percentage over expected, in points. Positive means the quarterback completed more than the throw difficulty predicted. The official NGS number is shown here. The unit-edge grade already uses play-by-play CPOE, so this is not stacked on top of that in the sim." },
  ngs_air: { title: "Intended air yards", body: "Average air yards on intended throws, from Next Gen Stats. A deeper-than-league average slightly lifts yards per attempt (capped around ±8%). A short-game QB tilts the other way. Volume of attempts does not change." },
  ngs_sep: { title: "Average separation", body: "Yards of space between the receiver and the nearest defender at the catch, from Next Gen Stats. More separation is better. This already feeds the 'open' factor in the sim (with FTN when available), which slightly lifts catch rate and receiving yards. The last-3-week arrow shows whether he is getting more space lately." },
  ngs_cushion: { title: "Average cushion", body: "Yards of space the defender gives at the snap, from Next Gen Stats. A bigger cushion often means more room to work off the line. It is shown for context and last-3-week trend; the sim already uses separation and the open rate, so cushion is not stacked as a second yards boost." },
  ngs_yac: { title: "YAC over expected", body: "Yards after the catch versus what Next Gen Stats expected for that play. Positive is better. A receiver clearly above the league gets a small yards-per-reception bump in the sim (capped around ±10%). It does not change target volume." },
  ngs_catch: { title: "Catch %", body: "Catches divided by targets, from Next Gen Stats. Official catch % over expected is not in the nflverse NGS receiving file (there is no expected catch % column), so this is raw catch rate, not an over-expected number. It is shown on the page and in last-3-week trends; the sim still uses the existing catch and open model." },
  ngs_ryoe: { title: "Rush yards over expected", body: "Rushing yards per attempt versus Next Gen Stats expectation. Positive is better. A back clearly above the league gets a small yards-per-carry bump in the sim (capped around ±10%). It does not change carry volume." },
  ngs_eff: { title: "Rushing efficiency", body: "Next Gen Stats path efficiency: distance traveled divided by yards gained. Lower is better (a more direct path). It is shown on the page and as a last-3-week arrow (up means a more efficient path). The sim uses rush yards over expected for the yards tilt, so this is not stacked." },
  ngs_box8: { title: "% of attempts vs 8+ box", body: "Share of rushes against eight or more defenders in the box, from Next Gen Stats. A high rate means tougher looks, often near the goal line. It is shown as context and a last-3-week trend. The sim already uses rush yards over expected, which accounts for those looks, so this is not applied twice." },
  pbwr: { title: "Pass block win rate", body: "ESPN pass block win rate, republished by nfllines.com: the share of pass-block snaps the lineman (or the team) wins. Higher is better. Individual rates exist only for the leaderboard (roughly the top 20 tackles and interior). Unlisted starters use the team rate and are marked estimated. A line clearly above the league trims opponent pressure modestly (about ±10%, capped). This is a win rate, not pressures allowed — those still come from the team." },
  rbwr: { title: "Run block win rate", body: "ESPN run block win rate, republished by nfllines.com. Higher is better. Individual rates are only on the run-block leaderboard; everyone else gets the team rate, marked estimated. A stronger line gives a small yards-per-carry bump in the sim (capped around ±8%)." },
  prwr: { title: "Pass rush win rate", body: "ESPN pass rush win rate for edge rushers and tackles, republished by nfllines.com when the defender is on the leaderboard. Higher is better for the defense. It is shown next to the rusher's pressure rate. The sim already uses pressure rate for the matchup; this is the official win-rate companion, not a second stacked pressure boost." },
  house_line: { title: "House algorithm", body: "nfllines.com's house formula spread, as a second opinion next to Vegas. Their live record is 52.8% ATS for 2023–26 and 50.6% for 2026. Break-even after the juice is 52.4%. The higher replayed number on their site does not count. A flag appears when both the house line and Kong's sim disagree with Vegas by 3 or more points in the same direction." },
  proe: { title: "Pass rate over expected (PROE)", body: "How often this offense throws compared with the down, distance and game situation nflverse expected (pass_oe). Positive means more passing than the situation calls for. The sim does not force a game-script change from PROE alone; use the pass/run slider if you want to lock a lean." },
  early_down_pass: { title: "Early-down pass %", body: "Share of first- and second-down scrimmage plays that are passes. A high rate is a pass-first staff even when they are not forced to throw." },
  fourth_agg: { title: "4th-down go rate", body: "Goes for it divided by goes plus punts plus field-goal attempts, on 4th down. Kneels, spikes, penalties, and no-plays are left out. The sample size is shown next to the rate. This is a raw go rate, not a 4th-down expected-points model." },
  pace: { title: "Pace (plays per game)", body: "Scrimmage plays per game in the window. Faster staffs create more volume for skill players; slower staffs shrink the play count." },
  no_huddle: { title: "No-huddle rate", body: "Share of scrimmage plays run without a huddle. A high rate can tire a defense and also cap substitution patterns." },
  motion: { title: "Motion rate", body: "Share of plays with pre-snap motion, from nflverse FTN charting when that column is on the file. If the file is missing the column, this row is blank." },
  play_action: { title: "Play-action rate", body: "Share of pass plays that use play-action, from the pbp or FTN flag when it is present. A high rate usually leans on a credible run threat." },
  shotgun: { title: "Shotgun rate", body: "Share of scrimmage plays snapped from shotgun. It is a formation tendency, not a good or bad grade." },
  rz_pass: { title: "Red-zone pass %", body: "Pass rate on scrimmage plays inside the opponent's 20. A pass-heavy red-zone staff tilts toward passing TDs over rushing TDs." },
  coach_blitz: { title: "Blitz rate (DC)", body: "Share of dropbacks with at least one extra rusher (FTN n_blitzers > 0). This season's DC rate feeds the in-app QB blitz split when the sample is on file, the same way the team blitz rate already did." },
  coach_man: { title: "Man vs zone (DC)", body: "Share of charted dropbacks tagged man coverage in nflverse participation. 2026 coverage labels are used in the sim only if that season's file loaded. If 2026 participation is missing, the tab will say so and the sim will not guess." },
  press_allow: { title: "Pressure / sacks allowed (OC)", body: "How often this offense's dropbacks are sacked, and pressured when participation charting is on file. It is a staff protection result, not a single lineman's grade." },
  epa_split: { title: "EPA and success vs run/pass", body: "Expected points added per play and success rate, split by run and pass, from nflverse play-by-play. For a DC this is yards and EPA allowed; for an OC or HC offense it is produced." }
};

function closeAllTips() {
  document.querySelectorAll(".stat-tip.open").forEach(el => el.classList.remove("open"));
  const layer = document.getElementById("stat-tip-layer");
  if (layer) {
    layer.hidden = true;
    layer.innerHTML = "";
  }
}

function tipLayer() {
  let layer = document.getElementById("stat-tip-layer");
  if (!layer) {
    layer = document.createElement("div");
    layer.id = "stat-tip-layer";
    layer.hidden = true;
    document.body.appendChild(layer);
  }
  return layer;
}

function placeTip(anchor, info) {
  const layer = tipLayer();
  layer.innerHTML = "";
  const pop = document.createElement("div");
  pop.className = "stat-tip-pop";
  pop.setAttribute("role", "dialog");
  pop.setAttribute("aria-label", info.title);
  const title = document.createElement("strong");
  title.textContent = info.title;
  const body = document.createElement("p");
  body.textContent = info.body;
  const close = document.createElement("button");
  close.type = "button";
  close.className = "stat-tip-close";
  close.setAttribute("aria-label", "Close");
  close.textContent = "×";
  close.onclick = (event) => { event.preventDefault(); event.stopPropagation(); closeAllTips(); };
  pop.append(close, title, body);
  layer.append(pop);
  layer.hidden = false;
  const r = anchor.getBoundingClientRect();
  const pw = Math.min(360, Math.max(260, window.innerWidth - 24));
  pop.style.width = pw + "px";
  const ph = pop.offsetHeight || 160;
  let top = r.bottom + 8;
  if (top + ph > window.innerHeight - 12) top = Math.max(12, r.top - ph - 8);
  let left = r.left;
  if (left + pw > window.innerWidth - 12) left = window.innerWidth - pw - 12;
  if (left < 12) left = 12;
  pop.style.top = top + "px";
  pop.style.left = left + "px";
}

function tipBtn(key) {
  const info = STAT_GUIDE[key];
  if (!info) return document.createTextNode("");
  const wrap = document.createElement("span");
  wrap.className = "stat-tip";
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "stat-tip-btn";
  btn.setAttribute("aria-label", "What is " + info.title + "?");
  btn.setAttribute("aria-expanded", "false");
  btn.textContent = "i";
  btn.onclick = (event) => {
    event.preventDefault();
    event.stopPropagation();
    const opening = !wrap.classList.contains("open");
    closeAllTips();
    if (!opening) {
      btn.setAttribute("aria-expanded", "false");
      return;
    }
    wrap.classList.add("open");
    btn.setAttribute("aria-expanded", "true");
    placeTip(btn, info);
  };
  wrap.append(btn);
  return wrap;
}

function markSection(el, id) {
  if (!el) return el;
  el.id = id;
  el.classList.add("jump-target");
  return el;
}

function sectionNav(items) {
  const present = (items || []).filter(item => item && item[0] && document.getElementById(item[0]));
  const nav = document.createElement("nav");
  nav.className = "jump-nav";
  nav.setAttribute("aria-label", "Jump to section");
  if (!present.length) {
    const topOnly = document.createElement("button");
    topOnly.type = "button";
    topOnly.textContent = "Top";
    topOnly.onclick = () => window.scrollTo({ top: 0, behavior: "smooth" });
    nav.append(topOnly);
    return nav;
  }
  present.forEach(([id, label]) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = label;
    btn.onclick = () => {
      const el = document.getElementById(id);
      if (el) el.scrollIntoView({ block: "start" });
    };
    nav.append(btn);
  });
  const top = document.createElement("button");
  top.type = "button";
  top.className = "jump-top";
  top.textContent = "Top";
  top.onclick = () => window.scrollTo({ top: 0, behavior: "smooth" });
  nav.append(top);
  return nav;
}

function insertJumpNav(app, items, afterEl) {
  const nav = sectionNav(items);
  if (afterEl && afterEl.parentNode === app) {
    if (afterEl.nextSibling) app.insertBefore(nav, afterEl.nextSibling);
    else app.append(nav);
  } else if (app.firstChild) app.insertBefore(nav, app.firstChild);
  else app.append(nav);
  return nav;
}

function controlRow(opts) {
  const row = document.createElement("div");
  row.className = "ctrl-row" + (opts.cls ? " " + opts.cls : "");
  const lab = document.createElement("div");
  lab.className = "ctrl-label";
  lab.textContent = opts.label || "";
  const slide = document.createElement("div");
  slide.className = "ctrl-slider";
  if (opts.input) slide.append(opts.input);
  const val = document.createElement("div");
  val.className = "ctrl-value";
  const hint = document.createElement("div");
  hint.className = "ctrl-hint";
  const paint = function (valueText, hintText) {
    val.textContent = valueText == null ? "" : String(valueText);
    if (hintText != null) hint.textContent = hintText;
  };
  paint(opts.valueText, opts.hintText || "");
  if (opts.extra) {
    const box = document.createElement("div");
    box.className = "ctrl-value-box";
    box.append(opts.extra, val);
    row.append(lab, slide, box, hint);
  } else {
    row.append(lab, slide, val, hint);
  }
  row.paint = paint;
  row.valueEl = val;
  row.hintEl = hint;
  row.labelEl = lab;
  return row;
}


function dossierSection(title, id) {
  const card = document.createElement("article");
  card.className = "slip dossier-sec";
  if (id) markSection(card, id);
  const h = document.createElement("h3");
  h.textContent = title;
  card.append(h);
  return card;
}

function dossierDl(card, pairs) {
  const dl = document.createElement("dl");
  dl.className = "dossier-dl";
  pairs.forEach((pair) => {
    const k = pair[0], v = pair[1];
    if (v == null || v === "" || v === "—") return;
    const dt = document.createElement("dt");
    dt.textContent = k;
    if (pair[2]) dt.append(" ", tipBtn(pair[2]));
    const dd = document.createElement("dd");
    dd.textContent = v;
    dl.append(dt, dd);
  });
  if (dl.childNodes.length) card.append(dl);
  return dl.childNodes.length;
}

function fmtN(v, digits) {
  if (v == null || v === "" || !Number.isFinite(+v)) return null;
  const n = +v;
  return (Math.abs(n) >= 10 ? n.toFixed(digits == null ? 1 : digits) : n.toFixed(digits == null ? 2 : digits));
}

function renderLocalGameLog(app, player) {
  const log = (player && player.game_log) || [];
  if (!log.length) return false;
  const card = dossierSection("Game log  ·  " + log.length + " games", "sec-gamelog");
  const wrap = document.createElement("div");
  wrap.className = "table-scroll";
  const table = document.createElement("table");
  table.className = "box season";
  const pos = player.pos || "";
  const cols = pos === "QB"
    ? [["Wk", "week"], ["Opp", "opp"], ["Att", "att"], ["Cmp", "cmp"], ["Pass yds", "yds"], ["TD", "td"], ["INT", "int"], ["Sacks", "sacks"]]
    : pos === "RB"
    ? [["Wk", "week"], ["Opp", "opp"], ["Car", "att"], ["Rush yds", "rush_yds"], ["Tgt", "tgt"], ["Rec", "rec"], ["Rec yds", "rec_yds"]]
    : [["Wk", "week"], ["Opp", "opp"], ["Tgt", "tgt"], ["Rec", "rec"], ["Yds", "yds"], ["TD", "td"]];
  const head = document.createElement("tr");
  cols.forEach(([label]) => { const th = document.createElement("th"); th.textContent = label; head.append(th); });
  table.append(head);
  const val = (row, key) => {
    if (key === "week") return row.week ?? "—";
    if (key === "opp") return (row.opp || row.team || "—");
    if (key === "att") return row.att ?? row.carries ?? "—";
    if (key === "cmp") return row.cmp ?? row.comp ?? row.completions ?? "—";
    if (key === "yds") return row.yds ?? row.pass_yds ?? row.rec_yds ?? "—";
    if (key === "td") return row.td ?? row.pass_td ?? row.rec_td ?? "—";
    if (key === "int") return row.int ?? row.ints ?? row.interceptions ?? row.passing_interceptions ?? "—";
    if (key === "sacks") return row.sacks ?? row.sacks_suffered ?? "—";
    if (key === "rush_yds") return row.rush_yds ?? row.yds ?? "—";
    if (key === "tgt") return row.tgt ?? row.targets ?? "—";
    if (key === "rec") return row.rec ?? row.receptions ?? "—";
    if (key === "rec_yds") return row.rec_yds ?? row.yds ?? "—";
    return row[key] ?? "—";
  };
  log.slice().sort((a, b) => (+a.week || 0) - (+b.week || 0)).forEach(row => {
    const tr = document.createElement("tr");
    cols.forEach(([, key]) => {
      const td = document.createElement("td");
      td.textContent = val(row, key);
      tr.append(td);
    });
    table.append(tr);
  });
  wrap.append(table);
  card.append(wrap);
  app.append(card);
  return true;
}

function renderStats(app) {
  const who = state.statsFor;
  if (!who) { app.textContent = "Pick a player first."; return; }
  const board = (state.data.players || []).find(item => item.name === who.name);
  const engine = enginePlayer(who.name, who.team);
  const player = engine || board || who;
  const team = who.team || (board && board.team) || (engine && engine.team) || "";
  const game = (state.data.games || []).find(g => g.id === (who.gameId || (board && board.game) || (engine && engine.gameId)))
    || (state.data.games || []).find(g => ["away", "home"].some(key => ((g.engine && g.engine[key] && g.engine[key].players) || []).some(p => p.name === who.name)));

  const bar = document.createElement("div");
  bar.className = "dossier-bar";
  const close = document.createElement("button");
  close.type = "button";
  close.className = "reset";
  close.textContent = "Close";
  close.onclick = () => { if (history.state && history.state.kong) history.back(); else goBack(); };
  bar.append(close);
  if (board) {
    const calc = document.createElement("button");
    calc.type = "button";
    calc.textContent = "Set a line";
    calc.onclick = () => {
      pushNav();
      state.player = who.name;
      state.tab = "calc";
      fillBook(board, state.stat || Object.keys(board.stats || {})[0]);
      render();
      window.scrollTo(0, 0);
    };
    bar.append(calc);
  }
  app.append(bar);
  const statsNavToken = (state._statsNavToken = (state._statsNavToken || 0) + 1);
  setTimeout(function () {
    if (state.tab !== "stats" || state._statsNavToken !== statsNavToken) return;
    if (app.querySelector(".jump-nav")) return;
    insertJumpNav(app, [
      ["sec-averages", "Averages"],
      ["sec-sim-lines", "Sim lines"],
      ["sec-splits", "Splits"],
      ["sec-pressure", "Pressure"],
      ["sec-rz", "Red zone"],
      ["sec-trends", "Trends"],
      ["sec-ngs", "NGS"],
      ["sec-blocking", "Blocking"],
      ["sec-notes", "Notes"],
      ["sec-gamelog", "Game log"],
    ], app.querySelector(".dossier-bar"));
  }, 0);

  const head = document.createElement("article");
  head.className = "calc-hero";
  paintTeam(head, team);
  const top = document.createElement("div");
  top.className = "who";
  top.append(avatarEl({ name: who.name, team, espn_id: who.espn_id || player.espn_id }, "lg"), logoEl(team, "lg"));
  const id = document.createElement("div");
  const title = document.createElement("div");
  title.className = "name";
  title.textContent = who.name;
  const meta = document.createElement("div");
  meta.className = "meta";
  const opp = (board && board.opp) || (game ? (game.away === team ? game.home : game.away) : "");
  meta.textContent = [who.pos || player.pos, team, opp ? "vs " + opp : "", game && game.kickoff_ct].filter(Boolean).join(" · ");
  id.append(title, meta);
  const status = (engine && engine.status) || (board && board.injury_status) || "";
  const note = (engine && engine.note) || (board && board.injury_note) || "";
  const practice = (engine && engine.practice) || (board && board.practice);
  if (status || practice) {
    const inj = document.createElement("div");
    inj.className = "sz-chips";
    if (status) {
      const chip = document.createElement("span");
      chip.className = "sz-chip" + (String(status).toLowerCase() === "out" || status === "IR" ? " low" : "");
      fillNote(chip, "Injury  " + status + (note ? " · " : ""), note, engine && engine.note_long);
      inj.append(chip);
    }
    if (practice && practice.status) {
      const chip = document.createElement("span");
      chip.className = "sz-chip";
      chip.textContent = "Practice  " + (typeof practiceText === "function" ? practiceText(practice) : practice.status);
      inj.append(chip);
    }
    id.append(inj);
  }
  top.append(id);
  head.append(top);
  app.append(head);

  const s = seasonAverages(player);
  const avg = dossierSection("Season averages vs this week's sim", "sec-averages");
  const intro = document.createElement("p");
  intro.className = "hint";
  intro.textContent = s.games ? (s.games + " games this season, weeks 1–" + ((state.data && state.data.week) ? state.data.week - 1 : 12) + ".") : "Season sample from the week file.";
  avg.append(intro);
  avg.append(seasonChips(player, primaryYards({ pos: who.pos || player.pos, passYds: board && board.stats && board.stats.pass_yds && board.stats.pass_yds.mean, recYds: board && board.stats && board.stats.rec_yds && board.stats.rec_yds.mean, rushYds: board && board.stats && board.stats.rush_yds && board.stats.rush_yds.mean, att: null, rec: board && board.stats && board.stats.receptions && board.stats.receptions.mean, targets: null, carries: board && board.stats && board.stats.rush_att && board.stats.rush_att.mean }), null));
  if ((player.pos === "WR" || player.pos === "TE" || player.pos === "RB") && (player.targets != null || player.rec != null)) {
    const line = document.createElement("p");
    line.className = "hint";
    line.style.fontWeight = "600";
    line.textContent = "This week's sim  " + targetsRecLine(player.targets, player.rec);
    avg.append(line);
  }
  const totals = [];
  if (player.pos === "QB") {
    if (s.att != null) totals.push(["Pass att", fmtN(s.att) + "  (" + fmtN(s.att_pg) + "/g)"]);
    if (s.comp != null) totals.push(["Completions", fmtN(s.comp) + "  (" + fmtN(s.comp_pg) + "/g)"]);
    if (s.pass_yds != null) totals.push(["Pass yds", fmtN(s.pass_yds) + "  (" + fmtN(s.pass_yds_pg) + "/g)" + (s.pass_yds_high ? "  ·  high " + fmtN(s.pass_yds_high) : "")]);
    if (s.carries != null) totals.push(["Carries", fmtN(s.carries) + "  (" + fmtN(s.carries_pg) + "/g)" + (s.car_share != null ? "  ·  " + s.car_share + "% share" : "")]);
    if (s.rush_yds != null) totals.push(["Rush yds", fmtN(s.rush_yds) + "  (" + fmtN(s.rush_yds_pg) + "/g)" + (s.rush_yds_high ? "  ·  high " + fmtN(s.rush_yds_high) : "")]);
  } else {
    if (s.carries != null && player.pos === "RB") totals.push(["Carries", fmtN(s.carries) + "  (" + fmtN(s.carries_pg) + "/g)" + (s.car_share != null ? "  ·  " + s.car_share + "% share" : "")]);
    if (s.rush_yds != null && player.pos === "RB") totals.push(["Rush yds", fmtN(s.rush_yds) + "  (" + fmtN(s.rush_yds_pg) + "/g)" + (s.rush_yds_high ? "  ·  high " + fmtN(s.rush_yds_high) : "")]);
    if (s.tgt != null) totals.push(["Targets", fmtN(s.tgt) + "  (" + fmtN(s.tgt_pg) + "/g)" + (s.tgt_share != null ? "  ·  " + s.tgt_share + "% share" : "")]);
    if (s.rec != null) totals.push(["Receptions", fmtN(s.rec) + "  (" + fmtN(s.rec_pg) + "/g)"]);
    if (s.rec_yds != null) totals.push(["Rec yds", fmtN(s.rec_yds) + "  (" + fmtN(s.rec_yds_pg) + "/g)" + (s.rec_yds_high ? "  ·  high " + fmtN(s.rec_yds_high) : "")]);
    if (s.tgt != null && s.rec != null && catchPct(s.tgt, s.rec) != null) totals.push(["Catch %", catchPct(s.tgt, s.rec).toFixed(1) + "%"]);
  }
  if (s.routes_pg != null) totals.push(["Routes/g", fmtN(s.routes_pg) + (s.route_pct != null ? "  ·  " + Math.round(+s.route_pct * 1000) / 10 + "% of dropbacks" : "")]);
  dossierDl(avg, totals);
  app.append(avg);

  if (board && board.stats) {
    const proj = dossierSection("This week's sim vs posted lines", "sec-sim-lines");
    const table = document.createElement("table");
    table.className = "box season";
    const hr = document.createElement("tr");
    ["Market", "Sim", "DK / FD", "Over %"].forEach(label => { const th = document.createElement("th"); th.textContent = label; hr.append(th); });
    table.append(hr);
    Object.keys(board.stats).forEach(stat => {
      const block = board.stats[stat];
      if (!block || (block.mean == null && block.line == null)) return;
      const tr = document.createElement("tr");
      const books = block.books || {};
      const dk = books.dk && books.dk.line != null ? "DK " + fmtLine(books.dk.line) : "";
      const fd = books.fd && books.fd.line != null ? "FD " + fmtLine(books.fd.line) : "";
      const line = block.line != null ? fmtLine(block.line) : "";
      const over = block.line != null && block.q ? (Math.round(probs(block.q, block.line).over * 1000) / 10 + "%") : "—";
      [marketLabel(stat), stat === "anytime_td" && block.mean != null ? Math.round(block.mean * 1000) / 10 + "%" : (block.mean != null ? String(Math.round(block.mean * 10) / 10) : "—"), [dk, fd].filter(Boolean).join("  ") || (line ? "line " + line : "—"), over].forEach(v => { const td = document.createElement("td"); td.textContent = v; tr.append(td); });
      table.append(tr);
    });
    const wrap = document.createElement("div");
    wrap.className = "table-scroll";
    wrap.append(table);
    proj.append(wrap);
    app.append(proj);
  }

  const splits = (engine && engine.splits) || (board && board.splits) || player.splits;
  if (splits) {
    const card = dossierSection("Splits & efficiency", "sec-splits");
    const pairs = [];
    if (splits.success) {
      const s2 = splits.success;
      pairs.push(["Success rate", (s2.label || ((s2.matchup != null ? Math.round(s2.matchup * 1000) / 10 + "% matchup" : "") + (s2.player != null ? "  ·  player " + Math.round(s2.player * 1000) / 10 + "%" : "")))]);
    }
    if (splits.vs_opp) pairs.push(["Vs opponent", splits.vs_opp.line || (splits.vs_opp.games != null ? splits.vs_opp.games + " games" : null)]);
    if (splits.env) {
      const env = splits.env;
      pairs.push(["Indoor / outdoor", (env.sunday || env.bucket || "") + (env.in_yds != null ? "  ·  in " + env.in_yds + " yds" : "") + (env.out_yds != null ? "  ·  out " + env.out_yds + " yds" : "") + (env.weather_yds != null ? "  ·  weather " + env.weather_yds : "")]);
    }
    if (splits.routes) {
      const r = splits.routes;
      pairs.push(["Routes", [r.routes_per_game != null ? r.routes_per_game + " /g" : "", r.route_pct != null ? Math.round(r.route_pct * 1000) / 10 + "% " : "", r.tprr != null ? "TPRR " + r.tprr : "", r.yprr != null ? "YPRR " + r.yprr : "", r.ypr != null ? "YPR " + r.ypr : ""].filter(Boolean).join("  ·  ")]);
    }
    if (splits.open) {
      const o = splits.open;
      pairs.push(["Open / sep", [o.open_pct != null ? Math.round(o.open_pct * 1000) / 10 + "% open" : "", o.sep != null ? "sep " + o.sep : "", o.cushion != null ? "cushion " + o.cushion : "", o.yac_oe != null ? "YAC OE " + o.yac_oe : ""].filter(Boolean).join("  ·  ")]);
    }
    dossierDl(card, pairs);
    const grid = splitsGrid(board || player);
    if (grid) card.append(grid);
    app.append(card);
  }

  (function renderPressure() {
    const unit = (engine && engine.unit) || (player && player.unit) || (board && board.unit) || {};
    const pos = String((who && who.pos) || player.pos || "").toUpperCase().replace(/[\s-]/g, "");
    const rusherPos = /^(DE|DT|NT|OLB|LOLB|ROLB|EDGE|LDE|RDE|DL|IDL)$/.test(pos);
    const coverPos = /^(CB|S|FS|SS|LB|ILB|MLB|WLB|SAM|MIKE|WILL)$/.test(pos);
    const hasRush = rusherPos || unit.press_rate != null || unit.press_pg != null || unit.hurries != null;
    const hasCov = coverPos || unit.cov_tgt != null || unit.cov_ypt != null;
    const qb = player.pos === "QB" || who.pos === "QB" || player.qb_press_comp != null || player.qb_press_faced_pct != null || player.time_to_throw != null;
    if (!hasRush && !hasCov && !qb) return;
    const card = dossierSection(qb && !hasRush && !hasCov ? "Under pressure" : hasCov && !hasRush && !qb ? "Coverage" : "Pass rush / coverage", "sec-pressure");
    const pairs = [];
    if (hasRush) {
      if (unit.press_rate != null) pairs.push(["Pressure rate", Math.round(+unit.press_rate * 1000) / 10 + "% of dropbacks faced", "press_rate"]);
      if (unit.press_pg != null) pairs.push(["Pressures / g", Number(unit.press_pg).toFixed(2), "press_rate"]);
      if (unit.press != null) pairs.push(["Pressures (Prss)", String(Math.round(+unit.press)) + (unit.press_db != null ? "  on " + Math.round(+unit.press_db) + " dropbacks faced" : ""), "press_rate"]);
      if (unit.hurries != null || unit.hurries_pg != null) pairs.push(["Hurries (Hrry)", [unit.hurries != null ? Math.round(+unit.hurries) + " season" : null, unit.hurries_pg != null ? Number(unit.hurries_pg).toFixed(2) + "/g" : null].filter(Boolean).join("  ·  "), "hurry"]);
      if (unit.hits != null || unit.hits_pg != null) pairs.push(["QB knockdowns (QBKD)", [unit.hits != null ? Math.round(+unit.hits) + " season" : null, unit.hits_pg != null ? Number(unit.hits_pg).toFixed(2) + "/g" : null].filter(Boolean).join("  ·  "), "qbkd"]);
      if (unit.comb != null || unit.comb_pg != null) pairs.push(["Combined tackles", [unit.comb != null ? String(Math.round(+unit.comb)) : null, unit.comb_pg != null ? Number(unit.comb_pg).toFixed(1) + "/g" : null].filter(Boolean).join("  ·  ")]);
      if (unit.press_to_sack != null) pairs.push(["Press → sack", Math.round(+unit.press_to_sack * 1000) / 10 + "%", "press_to_sack"]);
      if (unit.blitz_rate != null) pairs.push(["Blitz rate", Math.round(+unit.blitz_rate * 1000) / 10 + "%", "blitz"]);
      const note = document.createElement("p");
      note.className = "hint";
      note.textContent = "These are the PFR advanced-defense columns (Prss, Hrry, QBKD, Sk, Bltz, Comb). Pressure rate is pressures divided by team dropbacks faced — not per rush snap, which the 2026 file does not publish.";
      card.append(note);
    }
    if (hasCov) {
      if (unit.cov_tgt != null) pairs.push(["Targets in coverage", String(Math.round(+unit.cov_tgt))]);
      if (unit.cov_cmp != null) pairs.push(["Cmp% allowed", Math.round(+unit.cov_cmp * 1000) / 10 + "%", "cov_cmp"]);
      if (unit.cov_ypt != null) pairs.push(["Yards/tgt allowed", Number(unit.cov_ypt).toFixed(1), "cov_ypt"]);
      if (unit.cov_rating != null) pairs.push(["Passer rating allowed", Number(unit.cov_rating).toFixed(1), "cov_rating"]);
      if (unit.cov_td != null) pairs.push(["TDs allowed", String(Math.round(+unit.cov_td))]);
    }
    if (qb) {
      if (player.time_to_throw != null) pairs.push(["Time to throw", Number(player.time_to_throw).toFixed(2) + "s" + (player.time_to_throw_n != null ? "  (" + player.time_to_throw_n + " att)" : ""), "ttt"]);
      const faced = player.qb_press_faced_pct;
      if (faced != null) pairs.push(["Pressure % faced", Math.round(+faced * 1000) / 10 + "%" + (player.qb_press_faced_n != null ? "  (" + player.qb_press_faced_n + " pressures)" : "")]);
      const rows = [
        ["Stat", "Pressured", "Clean pocket"],
        ["Comp %", player.qb_press_comp, player.qb_clean_comp],
        ["Y/A", player.qb_press_ypa, player.qb_clean_ypa],
        ["Sack rate", player.qb_press_sack, player.qb_clean_sack],
        ["INT rate", player.qb_press_int, player.qb_clean_int],
      ];
      const have = rows.slice(1).some(r => r[1] != null || r[2] != null);
      if (have) {
        const table = document.createElement("table");
        table.className = "box season";
        rows.forEach((row, i) => {
          const tr = document.createElement("tr");
          row.forEach((cell, j) => {
            const el = document.createElement(i === 0 || j === 0 ? "th" : "td");
            if (j === 0 || i === 0) el.textContent = cell == null ? "" : String(cell);
            else if (cell == null) el.textContent = "—";
            else if (row[0] === "Y/A") el.textContent = Number(cell).toFixed(1);
            else el.textContent = Math.round(+cell * 1000) / 10 + "%";
            tr.append(el);
          });
          table.append(tr);
        });
        card.append(table);
        const src = document.createElement("p");
        src.className = "hint";
        src.textContent = player.press_source
          || "2026 play-level pressure is qb_hit or sack (hurries are not tagged). Blended with 2025 was_pressure when both exist. Pressure % faced is from PFR times_pressured_pct.";
        if (player.qb_press_n != null || player.qb_press_n_2026 != null) {
          src.textContent += " Sample: " + [player.qb_press_n != null ? player.qb_press_n + " dropbacks in 2025" : null, player.qb_press_n_2026 != null ? player.qb_press_n_2026 + " pressured dropbacks in 2026" : null].filter(Boolean).join(", ") + ".";
        }
        card.append(src);
      } else if (faced == null) {
        const miss = document.createElement("p");
        miss.className = "hint";
        miss.textContent = "No pressured-vs-clean split is on file for this quarterback yet.";
        card.append(miss);
      }
    }
    if (pairs.length) dossierDl(card, pairs);
    app.append(card);
  })();

  (function renderZoneAndTrend() {
    const src = engine || player || board || {};
    const zonePairs = [];
    const pctShare = (v) => v == null ? null : Math.round(+v * 1000) / 10 + "%";
    if (src.rz_tgt_share != null) zonePairs.push(["RZ target share", pctShare(src.rz_tgt_share), "rz"]);
    if (src.rz_car_share != null) zonePairs.push(["RZ carry share", pctShare(src.rz_car_share), "rz"]);
    if (src.gl_tgt_share != null) zonePairs.push(["Goal-line target share (inside 5)", pctShare(src.gl_tgt_share), "rz"]);
    if (src.gl_car_share != null) zonePairs.push(["Goal-line carry share (inside 5)", pctShare(src.gl_car_share), "rz"]);
    if (zonePairs.length) {
      const card = dossierSection("Red zone / goal line", "sec-rz");
      dossierDl(card, zonePairs);
      app.append(card);
    }
    const trend = src.trend || {};
    const rows = [];
    const arrow = (dir) => dir === "up" ? "↑" : dir === "down" ? "↓" : "→";
    const show = (label, key, tip) => {
      const blob = trend[key];
      if (!blob) return;
      const l3 = Math.round(+blob.l3 * 1000) / 10;
      const szn = Math.round(+blob.szn * 1000) / 10;
      rows.push([arrow(blob.dir) + "  " + label, "last 3: " + l3 + "%   season: " + szn + "%", tip]);
    };
    show("Snap %", "snap", "snap");
    show("Route %", "route", "route_pct");
    show("Target share", "tgt", "tgt_share");
    show("Carry share", "car", "tgt_share");
    const ngsRows = [];
    const fmtNgs = (label, key, tip, kind) => {
      const blob = trend[key];
      if (!blob) return;
      const fmt = (v) => {
        if (v == null) return "—";
        if (kind === "pct") return (Math.round(+v * 1000) / 10) + "%";
        if (kind === "cpoe") return (Number(v) >= 0 ? "+" : "") + Number(v).toFixed(1);
        if (kind === "sec") return Number(v).toFixed(2) + "s";
        return (Number(v) >= 0 && kind === "signed" ? "+" : "") + Number(v).toFixed(kind === "eff" ? 2 : 1);
      };
      ngsRows.push([arrow(blob.dir) + "  " + label, "last 3: " + fmt(blob.l3) + "   season: " + fmt(blob.szn), tip]);
    };
    fmtNgs("Time to throw", "ttt", "ttt", "sec");
    fmtNgs("Aggressiveness", "aggr", "ngs_aggr", "pct");
    fmtNgs("CPOE", "cpoe", "ngs_cpoe", "cpoe");
    fmtNgs("Air yards", "air", "ngs_air", "yd");
    fmtNgs("Separation", "sep", "ngs_sep", "yd");
    fmtNgs("Cushion", "cushion", "ngs_cushion", "yd");
    fmtNgs("YAC over expected", "yac", "ngs_yac", "signed");
    fmtNgs("Catch %", "catch", "ngs_catch", "pct");
    fmtNgs("Rush Y over expected", "ryoe", "ngs_ryoe", "signed");
    fmtNgs("Rush efficiency", "eff", "ngs_eff", "eff");
    fmtNgs("% vs 8+ box", "box8", "ngs_box8", "pct");
    if (rows.length || ngsRows.length) {
      const card = dossierSection("Last 3 weeks vs season", "sec-trends");
      const intro = document.createElement("p");
      intro.className = "hint";
      intro.textContent = (trend.games ? trend.games + " recent games. " : "") + "Usage arrows (snap, routes, targets, carries) mean the recent role is clearly bigger. Next Gen arrows use the last three weeks of official NGS values. For time to throw and rushing efficiency, an up arrow means a quicker or more direct path (lower is better).";
      card.append(intro);
      intro.append(" ", tipBtn("trend"));
      if (rows.length) dossierDl(card, rows);
      if (ngsRows.length) dossierDl(card, ngsRows);
      app.append(card);
    }
    const ngsPairs = [];
    const pctF = (v) => v == null ? null : Math.round(+v * 1000) / 10 + "%";
    if (src.time_to_throw != null) ngsPairs.push(["Time to throw", Number(src.time_to_throw).toFixed(2) + "s" + (src.time_to_throw_n != null ? "  (" + src.time_to_throw_n + " att)" : ""), "ttt"]);
    if (src.ngs_aggr != null) ngsPairs.push(["Aggressiveness", pctF(src.ngs_aggr), "ngs_aggr"]);
    if (src.ngs_cpoe != null) ngsPairs.push(["CPOE (NGS)", (Number(src.ngs_cpoe) >= 0 ? "+" : "") + Number(src.ngs_cpoe).toFixed(1), "ngs_cpoe"]);
    if (src.ngs_air_yards != null) ngsPairs.push(["Intended air yards", Number(src.ngs_air_yards).toFixed(1), "ngs_air"]);
    if (src.ngs_sep != null) ngsPairs.push(["Avg separation", Number(src.ngs_sep).toFixed(1) + " yds", "ngs_sep"]);
    if (src.ngs_cushion != null) ngsPairs.push(["Avg cushion", Number(src.ngs_cushion).toFixed(1) + " yds", "ngs_cushion"]);
    if (src.ngs_yac_oe != null) ngsPairs.push(["YAC over expected", (Number(src.ngs_yac_oe) >= 0 ? "+" : "") + Number(src.ngs_yac_oe).toFixed(1), "ngs_yac"]);
    if (src.ngs_catch_pct != null) ngsPairs.push(["Catch %", pctF(src.ngs_catch_pct), "ngs_catch"]);
    if (src.ngs_ryoe != null) ngsPairs.push(["Rush yards over expected / att", (Number(src.ngs_ryoe) >= 0 ? "+" : "") + Number(src.ngs_ryoe).toFixed(2), "ngs_ryoe"]);
    if (src.ngs_rush_eff != null) ngsPairs.push(["Rushing efficiency", Number(src.ngs_rush_eff).toFixed(2) + "  (lower is better)", "ngs_eff"]);
    if (src.ngs_box8 != null) ngsPairs.push(["% of attempts vs 8+ box", pctF(src.ngs_box8), "ngs_box8"]);
    if (ngsPairs.length) {
      const card = dossierSection("Next Gen Stats", "sec-ngs");
      dossierDl(card, ngsPairs);
      const note = document.createElement("p");
      note.className = "hint";
      note.textContent = "Official NFL Next Gen Stats via the nflverse extract (the same feed as the NGS trends page). Catch % over expected is not in that receiving file, so raw catch % is shown.";
      card.append(note);
      app.append(card);
    }
    const olPos = /^(T|G|C|OT|OG|LT|RT|LG|RG|OL|C)$/.test(String((who && who.pos) || player.pos || "").toUpperCase().replace(/[\s-]/g, ""));
    const side = game && game.engine && (game.engine.away && game.engine.away.team === (who.team || player.team) ? game.engine.away : game.engine.home);
    const unitOl = (side && side.unit_ol) || {};
    if (olPos || unitOl.press_allow_note) {
      const card = dossierSection("Pass blocking", "sec-blocking");
      const pairs = [];
      if (unitOl.press_allow != null) pairs.push(["Team pressures allowed", Math.round(+unitOl.press_allow * 1000) / 10 + "% of dropbacks", "ol_press"]);
      if (unitOl.sack_allow != null) pairs.push(["Team sacks allowed", Math.round(+unitOl.sack_allow * 1000) / 10 + "% of dropbacks", "ol_press"]);
      if (unitOl.pbwr != null) pairs.push(["Line pass block win rate", Math.round(+unitOl.pbwr * 1000) / 10 + "%" + (unitOl.pbwr_source === "team_estimated" ? "  (team, estimated)" : ""), "pbwr"]);
      if (unitOl.rbwr != null) pairs.push(["Line run block win rate", Math.round(+unitOl.rbwr * 1000) / 10 + "%" + (unitOl.rbwr_source === "team_estimated" ? "  (team, estimated)" : ""), "rbwr"]);
      const unit = (engine && engine.unit) || (player && player.unit) || {};
      if (unit.pbwr != null) pairs.push(["Pass block win rate", Math.round(+unit.pbwr * 1000) / 10 + "%" + (unit.pbwr_source === "team_estimated" ? "  (team, estimated)" : ""), "pbwr"]);
      if (unit.rbwr != null) pairs.push(["Run block win rate", Math.round(+unit.rbwr * 1000) / 10 + "%" + (unit.rbwr_source === "team_estimated" ? "  (team, estimated)" : ""), "rbwr"]);
      if (unit.prwr != null) pairs.push(["Pass rush win rate", Math.round(+unit.prwr * 1000) / 10 + "%", "prwr"]);
      dossierDl(card, pairs);
      const note = document.createElement("p");
      note.className = "hint";
      note.textContent = unitOl.pbwr_note || unitOl.press_allow_note || "Individual pressures allowed are still team-level. Pass and run block win rates are ESPN numbers via nfllines.com; unlisted starters use the team rate and are marked estimated.";
      card.append(note);
      app.append(card);
    }
  })();

  const notes = [];
  if (board && board.defense) notes.push(board.defense);
  if (board && board.usage_flag) notes.push((board.usage_reason || "Usage") + (board.usage_cap != null ? "  ·  cap " + board.usage_cap : ""));
  if (engine && engine.note && !(board && board.injury_note === engine.note)) notes.push(engine.note);
  if (game && game.weather && game.weather.detail) notes.push(game.weather.detail);
  if (notes.length) {
    const card = dossierSection("Matchup notes", "sec-notes");
    notes.forEach(text => {
      const pEl = document.createElement("p");
      pEl.className = "meta";
      fillNote(pEl, "", text);
      card.append(pEl);
    });
    app.append(card);
  }

  const hadLog = renderLocalGameLog(app, engine || player);
  if (!hadLog) {
    const missing = document.createElement("p");
    missing.className = "hint";
    missing.textContent = "Week-by-week log will fill in from the nflverse pack on this publish. ESPN's log stays below when an athlete id is on file.";
    app.append(missing);
  }

  if (!who.espn_id) {
    const note = document.createElement("p");
    note.className = "meta";
    note.textContent = "No ESPN athlete id on file for " + who.name + ", so the extra ESPN tables are skipped. Everything above is from Kong's week file.";
    app.append(note);
    return;
  }
  renderGameLog(app, who, Number(state.data.season) || new Date().getFullYear());
  loadSeasonStats(who.espn_id);
  const entry = state.statsCache[who.espn_id] || {};
  if (entry.loading) {
    const wait = document.createElement("p");
    wait.className = "meta";
    wait.textContent = "Loading season stats from ESPN…";
    app.append(wait);
    return;
  }
  if (entry.error || !entry.data) {
    const err = document.createElement("p");
    err.className = "caution";
    err.textContent = "ESPN stats didn't load (" + (entry.error || "no data") + "). Tap Stats again to retry.";
    app.append(err);
    delete state.statsCache[who.espn_id];
    return;
  }
  const season = Number(state.data.season) || new Date().getFullYear();
  const cats = entry.data.categories || [];
  const order = STATS_CATS[who.pos] || ["passing", "rushing", "receiving", "scoring"];
  const shown = order.map(name => cats.find(cat => cat.name === name)).filter(Boolean);
  let any = false;
  shown.forEach(cat => {
    const rows = (cat.statistics || []).filter(row => row.season && (row.season.year === season || row.season.year === season - 1));
    const current = rows.filter(row => row.season.year === season);
    const allZero = current.every(row => (row.stats || []).slice(1).every(v => v === "0" || v === "0.0" || v === "-" || v === "0-0"));
    if (!current.length || allZero) return;
    any = true;
    const table = document.createElement("table");
    table.className = "box season";
    const cap = document.createElement("caption");
    cap.textContent = cat.displayName || cat.name;
    table.append(cap);
    const tr = document.createElement("tr");
    ["Season"].concat(cat.labels || []).forEach(label => { const th = document.createElement("th"); th.textContent = String(label).trim(); tr.append(th); });
    table.append(tr);
    rows.sort((a, b) => b.season.year - a.season.year).forEach(row => {
      const line = document.createElement("tr");
      if (row.season.year === season) line.className = "now";
      const team = row.teamSlug ? Object.values(entry.data.teams || {}).find(t => t.slug === row.teamSlug) : null;
      [row.season.year + (team && team.abbreviation ? " " + team.abbreviation : "")].concat(row.stats || []).forEach(value => { const td = document.createElement("td"); td.textContent = value; line.append(td); });
      table.append(line);
    });
    if (cat.totals) {
      const tot = document.createElement("tr");
      tot.className = "career";
      ["Career"].concat(cat.totals).forEach(value => { const td = document.createElement("td"); td.textContent = value; tot.append(td); });
      table.append(tot);
    }
    const wrap = document.createElement("div");
    wrap.className = "table-scroll";
    wrap.append(table);
    app.append(wrap);
  });
  if (!any) {
    const none = document.createElement("p");
    none.className = "meta";
    none.textContent = "ESPN has no " + season + " regular-season stats for " + who.name + " yet.";
    app.append(none);
  }
  const src = document.createElement("p");
  src.className = "meta";
  src.textContent = "Source: ESPN regular-season stats. " + season + " row highlighted; " + (season - 1) + " and career for context.";
  app.append(src);
}


(function injectV69Css() {
  if (document.getElementById("kong-v69-css")) return;
  const style = document.createElement("style");
  style.id = "kong-v69-css";
  style.textContent = `/* v69 scenario cards + player dossier */
.player-link {
  appearance: none;
  background: none;
  border: 0;
  padding: 0;
  margin: 0;
  color: inherit;
  font: inherit;
  font-weight: 800;
  text-align: left;
  text-decoration: underline;
  text-decoration-thickness: 1px;
  text-underline-offset: 3px;
  cursor: pointer;
  min-height: 44px;
  display: inline-flex;
  align-items: center;
}
.sz-card {
  margin: 8px 0;
  padding: 10px 12px 12px;
  border-radius: 14px;
  border: 1px solid color-mix(in srgb, #fff 10%, transparent);
  background: color-mix(in srgb, #000 25%, transparent);
}
.sz-top {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 44px;
}
.sz-id { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; }
.sz-pos { opacity: 0.7; font-size: 0.85rem; font-weight: 700; letter-spacing: 0.04em; }
.sz-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 8px 0 10px;
}
.sz-chip {
  display: inline-flex;
  flex-direction: column;
  gap: 1px;
  padding: 5px 8px;
  border-radius: 10px;
  background: color-mix(in srgb, #fff 8%, transparent);
  font-variant-numeric: tabular-nums;
  font-size: 0.86rem;
  line-height: 1.2;
}
.sz-chip em {
  font-style: normal;
  opacity: 0.65;
  font-size: 0.7rem;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}
.sz-chip .sz-sim { opacity: 0.75; }
.sz-chip.low { background: color-mix(in srgb, #f5c542 22%, transparent); }
.sz-ctrl { margin-top: 8px; }
.sz-ctrl .lab { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; margin-bottom: 2px; }
.sz-ctrl.alt { margin-top: 6px; }
.sz-subhead { margin: 10px 0 0; font-size: 11px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; opacity: 0.7; }
.stat-tip { position: relative; display: inline-flex; vertical-align: middle; margin-left: 4px; }
.stat-tip-btn { width: 28px; height: 28px; min-width: 28px; min-height: 28px; border-radius: 50%; border: 1px solid rgba(248,250,252,0.55); background: rgba(255,255,255,0.1); color: #f8fafc; font: 800 14px/1 sans-serif; opacity: 1; padding: 0; cursor: pointer; }
#stat-tip-layer { position: fixed; inset: 0; z-index: 80; pointer-events: none; }
#stat-tip-layer[hidden] { display: none !important; }
#stat-tip-layer .stat-tip-pop, .stat-tip-pop { pointer-events: auto; display: block; position: fixed; z-index: 81; max-width: calc(100vw - 24px); padding: 14px 40px 14px 16px; border-radius: 12px; background: #0b1220; color: #f8fafc; border: 1px solid rgba(255,255,255,0.18); box-shadow: 0 16px 40px rgba(0,0,0,.55); font-size: 16px; line-height: 1.45; font-weight: 500; text-transform: none; letter-spacing: 0; }
#stat-tip-layer .stat-tip-pop strong, .stat-tip-pop strong { display: block; margin-bottom: 6px; font-size: 16px; font-weight: 800; color: #fff; }
#stat-tip-layer .stat-tip-pop p, .stat-tip-pop p { margin: 0; color: #e2e8f0; }
.stat-tip-close { position: absolute; top: 6px; right: 6px; width: 36px; height: 36px; border: 0; border-radius: 8px; background: transparent; color: #f8fafc; font-size: 22px; line-height: 1; }
.stat-tip.open .stat-tip-pop { display: block; }
.chip.line-move { margin-left: 6px; }
.chip.line-move.up { color: #4ade80; }
.chip.line-move.down { color: #f87171; }
.chip.house-line, .meta.house-line { opacity: 0.9; }
.chip.house-line.flag, .meta.house-line.flag { color: #fbbf24; font-weight: 700; }
.sz-step {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 6px 0;
}
.sz-step button {
  min-width: 44px;
  min-height: 44px;
  font-size: 1.4rem;
  border-radius: 12px;
}
.sz-step input[type=number] {
  width: 5.2rem;
  min-height: 44px;
  font-size: 1.25rem;
  text-align: center;
  border-radius: 12px;
}
.sc-pos-list { margin: 6px 0 8px; }
.sc-pos-list > summary {
  list-style: none;
  cursor: pointer;
  min-height: 36px;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  font-size: 0.82rem;
  opacity: 0.8;
}
.sc-pos-list > summary::-webkit-details-marker { display: none; }
.dossier-bar {
  display: flex;
  gap: 10px;
  margin: 0 0 12px;
  position: sticky;
  top: calc(env(safe-area-inset-top, 0px) + 8px);
  z-index: 5;
}
.dossier-bar button {
  min-height: 44px;
  padding: 8px 16px;
  border-radius: 12px;
  font-size: 1rem;
}
.dossier-sec h3 { margin: 0 0 8px; font-size: 1.05rem; }
.dossier-dl {
  display: grid;
  grid-template-columns: minmax(7rem, 32%) 1fr;
  gap: 6px 12px;
  margin: 8px 0 0;
  font-variant-numeric: tabular-nums;
}
.dossier-dl dt { opacity: 0.65; font-weight: 700; }
.dossier-dl dd { margin: 0; }
`;
  document.documentElement.appendChild(style);
})();

if (!window.__kongTipBound) {
  window.__kongTipBound = true;
  document.addEventListener("pointerdown", (event) => {
    const layer = document.getElementById("stat-tip-layer");
    if (!layer || layer.hidden) return;
    if (event.target.closest(".stat-tip-btn") || event.target.closest(".stat-tip-pop")) return;
    closeAllTips();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeAllTips();
  });
  window.addEventListener("resize", () => closeAllTips());
  window.addEventListener("orientationchange", () => closeAllTips());
}


// ==== UI pill redesign: home menu, Game Script / Team & Player Stats tabs, War Room game jump bar ====
(function pillRedesignIcons() {
  window.KH_ICONS = {
    star: "<path d='M12 3l2.8 5.8 6.2.9-4.5 4.4 1.1 6.2L12 17.4l-5.6 2.9 1.1-6.2L3 9.7l6.2-.9z'/>",
    board: "<rect x='3' y='3' width='7' height='7' rx='1.5'/><rect x='14' y='3' width='7' height='7' rx='1.5'/><rect x='3' y='14' width='7' height='7' rx='1.5'/><rect x='14' y='14' width='7' height='7' rx='1.5'/>",
    war: "<path d='M4 18V6h4l4 5 4-5h4v12h-4v-6l-4 5-4-5v6z'/>",
    script: "<rect x='5' y='3' width='14' height='18' rx='2'/><path d='M9 8h6M9 12h6M9 16h3'/><path d='M15 15l2 2 3-4'/>",
    stats: "<path d='M4 20V10M10 20V4M16 20v-7M22 20H2'/>",
    games: "<path d='M4 7h6l2 3h8v9H4z'/><path d='M8 7V5h8v2'/>",
    streaks: "<path d='M3 17l5-6 4 3 8-9'/><path d='M14 5h6v6'/>",
    calc: "<rect x='4' y='3' width='16' height='18' rx='2'/><path d='M8 8h8M8 12h3M13 12h3M8 16h3M13 16h3'/>",
    bank: "<path d='M4 18V6'/><path d='M4 18h16'/><path d='M7 14l3-4 3 2 5-7'/>",
    locker: "<path d='M5 4h14v16H5z'/><path d='M9 4v16M5 9h4M5 14h4'/><path d='M13 9h5M13 13h5'/>",
    refs: "<rect x='6' y='3' width='12' height='18' rx='2'/><path d='M6 8h12M6 12h12M6 16h12'/>",
    review: "<path d='M4 19V5'/><path d='M4 19h16'/><path d='M8 15l3-4 3 2 4-6'/>",
    notes: "<path d='M6 3h9l5 5v13H6z'/><path d='M15 3v5h5'/><path d='M8 12h8M8 16h6'/>",
    shame: "<circle cx='12' cy='12' r='9'/><path d='M5.6 5.6l12.8 12.8'/>",
    slip: "<path d='M7 3h10a2 2 0 0 1 2 2v16l-3-2-3 2-3-2-3 2V5a2 2 0 0 1 2-2z'/>",
  };
})();

function khEnsureWarroom() {
  if (state.warroom || state.warLoading) return;
  state.warLoading = true;
  fetch("data/warroom.json", { cache: "no-store" }).then(res => res.ok ? res.json() : null).then(data => {
    state.warroom = data || { status: "skipped", message: "War Room runs on the next scheduled GitHub job", props: [] };
    state.warLoading = false;
    if (state.tab === "home" || state.tab === "warroom") render();
  }).catch(() => { state.warLoading = false; });
}

function goHome() {
  if (state.tab === "home") { window.scrollTo(0, 0); return; }
  pushNav();
  state.tab = "home";
  render();
  window.scrollTo(0, 0);
}

function updateHomeBtn() {
  let btn = document.getElementById("kong-home");
  if (!btn) {
    btn = document.createElement("button");
    btn.id = "kong-home";
    btn.type = "button";
    btn.className = "kong-home";
    btn.setAttribute("aria-label", "Back to Home");
    btn.innerHTML = "<span aria-hidden='true'>&#8962;</span> Home";
    btn.onclick = goHome;
    const top = document.querySelector("header .top");
    if (top) top.appendChild(btn);
    else document.body.appendChild(btn);
  }
  const onHome = state.tab === "home";
  btn.hidden = onHome;
  btn.style.display = onHome ? "none" : "inline-flex";
  let crumb = document.getElementById("kong-crumb");
  const titles = document.querySelector(".page-titles") || document.querySelector("header .titles");
  if (!crumb && titles) {
    crumb = document.createElement("button");
    crumb.id = "kong-crumb";
    crumb.type = "button";
    crumb.className = "kong-crumb";
    crumb.onclick = goHome;
    titles.insertBefore(crumb, titles.firstChild);
  }
  if (crumb) {
    crumb.hidden = onHome;
    const t = document.getElementById("title");
    crumb.textContent = "\u2302 Home  \u203a  " + (t ? t.textContent : "");
  }
  updateTopFab();
}

function updateTopFab() {
  let fab = document.getElementById("kong-top-fab");
  if (!fab) {
    fab = document.createElement("button");
    fab.id = "kong-top-fab";
    fab.type = "button";
    fab.className = "kong-top-fab";
    fab.setAttribute("aria-label", "Back to top");
    fab.innerHTML = "<span aria-hidden='true'>&#8593;</span> Top";
    fab.onclick = () => window.scrollTo({ top: 0, behavior: "smooth" });
    document.body.appendChild(fab);
    window.addEventListener("scroll", () => fab.classList.toggle("show", window.scrollY > 500), { passive: true });
  }
  fab.classList.toggle("show", window.scrollY > 500);
}

function homePill(opts) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "kh-pill" + (opts.hero ? " hero" : "");
  btn.style.setProperty("--a", opts.a);
  btn.style.setProperty("--b", opts.b);
  btn.dataset.go = opts.key;
  const ico = document.createElement("span");
  ico.className = "kh-ico";
  ico.innerHTML = "<svg viewBox='0 0 24 24' aria-hidden='true'>" + (window.KH_ICONS[opts.icon] || "") + "</svg>";
  const txt = document.createElement("span");
  txt.className = "kh-txt";
  const strong = document.createElement("strong");
  strong.textContent = opts.title;
  const em = document.createElement("em");
  em.textContent = opts.sub || "";
  txt.append(strong, em);
  if (opts.badge) {
    const b = document.createElement("span");
    b.className = "kh-badge";
    b.textContent = opts.badge;
    txt.append(b);
  }
  const go = document.createElement("span");
  go.className = "kh-go";
  go.setAttribute("aria-hidden", "true");
  go.textContent = "\u203a";
  btn.append(ico, txt, go);
  btn.onclick = opts.on;
  return btn;
}

function renderHome(app) {
  khEnsureWarroom();
  const wrap = document.createElement("section");
  wrap.className = "kh-home";
  const hero = document.createElement("div");
  hero.className = "kh-hero";
  const wk = state.data ? "Week " + state.data.week : "Kong Hub";
  const next = state.data ? (state.data.games || []).filter(g => !g.completed).slice().sort((a, b) => String(a.kickoff || a.date || "").localeCompare(String(b.kickoff || b.date || "")))[0] : null;
  hero.innerHTML = "<span class='kh-kicker'>" + wk + " \u00b7 PICK YOUR SPOT</span><h2>Kong Hub</h2>";
  if (next) {
    const n = document.createElement("p");
    n.textContent = "Next up: " + next.away + " @ " + next.home + (next.kickoff_ct ? " \u00b7 " + next.kickoff_ct : "");
    hero.append(n);
  }
  wrap.append(hero);

  const wr = state.warroom;
  const botn = wr && wr.bet_of_the_night;
  let botnSub = "Tonight's top play from the War Room";
  let botnBadge = "";
  if (botn && botn.player) {
    const row = (wr.props || []).find(r => r.packet && r.packet.id === botn.id);
    const pk = row && row.packet ? row.packet : {};
    const price = row && row.decision && row.decision.price != null ? row.decision.price : null;
    let mk = "";
    try { mk = pk.stat ? " " + marketLabel(pk.stat) : ""; } catch (e) { mk = pk.stat ? " " + pk.stat : ""; }
    botnSub = botn.player + " " + (botn.side || "") + (pk.line != null && pk.stat !== "anytime_td" ? " " + pk.line : "") + mk
      + (price != null ? " " + (price > 0 ? "+" + price : price) : "") + (botn.stake != null ? " \u00b7 " + botn.stake + "u" : "");
    if (pk.game) botnBadge = pk.game.replace("@", " @ ");
  } else if (state.warLoading) botnSub = "Loading the War Room card\u2026";

  let slipN = 0;
  try { slipN = loadSlip().length; } catch (e) {}
  const items = [
    { key: "botn", hero: true, icon: "star", title: "Bet of the Night", sub: botnSub, badge: botnBadge, a: "#F59E0B", b: "#F43F5E", on: () => { state.khJumpNight = true; navTo("warroom"); } },
    { key: "board", icon: "board", title: "The Card \u00b7 Prop Board", sub: "Every prop, DK & FD prices, EV and filters", a: "#06B6D4", b: "#3B82F6", on: () => navTo("board") },
    { key: "warroom", icon: "war", title: "War Room", sub: "Four personas, one meeting ground \u00b7 jump to any game", a: "#8B5CF6", b: "#EC4899", on: () => navTo("warroom") },
    { key: "juicy", icon: "juicy", title: "Juicy Matchup", sub: "Soft defenses, big roles \u00b7 QB, RB, WR, TE edges", a: "#EF4444", b: "#F59E0B", on: () => navTo("juicy") },
    { key: "scriptpick", icon: "script", title: "Game Script", sub: "Pick a game \u00b7 set the score, pace and pass/run lean", a: "#10B981", b: "#06B6D4", on: () => navTo("scriptpick") },
    { key: "statspick", icon: "stats", title: "Team & Player Stats", sub: "Pick a game \u00b7 team ranks, EPA, player usage, box score", a: "#3B82F6", b: "#6366F1", on: () => navTo("statspick") },
    { key: "games", icon: "games", title: "Matchups", sub: "Every game, sim 1,000\u00d7 or 10,000\u00d7, weather, coaches", a: "#F97316", b: "#F59E0B", on: () => navTo("games") },
    { key: "streaks", icon: "streaks", title: "Alt Line Streaks", sub: "10 straight only matters if the price still pays", a: "#14B8A6", b: "#22C55E", on: () => navTo("streaks") },
    { key: "calc", icon: "calc", title: "Calculator", sub: "Hit odds and fair price for any line", a: "#0EA5E9", b: "#2563EB", on: () => navTo("calc") },
    { key: "bankroll", icon: "bank", title: "Bankroll", sub: "Unit sizes and the bankroll sim", a: "#22C55E", b: "#84CC16", on: () => navTo("bankroll") },
    { key: "locker", icon: "locker", title: "Locker Room Chatter", sub: "32 teams \u00b7 beat notes, pressers and usage", a: "#A855F7", b: "#6366F1", on: () => navTo("locker") },
    { key: "refs", icon: "refs", title: "Refs", sub: "Referee tendencies and flags per game", a: "#EAB308", b: "#F97316", on: () => navTo("refs") },
    { key: "review", icon: "review", title: "Review", sub: "How last week's picks graded", a: "#64748B", b: "#3B82F6", on: () => navTo("review") },
    { key: "shame", icon: "shame", title: "\u{1F6AB} Hall of Shame", sub: "Do-not-bet list \u00b7 Caleb, Baker & Egbuka, Omar Cooper Jr.", a: "#EF4444", b: "#7F1D1D", on: () => navTo("shame") },
    { key: "notes", icon: "notes", title: "Notes", sub: "Send Kong a note or idea \u00b7 saved in the hub", a: "#F43F5E", b: "#A855F7", on: () => navTo("notes") },
    { key: "slip", icon: "slip", title: "Bet Slip", sub: slipN ? slipN + " leg" + (slipN === 1 ? "" : "s") + " on your slip" : "Your saved legs", a: "#06B6D4", b: "#10B981", on: () => navTo("slip") },
  ];
  const list = document.createElement("div");
  list.className = "kh-pills";
  items.forEach(it => list.append(homePill(it)));
  wrap.append(list);
  app.append(wrap);
}

function renderGamePicker(app, pane) {
  state.pickPane = pane;
  const intro = document.createElement("p");
  intro.className = "kh-pick-intro";
  intro.textContent = pane === "script"
    ? "Pick a game to open its Game Script: projected score, blowout, pace, weather and pass/run lean."
    : "Pick a game to open Team & Player Stats: team ranks, EPA and pressure, player usage and the sim box score.";
  app.append(intro);
  const games = (state.data.games || []).slice();
  const grid = document.createElement("div");
  grid.className = "kh-game-grid";
  games.forEach(g => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "kh-game" + (g.completed ? " done" : "");
    try {
      btn.style.setProperty("--a", club(g.away).primary);
      btn.style.setProperty("--b", club(g.home).primary);
    } catch (e) {}
    const teams = document.createElement("span");
    teams.className = "kh-game-teams";
    try { teams.append(logoEl(g.away, "sm")); } catch (e) {}
    teams.append(document.createTextNode(" " + g.away + "  @  " + g.home + " "));
    try { teams.append(logoEl(g.home, "sm")); } catch (e) {}
    const meta = document.createElement("span");
    meta.className = "kh-game-meta";
    meta.textContent = (g.completed ? "FINAL \u00b7 " : "") + (g.kickoff_ct || "") + (g.spread_label ? " \u00b7 " + g.spread_label : "") + (g.total != null ? " \u00b7 O/U " + g.total : "");
    const go = document.createElement("span");
    go.className = "kh-go";
    go.textContent = "\u203a";
    btn.append(teams, meta, go);
    btn.onclick = () => { openMatch(g.id); state.matchPane = pane; render(); window.scrollTo(0, 0); };
    grid.append(btn);
  });
  app.append(grid);
}

function splitMatchPane(app, game) {
  const pane = state.matchPane || "sim";
  const scenario = app.querySelector("article.scenario");
  const players = scenario ? scenario.querySelector(".sc-block.players") : null;
  const kids = [...app.children];
  const isJump = el => el.classList.contains("jump-nav");
  const isStatsEl = el => el.classList.contains("team-stats") || el.id === "sec-team-stats" || el.id === "sec-metrics" || el.id === "sec-box";
  if (pane === "sim") {
    kids.forEach(el => {
      if (el === scenario || el.classList.contains("scenario-parlay") || el.classList.contains("scenario-compare") || (isStatsEl(el) && el.id !== "sec-box")) el.remove();
    });
  } else if (pane === "script") {
    kids.forEach(el => {
      if (isJump(el) || el.classList.contains("match-panes") || el.classList.contains("scoreboard") || el === scenario
        || el.classList.contains("scenario-parlay") || el.classList.contains("scenario-compare") || el.classList.contains("ghost") || el.id === "sec-box") return;
      el.remove();
    });
    if (players) players.remove();
    if (scenario) {
      const h = scenario.querySelector("h2 span");
      if (h) h.textContent = "Game Script \u00b7 " + game.away + " @ " + game.home;
    }
  } else if (pane === "stats") {
    kids.forEach(el => {
      if (isJump(el) || el.classList.contains("match-panes") || el.classList.contains("scoreboard") || el.classList.contains("ghost") || isStatsEl(el)) return;
      el.remove();
    });
    if (players) {
      const card = document.createElement("article");
      card.className = "slip scenario kh-players";
      const h = document.createElement("h2");
      h.textContent = "Player stats & usage";
      card.append(h, players);
      const hint = document.createElement("p");
      hint.className = "hint";
      hint.textContent = "Usage and yards tweaks here change the script. Run Sim 1,000\u00d7 or 10,000\u00d7 to apply them.";
      card.append(hint);
      const box = app.querySelector("#sec-box");
      if (box) app.insertBefore(card, box); else app.append(card);
    }
    if (!app.querySelector(".team-stats, #sec-team-stats")) {
      const miss = document.createElement("p");
      miss.className = "hint";
      miss.textContent = "Team stats are not in this publish yet.";
      app.append(miss);
    }
    if (!app.querySelector("#sec-box")) {
      const tip = document.createElement("p");
      tip.className = "hint";
      tip.textContent = "Run Sim 1,000\u00d7 or 10,000\u00d7 on the scoreboard to add the sim box score.";
      app.append(tip);
    }
  }
  let jump = app.querySelector(".jump-nav");
  if (jump && pane !== "sim") {
    const lists = {
      script: [["sec-script", "Game script"], ["sec-compare", "Scenario"], ["sec-box", "Box score"], ["sec-house", "House line"], ["sec-refs", "Refs"]],
      stats: [["sec-team-stats", "Team stats"], ["sec-metrics", "EPA / pressure"], ["sec-house", "House line"], ["sec-refs", "Refs"], ["sec-box", "Box score"]],
    };
    if (lists[pane]) {
      const fresh = sectionNav(lists[pane]);
      jump.replaceWith(fresh);
      jump = fresh;
    }
  }
  if (jump) {
    [...jump.querySelectorAll("button.pane-jump")].forEach(b => { if (pane !== "sim") b.remove(); });
    if (pane === "sim") {
      const ids = {"Game script": "sec-script", "QB": "sec-pos-QB", "RB": "sec-pos-RB", "WR": "sec-pos-WR", "TE": "sec-pos-TE", "OL / DL": "sec-trenches", "Unit edge": "sec-unit-edge", "Lineup": "sec-lineup", "Team stats": "sec-team-stats", "EPA / pressure": "sec-metrics", "Scenario": "sec-compare", "Box score": "sec-box"};
      [...jump.querySelectorAll("button")].forEach(b => { const id = ids[b.textContent.trim()]; if (id && !document.getElementById(id)) b.remove(); });
    }
    if (pane === "sim") {
      [["script", "Game Script"], ["stats", "Team & Player Stats"]].forEach(([p, label]) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "pane-jump";
        b.textContent = label;
        b.onclick = () => { state.matchPane = p; render(); window.scrollTo(0, 0); };
        jump.insertBefore(b, jump.firstChild);
      });
    }
    if (pane === "stats" && app.querySelector(".kh-players")) {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = "Players";
      b.onclick = () => { const el = app.querySelector(".kh-players"); if (el) el.scrollIntoView({ block: "start" }); };
      jump.insertBefore(b, jump.firstChild);
    }
  }
}

function enhanceWarRoom(app) {
  wrcMount(app);
  const old = app.querySelector(":scope > .jump-nav");
  if (old) old.remove();
  const cards = [...app.querySelectorAll("article.slip[data-wr-game]")];
  const order = [];
  const first = {};
  cards.forEach(c => {
    const g = c.dataset.wrGame;
    if (!first[g]) { first[g] = c; order.push(g); }
    if (c.dataset.wrNight) c.classList.add("wr-night");
  });
  order.forEach((g, i) => {
    const tag = document.createElement("div");
    tag.className = "wr-game-head";
    tag.id = "wr-head-" + (i + 1);
    const gm = state.data && (state.data.games || []).find(x => (x.away + "@" + x.home) === g);
    tag.textContent = "\ud83c\udfc8 " + g.replace("@", " @ ") + (gm && gm.kickoff_ct ? " \u00b7 " + gm.kickoff_ct : "");
    first[g].parentNode.insertBefore(tag, first[g]);
  });
  const bar = document.createElement("nav");
  bar.className = "jump-nav wr-jump";
  bar.setAttribute("aria-label", "Jump to game");
  const mk = (label, fn, cls) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = label;
    if (cls) b.className = cls;
    b.onclick = fn;
    bar.append(b);
    return b;
  };
  const night = app.querySelector("article.wr-night");
  if (night) mk("\u2b50 Bet of the Night", () => night.scrollIntoView({ block: "start" }), "wr-night-chip");
  // Nick (12/18): a matchup chip jumps to that game's 3-leg parlay picks (Bot Parlay Contest), not the game's prop cards / Bet of the Night.
  const bpGames = app.querySelector(".bp-contest");
  if (bpGames) {
    [...bpGames.querySelectorAll("h3")].forEach(h => {
      const gid = (h.textContent || "").split(" \u00b7 ")[0].trim();
      if (gid && !h.id) { h.id = "bp-game-" + gid.replace(/[^A-Za-z0-9@]/g, ""); h.classList.add("bp-game-head"); }
    });
  }
  order.forEach((g, i) => {
    const b = mk(g.replace("@", " @ "), () => {
      const parlay = document.getElementById("bp-game-" + g.replace(/[^A-Za-z0-9@]/g, ""));
      const el = parlay || document.getElementById("wr-head-" + (i + 1)) || first[g];
      el.scrollIntoView({ block: "start" });
      bar.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b));
      bar.scrollTo({ left: b.offsetLeft - (bar.clientWidth - b.offsetWidth) / 2, behavior: "smooth" });
    }, "wr-game-chip");
    b.dataset.game = g;
  });
  mk("\u2191 Top", () => window.scrollTo({ top: 0, behavior: "smooth" }), "jump-top");
  app.insertBefore(bar, app.firstChild);
  wrcMount(app);
  if (state.khJumpNight && night) {
    state.khJumpNight = false;
    setTimeout(() => { const n = document.querySelector("article.wr-night"); if (n) n.scrollIntoView({ block: "start" }); }, 350);
  } else if (state.warroom) state.khJumpNight = false;
}


// ==== Juicy Matchup: ranked player-vs-defense edges (data/matchups.json). Informational only. ====
(function juicyIcon() { if (window.KH_ICONS) window.KH_ICONS.juicy = "<path d='M12 2c1 4 5 6 5 11a5 5 0 0 1-10 0c0-2 1-3.5 2-4.5 0 2 1 3 2 3-1-3 0-6 1-9.5z'/>"; })();

function khEnsureJuicy() {
  if (state.juicy || state.juicyLoading) return;
  state.juicyLoading = true;
  fetch("data/matchups.json", { cache: "no-store" }).then(res => res.ok ? res.json() : null).then(data => {
    state.juicy = data || { edges: [], games: [], missing: true };
    state.juicyLoading = false;
    if (state.tab === "juicy") render();
  }).catch(() => { state.juicy = { edges: [], games: [], missing: true }; state.juicyLoading = false; if (state.tab === "juicy") render(); });
}

function jmEl(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

function jmOdds(p) { return p == null ? "" : (p > 0 ? "+" + p : String(p)); }

function jmPropText(e) {
  const p = e.prop || {};
  if (p.stat === "anytime_td") return "Anytime TD";
  return (e.under_only ? "UNDER " : "Over ") + p.line + " " + (p.label || p.stat);
}

function jmGameFor(e) {
  const id = e && e.game;
  const wk = ((state.data && state.data.games) || []).find(g => g.id === id);
  const mu = ((state.juicy && state.juicy.games) || []).find(g => g.id === id);
  if (wk && (wk.weather || wk.roof)) return wk;
  if (mu && (mu.weather || mu.roof)) return mu;
  return wk || mu || null;
}

function jmWxTime(w) {
  const stamp = w && (w.checked_at || (w.observed && w.observed.observed_at));
  if (!stamp) return "";
  const d = new Date(stamp);
  if (isNaN(d)) return "";
  const t = d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "America/Chicago" });
  const day = d.toLocaleDateString("en-US", { weekday: "short", timeZone: "America/Chicago" });
  const kind = (w.observed && w.observed.observed_at && !w.checked_at) ? "observed" : "forecast";
  return " (" + kind + " " + day + " " + t + " CT)";
}

function jmWxImpact(e) {
  const st = String(((e && e.prop) || {}).stat || "");
  if (/^pass|rec|reception/.test(st)) return "passing game";
  if (/rush/.test(st)) return "ball security and footing";
  if (/anytime_td/.test(st)) return "scoring";
  return "passing/kicking";
}

// Weather line under Injuries on every Juicy Matchup card (Nick, 12/18).
// Factor = wind >= 15 mph, precip chance >= 30% or wet, or temp <= 32F. Informational only.
function jmWeatherLine(e) {
  const g = jmGameFor(e);
  const row = jmEl("div", "jm-wx");
  if (!g) { row.classList.add("muted"); row.textContent = "Weather: not available yet"; return row; }
  const roof = String(g.roof || "").toLowerCase();
  const w = (g.weather && typeof g.weather === "object") ? g.weather : null;
  if (/dome|indoor|closed/.test(roof) || (g.dome === true && !w)) {
    row.classList.add("muted");
    row.textContent = "\ud83c\udfdf\ufe0f Weather: " + (/indoor/.test(roof) ? "Indoor (retractable roof)" : "Dome") + " \u2014 not a factor";
    return row;
  }
  if (/canopy/.test(roof) && !w) {
    row.classList.add("muted");
    row.textContent = "\ud83c\udfdf\ufe0f Weather: Covered stadium (canopy roof) \u2014 not a factor";
    return row;
  }
  if (!w) { row.classList.add("muted"); row.textContent = "Weather: forecast not available yet"; return row; }
  const num = v => (v == null || v === "" || isNaN(+v)) ? null : +v;
  const temp = num(w.temp_f);
  const winds = [num(w.wind_mph), num(w.wind_late_mph), num(w.wind_game_mph)].filter(v => v != null);
  const wind = winds.length ? Math.max(...winds) : num(g.wind_mph);
  const gust = [num(w.gust_mph), num(w.gust_late_mph)].filter(v => v != null);
  const gustMax = gust.length ? Math.max(...gust) : null;
  const pp = num(w.precip_probability);
  const wet = !!w.wet;
  const reasons = [];
  const bits = [];
  if (temp != null) bits.push(Math.round(temp) + "\u00b0F");
  if (wind != null) bits.push(Math.round(wind) + " mph wind" + (gustMax != null && gustMax > wind ? " (gusts " + Math.round(gustMax) + ")" : ""));
  if (wet) bits.push("wet conditions");
  else if (pp != null) bits.push(pp >= 30 ? Math.round(pp) + "% precip" : (pp > 0 ? Math.round(pp) + "% precip chance" : "dry"));
  if (wind != null && wind >= 15) reasons.push("wind");
  if (wet || (pp != null && pp >= 30)) reasons.push("precip");
  if (temp != null && temp <= 32) reasons.push("cold");
  const when = jmWxTime(w);
  if (!reasons.length) {
    row.classList.add("muted");
    row.textContent = "\u2600\ufe0f Weather: Not a factor" + (bits.length ? " \u2014 " + bits.join(", ") : "") + when;
    return row;
  }
  row.classList.add("factor");
  const why = [];
  if (reasons.includes("wind")) why.push("wind");
  if (reasons.includes("precip")) why.push("rain/snow");
  const impact = reasons.length === 1 && reasons[0] === "cold" ? "cold-weather handling" : jmWxImpact(e);
  row.textContent = "\u26a0\ufe0f Weather factor: " + bits.join(", ") + " \u2014 impacts " + impact + when;
  return row;
}

function jmCard(e) {
  const card = jmEl("article", "jm-card" + (e.under_only ? " under" : ""));
  card.id = "jm-" + (e.rank || 0);
  try { card.style.setProperty("--tc", club(e.team).primary); } catch (x) {}
  // 1) player
  const head = jmEl("div", "jm-head");
  const who = jmEl("div", "jm-who");
  const nameWrap = jmEl("strong", "jm-name");
  nameWrap.append(playerLink({ name: e.player, team: e.team, pos: e.pos, espn_id: e.espn_id }, e.team, "jm-plink"));
  who.append(nameWrap, jmEl("span", "jm-meta", e.team + " " + e.pos + " vs " + e.opp + (e.kickoff_ct ? " \u00b7 " + e.kickoff_ct : "")));
  const score = jmEl("div", "jm-score");
  score.append(jmEl("b", "", String(Math.round(e.score))), jmEl("small", "", "#" + e.rank));
  head.append(who, score);
  card.append(head);
  // 2) prop
  const p = e.prop || {};
  const prop = jmEl("div", "jm-prop");
  prop.append(jmEl("span", "jm-side" + (e.under_only ? " under" : ""), jmPropText(e)));
  prop.append(jmEl("span", "jm-price", (p.book || "") + " " + jmOdds(p.price)));
  (p.other || []).forEach(o => prop.append(jmEl("span", "jm-alt", o.book + " " + (p.stat === "anytime_td" ? "" : o.line + " ") + jmOdds(o.price))));
  if (e.under_only) prop.append(jmEl("span", "jm-flag", "UNDER ONLY \u2014 no over carries the edge"));
  if (p.no_price_edge) prop.append(jmEl("span", "jm-flag", "Matchup only \u2014 no sim edge at this price yet"));
  card.append(prop);
  if (e.flag) card.append(jmEl("div", "jm-q", "\u26a0\ufe0f " + e.flag));
  // 3) why
  card.append(jmEl("p", "jm-why", e.why || ""));
  // 4) details
  const list = jmEl("ul", "jm-facts");
  (e.factors || []).forEach(f => {
    const tier = f.rank_tier || (f.bet_rank != null ? (f.bet_rank <= 12 ? "good" : f.bet_rank <= 22 ? "mid" : "bad") : null);
    const li = jmEl("li", tier === "good" ? "good" : tier === "bad" ? "bad" : (f.good === true ? "good" : f.good === false ? "meh" : ""));
    li.append(jmEl("b", "", f.label));
    const valSpan = jmEl("span", "");
    const rawVal = " " + (f.value || "");
    const rkMatch = rawVal.match(/(\(\d+(?:st|nd|rd|th)\s+out\s+of\s+32\))/i);
    if (rkMatch && tier) {
      const idx = rawVal.indexOf(rkMatch[1]);
      valSpan.append(document.createTextNode(rawVal.slice(0, idx)));
      valSpan.append(jmEl("span", "jm-rk jm-rk-" + tier, rkMatch[1]));
      valSpan.append(document.createTextNode(rawVal.slice(idx + rkMatch[1].length)));
    } else {
      valSpan.textContent = rawVal;
    }
    li.append(valSpan);
    if (f.src) li.append(document.createTextNode(" "), jmEl("em", "", "· " + f.src));
    list.append(li);
  });
  card.append(list);
  const inj = e.injuries || [];
  const ib = jmEl("div", "jm-inj");
  ib.append(jmEl("b", "", "Injuries"));
  if (!inj.length) ib.append(jmEl("span", "jm-none", " No starters out on either side of this matchup."));
  inj.forEach(x => {
    const row = jmEl("div", "jm-irow");
    const tag = x.side === "player" ? "Player" : x.side === "opponent" ? e.opp + " D" : e.team + " cast";
    row.append(jmEl("span", "jm-ist " + (x.status === "out" ? "out" : "q"), x.status === "out" ? "OUT" : "Q"));
    row.append(jmEl("span", "", " " + x.name + " (" + x.pos + ", " + x.role + ", " + tag + ")" + (x.text ? " \u2014 " + x.text : "")));
    if (x.source) row.append(document.createTextNode(" "), jmEl("em", "", "· " + x.source));
    ib.append(row);
  });
  card.append(ib);
  card.append(jmWeatherLine(e));
  return card;
}

function renderJuicy(app) {
  khEnsureJuicy();
  const d = state.juicy;
  if (!d) { app.append(jmEl("p", "jm-load", "Loading Juicy Matchup\u2026")); return; }
  const wrap = jmEl("section", "jm");
  const intro = jmEl("div", "jm-intro");
  intro.append(jmEl("h2", "", "\ud83d\udd25 Juicy Matchup \u00b7 Week " + (d.week || (state.data && state.data.week) || "")));
  intro.append(jmEl("p", "", "Soft defenses, big roles, banged-up units. Ranked by matchup score (0\u2013100). Overs lead; an UNDER is flagged in red. Info only \u2014 it does not move the Bet of the Night, Nick's Notes or the War Room."));
  if (d.injuries_updated_ct) intro.append(jmEl("p", "jm-stamp", "Injury desk " + d.injuries_updated_ct + " \u00b7 " + (typeof formatUpdatedCt === "function" ? formatUpdatedCt(d.generated_at) : d.generated_at)));
  wrap.append(intro);
  if (d.missing || !(d.edges || []).length) {
    wrap.append(jmEl("p", "jm-load", "No Juicy Matchup file yet. It builds on the next publish run."));
    app.append(wrap);
    return;
  }
  const pos = state.juicyPos || "All";
  const filt = jmEl("div", "jm-pos");
  ["All", "QB", "RB", "WR", "TE"].forEach(k => {
    const b = jmEl("button", k === pos ? "on" : "", k);
    b.type = "button";
    b.onclick = () => { state.juicyPos = k; render(); window.scrollTo(0, 0); };
    filt.append(b);
  });
  wrap.append(filt);
  const edges = (d.edges || []).filter(e => pos === "All" || e.pos === pos);
  // Top 5 strip
  const top = jmEl("div", "jm-top");
  top.id = "jm-top5";
  top.append(jmEl("h3", "", "\ud83d\udd25 Top 5 " + (pos === "All" ? "this week" : pos + "s")));
  edges.slice(0, 5).forEach(e => {
    const b = jmEl("button", "jm-top-row" + (e.under_only ? " under" : ""));
    b.type = "button";
    b.append(jmEl("b", "", String(Math.round(e.score))), jmEl("span", "", e.player + " \u00b7 " + jmPropText(e)), jmEl("em", "", e.game.replace("@", " @ ")));
    b.onclick = () => { const el = document.getElementById("jm-" + e.rank); if (el) el.scrollIntoView({ block: "start" }); };
    top.append(b);
  });
  wrap.append(top);
  const games = (d.games || []).filter(g => edges.some(e => e.game === g.id));
  const bar = jmEl("nav", "jump-nav wr-jump jm-jump");
  bar.setAttribute("aria-label", "Jump to game");
  const mk = (label, fn, cls) => { const b = jmEl("button", cls || "", label); b.type = "button"; b.onclick = () => { fn(); bar.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); bar.scrollTo({ left: b.offsetLeft - (bar.clientWidth - b.offsetWidth) / 2, behavior: "smooth" }); }; bar.append(b); return b; };
  mk("\ud83d\udd25 Top 5", () => document.getElementById("jm-top5").scrollIntoView({ block: "start" }), "wr-night-chip");
  games.forEach((g, i) => mk(g.away + " @ " + g.home, () => { const el = document.getElementById("jm-g-" + i); if (el) el.scrollIntoView({ block: "start" }); }, "wr-game-chip"));
  mk("\u2191 Top", () => window.scrollTo({ top: 0, behavior: "smooth" }), "jump-top");
  games.forEach((g, i) => {
    const rows = edges.filter(e => e.game === g.id);
    const h = jmEl("div", "wr-game-head jm-game-head", "\ud83c\udfc8 " + g.away + " @ " + g.home + (g.kickoff_ct ? " \u00b7 " + g.kickoff_ct : "") + " \u00b7 O/U " + g.total + (g.spread_label ? " \u00b7 " + g.spread_label : ""));
    h.id = "jm-g-" + i;
    wrap.append(h);
    const grid = jmEl("div", "jm-grid");
    rows.forEach(e => grid.append(jmCard(e)));
    wrap.append(grid);
  });
  const foot = jmEl("footer", "jm-foot");
  foot.append(jmEl("b", "", "Where every number comes from"));
  Object.entries(d.sources || {}).forEach(([k, v]) => foot.append(jmEl("p", "", k.replace(/_/g, " ") + ": " + v)));
  foot.append(jmEl("p", "", "Risk: matchup scores rank spots, they do not guarantee a hit. Best price, right size, no chasing."));
  wrap.append(foot);
  app.append(bar);
  app.append(wrap);
}

/* ==== Slips postmortems (Nick, 12/16): every real slip Nick sends, graded and explained ==== */
function srMoney(n) { return n == null ? "—" : (n < 0 ? "-$" : "+$") + Math.abs(n).toFixed(2); }
function srEl(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function srMark(r) { return r === "win" ? "✓" : r === "loss" ? "✗" : r === "push" ? "=" : "…"; }
function srLeg(p, sub) {
  const box = srEl("div", "sr-leg " + (p.result || "") + (sub ? " sr-sub" : ""));
  const head = srEl("div", "sr-leg-head");
  head.append(srEl("span", "sr-mark", srMark(p.result)), srEl("span", "sr-leg-name", p.label));
  if (!p.parts && p.actual != null) head.append(srEl("span", "sr-actual", "actual " + (Number.isInteger(p.actual) ? p.actual : p.actual)));
  box.append(head);
  if (p.parts) p.parts.forEach(q => box.append(srLeg(q, true)));
  const why = srEl("ul", "sr-why");
  (p.why || []).forEach(w => { if (!p.parts || !/: (WIN|LOSS)$/.test(w)) why.append(srEl("li", null, w)); });
  if (why.children.length) box.append(why);
  const tags = (p.tags || []).filter(t => t !== "hit as expected");
  if (tags.length) {
    const row = srEl("div", "sr-tags");
    tags.forEach(t => row.append(srEl("span", "sr-tag" + (/miss|cut|flip|bad|injury|above/.test(t) ? " bad" : /beat the close|expected/.test(t) ? " good" : ""), t)));
    box.append(row);
  }
  return box;
}
function srSlip(s, open) {
  const d = document.createElement("details");
  d.className = "slip sr-slip " + ((s.summary && s.summary.result) || "");
  if (open) d.open = true;
  const sum = document.createElement("summary");
  const sm = s.summary || {};
  const top = srEl("div", "sr-slip-top");
  top.append(srEl("strong", null, s.label || s.id), srEl("span", "sr-res " + (sm.result || ""), String(sm.result || "pending").toUpperCase()));
  sum.append(top);
  const meta = [s.date, s.book, "$" + Number(s.charged || s.stake || 0).toFixed(2) + " charged", "to pay $" + Number(s.to_pay || 0).toFixed(2),
    (sm.legs_hit != null ? sm.legs_hit + "/" + sm.legs + " legs hit" : ""), sm.net != null ? "net " + srMoney(sm.net) : ""].filter(Boolean).join(" · ");
  sum.append(srEl("div", "meta", meta));
  sum.append(srEl("div", "sr-open-hint", "Tap for the postmortem"));
  d.append(sum);
  const body = srEl("div", "sr-body");
  if (sm.verdict) body.append(srEl("p", "sr-verdict", sm.verdict));
  if ((sm.process || []).length) {
    const row = srEl("div", "sr-tags");
    sm.process.forEach(t => row.append(srEl("span", "sr-tag " + (/bad/.test(t) ? "bad" : "good"), t)));
    body.append(row);
  }
  (s.legs || []).forEach(l => body.append(srLeg(l)));
  if ((s.lessons || []).length) {
    body.append(srEl("div", "sr-h", "Lessons from this slip"));
    const ul = srEl("ul", "sr-lessons");
    s.lessons.forEach(t => ul.append(srEl("li", null, t)));
    body.append(ul);
  }
  if (s.note) body.append(srEl("p", "meta", s.note));
  d.append(body);
  return d;
}
function renderSlipReviews(app) {
  const wrap = srEl("section", "sr-wrap");
  app.append(wrap);
  const draw = d => {
    wrap.innerHTML = "";
    if (!d || !(d.slips || []).length) {
      wrap.append(srEl("p", "meta", "No reviewed slips yet. Send Kong your slip and the postmortem lands here after the games are final."));
      return;
    }
    const a = d.aggregate || {};
    const panel = srEl("article", "slip sr-learn");
    panel.append(srEl("strong", "sr-title", "📚 What we're learning"));
    const k = srEl("div", "review-kpis sr-kpis");
    const rec = a.record || {};
    [["Record", (rec.win || 0) + "-" + (rec.loss || 0), a.settled + " settled slip" + (a.settled === 1 ? "" : "s")],
     ["Net", srMoney(a.net_dollars), (a.net_units > 0 ? "+" : "") + a.net_units + "u at $" + a.unit_dollars + "/u"],
     ["Leg hit rate", Math.round((a.leg_hit_pct || 0) * 100) + "%", a.legs_hit + " of " + a.legs + " legs"],
     ["CLV", a.clv_avg_pts == null ? "n/a" : (a.clv_avg_pts > 0 ? "+" : "") + a.clv_avg_pts + " pts", a.clv_n ? a.clv_n + " priced leg" + (a.clv_n === 1 ? "" : "s") : "no leg prices logged"]
    ].forEach(([kk, v, sub]) => {
      const t = srEl("div", "statcard");
      t.append(srEl("div", "k", kk), srEl("div", "v", v), srEl("div", "meta", sub));
      k.append(t);
    });
    panel.append(k);
    const ul = srEl("ul", "sr-lessons");
    (a.learning || []).forEach(t => ul.append(srEl("li", null, t)));
    panel.append(ul);
    wrap.append(panel);
    const pills = srEl("div", "sr-pills");
    const list = srEl("div", "sr-list");
    const slips = d.slips.slice().reverse();
    const show = id => {
      list.innerHTML = "";
      [...pills.children].forEach(b => b.classList.toggle("on", b.dataset.id === id));
      slips.filter(s => id === "all" || s.id === id).forEach(s => list.append(srSlip(s, id !== "all")));
    };
    if (slips.length > 1) {
      const all = srEl("button", "sr-pill on", "All slips");
      all.type = "button"; all.dataset.id = "all"; all.onclick = () => show("all");
      pills.append(all);
      slips.forEach(s => {
        const b = srEl("button", "sr-pill", (s.label || s.id).split(" · ")[0] + " · " + s.date.slice(5).replace("-", "/"));
        b.type = "button"; b.dataset.id = s.id; b.onclick = () => show(s.id);
        pills.append(b);
      });
      wrap.append(pills);
    }
    wrap.append(list);
    show("all");
    wrap.append(srEl("p", "meta sr-src", d.sources + " Built " + ctTime(d.built_at) + ". Analysis only."));
  };
  if (state.slipReviews !== undefined) { draw(state.slipReviews); return; }
  wrap.append(srEl("p", "meta", "Loading slip postmortems…"));
  if (!state.slipReviewsLoading) {
    state.slipReviewsLoading = true;
    fetch("data/slip_reviews.json", { cache: "no-store" }).then(r => r.ok ? r.json() : null).catch(() => null).then(j => {
      state.slipReviews = j; state.slipReviewsLoading = false;
      if (state.tab === "slip") render();
    });
  }
}


/* ==== Clickable player stats modal everywhere (Nick, 12/18) ==== */
function _khFindPlayerRecord(name, team) {
  const norm = String(name || "").trim().toLowerCase();
  const list = (state.data && state.data.players) || [];
  let hit = list.find(p => String(p.name || "").toLowerCase() === norm && (!team || p.team === team));
  if (!hit) hit = list.find(p => String(p.name || "").toLowerCase() === norm);
  return hit || null;
}

function _khFindSimPlayer(name, team) {
  const norm = String(name || "").trim().toLowerCase();
  const sim = state.sim || state.simModel;
  if (!sim) return null;
  for (const side of ["away", "home"]) {
    const arr = (sim[side] && sim[side].players) || [];
    const hit = arr.find(p => String(p.name || "").toLowerCase() === norm && (!team || !sim[side].team || sim[side].team === team));
    if (hit) return hit;
  }
  return null;
}

function _khClosePlayerModal() {
  const el = document.getElementById("kh-player-modal");
  if (el) el.remove();
}

function openPlayerModal(playerLike, team) {
  const name = typeof playerLike === "string" ? playerLike : (playerLike && playerLike.name) || "";
  if (!name) return;
  _khClosePlayerModal();

  const rec = _khFindPlayerRecord(name, team || (playerLike && playerLike.team));
  const simP = _khFindSimPlayer(name, team || (rec && rec.team));
  const tm = team || (rec && rec.team) || (playerLike && playerLike.team) || "";
  const pos = (rec && rec.pos) || (simP && simP.pos) || (playerLike && playerLike.pos) || "";
  const opp = (rec && rec.opp) || "";
  const espnId = (rec && rec.espn_id) || (playerLike && playerLike.espn_id) || null;
  const gm = rec && state.data && (state.data.games || []).find(g => g.id === rec.game);

  const backdrop = document.createElement("div");
  backdrop.id = "kh-player-modal";
  backdrop.className = "kh-pmodal-backdrop";
  backdrop.setAttribute("role", "dialog");
  backdrop.setAttribute("aria-modal", "true");
  backdrop.setAttribute("aria-label", name + " player stats");
  backdrop.onclick = (e) => { if (e.target === backdrop) _khClosePlayerModal(); };

  const card = document.createElement("div");
  card.className = "kh-pmodal-card";
  try { if (tm) card.style.setProperty("--tc", club(tm).primary); } catch (e) {}

  // Header
  const hdr = document.createElement("div");
  hdr.className = "kh-pmodal-head";
  const who = document.createElement("div");
  who.className = "kh-pmodal-who";
  try { who.append(avatarEl({ name, team: tm, espn_id: espnId }, "md")); } catch (e) {}
  const titleWrap = document.createElement("div");
  const h2 = document.createElement("h3");
  h2.textContent = name;
  const sub = document.createElement("div");
  sub.className = "kh-pmodal-sub";
  sub.textContent = [tm, pos, opp ? "vs " + opp : "", gm && gm.kickoff_ct ? gm.kickoff_ct : ""].filter(Boolean).join(" · ");
  titleWrap.append(h2, sub);
  if (rec && rec.injury_status && String(rec.injury_status).toLowerCase() !== "active") {
    const inj = document.createElement("div");
    inj.className = "kh-pmodal-inj";
    inj.textContent = String(rec.injury_status).toUpperCase() + (rec.injury_note ? " — " + rec.injury_note : "");
    titleWrap.append(inj);
  }
  who.append(titleWrap);
  const closeBtn = document.createElement("button");
  closeBtn.type = "button";
  closeBtn.className = "kh-pmodal-close";
  closeBtn.setAttribute("aria-label", "Close");
  closeBtn.textContent = "×";
  closeBtn.onclick = _khClosePlayerModal;
  hdr.append(who, closeBtn);
  card.append(hdr);

  // 1) Sim Projections (with QB C/ATT always shown!)
  const st = (rec && rec.stats) || {};
  const meanOf = (k) => (st[k] && st[k].mean != null ? Number(st[k].mean) : null);
  const projItems = [];
  if (pos === "QB") {
    const cmp = simP && simP.comp != null ? Number(simP.comp) : meanOf("completions");
    const att = simP && simP.att != null ? Number(simP.att) : meanOf("pass_att");
    if (cmp != null && att != null) {
      const pct = att > 0 ? " (" + Math.round((cmp / att) * 1000) / 10 + "%)" : "";
      projItems.push(["C/ATT", cmp.toFixed(1) + " / " + att.toFixed(1) + pct]);
    }
    const pyd = simP && simP.passYds != null ? Number(simP.passYds) : meanOf("pass_yds");
    if (pyd != null) projItems.push(["Pass Yds", pyd.toFixed(1)]);
    const ptd = simP && simP.passTd != null ? Number(simP.passTd) : meanOf("pass_td");
    if (ptd != null) projItems.push(["Pass TD", ptd.toFixed(2)]);
    const ints = simP && simP.ints != null ? Number(simP.ints) : meanOf("interceptions");
    if (ints != null) projItems.push(["INT", ints.toFixed(2)]);
    const rcar = simP && simP.carries != null ? Number(simP.carries) : meanOf("rush_att");
    const ryd = simP && simP.rushYds != null ? Number(simP.rushYds) : meanOf("rush_yds");
    if (ryd != null) projItems.push(["Rush", (rcar != null ? rcar.toFixed(1) + " car · " : "") + ryd.toFixed(1) + " yds"]);
  } else {
    const car = simP && simP.carries != null ? Number(simP.carries) : (rec && rec.proj_carries != null ? Number(rec.proj_carries) : meanOf("rush_att"));
    const ryd = simP && simP.rushYds != null ? Number(simP.rushYds) : meanOf("rush_yds");
    if ((car != null && car >= 0.5) || (ryd != null && ryd >= 3)) {
      projItems.push(["Rushing", (car != null ? car.toFixed(1) + " car · " : "") + (ryd != null ? ryd.toFixed(1) + " yds" : "")]);
    }
    const tgts = simP && simP.targets != null ? Number(simP.targets) : (rec && rec.proj_targets != null ? Number(rec.proj_targets) : null);
    const recs = simP && simP.rec != null ? Number(simP.rec) : meanOf("receptions");
    const recY = simP && simP.recYds != null ? Number(simP.recYds) : meanOf("rec_yds");
    if ((tgts != null && tgts >= 0.5) || recs != null) {
      projItems.push(["Receiving", (tgts != null ? tgts.toFixed(1) + " tgt · " : "") + (recs != null ? recs.toFixed(1) + " rec · " : "") + (recY != null ? recY.toFixed(1) + " yds" : "")]);
    }
    const rr = meanOf("rush_rec_yds");
    if (rr != null && pos === "RB") projItems.push(["Rush+Rec", rr.toFixed(1) + " yds"]);
    const atd = meanOf("anytime_td");
    if (atd != null) projItems.push(["Anytime TD", Math.round(atd * 1000) / 10 + "%"]);
  }

  if (projItems.length) {
    const sec = document.createElement("div");
    sec.className = "kh-pmodal-sec";
    const sh = document.createElement("h4");
    sh.textContent = simP ? "Live Sim Projections" : "Model Sim Projections";
    const grid = document.createElement("div");
    grid.className = "kh-pmodal-grid";
    projItems.forEach(([k, v]) => {
      const box = document.createElement("div");
      box.className = "kh-pmodal-stat";
      const kl = document.createElement("span");
      kl.textContent = k;
      const vl = document.createElement("strong");
      vl.textContent = v;
      box.append(kl, vl);
      grid.append(box);
    });
    sec.append(sh, grid);
    card.append(sec);
  }

  // 2) Season vs Last 3 Games (L3)
  const l3Rows = [];
  if (rec) {
    if (rec.snap_pct_szn != null || rec.snap_pct_l3 != null) {
      l3Rows.push(["Snaps", (rec.snap_pct_szn != null ? Math.round(rec.snap_pct_szn * 100) + "% szn" : "—") + " · " + (rec.snap_pct_l3 != null ? Math.round(rec.snap_pct_l3 * 100) + "% L3" : "—")]);
    }
    if (rec.role_carries != null && (pos === "RB" || rec.role_carries >= 1)) {
      l3Rows.push(["Carries (L3)", Number(rec.role_carries).toFixed(1) + " /g (proj " + Number(rec.proj_carries || 0).toFixed(1) + ")"]);
    }
    if (rec.role_targets != null && pos !== "QB") {
      l3Rows.push(["Targets (L3)", Number(rec.role_targets).toFixed(1) + " /g (proj " + Number(rec.proj_targets || 0).toFixed(1) + ")"]);
    }
    const tr = rec.trend || {};
    if (tr.cpoe && tr.cpoe.szn != null && tr.cpoe.l3 != null) {
      l3Rows.push(["CPOE", (tr.cpoe.szn >= 0 ? "+" : "") + Number(tr.cpoe.szn).toFixed(1) + "% szn · " + (tr.cpoe.l3 >= 0 ? "+" : "") + Number(tr.cpoe.l3).toFixed(1) + "% L3"]);
    }
    if (tr.air && tr.air.szn != null && tr.air.l3 != null) {
      l3Rows.push(["Air Yds", Number(tr.air.szn).toFixed(1) + " szn · " + Number(tr.air.l3).toFixed(1) + " L3"]);
    }
    if (tr.ttt && tr.ttt.szn != null && tr.ttt.l3 != null) {
      l3Rows.push(["Time to Throw", Number(tr.ttt.szn).toFixed(2) + "s szn · " + Number(tr.ttt.l3).toFixed(2) + "s L3"]);
    }
    if (tr.ryoe && tr.ryoe.szn != null && tr.ryoe.l3 != null) {
      l3Rows.push(["RYOE", (tr.ryoe.szn >= 0 ? "+" : "") + Number(tr.ryoe.szn).toFixed(2) + " szn · " + (tr.ryoe.l3 >= 0 ? "+" : "") + Number(tr.ryoe.l3).toFixed(2) + " L3"]);
    }
  }
  if (l3Rows.length) {
    const sec = document.createElement("div");
    sec.className = "kh-pmodal-sec";
    const sh = document.createElement("h4");
    sh.textContent = "Season vs Last 3 Games";
    const grid = document.createElement("div");
    grid.className = "kh-pmodal-grid";
    l3Rows.forEach(([k, v]) => {
      const box = document.createElement("div");
      box.className = "kh-pmodal-stat";
      const kl = document.createElement("span");
      kl.textContent = k;
      const vl = document.createElement("strong");
      vl.textContent = v;
      box.append(kl, vl);
      grid.append(box);
    });
    sec.append(sh, grid);
    card.append(sec);
  }

  // 3) Active Props
  const propRows = [];
  Object.entries(st).forEach(([statKey, blk]) => {
    if (!blk || (blk.line == null && statKey !== "anytime_td")) return;
    if (blk.over == null && blk.under == null && !(blk.books && Object.keys(blk.books).length)) return;
    const label = STAT_MARKET_LABEL[statKey] || statKey.replace(/_/g, " ");
    const bestO = bookPriceFor(blk, statKey, "over");
    const bestU = statKey === "anytime_td" ? null : bookPriceFor(blk, statKey, "under");
    const mean = blk.mean != null ? Number(blk.mean) : null;
    propRows.push({ label, statKey, line: blk.line, mean, bestO, bestU });
  });
  if (propRows.length) {
    const sec = document.createElement("div");
    sec.className = "kh-pmodal-sec";
    const sh = document.createElement("h4");
    sh.textContent = "Active Props";
    const ul = document.createElement("ul");
    ul.className = "kh-pmodal-list";
    propRows.forEach(pr => {
      const li = document.createElement("li");
      const left = document.createElement("strong");
      left.textContent = pr.statKey === "anytime_td" ? "Anytime TD" : (pr.label + " " + pr.line);
      const mid = document.createElement("span");
      mid.textContent = pr.mean != null ? ("sim " + (pr.statKey === "anytime_td" ? Math.round(pr.mean * 100) + "%" : pr.mean.toFixed(1))) : "";
      const right = document.createElement("em");
      const parts = [];
      if (pr.bestO) parts.push((pr.statKey === "anytime_td" ? "Yes " : "O ") + jmOdds(pr.bestO.price) + " " + pr.bestO.book);
      if (pr.bestU) parts.push("U " + jmOdds(pr.bestU.price) + " " + pr.bestU.book);
      right.textContent = parts.join(" · ");
      li.append(left, mid, right);
      ul.append(li);
    });
    sec.append(sh, ul);
    card.append(sec);
  }

  // 4) Matchup Info (Juicy Matchup factors or DvP)
  const jmEdge = state.juicy && (state.juicy.edges || []).find(e => String(e.player || "").toLowerCase() === name.toLowerCase());
  if (jmEdge && (jmEdge.factors || []).length) {
    const sec = document.createElement("div");
    sec.className = "kh-pmodal-sec";
    const sh = document.createElement("h4");
    sh.textContent = "Matchup Edge · Score " + Math.round(jmEdge.score) + " (#" + jmEdge.rank + ")";
    const ul = document.createElement("ul");
    ul.className = "jm-facts";
    jmEdge.factors.slice(0, 5).forEach(f => {
      const tier = f.rank_tier || (f.bet_rank != null ? (f.bet_rank <= 12 ? "good" : f.bet_rank <= 22 ? "mid" : "bad") : null);
      const li = jmEl("li", tier === "good" ? "good" : tier === "bad" ? "bad" : "");
      li.append(jmEl("b", "", f.label), jmEl("span", "", " " + f.value));
      ul.append(li);
    });
    sec.append(sh, ul);
    card.append(sec);
  } else if (rec && rec.dvp && rec.dvp.ypg != null) {
    const sec = document.createElement("div");
    sec.className = "kh-pmodal-sec";
    const sh = document.createElement("h4");
    sh.textContent = "Matchup";
    const p = document.createElement("p");
    p.className = "hint";
    p.textContent = opp + " allows " + rec.dvp.ypg + " yds/g vs " + pos + (rec.dvp.rank ? " (" + rec.dvp.rank + " of 32)" : "");
    sec.append(sh, p);
    card.append(sec);
  }

  // Footer: Full Season Dossier button
  const foot = document.createElement("div");
  foot.className = "kh-pmodal-foot";
  const dossierBtn = document.createElement("button");
  dossierBtn.type = "button";
  dossierBtn.className = "kh-pmodal-btn";
  dossierBtn.textContent = "Full season stats & game log →";
  dossierBtn.onclick = () => {
    _khClosePlayerModal();
    openPlayerDossier({ name, team: tm, pos, espn_id: espnId }, tm);
  };
  foot.append(dossierBtn);
  card.append(foot);

  backdrop.append(card);
  document.body.append(backdrop);
}

window.addEventListener("keydown", (e) => { if (e.key === "Escape") _khClosePlayerModal(); });

function linkifyPlayerNames(root) {
  if (!root || !state.data || !(state.data.players || []).length) return;
  const byName = new Map();
  const names = [];
  for (const p of state.data.players) {
    if (!p || !p.name || p.name.length < 5) continue;
    const key = p.name.trim();
    if (!byName.has(key)) {
      byName.set(key, p);
      names.push(key);
    }
  }
  if (!names.length) return;
  names.sort((a, b) => b.length - a.length);
  const esc = s => s.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/[{}]/g, "\\$&");
  const re = new RegExp("\\b(" + names.map(esc).join("|") + ")\\b", "g");

  const skipTags = new Set(["BUTTON", "A", "INPUT", "SELECT", "TEXTAREA", "SCRIPT", "STYLE", "OPTION"]);
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      if (!node.nodeValue || node.nodeValue.trim().length < 5) return NodeFilter.FILTER_REJECT;
      let cur = node.parentElement;
      while (cur && cur !== root) {
        if (skipTags.has(cur.tagName) || cur.classList.contains("player-link")) return NodeFilter.FILTER_REJECT;
        cur = cur.parentElement;
      }
      return NodeFilter.FILTER_ACCEPT;
    }
  });
  const nodes = [];
  let n;
  while ((n = walker.nextNode())) nodes.push(n);
  for (const txt of nodes) {
    const val = txt.nodeValue;
    re.lastIndex = 0;
    if (!re.test(val)) continue;
    re.lastIndex = 0;
    const frag = document.createDocumentFragment();
    let last = 0, m;
    while ((m = re.exec(val)) !== null) {
      if (m.index > last) frag.append(document.createTextNode(val.slice(last, m.index)));
      const p = byName.get(m[1]);
      if (p) {
        frag.append(playerLink(p, p.team, "kh-auto-plink"));
      } else {
        frag.append(document.createTextNode(m[1]));
      }
      last = m.index + m[0].length;
    }
    if (last < val.length) frag.append(document.createTextNode(val.slice(last)));
    if (txt.parentNode) txt.parentNode.replaceChild(frag, txt);
  }
}

// ==== Last Meeting: box score of the two teams' most recent meeting within 12 months (Nick, 12/24). data/lastmeeting.json ====
function khEnsureLastMeeting() {
  if (state.lastMeeting || state.lastMeetingLoading) return;
  state.lastMeetingLoading = true;
  fetch("data/lastmeeting.json", { cache: "no-store" }).then(res => res.ok ? res.json() : null).then(data => {
    state.lastMeeting = data || { games: {}, missing: true };
    state.lastMeetingLoading = false;
    if (state.tab === "match" && state.matchPane === "last") render();
  }).catch(() => { state.lastMeeting = { games: {}, missing: true }; state.lastMeetingLoading = false; if (state.tab === "match" && state.matchPane === "last") render(); });
}

function lmEl(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text != null) el.textContent = text;
  return el;
}

function lmDateCt(utc) {
  const d = new Date(utc);
  if (isNaN(d)) return "";
  return d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric", timeZone: "America/Chicago" })
    + " · " + d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "America/Chicago" }) + " CT";
}

function lmFind(game) {
  const d = state.lastMeeting;
  if (!d || !d.games) return null;
  if (d.games[game.id]) return d.games[game.id];
  const pair = [game.away, game.home].sort().join("|");
  const hit = Object.values(d.games).find(g => [g.away, g.home].sort().join("|") === pair);
  return hit || null;
}

function lmTable(headers, rows, cls) {
  const wrap = lmEl("div", "lm-scroll");
  const t = lmEl("table", "box lm-table" + (cls ? " " + cls : ""));
  const thead = lmEl("thead");
  const hr = lmEl("tr");
  headers.forEach((h, i) => { const th = lmEl("th", i === 0 ? "lm-l" : "", h); hr.append(th); });
  thead.append(hr);
  t.append(thead);
  const tb = lmEl("tbody");
  rows.forEach(r => {
    const tr = lmEl("tr", r.cls || "");
    r.cells.forEach((c, i) => { const td = lmEl("td", i === 0 ? "lm-l" : "", c == null ? "—" : String(c)); tr.append(td); });
    tb.append(tr);
  });
  t.append(tb);
  wrap.append(t);
  return wrap;
}

function lmWeatherText(w) {
  if (!w) return "Weather: not available";
  if (w.dome) return "🏟 " + (w.label || "Dome") + " — weather not a factor";
  const bits = [];
  if (w.temp_f != null) bits.push(w.temp_f + "°F");
  if (w.wind_mph != null) bits.push("wind " + w.wind_mph + " mph" + (w.gust_mph != null ? " (gusts " + w.gust_mph + ")" : ""));
  if (w.conditions) bits.push(w.conditions);
  if (w.precip_in_game != null) bits.push(w.precip_in_game > 0 ? "precip " + Number(w.precip_in_game).toFixed(2) + " in during the game" : "no precipitation");
  if (w.roof_note) bits.push(w.roof_note);
  return "🌤 " + (bits.length ? bits.join(" · ") : "Weather: not available");
}

function lmTeamBlock(m, team) {
  const p = (m.players || {})[team] || {};
  const card = lmEl("article", "slip lm-card");
  card.style.setProperty("--tc", club(team).primary);
  const h = lmEl("h3", "lm-team");
  h.append(logoEl(team, ""), document.createTextNode(team + " player stats"));
  card.append(h);
  if ((p.passing || []).length) {
    card.append(lmEl("h4", "", "Passing"));
    card.append(lmTable(["QB", "C/ATT", "YDS", "TD", "INT", "SACKS", "RTG"], p.passing.map(r => ({ cells: [r.name, r.c_att, r.yds, r.td, r.int, r.sacks, r.rating] }))));
  }
  if ((p.rushing || []).length) {
    card.append(lmEl("h4", "", "Rushing"));
    card.append(lmTable(["Player", "CAR", "YDS", "TD", "LONG"], p.rushing.map(r => ({ cells: [(r.pos ? r.pos + " " : "") + r.name, r.car, r.yds, r.td, r.long] }))));
  }
  if ((p.receiving || []).length) {
    card.append(lmEl("h4", "", "Receiving"));
    card.append(lmTable(["Player", "REC", "TGT", "YDS", "TD"], p.receiving.map(r => ({ cells: [(r.pos ? r.pos + " " : "") + r.name, r.rec, r.tgt, r.yds, r.td] }))));
  }
  return card;
}

function lmDidNotPlayBlock(m) {
  const card = lmEl("article", "slip lm-card");
  card.append(lmEl("h3", "", "\ud83d\udeab Didn't Play"));
  const teams = [m.away, m.home];
  const grid = lmEl("div", "lm-inj-grid");
  teams.forEach(team => {
    const col = lmEl("div", "lm-inj-col");
    const th = lmEl("h4", "lm-team");
    th.append(logoEl(team, ""), document.createTextNode(team));
    col.append(th);
    const list = ((m.did_not_play || {})[team]) || [];
    if (!list.length) { col.append(lmEl("p", "lm-muted", "No players listed as missing this game")); grid.append(col); return; }
    col.append(lmTable(["Didn't play", "Pos", "Subbed by"], list.map(x => ({ cells: [x.name, x.pos || "\u2014", x.sub || "\u2014"] })), "lm-dnp"));
    grid.append(col);
  });
  card.append(grid);
  card.append(lmEl("p", "lm-muted", "Game-day inactives plus injury-report players who played 0 snaps. Subbed by = next player on the depth chart at that spot who played, when the missing player was the top available player there; \u2014 = no sub identified from the data."));
  return card;
}

function lmInjuryBlock(m) {
  if (m && m.did_not_play) return lmDidNotPlayBlock(m);
  const card = lmEl("article", "slip lm-card");
  card.append(lmEl("h3", "", "🚑 Injuries & inactives for that game"));
  const teams = [m.away, m.home];
  const grid = lmEl("div", "lm-inj-grid");
  teams.forEach(team => {
    const col = lmEl("div", "lm-inj-col");
    const th = lmEl("h4", "lm-team");
    th.append(logoEl(team, ""), document.createTextNode(team));
    col.append(th);
    const inj = ((m.injury_report || {})[team]) || [];
    col.append(lmEl("div", "lm-sub", "Injury report (game status)"));
    if (!inj.length) col.append(lmEl("p", "lm-muted", "No Out / Doubtful / Questionable listed"));
    inj.forEach(x => {
      const row = lmEl("div", "lm-inj " + String(x.status || "").toLowerCase());
      row.append(lmEl("b", "", x.status || ""), document.createTextNode(" " + x.name + (x.pos ? " (" + x.pos + ")" : "") + (x.injury ? " · " + x.injury : "")));
      col.append(row);
    });
    const ina = ((m.inactives || {})[team]) || [];
    col.append(lmEl("div", "lm-sub", "Inactives (" + ina.length + ")"));
    if (!ina.length) col.append(lmEl("p", "lm-muted", "Inactive list not available"));
    else col.append(lmEl("p", "lm-ina", ina.map(x => x.name + (x.pos ? " (" + x.pos + ")" : "")).join(", ")));
    grid.append(col);
  });
  card.append(grid);
  return card;
}

function renderLastMeeting(app, game) {
  khEnsureLastMeeting();
  const wrap = lmEl("section", "lm");
  const d = state.lastMeeting;
  if (!d) { wrap.append(lmEl("p", "lm-muted", "Loading Last Meeting…")); app.append(wrap); return; }
  const head = lmEl("div", "lm-head");
  head.append(lmEl("h2", "", "📅 Last Meeting · " + game.away + " @ " + game.home));
  head.append(lmEl("p", "", "Box score from the last time these two teams played, within 12 months of this kickoff. Regular season or playoffs. Info only."));
  wrap.append(head);
  const e = lmFind(game);
  if (d.missing || !e) {
    wrap.append(lmEl("p", "lm-none", "Last Meeting data is not posted for this game yet."));
    app.append(wrap);
    return;
  }
  if (!e.found || !e.meeting) {
    wrap.append(lmEl("p", "lm-none", "No meeting in the last 12 months"));
    app.append(wrap);
    return;
  }
  const m = e.meeting;
  const sb = lmEl("article", "slip lm-card lm-score");
  const a = club(m.away), h = club(m.home);
  sb.style.background = "linear-gradient(90deg, " + a.primary + "cc 0%, " + a.primary + "cc 46%, " + h.primary + "cc 54%, " + h.primary + "cc 100%)";
  const line = lmEl("div", "lm-final");
  const la = lmEl("span", "lm-side"); la.append(logoEl(m.away, "lg"), document.createTextNode(m.away + " " + m.away_score));
  const lh = lmEl("span", "lm-side right"); lh.append(document.createTextNode(m.home_score + " " + m.home), logoEl(m.home, "lg"));
  line.append(la, lmEl("span", "lm-dash", "FINAL"), lh);
  sb.append(line);
  const meta = [lmDateCt(m.date_utc), m.round, m.venue ? (m.venue + (m.venue_city ? ", " + m.venue_city : "")) : null, m.neutral_site ? "neutral site" : null].filter(Boolean).join(" · ");
  sb.append(lmEl("div", "lm-meta", meta));
  const periods = m.periods || ["1", "2", "3", "4"];
  const ls = m.linescore || { away: [], home: [] };
  sb.append(lmTable(["Team"].concat(periods, ["F"]), [
    { cells: [m.away].concat(periods.map((_, i) => ls.away[i]), [m.away_score]) },
    { cells: [m.home].concat(periods.map((_, i) => ls.home[i]), [m.home_score]) },
  ], "lm-lines"));
  wrap.append(sb);

  const wx = lmEl("article", "slip lm-card lm-wx");
  wx.append(lmEl("h3", "", "Game-day weather"));
  wx.append(lmEl("p", "", lmWeatherText(m.weather)));
  const srcs = m.weather ? [m.weather.temp_wind_source, m.weather.precip_source].filter(Boolean) : [];
  if (srcs.length) wx.append(lmEl("p", "lm-muted", "Source: " + [...new Set(srcs)].join("; ")));
  wrap.append(wx);

  const ts = m.team_stats || {};
  const A = ts[m.away] || {}, H = ts[m.home] || {};
  const statRows = [
    ["Total yards", "total_yards"], ["Plays", "plays"], ["Yards per play", "yards_per_play"],
    ["Net passing yards", "net_passing_yards"], ["Comp/Att", "comp_att"], ["Sacks-yards lost", "sacks_yards_lost"],
    ["Rushing yards", "rushing_yards"], ["Rushing attempts", "rushing_attempts"], ["First downs", "first_downs"],
    ["3rd down", "third_down"], ["Turnovers", "turnovers"], ["Penalties", "penalties"], ["Time of possession", "possession"],
  ].filter(([, key]) => A[key] != null || H[key] != null).map(([label, key]) => ({ cells: [label, A[key], H[key]] }));
  if (statRows.length) {
    const tc = lmEl("article", "slip lm-card");
    tc.append(lmEl("h3", "", "Team stats"));
    tc.append(lmTable(["Stat", m.away, m.home], statRows, "lm-teamstats"));
    wrap.append(tc);
  }
  const pg = lmEl("div", "lm-players");
  pg.append(lmTeamBlock(m, m.away), lmTeamBlock(m, m.home));
  wrap.append(pg);
  wrap.append(lmInjuryBlock(m));
  const foot = lmEl("p", "lm-muted lm-src");
  const s = m.sources || {};
  foot.textContent = "Sources: " + [s.box_score, s.injuries, s.inactives].filter(Boolean).join(" · ");
  wrap.append(foot);
  app.append(wrap);
}

// ==== War Room Consensus: weekly 5-leg prop parlay the personas agree on (Nick, 12/25). data/consensus.json ====
// Drops Thursdays 6:00 PM CT from .github/workflows/consensus.yml. Rendered at the top of the War Room tab.
const WRC_PERSONA_ICON = { "The Professor": "\ud83c\udf93", "Big Buck Hunter": "\ud83c\udff9", "The Actuary": "\ud83e\uddee", "The Coordinator": "\ud83c\udfc8", "Nick's Notes": "\ud83e\udde0", "KONG": "\ud83e\udd8d" };

function wrcEl(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

function wrcOdds(p) {
  if (p == null || isNaN(p)) return "n/a";
  p = Math.round(p);
  return p > 0 ? "+" + p : String(p);
}

// Sim button sound (Nick, 12/26): original Mr. DNA line "Bingo, Dino DNA!" from the Jurassic Park lesson, ~2:17.8-2:20.8.
// Embedded as base64 so it ships inside app.js (text-only deploys).
const DINO_DNA_CLIP = "data:audio/mp4;base64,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";

function playDinoDna() {
  try {
    if (!state.dinoAudio) {
      state.dinoAudio = new Audio(DINO_DNA_CLIP);
      state.dinoAudio.preload = "auto";
    }
    const a = state.dinoAudio;
    try { a.pause(); } catch (e) {}
    try { a.currentTime = 0; } catch (e) {}
    const pr = a.play();
    if (pr && pr.catch) pr.catch(() => {});
    window.__dinoPlays = (window.__dinoPlays || 0) + 1;
  } catch (e) {}
}

function wrcShout(btn) {
  const fallback = () => {
    try {
      if (!("speechSynthesis" in window)) return;
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance("It's freakin' war in here!");
      u.rate = 1.05; u.pitch = 0.7; u.volume = 1;
      window.speechSynthesis.speak(u);
    } catch (e) {}
  };
  try {
    if (!state.wrcAudio) state.wrcAudio = new Audio(WRC_SHOUT);
    const a = state.wrcAudio;
    a.currentTime = 0;
    const pr = a.play();
    if (pr && pr.catch) pr.catch(fallback);
  } catch (e) { fallback(); }
  if (btn) {
    btn.classList.remove("wrc-shake");
    void btn.offsetWidth;
    btn.classList.add("wrc-shake");
  }
}

// War Room sound autoplay (Nick, 12/26): the shout plays once every time the War Room tab is opened
// (nav tab, Home cards, Back). render() runs synchronously inside the tap, so play() starts inside the
// iPhone/iPad user gesture. Background rerenders and data refreshes stay on the same tab and never replay.
let wrcSeenTab = null;
let wrcRetryArmed = false;
function wrcTabWatch() {
  const prev = wrcSeenTab;
  wrcSeenTab = state.tab;
  if (state.tab === "warroom" && prev !== "warroom") wrcAutoShout();
  else if (state.tab !== "warroom") wrcRetryArmed = false;
}
function wrcAutoShout() {
  try {
    if (!state.wrcAudio) {
      state.wrcAudio = new Audio(WRC_SHOUT);
      state.wrcAudio.preload = "auto";
    }
    const a = state.wrcAudio;
    try { a.pause(); } catch (e) {}
    try { a.currentTime = 0; } catch (e) {}
    const pr = a.play();
    window.__wrcAutoPlays = (window.__wrcAutoPlays || 0) + 1;
    if (pr && pr.catch) pr.catch(() => wrcArmRetry());
  } catch (e) { wrcArmRetry(); }
}
// Opened straight into the War Room with no tap yet (autoplay blocked): play on the first touch instead.
function wrcArmRetry() {
  if (wrcRetryArmed || state.tab !== "warroom") return;
  wrcRetryArmed = true;
  const evs = ["pointerdown", "touchend", "click", "keydown"];
  const off = () => evs.forEach(t => document.removeEventListener(t, go, true));
  function go() {
    if (!wrcRetryArmed) return;
    wrcRetryArmed = false;
    off();
    if (state.tab === "warroom") wrcAutoShout();
  }
  evs.forEach(t => document.addEventListener(t, go, true));
}

function wrcSection() {
  const wrap = wrcEl("section", "wrc");
  wrap.id = "wrc-consensus";
  if (!state.consensus && !state.consensusLoading && !state.consensusTried) {
    state.consensusLoading = true;
    fetch("data/consensus.json", { cache: "no-store" }).then(r => r.ok ? r.json() : null).then(d => {
      state.consensus = d; state.consensusLoading = false; state.consensusTried = true;
      if (state.tab === "warroom") render();
    }).catch(() => { state.consensusLoading = false; state.consensusTried = true; });
  }
  const hero = wrcEl("div", "wrc-hero");
  const img = wrcEl("img", "wrc-img");
  img.src = WRC_IMG;
  img.alt = "Two bulls in football helmets butting heads in the War Room";
  img.loading = "lazy";
  hero.append(img);
  const cap = wrcEl("div", "wrc-caption");
  cap.append(wrcEl("span", "wrc-kicker", "\u2694\ufe0f WAR ROOM CONSENSUS \u2694\ufe0f"));
  cap.append(wrcEl("strong", "wrc-shout", "IT'S FREAKIN WAR IN HERE!"));
  hero.append(cap);
  wrap.append(hero);

  const bar = wrcEl("div", "wrc-bar");
  bar.append(wrcEl("span", "wrc-next", "Next drop: Thursdays 6:00 PM CT"));
  wrap.append(bar);

  const d = state.consensus;
  if (!d) {
    wrap.append(wrcEl("p", "wrc-muted", state.consensusTried ? "The consensus parlay posts at the next Thursday 6:00 PM CT drop." : "Loading the War Room Consensus\u2026"));
    return wrap;
  }
  const meta = wrcEl("div", "wrc-meta");
  if (d.preview) meta.append(wrcEl("span", "wrc-preview", d.label || "Preview: built from today's slate"));
  else if (d.label) meta.append(wrcEl("span", "wrc-label", d.label));
  if (d.generated_at_ct) meta.append(wrcEl("span", "wrc-built", "Built " + d.generated_at_ct));
  wrap.append(meta);

  const legs = d.legs || [];
  const ol = wrcEl("ol", "wrc-legs");
  legs.forEach((l, i) => {
    const li = wrcEl("li", "wrc-leg" + (l.under ? " wrc-under" : ""));
    const top = wrcEl("div", "wrc-leg-top");
    top.append(wrcEl("span", "wrc-num", String(i + 1)));
    const name = wrcEl("div", "wrc-leg-name");
    const pn = wrcEl("strong", "", l.player || "");
    name.append(pn);
    const mk = wrcEl("span", "wrc-market", l.market || "");
    name.append(mk);
    if (l.under) name.append(wrcEl("span", "wrc-under-tag", "UNDER"));
    top.append(name);
    const px = wrcEl("div", "wrc-price");
    px.append(wrcEl("strong", "", wrcOdds(l.odds)));
    px.append(wrcEl("span", "", l.book || ""));
    top.append(px);
    li.append(top);
    const sub = wrcEl("div", "wrc-sub", [l.game ? l.game.replace("@", " @ ") : "", l.kickoff_ct || ""].filter(Boolean).join(" \u00b7 "));
    li.append(sub);
    const badges = wrcEl("div", "wrc-badges");
    (l.personas || []).forEach(p => badges.append(wrcEl("span", "wrc-badge", (WRC_PERSONA_ICON[p] || "") + " " + p)));
    if (l.kong_backs) badges.append(wrcEl("span", "wrc-badge wrc-kong", "\ud83e\udd8d KONG"));
    li.append(badges);
    if (l.why) li.append(wrcEl("p", "wrc-why", l.why));
    if ((l.books || []).length) {
      const txt = l.books.map(b => b.book + " " + (b.line != null && l.stat !== "anytime_td" ? b.line + " " : "") + wrcOdds(b.price)).join("  \u00b7  ");
      li.append(wrcEl("p", "wrc-shop", "Line shop: " + txt));
    }
    ol.append(li);
  });
  wrap.append(ol);

  const tot = wrcEl("div", "wrc-total");
  tot.append(wrcEl("span", "", legs.length + "-leg consensus parlay"));
  tot.append(wrcEl("strong", "", d.combined_odds_label || wrcOdds(d.combined_odds)));
  wrap.append(tot);
  if (d.model_joint_p != null) wrap.append(wrcEl("p", "wrc-muted", "Model chance all " + legs.length + " hit: " + (d.model_joint_p * 100).toFixed(1) + "% (legs multiplied as independent). One miss kills the ticket."));
  if (d.price_note) wrap.append(wrcEl("p", "wrc-muted", d.price_note));
  if (d.has_under) wrap.append(wrcEl("p", "wrc-under-note", "UNDER alert: this card carries an under leg, tagged UNDER."));

  const tr = d.transcript || [];
  if (tr.length) {
    const box = wrcEl("div", "wrc-transcript");
    box.append(wrcEl("h3", "", "\ud83d\udde3\ufe0f Inside the War Room"));
    tr.forEach(t => {
      const row = wrcEl("p", "wrc-line");
      row.append(wrcEl("b", "", (WRC_PERSONA_ICON[t.who] || "\u2694\ufe0f") + " " + t.who + ": "));
      row.append(document.createTextNode(t.line || ""));
      box.append(row);
    });
    wrap.append(box);
  }
  wrap.append(wrcEl("p", "wrc-muted wrc-foot", "Analysis only. Check the price on DraftKings and FanDuel before you bet."));
  return wrap;
}

function wrcMount(app) {
  if (!app) return;
  let sec = app.querySelector("#wrc-consensus");
  if (!sec) {
    sec = wrcSection();
    const jump = app.querySelector(":scope > .jump-nav");
    if (jump) jump.after(sec); else app.insertBefore(sec, app.firstChild);
  }
  if (!app.querySelector("#kg-guard")) sec.before(kgLine());
  const jump = app.querySelector(".jump-nav.wr-jump");
  if (jump && !jump.querySelector(".wrc-chip")) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "wrc-chip";
    b.textContent = "\u2694\ufe0f Consensus";
    b.onclick = () => sec.scrollIntoView({ block: "start" });
    jump.insertBefore(b, jump.firstChild);
  }
}

// Locker Room Chatter sound (Nick, 12/26): Instagram reel DbbX85OO1YS, exactly 0:07-0:14, mono AAC.
// Embedded as base64 so it ships inside app.js (text-only deploys). Plays once every time the Locker Room tab opens.
const LRC_CLIP = "data:audio/mp4;base64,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";
let lrcSeenTab = null;
let lrcRetryArmed = false;
function lrcTabWatch() {
  const prev = lrcSeenTab;
  lrcSeenTab = state.tab;
  if (state.tab === "locker" && prev !== "locker") lrcAutoPlay();
  else if (state.tab !== "locker") lrcRetryArmed = false;
}
function lrcAutoPlay() {
  try {
    if (!state.lrcAudio) {
      state.lrcAudio = new Audio(LRC_CLIP);
      state.lrcAudio.preload = "auto";
    }
    const a = state.lrcAudio;
    try { a.pause(); } catch (e) {}
    try { a.currentTime = 0; } catch (e) {}
    const pr = a.play();
    window.__lrcAutoPlays = (window.__lrcAutoPlays || 0) + 1;
    if (pr && pr.catch) pr.catch(() => lrcArmRetry());
  } catch (e) { lrcArmRetry(); }
}
// Opened straight into Locker Room Chatter with no tap yet (autoplay blocked): play on the first touch instead.
function lrcArmRetry() {
  if (lrcRetryArmed || state.tab !== "locker") return;
  lrcRetryArmed = true;
  const evs = ["pointerdown", "touchend", "click", "keydown"];
  const off = () => evs.forEach(t => document.removeEventListener(t, go, true));
  function go() {
    if (!lrcRetryArmed) return;
    lrcRetryArmed = false;
    off();
    if (state.tab === "locker") lrcAutoPlay();
  }
  evs.forEach(t => document.addEventListener(t, go, true));
}

// Embedded so the graphic and shout ship inside app.js (text-only deploys). Generated once on 12/25.
const WRC_IMG = "data:image/webp;base64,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";
const WRC_SHOUT = "data:audio/mp4;base64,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";

// ==== Sanity check line (Nick, 12/25): data/guard.json, written by hub/pick_guard.py before every publish ====
function kgLine() {
  const box = wrcEl("section", "kg");
  box.id = "kg-guard";
  if (!state.guard && !state.guardLoading && !state.guardTried) {
    state.guardLoading = true;
    fetch("data/guard.json", { cache: "no-store" }).then(r => r.ok ? r.json() : null).then(d => {
      state.guard = d; state.guardLoading = false; state.guardTried = true;
      if (state.tab === "warroom") render();
    }).catch(() => { state.guardLoading = false; state.guardTried = true; });
  }
  const g = state.guard;
  if (!g) {
    box.append(wrcEl("p", "kg-muted", state.guardTried ? "Sanity check runs before the next publish." : "Loading sanity check\u2026"));
    return box;
  }
  const picks = g.picks || [];
  const pulled = picks.filter(p => p.action === "pulled").length;
  const btn = wrcEl("button", "kg-toggle", "\u2705 Sanity check passed " + (g.checked_at_ct || "") + ", " + pulled + " picks pulled \u25be");
  btn.type = "button";
  const list = wrcEl("div", "kg-list");
  list.hidden = true;
  btn.onclick = () => { list.hidden = !list.hidden; btn.textContent = btn.textContent.replace(list.hidden ? "\u25b4" : "\u25be", list.hidden ? "\u25be" : "\u25b4"); };
  box.append(btn);
  if (g.botn_changed) list.append(wrcEl("p", "kg-botn", "Bet of the Night: " + (g.botn_before || "") + " pulled, replaced by " + (g.botn_after || "none") + "."));
  const order = { pulled: 0, adjusted: 1, kept: 2 };
  picks.slice().sort((a, b) => (order[a.action] ?? 3) - (order[b.action] ?? 3)).forEach(p => {
    const row = wrcEl("p", "kg-row kg-" + p.action);
    const tag = p.action === "pulled" ? "PULLED" : p.action === "adjusted" ? "ADJUSTED" : "FLAGGED";
    const side = p.side === "yes" ? "anytime TD" : (p.side || "") + " " + (p.line ?? "");
    row.append(wrcEl("b", "", tag + " "));
    row.append(document.createTextNode(p.player + " " + (p.stat === "anytime_td" ? "anytime TD" : side + " " + String(p.stat || "").replace(/_/g, " "))
      + " \u00b7 " + p.where + (p.game ? " \u00b7 " + p.game.replace("@", " @ ") : "")
      + (p.personas && p.personas.length ? " (" + p.personas.join(", ") + ")" : "") + " \u2014 " + (p.why || "")));
    list.append(row);
  });
  if (!picks.length) list.append(wrcEl("p", "kg-muted", "No picks pulled or adjusted."));
  box.append(list);
  return box;
}

function kgBadge(leg) {
  if (!leg || !leg.guard) return "";
  const a = leg.guard.action;
  if (a === "pulled") return " \u26d4 PULLED by sanity check";
  if (leg.guard.unverified) return " \u26a0\ufe0f UNVERIFIED";
  if (a === "adjusted") return " \u26a0\ufe0f form-adjusted";
  return "";
}

// ==== Pocket Clock v2: QB time to throw vs defense time to pressure, in seconds (Nick, 12/25). data/pocketclock.json. Info only, not in the sim. ====
function khEnsurePocketClock() {
  if (state.pocketClock || state.pocketClockLoading) return;
  state.pocketClockLoading = true;
  const done = () => { state.pocketClockLoading = false; if (state.tab === "games" || (state.tab === "match" && state.matchPane === "pocket")) render(); };
  fetch("data/pocketclock.json", { cache: "no-store" }).then(res => res.ok ? res.json() : null).then(data => {
    state.pocketClock = data || { games: {}, missing: true };
    done();
  }).catch(() => { state.pocketClock = { games: {}, missing: true }; done(); });
}

function pcGame(game) {
  const d = state.pocketClock;
  if (!d || !d.games) return null;
  if (d.games[game.id]) return d.games[game.id];
  const pair = [game.away, game.home].sort().join("|");
  return Object.values(d.games).find(g => [g.away, g.home].sort().join("|") === pair) || null;
}

function pcPct(v) { return v == null ? "—" : (Math.round(v * 1000) / 10).toFixed(1) + "%"; }
function pcSec(v) { return v == null ? "—" : Number(v).toFixed(2) + "s"; }
function pcNum(v) { return v == null ? "—" : String(Math.round(v * 10) / 10); }
function pcGap(v) { return v == null ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(2) + "s"; }
function pcCls(label) { return label === "DANGER" ? "pc-danger" : label === "GREEN" ? "pc-green" : label === "NO DATA" ? "pc-nodata" : "pc-neutral"; }
function pcIcon(label) { return label === "DANGER" ? "🔴" : label === "GREEN" ? "🟢" : label === "NO DATA" ? "⚪" : "🟡"; }
function pcLast(name) { return String(name).split(" ").filter(w => !/^(jr\.?|sr\.?|ii|iii|iv|v)$/i.test(w)).slice(-1)[0]; }
function pcRows(headers, rows) { return lmTable(headers, rows.map(r => ({ cells: r })), ""); }

function pcBadge(game) {
  khEnsurePocketClock();
  const g = pcGame(game);
  if (!g) return null;
  const btn = lmEl("button", "pc-badge");
  btn.type = "button";
  btn.append(lmEl("span", "pc-badge-title", "⏱ Pocket Clock"));
  g.sides.forEach(s => {
    const txt = s.gap == null
      ? pcIcon(s.label) + " " + pcLast(s.qb.name) + ": no NFL time to throw · " + s.defense + " " + pcSec(s.def_clock)
      : pcIcon(s.label) + " " + pcLast(s.qb.name) + " " + pcSec(s.ttt_blend) + " vs " + s.defense + " " + pcSec(s.def_clock) + " · " + pcGap(s.gap) + " " + (s.gap >= 0.15 ? "too slow" : s.gap <= -0.15 ? "clean" : "even");
    btn.append(lmEl("span", "pc-chip " + pcCls(s.label), txt));
  });
  btn.onclick = (event) => { event.stopPropagation(); openMatch(game.id); state.matchPane = "pocket"; render(); window.scrollTo(0, 0); };
  return btn;
}

function pcLog(s) {
  const det = lmEl("details", "pc-log");
  det.append(lmEl("summary", "", "📋 Game by game: " + s.qb.name + ", " + s.offense + " O-line, " + s.defense + " rushers"));
  det.append(lmEl("h4", "", s.qb.name + " by game"));
  det.append(pcRows(["Wk", "Opp", "Time to throw", "Pressure %", "Sacks taken"], (s.qb_log || []).map(r => [r.week, (r.opp || "—") + (r.team !== s.offense ? " (" + r.team + ")" : ""), pcSec(r.ttt), pcPct(r.press_pct), pcNum(r.sacks)])));
  det.append(lmEl("h4", "", s.offense + " O-line by game"));
  det.append(pcRows(["Wk", "Opp", "Pressures allowed", "Pressure %", "Sacks allowed"], (s.ol_log || []).map(r => [r.week, r.opp, pcNum(r.pressures_allowed), pcPct(r.press_pct), pcNum(r.sacks_allowed)])));
  (s.rusher_logs || []).forEach(rl => {
    det.append(lmEl("h4", "", s.defense + " · " + rl.name + (rl.status && rl.status !== "Active" ? " (" + rl.status + ")" : "") + " by game"));
    det.append(pcRows(["Wk", "Opp", "Pressures", "Sacks", "QB hits", "Hurries"], rl.games.map(r => [r.week, r.opp, pcNum(r.pressures), pcNum(r.sacks), pcNum(r.hits), pcNum(r.hurries)])));
  });
  det.append(lmEl("p", "lm-muted", "Pressures from PFR via nflverse. Sacks and QB hits from nflverse play-by-play / PFR. Time to throw from NFL Next Gen Stats."));
  return det;
}

function pcSide(s, d) {
  const card = lmEl("article", "lm-card pc-card " + pcCls(s.label));
  card.append(lmEl("h3", "", s.offense + " QB " + s.qb.name + " vs " + s.defense + " defense"));
  const head = lmEl("div", "pc-headline " + pcCls(s.label));
  if (s.gap == null) {
    head.append(lmEl("div", "pc-hl-main", pcIcon(s.label) + " " + s.qb.name + ": no NFL time to throw yet"));
    head.append(lmEl("div", "pc-hl-sub", s.defense + " gets home in " + pcSec(s.def_clock) + " (estimated)"));
  } else {
    head.append(lmEl("div", "pc-hl-main", pcIcon(s.label) + " " + pcLast(s.qb.name) + " releases " + pcSec(s.ttt_blend) + " vs " + s.defense + " gets home " + pcSec(s.def_clock)));
    head.append(lmEl("div", "pc-hl-sub", "Gap " + pcGap(s.gap) + " · " + (s.gap >= 0.15 ? "too slow" : s.gap <= -0.15 ? "clean" : "even") + " · " + s.label));
  }
  card.append(head);
  if (s.qb_status && s.qb_status !== "Active") card.append(lmEl("p", "pc-warn", "QB status: " + s.qb_status));
  if (s.def_undercount_flag) card.append(lmEl("p", "pc-flag", "⚠️ " + s.defense + " PFR pressure data looks undercounted (" + pcNum(s.def_pfr_pressures) + " pressures vs " + pcNum(s.def_sacks) + " sacks). Clock uses ESPN pass rush win rate, sack rate, QB hit rate and the pressure rate expected from its QB hits instead."));
  if (s.means) {
    const m = lmEl("div", "pc-means");
    m.append(lmEl("div", "pc-means-title", "What the clock means"));
    m.append(lmEl("p", "", s.means.line));
    card.append(m);
  }
  if (s.reference) {
    const ref = lmEl("div", "pc-ref");
    ref.append(lmEl("div", "pc-means-title", "Reference: " + s.reference.name + " last 2 games"));
    ref.append(lmEl("p", "", s.reference.note));
    const rows = (s.reference.last2 || []).map(r => {
      const ol = (s.reference.ol_last2 || []).find(o => o.week === r.week) || {};
      return [r.week, r.opp, pcSec(r.ttt), pcPct(r.press_pct), pcNum(r.sacks), pcNum(ol.pressures_allowed), pcPct(ol.press_pct), pcNum(ol.sacks_allowed)];
    });
    ref.append(pcRows(["Wk", "Opp", "TTT", "QB press %", "Sacks taken", "OL press allowed", "OL press %", "OL sacks allowed"], rows));
    card.append(ref);
  }

  card.append(lmEl("h4", "", "The clock"));
  const q = s.qb;
  card.append(pcRows(["Clock", "Value", "Note"], [
    ["QB time to throw (blend)", pcSec(s.ttt_blend), "League " + pcSec(d.league.avg_time_to_throw)],
    [s.defense + " time to pressure (estimated)", pcSec(s.def_clock), "Rank " + s.def_clock_rank + " of 32 (1 = fastest)"],
    ["Gap", pcGap(s.gap), s.gap == null ? "" : s.gap > 0 ? "QB slower than the rush" : "QB beats the rush"],
    [s.defense + " clock before injuries / O-line", pcSec(s.def_clock_base), "Season rush index"],
    [s.defense + " clock, active rushers", pcSec(s.def_clock_active), "Missing rush share " + pcPct(s.def_missing_share_prod)],
    [s.offense + " O-line effect", (s.ol_clock_shift > 0 ? "+" : s.ol_clock_shift < 0 ? "−" : "") + Math.abs(s.ol_clock_shift).toFixed(2) + "s", "Pass block win rate " + pcPct(s.ol_pbwr) + (s.ol_factor !== 1 ? " · OL injuries x" + s.ol_factor : "")]
  ]));

  const sup = lmEl("details", "pc-support");
  sup.append(lmEl("summary", "", "Supporting stats: season + last 2"));
  sup.append(pcRows(["Stat", "Value", "Note"], [
    ["QB time to throw (season)", pcSec(q.ttt_season), q.ttt_season_att != null ? q.ttt_season_att + " att" : ""],
    ["QB time to throw (last 2)", pcSec(q.ttt_l2), q.ttt_l2_weeks ? "Wks " + q.ttt_l2_weeks.join(", ") : ""],
    ["QB pressed on dropbacks (season)", pcPct(q.press_season), q.press_season_db != null ? q.press_season_n + " of " + q.press_season_db : ""],
    ["QB pressed on dropbacks (last 2)", pcPct(q.press_l2), q.press_l2_db != null ? q.press_l2_db + " dropbacks" : ""],
    [s.offense + " O-line pressures allowed (season)", pcPct(s.ol_allowed.season), ""],
    [s.offense + " O-line pressures allowed (last 2)", pcPct(s.ol_allowed.l2), ""],
    [s.offense + " pressures allowed (adjusted)", pcPct(s.ol_allowed_adj), s.ol_factor !== 1 ? "x" + s.ol_factor + " OL injuries" : ""],
    [s.defense + " ESPN pass rush win rate", pcPct(s.def_prwr), "Rank " + s.def_prwr_rank + " of 32"],
    [s.defense + " sack rate", pcPct(s.def_sack_rate), pcNum(s.def_sacks) + " sacks"],
    [s.defense + " QB hit rate (incl. sacks)", pcPct(s.def_hit_rate), ""],
    [s.defense + " PFR pressure rate", pcPct(s.def_pfr_press_rate), s.def_undercount_flag ? "⚠️ undercounted" : ""]
  ]));
  if (q.ttt_season == null) sup.append(lmEl("p", "pc-warn", q.ttt_note || "No time-to-throw data for this QB."));
  if (q.ttt_teams && q.ttt_teams.length && !q.ttt_teams.includes(s.offense)) sup.append(lmEl("p", "lm-muted", "QB numbers are his own, from " + q.ttt_teams.join(", ") + "."));
  card.append(sup);

  card.append(lmEl("h4", "", s.defense + " pass rushers (EDGE / DT / OLB)"));
  const rush = (s.def.rushers || []).map(r => [r.name, r.grp, pcNum(r.pressures), pcNum(r.hurries), pcNum(r.hits), pcNum(r.sacks), pcNum(r.pressures_l2), r.status === "Active" ? "" : r.status]);
  if (rush.length) card.append(pcRows(["Player", "Pos", "Press", "Hurries", "Hits", "Sacks", "Press L2", "Status"], rush));
  const miss = s.def.missing || [];
  card.append(lmEl("p", miss.length ? "pc-warn" : "lm-muted", miss.length ? "Missing from the rush: " + miss.map(m => m.name + " (" + m.grp + ", " + m.status + ", " + pcNum(m.pressures) + " pressures)").join("; ") : "No EDGE/DT/OLB ruled out."));
  const qq = s.def.questionable || [];
  if (qq.length) card.append(lmEl("p", "pc-warn", "Questionable rushers (kept in, game-time call): " + qq.map(m => m.name + " (" + m.grp + ")").join("; ")));

  card.append(lmEl("h4", "", s.offense + " QB and O-line injuries"));
  const inj = [];
  (s.qb_injuries || []).forEach(i => inj.push([i.name + (i.starting ? " (starter)" : ""), "QB", i.status + (i.injury ? " · " + i.injury : "")]));
  (s.ol.starters || []).forEach(o => { if (o.status && o.status !== "Active") inj.push([o.name + " (starter)", o.slot, o.status]); });
  (s.ol.injuries || []).forEach(i => { if (!inj.some(r => r[0].replace(" (starter)", "") === i.name)) inj.push([i.name, i.pos, i.status + (i.injury ? " · " + i.injury : "")]); });
  const pcKey = n => String(n).toLowerCase().replace(/[^a-z ]/g, "").replace(/\b(jr|sr|ii|iii|iv)\b/g, "").replace("(starter)", "").trim();
  (s.ol.missing_starters || []).forEach(m => { if (!inj.some(r => pcKey(r[0]) === pcKey(m.name))) inj.push([m.name, m.slot || "OL", m.status + (m.backup ? " · backup " + m.backup : "")]); });
  if (inj.length) card.append(pcRows(["Player", "Pos", "Status"], inj));
  else card.append(lmEl("p", "lm-muted", "No QB or O-line injuries listed."));
  (s.ol_notes || []).forEach(n => card.append(lmEl("p", "pc-note", n)));
  card.append(pcLog(s));
  return card;
}

function renderPocketClock(app, game) {
  khEnsurePocketClock();
  const wrap = lmEl("section", "lm pc");
  const d = state.pocketClock;
  const head = lmEl("div", "lm-head");
  head.append(lmEl("h2", "", "⏱ Pocket Clock · " + game.away + " @ " + game.home));
  head.append(lmEl("p", "", "How fast the starting QB gets it out vs how fast the defense gets home, in seconds. Info only, not in the sim or picks."));
  wrap.append(head);
  if (!d) { wrap.append(lmEl("p", "lm-muted", "Loading Pocket Clock…")); app.append(wrap); return; }
  const g = pcGame(game);
  if (d.missing || !g) { wrap.append(lmEl("p", "lm-none", "Pocket Clock data is not posted for this game.")); app.append(wrap); return; }
  g.sides.forEach(s => wrap.append(pcSide(s, d)));
  const det = lmEl("details", "pc-formula");
  det.append(lmEl("summary", "", "How the Pocket Clock is calculated"));
  Object.values(d.formula || {}).forEach(t => det.append(lmEl("p", "", t)));
  if (d.pfr_flagged) det.append(lmEl("p", "", "PFR pressure undercount flag: " + d.pfr_flagged.join(", ") + "."));
  det.append(lmEl("h4", "", "Sources"));
  Object.values(d.sources || {}).forEach(t => det.append(lmEl("p", "", "• " + t)));
  det.append(lmEl("p", "lm-muted", "Built " + (d.generated_ct || "") + "."));
  wrap.append(det);
  app.append(wrap);
}

// ==== Line Matchup: 5 OL vs 3-6 DL/EDGE/OLB both directions + last-3-meetings sack/penalty history (Nick, 12/25). data/linematchup.json. Info only, not in the sim. ====
function khEnsureLineMatchup() {
  if (state.lineMatchup || state.lineMatchupLoading) return;
  state.lineMatchupLoading = true;
  const done = () => { state.lineMatchupLoading = false; if (state.tab === "match" && state.matchPane === "line") render(); };
  fetch("data/linematchup.json", { cache: "no-store" }).then(res => res.ok ? res.json() : null).then(data => {
    state.lineMatchup = data || { games: {}, missing: true };
    done();
  }).catch(() => { state.lineMatchup = { games: {}, missing: true }; done(); });
}

function lxGame(game) {
  const d = state.lineMatchup;
  if (!d || !d.games) return null;
  if (d.games[game.id]) return d.games[game.id];
  const pair = [game.away, game.home].sort().join("|");
  return Object.values(d.games).find(g => [g.away, g.home].sort().join("|") === pair) || null;
}

function lxNum(v) { if (v == null) return "—"; const n = Number(v); return Number.isInteger(n) ? String(n) : String(Math.round(n * 10) / 10); }
function lxPct(v) { return v == null ? "—" : (Math.round(v * 1000) / 10).toFixed(1) + "%"; }
function lxHealthCls(s) {
  if (s === "Out" || s === "Injured Reserve" || s === "Doubtful" || s === "Suspension") return "lx-out";
  if (s === "Questionable") return "lx-quest";
  return "lx-ok";
}
function lxHealth(h) {
  const s = (h && h.status) || "Active";
  const label = s === "Injured Reserve" ? "IR" : s;
  const span = lmEl("span", "lx-health " + lxHealthCls(s), (lxHealthCls(s) === "lx-out" ? "⛔ " : lxHealthCls(s) === "lx-quest" ? "⚠️ " : "") + label + (h && h.detail ? " · " + h.detail : ""));
  return span;
}
function lxCell(content) { return content; }

function lxTable(headers, rows) {
  const wrap = lmEl("div", "lm-scroll");
  const t = lmEl("table", "box lm-table lx-table");
  const thead = lmEl("thead");
  const hr = lmEl("tr");
  headers.forEach((h, i) => hr.append(lmEl("th", i === 0 ? "lm-l" : "", h)));
  thead.append(hr); t.append(thead);
  const tb = lmEl("tbody");
  rows.forEach(r => {
    const tr = lmEl("tr", r.cls || "");
    r.cells.forEach((c, i) => {
      const td = lmEl("td", i === 0 ? "lm-l" : "");
      if (c && typeof c === "object" && c.nodeType) td.append(c); else td.textContent = c == null ? "—" : String(c);
      tr.append(td);
    });
    tb.append(tr);
    if (r.note) {
      const nr = lmEl("tr", "lx-note-row");
      const td = lmEl("td", "lx-note", r.note);
      td.colSpan = headers.length;
      nr.append(td); tb.append(nr);
    }
  });
  t.append(tb); wrap.append(t);
  return wrap;
}

function lxSide(s, g, d) {
  const card = lmEl("article", "lm-card lx-card");
  card.append(lmEl("h3", "", "⚔️ " + s.offense + " O-line vs " + s.defense + " defensive front"));
  const olAvg = (() => { const v = s.ol.map(o => o.rating).filter(x => x != null); return v.length ? (v.reduce((a, b) => a + b, 0) / v.length).toFixed(1) : "—"; })();
  const dlAvg = (() => { const v = s.dl.map(o => o.rating).filter(x => x != null); return v.length ? (v.reduce((a, b) => a + b, 0) / v.length).toFixed(1) : "—"; })();
  card.append(lmEl("p", "lx-avg", "Avg Madden rating: " + s.offense + " OL " + olAvg + " · " + s.defense + " front " + dlAvg));

  card.append(lmEl("h4", "", s.offense + " offensive line"));
  card.append(lxTable(["Slot", "Player", "Rating", "Pass blk", "Health", "False starts", "Holding", "Sacks allowed", "Press allowed", "Snap %"], s.ol.map(o => ({
    cells: [o.slot, o.name || "—", lxNum(o.rating), lxNum(o.pass_block), lxHealth(o.health), lxNum(o.false_starts), lxNum(o.holding), "—", "—", o.snaps && o.snaps.avg_pct != null ? lxPct(o.snaps.avg_pct) : "—"],
    note: o.note || null,
    cls: o.health && lxHealthCls(o.health.status) === "lx-out" ? "lx-row-out" : ""
  }))));
  const oc = s.ol_context || {};
  card.append(lmEl("p", "lx-ctx", "Per-lineman sacks allowed and pressures allowed: — (PFF-only, not in free feeds). Team context: " + s.offense + " allowed " + lxNum(oc.sacks_allowed) + " sacks (" + lxNum(oc.sacks_allowed_pg) + "/game) and " + lxNum(oc.pressures_allowed) + " pressures (" + lxPct(oc.pressure_allowed_rate) + " of dropbacks) in 2026."));
  card.append(lmEl("p", "lx-ctx", "False starts and holding = 2026 season penalties charged to that player. Snap % = average offensive snap share in games played."));

  card.append(lmEl("h4", "", s.defense + " DL / EDGE / OLB" + (s.dl_scheme ? " · " + s.dl_scheme : "")));
  if (s.def_pfr_flag) card.append(lmEl("p", "lx-flag", "⚠️ PFR undercounts " + s.defense + " pressures. Pressure numbers read low; trust sacks and QB hits more."));
  card.append(lxTable(["Pos", "Player", "Rating", "Pass rush", "Health", "Sacks", "QB hits", "Pressures", "Def penalties", "Snap %"], s.dl.map(p => {
    const pen = p.penalties || {};
    const penTotal = Object.values(pen).reduce((a, b) => a + b, 0);
    const penTxt = penTotal ? penTotal + " (" + [["offsides", "off"], ["neutral_zone", "NZ"], ["encroach", "enc"], ["roughing", "rough"], ["def_holding", "hold"]].filter(([k]) => pen[k]).map(([k, l]) => pen[k] + " " + l).join(", ") + ")" : "0";
    return {
      cells: [(p.slot ? p.slot + " · " : "") + p.pos + (p.role === "top rusher" ? " · top rusher" : ""), p.name, lxNum(p.rating), lxNum(p.pass_rush), lxHealth(p.health), lxNum(p.sacks), lxNum(p.qb_hits), lxNum(p.pressures) + (p.pfr_flag ? " ⚠️" : ""), penTxt, p.snaps && p.snaps.avg_pct != null ? lxPct(p.snaps.avg_pct) : "—"],
      note: p.note || null,
      cls: p.health && lxHealthCls(p.health.status) === "lx-out" ? "lx-row-out" : ""
    };
  })));
  if (s.dl_missing && s.dl_missing.length) card.append(lmEl("p", "lx-missing", "Missing from the front: " + s.dl_missing.map(m => m.name + " (" + (m.status === "Injured Reserve" ? "IR" : m.status) + ")").join(", ")));
  const dcx = s.def_context || {};
  card.append(lmEl("p", "lx-ctx", s.defense + " defense 2026: " + lxNum(dcx.sacks) + " sacks, " + lxNum(dcx.qb_hits) + " QB hits, " + lxNum(dcx.pressures) + " pressures" + (s.def_pfr_flag ? " (PFR undercount)" : "") + ". Def penalties = offsides, neutral zone, encroachment, roughing the passer, defensive holding."));

  const h = lmEl("div", "lx-h2h");
  h.append(lmEl("h4", "", "📜 Last 3 meetings (2024–2026): " + s.defense + " rush vs " + s.offense));
  if (!g.meetings_count) {
    h.append(lmEl("p", "lm-none", "No meetings in the last 2 years."));
  } else {
    const n = g.meetings_count;
    const rs = (s.h2h_rushers || []).filter(r => r.sacks > 0 || r.qb_hits > 0 || r.pressures > 0);
    if (rs.length) {
      h.append(lxTable(["Rusher", "Sacks", "QB hits", "Pressures", "History"], rs.map(r => ({
        cells: [r.name + (r.on_current_front ? "" : " *"), lxNum(r.sacks), lxNum(r.qb_hits), lxNum(r.pressures), r.sacks > 0 || r.qb_hits > 0 ? lxNum(r.sacks) + " sack" + (r.sacks === 1 ? "" : "s") + ", " + r.qb_hits + " QB hit" + (r.qb_hits === 1 ? "" : "s") + " in last " + n + " meeting" + (n === 1 ? "" : "s") + " vs " + s.offense : "—"],
        cls: r.sacks >= 2 ? "lx-row-hot" : ""
      }))));
      if (rs.some(r => !r.on_current_front)) h.append(lmEl("p", "lx-ctx", "* Not on the current " + s.defense + " front (left the team, moved, or not projected to play)."));
    } else {
      h.append(lmEl("p", "lx-ctx", "No sacks, QB hits or pressures recorded by " + s.defense + " defenders in these meetings."));
    }
    const o = s.h2h_offense || {};
    h.append(lmEl("p", "lx-off", s.offense + " offense in these meetings: " + lxNum(o.sacks_allowed) + " sacks allowed · " + lxNum(o.false_starts) + " false starts · " + lxNum(o.holding) + " offensive holding."));
    if (o.who && o.who.length) h.append(lxTable(["Who drew it", "False starts", "Holding"], o.who.map(w => ({ cells: [w.name, lxNum(w.false_starts), lxNum(w.holding)] }))));
  }
  card.append(h);
  return card;
}

function renderLineMatchup(app, game) {
  khEnsureLineMatchup();
  const wrap = lmEl("section", "lm lx");
  const d = state.lineMatchup;
  const head = lmEl("div", "lm-head");
  head.append(lmEl("h2", "", "⚔️ Line Matchup · " + game.away + " @ " + game.home));
  head.append(lmEl("p", "", "5 O-linemen vs 3–6 DL / EDGE / OLB, both directions, plus who got sacks and drew penalties in the last 3 meetings. Info only, not in the sim or picks."));
  wrap.append(head);
  if (!d) { wrap.append(lmEl("p", "lm-muted", "Loading Line Matchup…")); app.append(wrap); return; }
  const g = lxGame(game);
  if (d.missing || !g) { wrap.append(lmEl("p", "lm-none", "Line Matchup data is not posted for this game.")); app.append(wrap); return; }
  const mt = lmEl("div", "lx-meetings");
  if (g.meetings_count) {
    mt.append(lmEl("span", "lx-meet-title", "Meetings in the last 2 years: "));
    mt.append(document.createTextNode(g.meetings.map(m => m.label + (m.score ? " (" + m.score + ")" : "")).join(" · ")));
  } else {
    mt.append(lmEl("span", "lm-none", "No meetings in the last 2 years."));
  }
  wrap.append(mt);
  g.sides.forEach(s => wrap.append(lxSide(s, g, d)));
  const det = lmEl("details", "pc-formula lx-formula");
  det.append(lmEl("summary", "", "Ratings, health and sources"));
  det.append(lmEl("p", "", d.rating_source || ""));
  det.append(lmEl("p", "", d.ol_allowed_note || ""));
  det.append(lmEl("p", "", d.health_note || ""));
  det.append(lmEl("p", "", d.pfr_flag_note || ""));
  det.append(lmEl("p", "", d.h2h_rule || ""));
  det.append(lmEl("h4", "", "Sources"));
  Object.values(d.sources || {}).forEach(t => det.append(lmEl("p", "", "• " + t)));
  det.append(lmEl("p", "lm-muted", "Built " + (d.generated_ct || "") + "."));
  wrap.append(det);
  app.append(wrap);
}

// ==== Hall of Shame (Nick, 12/25): do-not-bet wall. data/shame.json drives the cards; add/remove entries there. Display only, not in the sim or picks. ====
const SHAME = { data: null, loading: false, error: false };
function shameEnsure() {
  if (SHAME.data || SHAME.loading) return;
  SHAME.loading = true;
  fetch("data/shame.json", { cache: "no-store" }).then(res => res.ok ? res.json() : null).then(data => {
    SHAME.data = data && Array.isArray(data.entries) ? data : { entries: [] };
    SHAME.error = !data;
    SHAME.loading = false;
    if (state.tab === "shame") render();
  }).catch(() => { SHAME.loading = false; SHAME.error = true; SHAME.data = { entries: [] }; if (state.tab === "shame") render(); });
}
function shameEl(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}
function shameSetSrc(img, src) {
  // Image files pushed through the text-only GitHub tool land as base64 text; decode those, use real JPEGs as-is.
  img.src = src;
  fetch(src, { cache: "no-store" }).then(res => res.ok ? res.arrayBuffer() : null).then(buf => {
    if (!buf) return;
    const b = new Uint8Array(buf);
    if (b[0] === 0xFF && b[1] === 0xD8) return;
    const txt = new TextDecoder().decode(b).trim();
    if (/^\/9j\//.test(txt) || /^iVBOR/.test(txt)) img.src = (txt.startsWith("iVBOR") ? "data:image/png;base64," : "data:image/jpeg;base64,") + txt;
  }).catch(() => {});
}
function renderShame(app) {
  shameEnsure();
  const wrap = shameEl("section", "shame");
  const head = shameEl("div", "shame-head");
  head.append(shameEl("span", "shame-kicker", "DO NOT BET LIST"));
  head.append(shameEl("h2", "", "\u{1F6AB} Hall of Shame"));
  head.append(shameEl("p", "shame-sub", "Players Nick benched. No props on these until Nick clears them."));
  wrap.append(head);
  const d = SHAME.data;
  if (!d) { wrap.append(shameEl("p", "shame-muted", "Loading the Hall of Shame\u2026")); app.append(wrap); return; }
  if (SHAME.error) wrap.append(shameEl("p", "shame-muted", "Hall of Shame list did not load. Tap Refresh."));
  const grid = shameEl("div", "shame-grid");
  (d.entries || []).forEach(e => {
    const card = shameEl("article", "shame-card" + (e.image ? "" : " shame-text"));
    if (e.image) {
      const fig = shameEl("div", "shame-img");
      const img = document.createElement("img");
      shameSetSrc(img, e.image);
      img.alt = e.name + " \u00b7 Hall of Shame";
      img.loading = "lazy";
      img.decoding = "async";
      img.onerror = () => { fig.classList.add("shame-img-missing"); fig.textContent = "\u{1F6AB}"; };
      fig.append(img);
      fig.append(shameEl("span", "shame-stamp", "DO NOT BET"));
      card.append(fig);
    } else {
      const ph = shameEl("div", "shame-img shame-ph");
      ph.append(shameEl("span", "shame-ph-ico", "\u{1F6AB}"));
      ph.append(shameEl("span", "shame-stamp", "DO NOT BET"));
      card.append(ph);
    }
    const body = shameEl("div", "shame-body");
    body.append(shameEl("h3", "", e.name || ""));
    const meta = [e.team, e.pos].filter(Boolean).join(" \u00b7 ");
    if (meta) body.append(shameEl("span", "shame-meta", meta));
    body.append(shameEl("p", "shame-reason", e.reason || ""));
    if (e.added) body.append(shameEl("span", "shame-added", "Inducted " + e.added));
    card.append(body);
    grid.append(card);
  });
  if (!(d.entries || []).length && !SHAME.error) grid.append(shameEl("p", "shame-muted", "Nobody is in the Hall of Shame right now."));
  wrap.append(grid);
  app.append(wrap);
}
(function shameInstallNav() {
  const nav = document.querySelector("nav");
  if (!nav || nav.querySelector('button[data-tab="shame"]')) return;
  const btn = document.createElement("button");
  btn.type = "button";
  btn.dataset.tab = "shame";
  btn.innerHTML = "<svg viewBox='0 0 24 24' aria-hidden='true'><circle cx='12' cy='12' r='9'/><path d='M5.6 5.6l12.8 12.8'/></svg><span>Shame</span>";
  const slip = nav.querySelector('button[data-tab="slip"]');
  if (slip) nav.insertBefore(btn, slip); else nav.append(btn);
  btn.onclick = () => navTo("shame");
  document.body.classList.add("has-shame-tab");
})();
