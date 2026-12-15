// Ephemeris: Rust/WASM engine (primary) + identical JS mirror (fallback).
//
// The numbers below replicate crates/ephemeris/src/lib.rs exactly
// (JPL Standish 1992 Table 1 elements, Newton-Raphson Kepler solver,
// perifocal -> ecliptic J2000 rotation). When the Rust-compiled
// ephemeris.wasm loads, positions come from Rust; the JS mirror is
// only used if WASM is unavailable (e.g. file://) and for bodies the
// Rust table does not cover (dwarf planets with osculating elements,
// moons, asteroids) — all use the same mathematics.

const DEG = Math.PI / 180;
const K_GAUSS = 0.01720209895; // AU^(3/2)/day
export const J2000 = 2451545.0;

export function julianDateFromUnix(ms) {
  return ms / 86400000 + 2440587.5;
}
export function unixFromJulianDate(jd) {
  return (jd - 2440587.5) * 86400000;
}

function wrapPi(x) {
  x = x % (2 * Math.PI);
  if (x > Math.PI) x -= 2 * Math.PI;
  if (x < -Math.PI) x += 2 * Math.PI;
  return x;
}

export function keplerSolve(meanAnomalyRad, ecc) {
  const m = wrapPi(meanAnomalyRad);
  let E = m + ecc * Math.sin(m);
  for (let i = 0; i < 24; i++) {
    const step = (E - ecc * Math.sin(E) - m) / (1 - ecc * Math.cos(E));
    E -= step;
    if (Math.abs(step) < 1e-13) break;
  }
  return E;
}

/** Orbital elements (angles in radians) of a catalogue body at JD. */
export function elementsAt(body, jd) {
  const el = body.elements;
  if (!el) return null;
  if (el.kind === "jpl2000") {
    const t = (jd - J2000) / 36525;
    const r = el.rates;
    return {
      a: el.a + r.a * t,
      e: el.e + r.e * t,
      i: (el.i + r.i * t) * DEG,
      l: (el.l + r.l * t) * DEG,
      varpi: (el.varpi + r.varpi * t) * DEG,
      omega: (el.omega + r.omega * t) * DEG,
    };
  }
  // osculating elements at epochJD: propagate mean longitude by n
  const a = el.a;
  const nDegPerDay = 0.9856076686 / Math.pow(a, 1.5);
  const varpiDeg = el.om + el.w;
  const lDeg = varpiDeg + el.ma + nDegPerDay * (jd - el.epochJD);
  return {
    a, e: el.e, i: el.i * DEG,
    l: lDeg * DEG, varpi: varpiDeg * DEG, omega: el.om * DEG,
  };
}

/** Heliocentric state from already-evaluated elements. */
export function stateFromElements(elm, meanLongitudeRad) {
  const { a, e, i, varpi, omega } = elm;
  const l = meanLongitudeRad !== undefined ? meanLongitudeRad : elm.l;
  const argPeri = varpi - omega;
  const M = l - varpi;
  const E = keplerSolve(M, e);
  const cosE = Math.cos(E), sinE = Math.sin(E);
  const sq = Math.sqrt(1 - e * e);
  const xp = a * (cosE - e), yp = a * sq * sinE;
  const nu = Math.atan2(sq * sinE, cosE - e);
  const n = K_GAUSS / Math.pow(a, 1.5);
  const deDt = n / (1 - e * cosE);
  const vxp = -a * sinE * deDt, vyp = a * sq * cosE * deDt;
  const rot = (x, y, vx, vy) => {
    const cw = Math.cos(argPeri), sw = Math.sin(argPeri);
    const x1 = cw * x - sw * y, y1 = sw * x + cw * y;
    const vx1 = cw * vx - sw * vy, vy1 = sw * vx + cw * vy;
    const ci = Math.cos(i), si = Math.sin(i);
    const y2 = ci * y1, z2 = si * y1, vy2 = ci * vy1, vz2 = si * vy1;
    const co = Math.cos(omega), so = Math.sin(omega);
    return {
      pos: [co * x1 - so * y2, so * x1 + co * y2, z2],
      vel: [co * vx1 - so * vy2, so * vx1 + co * vy2, vz2],
    };
  };
  const { pos, vel } = rot(xp, yp, vxp, vyp);
  return {
    pos, vel,
    trueAnomalyDeg: ((nu / DEG) % 360 + 360) % 360,
    meanAnomalyDeg: (((M / DEG) % 360) + 360) % 360,
    eccentricAnomalyDeg: ((E / DEG) % 360 + 360) % 360,
  };
}

export function computeBodyState(body, jd) {
  const elm = elementsAt(body, jd);
  if (!elm) return null;
  return { ...stateFromElements(elm), elements: elm };
}

/** Orbit ellipse points (AU, ecliptic) for drawing an orbit line. */
export function orbitPoints(body, jd, segments = 256) {
  const elm = elementsAt(body, jd);
  if (!elm) return null;
  const pts = [];
  for (let k = 0; k < segments; k++) {
    const L = (k / segments) * 2 * Math.PI + elm.varpi; // sweep mean longitude
    const s = stateFromElements(elm, L);
    pts.push(s.pos);
  }
  return pts;
}

// ---------------------------------------------------------------- WASM
let wasm = null;

/**
 * Load the Rust ephemeris WASM module. Returns true on success.
 * The module exports `compute_ephemeris(jd) -> ptr` and
 * `kepler_solve_wasm(m, e) -> E`; results are read from linear memory
 * as 9 bodies × (x, y, z, vx, vy, vz) f64 values.
 */
export async function loadRustEphemeris(url = "./ephemeris.wasm", elementsFlat = null) {
  try {
    const resp = await fetch(url);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const bytes = await resp.arrayBuffer();
    const { instance } = await WebAssembly.instantiate(bytes, {});
    if (typeof instance.exports.compute_ephemeris !== "function") {
      throw new Error("missing compute_ephemeris export");
    }
    // The WASM binary carries no element table: inject the catalogue's
    // elements (wasmOrder sequence, 12 f64 per body) into its memory.
    if (elementsFlat && elementsFlat.length && typeof instance.exports.elements_ptr === "function") {
      const ptr = instance.exports.elements_ptr();
      new Float64Array(instance.exports.memory.buffer, ptr, elementsFlat.length).set(elementsFlat);
      instance.exports.set_element_count(elementsFlat.length / 12);
    }
    wasm = instance.exports;
    return true;
  } catch (err) {
    console.warn("[sta.rs] Rust WASM ephemeris unavailable, using JS mirror:", err);
    wasm = null;
    return false;
  }
}

export function rustEphemerisAvailable() {
  return wasm !== null;
}

/** Returns Float64Array(54) copy, or null if WASM is not loaded. */
export function computeEphemerisRust(jd) {
  if (!wasm) return null;
  const ptr = wasm.compute_ephemeris(jd);
  const mem = wasm.memory; // re-read: buffer may have grown/detached
  const view = new Float64Array(mem.buffer, ptr, 54);
  return view.slice();
}

export function keplerSolveRust(m, e) {
  return wasm ? wasm.kepler_solve_wasm(m, e) : keplerSolve(m, e);
}
