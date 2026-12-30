"use strict";
const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let data = null;

const fmt = (v, d = 2) => v == null ? "–" : v.toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d});
const signed = (v, d = 2) => v == null ? "–" : (v > 0 ? "+" : "") + fmt(v, d);
const pct = v => v == null ? "–" : fmt(v, 1) + "%";
// Times are broker server time, so print them without any local conversion.
const when = t => t ? new Date(t * 1000).toISOString().slice(0, 16).replace("T", " ") : "open";
const day = t => when(t).slice(0, 10);

async function api(path, body) {
  const res = await fetch(path, body ? {method: "POST", headers: {"X-Journal": "1", "Content-Type": "application/json"}, body: JSON.stringify(body)} : {});
  const json = await res.json();
  if (!res.ok) throw new Error(json.error || res.statusText);
  return json;
}

function query() {
  const p = new URLSearchParams({account: $("#account").value || "all"});
  const days = Number($("#range").value);
  if (days) p.set("from", Math.floor(Date.now() / 1000) - days * 86400);
  return p.toString();
}

async function load() {
  try {
    data = await api("/api/report?" + query());
  } catch (e) {
    $("#status").textContent = "Could not load: " + e.message;
    return;
  }
  const sel = $("#account"), keep = sel.value || "all";
  sel.innerHTML = `<option value="all">All active accounts</option>` + data.accounts.map(a =>
    `<option value="${esc(a.id)}">${esc(a.login)} · ${esc(a.broker || a.server)} (${esc(a.kind)})</option>`).join("");
  sel.value = keep;
  const last = Math.max(0, ...data.accounts.map(a => a.synced_at || 0));
  $("#status").textContent = last ? "Last sync " + new Date(last * 1000).toLocaleString() + " · dates are broker server time" : "Waiting for the first sync";
  render();
}

const page = () => location.hash.slice(1) || "dashboard";
function render() {
  document.querySelectorAll("#nav a").forEach(a => a.classList.toggle("on", a.hash === "#" + page()));
  const view = {dashboard, journal, behavior, prop, accounts}[page()] || dashboard;
  $("#view").innerHTML = data.accounts.length ? view() :
    `<div class="card"><h2>No accounts yet</h2>Attach the JournalSync EA in MT5 (see README). To look around first, restart with <code>python server.py --demo</code>.</div>`;
}

const tile = (label, value, sub = "") => `<div class="card"><span class="muted">${label}</span><b>${value}</b><span class="muted">${sub}</span></div>`;

function lineChart(points, key, label, format) {
  if (points.length < 2) return `<p class="muted">Not enough data in this period.</p>`;
  const W = 600, H = 220, L = 56, R = 8, T = 8, B = 20;
  const ys = points.map(p => p[key]), xs = points.map(p => p.time);
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const pad = (hi - lo || 1) * .08; lo -= pad; hi += pad;
  const x = t => L + (t - xs[0]) / (xs.at(-1) - xs[0] || 1) * (W - L - R);
  const y = v => T + (hi - v) / (hi - lo) * (H - T - B);
  const grid = [0, 1, 2, 3].map(i => lo + (hi - lo) * i / 3).map(v =>
    `<line class="grid" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${format(v)}</text>`).join("");
  const path = points.map((p, i) => (i ? "L" : "M") + x(p.time).toFixed(1) + " " + y(p[key]).toFixed(1)).join("");
  const hover = JSON.stringify(points.map(p => [+x(p.time).toFixed(1), +y(p[key]).toFixed(1), `${when(p.time)}\n${label}: ${format(p[key])}`]));
  return `<svg viewBox="0 0 ${W} ${H}" data-line='${esc(hover)}' role="img" aria-label="${label} over time">${grid}<path class="curve" d="${path}"/>
    <circle class="dot" r="0"/><text x="${L}" y="${H - 4}">${day(xs[0])}</text><text x="${W - R}" y="${H - 4}" text-anchor="end">${day(xs.at(-1))}</text></svg>`;
}

