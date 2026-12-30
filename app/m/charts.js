// Вкладка "Графики": остаток лимита, расход по дням, карта часов
(() => {
"use strict";
const {el, svg, t} = UI;
const RANGES = {"5h": 18000, "24h": 86400, "7d": 604800, "30d": 2592000};
const GAP_MIN = 1200, DAYS = 14, EVERY = 60000;
const NODATA = ["Данные появятся, когда приложение немного поработает.", "Data appears once the app has been running for a while."];
const WD = [["пн", "вт", "ср", "чт", "пт", "сб", "вс"], ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]];

let root = null, box = {}, on = false, timer = 0, seq = 0, touching = false, late = false, drawing = false;
let metric = "1", range = "24h", ins = null, fail = null, homeKey = "";
const hist = {}, hist2 = {}, sel = {line: null, days: null, heat: null}, table = {line: false, days: false, heat: false};

const now = () => Net.now();
const loc = () => UI.lang() === "ru" ? "ru-RU" : "en-GB";
const dm = ts => new Date(ts * 1000).toLocaleDateString(loc(), {day: "numeric", month: "short"});
const pct = v => v.toLocaleString(loc(), {maximumFractionDigits: 1}) + "%";
const when = ts => (RANGES[range] > 18000 ? dm(ts) + ", " : "") + UI.hm(ts);
const wd = d => t(WD[0][d], WD[1][d]);
const css = (node, text) => { node.style.cssText = text; return node; };
const home = () => typeof App.home === "function" ? App.home() : null;
const GPT = "#4a90c4";                       // вторая линия, когда на графике оба
const both = () => { const h = home(); return h && h.gpt ? h.graph_svc : ""; };   // пусто, когда сервис один
const whose = s => both() ? (both() === "chatgpt" ? "ChatGPT: " : "Claude: ") + s[0].toLowerCase() + s.slice(1) : s;
const label = (x, y, text, anchor) => svg("text", {x, y, "text-anchor": anchor || "middle", "font-size": 12, fill: "var(--dim)"}, String(text));
const line = (x1, y1, x2, y2, more) => svg("line", Object.assign({x1, y1, x2, y2, stroke: "var(--line)"}, more));

// ---------- общее для трёх графиков ----------
/* Палец или мышь выбирают точку. pan-y оставляет вертикальную прокрутку браузеру:
   когда она началась, приходит pointercancel и выбор снимается. */
function scrub(g, o) {
  css(g, "display:block;width:100%;height:auto;touch-action:pan-y;-webkit-user-select:none;user-select:none;-webkit-tap-highlight-color:transparent");
  let cur = -1;
  const show = i => {
    cur = i; o.show(i);
    const k = i < 0 ? o.rest : i;
    g.setAttribute("aria-valuenow", k); g.setAttribute("aria-valuetext", o.text(k));
  };
  const pick = e => {
    const q = g.getBoundingClientRect(), vb = g.viewBox.baseVal;
    show(o.at((e.clientX - q.left) * vb.width / q.width, (e.clientY - q.top) * vb.height / q.height));
  };
  const end = () => { touching = false; if (late) { late = false; draw(); } };
  g.addEventListener("pointerdown", e => { touching = e.pointerType !== "mouse"; pick(e); });
  g.addEventListener("pointermove", pick);
  g.addEventListener("pointerup", end);
  g.addEventListener("pointercancel", () => { show(-1); end(); });
  g.addEventListener("pointerleave", e => { if (e.pointerType === "mouse") show(-1); });
  g.addEventListener("blur", () => { if (!drawing) show(-1); });
  g.addEventListener("keydown", e => {
    const step = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -(o.row || 1), ArrowDown: o.row || 1}[e.key];
    const from = cur < 0 ? o.rest : cur;
    const to = step ? from + step : e.key === "Home" ? 0 : e.key === "End" ? o.n - 1 : null;
    if (e.key === "Escape") return show(-1);
    if (to === null) return;
    e.preventDefault();
    if (to >= 0 && to < o.n) show(to);
  });
  show(o.start);
}
const canvas = (W, H, name, n) => svg("svg", {viewBox: `0 0 ${W} ${H}`, class: "chart", role: "slider", tabindex: 0,
  "aria-label": name, "aria-valuemin": 0, "aria-valuemax": n - 1, "aria-valuenow": 0});
