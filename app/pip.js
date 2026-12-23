// Пип для страницы телефона: те же сценки, что на стике (firmware/limitstick/pip.h и scenes.h)
// Pip.mount(el, {set, reduced, level}) -> {state(name), set(name), level(0..1), destroy()}
(() => {
'use strict';
const W = 132, H = 136, OX = 2;                    // сцена стика 0..127 x 0..135, по краям место под контур
const TICK = 62, LOOP = 3840, FRAME = 33;          // 16 кадров/с; круг сценки; кадр стика, мс
const FUR = 0xEBA45A, DARK = 0xC97A38, CREAM = 0xFCE6C6, INK = 0x23150D, PINK = 0xF0A0A0, NOSE = 0xC9566B, WHITE = 0xFFFFFF;
const SHELL = 0x8A6242, SHELL2 = 0xA77B50, SEED = 0x6B4A30, NUT = 0xB5733C, CAP = 0xE3BE86, NUTLIGHT = 0xE09A5C;
// эти цвета подобраны так, чтобы их было видно и на светлой, и на тёмной странице
const WHEEL = 0x80593A, GLASS = 0x7F9793, SHINE = 0xC4D3CF, SWEAT = 0x4FA9E6, DIM = 0xA08A76, CRUMB = 0xC79A5E, LINE = 0x5A3418;
const STATES = ['work', 'bg', 'wait', 'done', 'idle', 'offline'], SETS = ['mix', 'seed', 'wheel', 'jar'];
const { sin, cos, abs, sqrt, floor, round, min, max, PI } = Math;
const clamp = v => min(1, max(0, v)), ease = v => (v = clamp(v), v * v * (3 - 2 * v));

// ---------- точки ----------
// kind: 0 — без контура, 1 — вокруг рисуется контур, 2 — контур не должен закрывать
let px = new Uint32Array(W * H), kind = new Uint8Array(W * H), K = 1, A = 1;
const jars = new Map();

function span(x0, x1, y, c) {
  if (y < 0 || y >= H) return;
  x0 = max(0, x0 + OX); x1 = min(W - 1, x1 + OX);
  const r = c >> 16, g = c >> 8 & 255, b = c & 255;
  for (let i = y * W + x0, e = y * W + x1; i <= e; i++) {
    if (A >= 1) { px[i] = (255 << 24 | b << 16 | g << 8 | r) >>> 0; kind[i] = K; continue; }
    const d = px[i], da = (d >>> 24) / 255, a = A + da * (1 - A);      // полупрозрачное поверх того, что есть
    const m = (n, o) => round((n * A + o * da * (1 - A)) / a);
    px[i] = (round(a * 255) << 24 | m(b, d >> 16 & 255) << 16 | m(g, d >> 8 & 255) << 8 | m(r, d & 255)) >>> 0;
    if (!kind[i]) kind[i] = K;
  }
}
const as = (k, a, fn) => { const k0 = K, a0 = A; K = k; A = a; fn(); K = k0; A = a0; };
const rect = (x, y, w, h, c) => { for (let i = 0; i < h; i++) span(x, x + w - 1, y + i, c); };
const bar = (x, y, w, h, c) => rect(round(x), round(y), max(1, round(w)), max(1, round(h)), c);
function el(x, y, rx, ry, c) {
  x = round(x); y = round(y); rx = max(1, round(rx)); ry = max(1, round(ry));
  for (let d = -ry; d <= ry; d++) { const w = round(rx * sqrt(1 - (d / (ry + .5)) ** 2)); span(x - w, x + w, y + d, c); }
}
function tri(ax, ay, bx, by, cx, cy, c) {
  const e = [[ax, ay, bx, by], [bx, by, cx, cy], [cx, cy, ax, ay]];
  for (let y = min(ay, by, cy), y1 = max(ay, by, cy); y <= y1; y++) {
    let l = 1e9, r = -1e9;
    for (const [x0, y0, x1, y2] of e) {
      if (y < min(y0, y2) || y > max(y0, y2)) continue;
      if (y0 === y2) { l = min(l, x0, x1); r = max(r, x0, x1); continue; }
      const x = x0 + (x1 - x0) * (y - y0) / (y2 - y0);
      l = min(l, x); r = max(r, x);
    }
    if (r >= l) span(round(l), round(r), y, c);
  }
}
function wide(x0, y0, x1, y1, r, c) {              // линия с круглыми концами, r — половина толщины
  const dx = x1 - x0, dy = y1 - y0, q = dx * dx + dy * dy || 1;
  for (let y = floor(min(y0, y1) - r); y <= max(y0, y1) + r; y++)
    for (let x = floor(min(x0, x1) - r); x <= max(x0, x1) + r; x++) {
      const k = clamp(((x - x0) * dx + (y - y0) * dy) / q);
      if ((x - x0 - dx * k) ** 2 + (y - y0 - dy * k) ** 2 <= r * r) span(x, x, y, c);
    }
}
function line(x0, y0, x1, y1, c) {
  const n = max(abs(x1 - x0), abs(y1 - y0), 1);
  for (let i = 0; i <= n; i++) { const x = round(x0 + (x1 - x0) * i / n); span(x, x, round(y0 + (y1 - y0) * i / n), c); }
}
function ring(cx, cy, r0, r1, c) {
  for (let y = -r1; y <= r1; y++) for (let x = -r1; x <= r1; x++) {
    const d = sqrt(x * x + y * y);
    if (d >= r0 - .5 && d <= r1 + .4) span(cx + x, cx + x, cy + y, c);
  }
}
const inset = (i, h, r) => { const d = max(r - i, i - (h - 1 - r), 0); return r - round(sqrt(max(0, r * r - d * d))); };
const roundRect = (x, y, w, h, r, c) => { for (let i = 0; i < h; i++) { const q = inset(i, h, r); span(x + q, x + w - 1 - q, y + i, c); } };
function frameRect(x, y, w, h, r, c) {             // рамка толщиной 2
  for (let i = 0; i < h; i++) {
    const q = inset(i, h, r);
    if (i < 2 || i > h - 3) { span(x + q, x + w - 1 - q, y + i, c); continue; }
    const p = max(q + 1, 2 + inset(i - 2, h - 4, r - 2) - 1);
    span(x + q, x + p, y + i, c); span(x + w - 1 - p, x + w - 1 - q, y + i, c);
  }
}
function outline() {
  const c = (255 << 24 | (LINE & 255) << 16 | (LINE >> 8 & 255) << 8 | LINE >> 16) >>> 0;
  for (let y = 0, i = 0; y < H; y++) for (let x = 0; x < W; x++, i++)
    if (!kind[i] && (x && kind[i - 1] === 1 || x < W - 1 && kind[i + 1] === 1 || y && kind[i - W] === 1 || y < H - 1 && kind[i + W] === 1)) px[i] = c;
}

// ---------- Пип ----------
let F = 0;                                          // номер кадра, как на стике
function pip(cx, cy, s, mood, cheeks, { lx = 0, ly = 0, chew = 0, ear = 0, rot = 0 } = {}) {
  const alert = mood === 'alert', party = mood === 'party', fi = floor(F), t = F * .12;
  if (alert) cx += 1.5 * sin(F * 1.1);
  const ca = cos(rot), sa = sin(rot), X = (u, v) => round(cx + (u * ca - v * sa) * s), Y = (u, v) => round(cy + (u * sa + v * ca) * s);
  const e = (x, y, rx, ry, c) => {
    if (!rot) return el(cx + x * s, cy + y * s, rx * s, ry * s, c);
    let ax = X(x + rx, y), ay = Y(x + rx, y);
    for (let i = 1; i <= 20; i++) {
      const u = x + rx * cos(i * PI / 10), v = y + ry * sin(i * PI / 10), nx = X(u, v), ny = Y(u, v);
      tri(X(x, y), Y(x, y), ax, ay, nx, ny, c); ax = nx; ay = ny;
    }
  };
  const b = (x, y, w, h, c) => {
    if (!rot) return bar(cx + x * s, cy + y * s, w * s, h * s, c);
    tri(X(x, y), Y(x, y), X(x + w, y), Y(x + w, y), X(x + w, y + h), Y(x + w, y + h), c);
    tri(X(x, y), Y(x, y), X(x, y + h), Y(x, y + h), X(x + w, y + h), Y(x + w, y + h), c);
  };
  ear += (alert ? -5 : mood === 'sleep' ? 4 : 0) + (fi % 130 < 6 ? 2 : 0);
  for (const k of [-1, 1]) { e(k * 33, -42 + ear, 16, 16, DARK); e(k * 33, -41 + ear, 8, 8, PINK); }
  if (alert || party) for (const k of [-1, 1]) e(k * 51, -14 + k * (party ? 5 * sin(t * 2) : 0), 9, 11, DARK);   // лапки вверх
  e(0, 0, 52, 47, FUR);
  e(0, -36, 9, 10, DARK); e(0, -26, 5, 9, DARK);
  cheeks = clamp(cheeks);
  if (mood === 'calm' && fi % 200 < 60) chew += 1.5 * sin(F * .6);
  for (const k of [-1, 1]) e(k * (24 + 15 * cheeks), 15 + chew * k, 10 + 19 * cheeks, 8 + 16 * cheeks, CREAM);
  b(-5, 19, 4, 11, WHITE); b(1, 19, 4, 11, WHITE);
  if (alert || party) e(0, 26, 7, 6, INK);
  e(-8, 14, 11, 9, 0xFFF3DF); e(8, 14, 11, 9, 0xFFF3DF);
  e(0, 7, 6, 4, NOSE);
  for (const k of [-1, 1]) {
    const x = k * 21 + lx, y = -9 + ly;
    if (mood === 'sleep' || fi % 120 < 4 && !alert) { b(x - 8, y, 16, 3, INK); continue; }
    if (party || mood === 'joy') { for (let i = -7; i <= 7; i++) b(x + i, y - 5 + i * i * .13, 1.5, 3.5, INK); continue; }
    if (alert) e(x, y, 11, 11, WHITE);
    e(x, y, 7, 7, INK);
    if (!alert) e(x + 2 + sin(t * .2), y - 3, 2.6, 2.6, WHITE);
    if (mood === 'tired' || mood === 'lost') b(x - 9, y - 9, 18, 8, FUR);
  }
}

// ---------- предметы ----------
const shadow = (x, y, rx, ry) => as(0, .25, () => el(x, y, rx, ry, DIM));
function zzz(x, y) {
  for (let i = 0; i < 3; i++) {
    const k = floor(F + i * 25) % 75, zx = x + floor(k / 6) - 3, zy = y - floor(k / 3) - 3;
    as(2, 1 - k / 100, () => { rect(zx, zy, 6, 1, DIM); for (let d = 1; d < 6; d++) rect(zx + 5 - d, zy + d, 2, 1, DIM); rect(zx, zy + 6, 6, 1, DIM); });
  }
}
function seed(x, y, r, a, c) {                      // острый верх, круглый низ, светлые полоски
  const ca = cos(a), sa = sin(a), X = (u, v) => round(x + u * ca - v * sa), Y = (u, v) => round(y + u * sa + v * ca), n = r > 9 ? 12 : 5;
  let pu = 0, pv = -r * 1.35;
  for (let i = 1; i <= n; i++) {
    const k = i / n, u = r * .72 * sin(PI * k ** 1.45), v = -r * 1.35 + r * 2.35 * k;
    tri(X(-pu, pv), Y(-pu, pv), X(pu, pv), Y(pu, pv), X(u, v), Y(u, v), c);
    tri(X(-pu, pv), Y(-pu, pv), X(-u, v), Y(-u, v), X(u, v), Y(u, v), c);
    pu = u; pv = v;
  }
  if (r < 5) return;
  for (const q of r > 9 ? [-1, 0, 1] : [0]) {
    const p = [[.2, -.75], [.42, .1], [.34, .6]].map(([u, v]) => [X(q * r * u, r * v), Y(q * r * u, r * v)]);
    for (let w = 0; w < (r > 9 ? 2 : 1); w++) for (let i = 0; i < 2; i++) line(p[i][0] + w, p[i][1], p[i + 1][0] + w, p[i + 1][1], CREAM);
  }
}
function jar(x, y, w, h, fill) {                    // семечек много, поэтому готовую горку запоминаем
  const level = floor(clamp(fill) * 25), key = [x, y, w, h, level].join();
  as(0, .16, () => roundRect(x, y, w, h, 9, GLASS));
  let list = jars.get(key);
  if (!list) {
    const p0 = px, k0 = kind;
    px = new Uint32Array(W * H); kind = new Uint8Array(W * H);
    let rnd = 7;
    const next = n => (rnd = (Math.imul(rnd, 1103515245) + 12345) >>> 0, (rnd >>> 16) % n), col = [SHELL, SHELL2, SEED, CREAM];
    const top = h - 4 - floor((h - 8) * level / 25);
    for (let yy = h - 6, row = 0; yy > top; yy -= 6, row++)
      for (let xx = 8; xx < w - 8; xx += 7) seed(x + xx + row % 2 * 3 - 1, y + yy + next(3) - 1, 4, (next(240) - 120) / 100, col[next(4)]);
    list = [];
    px.forEach((v, i) => { if (v && floor(i / W) < y + h) list.push(i, v); });
    px = p0; kind = k0;
    if (jars.size > 8) jars.clear();
    jars.set(key, list);
  }
  for (let i = 0; i < list.length; i += 2) { px[list[i]] = list[i + 1]; kind[list[i]] = 1; }
}
function glass(x, y, w, h, lid) {
  as(2, 1, () => { frameRect(x, y, w, h, 9, GLASS); rect(x + 6, y + 14, 2, 20, SHINE); });
  if (lid) { roundRect(x + 3, y - 7, w - 6, 9, 3, DARK); rect(x + 6, y - 5, w - 12, 2, FUR); }
}
const limb = (x0, y0, x1, y1, w, r) => { wide(x0, y0, x1, y1, w / 2, FUR); el(x1, y1, r + 1, r, DARK); };
function nuts() {
  for (const [x, y] of [[108, 122], [121, 122], [115, 111]]) {
    el(x, y, 6, 6, NUT);
    for (let d = -6; d <= -3; d++) { const w = floor(sqrt(36 - d * d)); span(x - w, x + w, y + d, CAP); }
    rect(x - 1, y - 8, 2, 2, CAP); rect(x - 3, y + 1, 2, 2, NUTLIGHT);
  }
}
function belly(x, y, g) {
  el(x, y - g / 2, 37, 27 + g / 2, FUR); el(x, y + 2 - g / 2, 28, 22 + g / 2, CREAM);
  bar(x - 1, y + 9, 3, 2, DARK);
  el(x - 23, 126, 10, 5, DARK); el(x + 23, 126, 10, 5, DARK);
}
function sitting(x) { el(x, 114, 25, 15, FUR); el(x, 117, 14, 11, CREAM); el(x - 13, 127, 8, 4, DARK); el(x + 13, 127, 8, 4, DARK); }
function wheel(cx, cy, r, a, foot, rim) {
  as(0, 1, () => {
    for (const q of [-1, 1]) wide(cx, cy, cx + q * r * .7, cy + r + foot, 2, WHEEL);
    for (let i = 0; i < 6; i++) { const b = a + i * PI / 3; wide(cx, cy, cx + cos(b) * (r - 3), cy + sin(b) * (r - 3), .8, WHEEL); }
    ring(cx, cy, r - rim, r, WHEEL);
  });
}
function crumbs(t, n, x, from, step, spread) {
  as(2, 1, () => { for (let i = 0; i < n; i++) { const k = (t * 4 + i * .37) % 1; bar(x + (i % 2 ? -1 : 1) * (from + i * step + spread * k), 108 + 14 * k * k, 2, 2, CRUMB); } });
}

// ---------- сценки: t — 0..1, ch — остаток лимита 0..1 ----------
const SCENES = {
  seed: {
    work(t, ch) {
      const n = sin(t * 24 * PI), d = round(n);
      shadow(62, 125, 40, 4);
      pip(62, 66, .88, 'calm', ch, { ly: 4, chew: 1.6 * n });
      seed(62, 100 + d, 15, 0, SHELL);
      el(48, 104 + d, 8, 7, DARK); el(76, 104 + d, 8, 7, DARK);
      crumbs(t, 6, 62, 12, 3, 14);
    },
    bg(t, ch) {                                     // тянется к орехам, не достаёт, вздыхает и пробует снова
      shadow(64, 129, 60, 3); nuts();
      const a = ease((t - .1) / .14) - ease((t - .52) / .1), shake = t > .26 && t < .52 ? sin(t * 32 * PI) : 0, lost = t > .54 && t < .96;
      belly(40, 104, 0); el(11, 108, 6, 5, DARK);
      const hx = 68 + 21 * a + shake, hy = 116 - 7 * a;
      pip(40 + 8 * a, 64 + 4 * (1 - a), .56, lost ? 'tired' : 'calm', ch, { lx: lost ? 0 : 6, ly: 3, ear: lost ? 5 * (1 - a) : 0 });
      limb(64 + 4 * a, 98, hx, hy, 8, 5);
      if (a > .8) {
        for (const d of [-3, 0, 3]) bar(hx + 5, hy + d - 1, 3, 2, DARK);
        as(2, 1, () => { for (let d = 0; d < 2; d++) bar(15 - d * 5, 44 + d * 8 + shake, 2, 4, SWEAT); });
      }
      if (t > .6 && t < .8) { const k = (t - .6) / .2; as(2, 1, () => el(84 + 10 * k, 82 - 4 * k, 2 + 2 * k, 1 + 2 * k, DIM)); }
    },
    idle(t, ch, empty) {
      shadow(64, 129, 60, 3); if (!empty) nuts();
      const g = 2 + 2 * sin(t * 2 * PI), d = round(g / 2);
      belly(44, 104, g); pip(44, 68 - d, .56, 'sleep', ch);
      el(15, 108 - d, 6, 5, DARK); el(73, 108 - d, 6, 5, DARK);
      zzz(82, 48);
    },
  },
  wheel: {
    work(t, ch) { wheel(62, 62, 56, F * .13, 8, 4); pip(62, 78 - 3 * abs(sin(F * .35)), .55, 'run', ch); },
    bg(t, ch) {                                     // лениво подкручивает одной лапой
      shadow(66, 129, 58, 3);
      const k = t * 3 % 1, b = .85 + .55 * (k < .45 ? ease(k / .45) : 1 - ease((k - .45) / .55));
      wheel(44, 68, 42, t * 2 * PI, 16, 3);
      el(97, 113, 23, 16, FUR); el(97, 116, 13, 12, CREAM); el(85, 127, 8, 4, DARK); el(109, 127, 8, 4, DARK);
      pip(97, 83, .5, 'calm', ch, { lx: -6, ly: 3, chew: 1.5 * sin(t * 12 * PI) });
      limb(81, 107, 44 + 42 * cos(b), 68 + 42 * sin(b), 7, 5);
      seed(106, 110, 6, 0, SHELL); el(112, 113, 5, 4, DARK);
    },
    idle(t, ch) {                                   // растянулся на животе перед колесом
      shadow(66, 129, 60, 3); wheel(46, 54, 42, PI / 6, 30, 3);
      const g = round(1.5 * sin(t * 2 * PI));
      el(15, 122, 4, 3, PINK); el(46, 113 - g / 2, 32, 14 + g / 2, FUR); el(26, 125, 11, 4, DARK);
      pip(90, 101 - g / 2, .5, 'sleep', ch, { rot: .22 });
      el(72, 125, 10, 4, DARK); el(96, 126, 10, 4, DARK);
      zzz(106, 66);
    },
  },
  jar: {                                            // уровень в банке — остаток лимита
    work(t, ch) {
      const n = sin(t * 24 * PI), d = round(n);
      shadow(63, 128, 60, 3); jar(4, 44, 50, 84, ch); glass(4, 44, 50, 84);
      sitting(90); pip(90, 80, .56, 'calm', ch, { ly: 4, chew: 2 * n });
      seed(90, 104 + d, 11, 0, SHELL); el(79, 107 + d, 6, 5, DARK); el(101, 107 + d, 6, 5, DARK);
      crumbs(t, 5, 90, 10, 3, 9);
    },
    bg(t, ch) {                                     // семечки сами сыплются в миску
      shadow(63, 128, 60, 3); jar(4, 20, 50, 62, ch); glass(4, 20, 50, 62, true);
      as(0, 1, () => { rect(9, 82, 4, 46, WHEEL); rect(45, 82, 4, 46, WHEEL); });
      rect(24, 81, 10, 6, DARK);
      for (let i = 0; i < 3; i++) { const k = (t * 3 + i / 3) % 1; seed(28 + i, 90 + 24 * k * k, 4, i + k * 5, [CREAM, SHELL2, SHELL][i]); }
      for (const x of [20, 25, 30, 35, 39]) seed(x, 116, 4, x, x % 2 ? CREAM : SHELL);
      for (let d = 0; d <= 13; d++) { const w = floor(14 * sqrt(1 - d * d / 169)); span(29 - w, 29 + w, 117 + d, FUR); }
      sitting(92); pip(92, 83, .56, 'joy', ch, { chew: 1.5 * sin(t * 12 * PI) });
      el(72, 109, 6, 5, DARK); el(112, 109, 6, 5, DARK);
    },
    idle(t, ch, empty) {                            // спит в банке на запасах; лимит кончился — банка пуста
      const x = 8, y = 27, w = 106, h = 102, g = round(sin(t * 2 * PI)), p = empty ? 119 : 108;
      shadow(63, 130, 60, 3); jar(x, y, w, h, empty ? 0 : .38);
      pip(61, (empty ? 90 : 81) - g, .64, 'sleep', ch);
      el(47, p, 10, 5, DARK); el(75, p, 10, 5, DARK);
      if (!empty) for (let i = 0; i < 9; i++) seed(22 + i * 10, 112 + i % 2 * 3, 4, i * .9, [SHELL, CREAM, SHELL2][i % 3]);
      glass(x, y, w, h);
      as(2, 1, () => rect(x + 8, y - 5, w - 16, 6, GLASS));
      roundRect(x + 3, y - 14, w - 6, 11, 3, DARK); rect(x + 6, y - 12, w - 12, 2, FUR);
      for (let i = x + 9; i < x + w - 8; i += 6) rect(i, y - 8, 2, 4, SEED);
      zzz(94, 58);
    },
  },
};
const MIX = { work: 'wheel', bg: 'seed', idle: 'jar' }, MOOD = { wait: 'alert', done: 'party', offline: 'lost' };

function paint(ctx, img, state, set, level, ms) {
  px.fill(0); kind.fill(0); K = 1; A = 1; F = ms / FRAME;
  if (MOOD[state]) {
    shadow(62, 125, 40, 4);
    pip(62, 78 - (state === 'done' ? 7 * abs(sin(F * .2)) : 0), .88, MOOD[state], level);
  } else {
    const empty = level <= 0;
    SCENES[set === 'mix' ? MIX[state] : set][state](ms % LOOP / LOOP, level, empty);
  }
  outline();
  new Uint32Array(img.data.buffer).set(px);
  ctx.putImageData(img, 0, 0);
}

function mount(host, opt = {}) {
  const cv = document.createElement('canvas'), ctx = cv.getContext('2d'), mq = matchMedia('(prefers-reduced-motion: reduce)');
  const img = ctx.createImageData(W, H);
  let state = 'idle', set = SETS.includes(opt.set) ? opt.set : 'mix', level = opt.level == null ? .7 : clamp(+opt.level || 0), timer = 0, dead = false;
  cv.width = W; cv.height = H;
  cv.setAttribute('aria-hidden', 'true');
  cv.style.cssText = 'display:block;margin:0 auto;image-rendering:pixelated';
  host.appendChild(cv);
  const still = () => opt.reduced == null ? mq.matches : !!opt.reduced;
  const fit = () => {                               // целое число точек экрана на точку рисунка
    const dpr = devicePixelRatio || 1, cs = getComputedStyle(host);
    const w = host.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    if (w > 0) cv.style.width = max(1, floor(w * dpr / W)) * W / dpr + 'px';
    cv.style.height = 'auto';
  };
  const run = () => {
    clearTimeout(timer); timer = 0;
    if (dead || document.hidden) return;
    paint(ctx, img, state, set, level, still() ? (state === 'done' ? 1320 : 1536) : performance.now());
    if (!still()) timer = setTimeout(run, TICK);
  };
  const ro = window.ResizeObserver ? new ResizeObserver(fit) : null;
  if (ro) ro.observe(host);
  document.addEventListener('visibilitychange', run);
  mq.addEventListener('change', run);
  fit(); run();
  return {
    state(name) { if (STATES.includes(name) && name !== state) { state = name; run(); } },
    set(name) { if (SETS.includes(name) && name !== set) { set = name; run(); } },
    level(v) { v = clamp(+v || 0); if (v !== level) { level = v; run(); } },       // остаток лимита: щёки и банка
    destroy() {
      if (dead) return;
      dead = true; clearTimeout(timer);
      if (ro) ro.disconnect();
      document.removeEventListener('visibilitychange', run);
      mq.removeEventListener('change', run);
      cv.remove();
    },
  };
}
window.Pip = { mount };
})();