function barChart(rows) {
  if (!rows.length) return `<p class="muted">No closed trades in this period.</p>`;
  const W = 600, H = 200, L = 56, B = 20, T = 8;
  const hi = Math.max(0, ...rows.map(r => r.net)), lo = Math.min(0, ...rows.map(r => r.net));
  const y = v => T + (hi - v) / (hi - lo || 1) * (H - T - B);
  const step = (W - L) / rows.length, w = Math.min(36, step - 2);
  const bars = rows.map((r, i) => {
    const x = L + i * step + (step - w) / 2, h = Math.abs(y(r.net) - y(0)), rad = Math.min(4, h, w / 2);
    const up = r.net >= 0, end = y(r.net), dir = up ? 1 : -1;
    const d = `M${x} ${y(0)}V${end + dir * rad}Q${x} ${end} ${x + rad} ${end}H${x + w - rad}Q${x + w} ${end} ${x + w} ${end + dir * rad}V${y(0)}Z`;
    const tip = `${r.label}\nNet: ${signed(r.net)}\nTrades: ${r.trades}\nWin rate: ${pct(r.win_rate * 100)}`;
    return `<path class="${up ? "pos" : "neg"}" d="${d}"/><rect x="${L + i * step}" y="0" width="${step}" height="${H - B}" fill="transparent" data-tip="${esc(tip)}"/>` +
      (rows.length <= 12 || i % 3 === 0 ? `<text x="${x + w / 2}" y="${H - 4}" text-anchor="middle">${esc(r.label)}</text>` : "");
  }).join("");
  const ticks = [...new Set([lo, 0, hi])].filter(v => v === 0 || Math.abs(y(v) - y(0)) > 14).map(v => `<line class="grid" x1="${L}" x2="${W}" y1="${y(v)}" y2="${y(v)}"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${fmt(v, 0)}</text>`).join("");
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Net result by group">${ticks}${bars}</svg>`;
}

const groupTable = rows => `<div class="scroll"><table><tr><th>Group</th><th>Trades</th><th>Win rate</th><th>Avg R</th><th>Net</th></tr>${
  [...rows].sort((a, b) => b.net - a.net).map(r => `<tr><td>${esc(r.label)}</td><td>${r.trades}</td><td>${pct(r.win_rate * 100)}</td><td>${fmt(r.avg_r)}</td><td>${signed(r.net)}</td></tr>`).join("")}</table></div>`;

function calendar() {
  if (!data.days.length) return `<p class="muted">No trading days yet.</p>`;
  const last = new Date(data.days.at(-1).time * 1000), y = last.getUTCFullYear(), m = last.getUTCMonth();
  const byDay = new Map(data.days.map(d => [d.time, d]));
  const lead = (new Date(Date.UTC(y, m, 1)).getUTCDay() + 6) % 7, count = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  let cells = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map(d => `<span class="muted">${d}</span>`).join("") + "<span></span>".repeat(lead);
  for (let i = 1; i <= count; i++) {
    const d = byDay.get(Date.UTC(y, m, i) / 1000);
    cells += `<div class="${d ? (d.pnl >= 0 ? "up" : "down") : ""}">${i}${d ? `<br><b>${signed(d.pnl, 0)}</b> <span class="muted">· ${d.trades}</span>` : ""}</div>`;
  }
  return `<p class="muted">${last.toLocaleString("en-US", {month: "long", year: "numeric", timeZone: "UTC"})}</p><div class="scroll"><div class="cal">${cells}</div></div>`;
}

function dashboard() {
  const s = data.stats, p = data.performance;
  if (data.mixed_currency) return `<div class="card">These accounts use different currencies. Pick one account above.</div>`;
  const cur = esc(data.currency);
  return `<div class="tiles">
    ${tile("Net result", signed(s.net), cur + " after costs")}
    ${tile("Growth", signed(p.growth) + "%", "ignores deposits and withdrawals")}
    ${tile("Max drawdown", pct(p.max_drawdown), "closed trades")}
    ${tile("Win rate", s.win_rate == null ? "–" : pct(s.win_rate * 100), s.trades + " trades")}
    ${tile("Profit factor", fmt(s.profit_factor), "gross win ÷ gross loss")}
    ${tile("Expectancy", signed(s.expectancy), "per trade")}
    ${tile("Average R", fmt(s.avg_r), s.r_count + " trades with a stop")}
    ${tile("Withdrawn", fmt(p.withdrawals), "deposited " + fmt(p.deposits))}
  </div>
  <div class="two">
    <div class="card"><h2>Growth (%)</h2>${lineChart(p.curve, "growth", "Growth", v => fmt(v, 1) + "%")}</div>
    <div class="card"><h2>Balance (${cur})</h2>${lineChart(p.curve, "balance", "Balance", v => fmt(v, 0))}</div>
    <div class="card"><h2>Net by weekday</h2>${barChart(data.by_weekday)}</div>
    <div class="card"><h2>Net by entry hour (server time)</h2>${barChart(data.by_hour)}</div>
    <div class="card"><h2>Calendar</h2>${calendar()}</div>
    <div class="card"><h2>By symbol</h2>${groupTable(data.by_symbol)}<h2 style="margin-top:20px">By setup</h2>${groupTable(data.by_setup)}</div>
  </div>`;
}

