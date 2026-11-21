"use strict";
/* Venues — client. No framework: state → render(). */

const FIELDS = {
  nlp:   { label: "Natural Language Processing", short: "NLP" },
  ml:    { label: "Machine Learning & AI", short: "ML & AI" },
  dm:    { label: "Data Mining & Information Retrieval", short: "Data Mining & IR" },
  stats: { label: "Statistics", short: "Statistics" },
  bench: { label: "Benchmarks, Datasets & Demos", short: "Benchmarks & Demos" },
};
const FIELD_ORDER = ["nlp", "ml", "dm", "stats", "bench"];
const TIER_RANK = { "A*": 0, A: 1, B: 2, C: 3, unranked: 4 };
const DAY = 864e5;

// ───────── helpers
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const keep = {
  get(k, d) { try { const v = localStorage.getItem("venues:" + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("venues:" + k, JSON.stringify(v)); } catch { /* private mode */ } },
};
const pday = (s) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const today0 = () => { const d = new Date(); d.setHours(0, 0, 0, 0); return d; };
const todayIso = () => iso(new Date());
const nowIso = () => new Date().toISOString();
const fmt = (d, o) => new Intl.DateTimeFormat("en-GB", o).format(d);
const fDay = (s, { wd = false, yr = true } = {}) => fmt(pday(s), { weekday: wd ? "short" : undefined, day: "numeric", month: "short", year: yr ? "numeric" : undefined });
function fRange(s, e) {
  if (!s) return "Dates TBA";
  const a = pday(s), b = pday(e || s);
  if (+a === +b) return fDay(s);
  if (a.getFullYear() !== b.getFullYear()) return `${fDay(s)} – ${fDay(e)}`;
  if (a.getMonth() === b.getMonth()) return `${a.getDate()}–${fDay(e)}`;
  return `${fDay(s, { yr: false })} – ${fDay(e)}`;
}
const daysTo = (s) => Math.round((pday(s) - today0()) / DAY);
const relDays = (n) => (n === 0 ? "today" : n === 1 ? "tomorrow" : n > 0 ? `in ${n} days` : n === -1 ? "yesterday" : `${-n} days ago`);
function dueIn(d) {
  const ms = new Date(d.due_utc) - Date.now();
  if (ms < 0) { const n = Math.round(ms / DAY); return { n, past: true, text: relDays(n) }; }
  const n = Math.floor(ms / DAY);
  return { n, past: false, text: n === 0 ? `in ${Math.max(1, Math.floor(ms / 3.6e6))} h` : n === 1 ? "in 1 day" : `in ${n} days` };
}
function countPill(d) {
  const r = dueIn(d);
  const cls = r.past ? "past" : r.n < 14 ? "urgent" : r.n < 45 ? "soon" : "";
  return `<span class="count ${cls}">${r.past ? "passed" : r.text}</span>`;
}
const localDue = (utc) => fmt(new Date(utc), { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const LOCAL_TZ = (() => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone; } catch { return "local time"; } })();
function ago(ts) {
  const s = (Date.now() - new Date(ts)) / 1000;
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}
const isEst = (x) => !!x && x.status === "estimated";
const approx = (x) => (isEst(x) ? '<span class="est" title="Estimated from previous years">≈ </span>' : "");
function toast(msg) {
  const t = document.createElement("div"); t.className = "toast"; t.textContent = msg; document.body.append(t);
  setTimeout(() => t.remove(), 2200);
}
function timeLeft(d) {
  const ms = new Date(d.due_utc) - Date.now(), n = Math.floor(ms / DAY);
  return n >= 1 ? { num: n, unit: n === 1 ? "day" : "days", n } : { num: Math.max(0, Math.floor(ms / 3.6e6)), unit: "hrs", n: 0 };
}
function flaps(num, cls = "", anim = false) {
  const str = String(Math.max(0, num)).padStart(3, "0");
  return `<span class="flaps ${cls} ${anim ? "anim" : ""}" aria-label="${num}">${[...str].map((c, i) => `<i style="--n:${i}">${c}</i>`).join("")}</span>`;
}
function statusOf(d) {
  const { n } = timeLeft(d);
  if (n < 7) return ["final", "Final call"];
  if (n < 14) return ["closing", "Closing"];
  return isEst(d) ? ["est", "Estimated"] : ["sched", "Scheduled"];
}
const flapCls = (d) => (timeLeft(d).n < 14 ? "urgent" : isEst(d) ? "est" : "");
const fieldPill = (a) => `<span class="pill f-${a}"><span class="dot"></span>${FIELDS[a].short}</span>`;
const tierBadge = (t) => `<span class="tier ${t === "A*" ? "t-top" : t === "A" ? "t-a" : ""}" title="Tier ${esc(t)}">${esc(t)}</span>`;
const SEARCH_ICON = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';

// ───────── state
const S = {
  venues: [], byId: {}, changes: [], view: "venues", drawer: null,
  datesMode: keep.get("datesMode", "list"),
  sort: keep.get("sort", "tier"),
  group: keep.get("group", true),
  picked: new Set(keep.get("picked", [])),
  filter: { type: "all", fields: new Set(), tiers: new Set(), q: "", mine: false },
  show: Object.assign({ deadlines: true, events: true, milestones: false, past: false }, keep.get("show", {})),
  month: (() => { const d = today0(); d.setDate(1); return d; })(),
};

function passes(v) {
  const f = S.filter;
  if (f.type !== "all" && v.kind !== f.type) return false;
  if (f.fields.size && !v.areas.some((a) => f.fields.has(a))) return false;
  if (f.tiers.size && !f.tiers.has(v.tier)) return false;
  if (f.mine && !S.picked.has(v.id)) return false;
  if (f.q) {
    const hay = `${v.short} ${v.name} ${v.summary} ${v.scope} ${(v.examples || []).map((p) => p.title).join(" ")}`.toLowerCase();
    if (!f.q.toLowerCase().split(/\s+/).filter(Boolean).every((t) => hay.includes(t))) return false;
  }
  return true;
}
const visible = () => S.venues.filter(passes);
const nullsLast = (a, b, cmp) => (a == null && b == null ? 0 : a == null ? 1 : b == null ? -1 : cmp(a, b));
const byStr = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const SORTS = {
  tier: { label: "Tier", cmp: (a, b) => TIER_RANK[a.tier] - TIER_RANK[b.tier] || (b.h5 ?? -1) - (a.h5 ?? -1) || byStr(a.short, b.short) },
  deadline: { label: "Next deadline", cmp: (a, b) => nullsLast(a.next_deadline?.due_utc, b.next_deadline?.due_utc, byStr) || byStr(a.short, b.short) },
  event: { label: "Next conference", cmp: (a, b) => nullsLast(a.next_event?.start, b.next_event?.start, byStr) || byStr(a.short, b.short) },
  h5: { label: "h5-index", cmp: (a, b) => (b.h5 ?? -1) - (a.h5 ?? -1) || byStr(a.short, b.short) },
  acceptance: { label: "Most selective", cmp: (a, b) => nullsLast(a.acceptance?.rate, b.acceptance?.rate, (x, y) => x - y) || byStr(a.short, b.short) },
  name: { label: "Name", cmp: (a, b) => byStr(a.short.toLowerCase(), b.short.toLowerCase()) },
};

// ───────── data & routing
async function load() {
  try {
    const [v, c] = await Promise.all([fetch("/api/venues").then((r) => r.json()), fetch("/api/changes?limit=150").then((r) => r.json())]);
    S.venues = v; S.changes = c; S.byId = Object.fromEntries(v.map((x) => [x.id, x]));
  } catch (e) {
    $("#main").innerHTML = `<div class="card empty-state">Could not load data (${esc(e.message)}).</div>`;
    return;
  }
  route();
}
function route() {
  const [view, arg] = location.hash.replace(/^#\/?/, "").split("/");
  S.view = view === "dates" ? "dates" : view === "log" ? "log" : "venues";
  if (view === "dates" && ["list", "calendar", "year"].includes(arg)) S.datesMode = arg;
  render();
  if (view === "v" && S.byId[arg]) openDrawer(arg);
}
window.addEventListener("hashchange", route);

function render() {
  document.querySelectorAll(".tabs a").forEach((a) => a.classList.toggle("on", a.dataset.view === S.view));
  $("#upcoming").hidden = S.view === "log";
  renderSync(); renderUpcoming(); renderFilters(); renderMain();
}
function renderMain() { ({ venues: renderVenues, dates: renderDates, log: renderLog })[S.view](); }
function renderSync() {
  const last = S.changes.find((c) => c.actor !== "seed" && c.actor !== "auto");
  const el = $("#freshness");
  el.textContent = last ? `Updated ${ago(last.ts)} by ${last.actor}` : "Not yet checked by Hermes";
  el.classList.toggle("stale", !last || Date.now() - new Date(last.ts) > 10 * DAY);
}

// ───────── upcoming deadline cards
function upcomingDeadlines(vs) {
  const now = nowIso(), out = [];
  for (const v of vs) for (const e of v.editions) for (const d of e.dates) if (d.submission && d.due_utc >= now) out.push({ v, e, d });
  return out.sort((a, b) => byStr(a.d.due_utc, b.d.due_utc));
}
let boardKey = "";
function renderUpcoming() {
  const list = upcomingDeadlines(visible().filter((v) => v.kind !== "journal")).slice(0, 6);
  const key = list.map((x) => x.v.id + x.d.due_utc).join("|"), anim = key !== boardKey; // flip the board when its rows change
  boardKey = key;
  $("#departures").innerHTML = list.map(({ v, e, d }) => {
    const t = timeLeft(d), [scls, slabel] = statusOf(d);
    return `<li class="f-${v.areas[0]}" data-go="${v.id}" title="${esc(v.name)}">
      <div class="left">${flaps(t.num, flapCls(d), anim)}<span class="unit">${t.unit}</span></div>
      <div class="v"><span class="dot"></span>${esc(v.short)} ${e.year}</div>
      <div class="k">${esc(d.label)}</div>
      <div class="due">${isEst(d) ? "≈ " : ""}${fDay(d.date, { wd: true })}<small>${d.time || "23:59"} ${esc(d.tz || "AoE")} · yours ${esc(localDue(d.due_utc).replace(/^\w+,? /, ""))}</small></div>
      <span class="status ${scls}">${slabel}</span></li>`;
  }).join("") || `<li class="empty">No upcoming deadlines for this selection.</li>`;
  const f = S.filter, scoped = f.mine || f.type !== "all" || f.fields.size || f.tiers.size || f.q;
  $("#dep-scope").textContent = scoped ? "· filtered" : "· all venues";
}
function tickClock() {
  const d = new Date();
  $("#clock-time").textContent = fmt(d, { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
  $("#clock-date").textContent = `${fmt(d, { weekday: "short", day: "numeric", month: "short", year: "numeric" })} · ${LOCAL_TZ}`;
}

// ───────── toolbar
function renderFilters() {
  const box = $("#filters");
  if (S.view === "log") { box.hidden = true; return; }
  box.hidden = false;
  const f = S.filter;
  const types = [["all", "All"], ["conference", "Conferences"], ["journal", "Journals"], ["track", "Tracks"]]
    .map(([k, l]) => `<button type="button" class="${f.type === k ? "on" : ""}" data-type="${k}">${l}</button>`).join("");
  const fields = FIELD_ORDER.map((a) => `<button type="button" class="fchip f-${a} ${f.fields.has(a) ? "on" : ""}" data-field="${a}"><span class="dot"></span>${FIELDS[a].short}</button>`).join("");
  const tiers = ["A*", "A", "B"].map((t) => `<button type="button" class="fchip ${f.tiers.has(t) ? "on" : ""}" data-tier="${t}">${t}</button>`).join("");
  let right = "";
  if (S.view === "venues") {
    right = `<label class="toggle"><input type="checkbox" id="group" ${S.group ? "checked" : ""}> Group by field</label>
      <label class="toggle">Sort <select class="tb-select" id="sort">${Object.entries(SORTS).map(([k, s]) => `<option value="${k}" ${S.sort === k ? "selected" : ""}>${s.label}</option>`).join("")}</select></label>`;
  } else {
    right = `<div class="seg">${["list", "calendar", "year"].map((m) => `<button type="button" data-mode="${m}" class="${S.datesMode === m ? "on" : ""}">${m[0].toUpperCase() + m.slice(1)}</button>`).join("")}</div>`;
  }
  const t = (k, l) => `<label class="toggle"><input type="checkbox" data-show="${k}" ${S.show[k] ? "checked" : ""}> ${l}</label>`;
  const row3 = S.view === "dates" ? `<div class="tb-row">${t("deadlines", "Deadlines")}${t("events", "Conferences")}${t("milestones", "Notifications & other dates")}${S.datesMode === "list" ? t("past", "Show past") : ""}
      <span class="tb-spacer"></span><span class="legend"><span><i class="lg-dl"></i>Deadline</span><span><i class="lg-ev"></i>Conference</span><span><i class="lg-ms"></i>Other</span><span><i class="lg-est"></i>Estimated</span></span></div>` : "";
  box.innerHTML = `
    <div class="tb-row">
      <div class="search">${SEARCH_ICON}<input id="q" type="search" placeholder="Search venues, topics, papers…" value="${esc(f.q)}" aria-label="Search"></div>
      <div class="seg">${types}</div>
      <span class="tb-spacer"></span>${right}
    </div>
    <div class="tb-row">
      <span class="tb-label">Field</span><div class="chips">${fields}</div>
      <span class="tb-label">Tier</span><div class="chips">${tiers}</div>
      <label class="toggle"><input type="checkbox" id="mine" ${f.mine ? "checked" : ""}> Starred only <span class="muted">(${S.picked.size})</span></label>
      <span class="tb-spacer"></span><span class="result-count" id="count"></span>
    </div>${row3}`;
}

// ───────── overview table
function dueCell(v) {
  if (v.kind === "journal") return `<span class="rolling">Rolling</span><span class="sub">Submit any time</span>`;
  const d = v.next_deadline;
  if (!d) return `<span class="na">Not announced</span>`;
  const t = timeLeft(d);
  return `<div class="duecell">${flaps(t.num, "sm " + flapCls(d))}<span class="u">${t.unit}</span></div><span class="sub">${approx(d)}${fDay(d.date)} · ${esc(d.label)}</span>`;
}
function meetCell(v) {
  if (v.kind === "journal") return `<span class="na">—</span>`;
  const e = v.next_event;
  if (!e) {
    const tba = v.editions.find((x) => !x.start && x.year >= new Date().getFullYear());
    return tba ? `<span class="when">${tba.year}</span><span class="sub">Dates not announced</span>` : `<span class="na">—</span>`;
  }
  const now = todayIso(), live = e.start <= now && (e.end || e.start) >= now;
  return `<span class="when">${approx(e)}${fRange(e.start, e.end)}</span><span class="sub">${live ? "Happening now · " : ""}${esc(e.location || "Location TBA")}</span>`;
}
function rowHtml(v) {
  const kindTag = v.kind === "conference" ? "" : `<span class="kind-tag">${v.kind}</span>`;
  return `<tr class="vrow ${S.drawer === v.id ? "active" : ""}" data-go="${v.id}">
    <td class="c-star"><button type="button" class="star ${S.picked.has(v.id) ? "on" : ""}" data-star="${v.id}" title="Star (for filtering & export)" aria-pressed="${S.picked.has(v.id)}">${S.picked.has(v.id) ? "★" : "☆"}</button></td>
    <td class="c-name"><div class="vn"><b>${esc(v.short)}</b>${kindTag}<span class="nm">${esc(v.name)}</span></div></td>
    <td class="c-tier">${tierBadge(v.tier)}</td>
    <td class="c-fields"><div class="fields">${v.areas.map(fieldPill).join("")}</div></td>
    <td class="c-due">${dueCell(v)}</td>
    <td class="c-meet">${meetCell(v)}</td>
    <td class="r c-h5">${v.h5 ?? '<span class="na">–</span>'}</td>
    <td class="r c-acc">${v.acceptance ? Math.round(v.acceptance.rate * 100) + "%" : '<span class="na">–</span>'}</td>
  </tr>`;
}
function renderVenues() {
  const list = visible().sort(SORTS[S.sort].cmp);
  const cnt = $("#count"); if (cnt) cnt.textContent = `${list.length} of ${S.venues.length} venues`;
  if (!list.length) { $("#main").innerHTML = `<div class="card empty-state">Nothing matches. Try removing a filter.</div>`; return; }
  let body = "";
  if (S.group) {
    for (const a of FIELD_ORDER) {
      const rows = list.filter((v) => v.areas[0] === a);
      if (!rows.length) continue;
      body += `<tr class="group-row"><td colspan="8"><div class="gh f-${a}"><span class="dot"></span>${FIELDS[a].label}<small>${rows.length}</small></div></td></tr>`;
      body += rows.map(rowHtml).join("");
    }
  } else body = list.map(rowHtml).join("");
  $("#main").innerHTML = `<div class="card table-card"><table class="vt">
    <thead><tr><th class="c-star"></th><th>Venue</th><th>Tier</th><th class="c-fields">Field</th><th>Next deadline</th><th>Next conference</th><th class="r c-h5" title="Google Scholar h5-index">h5</th><th class="r c-acc" title="Acceptance rate, latest edition">Accept.</th></tr></thead>
    <tbody>${body}</tbody></table></div>`;
}

// ───────── drawer (venue details)
function editionStatus(e) {
  const now = todayIso(), fin = e.end || e.start;
  if (fin && fin < now) return ["Last held", "past"];
  if (e.start && e.start <= now && fin >= now) return ["Happening now", "now"];
  if (e.dates.some((d) => d.submission && d.due_utc >= nowIso())) return ["Accepting submissions", "open"];
  return [e.dates.some((d) => d.submission) ? "Submissions closed" : "Upcoming", "closed"];
}
function editionHtml(v, e) {
  const [label, cls] = editionStatus(e);
  const now = nowIso();
  const rows = e.dates.map((d) => {
    const gone = d.due_utc < now;
    return `<li class="${d.submission ? "subm" : ""} ${gone ? "gone" : ""}" title="Your time: ${esc(localDue(d.due_utc))} (${esc(LOCAL_TZ)})">
      <span class="mk"></span><span class="lb">${esc(d.label)}</span>
      <span class="dt">${approx(d)}${fDay(d.date, { wd: true })}<small>${d.time || "23:59"} ${esc(d.tz || "AoE")}</small></span>
      ${gone ? '<span class="count past">passed</span>' : countPill(d)}</li>`;
  }).join("");
  const checked = e.checked_at ? `Checked ${ago(e.checked_at)} by ${esc(e.checked_by)}.` : "Not yet checked by Hermes.";
  const links = [e.url ? `<a href="${esc(e.url)}" target="_blank" rel="noopener">Website</a>` : "", e.source && e.source !== e.url ? `<a href="${esc(e.source)}" target="_blank" rel="noopener">Source</a>` : ""].filter(Boolean).join(" · ");
  return `<div class="ed f-${v.areas[0]}">
    <div class="ed-h"><b>${esc(v.short)} ${e.year}</b><span class="meta">${approx(e)}${fRange(e.start, e.end)} · ${esc(e.location || "Location TBA")}</span><span class="st ${cls}">${label}</span></div>
    ${rows ? `<ul class="kd">${rows}</ul>` : ""}
    <div class="ed-note">${e.notes ? esc(e.notes) + " " : ""}${links ? links + " · " : ""}${checked}</div>
  </div>`;
}
function relevantEditions(v) {
  const now = todayIso(), last = v.last_event?.year;
  return v.editions.filter((e) => e.year === last || (e.end || e.start || `${e.year}-12-31`) >= now).reverse();
}
function drawerCount(v) {
  if (v.kind === "journal") return `<div class="dr-count"><span class="lbl">Submission</span><span class="what">Rolling, submit any time</span><span class="status sched">Open</span></div>`;
  const d = v.next_deadline;
  if (!d) return `<div class="dr-count"><span class="lbl">Next deadline</span><span class="what">Not announced yet</span></div>`;
  const t = timeLeft(d), [scls, slabel] = statusOf(d);
  return `<div class="dr-count"><span class="lbl tl">Time left</span><span class="cnt">${flaps(t.num, flapCls(d), true)}<span class="lbl">${t.unit}</span></span>
    <span class="what">${esc(v.short)} ${d.year} · ${esc(d.label)}<small>${approx(d)}${fDay(d.date, { wd: true })} · ${d.time || "23:59"} ${esc(d.tz || "AoE")}</small></span>
    <span class="status ${scls}">${slabel}</span></div>`;
}
function drawerHtml(v) {
  const ne = v.next_event;
  const stat = (label, val, sub) => `<div class="stat"><span>${label}</span><b>${val}</b>${sub ? `<small>${sub}</small>` : ""}</div>`;
  const stats = [
    v.kind === "journal" ? stat("Publisher", esc((v.publisher || "—").split("·")[0]), v.open_access ? "open access" : "")
      : stat("Next conference", ne ? `${approx(ne)}${fRange(ne.start, ne.end).replace(/ \d{4}$/, "")}` : "—", ne ? esc(ne.location || "location TBA") : ""),
    stat("Acceptance", v.acceptance ? `${(v.acceptance.rate * 100).toFixed(1)}%` : "—", v.acceptance ? `${v.acceptance.year}` : v.kind === "journal" ? "not published" : ""),
    stat("h5-index", v.h5 ?? "—", v.h5 ? "Google Scholar" : ""),
  ].join("");
  const eds = v.kind === "journal"
    ? `<div class="rolling-box"><b>Rolling submissions</b><span>No deadlines. Submit whenever the paper is ready. ${esc(v.cadence || "")}</span></div>`
    : relevantEditions(v).map((e) => editionHtml(v, e)).join("") || `<p class="muted">No editions on record yet.</p>`;
  const papers = (v.examples || []).length
    ? `<ul class="papers">${v.examples.map((p) => `<li><a href="${esc(p.url || "#")}" target="_blank" rel="noopener">${esc(p.title)}</a><span>${esc(p.authors || "")}${p.year ? ` · ${p.year}` : ""}${p.note ? ` · ${esc(p.note)}` : ""}</span></li>`).join("")}</ul>`
    : `<p class="muted">No examples yet.</p>`;
  const facts = [];
  if (v.cadence) facts.push(["Cadence", esc(v.cadence)]);
  if (v.publisher) facts.push(["Publisher", esc(v.publisher) + (v.open_access === true ? " · open access" : "")]);
  if (v.rank_note) facts.push(["Ranking", esc(v.rank_note)]);
  if (v.parent && S.byId[v.parent]) facts.push(["Part of", `<a href="#" data-go="${v.parent}">${esc(S.byId[v.parent].short)}</a>`]);
  if (v.acceptance?.source) facts.push(["Acceptance source", `<a href="${esc(v.acceptance.source)}" target="_blank" rel="noopener">${esc(new URL(v.acceptance.source).hostname)}</a>${v.acceptance.note ? ` · ${esc(v.acceptance.note)}` : ""}`]);
  if (v.h5_source) facts.push(["h5 source", esc(v.h5_source)]);
  const links = (v.links || []).map((l) => `<a class="btn sm" href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.label)}</a>`).join("");
  return `<header class="dr-head f-${v.areas[0]}">
      <div class="titles"><div class="pills">${tierBadge(v.tier)}${v.areas.map(fieldPill).join("")}${v.kind !== "conference" ? `<span class="pill">${v.kind}</span>` : ""}</div>
        <h2>${esc(v.short)}</h2><p>${esc(v.name)}</p></div>
      <div class="acts">
        <button type="button" class="star ${S.picked.has(v.id) ? "on" : ""}" data-star="${v.id}" title="Star">${S.picked.has(v.id) ? "★" : "☆"}</button>
        <a class="btn sm primary" href="${esc(v.url)}" target="_blank" rel="noopener">Website ↗</a>
        <button type="button" class="icon-btn" data-close aria-label="Close">×</button></div>
      ${drawerCount(v)}
    </header>
    <div class="dr-body f-${v.areas[0]}">
      <p class="lede">${esc(v.summary)}</p>
      <div class="stats">${stats}</div>
      <section class="dr-sec"><h3>${v.kind === "journal" ? "Submission" : "Editions & key dates"}</h3>${eds}</section>
      <section class="dr-sec"><h3>What gets published</h3><p>${esc(v.scope)}</p></section>
      <section class="dr-sec"><h3>How submission works</h3><p>${esc(v.submission)}</p></section>
      <section class="dr-sec"><h3>Papers to get a feel</h3>${papers}</section>
      <section class="dr-sec"><h3>Details</h3><dl class="facts">${facts.map(([k, x]) => `<dt>${k}</dt><dd>${x}</dd>`).join("")}</dl></section>
      ${links ? `<section class="dr-sec"><h3>Links</h3><div class="links">${links}</div></section>` : ""}
    </div>`;
}
function openDrawer(id) {
  const v = S.byId[id]; if (!v) return;
  S.drawer = id;
  $("#drawer").innerHTML = drawerHtml(v);
  $("#drawer-wrap").hidden = false;
  document.body.classList.add("noscroll");
  document.querySelectorAll(".vrow.active").forEach((r) => r.classList.remove("active"));
  document.querySelector(`.vrow[data-go="${id}"]`)?.classList.add("active");
  $("#drawer .dr-body").scrollTop = 0;
}
function closeDrawer() {
  S.drawer = null;
  $("#drawer-wrap").hidden = true;
  document.body.classList.remove("noscroll");
  document.querySelectorAll(".vrow.active").forEach((r) => r.classList.remove("active"));
  if (location.hash.startsWith("#/v/")) history.replaceState(null, "", "#/");
}

// ───────── dates
function collectItems() {
  const out = [], vis = visible(), shown = new Set(vis.map((v) => v.id));
  for (const v of vis) {
    if (v.kind === "journal") continue;
    const sameAsParent = v.parent && shown.has(v.parent); // a track meets with its parent: don't draw the conference twice
    for (const e of v.editions) {
      if (S.show.events && e.start && !sameAsParent) out.push({ type: "event", v, e, start: e.start, end: e.end || e.start, est: isEst(e) });
      for (const d of e.dates) {
        const type = d.submission ? "deadline" : "milestone";
        if ((type === "deadline" && S.show.deadlines) || (type === "milestone" && S.show.milestones))
          out.push({ type, v, e, d, start: d.date, end: d.date, est: isEst(d) });
      }
    }
  }
  return out.sort((a, b) => byStr(a.start, b.start) || (a.type === "event" ? 1 : -1));
}
const itemTitle = (it) => (it.type === "event" ? `${it.v.short} ${it.e.year} · conference` : `${it.v.short} ${it.e.year} · ${it.d.label}`);
function renderDates() {
  const items = collectItems();
  const cnt = $("#count"); if (cnt) cnt.textContent = "";
  ({ list: renderList, calendar: renderCalendar, year: renderYear })[S.datesMode](items);
}

function itemRow(it, now = todayIso(), nowZ = nowIso()) {
  const live = it.type === "event" && it.start < now && it.end >= now;
  const day = pday(live ? now : it.start);
  let meta, pill, past;
  if (it.type === "event") {
    past = it.end < now;
    meta = `${fRange(it.start, it.end)} · ${esc(it.e.location || "Location TBA")}`;
    pill = live ? `<span class="count soon">happening now</span>` : `<span class="count ${past ? "past" : ""}">${relDays(daysTo(it.start))}</span>`;
  } else {
    past = it.d.due_utc < nowZ;
    meta = `${it.d.time || "23:59"} ${esc(it.d.tz || "AoE")} · your time ${esc(localDue(it.d.due_utc))}`;
    pill = it.type === "deadline" ? countPill(it.d) : `<span class="count ${past ? "past" : ""}">${relDays(daysTo(it.start))}</span>`;
  }
  const what = it.type === "event" ? "Conference" : it.d.label + (it.type === "deadline" ? " deadline" : "");
  return `<li class="item f-${it.v.areas[0]} ${it.est ? "est" : ""} ${past ? "past" : ""}" data-go="${it.v.id}">
    <div class="datebox"><small>${fmt(day, { weekday: "short" })}</small><b>${day.getDate()}</b></div>
    <span class="mk-${it.type}"></span>
    <div class="it-main"><div class="title">${esc(it.v.short)} ${it.e.year} <span>· ${esc(what)}</span>${it.est ? '<span class="est-tag">≈ est.</span>' : ""}</div><div class="meta">${meta}</div></div>
    ${pill}</li>`;
}
function renderList(items) {
  const now = todayIso(), nowZ = nowIso();
  const shown = items.filter((it) => S.show.past || it.end >= now || (it.d && it.d.due_utc >= nowZ));
  if (!shown.length) { $("#main").innerHTML = `<div class="card empty-state">No dates for this selection.</div>`; return; }
  let html = "", month = "";
  for (const it of shown) {
    const live = it.type === "event" && it.start < now && it.end >= now;
    const key = (live ? now : it.start).slice(0, 7);
    if (key !== month) {
      if (month) html += "</ul>";
      month = key;
      const d = pday(key + "-01");
      html += `<div class="month">${fmt(d, { month: "long" })} <span>${d.getFullYear()}</span></div><ul class="items">`;
    }
    html += itemRow(it, now, nowZ);
  }
  $("#main").innerHTML = `<div class="card dl-list">${html}</ul></div>`;
}

function renderCalendar(items) {
  const m = S.month, startOff = (m.getDay() + 6) % 7;
  const gridStart = new Date(m); gridStart.setDate(1 - startOff);
  const last = new Date(m.getFullYear(), m.getMonth() + 1, 0);
  const weeks = Math.ceil((startOff + last.getDate()) / 7);
  const now = todayIso();
  let html = `<div class="card cal"><div class="cal-head"><h3>${fmt(m, { month: "long", year: "numeric" })}</h3>
    <button class="btn sm" data-cal="-1" type="button" aria-label="Previous month">‹</button><button class="btn sm" data-cal="0" type="button">Today</button><button class="btn sm" data-cal="1" type="button" aria-label="Next month">›</button></div>
    <div class="cal-dow">${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => `<span>${d}</span>`).join("")}</div>`;
  for (let w = 0; w < weeks; w++) {
    const days = Array.from({ length: 7 }, (_, i) => { const d = new Date(gridStart); d.setDate(gridStart.getDate() + w * 7 + i); return d; });
    const a = iso(days[0]), b = iso(days[6]);
    const bg = days.map((d) => `<div class="${d.getMonth() !== m.getMonth() ? "out" : ""} ${iso(d) === now ? "today" : ""}"></div>`).join("");
    let fg = days.map((d, i) => `<span class="dn ${d.getMonth() !== m.getMonth() ? "out" : ""} ${iso(d) === now ? "today" : ""}" style="grid-column:${i + 1}"><b>${d.getDate()}</b></span>`).join("");
    const lanes = [];
    items.filter((it) => it.type === "event" && it.start <= b && it.end >= a).forEach((it) => {
      const s = Math.max(0, Math.round((pday(it.start) - days[0]) / DAY)), e = Math.min(6, Math.round((pday(it.end) - days[0]) / DAY));
      let lane = lanes.findIndex((end) => end < s); if (lane < 0) { lane = lanes.length; lanes.push(-1); } lanes[lane] = e;
      fg += `<div class="bar f-${it.v.areas[0]} ${it.est ? "est" : ""} ${it.start < a ? "cl" : ""} ${it.end > b ? "cr" : ""}" style="grid-column:${s + 1}/${e + 2};grid-row:${lane + 2}"
        data-go="${it.v.id}" title="${esc(itemTitle(it))} · ${esc(fRange(it.start, it.end))} · ${esc(it.e.location || "")}${it.est ? " (estimated)" : ""}">${esc(it.v.short)} ${it.e.year}${it.e.location ? " · " + esc(it.e.location) : ""}</div>`;
    });
    items.filter((it) => it.type !== "event" && it.start >= a && it.start <= b).forEach((it) => {
      const col = Math.round((pday(it.start) - days[0]) / DAY) + 1;
      fg += `<div class="chipc f-${it.v.areas[0]} ${it.type === "milestone" ? "ms" : ""} ${it.est ? "est" : ""}" style="grid-column:${col}" data-go="${it.v.id}"
        title="${esc(itemTitle(it))} · ${it.d.time || "23:59"} ${esc(it.d.tz)}${it.est ? " (estimated)" : ""}">${esc(it.v.short)} · ${esc(it.d.label)}</div>`;
    });
    html += `<div class="cal-week"><div class="cal-bg">${bg}</div><div class="cal-fg">${fg}</div></div>`;
  }
  const mStart = iso(m), mEnd = iso(last);
  const agenda = items.filter((it) => it.start <= mEnd && it.end >= mStart);
  html += `<div class="cal-agenda"><div class="month">This month <span>${agenda.length} ${agenda.length === 1 ? "date" : "dates"}</span></div>
    ${agenda.length ? `<ul class="items">${agenda.map((it) => itemRow(it)).join("")}</ul>` : `<div class="empty-state">Nothing this month.</div>`}</div>`;
  $("#main").innerHTML = html + "</div>";
}

function renderYear(items) {
  const from = today0(); from.setDate(1); from.setMonth(from.getMonth() - 1);
  const to = new Date(from); to.setMonth(to.getMonth() + 14);
  const span = to - from, pct = (s) => ((pday(s) - from) / span) * 100;
  const fIso = iso(from), tIso = iso(to);
  const rowsBy = new Map();
  for (const it of items.filter((x) => x.end >= fIso && x.start < tIso)) {
    if (!rowsBy.has(it.v.id)) rowsBy.set(it.v.id, []);
    rowsBy.get(it.v.id).push(it);
  }
  const venues = [...rowsBy.keys()].map((id) => S.byId[id]).sort(SORTS.deadline.cmp);
  if (!venues.length) { $("#main").innerHTML = `<div class="card empty-state">No dates in the next twelve months for this selection.</div>`; return; }
  let ticks = "", lines = "";
  for (let d = new Date(from); d < to; d.setMonth(d.getMonth() + 1)) {
    const p = pct(iso(d)), jan = d.getMonth() === 0;
    ticks += `<span class="m ${jan ? "y" : ""}" style="left:${p}%">${jan ? d.getFullYear() : fmt(d, { month: "short" })}</span>`;
    lines += `<i style="left:${p}%"></i>`;
  }
  lines += `<i class="now" style="left:${pct(todayIso())}%" title="Today"></i>`;
  const rows = venues.map((v) => {
    const its = rowsBy.get(v.id);
    const marks = its.map((it) => {
      const tip = `${esc(itemTitle(it))} · ${it.type === "event" ? esc(fRange(it.start, it.end)) : (it.est ? "≈ " : "") + fDay(it.start)}${it.est ? " (estimated)" : ""}`;
      if (it.type === "event") {
        const l = Math.max(0, pct(it.start)), r = Math.min(100, pct(iso(new Date(pday(it.end).getTime() + DAY))));
        return `<span class="y-ev ${it.est ? "est" : ""}" style="left:${l}%;width:${Math.max(0.4, r - l)}%" title="${tip}" data-go="${v.id}"></span>`;
      }
      return `<span class="${it.type === "deadline" ? "y-dl" : "y-ms"} ${it.est ? "est" : ""}" style="left:${pct(it.start)}%" title="${tip}" data-go="${v.id}"></span>`;
    }).join("");
    let label = "";
    const nd = v.next_deadline;
    if (nd && nd.date < tIso) { // label the next deadline, after its cluster (abstract + paper are often days apart)
      const lim = iso(new Date(pday(nd.date).getTime() + 21 * DAY));
      const end = its.filter((it) => it.type === "deadline" && it.start >= nd.date && it.start <= lim).reduce((m, it) => (it.start > m ? it.start : m), nd.date);
      label = `<span class="y-lbl" style="left:calc(${pct(end)}% + 11px)">${isEst(nd) ? "≈ " : ""}${fDay(nd.date, { yr: false })}</span>`;
    }
    return `<div class="yr-row f-${v.areas[0]}"><span class="yr-name" data-go="${v.id}"><span class="dot"></span>${esc(v.short)}</span><div class="yr-track">${marks}${label}</div></div>`;
  }).join("");
  $("#main").innerHTML = `<div class="card yr"><div class="yr-scroll"><div class="yr-inner"><div class="yr-axis"><span></span><div class="scale">${ticks}</div></div>
    <div class="yr-body"><div class="yr-lines">${lines}</div>${rows}</div></div></div></div>`;
}

// ───────── changes
function targetName(t) {
  if (t === "*") return "all venues";
  const [id, year] = t.split("/");
  return `${S.byId[id]?.short || id}${year ? " " + year : ""}`;
}
const ACTION_TEXT = { create: "added", update: "updated", verified: "checked", delete: "deleted", projected: "projected next edition of", seed: "loaded" };
function renderLog() {
  if (!S.changes.length) { $("#main").innerHTML = `<div class="card empty-state">No changes yet.</div>`; return; }
  $("#main").innerHTML = `<div class="card"><ul class="log">${S.changes.map((c) => `<li>
    <span class="avatar ${esc(c.actor)}">${esc(c.actor[0])}</span>
    <div><div class="head"><b>${esc(c.actor)}</b> <span class="act">${ACTION_TEXT[c.action] || esc(c.action)}</span> <b>${esc(targetName(c.target))}</b></div>
      ${c.action === "verified" ? "" : `<ul>${c.lines.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>`}
      ${c.reason ? `<div class="src">${esc(c.reason)}</div>` : ""}
      ${c.source ? `<div class="src">Source: <a href="${esc(c.source)}" target="_blank" rel="noopener">${esc(c.source)}</a></div>` : ""}</div>
    <time title="${esc(fmt(new Date(c.ts), { dateStyle: "medium", timeStyle: "short" }))}">${ago(c.ts)}</time></li>`).join("")}</ul></div>`;
}

// ───────── export
function exportUrl() {
  const f = $("#export form");
  const scope = f.querySelector("input[name=scope]:checked").value;
  const ids = scope === "picked" ? [...S.picked] : scope === "filter" ? visible().map((v) => v.id) : [];
  const p = new URLSearchParams();
  if (scope !== "all" && ids.length) p.set("venues", ids.join(","));
  p.set("what", [...f.querySelectorAll("input[name=what]:checked")].map((x) => x.value).join(",") || "deadlines");
  p.set("estimated", f.querySelector("input[name=estimated]").checked ? "true" : "false");
  p.set("alarms", [...f.querySelectorAll("input[name=alarm]:checked")].map((x) => x.value).join(","));
  p.set("name", scope === "picked" ? "Venues · starred" : scope === "filter" && ids.length !== S.venues.length ? "Venues · selection" : "Venues");
  return `${location.origin}/calendar.ics?${p}`;
}
function refreshExport() {
  const dlg = $("#export");
  $("#n-picked").textContent = S.picked.size;
  $("#n-filter").textContent = visible().length;
  $("#n-all").textContent = S.venues.length;
  const picked = dlg.querySelector("input[value=picked]");
  picked.disabled = S.picked.size === 0;
  if (picked.disabled && picked.checked) dlg.querySelector("input[value=filter]").checked = true;
  const url = exportUrl();
  $("#ics-download").href = url;
  $("#ics-url").textContent = url;
}

// ───────── events
function toggleStar(id) {
  S.picked.has(id) ? S.picked.delete(id) : S.picked.add(id);
  keep.set("picked", [...S.picked]);
  document.querySelectorAll(`[data-star="${id}"]`).forEach((b) => { const on = S.picked.has(id); b.classList.toggle("on", on); b.textContent = on ? "★" : "☆"; b.setAttribute("aria-pressed", on); });
  const lbl = $("#mine")?.parentElement?.querySelector(".muted"); if (lbl) lbl.textContent = `(${S.picked.size})`;
  if (S.filter.mine) { renderUpcoming(); renderMain(); }
}
document.addEventListener("click", (ev) => {
  const t = ev.target;
  if (t.closest("[data-close]")) { closeDrawer(); return; }
  const star = t.closest("[data-star]");
  if (star) { ev.stopPropagation(); toggleStar(star.dataset.star); return; }
  if (t.closest("a[href^='http'], a[href^='/']")) return;
  const el = t.closest("[data-type],[data-field],[data-tier],[data-mode],[data-cal],[data-go]");
  if (!el) return;
  const d = el.dataset;
  if (d.type) { S.filter.type = d.type; render(); }
  else if (d.field) { S.filter.fields.has(d.field) ? S.filter.fields.delete(d.field) : S.filter.fields.add(d.field); render(); }
  else if (d.tier) { S.filter.tiers.has(d.tier) ? S.filter.tiers.delete(d.tier) : S.filter.tiers.add(d.tier); render(); }
  else if (d.mode) { S.datesMode = d.mode; keep.set("datesMode", d.mode); history.replaceState(null, "", `#/dates/${d.mode}`); render(); }
  else if (d.cal) {
    S.month = d.cal === "0" ? (() => { const x = today0(); x.setDate(1); return x; })() : new Date(S.month.getFullYear(), S.month.getMonth() + Number(d.cal), 1);
    renderMain();
  }
  else if (d.go) { ev.preventDefault(); openDrawer(d.go); }
});
document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && S.drawer) closeDrawer(); });
document.addEventListener("change", (ev) => {
  const t = ev.target;
  if (t.id === "sort") { S.sort = t.value; keep.set("sort", S.sort); renderMain(); }
  else if (t.id === "group") { S.group = t.checked; keep.set("group", S.group); renderMain(); }
  else if (t.id === "mine") { S.filter.mine = t.checked; renderUpcoming(); renderMain(); }
  else if (t.dataset.show) { S.show[t.dataset.show] = t.checked; keep.set("show", S.show); renderMain(); }
  else if (t.closest("#export")) refreshExport();
});
document.addEventListener("input", (ev) => {
  if (ev.target.id === "q") { S.filter.q = ev.target.value; renderUpcoming(); renderMain(); }
});
$("#export-open").addEventListener("click", () => {
  const dlg = $("#export");
  if (S.picked.size) dlg.querySelector("input[value=picked]").checked = true;
  refreshExport(); dlg.showModal();
});
$("#ics-copy").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(exportUrl()); toast("Subscription link copied"); }
  catch { toast("Copy failed. Select the link and copy it manually"); }
});

tickClock();
setInterval(tickClock, 1000);
load();
setInterval(() => { if (!document.hidden) { renderUpcoming(); renderSync(); } }, 60_000);
