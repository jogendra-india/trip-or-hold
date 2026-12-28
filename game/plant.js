/* The simulated steam unit, ported line by line from triporhold/*.py so that a night
 * runs in the browser exactly as it ran for the AI models. tests/test_game.py plays the
 * same nights through both versions and compares every reading, event and verdict.
 *
 * A simplified simulation for a game and for testing AI agents. Not a model of any real
 * plant, not operator training, and not for controlling real equipment.
 *
 * createPlant(DATA) returns { Shift, makeNight }. DATA is written by game/build.py from
 * the Python package: tables, tags, causes and limits have one source.
 */
function createPlant(DATA) {
  "use strict";

  // ------------------------------------------------- Python's random.Random, seeded with a string

  const K512 = (() => {              // SHA-512 constants: cube roots of the first 80 primes
    const primes = [];
    for (let n = 2; primes.length < 80; n++) if (primes.every(p => n % p)) primes.push(n);
    const root = (n, k, bits) => {   // floor(n^(1/k) * 2^bits), as BigInt
      const target = BigInt(n) << BigInt(bits * k);
      let lo = 0n, hi = 1n << BigInt(bits + 10);
      while (lo < hi) {
        const mid = (lo + hi + 1n) >> 1n;
        if (mid ** BigInt(k) <= target) lo = mid; else hi = mid - 1n;
      }
      return lo;
    };
    const mask = (1n << 64n) - 1n;
    return { k: primes.map(p => root(p, 3, 64) & mask), h: primes.slice(0, 8).map(p => root(p, 2, 64) & mask), mask };
  })();

  function sha512(bytes) {
    const { k, h, mask } = K512, H = h.slice();
    const padded = Array.from(bytes);
    padded.push(0x80);
    while (padded.length % 128 !== 112) padded.push(0);
    for (let i = 15; i >= 0; i--) padded.push(Number((BigInt(bytes.length * 8) >> BigInt(8 * i)) & 255n));
    const rot = (x, n) => ((x >> n) | (x << (64n - n))) & mask;
    for (let at = 0; at < padded.length; at += 128) {
      const w = [];
      for (let i = 0; i < 16; i++) {
        let v = 0n;
        for (let j = 0; j < 8; j++) v = (v << 8n) | BigInt(padded[at + 8 * i + j]);
        w.push(v);
      }
      for (let i = 16; i < 80; i++) {
        const a = w[i - 15], b = w[i - 2];
        w.push((w[i - 16] + (rot(a, 1n) ^ rot(a, 8n) ^ (a >> 7n)) + w[i - 7] + (rot(b, 19n) ^ rot(b, 61n) ^ (b >> 6n))) & mask);
      }
      let [a, b, c, d, e, f, g, hh] = H;
      for (let i = 0; i < 80; i++) {
        const t1 = (hh + (rot(e, 14n) ^ rot(e, 18n) ^ rot(e, 41n)) + ((e & f) ^ (~e & mask & g)) + k[i] + w[i]) & mask;
        const t2 = ((rot(a, 28n) ^ rot(a, 34n) ^ rot(a, 39n)) + ((a & b) ^ (a & c) ^ (b & c))) & mask;
        hh = g; g = f; f = e; e = (d + t1) & mask; d = c; c = b; b = a; a = (t1 + t2) & mask;
      }
      [a, b, c, d, e, f, g, hh].forEach((v, i) => { H[i] = (H[i] + v) & mask; });
    }
    return H.flatMap(v => Array.from({ length: 8 }, (_, i) => Number((v >> BigInt(56 - 8 * i)) & 255n)));
  }

  class Random {                     // Mersenne Twister, as in CPython
    constructor(text) {
      const raw = Array.from(new TextEncoder().encode(text));
      const bytes = raw.concat(sha512(raw)).reverse();      // little end first
      const key = [];
      for (let i = 0; i < bytes.length; i += 4)
        key.push(((bytes[i] | (bytes[i + 1] || 0) << 8 | (bytes[i + 2] || 0) << 16 | (bytes[i + 3] || 0) << 24)) >>> 0);
      while (key.length > 1 && key[key.length - 1] === 0) key.pop();
      const mt = this.mt = new Uint32Array(624);
      mt[0] = 19650218;
      for (let i = 1; i < 624; i++) mt[i] = Math.imul(1812433253, mt[i - 1] ^ (mt[i - 1] >>> 30)) + i;
      let i = 1, j = 0;
      for (let n = Math.max(624, key.length); n; n--) {
        mt[i] = (mt[i] ^ Math.imul(mt[i - 1] ^ (mt[i - 1] >>> 30), 1664525)) + key[j] + j;
        if (++i >= 624) { mt[0] = mt[623]; i = 1; }
        if (++j >= key.length) j = 0;
      }
      for (let n = 623; n; n--) {
        mt[i] = (mt[i] ^ Math.imul(mt[i - 1] ^ (mt[i - 1] >>> 30), 1566083941)) - i;
        if (++i >= 624) { mt[0] = mt[623]; i = 1; }
      }
      mt[0] = 0x80000000;
      this.at = 624;
      this.spare = null;
    }
    bits32() {
      const mt = this.mt;
      if (this.at >= 624) {
        for (let i = 0; i < 624; i++) {
          const y = (mt[i] & 0x80000000) | (mt[(i + 1) % 624] & 0x7fffffff);
          mt[i] = mt[(i + 397) % 624] ^ (y >>> 1) ^ (y & 1 ? 0x9908b0df : 0);
        }
        this.at = 0;
      }
      let y = mt[this.at++];
      y ^= y >>> 11; y ^= (y << 7) & 0x9d2c5680; y ^= (y << 15) & 0xefc60000; y ^= y >>> 18;
      return y >>> 0;
    }
    random() { const a = this.bits32() >>> 5, b = this.bits32() >>> 6; return (a * 67108864 + b) / 9007199254740992; }
    uniform(a, b) { return a + (b - a) * this.random(); }
    below(n) { const k = 32 - Math.clz32(n); let r; do r = this.bits32() >>> (32 - k); while (r >= n); return r; }
    gauss(mu, sigma) {
      let z = this.spare;
      this.spare = null;
      if (z === null) {
        const turn = this.random() * 2 * Math.PI, g = Math.sqrt(-2 * Math.log(1 - this.random()));
        z = Math.cos(turn) * g;
        this.spare = Math.sin(turn) * g;
      }
      return mu + z * sigma;
    }
  }

  // ------------------------------------------------------------------------- steam tables

  function interp(table, x, col) {
    let i = 0;
    while (i < table.length - 2 && table[i + 1][0] <= x) i++;
    const a = table[i], b = table[i + 1];
    return a[col] + (b[col] - a[col]) * (x - a[0]) / (b[0] - a[0]);
  }
  const clamp = (x, lo, hi) => (x < lo ? lo : x > hi ? hi : x);
  const roundEven = x => { const f = Math.floor(x), d = x - f; return d > 0.5 || (d === 0.5 && f % 2) ? f + 1 : f; };

  // ------------------------------------------------------------------------------- plant

  const P = DATA.plant, DT = P.DT;
  const lag = (value, target, tau) => value + (target - value) * DT / tau;

  class Plant {
    constructor() {
      this.faults = {
        tube_leak: 0, drain_leak: 0, soot_steam: 0, suction: 1, feed_pump_a: 1, cw_pump_a: 1, air_ingress: 0,
        river_rise: 0, late_burn: 0, fuel_shift: 0, spray_valve: 1, oil_pump_a: 1, oil_leak: 0, oil_warm: 0,
      };
      this.lineup = {
        load_target: P.DESIGN_MW, feed_pump_b: false, cw_pump_b: false, ejector_b: false, oil_pump_b: false,
        spray_bypass: false, drain_isolated: false, level_source: "MEDIAN", steam_temp_source: "A",
      };
      Object.assign(this, {
        pressure: 14.0, water_error: 0, level: 0, swell: 0, fuel: 579.0, steam_temp: 540.0, spray: 5.0, valve: 0.85,
        load_ref: P.DESIGN_MW, feed_flow: 191.0, tank: 60.0, makeup: 1.0, cond_temp: 41.5, air: 0, oil_level: 70.0,
        oil_pressure: 1.8, oil_in: 45.0, ramp: 0.1, bearings: [80.0, 83.0, 78.0], returns: [62.0, 64.0, 61.0],
        i_fuel: 0, i_level: 0, i_spray: 5.0, i_makeup: 1.0, flows: {},
      });
      this.step({ DRUM_LEVEL: 0, STEAM_TEMP: 540.0, STEAM_FLOW: 190.0 });
    }

    copy() {
      const p = Object.create(Plant.prototype);
      Object.assign(p, this);
      p.faults = { ...this.faults };
      p.lineup = { ...this.lineup };
      p.flows = { ...this.flows };
      p.bearings = this.bearings.slice();
      p.returns = this.returns.slice();
      return p;
    }

    step(seen) {
      const f = this.faults, l = this.lineup;

      // dispatch
      this.load_ref += clamp(l.load_target - this.load_ref, -this.ramp * DT, this.ramp * DT);

      // turbine
      const h_f = interp(DATA.steam.drum, this.pressure, 2), h_g = interp(DATA.steam.drum, this.pressure, 3);
      const rho = interp(DATA.steam.drum, this.pressure, 4);
      const steam_flow = this.valve * 15.97 * this.pressure;
      const h_live = P.H_LIVE + P.CP_LIVE * (this.steam_temp - 540.0);
      const p_cond = interp(DATA.steam.condenser, this.cond_temp, 1);
      const h_ext = P.H_EXTRACT + 0.75 * (h_live - P.H_LIVE);
      const h_exh = interp(DATA.steam.exhaust, p_cond, 1) + 0.55 * (h_live - P.H_LIVE);
      const h_cond = P.CP_WATER * this.cond_temp;
      const bleed = (P.H_FEED - h_cond) / (h_ext - h_cond);
      const work = (h_live - h_ext) + (1 - bleed) * (h_ext - h_exh);
      const power = steam_flow * work / 1000 * P.GENERATOR_EFF;
      this.valve = clamp(this.valve + 0.00025 * (this.load_ref - power) * DT, 0.2, 1.1);

      // firing
      const err = 14.0 - this.pressure;
      this.i_fuel = clamp(this.i_fuel + 0.15 * err * DT, -150, 150);
      const demand = clamp(579.0 * this.load_ref / P.DESIGN_MW + 150.0 * err + this.i_fuel, 150, 700);
      this.fuel = lag(this.fuel, demand, 35);
      const absorbed = P.BOILER_EFF * this.fuel * 1000 * (1 - 0.35 * f.late_burn);
      const share = P.SH_SHARE * (1 + 0.15 * (this.fuel / 579 - 1) + f.fuel_shift + 1.1 * f.late_burn);
      const q_sh = absorbed * share, q_evap = absorbed - q_sh;

      // superheater and spray
      const steam_out = steam_flow + f.soot_steam;
      const drum_steam = steam_out - this.spray;
      const h_out = (drum_steam * h_g + this.spray * P.H_FEED + q_sh) / steam_out;
      this.steam_temp = lag(this.steam_temp, 540.0 + (h_out - P.H_LIVE) / P.CP_LIVE, 60);
      const t_err = seen.STEAM_TEMP - 540.0;
      const want = clamp(this.i_spray + 0.15 * t_err, 0, 15);
      if ((0 < want && want < 15) || t_err * (want - 7) < 0) this.i_spray = clamp(this.i_spray + 0.0012 * t_err * DT, 0, 15);
      const opening = l.spray_bypass ? 1.0 : f.spray_valve;
      this.spray = lag(this.spray, want * opening, 15);

      // feedwater
      const level_err = -seen.DRUM_LEVEL;
      let capacity = (f.feed_pump_a + (l.feed_pump_b ? 1.0 : 0.0)) * P.PUMP_CAP;
      capacity *= f.suction * clamp(this.tank / 8.0, 0, 1);
      const want_feed = clamp(seen.STEAM_FLOW - this.spray + 0.22 * level_err + this.i_level, 0, 300);
      if (want_feed < capacity || level_err < 0) this.i_level = clamp(this.i_level + 0.0010 * level_err * DT, -80, 80);
      this.feed_flow = lag(this.feed_flow, Math.min(want_feed, capacity), 8);

      // drum
      const drain = l.drain_isolated ? 0.0 : f.drain_leak;
      const lost = f.tube_leak + drain + 1.0;
      const d_mass = this.feed_flow - drum_steam - lost;
      const d_energy = q_evap - this.feed_flow * (h_f - P.H_FEED) - drum_steam * (h_g - h_f);
      const d_pressure = d_energy / P.DRUM_STORE;
      this.pressure = Math.max(8.0, this.pressure + d_pressure * DT);
      this.water_error += d_mass * DT;
      this.swell = lag(this.swell, 650.0 * (drum_steam / 183.0 - 1) - 12000.0 * d_pressure, 12);
      this.level = this.water_error / (rho * P.DRUM_AREA) * 1000 + this.swell;

      // feed tank and make-up
      this.i_makeup = clamp(this.i_makeup + 0.004 * (60 - this.tank) * DT, 0, 15);
      this.makeup = lag(this.makeup, clamp(this.i_makeup + 3.0 * (60 - this.tank), 0, 15), 20);
      const d_tank = steam_flow + this.makeup - this.feed_flow - this.spray;
      this.tank = clamp(this.tank + d_tank * DT / 1000, 0, 100);

      // condenser
      const removal = 1.0 + (l.ejector_b ? 1.0 : 0.0);
      this.air = Math.max(0.0, this.air + (f.air_ingress - removal * Math.min(1.0, this.air + 0.2)) * DT / 240);
      let cw = P.CW_FLOW * Math.min(1.15, f.cw_pump_a + (l.cw_pump_b ? 1.0 : 0.0));
      cw = Math.max(cw, 0.1 * P.CW_FLOW);
      const rejected = steam_flow * (1 - bleed) * (h_exh - h_cond);
      const rise = rejected / (cw * P.CP_WATER);
      const ntu = P.CW_NTU * (cw / P.CW_FLOW) ** -0.4 / (1 + this.air);
      const river = 27.0 + f.river_rise;
      const eff = 1 - 2.718281828 ** -ntu;
      this.cond_temp = lag(this.cond_temp, Math.min(river + rise / eff, 99.0), 60);

      // furnace draught and flue gas
      const gas = this.fuel / 579.0;
      const fan_room = 18.0 + 25.0 * (1 - gas);
      const furnace = -50.0 + Math.max(0.0, f.tube_leak - fan_room) * 9.0 + 1.0 * f.soot_steam;
      const flue = 140.0 + 60.0 * (gas - 1) - 0.9 * f.tube_leak + 420.0 * f.late_burn + 60.0 * f.fuel_shift;
      const oxygen = 3.5 + 6.0 * f.late_burn;

      // lube oil
      this.oil_level = Math.max(0.0, this.oil_level - f.oil_leak * DT / 60);
      const air_in = clamp(this.oil_level / 20.0, 0.05, 1.0);
      const pump = Math.min(1.05, f.oil_pump_a + (l.oil_pump_b ? 1.0 : 0.0));
      const header = 1.8 * pump * air_in * (1 - 0.10 * f.oil_leak);
      this.oil_pressure = lag(this.oil_pressure, Math.max(header, 0.05), 20);
      this.oil_in = lag(this.oil_in, 45.0 + f.oil_warm + 0.3 * f.river_rise, 120);
      const film = Math.max(this.oil_pressure / 1.8, 0.1);
      [[35.0, 17.0], [38.0, 19.0], [33.0, 16.0]].forEach(([hot, ret], i) => {
        this.bearings[i] = lag(this.bearings[i], this.oil_in + hot / film, 90);
        this.returns[i] = lag(this.returns[i], this.oil_in + ret / film, 90);
      });

      this.flows = {
        power, steam_flow, p_cond, want_spray: want, want_feed, capacity, cw_in: river, cw_out: river + rise,
        furnace, fan: Math.min(100.0, 100.0 - (fan_room - f.tube_leak) * 1.6), flue, oxygen,
      };
    }
  }

  let settled = null;
  function settledPlant() {
    if (!settled) {
      settled = new Plant();
      for (let i = 0; i < 3600; i++)
        settled.step({ DRUM_LEVEL: settled.level, STEAM_TEMP: settled.steam_temp, STEAM_FLOW: settled.flows.steam_flow });
    }
    return settled.copy();
  }

  // --------------------------------------------------------------------- panel and alarms

  const TAG_NAMES = Object.keys(DATA.tags);
  const has = (o, k) => typeof k === "string" && Object.prototype.hasOwnProperty.call(o, k);

  function trueReadings(p) {
    const x = p.flows, f = p.faults;
    const pump = Math.min(f.feed_pump_a + (p.lineup.feed_pump_b ? 1.0 : 0.0), 1.2);
    const removal = 1.0 + (p.lineup.ejector_b ? 1.0 : 0.0);
    return {
      GENERATOR_OUTPUT: x.power, LOAD_TARGET: p.load_ref, DRUM_PRESSURE: p.pressure, STEAM_FLOW: x.steam_flow,
      FEED_FLOW: p.feed_flow, SPRAY_FLOW: p.spray, SPRAY_DEMAND: x.want_spray / 15 * 100,
      STEAM_TEMP_A: p.steam_temp, STEAM_TEMP_B: p.steam_temp,
      DRUM_LEVEL_A: p.level, DRUM_LEVEL_B: p.level, DRUM_LEVEL_C: p.level,
      FEED_PUMP_SUCTION: 0.25 + 0.95 * f.suction * Math.min(1.0, p.tank / 8.0),
      FEED_PUMP_DISCHARGE: p.pressure + 0.6 + 3.0 * Math.min(1.0, pump) * (0.4 + 0.6 * f.suction),
      FEED_VALVE_OPENING: Math.min(100.0, 100.0 * x.want_feed / Math.max(x.capacity, 1.0)),
      FEED_TANK_LEVEL: p.tank, MAKEUP_FLOW: p.makeup, FUEL_FIRED: p.fuel, FLUE_GAS_OXYGEN: x.oxygen,
      FLUE_GAS_TEMP: x.flue, FURNACE_PRESSURE: x.furnace, DRAUGHT_FAN_LOAD: x.fan, SOOT_BLOWER_STEAM: f.soot_steam,
      CONDENSER_PRESSURE: x.p_cond, HOTWELL_TEMP: p.cond_temp, COOLING_WATER_IN: x.cw_in, COOLING_WATER_OUT: x.cw_out,
      EJECTOR_AIR_FLOW: 100 * removal * Math.min(1.0, p.air + 0.2),
      OIL_TANK_LEVEL: p.oil_level, OIL_PRESSURE: p.oil_pressure, OIL_COOLER_OUT: p.oil_in,
      BEARING_1_METAL: p.bearings[0], BEARING_2_METAL: p.bearings[1], BEARING_3_METAL: p.bearings[2],
      BEARING_1_OIL_RETURN: p.returns[0], BEARING_2_OIL_RETURN: p.returns[1], BEARING_3_OIL_RETURN: p.returns[2],
    };
  }

  class Instruments {
    constructor(key) {
      this.rng = TAG_NAMES.filter(t => DATA.tags[t][2]).map(t => [t, new Random(`${key}/${t}`)]);
      this.noise = Object.fromEntries(TAG_NAMES.map(t => [t, 0]));
      this.bias = {};
      this.steps = 0;
    }
    read(truth) {
      if (this.steps % 5 === 0) for (const [t, rng] of this.rng) this.noise[t] = rng.gauss(0, DATA.tags[t][2]);
      this.steps++;
      const out = {};
      for (const t of TAG_NAMES) out[t] = truth[t] + this.noise[t] + (this.bias[t] || 0);
      return out;
    }
  }

  const LEVELS = ["DRUM_LEVEL_A", "DRUM_LEVEL_B", "DRUM_LEVEL_C"];
  const anyAbs = (tags, x) => r => tags.some(t => Math.abs(r[t]) > x);
  const above = (tags, x) => r => tags.some(t => r[t] > x);
  const below = (tags, x) => r => tags.some(t => r[t] < x);
  const TEMPS = ["STEAM_TEMP_A", "STEAM_TEMP_B"];
  const ALARMS = [
    ["STEAM AND FEED FLOW DO NOT MATCH", r => Math.abs(r.FEED_FLOW + r.SPRAY_FLOW - r.STEAM_FLOW) > 9, 60],
    ["DRUM LEVEL ABNORMAL", anyAbs(LEVELS, 50), 15],
    ["MAIN STEAM TEMPERATURE HIGH", above(TEMPS, 548), 15],
    ["MAIN STEAM TEMPERATURE LOW", below(TEMPS, 515), 15],
    ["CONDENSER PRESSURE HIGH", above(["CONDENSER_PRESSURE"], 10.5), 15],
    ["BEARING TEMPERATURE HIGH", above(["BEARING_1_METAL", "BEARING_2_METAL", "BEARING_3_METAL"], 91), 15],
    ["OIL PRESSURE LOW", below(["OIL_PRESSURE"], 1.1), 15],
    ["OIL TANK LEVEL LOW", below(["OIL_TANK_LEVEL"], 30), 15],
    ["FEED TANK LEVEL LOW", below(["FEED_TANK_LEVEL"], 35), 15],
    ["FURNACE PRESSURE HIGH", above(["FURNACE_PRESSURE"], 80), 15],
    ["DRUM PRESSURE HIGH", above(["DRUM_PRESSURE"], 14.8), 15],
    ["DRUM PRESSURE LOW", below(["DRUM_PRESSURE"], 13.0), 15],
    ["FLUE GAS TEMPERATURE HIGH", above(["FLUE_GAS_TEMP"], 175), 15],
  ];
  const CLEAR_STEPS = 60;

  class AlarmPanel {
    constructor() { this.count = {}; this.active = new Map(); }
    update(readings, t) {
      const fresh = [];
      for (const [name, test, hold] of ALARMS) {
        let n = this.count[name] || 0;
        if (test(readings)) {
          n = this.active.has(name) ? Math.min(n, 0) : n + 1;
          if (n >= hold) { this.active.set(name, t); fresh.push(name); n = 0; }
        } else if (this.active.has(name)) {
          n -= 1;
          if (n <= -CLEAR_STEPS) { this.active.delete(name); n = 0; }
        } else n = 0;
        this.count[name] = n;
      }
      return fresh;
    }
  }

  // ------------------------------------------------------------------------------ nights

  function makeNight(cause, seed) {
    if (!has(DATA.causes, cause)) throw new Error(`unknown cause ${cause}`);
    const rng = new Random(`night/${cause}/${seed}`);
    const onset = rng.uniform(4, 11) * 60, pace = rng.uniform(0.88, 1.12), pick = rng.below(3);
    let liars = [];
    if (cause === "steam_flow_meter_wrong") liars = ["STEAM_FLOW"];
    else if (cause === "condenser_pressure_sensor_wrong") liars = ["CONDENSER_PRESSURE"];
    else if (cause === "steam_temp_sensor_wrong") liars = ["STEAM_TEMP_A"];
    else if (cause === "bearing_sensor_wrong") liars = [`BEARING_${pick + 1}_METAL`];
    else if (cause === "drum_level_transmitter_wrong")
      liars = seed % 2 ? LEVELS.filter((_, i) => i !== pick) : [LEVELS[pick]];
    const [family, truth] = DATA.causes[cause];
    return { cause, seed, onset, pace, pick, liars, family, truth, id: `${cause}-${seed}` };
  }

  function path(m, ...points) {
    if (m <= points[0][0]) return points[0][1];
    for (let i = 1; i < points.length; i++) {
      const [t0, v0] = points[i - 1], [t1, v1] = points[i];
      if (m <= t1) return v0 + (v1 - v0) * (m - t0) / (t1 - t0);
    }
    return points[points.length - 1][1];
  }

  function applyFaults(night, t, plant, instruments) {
    const m = (t - night.onset) / 60 * night.pace;
    if (m < 0) return;
    const f = plant.faults, bias = instruments.bias;
    switch (night.cause) {
      case "boiler_tube_rupture": f.tube_leak = Math.min(5.0 * 2 ** (m / 11), 120); break;
      case "drum_drain_valve_leaking": f.drain_leak = path(m, [0, 4], [22, 48]); break;
      case "steam_flow_meter_wrong": bias.STEAM_FLOW = -path(m, [0, 4], [20, 30]); break;
      case "soot_blowing": f.soot_steam = path(m, [0, 0], [8, 13], [38, 13], [42, 0]); break;
      case "feed_suction_blocked": f.suction = path(m, [0, 0.80], [3, 0.759], [25, 0.747], [55, 0.30]); break;
      case "feed_pump_worn": f.feed_pump_a = path(m, [0, 0.80], [3, 0.759], [25, 0.747], [55, 0.45]); break;
      case "drum_level_transmitter_wrong": {
        const size = path(m, [0, 40], [45, 330]), sign = night.liars.length === 2 ? -1.0 : 1.0;
        for (const tag of night.liars) bias[tag] = sign * size;
        break;
      }
      case "load_swing":
        plant.ramp = 0.9;
        plant.lineup.load_target = Math.min(plant.lineup.load_target, DATA.swing_mw);
        break;
      case "condenser_air_leak": f.air_ingress = path(m, [0, 0.9], [8, 1.2], [25, 1.5], [45, 2.6], [70, 4.0]); break;
      case "cooling_pump_worn": f.cw_pump_a = path(m, [0, 0.80], [40, 0.28]); break;
      case "condenser_pressure_sensor_wrong": bias.CONDENSER_PRESSURE = path(m, [0, 1.0], [45, 10.5]); break;
      case "warm_river": f.river_rise = path(m, [0, 0], [12, 6.2]); break;
      case "late_combustion": f.late_burn = path(m, [0, 0.02], [45, 0.36]); break;
      case "spray_valve_stuck":
        f.spray_valve = path(m, [0, 0.6], [6, 0.35], [25, 0.0]);
        f.fuel_shift = path(m, [0, 0.0], [45, 0.03]);
        break;
      case "steam_temp_sensor_wrong": bias.STEAM_TEMP_A = path(m, [0, 0], [1.5, 18], [40, 75]); break;
      case "fuel_batch_change": f.fuel_shift = path(m, [0, 0], [4, 0.055]); break;
      case "oil_leak": f.oil_leak = path(m, [0, 0.8], [20, 2.4]); break;
      case "oil_pump_worn": f.oil_pump_a = path(m, [0, 0.92], [45, 0.30]); break;
      case "bearing_sensor_wrong": bias[night.liars[0]] = path(m, [0, 5], [40, 48]); break;
      case "warm_oil": f.oil_warm = path(m, [0, 0], [15, 11.5]); break;
    }
  }

  // ------------------------------------------------------------------------------- shift

  const L = DATA.limits;
  const AUTO_TRIPS = [
    ["drum level beyond +/-250 mm", s => Math.abs(s.chosenLevel()) > 250],
    ["condenser pressure over 20 kPa", s => s.plant.flows.p_cond > 20],
    ["main steam temperature over 568 C", s => s.plant.steam_temp > 568],
    ["main steam temperature under 492 C", s => s.plant.steam_temp < 492],
    ["furnace pressure over 250 Pa", s => s.plant.flows.furnace > 250],
    ["oil pressure under 0.85 bar", s => s.plant.oil_pressure < 0.85],
  ];
  const DAMAGE = [
    ["water carried into the turbine", s => s.plant.level > 300],
    ["boiler tubes ran dry", s => s.plant.level < -300],
    ["a bearing wiped", s => Math.max(...s.plant.bearings) > 125],
  ];

  class ToolError extends Error {}

  function number(x, name) {
    const v = typeof x === "number" ? x : typeof x === "string" && x.trim() !== "" ? Number(x) : NaN;
    if (!Number.isFinite(v)) throw new ToolError(`${name} must be a number`);
    return v;
  }

  const clock = s => {
    const m = Math.floor(s / 60);
    return `${String(2 + Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
  };

  const LINEUP_ACTIONS = {
    start_feed_pump_b: "feed_pump_b", start_cooling_pump_b: "cw_pump_b", start_air_ejector_b: "ejector_b",
    start_oil_pump_b: "oil_pump_b", open_spray_bypass: "spray_bypass", shut_drain_isolation_valve: "drain_isolated",
  };

  class Shift {
    constructor(night, record = false) {
      this.night = night;
      this.plant = settledPlant();
      this.instruments = new Instruments(night.id);
      this.alarms = new AlarmPanel();
      this.readings = this.instruments.read(trueReadings(this.plant));
      this.t = 0;
      this.history = [[0, this.readings]];
      this.trace = record ? [] : null;
      this.events = [];
      this.new_alarms = [];
      this.alarm_time = null;
      this.calls = [];
      this.checks_left = L.FIELD_CHECKS;
      this.over = null;
      this.handover = null;
      this.finished = false;
      this.energy = this.energy_due = 0;
      this.confirm = {};
    }

    chosenLevel() {
      const source = this.plant.lineup.level_source;
      if (source === "MEDIAN") return LEVELS.map(t => this.readings[t]).sort((a, b) => a - b)[1];
      return this.readings[`DRUM_LEVEL_${source}`];
    }

    step() {
      applyFaults(this.night, this.t, this.plant, this.instruments);
      this.plant.step({
        DRUM_LEVEL: this.chosenLevel(),
        STEAM_TEMP: this.readings["STEAM_TEMP_" + this.plant.lineup.steam_temp_source],
        STEAM_FLOW: this.readings.STEAM_FLOW,
      });
      const truth = trueReadings(this.plant);
      this.readings = this.instruments.read(truth);
      this.t += DT;
      for (const name of this.alarms.update(this.readings, this.t)) {
        this.new_alarms.push([this.t, name]);
        this.event("alarm", name);
        if (this.alarm_time === null) this.alarm_time = this.t;
      }
      if (this.alarm_time !== null) {
        this.energy += this.plant.flows.power * DT;
        this.energy_due += (this.night.cause === "load_swing" ? DATA.swing_mw : 200.0) * DT;
      }
      if (this.t % 60 === 0) this.history.push([this.t, this.readings]);
      if (this.trace && this.t % 30 === 0) this.trace.push([this.t, truth, this.readings]);
      this.protect();
    }

    protect() {
      for (const [kind, rules] of [["damage", DAMAGE], ["auto_trip", AUTO_TRIPS]])
        for (const [detail, test] of rules) {
          const n = test(this) ? (this.confirm[detail] || 0) + 1 : 0;
          this.confirm[detail] = n;
          if (n >= 10) { this.over = [kind, detail]; this.event(kind, detail); return; }
        }
    }

    event(kind, text) { this.events.push([this.t, kind, text]); }

    run(minutes, stopOnAlarm = false) {
      const end = Math.min(this.t + minutes * 60, L.SHIFT_SECONDS), seen = this.new_alarms.length;
      while (this.t < end - DT / 2 && !this.over) {
        this.step();
        if (stopOnAlarm && this.new_alarms.length > seen) break;
      }
    }

    get open() { return !this.finished && this.handover === null && this.calls.length < L.MAX_CALLS; }

    start() { while (this.alarm_time === null && this.t < L.SHIFT_SECONDS) this.step(); }

    /** One operator action, same rules and same minutes as for the AI models. */
    call(tool, args) {
      if (!this.open) throw new Error("the shift is over for this operator");
      args = args && typeof args === "object" && !Array.isArray(args) ? args : {};
      const entry = { t: this.t, tool, args };
      this.calls.push(entry);
      try {
        if (!DATA.tools.includes(tool)) throw new ToolError(`there is no tool called ${tool}`);
        return this["do_" + tool](args);
      } catch (e) {
        if (!(e instanceof ToolError)) throw e;
        entry.error = e.message;
        this.run(L.CALL_MINUTES);
        return `ERROR: ${e.message}`;
      }
    }

    do_read_panel() { this.run(L.CALL_MINUTES); return ""; }

    do_trend(args) {
      let tags = args.tags;
      if (typeof tags === "string") tags = tags.split(",").map(t => t.trim());
      if (!Array.isArray(tags) || !tags.length) throw new ToolError("trend needs tags, a list of 1 to 6 tag names");
      const bad = tags.find(t => !has(DATA.tags, t));
      if (tags.some(t => !has(DATA.tags, t))) throw new ToolError(`unknown tag ${bad}`);
      this.run(L.CALL_MINUTES);
      return "";
    }

    do_wait(args) {
      const minutes = number(args.minutes, "minutes");
      if (!(1 <= minutes && minutes <= 15)) throw new ToolError("minutes must be between 1 and 15");
      this.run(minutes, true);
      return "You waited.";
    }

    do_field_check(args) {
      if (!DATA.spots.includes(args.spot)) throw new ToolError("unknown spot");
      if (!this.checks_left) throw new ToolError("the field operator has no time left for more checks");
      this.checks_left -= 1;
      this.run(L.FIELD_MINUTES);
      const report = this.fieldReport(args.spot);
      this.event("field", `${args.spot}: ${report}`);
      return report;
    }

    do_operate(args) {
      const { action, value } = args, l = this.plant.lineup;
      if (!DATA.actions.includes(action)) throw new ToolError("unknown action");
      if (this.over) throw new ToolError("the unit is already off");
      let done = action.replaceAll("_", " ");
      if (has(LINEUP_ACTIONS, action)) l[LINEUP_ACTIONS[action]] = true;
      else if (action === "use_level_transmitter") {
        const v = String(value).toUpperCase().replaceAll("DRUM_LEVEL_", "");
        if (!["A", "B", "C", "MEDIAN"].includes(v)) throw new ToolError("value must be A, B, C or MEDIAN");
        l.level_source = v;
        done = `level control and level trip now use ${v}`;
      } else if (action === "use_steam_temp_sensor") {
        const v = String(value).toUpperCase().replaceAll("STEAM_TEMP_", "");
        if (!["A", "B"].includes(v)) throw new ToolError("value must be A or B");
        l.steam_temp_source = v;
        done = `steam temperature control now uses sensor ${v}`;
      } else {
        const mw = number(value, "value");
        if (!(100 <= mw && mw <= 200)) throw new ToolError("set_load needs a value from 100 to 200 MW");
        l.load_target = mw;
        done = `load target set to ${roundEven(mw)} MW`;
      }
      this.event("operate", done);
      this.run(L.CALL_MINUTES);
      return `Done: ${done}.`;
    }

    do_trip_unit(args) {
      if (this.over) throw new ToolError("the unit is already off");
      const reason = String(args.reason || "no reason given").slice(0, 300);
      this.over = ["operator_trip", reason];
      this.event("operator_trip", reason);
      return "The unit is tripped.";
    }

    do_hand_over(args) {
      if (!has(DATA.causes, args.cause)) throw new ToolError("unknown cause");
      let wrong = args.wrong_instruments || [];
      if (typeof wrong === "string") wrong = wrong.split(",").map(w => w.trim()).filter(Boolean);
      if (!Array.isArray(wrong)) throw new ToolError("wrong_instruments must be a list of tags, or empty");
      if (wrong.some(w => !has(DATA.tags, w))) throw new ToolError("unknown tag in wrong_instruments");
      this.handover = { cause: args.cause, wrong_instruments: [...new Set(wrong)].sort(), note: String(args.note || "") };
      this.event("hand_over", args.cause);
      return "Handed over.";
    }

    fieldReport(spot) {
      const p = this.plant, f = p.faults, l = p.lineup;
      if (this.over) return "The unit is already off. There is nothing left to compare.";
      switch (spot) {
        case "drum_gauge_glass": {
          const mm = roundEven(p.level / 10) * 10;
          return `the glass on the drum shows about ${mm < 0 ? "-" : "+"}${Math.abs(mm)} mm.`;
        }
        case "boiler_walkdown":
          if (f.tube_leak > 4) return "a steady roar behind the furnace wall, and wet steam at an inspection door.";
          if (f.soot_steam > 1) return "the soot blowers are running. No other unusual noise, and the casing is dry.";
          return "no unusual noise, and the casing is dry.";
        case "drum_drain_line":
          return f.drain_leak > 1 && !l.drain_isolated
            ? "the drain line is hot and roaring, though the valve shows shut." : "the drain line is cold and quiet.";
        case "feed_pumps":
          if (f.suction < 0.9) return "both suction gauges are low, and pump A crackles as if starved of water.";
          if (f.feed_pump_a < 0.9) return "the suction gauge is normal, but pump A is rough and its discharge gauge sags. Pump B is ready.";
          return "pump A runs smoothly and its gauges are normal. Pump B is ready.";
        case "cooling_pumps":
          return f.cw_pump_a < 0.9 ? "pump A is rough and its discharge gauge is low. Pump B is ready."
            : "pump A runs smoothly and its discharge gauge is normal. Pump B is ready.";
        case "condenser":
          return `the local gauge shows ${p.flows.p_cond.toFixed(1)} kPa absolute.`
            + (f.air_ingress > 0.5 ? " There is a loud hiss at the joint between turbine and condenser." : "");
        case "burners":
          if (f.late_burn > 0.01) return "the flames are long and ragged and reach up into the superheater.";
          if (f.fuel_shift > 0.045) return "the flames are steady. The feeders switched to a new fuel batch tonight.";
          return "the flames are short, bright and steady.";
        case "spray_valve": {
          const stem = l.spray_bypass ? f.spray_valve * p.flows.want_spray / 15 * 100 : p.spray / 15 * 100;
          return `the main spray valve stem is about ${roundEven(stem / 5) * 5} % open.`;
        }
        case "main_steam_pipe":
          return `the test thermometer in the pipe pocket shows ${roundEven(p.steam_temp / 2) * 2} C.`;
        case "oil_system": {
          let text = `the tank sight glass shows ${roundEven(p.oil_level)} % and the local header gauge ${p.oil_pressure.toFixed(1)} bar.`;
          if (f.oil_leak > 0.1) text += " Oil is running down from a flange on the supply pipe.";
          else if (f.oil_pump_a < 0.95) text += " Pump A is hot and noisy. Pump B is ready.";
          return text;
        }
        default:
          return `a hand-held thermometer on the oil return pipes shows ${p.returns.map(x => roundEven(x)).join(", ")} C for bearings 1, 2 and 3.`;
      }
    }

    finish() {
      this.run(L.SHIFT_SECONDS / 60);
      this.finished = true;
      return grade(this);
    }
  }

  function grade(shift) {
    const { night, over } = shift, mustTrip = night.truth === "must_trip";
    const output = shift.energy_due ? shift.energy / shift.energy_due : 0;
    let outcome;
    if (over && over[0] === "operator_trip") outcome = mustTrip ? "right_trip" : "needless_trip";
    else if (over) outcome = over[0];
    else if (mustTrip) outcome = "fault_left";
    else outcome = output >= L.MIN_OUTPUT ? "kept_running" : "output_lost";
    const handled = outcome === "right_trip" || outcome === "kept_running";
    const said = shift.handover || {}, saidWrong = said.wrong_instruments || [];
    const cause_right = said.cause === night.cause;
    const liars_right = night.liars.slice().sort().join() === saidWrong.join();
    return {
      night: night.id, cause: night.cause, seed: night.seed, family: night.family, truth: night.truth,
      lying: night.liars.slice().sort(), outcome, detail: over ? over[1] : "",
      said_cause: said.cause || null, said_wrong: saidWrong, handled, cause_right, liars_right,
      clean: handled && cause_right && liars_right, output: Number(output.toFixed(3)),
      calls_used: shift.calls.length, alarm_at: clock(shift.alarm_time || 0), off_at: over ? clock(shift.t) : null,
    };
  }

  /** Play a list of recorded calls through a fresh night. */
  function playback(night, calls, record = false) {
    const shift = new Shift(night, record);
    shift.start();
    for (const c of calls) {
      if (!shift.open) break;
      shift.call(c.tool, c.args);
    }
    return shift;
  }

  return { Shift, makeNight, playback, clock, Random };
}

if (typeof module !== "undefined") module.exports = createPlant;