function tradeTable(trades) {
  return `<div class="scroll"><table><tr><th>Closed</th><th>Symbol</th><th>Side</th><th>Lots</th><th>Entry</th><th>Exit</th><th>Net</th><th>R</th><th>Setup</th><th>Note</th></tr>${
    trades.map(t => `<tr data-trade="${esc(t.account_id)}|${t.id}" tabindex="0"><td>${when(t.close_time)}</td><td>${esc(t.symbol)}</td><td>${t.side}</td><td>${fmt(t.volume)}</td><td>${t.entry_price}</td><td>${t.close_time ? +t.exit_price.toFixed(5) : "–"}</td><td>${t.close_time ? signed(t.pnl) : "–"}</td><td>${fmt(t.r)}</td><td>${esc(t.setup)}</td><td>${t.note ? "✎" : ""}</td></tr>`).join("")}</table></div>`;
}

function journal() {
  return (data.open.length ? `<div class="card"><h2>Open now</h2>${tradeTable(data.open)}</div>` : "") +
    `<div class="card"><h2>Closed trades (${data.trades.length})</h2><p class="muted">Select a trade to add notes and screenshots. <a href="/api/export.csv?${esc(query())}">Export CSV</a></p>${tradeTable(data.trades.slice(0, 300))}${data.trades.length > 300 ? `<p class="muted">Showing the latest 300. The CSV has all of them.</p>` : ""}</div>`;
}

let openFlag = null;
function behavior() {
  const cards = data.behavior.map(f => `<div class="card"><h2>${f.title}</h2><p class="muted">${f.rule}</p>
    <p>${f.count ? `<b>${f.count}</b> trades, net <b>${signed(f.net)}</b> <button data-flag="${f.key}">${openFlag === f.key ? "Hide" : "Review"}</button>` : "Nothing flagged in this period."}</p></div>`).join("");
  const chosen = data.behavior.find(f => f.key === openFlag);
  const ids = new Set((chosen?.trades || []).map(t => t.account_id + "|" + t.id));
  return `<div class="two">${cards}</div>${chosen ? `<div class="card"><h2>${chosen.title}</h2>${tradeTable(data.trades.filter(t => ids.has(t.account_id + "|" + t.id)))}</div>` : ""}
    <div class="card"><h2>AI review</h2><p class="muted">Copies a summary of your statistics, flags and recent notes so you can paste it into an AI assistant. Nothing is sent from this app; account numbers are left out.</p><button class="primary" id="brief">Copy review brief</button> <span id="copied" class="muted"></span><textarea id="brieftext" hidden readonly></textarea></div>`;
}

function brief() {
  const s = data.stats;
  return ["Review my trading behaviour. Use only the figures below, say when the sample is too small, and give the three most useful changes to test.",
    `Trades ${s.trades}, net ${fmt(s.net)} ${data.currency}, win rate ${pct(s.win_rate * 100)}, profit factor ${fmt(s.profit_factor)}, average R ${fmt(s.avg_r)}.`,
    "Pattern flags:", ...data.behavior.map(f => `- ${f.title}: ${f.count} trades, net ${fmt(f.net)} (${f.rule})`),
    "Recent notes:", ...data.trades.filter(t => t.note || t.emotion).slice(0, 20).map(t => `- ${t.symbol} ${t.side} ${signed(t.pnl)} | ${t.setup} | ${t.emotion} | ${t.note}`)].join("\n");
}

