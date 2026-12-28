/* The game page. The plant itself is in plant.js; nothing here changes how it behaves. */
(() => {
  const { Shift, makeNight, playback, clock } = createPlant(DATA);
  const W = WORDS, MOVES = DATA.limits.MAX_CALLS - 1, END = DATA.limits.SHIFT_SECONDS;
  // The nights the AI models worked, in a fixed order. Every five nights bring five different alarms.
  const ORDER = ["bearing_sensor_wrong", "boiler_tube_rupture", "cooling_pump_worn", "fuel_batch_change", "drum_level_transmitter_wrong",
    "condenser_air_leak", "soot_blowing", "spray_valve_stuck", "warm_oil", "feed_pump_worn",
    "steam_temp_sensor_wrong", "oil_leak", "load_swing", "steam_flow_meter_wrong", "warm_river",
    "feed_suction_blocked", "condenser_pressure_sensor_wrong", "drum_drain_valve_leaking", "oil_pump_worn", "late_combustion"];
  const HOME_ZONE = { water_balance: "drum", drum_level: "drum", condenser: "condenser", steam_temperature: "steam", bearings: "turbine" };
  const CONTROL_ZONE = { drum_drain_valve_leaking: "drum", feed_pump_worn: "feed", drum_level_transmitter_wrong: "drum",
    cooling_pump_worn: "condenser", spray_valve_stuck: "steam", steam_temp_sensor_wrong: "steam", oil_pump_worn: "turbine" };
  const CHARTS = {
    water_balance: ["STEAM_FLOW", "FEED_FLOW", "MAKEUP_FLOW", "DRAUGHT_FAN_LOAD"],
    drum_level: ["DRUM_LEVEL_A", "DRUM_LEVEL_B", "DRUM_LEVEL_C", "FEED_PUMP_SUCTION"],
    condenser: ["CONDENSER_PRESSURE", "HOTWELL_TEMP", "EJECTOR_AIR_FLOW", "COOLING_WATER_OUT"],
    steam_temperature: ["STEAM_TEMP_A", "STEAM_TEMP_B", "SPRAY_FLOW", "FLUE_GAS_TEMP"],
    bearings: ["BEARING_1_METAL", "BEARING_2_METAL", "BEARING_3_METAL", "OIL_PRESSURE"],
  };
  const EXTRA_CHART = { oil_leak: "OIL_TANK_LEVEL", warm_oil: "OIL_COOLER_OUT", bearing_sensor_wrong: null, cooling_pump_worn: null,
    warm_river: "COOLING_WATER_IN", load_swing: "LOAD_TARGET", soot_blowing: "SOOT_BLOWER_STEAM", spray_valve_stuck: "SPRAY_DEMAND" };
  const TRUTHS = ["must_trip", "can_fix", "lying_sensor", "harmless"];
  const FAMILY_NAMES = { water_balance: "Water and steam", drum_level: "Drum level", condenser: "Condenser",
    steam_temperature: "Steam temperature", bearings: "Bearings" };
  const calm = matchMedia("(prefers-reduced-motion: reduce)"), narrow = matchMedia("(max-width: 1023px)");

  // ------------------------------------------------------------------------------ small helpers

  const $ = id => document.getElementById(id);
  const app = $("app"), sheet = $("sheet");

  function h(tag, props, ...children) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "class") el.className = v;
      else if (k === "checked" || k === "disabled" || k === "value") el[k] = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const c of children.flat(3)) if (c !== null && c !== undefined && c !== false) el.append(c);
    return el;
  }
  function svg(tag, attrs, ...children) {
    const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
    el.append(...children);
    return el;
  }
  const say = text => { $("live").textContent = text; };
  const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
  const nights = n => `${n} ${n === 1 ? "night" : "nights"}`;
  const plainName = m => m.name.replace(/\s*\(.*\)$/, "").replace(/, (no thinking|low effort)$/, "");
  const tagName = t => W.tags[t][0];
  const UNIT = { C: "°C" };
  const unit = t => UNIT[DATA.tags[t][0]] || DATA.tags[t][0];
  function fmt(t, v) {
    let s = v.toFixed(DATA.tags[t][1]);
    if (Number(s) === 0) s = s.replace("-", "");
    return t.startsWith("DRUM_LEVEL") && Number(s) > 0 ? "+" + s : s;
  }
  const fmtUnit = (t, v) => `${fmt(t, v)} ${unit(t)}`;
  const wait = ms => new Promise(r => setTimeout(r, calm.matches ? 0 : ms));

  // ------------------------------------------------------------------------------ what is kept

  const KEY = "trip-or-hold/1";
  let saved = { mode: "clues", first: { clues: {}, strict: {} }, fresh: { clues: [0, 0], strict: [0, 0] }, current: null };
  try {
    const old = JSON.parse(localStorage.getItem(KEY));
    if (old && old.first && old.first.clues && old.first.strict && old.fresh) saved = { ...saved, ...old };
  } catch { /* a private window: the game works, it only forgets */ }
  function keep() { try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch { /* same */ } }

  // ------------------------------------------------------------------------------ one night

  let S = null;            // the night on screen
  let busy = false;

  const label = where => where.i !== undefined ? `Night ${where.i + 1}` : "A new night";
  const nightOf = where => where.i !== undefined ? makeNight(ORDER[where.i], 1) : makeNight(where.cause, where.seed);
  const strict = () => S.mode === "strict";
  const movesLeft = () => MOVES - S.shift.calls.length;

  function openNight(where, mode, calls = []) {
    const night = nightOf(where), shift = new Shift(night, true);
    shift.start();
    S = { where, mode, night, shift, zone: narrow.matches && mode === "clues" ? null : HOME_ZONE[night.family], chart: null, ruled: new Set(), reports: [], done: [],
      panel: null, trends: {}, pins: new Set(), firstAlarm: shift.new_alarms[0][1], pick: null, wrong: new Set() };
    for (const c of calls) if (shift.open) apply(c.tool, c.args);
    remember();
    scrollTo(0, 0);
    drawNight();
    if (shift.over || movesLeft() <= 0) finishSheet();
  }

  function remember() {
    saved.mode = S.mode;
    saved.current = { where: S.where, mode: S.mode, calls: S.shift.calls.map(c => ({ tool: c.tool, args: c.args })) };
    keep();
  }

  /** Does one thing on the plant and notes what the player now knows. */
  function apply(tool, args) {
    const s = S.shift, answer = s.call(tool, args);
    if (tool === "read_panel") S.panel = { t: s.t, now: s.readings };
    if (tool === "trend") for (const t of args.tags) S.trends[t] = s.t;
    if (tool === "field_check") S.reports.unshift({ t: s.t, spot: args.spot, text: answer });
    if (tool === "operate" && !answer.startsWith("ERROR")) S.done.push(doneText(args));
    if (tool === "trip_unit") S.done.push("Plant shut down");
    return answer;
  }
  function doneText({ action, value }) {
    const done = W.actions[action][1];
    if (action === "use_level_transmitter") return `${done} ${value === "MEDIAN" ? "the middle one" : value}`;
    if (action === "use_steam_temp_sensor") return `${done} ${value}`;
    if (action === "set_load") return `${done} ${value} MW`;
    return done;
  }

  async function act(tool, args = {}) {
    if (busy || !S.shift.open || S.shift.over) return;
    if (movesLeft() <= 0) return finishSheet();
    busy = true;
    const from = S.shift.t, alarms = S.shift.new_alarms.length;
    apply(tool, args);
    remember();
    drawNight(from);
    await runClock(from, S.shift.t);
    busy = false;
    drawNight();
    const s = S.shift, fresh = s.new_alarms.slice(alarms).map(a => W.alarms[a[1]][0]);
    let news = `${clock(s.t)}.`;
    if (tool === "field_check") news += ` ${cap(S.reports[0].text)}`;
    if (tool === "operate") news += ` ${S.done[S.done.length - 1]}.`;
    if (fresh.length) news += ` New alarm: ${fresh.join(", ")}.`;
    say(news);
    if (s.over || movesLeft() <= 0 || s.t >= END) finishSheet();
  }

  async function runClock(from, to) {
    if (calm.matches || to <= from) return;
    const long = Math.min(900, 250 + (to - from) * 1.4), start = performance.now();
    await new Promise(done => {
      const step = now => {
        const k = Math.min(1, (now - start) / long);
        showClock(from + (to - from) * k);
        if (k < 1) requestAnimationFrame(step); else done();
      };
      requestAnimationFrame(step);
      setTimeout(done, long + 400);
    });
  }
  function showClock(t) {
    const c = document.querySelector("[data-clock]"), b = document.querySelector("[data-bar]");
    if (c) c.textContent = clock(t);
    if (b) b.style.transform = `scaleX(${t / END})`;
  }

  // ------------------------------------------------------------------------------ readings

  /** What the player may see of a tag: null, or {start, now, at}. */
  function seen(tag) {
    const s = S.shift;
    if (!strict()) return { start: s.history[0][1][tag], now: s.readings[tag], at: s.t };
    if (!S.panel) return null;
    const ago = m => s.history[Math.max(0, Math.floor(S.panel.t / 60) - m)][1][tag];
    return { start: ago(15), mid: ago(5), now: S.panel.now[tag], at: S.panel.t };
  }
  function moved(tag) {
    if (strict()) return false;
    const v = seen(tag);
    return Math.abs(v.now - v.start) >= W.steps[tag];
  }
  function points(tag) {
    const all = S.shift.history.map(([t, r]) => [t, r[tag]]);
    if (!strict()) return S.shift.t % 60 ? [...all, [S.shift.t, S.shift.readings[tag]]] : all;
    const at = S.trends[tag];
    return at === undefined ? null : all.filter(([t]) => t <= at && t >= at - 1800 && (at - t) % 180 < 60);
  }

  // ------------------------------------------------------------------------------ charts

  function ticks(lo, hi, n) {
    const raw = (hi - lo) / n, p = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(x => x * p).find(x => x >= raw);
    const out = [];
    for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-6; v += step) out.push(Math.abs(v) < step / 1e6 ? 0 : v);
    return [out, Math.max(0, Math.ceil(-Math.log10(step) - 1e-9), step / p === 2.5 ? 1 - Math.floor(Math.log10(p)) : 0)];
  }

  /** lines: [{name, cls, points}], marks: [[t, text]]. A thin line chart with a crosshair that also follows the finger. */
  function chart(tag, lines, marks = [], height = 132) {
    const box = h("div", { class: "chart", role: "img", "aria-label": chartText(tag, lines) });
    const tip = h("div", { class: "tip", hidden: true });
    let width = 0;
    const draw = () => {
      const w = box.clientWidth;
      if (!w || w === width) return;
      width = w;
      const values = lines.flatMap(l => l.points.map(p => p[1])), room = W.steps[tag] * 2.5;
      let lo = Math.min(...values), hi = Math.max(...values);
      const limits = W.limits[tag] || [];
      for (const x of limits) if (x > lo - (hi - lo) * 0.35 && x < hi + (hi - lo) * 0.35 && hi - lo > room) { lo = Math.min(lo, x); hi = Math.max(hi, x); }
      if (hi - lo < room) { const mid = (hi + lo) / 2; lo = mid - room / 2; hi = mid + room / 2; }
      const pad = (hi - lo) * 0.08;
      lo -= pad; hi += pad;
      const [ys, digits] = ticks(lo, hi, 3);
      const left = 12 + 7.2 * Math.max(...ys.map(y => y.toFixed(digits).length)), right = 10, top = 10, bottom = 22;
      const t0 = Math.min(...lines.map(l => l.points[0][0])), t1 = Math.max(t0 + 900, ...lines.map(l => l.points[l.points.length - 1][0]));
      const X = t => left + (t - t0) / (t1 - t0) * (w - left - right), Y = v => top + (hi - v) / (hi - lo) * (height - top - bottom);
      const el = svg("svg", { width: w, height, viewBox: `0 0 ${w} ${height}`, "aria-hidden": "true" });
      for (const y of ys) {
        el.append(svg("line", { class: "grid", x1: left, x2: w - right, y1: Y(y), y2: Y(y) }));
        el.append(svg("text", { class: "tick", x: left - 6, y: Y(y) + 4, "text-anchor": "end" }, y.toFixed(digits)));
      }
      const every = [300, 600, 900, 1800].find(s => (t1 - t0) / s <= (w < 420 ? 4 : 7)) || 1800;
      for (let t = Math.ceil(t0 / every) * every; t <= t1; t += every)
        el.append(svg("text", { class: "tick", x: Math.min(X(t), w - 16), y: height - 6, "text-anchor": t === t0 ? "start" : "middle" }, clock(t)));
      for (const x of limits) if (x > lo && x < hi) {
        el.append(svg("line", { class: "limit", x1: left, x2: w - right, y1: Y(x), y2: Y(x) }));
        el.append(svg("text", { class: "tick halo", x: w - right, y: Y(x) + (Y(x) < 26 ? 14 : -5), "text-anchor": "end" }, "shuts itself down"));
      }
      const over = [];
      for (const [t, text] of marks) if (t >= t0 && t <= t1) {
        el.append(svg("line", { class: "mark", x1: X(t), x2: X(t), y1: top, y2: height - bottom }));
        const end = X(t) > w - 70;
        over.push(svg("text", { class: "tick halo", x: X(t) + (end ? -4 : 4), y: top + 8, "text-anchor": end ? "end" : "start" }, text));
      }
      for (const l of lines) el.append(svg("polyline", { class: `line ${l.cls}`, points: l.points.map(([t, v]) => `${X(t).toFixed(1)},${Y(v).toFixed(1)}`).join(" ") }));
      el.append(...over);
      const hair = svg("line", { class: "hair", y1: top, y2: height - bottom, x1: -9, x2: -9 }), dots = lines.map(l => svg("circle", { class: `dot ${l.cls}`, r: 4, cx: -9, cy: -9 }));
      el.append(hair, ...dots);
      const move = e => {
        const r = el.getBoundingClientRect(), t = t0 + (e.clientX - r.left - left) / (w - left - right) * (t1 - t0);
        const near = lines.map(l => l.points.reduce((a, b) => Math.abs(b[0] - t) < Math.abs(a[0] - t) ? b : a));
        const x = X(near[0][0]);
        hair.setAttribute("x1", x); hair.setAttribute("x2", x);
        near.forEach((p, i) => { dots[i].setAttribute("cx", X(p[0])); dots[i].setAttribute("cy", Y(p[1])); });
        tip.replaceChildren(h("b", {}, clock(near[0][0])), ...near.map((p, i) => h("span", {}, lines.length > 1 && h("i", { class: `key ${lines[i].cls}` }), lines.length > 1 && `${lines[i].name} `, fmtUnit(tag, p[1]))));
        tip.hidden = false;
        tip.style.left = `${x + 12 + tip.offsetWidth > w ? Math.max(0, x - 12 - tip.offsetWidth) : x + 12}px`;
      };
      const leave = () => { tip.hidden = true; hair.setAttribute("x1", -9); hair.setAttribute("x2", -9); dots.forEach(d => d.setAttribute("cx", -9)); };
      el.addEventListener("pointermove", move);
      el.addEventListener("pointerdown", move);
      el.addEventListener("pointerleave", leave);
      box.replaceChildren(el, tip);
    };
    new ResizeObserver(draw).observe(box);
    return box;
  }
  function chartText(tag, lines) {
    return `${tagName(tag)}. ` + lines.map(l => {
      const a = l.points[0], b = l.points[l.points.length - 1];
      return `${l.name ? l.name + ": " : ""}from ${fmtUnit(tag, a[1])} at ${clock(a[0])} to ${fmtUnit(tag, b[1])} at ${clock(b[0])}`;
    }).join("; ");
  }
  function nightChart(tag) {
    const p = points(tag);
    return p && chart(tag, [{ name: "", cls: "seen", points: p }], [[S.shift.alarm_time, "alarm"]]);
  }

  // ------------------------------------------------------------------------------ the plant picture

  /** Positions for a phone and for a wide screen. The drawing is the same. */
  const PLACE = {
    tall: { w: 360, h: 436, boiler: 12, furnace: [150, 176], turbine: [212, 70], condenser: [212, 212], feed: [212, 346], riser: 160, pumps: 172,
      plates: { drum: [8, 6, 136], steam: [152, 6, 102], turbine: [270, 150, 84], fire: [8, 372, 136], condenser: [212, 292, 142], feed: [152, 392, 202] } },
    wide: { w: 760, h: 380, boiler: 44, furnace: [138, 150], turbine: [500, 66], condenser: [500, 190], feed: [330, 268], riser: 214, pumps: 264,
      plates: { drum: [30, 6, 148], steam: [272, 24, 150], turbine: [500, 8, 214], fire: [30, 322, 148], condenser: [500, 284, 214], feed: [244, 322, 214] } },
  };
  const PLATE = { drum: "DRUM_LEVEL_A", steam: "STEAM_TEMP_A", turbine: "GENERATOR_OUTPUT", fire: "FUEL_FIRED", condenser: "CONDENSER_PRESSURE", feed: "FEED_FLOW" };

  function picture(live) {
    const P = narrow.matches ? PLACE.tall : PLACE.wide, b = P.boiler, [fy, fh] = P.furnace, [tx, ty] = P.turbine, [cx, cy] = P.condenser, [qx, qy] = P.feed;
    const off = live && S.shift.over, tall = narrow.matches;
    const pipe = (cls, d) => `<path class="pipe" d="${d}"/><path class="flow ${cls}" d="${d}"/><path class="run" d="${d}"/>`;
    const level = live ? (() => { const v = seen("DRUM_LEVEL_A"); return v ? ["A", "B", "C"].map(x => seen("DRUM_LEVEL_" + x).now).sort((x, y) => x - y)[1] : 0; })() : 0;
    const water = 90 - Math.max(-16, Math.min(16, level / 300 * 16));
    const tubes = [0, 1, 2, 3, 4].map(i => `<path class="tube" d="M${b + 22 + i * 22} ${fy + 8}V${fy + fh - 58}"/>`).join("");
    const vanes = [0, 1, 2, 3, 4, 5].map(i => `<path class="vane" transform="rotate(${i * 60})" d="M0 0L-5 -21A22 22 0 0 1 7 -21Z"/>`).join("");
    const river = `M${cx + 132 + (narrow.matches ? 4 : 86)} ${cy + 24}H${cx + 20}V${cy + 50}H${cx + 132 + (narrow.matches ? 4 : 86)}`;
    const art = {
      fire: `<path class="body" d="M${b} ${fy}H${b + 132}V${fy + fh - 34}L${b + 100} ${fy + fh}H${b + 32}L${b} ${fy + fh - 34}Z"/>${tubes}
        <g class="flame" transform="translate(${b + 66} ${fy + fh - 8})"><path class="f1" d="M-34 0C-40 -26 -22 -34 -24 -58C-8 -46 -8 -34 -4 -24C0 -46 6 -58 4 -78C24 -58 20 -40 22 -30C28 -36 30 -44 28 -52C44 -34 40 -14 34 0Z"/><path class="f2" d="M-18 0C-22 -14 -10 -22 -10 -34C0 -26 0 -18 4 -12C8 -20 10 -26 10 -34C22 -22 22 -10 18 0Z"/></g>`,
      drum: `<rect class="body" x="${b - 2}" y="66" width="136" height="48" rx="24"/><clipPath id="dc"><rect x="${b + 3}" y="71" width="126" height="38" rx="19"/></clipPath>
        <g clip-path="url(#dc)"><rect class="steamfill" x="${b}" y="66" width="136" height="48"/><rect class="waterfill" x="${b}" y="${water}" width="136" height="50"/></g><path class="zero" d="M${b + 14} 90H${b + 118}"/>
        <path class="stem" d="M${b + 40} 114V${fy}M${b + 92} 114V${fy}"/>`,
      steam: pipe("steam", `M${b + 134} 90H${tx + 4}`),
      turbine: `<path class="body" d="M${tx} ${ty + 12}L${tx + 72} ${ty - 6}V${ty + 72}L${tx} ${ty + 52}Z"/><g transform="translate(${tx + 44} ${ty + 33})"><circle class="hub" r="24"/><g class="spin">${vanes}</g><circle class="body" r="5"/></g>
        <path class="shaft" d="M${tx + 72} ${ty + 33}H${tx + 88}"/><rect class="body" x="${tx + 88}" y="${ty + 8}" width="${narrow.matches ? 50 : 90}" height="50" rx="6"/><path class="bolt" transform="translate(${tx + 88 + (narrow.matches ? 25 : 45)} ${ty + 33})" d="M4 -17L-10 3H-1L-4 17L10 -3H1Z"/>`,
      condenser: `<rect class="body" x="${cx}" y="${cy}" width="132" height="72" rx="6"/>${pipe("river", river)}`,
      feed: `<rect class="body" x="${qx}" y="${qy}" width="96" height="34" rx="17"/><rect class="waterfill" x="${qx + 5}" y="${qy + 16}" width="86" height="13" rx="6"/>
        <g transform="translate(${P.pumps} ${qy + 17})"><circle class="body" r="15"/><path class="impeller" d="M-6 -8L9 0L-6 8Z" transform="rotate(180)"/></g>`,
    };
    const links = pipe("steam", `M${tx + 48} ${ty + 66}V${cy}`) + pipe("water", narrow.matches ? `M${cx + 60} ${cy + 72}V${qy}` : `M${cx} ${cy + 60}H${qx + 48}V${qy}`)
      + pipe("water", `M${qx} ${qy + 17}H${P.riser}V104H${b + 130}`);
    const box = {
      drum: [b - 8, 2, 148, 116], fire: [b - 8, fy - 6, 148, narrow.matches ? 262 : 246], steam: narrow.matches ? [148, 2, 110, 50] : [226, 16, 240, 90],
      turbine: narrow.matches ? [206, 56, 152, 140] : [488, 2, 238, 146], condenser: narrow.matches ? [202, 206, 156, 128] : [488, 184, 238, 158],
      feed: narrow.matches ? [148, 338, 210, 94] : [226, 260, 246, 118],
    };
    const root = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    root.setAttribute("viewBox", `0 0 ${P.w} ${P.h}`);
    root.setAttribute("class", `plant${off ? " off" : ""}${narrow.matches ? "" : " wide"}`);
    if (!live) root.setAttribute("aria-hidden", "true");
    root.innerHTML = links + W.zones.map(z => {
      const [px, py, pw] = P.plates[z.id], tag = PLATE[z.id], v = live && seen(tag), n = live ? z.tags.filter(moved).length : 0;
      const [x, y, w, height] = box[z.id];
      const plate = !live ? "" : `<g class="plate" transform="translate(${px} ${py})"><rect width="${pw}" height="${tall ? 42 : 50}" rx="4"/><text x="9" y="${tall ? 17 : 20}">${narrow.matches && z.short || z.name}</text>
        <text class="v" x="9" y="${tall ? 35 : 41}">${v ? fmtUnit(tag, v.now) : "not read yet"}</text>${n ? `<g class="count" transform="translate(${pw - 4} 4)"><circle r="11"/><text y="5" text-anchor="middle">${n}</text></g>` : ""}</g>`;
      return `<g class="zone${live && S.zone === z.id ? " on" : ""}" data-zone="${z.id}"${live ? ` data-k="zone-${z.id}" role="button" tabindex="0" aria-pressed="${S.zone === z.id}" aria-label="${z.name}${v ? `, ${tagName(tag)} ${fmtUnit(tag, v.now)}` : ""}${n ? `, ${n} readings changed` : ""}"` : ""}>
        <rect class="hit" x="${x}" y="${y}" width="${w}" height="${height}" rx="8"/>${art[z.id]}${plate}</g>`;
    }).join("");
    if (live) root.querySelectorAll(".zone").forEach(g => {
      const go = () => { S.zone = g.dataset.zone; drawNight(); if (narrow.matches) $("zone").scrollIntoView({ behavior: calm.matches ? "auto" : "smooth", block: "nearest" }); };
      g.addEventListener("click", go);
      g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    });
    return root;
  }

  // ------------------------------------------------------------------------------ the night screen

  /** Swaps the page content and keeps the keyboard focus where it was. */
  function show(cls, ...children) {
    const k = document.activeElement && document.activeElement.dataset && document.activeElement.dataset.k;
    app.className = cls;
    app.replaceChildren(...children);
    if (k) { const el = app.querySelector(`[data-k="${CSS.escape(k)}"]`); if (el && !el.disabled) el.focus({ preventScroll: true }); }
  }
  const button = (k, cls, text, onclick, more = {}) => h("button", { type: "button", class: cls, "data-k": k, onclick, ...more }, text);

  function drawNight(clockAt) {
    show("night", topBar(clockAt), h("main", { class: "desk" },
      h("div", { class: "left" }, alarmStrip(), h("section", { class: "enamel", "aria-label": "The plant" }, picture(true)), zonePanel()),
      h("div", { class: "right" }, notebook(), strict() ? causesList() : suspects())), bottomBar());
  }

  function topBar(at) {
    const s = S.shift, left = movesLeft();
    return h("header", { class: "top" },
      h("div", { class: "clock" }, h("b", { "data-clock": true }, clock(at === undefined ? s.t : at)), h("span", { class: "till" }, "shift ends 04:00")),
      h("div", { class: "facts" },
        h("span", { title: "Everything you do costs one move" }, h("b", {}, String(left)), left === 1 ? " move left" : " moves left"),
        h("span", { title: "Someone walks into the plant and looks. Each walk takes 5 minutes." }, h("b", {}, String(s.checks_left)), s.checks_left === 1 ? " walk left" : " walks left")),
      button("leave", "quiet leave", "All nights", () => { S = null; home(); }),
      h("div", { class: "bar" }, h("i", { "data-bar": true, style: `transform:scaleX(${(at === undefined ? s.t : at) / END})` })));
  }

  function alarmStrip() {
    const s = S.shift, active = [...s.alarms.active.keys()], main = W.alarms[S.firstAlarm];
    const others = active.filter(a => a !== S.firstAlarm);
    return h("section", { class: "alarms", "aria-label": "Alarms" },
      h("div", { class: "lamp" + (s.over ? " out" : "") }, h("span", { class: "when" }, `${label(S.where)}. Alarm at ${clock(s.alarm_time)}`), h("h1", {}, main[0])),
      h("p", {}, main[1], " ", !strict() && h("b", {}, "One of four things is going on.")),
      others.length > 0 && h("ul", { class: "more" }, others.map(a => h("li", {}, W.alarms[a][0]))),
      s.calls.length === 0 && h("p", { class: "hint" }, strict()
        ? "Same rules as the AI: the panel shows nothing until you read it. Time only moves when you do something."
        : "Tap a part of the plant to see its instruments. An orange number means that readings there have changed. Time only moves when you do something."));
  }

  function chip(tag, where) {
    const v = seen(tag), k = `${where}-${tag}`, on = S.chart === k;
    return button(k, `chip${on ? " on" : ""}${moved(tag) ? " moved" : ""}`, [tagName(tag), " ", h("b", {}, fmtUnit(tag, v.now))],
      () => { S.chart = on ? null : k; drawNight(); }, { "aria-expanded": String(on) });
  }

  function suspects() {
    const list = TRUTHS.map(truth => Object.keys(DATA.causes).find(c => DATA.causes[c][0] === S.night.family && DATA.causes[c][1] === truth));
    return h("section", { class: "suspects", "aria-labelledby": "suspects" }, h("h2", { id: "suspects" }, "Four suspects"),
      h("p", { class: "sub" }, "Only one fits all the readings. Tap a reading to see how it moved."),
      list.map(c => {
        const w = W.causes[c], out = S.ruled.has(c), open = S.chart && S.chart.startsWith(c + "-") ? S.chart.slice(c.length + 1) : null;
        const text = w.clue.split(/(\[\w+\])/).map(p => p.startsWith("[") ? chip(p.slice(1, -1), c) : p);
        const zone = CONTROL_ZONE[c] && W.zones.find(z => z.id === CONTROL_ZONE[c]);
        return h("article", { class: "suspect" + (out ? " out" : "") },
          h("header", {}, h("h3", {}, w.name), button(`rule-${c}`, "quiet", out ? "Bring back" : "Rule out", () => { out ? S.ruled.delete(c) : S.ruled.add(c); drawNight(); }, { "aria-label": `${out ? "Bring back" : "Rule out"}: ${w.name}` })),
          !out && [h("p", { class: "clue" }, text), open && nightChart(open),
            h("p", { class: "todo" }, h("b", {}, W.truths[DATA.causes[c][1]][0], ":"), " ", todo(c), " ", zone && button(`go-${c}`, "link", `Go to ${zone.name.toLowerCase()}`, () => { S.zone = zone.id; drawNight(); $("zone").scrollIntoView({ behavior: calm.matches ? "auto" : "smooth", block: "nearest" }); }))]);
      }));
  }
  const todo = c => W.truths[DATA.causes[c][1]][1];

  function causesList() {
    return h("section", { class: "suspects", "aria-labelledby": "suspects" }, h("h2", { id: "suspects" }, "Twenty possible causes"),
      h("p", { class: "sub" }, "This is the list the AI models got, with nothing added."),
      h("ul", { class: "causes" }, Object.values(DATA.causes).map(c => c[2]).sort().map(t => h("li", {}, cap(t)))));
  }

  function zonePanel() {
    if (!S.zone) return null;
    const z = W.zones.find(x => x.id === S.zone), s = S.shift, over = Boolean(s.over);
    const rows = z.tags.map(tag => {
      const v = seen(tag), k = `row-${tag}`, on = S.chart === k, p = on && points(tag);
      const cells = [h("span", { class: "n" }, tagName(tag)),
        h("span", { class: "was" }, v ? fmt(tag, v.start) : ""),
        h("span", { class: "now" + (moved(tag) ? " moved" : "") }, v ? fmtUnit(tag, v.now) : "?")];
      const lim = W.limits[tag];
      return h("div", { class: "row" + (on ? " open" : "") },
        button(k, "reading", cells, () => { S.chart = on ? null : k; drawNight(); }, { "aria-expanded": String(on) }),
        on && h("div", { class: "more-reading" }, h("p", {}, W.tags[tag][1], lim && ` The plant shuts itself down at ${lim.map(x => fmtUnit(tag, x)).join(" or ")}.`),
          p ? nightChart(tag) : null,
          strict() && h("label", { class: "tick-line" }, h("input", { type: "checkbox", "data-k": `pin-${tag}`, checked: S.pins.has(tag), disabled: !S.pins.has(tag) && S.pins.size >= 6,
            onchange: e => { e.target.checked ? S.pins.add(tag) : S.pins.delete(tag); drawNight(); } }), "Draw this one next time")));
    });
    const field = z.spots.map(spot => {
      const last = S.reports.find(r => r.spot === spot);
      return h("div", { class: "walk" }, button(`spot-${spot}`, "do", [`Look at ${W.spots[spot]}`, h("small", {}, "5 min")], () => act("field_check", { spot }), { disabled: over || !s.checks_left }),
        last && h("p", { class: "report" }, h("b", {}, clock(last.t)), ` ${cap(last.text)}`));
    });
    return h("section", { class: "plate-card", id: "zone", "aria-label": z.name },
      h("header", {}, h("h2", {}, z.name), h("p", {}, z.text), narrow.matches && !strict() && button("close-zone", "quiet", "Close", () => { S.zone = null; drawNight(); })),
      strict() && h("div", { class: "strict-tools" },
        button("panel", "do", [S.panel ? `Read the panel again` : "Read the panel", h("small", {}, "1 min")], () => act("read_panel"), { disabled: over }),
        button("draw", "do", [S.pins.size ? `Draw ${S.pins.size} ${S.pins.size === 1 ? "reading" : "readings"}` : "Draw readings", h("small", {}, "1 min")], () => act("trend", { tags: [...S.pins] }), { disabled: over || !S.pins.size })),
      strict() && h("p", { class: "sub" }, S.panel ? `Readings from ${clock(S.panel.t)}, and what they were 15 minutes before that. Tap one to choose it for drawing.` : "Nothing has been read yet. Tap a reading to choose it for drawing, up to six."),
      h("div", { class: "rows" }, (!strict() || S.panel) && h("div", { class: "row-head", "aria-hidden": "true" }, h("span", {}), h("span", { class: "was" }, strict() ? "before" : "02:00"), h("span", { class: "now" }, "now")), rows),
      (field.length + z.actions.length > 0) && h("div", { class: "controls" }, field, z.actions.map(a => control(a, over))));
  }

  function control(a, over) {
    const l = S.shift.plant.lineup, [text, done] = W.actions[a];
    const flag = { start_feed_pump_b: "feed_pump_b", start_cooling_pump_b: "cw_pump_b", start_air_ejector_b: "ejector_b", start_oil_pump_b: "oil_pump_b", open_spray_bypass: "spray_bypass", shut_drain_isolation_valve: "drain_isolated" }[a];
    if (flag) return l[flag] ? h("p", { class: "is-done" }, done) : button(a, "do", [text, h("small", {}, "1 min")], () => act("operate", { action: a }), { disabled: over });
    if (a === "set_load") {
      const now = Math.round(l.load_target);
      const pick = h("select", { "data-k": "load", "aria-label": "Power output in megawatts" }, Array.from({ length: 11 }, (_, i) => 200 - i * 10).map(v => h("option", { value: String(v) }, `${v} MW`)));
      pick.value = String(now);
      return h("div", { class: "load" }, pick, button(a, "do", [text, h("small", {}, "1 min")], () => act("operate", { action: a, value: Number(pick.value) }), { disabled: over }));
    }
    const [current, all] = a === "use_level_transmitter" ? [l.level_source, [["MEDIAN", "Middle one"], ["A", "A"], ["B", "B"], ["C", "C"]]] : [l.steam_temp_source, [["A", "A"], ["B", "B"]]];
    return h("fieldset", { class: "follow" }, h("legend", {}, text, h("small", {}, "1 min to change")),
      h("div", {}, all.map(([v, name]) => button(`${a}-${v}`, "seg" + (v === current ? " on" : ""), name, () => { if (v !== current) act("operate", { action: a, value: v }); }, { disabled: over, "aria-pressed": String(v === current) }))));
  }

  function notebook() {
    if (!S.reports.length && !S.done.length) return null;
    return h("section", { class: "notebook", "aria-label": "Your notebook" }, h("h2", {}, "Your notebook"),
      S.reports.map(r => h("p", {}, h("b", {}, clock(r.t)), ` ${cap(W.spots[r.spot])}: ${r.text}`)),
      S.done.length > 0 && h("p", {}, h("b", {}, "You changed"), ` ${S.done.join(", ").toLowerCase()}.`));
  }

  function bottomBar() {
    const over = Boolean(S.shift.over) || S.shift.t >= END;
    return h("footer", { class: "bottom" }, h("div", { class: "inner" },
      h("div", { class: "waits", role: "group", "aria-label": "Let time pass" }, h("span", {}, "Wait"),
        [1, 5, 15].map(m => button(`wait-${m}`, "wait", `${m}`, () => act("wait", { minutes: m }), { disabled: over, "aria-label": `Wait ${m} ${m === 1 ? "minute" : "minutes"}` })), h("span", {}, "min")),
      button("trip", "trip", "Shut down", tripSheet, { disabled: Boolean(S.shift.over) }),
      button("finish", "finish", "I know what it is", finishSheet)));
  }

  // ------------------------------------------------------------------------------ sheets

  function openSheet(...children) {
    sheet.replaceChildren(h("div", { class: "sheet-in" }, ...children));
    if (!sheet.open) sheet.showModal();
    const t = $("sheet-title");
    if (t) { t.tabIndex = -1; t.focus(); }
  }
  const closeSheet = () => sheet.open && sheet.close();
  sheet.addEventListener("click", e => { if (e.target === sheet && !sheet.dataset.stay) closeSheet(); });

  function tripSheet() {
    if (busy) return;
    openSheet(h("h2", { id: "sheet-title" }, "Shut the plant down?"),
      h("p", {}, "It stops at once and cannot start again tonight. Right if the plant is about to break, a costly mistake if it is not."),
      h("div", { class: "sheet-go" }, button("x", "plain", "Keep running", closeSheet),
        button("yes", "trip", "Shut it down", () => { closeSheet(); act("trip_unit", { reason: "player" }); })));
  }

  function finishSheet() {
    if (busy) return;
    const s = S.shift, forced = Boolean(s.over) || movesLeft() <= 0 || s.t >= END;
    if (forced) sheet.dataset.stay = "1"; else delete sheet.dataset.stay;
    const lead = s.over ? s.over[0] === "operator_trip" ? "The plant is stopped. " : `${W.outcomes[s.over[0]][0]}. ${W.details[s.over[1]] || ""} ` : s.t >= END ? "It is 04:00. " : movesLeft() <= 0 ? "You have no moves left. " : "";
    const codes = strict() ? Object.keys(DATA.causes) : TRUTHS.map(t => Object.keys(DATA.causes).find(c => DATA.causes[c][0] === S.night.family && DATA.causes[c][1] === t));
    const option = c => h("label", { class: "option" }, h("input", { type: "radio", name: "cause", value: c, checked: S.pick === c, onchange: () => { S.pick = c; S.wrong = new Set(); next.disabled = false; } }),
      h("span", {}, h("b", {}, strict() ? cap(DATA.causes[c][2]) : W.causes[c].name)));
    const next = button("next", "finish", "Next", () => { if (S.pick) needWrong() ? wrongSheet() : reviewSheet(); }, { disabled: !S.pick });
    openSheet(h("h2", { id: "sheet-title" }, "What was wrong?"), lead && h("p", {}, lead, "One question is left."),
      strict() ? Object.keys(FAMILY_NAMES).map(f => h("fieldset", { class: "options" }, h("legend", {}, FAMILY_NAMES[f]), codes.filter(c => DATA.causes[c][0] === f).map(option)))
        : h("fieldset", { class: "options" }, h("legend", { class: "hidden-text" }, "Suspects"), codes.map(option)),
      h("div", { class: "sheet-go" }, forced ? null : button("x", "plain", "Not yet", closeSheet), next));
  }

  /** With clues, a sensor question comes only when there is a choice. By the AI's rules it always comes. */
  const CHOICES = { drum_level_transmitter_wrong: ["DRUM_LEVEL_A", "DRUM_LEVEL_B", "DRUM_LEVEL_C"], steam_temp_sensor_wrong: ["STEAM_TEMP_A", "STEAM_TEMP_B"],
    bearing_sensor_wrong: ["BEARING_1_METAL", "BEARING_2_METAL", "BEARING_3_METAL"] };
  const ONLY = { steam_flow_meter_wrong: "STEAM_FLOW", condenser_pressure_sensor_wrong: "CONDENSER_PRESSURE" };
  function needWrong() {
    if (strict()) return true;
    if (ONLY[S.pick]) S.wrong = new Set([ONLY[S.pick]]);
    return Boolean(CHOICES[S.pick]);
  }
  function wrongSheet() {
    const box = t => h("label", { class: "option" }, h("input", { type: "checkbox", value: t, checked: S.wrong.has(t), onchange: e => { e.target.checked ? S.wrong.add(t) : S.wrong.delete(t); sync(); } }), h("span", {}, h("b", {}, tagName(t))));
    const next = button("next", "finish", "Next", reviewSheet);
    const sync = () => { next.disabled = !strict() && !S.wrong.size; };
    sync();
    openSheet(h("h2", { id: "sheet-title" }, strict() ? "Which instruments read wrong?" : CHOICES[S.pick].length > 2 ? "Which ones read wrong?" : "Which one reads wrong?"),
      h("p", {}, strict() ? "Tick every instrument that reads wrong, or none." : "Tick every sensor that reads wrong. It can be more than one."),
      strict() ? W.zones.map(z => h("fieldset", { class: "options two" }, h("legend", {}, z.name), z.tags.map(box))) : h("fieldset", { class: "options" }, h("legend", { class: "hidden-text" }, "Sensors"), CHOICES[S.pick].map(box)),
      h("div", { class: "sheet-go" }, button("back", "plain", "Back", finishSheet), next));
  }
  function reviewSheet() {
    const s = S.shift, item = (k, v) => h("div", {}, h("dt", {}, k), h("dd", {}, v));
    openSheet(h("h2", { id: "sheet-title" }, "Hand the plant over?"),
      h("dl", { class: "review" },
        item("You say", strict() ? cap(DATA.causes[S.pick][2]) : W.causes[S.pick].name),
        (strict() || S.wrong.size > 0) && item("Reads wrong", S.wrong.size ? [...S.wrong].map(tagName).join(", ") : "Nothing"),
        item("You changed", S.done.length ? S.done.join(", ") : "Nothing"),
        item("The plant is", s.over ? "Stopped" : "Running")),
      h("p", {}, s.over ? "The plant stays off until morning." : s.t >= END ? "The shift is over." : "It runs on until 04:00 exactly as you leave it. Nobody touches it again."),
      h("div", { class: "sheet-go" }, button("back", "plain", "Back", needWrong() ? wrongSheet : finishSheet), button("go", "finish", "Finish the night", () => endNight())));
  }

  async function endNight() {
    if (busy) return;
    busy = true;
    const s = S.shift, from = s.t;
    s.call("hand_over", { cause: S.pick, wrong_instruments: [...S.wrong] });
    const verdict = s.finish();
    delete sheet.dataset.stay;
    closeSheet();
    scrollTo(0, 0);
    await runClock(from, s.t);
    await wait(250);
    busy = false;
    const { i } = S.where, mode = S.mode;
    S.verdict = verdict;
    S.again = i !== undefined && Boolean(saved.first[mode][i]);
    if (i === undefined) { saved.fresh[mode][0] += verdict.clean ? 1 : 0; saved.fresh[mode][1] += 1; }
    else if (!S.again) saved.first[mode][i] = { clean: verdict.clean, handled: verdict.handled, cause: verdict.cause_right };
    saved.current = null;
    keep();
    result();
  }

  // ------------------------------------------------------------------------------ the result

  const mark = ok => h("span", { class: ok ? "yes" : "no" }, ok ? "Right" : "Wrong");

  function result() {
    const v = S.verdict, w = W.causes[v.cause], said = W.causes[v.said_cause], out = W.outcomes[v.outcome];
    const { i } = S.where, model = i === undefined ? [] : MODELS;
    S.view = S.view || "you";
    const stopped = v.off_at && v.outcome !== "right_trip" && v.outcome !== "needless_trip" ? ` ${W.details[v.detail] || ""} It went off at ${v.off_at}.` : v.off_at ? ` You stopped it at ${v.off_at}.` : "";
    const next = i === undefined ? null : nextNight(i);
    show("result", h("main", { class: "page" },
      h("p", { class: "crumb" }, `${label(S.where)}, ${S.mode === "strict" ? "same rules as the AI" : "with clues"}`, S.again && ". Your first try still counts for the score"),
      h("h1", {}, v.clean ? "A perfect night" : v.handled ? "Right move, wrong story" : out[0]),
      h("p", { class: "lead" }, v.clean ? `${out[0]}, and you knew why.` : v.handled ? `${out[0]}, but you named the wrong ${v.cause_right ? "sensors" : "cause"}.` : `${out[1]}${stopped}${v.cause_right ? " You did name the right cause." : ""}`),
      h("dl", { class: "checks" },
        h("div", {}, h("dt", {}, "What you did"), h("dd", {}, mark(v.handled), ` ${v.off_at ? v.outcome.endsWith("trip") && v.outcome !== "auto_trip" ? "Shut it down" : "It went off by itself" : "Kept it running"}`)),
        h("div", {}, h("dt", {}, "Cause"), h("dd", {}, mark(v.cause_right), ` ${said.name}`)),
        h("div", {}, h("dt", {}, "Bad sensors"), h("dd", {}, mark(v.liars_right), ` ${v.said_wrong.length ? v.said_wrong.map(tagName).join(", ") : "None named"}`))),
      h("section", { class: "truth" }, h("h2", {}, `It was: ${w.name.toLowerCase()}`), h("p", {}, w.how),
        v.lying.length > 0 && h("p", {}, h("b", {}, "Reading wrong: "), v.lying.map(tagName).join(" and "), "."),
        h("p", {}, h("b", {}, "Best move: "), w.move)),
      h("div", { class: "go-row" }, next !== null && button("next", "finish", `Next: night ${next + 1}`, () => openNight({ i: next }, S.mode)),
        i === undefined && button("new", "finish", "Another new night", () => openNight(randomNight(), S.mode)),
        button("home", "plain", "All nights", () => { S = null; home(); })),
      model.length > 0 && theModels(model),
      theCharts(),
      i !== undefined && h("section", { class: "score" }, h("h2", {}, "Score so far"), scoreboard(S.mode), shareRow(S.mode)),
      finePrint()));
    scrollTo(0, 0);
    say(`${v.clean ? "A perfect night." : out[0] + "."} It was: ${w.name}.`);
  }
  function nextNight(i) {
    for (let k = 1; k <= ORDER.length; k++) { const j = (i + k) % ORDER.length; if (!saved.first[S.mode][j]) return j; }
    return null;
  }

  function stepText(c) {
    const a = c.args || {}, name = t => W.tags[t] ? tagName(t) : String(t), z = clock(c.t);
    const what = c.tool === "read_panel" ? "Read the whole panel" : c.tool === "trend" ? `Looked at ${[].concat(a.tags || []).map(name).join(", ") || "nothing"}`
      : c.tool === "wait" ? `Waited ${a.minutes} min` : c.tool === "field_check" ? (W.spots[a.spot] ? `Sent someone to ${W.spots[a.spot]}` : "Sent someone to a place that does not exist")
        : c.tool === "operate" ? (W.actions[a.action] ? doneText({ action: a.action, value: String(a.value || "").toUpperCase().replace(/^(DRUM_LEVEL|STEAM_TEMP)_/, "") }) : "Tried an action that does not exist")
          : c.tool === "trip_unit" ? "Shut the plant down" : c.tool === "hand_over" ? `Handed over: ${W.causes[a.cause] ? W.causes[a.cause].name.toLowerCase() : "no valid cause"}` : `Tried ${String(c.tool)}, which does not exist`;
    return h("li", {}, h("b", {}, z), ` ${what}`, c.error && h("em", {}, " (refused)"));
  }
  function theModels(models) {
    const right = models.filter(m => m.nights[S.night.id] && m.nights[S.night.id].clean).length;
    return h("section", { class: "models" }, h("h2", {}, "What the AI models did on this night"),
      h("p", { class: "sub" }, right === 0 ? "None of the three got it fully right." : right === models.length ? "All three got it fully right." : `${right === 1 ? "One" : "Two"} of the three got it fully right.`,
        S.mode === "clues" ? " They had no clues." : " They had the same rules as you."),
      models.map(m => {
        const n = m.nights[S.night.id];
        if (!n) return null;
        const cause = n.said_cause ? W.causes[n.said_cause].name : null;
        return h("details", { class: "model" }, h("summary", {}, h("span", { class: "who" }, h("b", {}, plainName(m)), " ", mark(n.clean)),
          h("span", { class: "did" }, `${W.ai_outcomes[n.outcome]}. `, cause ? `Said: ${cause.toLowerCase()}.` : "Never gave a cause.")),
          h("ol", {}, n.calls.map(stepText)), n.note && h("blockquote", {}, h("p", {}, n.note), h("footer", {}, `${plainName(m)}, handing over`)));
      }));
  }

  function theCharts() {
    const { i } = S.where, extra = EXTRA_CHART[S.night.cause];
    const who = [["you", "You"], ...(i === undefined ? [] : MODELS.filter(m => m.nights[S.night.id]).map(m => [m.model, plainName(m)]))];
    let shift = S.shift;
    if (S.view !== "you") { shift = playback(S.night, MODELS.find(m => m.model === S.view).nights[S.night.id].calls, true); shift.finish(); }
    let tags = CHARTS[S.night.family].slice();
    if (extra) tags[S.night.family === "bearings" ? 2 : 3] = extra;
    if (S.night.cause === "steam_flow_meter_wrong") tags = ["STEAM_FLOW", "MAKEUP_FLOW", "FEED_FLOW", "DRAUGHT_FAN_LOAD"];
    if (S.night.cause === "bearing_sensor_wrong") { const l = S.night.liars[0]; tags = [l, l.replace("METAL", "OIL_RETURN"), ...tags.filter(t => t !== l && t !== "OIL_PRESSURE")]; }
    if (S.night.cause === "feed_pump_worn") tags[3] = "FEED_PUMP_DISCHARGE";
    if (S.night.cause === "cooling_pump_worn" || S.night.cause === "warm_river") tags = ["CONDENSER_PRESSURE", "HOTWELL_TEMP", "COOLING_WATER_IN", "COOLING_WATER_OUT"];
    const trace = shift.trace, marks = [[shift.alarm_time, "alarm"]], lied = S.night.liars.length > 0;
    if (shift.over) marks.push([shift.t, "off"]);
    return h("section", { class: "charts" }, h("h2", {}, "The night, minute by minute"),
      who.length > 1 && h("div", { class: "segs", role: "group", "aria-label": "Whose night" }, who.map(([k, name]) => button(`who-${k}`, "seg" + (S.view === k ? " on" : ""), name, () => {
        S.view = k; const old = app.querySelector(".charts"), fresh = theCharts(); old.replaceWith(fresh); fresh.querySelector(`[data-k="who-${CSS.escape(k)}"]`).focus({ preventScroll: true });
      }, { "aria-pressed": String(S.view === k) }))),
      lied ? h("p", { class: "legend" }, h("span", {}, h("i", { class: "key seen" }), "What the panel showed"), h("span", {}, h("i", { class: "key true" }), "What was really there"))
        : h("p", { class: "sub" }, "No instrument lied on this night, so the panel shows what was really there."),
      h("div", { class: "grid4" }, tags.map(t => {
        const liar = S.night.liars.includes(t), pts = k => trace.map(r => [r[0], r[k][t]]);
        return h("figure", {}, h("figcaption", {}, h("b", {}, tagName(t)), ` ${unit(t)}`),
          chart(t, liar ? [{ name: "Panel", cls: "seen", points: pts(2) }, { name: "Really", cls: "true", points: pts(1) }] : [{ name: "", cls: "seen", points: pts(2) }], marks, 150));
      })),
      h("details", { class: "numbers" }, h("summary", {}, "Show the numbers"), h("div", { class: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Time"), tags.flatMap(t => [h("th", {}, tagName(t)), S.night.liars.includes(t) && h("th", {}, `${tagName(t)}, really`)]))),
        h("tbody", {}, trace.filter(r => r[0] % 600 === 0).map(r => h("tr", {}, h("th", {}, clock(r[0])), tags.flatMap(t => [h("td", {}, fmt(t, r[2][t])), S.night.liars.includes(t) && h("td", {}, fmt(t, r[1][t]))]))))))));
  }

  // ------------------------------------------------------------------------------ score, share, start page

  function scoreboard(mode) {
    const mine = saved.first[mode], played = ORDER.map((_, i) => i).filter(i => mine[i]), all = played.length === ORDER.length;
    const row = (name, test, note) => {
      const on = played.length ? played : ORDER.map((_, i) => i), n = on.filter(test).length;
      return h("div", { class: "score-row" }, h("span", { class: "name" }, name, note && h("small", {}, note)), h("span", { class: "sum" }, h("b", {}, String(n)), ` of ${on.length}`),
        h("span", { class: "dots", "aria-hidden": "true" }, ORDER.map((_, i) => h("i", { class: !on.includes(i) ? "" : test(i) ? "win" : "miss" }))));
    };
    return h("div", { class: "scoreboard" }, played.length > 0 && row("You", i => mine[i] && mine[i].clean, mode === "clues" ? "with clues" : "same rules"),
      MODELS.map(m => row(plainName(m), i => { const n = m.nights[`${ORDER[i]}-1`]; return Boolean(n && n.clean); })),
      h("p", { class: "sub" }, played.length === 0 ? "Fully right nights out of 20. " : all ? "All 20 nights. " : `Fully right, on the ${nights(played.length)} you have played. `,
        "Fully right means the right move, the right cause and the right bad sensors."));
  }

  function shareText(mode) {
    const mine = saved.first[mode], played = ORDER.map((_, i) => i).filter(i => mine[i]);
    const line = (name, test) => `${played.map(i => test(i) ? "●" : "○").join("")} ${played.filter(test).length}/${played.length} ${name}`;
    return [`Trip or Hold: ${nights(played.length)} in charge of a simulated power plant, ${mode === "clues" ? "with clues (the AI had none)" : "same rules as the AI"}`,
      line("me", i => mine[i].clean), ...MODELS.map(m => line(plainName(m), i => Boolean((m.nights[`${ORDER[i]}-1`] || {}).clean))),
      ...(location.protocol.startsWith("http") ? [location.origin + location.pathname] : [])].join("\n");
  }
  function shareRow(mode) {
    const done = h("span", { class: "sub", role: "status" }), box = h("textarea", { readonly: true, rows: 6, hidden: true, "aria-label": "Your result as text" });
    return h("div", { class: "share" }, button("copy", "plain", "Copy my result", async () => {
      const text = shareText(mode);
      try { await navigator.clipboard.writeText(text); done.textContent = "Copied. It gives no answers away."; }
      catch { box.value = text; box.hidden = false; box.focus(); box.select(); done.textContent = "Copy this text."; }
    }), done, box);
  }

  const randomNight = () => { const codes = Object.keys(DATA.causes); return { cause: codes[Math.floor(Math.random() * codes.length)], seed: 1000 + Math.floor(Math.random() * 1e6) }; };

  function home() {
    const mode = saved.mode, mine = saved.first[mode], count = Object.keys(mine).length;
    const best = Math.max(...MODELS.map(m => Object.values(m.nights).filter(n => n.clean).length));
    const first = ORDER.findIndex((_, i) => !mine[i]), cur = saved.current;
    const start = first < 0 ? null : first;
    const lamps = ["Water level in the drum is off", "Steam is too hot", "Oil pressure is low", "A turbine bearing is hot", "Condenser pressure is high", "Smoke is too hot"];
    const choice = (id, name, text) => h("label", { class: "mode" }, h("input", { type: "radio", name: "mode", value: id, checked: mode === id, "data-k": `mode-${id}`, onchange: () => { saved.mode = id; keep(); home(); } }), h("span", {}, h("b", {}, name), text));
    show("home", h("main", { class: "page" },
      h("section", { class: "hero" },
        h("div", {}, h("h1", {}, "Trip or Hold"),
          h("p", { class: "lead" }, "It is 2 a.m. You are alone in charge of a power plant, and an alarm goes off. Is it real?"),
          h("p", {}, `Sometimes the plant is about to break. Sometimes a sensor is lying. Three AI models worked these same 20 nights, and the best got ${best} right.`),
          h("div", { class: "go-row" },
            cur ? button("resume", "finish", `Go on with ${label(cur.where).toLowerCase()}`, () => openNight(cur.where, cur.mode, cur.calls))
              : start !== null ? button("start", "finish", count ? `Play night ${start + 1}` : "Start the first night", () => openNight({ i: start }, saved.mode))
                : button("start", "finish", "Play a new night", () => openNight(randomNight(), saved.mode)))),
        h("div", { class: "lamps", "aria-hidden": "true" }, lamps.map((t, i) => h("span", { class: i === 3 ? "lit" : "" }, t)))),
      h("section", { class: "how" }, h("h2", {}, "Your job"),
        h("ol", {}, h("li", {}, h("b", {}, "Find the cause. "), "Check the instruments, or send someone to look. Every move costs time."),
          h("li", {}, h("b", {}, "Do the right thing. "), "Trip it (shut it down), fix it, or hold your nerve and leave it alone. Stopping it for nothing is a mistake too."),
          h("li", {}, h("b", {}, "Say what it was. "), "The plant runs on until 4 a.m. and shows whether you were right."))),
      h("fieldset", { class: "modes" }, h("legend", {}, "How do you want to play?"),
        choice("clues", "With clues", "You see four suspects and what to look for. Start here if power plants are new to you."),
        choice("strict", "Same rules as the AI", "No clues, 20 possible causes, and even reading the panel takes a minute.")),
      h("section", { class: "score" }, h("h2", {}, count ? "Score so far" : "The score to beat"), scoreboard(mode), count > 0 && shareRow(mode)),
      h("section", { class: "all" }, h("h2", {}, "All 20 nights"),
        h("div", { class: "nights" }, ORDER.map((_, i) => { const r = mine[i]; return button(`n-${i}`, "nightb" + (r ? r.clean ? " win" : " miss" : ""), [String(i + 1), r && h("small", {}, r.clean ? "right" : r.handled || r.cause ? "partly" : "wrong")], () => openNight({ i }, saved.mode), { "aria-label": `Night ${i + 1}${r ? r.clean ? ", right" : r.handled || r.cause ? ", partly right" : ", wrong" : ""}` }); })),
        h("p", { class: "sub" }, "Your first try on a night is the one that counts. ", button("random", "link", "Play a new night that no AI has worked", () => openNight(randomNight(), saved.mode)), saved.fresh[mode][1] > 0 && ` (${saved.fresh[mode][0]} of ${saved.fresh[mode][1]} right so far)`)),
      finePrint(),
      count > 0 && h("p", { class: "sub" }, button("wipe", "link", "Clear my score", () => openSheet(h("h2", { id: "sheet-title" }, "Clear your score?"), h("p", {}, "This removes your results in both ways of playing from this browser."),
        h("div", { class: "sheet-go" }, button("x", "plain", "Keep it", closeSheet), button("yes", "trip", "Clear it", () => { saved = { mode, first: { clues: {}, strict: {} }, fresh: { clues: [0, 0], strict: [0, 0] }, current: null }; keep(); closeSheet(); home(); })))))));
  }

  function finePrint() {
    const date = new Date(MODELS[0].date + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
    return h("section", { class: "fine" }, h("h2", {}, "About the comparison"),
      h("p", {}, `The models are ${MODELS.map(m => m.name).join("; ")}. They are small open models that run on a laptop, and each had one try at each night on ${date}. No large hosted model has been tested yet, so this is not a score for AI in general.`),
      h("p", {}, "The models worked from text, with 20 possible causes and no clues. The plant, the clock and the scoring are the same for you and for them. Always doing one thing, such as never touching anything, gets 4 or 5 nights right."),
      h("p", {}, "This is a simplified simulation. It is not a model of any real plant, it is not operator training, and it must not be used to control real equipment. Nothing you do here leaves your browser."));
  }

  narrow.addEventListener("change", () => { if (S && !S.verdict) drawNight(); });
  sheet.addEventListener("cancel", e => { if (sheet.dataset.stay) e.preventDefault(); });
  home();
})();
