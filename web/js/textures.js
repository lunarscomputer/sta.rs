// Deterministic procedural surface textures — fully data-driven.
//
// Every parameter comes from the body's catalogue record:
//   appearance.kind     "star" | "bands" | "earthlike" | "surface"
//   appearance.palette  ramp stops [[pos,[r,g,b]], …] (bands/surface)
//   appearance.ocean/land/seaLevel/iceLat (earthlike)
//   appearance.turbulence / equatorDarken (bands)
//   appearance.features {craters, polarCaps, maria, lineae,
//                        volcanoSpecks, speckles, tigerStripes,
//                        brightFacula, heart, darkSpot, spot,
//                        streaks, polarLakes, frostCap}
//   appearance.material {roughness, metalness, bumpScale} (read by main.js)
//   effectiveTempK      (stars: colour is derived from temperature)
// Bodies without appearance data fall back to a surface ramp derived
// from their catalogue `color`, so a minimal drop-in JSON still renders.
// A seamless horizontal wrap is guaranteed: the noise lattice is
// periodic in longitude.

import * as THREE from "three";

function hashSeed(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Periodic value-noise field over [0,1)x[0,1), returned as Float32Array(w*h). */
function noiseField(w, h, seedText, baseCells = 8, octaves = 5) {
  const rand = mulberry32(hashSeed(seedText));
  const out = new Float32Array(w * h);
  let ampSum = 0;
  const amps = [];
  for (let o = 0; o < octaves; o++) { const a = Math.pow(0.55, o); amps.push(a); ampSum += a; }
  for (let o = 0; o < octaves; o++) {
    const cellsX = baseCells * (1 << o);
    const cellsY = Math.max(2, Math.round((baseCells / 2) * (1 << o)));
    const grid = new Float32Array(cellsX * cellsY);
    for (let i = 0; i < grid.length; i++) grid[i] = rand();
    const scale = amps[o] / ampSum;
    for (let y = 0; y < h; y++) {
      const ny = (y / h) * cellsY;
      let iy = Math.floor(ny);
      if (iy >= cellsY) iy = cellsY - 1;
      const fy = ny - iy;
      const sy = fy * fy * (3 - 2 * fy);
      const iy1 = Math.min(iy + 1, cellsY - 1);
      const row0 = iy * cellsX, row1 = iy1 * cellsX;
      const dstRow = y * w;
      for (let x = 0; x < w; x++) {
        const nx = (x / w) * cellsX;
        const ix = Math.floor(nx) % cellsX;
        const fx = nx - Math.floor(nx);
        const sx = fx * fx * (3 - 2 * fx);
        const ix1 = ix + 1 === cellsX ? 0 : ix + 1;
        const c00 = grid[row0 + ix], c10 = grid[row0 + ix1];
        const c01 = grid[row1 + ix], c11 = grid[row1 + ix1];
        const top = c00 + (c10 - c00) * sx;
        const bot = c01 + (c11 - c01) * sx;
        out[dstRow + x] += scale * (top + (bot - top) * sy);
      }
    }
  }
  return out;
}

function makeCanvas(w, h) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  return c;
}

function toTexture(canvas, srgb = true) {
  const tex = new THREE.CanvasTexture(canvas);
  if (srgb) tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.anisotropy = 8;
  return tex;
}

const lerp = (a, b, t) => a + (b - a) * t;
const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
const clamp255 = (v) => Math.max(0, Math.min(255, Math.round(v)));

function ramp(stops, t) {
  t = clamp01(t);
  for (let i = 1; i < stops.length; i++) {
    if (t <= stops[i][0]) {
      const [p1, c1] = stops[i - 1], [p2, c2] = stops[i];
      const f = p2 === p1 ? 0 : (t - p1) / (p2 - p1);
      return [lerp(c1[0], c2[0], f), lerp(c1[1], c2[1], f), lerp(c1[2], c2[2], f)];
    }
  }
  return stops[stops.length - 1][1];
}