const readout = () => css(el("p", {className: "small"}), "margin:0 0 6px;min-height:1.45em;font-variant-numeric:tabular-nums;font-weight:600");
const note = text => css(el("p", {className: "dim small", textContent: text}), "margin:8px 0 0");
const plot = (...kids) => css(el("div", {className: "plot"}, ...kids), "position:relative;min-width:0");

function grid(name, heads, rows) {
  const cell = (tag, text, i) => css(el(tag, {textContent: text}), `padding:8px 4px;border-bottom:1px solid var(--line);text-align:${i ? "right" : "left"};font-variant-numeric:tabular-nums`);
  const head = el("tr", {}, ...heads.map((h, i) => { const c = cell("th", h, i); c.setAttribute("scope", "col"); return c; }));
  const tab = css(el("table", {"aria-label": name}, el("thead", {}, head),
    el("tbody", {}, ...rows.map(r => el("tr", {}, ...r.map((c, i) => cell("td", c, i)))))), "width:100%;border-collapse:collapse;font-size:14px");
  const wrap = css(el("div", {role: "region", "aria-label": name}, tab), "max-height:320px;overflow:auto");
  wrap.tabIndex = 0;
  return wrap;
}
function tableButton(id, name) {
  const b = el("button", {className: "btn", textContent: t("Таблица", "Table")});
  b.type = "button";
  b.setAttribute("aria-label", t("Таблица", "Table") + ": " + name);
  const mark = () => { b.setAttribute("aria-pressed", String(table[id])); b.style.background = table[id] ? "var(--track)" : ""; };
  b.addEventListener("click", () => { table[id] = !table[id]; mark(); draw(); });
  mark();
  b.style.minHeight = "44px";
  return b;
}

function nothing(to, ready) {
  // ошибку с кнопкой показываем один раз, в первом пустом графике
  if (!ready && fail && to !== (hist[range] ? box.days : box.line)) to.replaceChildren(UI.empty(t("Нет данных", "No data")));
  else if (!ready && fail) {
    to.replaceChildren(UI.empty(UI.errText(fail)), UI.button(t("Повторить", "Try again"), {icon: "refresh", kind: "plain", onclick: load}));
  } else if (!ready) {
    to.replaceChildren(css(el("div", {className: "skeleton", role: "status", "aria-label": t("Загрузка", "Loading")}), "min-height:120px"));
  } else to.replaceChildren(UI.empty(t(...NODATA)));
}
// Замена графика без потери фокуса клавиатуры
function put(to, ...kids) {
  const had = to.contains(document.activeElement) && document.activeElement.classList.contains("chart");
  drawing = true;
  to.replaceChildren(...kids);
  const g = had && to.querySelector("svg.chart");
  if (g) g.focus({preventScroll: true});
  drawing = false;
}

