// Вкладка «Компьютер»: нагрузка, температура, память и занятие Claude Code.
(() => {
  "use strict";
  if (typeof App === "undefined" || typeof UI === "undefined" || typeof Net === "undefined") return;
  const EVERY = 2000, SLOW = 15000, SPAN = 120000, GAP = 6500, WARN = 75, BAD = 90;
  const IDLE = 15000;   // после такой паузы первый ответ сервера может быть старым замером
  const RETRY = 1300;   // за это время компьютер успевает сделать новый замер
  const W = 100, H = 40;
  const {t, el, svg, put, show} = UI;

  const pct = (u, all) => all > 0 ? Math.max(0, Math.min(100, u / all * 100)) : -1;
  const load = [["Высокая", "High"], ["Предельная", "Very high"]];
  const full = [["Занято много", "Mostly used"], ["Почти полная", "Almost full"]];
  const ITEMS = [
    {id: "cpu", name: ["Процессор", "CPU"], unit: "%", words: load, get: p => p.cpu},
    {id: "ram", name: ["Память", "Memory"], unit: "%", words: full, get: p => p.ram, mem: p => [p.ram_used, p.ram_total]},
    {id: "gpu", gpu: 1, name: ["Видеокарта", "GPU"], unit: "%", words: load, get: p => p.gpu},
    {id: "gpu_temp", gpu: 1, name: ["Температура видеокарты", "GPU temperature"], unit: "°", words: load, get: p => p.gpu_temp},
    {id: "vram", gpu: 1, name: ["Видеопамять", "GPU memory"], unit: "%", words: full,
      get: p => pct(p.vram_used, p.vram_total), mem: p => [p.vram_used, p.vram_total]}];
  const CL = {
    idle: ["Claude Code ничего не делает", "Claude Code is idle"], work: ["Claude Code работает", "Claude Code is working"],
    wait: ["Claude Code ждёт вашего ответа", "Claude Code is waiting for your answer"],
    bg: ["Claude Code работает в фоне", "Claude Code is working in the background"],
    done: ["Claude Code закончил", "Claude Code has finished"]};

  let root = null, ui = null, on = false, run = 0, timer = 0, fails = 0, answered = 0, last = null, old = false;
  let points = [];      // {at, v: {cpu, ram, ...}}

  const known = v => typeof v === "number" && isFinite(v) && v >= 0;
  const dec = n => (Math.round(n * 10) / 10).toLocaleString(UI.lang() === "ru" ? "ru-RU" : "en-US");
  const color = v => `var(--${v >= BAD ? "bad" : v >= WARN ? "warn" : "accent"})`;
  const css = (node, text) => { node.style.cssText = text; return node; };
  const attr = (node, name, value) => { if (node.getAttribute(name) !== String(value)) node.setAttribute(name, value); };
  const paint = (node, name, value) => { if (node["_" + name] !== value) { node["_" + name] = value; node.style[name] = value; } };

  function tile(item) {
    const name = t(...item.name);
    const value = css(el("b", {className: "num"}), "display:block;margin:2px 0 0;font-size:34px;line-height:1.15;font-weight:680");
    const fill = css(el("i", {}), "display:block;height:100%;width:0;transition:none");
    const bar = css(el("div", {className: "bar"}, fill), "height:8px;margin:8px 0");
    attr(bar, "role", "meter"); attr(bar, "aria-label", name); attr(bar, "aria-valuemin", 0); attr(bar, "aria-valuemax", 100);
    const mem = css(el("div", {className: "small dim"}), "font-size:13px");
    const pic = UI.icon("warn"), icon = css(el("span", {}, pic), "display:flex;flex:none"), text = el("span", {});
    css(pic, "width:16px;height:16px");
    const word = css(el("div", {className: "small"}, icon, text), "display:flex;align-items:center;gap:5px;min-height:21px;font-size:13px;font-weight:620");
    const pauses = svg("g", {fill: "var(--track)"});
    const line = svg("path", {fill: "none", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round", "vector-effect": "non-scaling-stroke"});
    const plot = svg("svg", {viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img"}, pauses, line);
    css(plot, "display:block;width:100%;height:44px;margin-top:6px;overflow:hidden;border-bottom:1px solid var(--line)");
    const range = css(el("div", {className: "small dim"}), "min-height:20px;margin-top:4px;font-size:13px;font-variant-numeric:tabular-nums");
    const box = el("section", {className: "card"}, css(el("h2", {className: "small dim", textContent: name}), "margin:0;font-weight:500"),
      value, bar, mem, word, plot, range);
    attr(box, "aria-label", name);
    css(box, "min-width:0;padding:14px;display:flex;flex-direction:column");
    plot.style.marginTop = "auto";
    show(mem, !!item.mem);
    return {item, name, box, value, bar, fill, mem, icon, text, word, plot, pauses, line, range};
  }

  function build() {
    const claude = css(el("p", {}), "margin:0;font-weight:650;overflow-wrap:anywhere"), more = css(el("p", {className: "small dim"}), "margin:2px 0 0;overflow-wrap:anywhere");
    attr(claude, "role", "status");
    const note = css(el("p", {className: "small warn"}), "margin:0"), tiles = ITEMS.map(tile);
    attr(note, "role", "status");
    const grid = css(el("div", {}, ...tiles.map(x => x.box)), "display:grid;grid-template-columns:repeat(auto-fit,minmax(min(136px,100%),1fr));gap:12px");
    const gpu = css(el("p", {className: "small dim"}), "margin:0");
    const hint = css(el("p", {className: "small dim"}), "margin:0");
    ui = {claude, more, note, tiles, grid, gpu, hint};
    root.replaceChildren(css(el("div", {}, el("div", {className: "card"}, claude, more), note, grid, gpu, hint), "display:grid;gap:12px;min-width:0"));
    draw();
  }

  // Линия рвётся там, где замеров не было, а сам перерыв закрашен.
  function trace(id, end) {
    const x = at => Math.round((1 - (end - at) / SPAN) * W * 100) / 100;
    let d = "", prev = null; const pauses = [];
    for (const p of points) {
      const v = p.v[id];
      if (prev && p.at - prev > GAP) { pauses.push([x(prev), x(p.at)]); d += "|"; }
      prev = p.at;
      if (!known(v)) { d += "|"; continue; }
      const y = Math.round((H - 1.5 - Math.min(100, v) / 100 * (H - 3)) * 100) / 100;
      // короткий отрезок нужен, чтобы одиночный замер был виден
      d += !d || d.endsWith("|") ? `M${x(p.at)} ${y}h.01` : `L${x(p.at)} ${y}`;
    }
    return {d: d.replace(/\|/g, ""), pauses};
  }

  function drawTile(x, end) {
    const {item} = x, v = last ? item.get(last) : -1, ok = known(v), n = Math.round(v), high = ok && v >= WARN;
    put(x.value, ok ? n + item.unit : "—");
    paint(x.value, "color", old || !ok ? "var(--dim)" : "");
    paint(x.fill, "width", (ok ? Math.min(100, v) : 0) + "%");
    paint(x.fill, "background", old ? "var(--dim)" : color(v));
    const m = item.mem && last ? item.mem(last) : null;
    const mem = m && m[1] > 0 ? t(`${dec(m[0])} из ${dec(m[1])} ГБ`, `${dec(m[0])} of ${dec(m[1])} GB`) : "";
    put(x.mem, mem || "\u00a0");
    const word = high ? t(...item.words[v >= BAD ? 1 : 0]) : ok ? "" : last ? t("Нет данных", "No data") : t("Измеряем…", "Measuring…");
    put(x.text, word); x.icon.style.display = high ? "flex" : "none";
    paint(x.word, "color", old || !high ? "var(--dim)" : color(v));
    if (ok) attr(x.bar, "aria-valuenow", Math.min(100, n)); else x.bar.removeAttribute("aria-valuenow");
    attr(x.bar, "aria-valuetext", [ok ? n + item.unit : "", mem, word].filter(Boolean).join(", "));

    const {d, pauses} = trace(item.id, end), vals = points.map(p => p.v[item.id]).filter(known).map(Math.round);
    attr(x.line, "d", d); attr(x.line, "stroke", old ? "var(--dim)" : color(v));
    x.pauses.replaceChildren(...pauses.map(([a, b]) => svg("rect", {x: a, y: 0, width: Math.max(0, b - a), height: H})));
    const lo = Math.min(...vals), hi = Math.max(...vals);
    const range = vals.length > 1 ? lo === hi ? t(`Всё время ${lo}${item.unit}`, `Steady at ${lo}${item.unit}`)
      : t(`От ${lo} до ${hi}${item.unit}`, `${lo} to ${hi}${item.unit}`) : "";
    put(x.range, range);
    attr(x.plot, "aria-label", `${x.name}. ${t("Последние 2 минуты", "Last 2 minutes")}${range ? ". " + range : ""}`);
    return pauses.length > 0;
  }

  function drawClaude(c) {
    const st = CL[c.st] ? c.st : "idle", sec = Math.max(0, c.sec || 0), more = [];
    const say = t(...CL[st]);
    put(ui.claude, c.svc === "chatgpt" ? say.replace("Claude Code", "ChatGPT") : say);
    ui.claude.className = old ? "dim" : st === "wait" ? "warn" : st === "idle" ? "dim" : "good";
    if (st !== "idle") {
      if (c.project) more.push(t(`Проект: ${c.project}`, `Project: ${c.project}`));
      const time = sec < 60 ? t(`${sec} сек`, `${sec} sec`) : UI.dur(sec);
      more.push(st === "done" ? t(`работал ${time}`, `worked for ${time}`) : time);
      if (c.count > 1) more.push(t(`сессий: ${c.count}`, `sessions: ${c.count}`));
    }
    put(ui.more, more.join(", ")); show(ui.more, more.length > 0);
  }

  let claude = null;
  function draw() {
    if (!ui) return;
    if (claude) drawClaude(claude); else { put(ui.claude, t("Получаем данные…", "Loading…")); ui.claude.className = "dim"; show(ui.more, false); }
    put(ui.note, old ? t("Нет связи с компьютером. Показаны последние полученные данные.", "Can't reach the computer. Showing the last data received.") : "");
    show(ui.note, old && !!last);
    const end = points.length ? points[points.length - 1].at : Date.now();
    // нет ни одного датчика видеокарты: вместо пустых плиток одно объяснение
    const none = !!last && !known(last.gpu) && !known(last.gpu_temp) && !(last.vram_total > 0);
    let paused = false;
    for (const x of ui.tiles) {
      const hidden = none && !!x.item.gpu;
      show(x.box, !hidden);
      if (!hidden) paused = drawTile(x, end) || paused;
    }
    const part = !!last && !none && ITEMS.some(i => i.gpu && !known(i.get(last)));
    put(ui.gpu, none ? t("Данных видеокарты нет. Поддерживаются только видеокарты NVIDIA.", "No GPU data. Only NVIDIA graphics cards are supported.")
      : part ? t("Видеокарта передаёт не все показатели.", "The graphics card doesn't report every value.") : "");
    show(ui.gpu, none || part);
    put(ui.hint, t("Линии показывают последние 2 минуты, пока открыта эта вкладка.", "The lines show the last 2 minutes while this tab is open.")
      + (paused ? t(" Закрашено время без замеров.", " Shaded areas are times without readings.") : ""));
  }

  function take(d) {
    const p = d && d.pc, at = Date.now(), fresh = at - answered < IDLE;
    if (d && d.claude) claude = d.claude;
    answered = at; old = false;
    // после паузы компьютер сначала отдаёт прежний замер, а новый делает следом
    if (!p || !fresh || !(p.ram_total > 0 || known(p.cpu))) { draw(); return RETRY; }
    last = p;
    const v = {}; for (const i of ITEMS) v[i.id] = i.get(p);
    points = points.filter(q => q.at < at && at - q.at <= SPAN);
    points.push({at, v});
    draw();
    return EVERY;
  }

  async function poll(id) {
    const start = Date.now(); let wait;
    try {
      const d = await Net.call("live");
      if (id !== run) return;
      fails = 0; wait = take(d);
    } catch (e) {
      if (id !== run) return;
      fails++; wait = Math.min(SLOW, EVERY * 2 ** fails);
      if (fails > 1 || !last) { old = true; draw(); }
      if (App.error) App.error(e && e.code || "net");
    }
    if (on && id === run) timer = setTimeout(poll, Math.max(500, wait - (Date.now() - start)), id);
  }

  function stop() { on = false; run++; clearTimeout(timer); }

  App.tab({
    id: "pc", order: 30, icon: "chip", title: ["Компьютер", "Computer"],
    mount(r) { root = r; build(); },
    show() { if (on) return; on = true; fails = 0; draw(); poll(++run); },
    hide: stop,
    lang() { if (root) build(); }
  });
})();
