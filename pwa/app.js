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
    row.className = "leg";
    if (!compact) row.append(avatarEl({ name: leg.player, team: leg.team }, "sm"));
    const text = document.createElement("span");
    const res = leg.result ? (leg.result === "win" ? " ✅" : leg.result === "loss" ? " ❌" : " ·" + leg.result) : "";
    text.textContent = leg.player + " o" + leg.line + " " + marketLabel(leg.stat) + " " + fmtPrice(leg.price) + " " + (leg.book || "")
      + (entry.singles && leg.p != null ? " · hit " + Math.round(leg.p * 100) + "%" : "")
      + (leg.sim_mean != null ? " · proj " + leg.sim_mean : "") + formBadge(leg.form) + (leg.dvp && leg.dvp.rank <= 8 ? " 🛡️#" + leg.dvp.rank : "") + res;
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
    text.textContent = (pick.forced ? "Lean · " : "") + pick.player + " " + (pick.stat === "anytime_td" ? "anytime TD" : (pick.side || "") + " " + pick.line + " " + marketLabel(pick.stat)) + " " + price + " " + (pick.book || "");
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
    + " " + price + " · " + (decision.stake || 0) + "u" + (decision.thin ? " thin" : "") + " · " + (decision.agree || 0) + "/4 · " + (decision.why || "")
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
  if (typeof closeAllTips === "function") closeAllTips();
  setTimeout(updateBackBtn, 0);
  const reviewWeek = state.review && state.review.week ? state.review.week : "";
  const title = { home: "Home", scriptpick: "Game Script", statspick: "Team & Player Stats", stats: (state.statsFor && state.statsFor.name ? state.statsFor.name + " · Season stats" : "Season stats"), board: "Board", games: "Matchups", match: "Matchup", calc: "Calculator", bankroll: "Bankroll", slip: "Bet slip", review: reviewWeek ? ("Week " + reviewWeek + " Review") : "Review", streaks: "Alt streaks", warroom: "War Room", juicy: "Juicy Matchup", locker: lockerTitle(), refs: refsTitle(), notes: "Notes", player: state.player || "Player" };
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
  if (!state.data && state.tab !== "notes") {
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
  [["sim", "Sim"], ["script", "Game Script"], ["stats", "Team & Player Stats"], ["coaches", "Coaches"], ["last", "Last Meeting"]].forEach(([id, label]) => {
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

function lmInjuryBlock(m) {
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