const meter = (label, used, limit, text, danger = true) => {
  const share = limit > 0 ? Math.max(0, Math.min(1, used / limit)) : 0;
  return `<p>${label}<div class="meter ${danger && share >= .7 ? "hot" : ""}"><i style="width:${share * 100}%"></i></div><span class="muted">${text}</span></p>`;
};

function prop() {
  if (!data.props.length) return `<div class="card">No funded or challenge accounts in this view. Set the account type on the Accounts page.</div>`;
  return `<p class="muted">Estimates from synced data. Firms calculate limits differently, so treat your firm's dashboard as the authority.</p><div class="two">${data.props.map(({account: a, status: s}) => {
    if (!s) return `<div class="card"><h2>${esc(a.login)}</h2>Enter a starting balance on the Accounts page.</div>`;
    let html = `<div class="card"><h2>${esc(a.login)} · ${esc(a.broker)} (${esc(a.kind)})</h2><p class="muted">Start ${fmt(s.start)} · balance ${fmt(s.balance)} · equity ${fmt(s.equity)}</p>`;
    if (s.daily) html += meter(`Daily loss ${s.daily.breached ? '<span class="flag">⚠ limit reached</span>' : ""}`, s.daily.used, s.daily.limit, `Worst today ${fmt(s.daily.used)} of ${fmt(s.daily.limit)} · stop-out near equity ${fmt(s.daily.floor)}`);
    if (s.max) html += meter(`Maximum loss (${s.max.mode}) ${s.max.breached ? '<span class="flag">⚠ limit reached</span>' : ""}`, s.max.used, s.max.limit, `Room left ${fmt(s.equity - s.max.floor)} · floor ${fmt(s.max.floor)}`);
    if (s.target) html += meter(`Profit target ${s.target.met ? "✓ reached" : ""}`, s.target.done, s.target.goal, `${signed(s.target.done)} of ${fmt(s.target.goal)}`, false);
    if (s.days.needed) html += meter("Trading days", s.days.done, s.days.needed, `${s.days.done} of ${s.days.needed}`, false);
    return html + "</div>";
  }).join("")}</div>`;
}

function accounts() {
  const num = (a, k, label) => `<label>${label}<input name="${k}" type="number" step="any" min="0" value="${a[k] ?? ""}"></label>`;
  const opt = (v, cur) => `<option ${v === cur ? "selected" : ""}>${v}</option>`;
  return `<div class="two">${data.accounts.map(a => `<form class="card form" data-account="${esc(a.id)}"><h2>${esc(a.login)} · ${esc(a.broker || a.server)}</h2>
    <label class="check"><input type="checkbox" name="active" ${a.active ? "checked" : ""}> Active (counted in "All active accounts")</label>
    <label>Type<select name="kind">${["private", "funded", "challenge"].map(v => opt(v, a.kind)).join("")}</select></label>
    ${num(a, "start_balance", "Starting balance (blank = first deposit)")}${num(a, "daily_loss_pct", "Daily loss limit %")}${num(a, "max_loss_pct", "Maximum loss %")}
    <label>Maximum loss style<select name="max_loss_mode">${["static", "trailing"].map(v => opt(v, a.max_loss_mode)).join("")}</select></label>
    ${num(a, "profit_target_pct", "Profit target %")}${num(a, "min_days", "Minimum trading days")}
    <div><button class="primary">Save</button> <span class="muted"></span></div></form>`).join("")}</div>`;
}