// ---------- сколько оставалось ----------
function drawLine() {
  const svc = both(), own = svc !== "chatgpt", wide = ((own ? home() : home().gpt) || {}).win > 86400, to = box.line, i = wide ? 2 : +metric, sec = RANGES[range], data = hist[range], T = now(), x0 = T - sec;
  box.metric.hidden = wide;            // окно одно, выбирать не из чего
  if (!data) return nothing(to, false);
  const pts = data.filter(p => p[0] >= x0).map(p => [p[0], Math.max(0, Math.min(100, 100 - p[i]))]);
  if (!pts.length) return nothing(to, true);
  const name = t("Сколько оставалось", "How much was left") + ", " + (i === 1 ? t("5 часов", "5 hours") : t("Неделя", "Week"));
  if (table.line) return put(to, grid(name, [t("Время", "Time"), t("Осталось", "Left")],
    pts.slice().reverse().map(p => [dm(p[0]) + ", " + UI.hm(p[0]), Math.round(p[1]) + "%"])));

  const more = svc === "both" ? hist2[range] || [] : [], i2 = more.length && home().gpt.win > 86400 ? 2 : i, gap2 = Math.max(GAP_MIN, sec / 60);
  const pts2 = more.filter(p => p[0] >= x0).map(p => [p[0], Math.max(0, Math.min(100, 100 - p[i2]))]);
  const at2 = v => pts2.reduce((a, p) => Math.abs(p[0] - v) < gap2 && (!a || Math.abs(p[0] - v) < Math.abs(a[0] - v)) ? p : a, null);   // ChatGPT на тот же момент
  const h = home(), f = h && h.forecast || {}, fut = own && range === "5h" && i === 1 && h && h.session_reset > T;
  const x1 = fut ? h.session_reset : Math.max(T, pts[pts.length - 1][0]);
  const W = to.clientWidth || 300, H = 220, l = 32, r = 8, top = 8, b = 24;
  const X = v => l + (v - x0) / (x1 - x0) * (W - l - r), Y = v => top + (100 - v) / 100 * (H - top - b);
  const g = canvas(W, H, name, pts.length);
  for (const v of [0, 25, 50, 75, 100]) g.append(line(l, Y(v), W - r, Y(v)), label(l - 6, Y(v) + 4, v, "end"));
  const n = W < 480 ? 3 : 5;
  for (let k = 0; k <= n; k++) {
    const v = x0 + (x1 - x0) * k / n;
    g.append(label(X(v), H - 5, sec > 86400 ? dm(v) : UI.hm(v), k ? k === n ? "end" : "middle" : "start"));
  }
  // разрывы там, где данных не было; сброс виден по скачку остатка вверх
  const gap = Math.max(GAP_MIN, sec / 60), segs = [[pts[0]]], resets = [];
  for (let k = 1; k < pts.length; k++) {
    const a = pts[k - 1], p = pts[k];
    if (p[0] - a[0] > gap) { segs.push([p]); continue; }
    if (p[1] - a[1] >= 2) resets.push(p[0]);
    segs[segs.length - 1].push(p);
  }
  for (const s of segs) {
    const a = X(s[0][0]).toFixed(1), z = X(s[s.length - 1][0]).toFixed(1);
    if (s.length === 1) { g.append(svg("circle", {cx: a, cy: Y(s[0][1]), r: pts.length === 1 ? 4 : 2, fill: "var(--accent)"})); continue; }
    const d = s.map((p, k) => (k ? "L" : "M") + X(p[0]).toFixed(1) + " " + Y(p[1]).toFixed(1)).join("");
    g.append(svg("path", {d: `${d}L${z} ${Y(0)}L${a} ${Y(0)}Z`, fill: "var(--accent)", "fill-opacity": .14}),
      svg("path", {d, fill: "none", stroke: "var(--accent)", "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round"}));
  }
  let run = [];
  const flush = () => { if (run.length > 1) g.append(svg("path", {d: run.map((p, k) => (k ? "L" : "M") + X(p[0]).toFixed(1) + " " + Y(p[1]).toFixed(1)).join(""), fill: "none", stroke: GPT, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round"})); run = []; };
  for (const p of pts2) { if (run.length && p[0] - run[run.length - 1][0] > gap) flush(); run.push(p); }
  flush();
  const dense = i === 1 && range === "30d", full = resets.length <= 8, notes = [];
  if (!dense) for (const v of resets) g.append(line(X(v), full ? top : Y(0) - 9, X(v), Y(0),
    full ? {stroke: "var(--dim)", "stroke-dasharray": "4 4"} : {stroke: "var(--dim)", "stroke-width": 2}));
  if (svc === "both") notes.push(t("Оранжевая линия: Claude, голубая: ChatGPT.", "Orange line: Claude, blue line: ChatGPT."));
  if (dense) notes.push(t("Сбросы 5-часового лимита отмечены на отрезках до 7 дней.", "Resets of the 5-hour limit are marked on ranges up to 7 days."));
  else if (resets.length) notes.push(full ? t("Пунктир: сброс лимита.", "Dashed line: limit reset.") : t("Чёрточки внизу: сбросы лимита.", "Marks at the bottom: limit resets."));
  if (fut) {
    notes.push(t("Правый край: сброс в ", "Right edge: reset at ") + UI.hm(h.session_reset) + ".");
    if (f.rate != null && f.proj != null && h.session_left != null) {
      const e = h.eta > T ? [h.eta, 0] : [h.session_reset, Math.max(0, 100 - f.proj)];
      g.append(line(X(T), Y(h.session_left), X(e[0]), Y(e[1]), {stroke: "var(--accent)", "stroke-width": 2, "stroke-dasharray": "2 6", "stroke-linecap": "round"}));
      notes.push(t("Точки: прогноз.", "Dots: forecast."));
    }
  }
  if (segs.length > 1) notes.push(t("В разрывах данных нет.", "Gaps mean no data."));

  const cross = line(0, top, 0, Y(0), {stroke: "var(--ink)", visibility: "hidden"});
  const dot = svg("circle", {r: 5, fill: "var(--accent)", stroke: "var(--card)", "stroke-width": 2, visibility: "hidden"}), out = readout();
  g.append(cross, dot);
  const near = v => pts.reduce((a, p, k) => Math.abs(p[0] - v) < Math.abs(pts[a][0] - v) ? k : a, 0);
  const two = v => { const p = at2(v); return p ? Math.round(p[1]) + "%" : "—"; };
  const text = k => `${svc === "both" ? `Claude ${Math.round(pts[k][1])}%, ChatGPT ${two(pts[k][0])}` : Math.round(pts[k][1]) + "%"} · ${when(pts[k][0])}`;
  scrub(g, {n: pts.length, rest: pts.length - 1, start: sel.line === null ? -1 : near(sel.line), text,
    at: x => near(x0 + (x - l) / (W - l - r) * (x1 - x0)),
    show(k) {
      sel.line = k < 0 ? null : pts[k][0];
      for (const e of [cross, dot]) e.setAttribute("visibility", k < 0 ? "hidden" : "visible");
      if (k >= 0) {
        const x = X(pts[k][0]);
        cross.setAttribute("x1", x); cross.setAttribute("x2", x); dot.setAttribute("cx", x); dot.setAttribute("cy", Y(pts[k][1]));
      }
      out.textContent = k < 0 ? t("Последнее: ", "Latest: ") + text(pts.length - 1) : text(k);
    }});
  put(to, out, plot(g), ...(notes.length ? [note(notes.join(" "))] : []));
}

// ---------- расход по дням ----------
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
function lastDays() {
  // дни без записей остаются в ряду пустыми, чтобы шаг по оси был ровным
  const have = new Map(ins.days), today = iso(new Date(now() * 1000)), last = ins.days.length ? ins.days[ins.days.length - 1][0] : today;
  const end = new Date((last > today ? last : today) + "T12:00:00"), out = [];
  for (let k = DAYS - 1; k >= 0; k--) {
    const d = new Date(end); d.setDate(d.getDate() - k);
    const key = iso(d); out.push([d / 1000, have.has(key) ? have.get(key) : null]);
  }
  return out;
}
function drawDays() {
  const to = box.days;
  if (!ins) return nothing(to, false);
  const ds = lastDays(), name = t("Расход по дням, % недельного лимита", "Daily use, % of the weekly limit");
  if (!ds.some(d => d[1] !== null)) return nothing(to, true);
  const val = d => d[1] === null ? t("нет данных", "no data") : pct(d[1]);
  if (table.days) return put(to, grid(name, [t("День", "Day"), t("Расход", "Used")], ds.slice().reverse().map(d => [dm(d[0]), val(d)])));
  const W = to.clientWidth || 300, H = 150, b = 24, top = 20, max = Math.max(5, ...ds.map(d => d[1] || 0)), bw = W / DAYS, base = H - b;
  const g = canvas(W, H, name, DAYS), bars = [], out = readout();
  g.append(line(0, top, W, top), label(0, top - 6, pct(max), "start"), line(0, base, W, base));
  ds.forEach(([, v], k) => {
    const h = v > 0 ? Math.max(2, v / max * (base - top)) : 0, w = Math.min(24, bw - 3), x = k * bw + (bw - w) / 2, y = base - h, q = Math.min(4, h);
    const bar = h ? svg("path", {d: `M${x} ${base}V${y + q}Q${x} ${y} ${x + q} ${y}H${x + w - q}Q${x + w} ${y} ${x + w} ${y + q}V${base}Z`, fill: "var(--accent)"})
      : svg("rect", {x, y: base - 1, width: w, height: 2, fill: "var(--dim)", "fill-opacity": v === null ? 0 : 1});
    bars.push(bar); g.append(bar);
  });
  g.append(label(0, H - 5, dm(ds[0][0]), "start"), label(6.5 * bw, H - 5, dm(ds[6][0])), label(W, H - 5, dm(ds[DAYS - 1][0]), "end"));
  const text = k => `${val(ds[k])} · ${dm(ds[k][0])}`;
  scrub(g, {n: DAYS, rest: DAYS - 1, start: sel.days === null ? -1 : sel.days, text,
    at: x => Math.max(0, Math.min(DAYS - 1, Math.floor(x / bw))),
    show(k) {
      sel.days = k < 0 ? null : k;
      bars.forEach((e, j) => e.setAttribute("opacity", k < 0 || j === k ? 1 : .45));
      out.textContent = text(k < 0 ? DAYS - 1 : k);
    }});
  put(to, out, plot(g));
}

// ---------- карта часов ----------
function drawHeat() {
  const to = box.heat;
  if (!ins) return nothing(to, false);
  const cells = [].concat(...ins.heat), max = Math.max(0, ...cells), best = cells.indexOf(max);
  const name = t("Когда вы тратите больше всего", "When you use it most");
  if (!(max > 0)) return nothing(to, true);
  const span = k => `${wd(Math.floor(k / 24))}, ${k % 24}:00–${k % 24 + 1}:00`;
  if (table.heat) return put(to, grid(name, [t("Время", "Time"), t("Расход, % лимита на 5 часов", "Used, % of the 5-hour limit")],
    cells.map((v, k) => [v, k]).filter(c => c[0] > 0).sort((a, c) => c[0] - a[0]).map(([v, k]) => [span(k), Math.round(v) + "%"])));
  const W = to.clientWidth || 300, l = 32, rh = 24, H = 7 * rh + 22, cw = (W - l) / 24, g = canvas(W, H, name, 168), out = readout();
  for (let d = 0; d < 7; d++) {
    g.append(label(0, d * rh + 16, wd(d), "start"));
    for (let h = 0; h < 24; h++) {
      const v = ins.heat[d][h], at = {x: l + h * cw + .75, y: d * rh + 1, width: cw - 1.5, height: rh - 2, rx: 2};
      g.append(svg("rect", Object.assign({fill: "var(--track)"}, at)));
      if (v > 0) g.append(svg("rect", Object.assign({fill: "var(--accent)", "fill-opacity": (.18 + .82 * v / max).toFixed(2)}, at)));
    }
  }
  for (const h of [0, 6, 12, 18]) g.append(label(l + h * cw, H - 5, h + ":00", "start"));
  const frame = svg("rect", {width: cw + 1, height: rh, rx: 3, fill: "none", stroke: "var(--ink)", "stroke-width": 2, visibility: "hidden"});
  g.append(frame);
  const clamp = (v, m) => Math.max(0, Math.min(m, Math.floor(v))), text = k => `${Math.round(cells[k])}% · ${span(k)}`;
  scrub(g, {n: 168, row: 24, rest: best, start: sel.heat === null ? -1 : sel.heat, text,
    at: (x, y) => clamp(y / rh, 6) * 24 + clamp((x - l) / cw, 23),
    show(k) {
      sel.heat = k < 0 ? null : k;
      frame.setAttribute("visibility", k < 0 ? "hidden" : "visible");
      if (k >= 0) { frame.setAttribute("x", l + k % 24 * cw - .5); frame.setAttribute("y", Math.floor(k / 24) * rh); }
      out.textContent = k < 0 ? t("Самое активное время: ", "Busiest time: ") + span(best) : text(k);
    }});
  put(to, out, plot(g), note(t("Сумма за 30 дней, % лимита на 5 часов. Чем насыщеннее цвет, тем больше расход.", "Total for 30 days, % of the 5-hour limit. Stronger colour means more use.")));
}

function drawHits() {
  const to = box.hits;
  if (!ins || !ins.since) return nothing(to, !!ins);
  const kids = [el("p", {textContent: t("За 30 дней лимит кончался: ", "Limit reached in 30 days: ") + ins.hits})];
  css(kids[0], "margin:0;font-weight:600");
  if (now() - ins.since < 29 * 86400) kids.push(note(t("Данные есть с ", "Data available since ") + dm(ins.since)));
  to.replaceChildren(...kids);
}

// ---------- вкладка ----------
function draw() {
  if (!root || !on) return;
  if (touching) { late = true; return; }
  drawLine(); drawDays(); drawHeat(); drawHits();
}
async function load() {
  const my = ++seq, r = range;
  const got = await Promise.all([Net.call("history", {range: r}), Net.call("insights", {}), both() === "both" ? Net.call("history", {range: r, svc: "chatgpt"}) : Promise.resolve({points: []})].map(p => p.then(d => ({d}), e => ({e}))));
  if (my !== seq || !on) return;
  if (got[0].d) hist[r] = got[0].d.points || [];
  if (got[1].d) ins = got[1].d;
  if (got[2].d) hist2[r] = got[2].d.points || [];
  const bad = got.find(x => x.e);
  fail = bad ? bad.e && bad.e.code || "net" : null;
  if (fail && App.error) App.error(fail);
  draw();
}
function build() {
  box = {};
  for (const k of ["line", "days", "heat", "hits"]) box[k] = css(el("div", {}), "min-width:0;margin-top:12px");
  const names = {line: t("Сколько оставалось", "How much was left"), days: t("Расход по дням, % недельного лимита", "Daily use, % of the weekly limit"), heat: t("Когда вы тратите больше всего", "When you use it most")};
  const tools = (...kids) => css(el("div", {}, ...kids), "display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:8px");
  names.days = whose(names.days); names.heat = whose(names.heat); built = both();
  const m = UI.seg([["1", t("5 часов", "5 hours")], ["2", t("Неделя", "Week")]], metric, v => { metric = String(v); sel.line = null; draw(); });
  const r = UI.seg([["5h", t("5 ч", "5h")], ["24h", t("24 ч", "24h")], ["7d", t("7 дн.", "7d")], ["30d", t("30 дн.", "30d")]], range,
    v => { range = v; sel.line = null; fail = null; draw(); load(); });
  box.metric = m; m.setAttribute("aria-label", t("Лимит", "Limit")); r.setAttribute("aria-label", t("Отрезок времени", "Time range"));
  root.replaceChildren(
    UI.card(names.line, tools(m, r, tableButton("line", names.line)), box.line),
    UI.card(names.days, tools(tableButton("days", names.days)), box.days),
    UI.card(names.heat, tools(tableButton("heat", names.heat)), box.heat),
    UI.card(t("Сколько раз лимит кончался", "How many times the limit ran out"), box.hits));
}
let width = 0, built = "";
function resized() {
  const w = box.line ? box.line.clientWidth : 0;
  if (w && w !== width) { width = w; draw(); }
}
function mount(node) {
  root = node; build();
  if (typeof ResizeObserver === "function") new ResizeObserver(() => requestAnimationFrame(resized)).observe(root);
  else addEventListener("resize", resized);
  const dark = matchMedia("(prefers-color-scheme:dark)");
  if (dark.addEventListener) dark.addEventListener("change", draw);
  if (App.on) App.on("home", () => {
    const h = home(), f = h && h.forecast || {}, key = h ? [h.session_reset, h.session_left, h.eta, f.proj].join() : "";
    if (built !== both()) { build(); if (on) { draw(); load(); } }      // выбор сменили в настройках
    if (key === homeKey) return;
    homeKey = key;
    if (on && range === "5h" && metric === "1") { if (touching) late = true; else drawLine(); }
  });
}
function show() {
  on = true; if (built !== both()) build(); draw(); load();
  clearInterval(timer); timer = setInterval(load, EVERY);
}
function hide() { on = false; touching = late = false; seq++; clearInterval(timer); timer = 0; }

App.tab({id: "charts", order: 10, icon: "chart", title: ["Графики", "Charts"], mount, show, hide, lang() { if (root) { build(); draw(); } }});
})();