function parseHexColor(css) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(css || ""));
  if (!m) return [160, 160, 160];
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function derivedRamp(base) {
  const dark = base.map((c) => c * 0.55);
  const light = base.map((c) => lerp(c, 255, 0.35));
  return [[0, dark], [0.5, base], [1, light]];
}

/** Approximate blackbody colour [r,g,b] (0-255) for an effective
 *  temperature in kelvin (Tanner Helland approximation). */
export function blackbodyColor(kelvin) {
  const t = Math.max(1000, Math.min(40000, kelvin)) / 100; // kelvin required (validator-enforced for stars)
  let r, g, b;
  r = t <= 66 ? 255 : 329.698727446 * Math.pow(t - 60, -0.1332047592);
  g = t <= 66 ? 99.4708025861 * Math.log(t) - 161.1195681661
    : 288.1221695283 * Math.pow(t - 60, -0.0755148492);
  b = t >= 66 ? 255 : t <= 19 ? 0 : 138.5177312231 * Math.log(t - 10) - 305.0447927307;
  return [clamp255(r), clamp255(g), clamp255(b)];
}
export function rgbCss([r, g, b]) { return `rgb(${r},${g},${b})`; }

function drawCraters(ctx, w, h, seedText, count, maxR, alpha = 0.5) {
  if (!count) return;
  const rand = mulberry32(hashSeed(seedText + ":craters"));
  for (let i = 0; i < count; i++) {
    const x = rand() * w, y = h * 0.06 + rand() * h * 0.88;
    const r = 1 + Math.pow(rand(), 2.2) * maxR;
    ctx.save();
    ctx.strokeStyle = `rgba(0,0,0,${alpha * (0.4 + rand() * 0.6)})`;
    ctx.lineWidth = Math.max(1, r * 0.18);
    ctx.beginPath(); ctx.arc(x, y, r, Math.PI * 0.15, Math.PI * 1.1); ctx.stroke();
    ctx.strokeStyle = `rgba(255,255,255,${alpha * 0.5})`;
    ctx.beginPath(); ctx.arc(x, y, r, Math.PI * 1.15, Math.PI * 2.1); ctx.stroke();
    ctx.fillStyle = `rgba(0,0,0,${alpha * 0.25})`;
    ctx.beginPath(); ctx.arc(x, y, r * 0.75, 0, Math.PI * 2); ctx.fill();
    ctx.restore();
  }
}