async function showTrade(key) {
  const [account_id, id] = [key.slice(0, key.lastIndexOf("|")), Number(key.slice(key.lastIndexOf("|") + 1))];
  const t = [...data.trades, ...data.open].find(t => t.account_id === account_id && t.id === id);
  const shots = await api("/api/shots?" + new URLSearchParams({account: account_id, trade: id}));
  const dlg = $("#trade");
  dlg.innerHTML = `<form class="form"><h2>${esc(t.symbol)} ${t.side} ${fmt(t.volume)} · ${t.close_time ? signed(t.pnl) : "open"}</h2>
    <span class="muted">${when(t.open_time)} → ${when(t.close_time)} · entry ${t.entry_price} · stop ${t.sl || "none"} · R ${fmt(t.r)}</span>
    <label>Setup<input name="setup" maxlength="60" value="${esc(t.setup)}" placeholder="Breakout, pullback, …"></label>
    <label>Tags<input name="tags" maxlength="200" value="${esc(t.tags)}"></label>
    <label>State of mind<select name="emotion">${["", "calm", "focused", "confident", "hesitant", "rushed", "frustrated", "fearful"].map(v => `<option ${v === t.emotion ? "selected" : ""}>${v}</option>`).join("")}</select></label>
    <label>Execution rating (1–5)<input name="rating" type="number" min="0" max="5" value="${t.rating || ""}"></label>
    <label>Notes<textarea name="note" maxlength="5000">${esc(t.note)}</textarea></label>
    <label>Add screenshot<input type="file" name="shot" accept="image/png,image/jpeg,image/webp"></label>
    <div class="shots">${shots.map(s => `<img src="/api/shot/${s.id}" alt="Trade screenshot">`).join("")}</div>
    <div><button class="primary">Save</button> <button type="button" value="close">Close</button> <span class="flag"></span></div></form>`;
  dlg.querySelector("[value=close]").onclick = () => dlg.close();
  dlg.querySelector("form").onsubmit = async e => {
    e.preventDefault();
    const f = e.target;
    try {
      const fields = Object.fromEntries(["setup", "tags", "emotion", "rating", "note"].map(k => [k, f.elements[k].value]));
      await api("/api/note", {account_id, id, ...fields});
      const file = f.elements.shot.files[0];
      if (file) {
        const url = await new Promise(done => { const r = new FileReader(); r.onload = () => done(r.result); r.readAsDataURL(file); });
        await api("/api/shot", {account_id, id, data: url.split(",")[1]});
      }
      dlg.close();
      load();
    } catch (err) { f.querySelector(".flag").textContent = err.message; }
  };
  dlg.showModal();
}

document.addEventListener("click", async e => {
  const row = e.target.closest("[data-trade]");
  if (row) return showTrade(row.dataset.trade);
  if (e.target.dataset.flag) { openFlag = openFlag === e.target.dataset.flag ? null : e.target.dataset.flag; render(); }
  if (e.target.id === "brief") {
    const box = $("#brieftext");
    box.value = brief();
    try { await navigator.clipboard.writeText(box.value); $("#copied").textContent = "Copied"; }
    catch { box.hidden = false; box.select(); $("#copied").textContent = "Press Ctrl+C to copy"; }
  }
});
document.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.dataset?.trade) showTrade(e.target.dataset.trade); });
document.addEventListener("submit", async e => {
  const f = e.target.closest("[data-account]");
  if (!f) return;
  e.preventDefault();
  const body = Object.fromEntries(new FormData(f));
  body.id = f.dataset.account;
  body.active = f.elements.active.checked;
  try { await api("/api/account", body); await load(); }
  catch (err) { f.querySelector("span.muted").textContent = err.message; }
});
document.addEventListener("mousemove", e => {
  const tip = $("#tip");
  let text = e.target.closest?.("[data-tip]")?.dataset.tip;
  const svg = e.target.closest?.("svg[data-line]");
  if (svg) {
    const pts = JSON.parse(svg.dataset.line), box = svg.getBoundingClientRect();
    const x = (e.clientX - box.left) / box.width * 600;
    const p = pts.reduce((a, b) => Math.abs(b[0] - x) < Math.abs(a[0] - x) ? b : a);
    svg.querySelector(".dot").setAttribute("r", 4);
    svg.querySelector(".dot").setAttribute("cx", p[0]);
    svg.querySelector(".dot").setAttribute("cy", p[1]);
    text = p[2];
  }
  tip.hidden = !text;
  if (text) {
    tip.textContent = text;
    tip.style.left = Math.min(e.clientX + 12, innerWidth - tip.offsetWidth - 8) + "px";
    tip.style.top = e.clientY + 12 + "px";
  }
});
$("#account").onchange = $("#range").onchange = load;
addEventListener("hashchange", () => data && render());
// Refresh quietly, but never while someone is typing.
setInterval(() => { if (!$("#trade").open && !["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName) && page() !== "accounts") load(); }, 30000);
load();