function fillFromField(ctx, w, h, field, colourFn) {
  const img = ctx.createImageData(w, h);
  const d = img.data;
  for (let y = 0; y < h; y++) {
    const v = y / h;
    for (let x = 0; x < w; x++) {
      const idx = y * w + x;
      const [r, g, b] = colourFn(field[idx], x / w, v, idx);
      const o = idx * 4;
      d[o] = r; d[o + 1] = g; d[o + 2] = b; d[o + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
}

function drawPolarLakes(ctx, w, h, seedText, count) {
  if (!count) return;
  ctx.save(); ctx.fillStyle = "rgba(40,26,14,0.85)";
  const rand = mulberry32(hashSeed(seedText + ":lakes"));
  for (let i = 0; i < count; i++) {
    ctx.beginPath();
    ctx.ellipse(w * (0.25 + rand() * 0.5), h * (0.04 + rand() * 0.05), 8 + rand() * 26, 4 + rand() * 8, 0, 0, 7);
    ctx.fill();
  }
  ctx.restore();
}

export function createBodyTexture(body) {
  const id = body.id;
  const app = body.appearance || {};
  const kind = app.kind || "surface";
  const feats = app.features || {};
  const radKm = body.radiusKm || 0;
  const [w, h] = radKm >= 15000 ? [2048, 1024] : radKm >= 500 ? [1024, 512] : radKm >= 50 ? [512, 256] : [256, 128];
  const canvas = makeCanvas(w, h);
  const ctx = canvas.getContext("2d");
  const field = noiseField(w, h, id, 8, 5);
  const field2 = noiseField(w, h, id + ":detail", 24, 3);
  const palette = app.palette || derivedRamp(parseHexColor(body.color));

  if (kind === "star") {
    const base = blackbodyColor(body.effectiveTempK);
    const dark = base.map((c) => c * 0.5);
    const hot = base.map((c) => lerp(c, 255, 0.35));
    const stops = [[0, dark], [0.45, base], [0.78, hot], [1, hot]];
    fillFromField(ctx, w, h, field, (n, u, v, idx) => {
      const g = clamp01(0.45 + (n - 0.5) * 1.1 + (field2[idx] - 0.5) * 0.5);
      return ramp(stops, g);
    });
    return toTexture(canvas);
  }

  if (kind === "bands") {
    const turbo = app.turbulence ?? 0.02;
    const darken = app.equatorDarken ?? 0;
    fillFromField(ctx, w, h, field, (n, u, v, idx) => {
      const lat = clamp01(v + (n - 0.5) * 2 * turbo + Math.sin(u * 22 + v * 40) * turbo * 0.4);
      const bandEdge = Math.abs(((lat * 9) % 1) - 0.5) * 2;
      const shade = 0.9 + bandEdge * 0.1 + (field2[idx] - 0.5) * 0.14;
      const latAbs = Math.abs(v - 0.5) * 2;
      const eq = 1 - darken * Math.max(0, 1 - latAbs / 0.55);
      const c = ramp(palette, lat);
      return [c[0] * shade * eq, c[1] * shade * (darken ? 0.97 * eq + (1 - eq) : 1), c[2] * shade * eq];
    });
    if (feats.spot) {
      const { u, v, color = [198, 96, 64] } = feats.spot;
      const grd = ctx.createRadialGradient(w * u, h * v, 4, w * u, h * v, w * 0.055);
      grd.addColorStop(0, `rgba(${color[0]},${color[1]},${color[2]},0.95)`);
      grd.addColorStop(0.55, `rgba(${color[0]},${color[1]},${color[2]},0.9)`);
      grd.addColorStop(1, `rgba(${color[0]},${color[1]},${color[2]},0)`);
      ctx.fillStyle = grd;
      ctx.save(); ctx.translate(w * u, h * v); ctx.scale(1, 0.52); ctx.translate(-w * u, -h * v);
      ctx.fillRect(w * (u - 0.11), h * (v - 0.11), w * 0.22, h * 0.22);
      ctx.restore();
    }
    if (feats.darkSpot) {
      const { u, v } = feats.darkSpot;
      ctx.save(); ctx.fillStyle = "rgba(24,38,110,0.65)";
      ctx.beginPath(); ctx.ellipse(w * u, h * v, w * 0.045, h * 0.05, 0, 0, Math.PI * 2); ctx.fill();
      if (feats.streaks) {
        ctx.strokeStyle = "rgba(255,255,255,0.55)"; ctx.lineWidth = 3;
        for (let i = 0; i < feats.streaks; i++) {
          ctx.beginPath();
          ctx.moveTo(w * (u - 0.12 + i * 0.07), h * (v - 0.06 + (i % 3) * 0.06));
          ctx.lineTo(w * (u - 0.06 + i * 0.07), h * (v - 0.04 + (i % 3) * 0.06));
          ctx.stroke();
        }
      }
      ctx.restore();
    }
    drawPolarLakes(ctx, w, h, id, feats.polarLakes || 0);
    return toTexture(canvas);
  }

  if (kind === "earthlike") {
    const seaLevel = app.seaLevel ?? 0.545;
    const iceLat = app.iceLat ?? 0.86;
    const ocean = app.ocean || [[0, [8, 32, 86]], [1, [38, 106, 168]]];
    const land = app.land || [[0, [82, 122, 58]], [1, [198, 186, 146]]];
    fillFromField(ctx, w, h, field, (n, u, v, idx) => {
      const lat = Math.abs(v - 0.5) * 2;
      const detail = field2[idx];
      const m = n * 0.78 + detail * 0.22;
      if (lat > iceLat + (detail - 0.5) * 0.06) return [240, 246, 252];
      if (m > seaLevel) {
        const dry = clamp01(1 - lat * 1.6) * (detail > 0.45 ? 1 : 0.35);
        const g = m + (detail - 0.5) * 0.18;
        return ramp(land, clamp01(((g - seaLevel) / (1 - seaLevel)) * 1.4 - dry * 0.3 + (1 - lat) * 0.12));
      }
      const depth = clamp01((seaLevel - m) * 2.4);
      return ramp(ocean, 1 - depth * 0.85);
    });
    return toTexture(canvas);
  }

  // kind === "surface" (and fallback for unknown kinds)
  const caps = feats.polarCaps;
  const frost = feats.frostCap;
  fillFromField(ctx, w, h, field, (n, u, v, idx) => {
    let c = ramp(palette, clamp01(n * 1.12 - 0.04 + (field2[idx] - 0.5) * 0.12));
    if (caps) {
      const lat = Math.abs(v - 0.5) * 2;
      if (lat > caps.lat + (field2[idx] - 0.5) * 0.05) return caps.color;
    }
    if (frost && v > frost.fromV) c = c.map((x) => x * frost.factor);
    if (feats.speckles && field2[idx] > 0.9) c = c.map((x) => x + 70);
    return c;
  });
  if (feats.maria) {
    ctx.save(); ctx.globalAlpha = feats.maria.alpha ?? 0.55; ctx.fillStyle = "#6e6e72";
    const rand = mulberry32(hashSeed(id + ":maria"));
    for (let i = 0; i < (feats.maria.count || 14); i++) {
      ctx.beginPath();
      ctx.ellipse(rand() * w * 0.7 + w * 0.1, h * 0.3 + rand() * h * 0.35, 30 + rand() * 90, 20 + rand() * 55, rand() * 3, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }
  if (feats.lineae) {
    ctx.save();
    const rand = mulberry32(hashSeed(id + ":lineae"));
    const lc = feats.lineaeColor || [158, 84, 58];
    for (let i = 0; i < feats.lineae; i++) {
      ctx.strokeStyle = `rgba(${lc[0]},${lc[1]},${lc[2]},${0.25 + rand() * 0.5})`;
      ctx.lineWidth = 0.6 + rand() * 2.4;
      let x = rand() * w, y = rand() * h;
      ctx.beginPath(); ctx.moveTo(x, y);
      const segs = 3 + (rand() * 5) | 0;
      for (let s = 0; s < segs; s++) { x += (rand() - 0.5) * w * 0.3; y += (rand() - 0.5) * h * 0.25; ctx.lineTo(x, y); }
      ctx.stroke();
    }
    ctx.restore();
  }
  if (feats.volcanoSpecks) {
    ctx.save(); ctx.fillStyle = "rgba(70,40,16,0.8)";
    const rand = mulberry32(hashSeed(id + ":volcanoes"));
    for (let i = 0; i < feats.volcanoSpecks; i++) { ctx.beginPath(); ctx.arc(rand() * w, rand() * h, 1 + rand() * 3, 0, 7); ctx.fill(); }
    ctx.restore();
  }
  if (feats.tigerStripes) {
    ctx.save(); ctx.strokeStyle = "rgba(120,190,232,0.8)"; ctx.lineWidth = 2.5;
    for (let i = 0; i < 4; i++) {
      ctx.beginPath();
      ctx.moveTo(w * (0.28 + i * 0.15), h * 0.93);
      ctx.quadraticCurveTo(w * (0.34 + i * 0.15), h * 0.985, w * (0.42 + i * 0.15), h * 0.99);
      ctx.stroke();
    }
    ctx.restore();
  }
  if (feats.brightFacula) {
    const { u, v } = feats.brightFacula;
    const grd = ctx.createRadialGradient(w * u, h * v, 1, w * u, h * v, 26);
    grd.addColorStop(0, "rgba(250,250,244,0.95)"); grd.addColorStop(1, "rgba(250,250,244,0)");
    ctx.fillStyle = grd; ctx.fillRect(w * (u - 0.07), h * (v - 0.09), w * 0.14, h * 0.18);
  }
  if (feats.heart) {
    const { u, v, color = [246, 238, 222] } = feats.heart;
    ctx.save(); ctx.translate(w * u, h * v);
    ctx.fillStyle = `rgba(${color[0]},${color[1]},${color[2]},0.92)`;
    ctx.beginPath();
    ctx.arc(-w * 0.022, -h * 0.03, w * 0.028, 0, Math.PI * 2);
    ctx.arc(w * 0.024, -h * 0.035, w * 0.033, 0, Math.PI * 2);
    ctx.moveTo(-w * 0.05, -h * 0.005);
    ctx.quadraticCurveTo(0, h * 0.16, w * 0.057, -h * 0.01);
    ctx.quadraticCurveTo(0, h * 0.03, -w * 0.05, -h * 0.005);
    ctx.fill(); ctx.restore();
  }
  if (feats.craters) {
    drawCraters(ctx, w, h, id, feats.craters.count || 400, feats.craters.maxR || 8, feats.craters.alpha ?? 0.5);
  }
  return toTexture(canvas);
}

export function createCloudTexture() {
  const w = 1024, h = 512;
  const canvas = makeCanvas(w, h);
  const ctx = canvas.getContext("2d");
  const field = noiseField(w, h, "earth-clouds", 10, 6);
  const field2 = noiseField(w, h, "earth-clouds2", 4, 4);
  const img = ctx.createImageData(w, h);
  const d = img.data;
  for (let i = 0; i < w * h; i++) {
    const n = field[i] * 0.7 + field2[i] * 0.3;
    const a = clamp01((n - 0.57) * 6.5);
    const o = i * 4;
    d[o] = 255; d[o + 1] = 255; d[o + 2] = 255; d[o + 3] = a * 235;
  }
  ctx.putImageData(img, 0, 0);
  return toTexture(canvas);
}

/** Radial ring texture. RingGeometry UVs map the disc onto [0,1]² with
 *  the outer radius at 0.5, so bands are drawn as concentric annuli.
 *  `kind` comes from the body's JSON rings record. */
export function createRingTexture(kind) {
  const s = 1024, half = s / 2;
  const canvas = makeCanvas(s, s);
  const ctx = canvas.getContext("2d");
  const rand = mulberry32((kind === "saturn" ? 777 : 333) >>> 0);
  const band = (rInFrac, rOutFrac, rgba) => {
    ctx.beginPath();
    ctx.arc(half, half, rOutFrac * half, 0, Math.PI * 2);
    ctx.arc(half, half, rInFrac * half, 0, Math.PI * 2, true);
    ctx.fillStyle = rgba; ctx.fill();
  };
  ctx.clearRect(0, 0, s, s);
  if (kind === "saturn") {
    // Fractions are of the OUTER ring radius (136,775 km from centre).
    // C ring 74,658–92,000 km (very faint), B ring to 117,580, Cassini
    // division 117,580–122,170, A ring to 136,775, Encke gap ~133,600.
    const R = 136775;
    const fr = (km) => km / R;
    band(fr(74658), fr(92000), "rgba(190,178,158,0.20)");
    band(fr(92000), fr(117580), "rgba(226,214,192,0.82)"); // B-ring base sheet
    band(fr(122170), fr(133400), "rgba(212,198,172,0.55)"); // A-ring base sheet
    for (let r = 92000; r < 117580; r += 700) {
      const a = 0.55 + rand() * 0.4;
      band(fr(r), fr(r + 650), `rgba(${232 + rand() * 18},${222 + rand() * 14},${196 + rand() * 12},${a})`);
    }
    band(fr(117580), fr(118600), "rgba(214,204,186,0.5)");
    band(fr(118600), fr(122170), "rgba(20,18,16,0.0)"); // Cassini division (gap)
    for (let r = 122170; r < 133400; r += 800) {
      band(fr(r), fr(r + 740), `rgba(${216 + rand() * 16},${204 + rand() * 14},${178 + rand() * 12},${0.5 + rand() * 0.35})`);
    }
    band(fr(133400), fr(134250), "rgba(15,13,11,0)"); // Encke gap
    band(fr(134250), fr(136775), "rgba(205,192,168,0.55)");
    band(fr(136775), fr(140000), "rgba(200,190,170,0.10)");
  } else if (kind === "jupiter") {
    for (let r = 0.71; r < 1.0; r += 0.012) {
      band(r, r + 0.011, `rgba(206,186,160,${0.05 + rand() * 0.13})`);
    }
    band(0.78, 0.84, "rgba(220,202,176,0.28)"); // main ring sheet
  } else if (kind === "uranus") {
    const ringlets = [0.06, 0.18, 0.34, 0.45, 0.58, 0.72, 0.86];
    for (const f of ringlets) band(f, f + 0.008, "rgba(210,225,228,0.65)");
    band(0.45, 0.9, "rgba(170,190,196,0.06)");
  } else {
    // Neptune: faint, with brighter arcs (Adams ring)
    for (let r = 0.66; r < 1.0; r += 0.02) band(r, r + 0.016, `rgba(180,196,220,${0.05 + rand() * 0.08})`);
    for (let i = 0; i < 3; i++) {
      const a0 = i * 2.1;
      ctx.beginPath();
      ctx.arc(half, half, 0.92 * half, a0, a0 + 0.7);
      ctx.lineWidth = 4; ctx.strokeStyle = "rgba(215,228,245,0.5)"; ctx.stroke();
    }
  }
  return toTexture(canvas);
}

/** Soft radial glow sprite tinted by an [r,g,b] colour (for stars,
 *  derived from their effective temperature by the caller). */
/** Irregular multi-blob aggregate texture for nebulae / clusters /
 *  dust: seeded soft ellipses around a common centre so each landmark
 *  has its own (deterministic) morphology. Tinted by catalogue colour;
 *  alpha comes from blob coverage, fading to transparent at the edge. */
export function createNebulaTexture(seedText, rgb = [200, 210, 240]) {
  const s = 384;
  const canvas = makeCanvas(s, s);
  const ctx = canvas.getContext("2d");
  let h = 2166136261;
  for (let i = 0; i < String(seedText).length; i++) { h ^= String(seedText).charCodeAt(i); h = Math.imul(h, 16777619); }
  const rand = mulberry32(h >>> 0);
  const [r, g, b] = rgb;
  ctx.globalCompositeOperation = "lighter";
  for (let i = 0; i < 46; i++) {
    const ang = rand() * Math.PI * 2;
    const dist = Math.pow(rand(), 1.6) * s * 0.30;
    const x = s / 2 + Math.cos(ang) * dist;
    const y = s / 2 + Math.sin(ang) * dist * 0.78;
    const rad = s * (0.05 + rand() * 0.16);
    const a = 0.05 + rand() * 0.13;
    const grad = ctx.createRadialGradient(x, y, 0, x, y, rad);
    grad.addColorStop(0, `rgba(${r},${g},${b},${a})`);
    grad.addColorStop(1, `rgba(${r},${g},${b},0)`);
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(x, y, rad, 0, Math.PI * 2);
    ctx.fill();
  }
  // Bright core (stars concentrated / emission peak).
  const core = ctx.createRadialGradient(s / 2, s / 2, 0, s / 2, s / 2, s * 0.16);
  core.addColorStop(0, `rgba(${r},${g},${b},0.5)`);
  core.addColorStop(1, `rgba(${r},${g},${b},0)`);
  ctx.fillStyle = core;
  ctx.fillRect(0, 0, s, s);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/** Resolved-star texture for star clusters: thousands of individual
 *  points with a concentrated core (King-like profile), colour mix of
 *  warm giants and blue-white main sequence, a few bright stars.
 *  Clusters are stars, not gas — never use the nebula blob texture. */
export function createStarClusterTexture(seedText, rgb = [255, 230, 190]) {
  const s = 512;
  const canvas = makeCanvas(s, s);
  const ctx = canvas.getContext("2d");
  let h = 2166136261;
  for (let i = 0; i < String(seedText).length; i++) { h ^= String(seedText).charCodeAt(i); h = Math.imul(h, 16777619); }
  const rand = mulberry32((h ^ 0x5bd1) >>> 0);
  const [r, g, b] = rgb;
  // Unresolved glow background (integrated light of distant members).
  const bg = ctx.createRadialGradient(s / 2, s / 2, 0, s / 2, s / 2, s * 0.42);
  bg.addColorStop(0, `rgba(${r},${g},${b},0.20)`);
  bg.addColorStop(0.35, `rgba(${r},${g},${b},0.07)`);
  bg.addColorStop(1, `rgba(${r},${g},${b},0)`);
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, s, s);
  // Resolved members: radius sampled so density plummets outward —
  // mix a tight core component with a diffuse halo component.
  const star = (x, y, rad, cr, cg, cb, a) => {
    ctx.fillStyle = `rgba(${cr},${cg},${cb},${a})`;
    ctx.beginPath();
    ctx.arc(x, y, rad, 0, Math.PI * 2);
    ctx.fill();
  };
  for (let i = 0; i < 3200; i++) {
    const core = rand() < 0.72;
    const ang = rand() * Math.PI * 2;
    const dist = core
      ? Math.pow(rand(), 2.1) * s * 0.16
      : (s * 0.05 + Math.pow(rand(), 1.4) * s * 0.36);
    const x = s / 2 + Math.cos(ang) * dist;
    const y = s / 2 + Math.sin(ang) * dist * 0.94;
    const roll = rand();
    let cr, cg, cb;
    if (roll < 0.12) { cr = 255; cg = 214; cb = 150; }          // warm giants
    else if (roll < 0.30) { cr = 190; cg = 212; cb = 255; }     // blue-white MS
    else { cr = 235 + rand() * 20; cg = 230 + rand() * 20; cb = 215 + rand() * 30; }
    const bright = rand();
    if (bright > 0.985) { // rare bright star with a small halo
      star(x, y, 2.1, cr, cg, cb, 0.95);
      const halo = ctx.createRadialGradient(x, y, 0, x, y, 7);
      halo.addColorStop(0, `rgba(${cr},${cg},${cb},0.35)`);
      halo.addColorStop(1, `rgba(${cr},${cg},${cb},0)`);
      ctx.fillStyle = halo;
      ctx.beginPath(); ctx.arc(x, y, 7, 0, Math.PI * 2); ctx.fill();
    } else {
      star(x, y, bright > 0.9 ? 1.35 : 0.8, cr, cg, cb, 0.55 + rand() * 0.45);
    }
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export function createGlowTexture(rgb = [255, 240, 200]) {
  const s = 512;
  const canvas = makeCanvas(s, s);
  const ctx = canvas.getContext("2d");
  const [r, g, b] = rgb;
  const g2 = ctx.createRadialGradient(s / 2, s / 2, 0, s / 2, s / 2, s / 2);
  g2.addColorStop(0, `rgba(${r},${g},${b},1)`);
  g2.addColorStop(0.18, `rgba(${r},${g},${b},0.5)`);
  g2.addColorStop(0.45, `rgba(${r},${g},${b},0.14)`);
  g2.addColorStop(1, `rgba(${r},${g},${b},0)`);
  ctx.fillStyle = g2;
  ctx.fillRect(0, 0, s, s);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}
