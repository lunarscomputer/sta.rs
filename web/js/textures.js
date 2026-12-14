// Deterministic procedural surface textures.
//
// Every map is generated in equirectangular projection (the mapping of
// a sphere in Three.js) from seeded value-noise, so the app works with
// no network and results are reproducible. Colour palettes, band
// structures, cratering, lineae, polar caps, the Great Red Spot and
// Sputnik Planitia all follow the observed appearance of each body.
// A seamless horizontal wrap is guaranteed: the noise lattice is
// periodic in longitude (period = number of noise cells across).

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

/** Periodic value-noise field over [0,1)x[0,1), returned as Float32Array(w*h).
 *  Fast path: each octave is a small random lattice bilinearly upsampled
 *  (octave-outer loop over a flat typed array). The longitude lattice
 *  wraps (ix+1 mod cellsX), so the texture tiles seamlessly. */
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
function ramp(stops, t) {
  // stops: [[pos, [r,g,b]], ...] sorted; t clamped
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

function drawCraters(ctx, w, h, seedText, count, maxR, alpha = 0.5) {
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
    const v = y / h; // 0 = north pole
    for (let x = 0; x < w; x++) {
      const idx = y * w + x;
      const [r, g, b] = colourFn(field[idx], x / w, v, idx);
      const o = idx * 4;
      d[o] = r; d[o + 1] = g; d[o + 2] = b; d[o + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
}

const GAS_BANDS = {
  jupiter: [
    [0.0, [168, 138, 108]], [0.18, [196, 168, 132]], [0.30, [226, 208, 182]],
    [0.38, [172, 120, 84]], [0.46, [232, 214, 190]], [0.52, [198, 148, 104]],
    [0.58, [236, 220, 196]], [0.66, [176, 124, 88]], [0.76, [210, 184, 150]],
    [0.88, [182, 152, 120]], [1.0, [160, 134, 110]],
  ],
  saturn: [
    [0.0, [190, 168, 128]], [0.25, [216, 196, 156]], [0.45, [228, 210, 170]],
    [0.55, [214, 192, 150]], [0.75, [222, 202, 164]], [1.0, [192, 172, 134]],
  ],
  uranus: [
    [0.0, [140, 216, 218]], [0.5, [160, 226, 228]], [1.0, [134, 212, 216]],
  ],
  neptune: [
    [0.0, [44, 64, 168]], [0.3, [62, 96, 206]], [0.5, [52, 82, 196]],
    [0.7, [72, 112, 216]], [1.0, [40, 58, 158]],
  ],
};

export function createBodyTexture(id) {
  const big = id === "earth" || id === "jupiter" || id === "saturn";
  const w = big ? 2048 : 1024, h = big ? 1024 : 512;
  const canvas = makeCanvas(w, h);
  const ctx = canvas.getContext("2d");
  const field = noiseField(w, h, id, 8, 5);
  const field2 = noiseField(w, h, id + ":detail", 24, 3);

  switch (id) {
    case "sun": {
      fillFromField(ctx, w, h, field, (n, u, v) => {
        const g = clamp01(0.45 + (n - 0.5) * 1.1 + (field2[((v * h) | 0) * w + ((u * w) | 0)] - 0.5) * 0.5);
        return ramp([[0, [255, 110, 10]], [0.45, [255, 168, 32]], [0.75, [255, 205, 84]], [1, [255, 238, 170]]], g);
      });
      break;
    }
    case "earth": {
      fillFromField(ctx, w, h, field, (n, u, v, idx) => {
        const lat = Math.abs(v - 0.5) * 2;
        const detail = field2[idx];
        const m = n * 0.78 + detail * 0.22;
        if (lat > 0.86 + (detail - 0.5) * 0.06) return [240, 246, 252]; // ice caps
        if (m > 0.545) {
          // land: arid near equator, green mid-latitudes, tundra poleward
          const dry = clamp01(1 - lat * 1.6) * (detail > 0.45 ? 1 : 0.35);
          const g = m + (detail - 0.5) * 0.18;
          return ramp([[0.545, [82, 122, 58]], [0.62, [118, 150, 72]], [0.8, [176, 158, 102]], [1, [198, 186, 146]]],
            clamp01((g - 0.545) * 2.2 - dry * 0.35 + (1 - lat) * 0.15));
        }
        const depth = clamp01((0.545 - m) * 2.4);
        return ramp([[0, [8, 32, 86]], [0.55, [16, 62, 128]], [1, [38, 106, 168]]], 1 - depth * 0.85);
      });
      break;
    }
    case "venus": {
      fillFromField(ctx, w, h, field, (n, u, v, idx) => {
        const swirl = Math.sin(u * Math.PI * 8 + n * 7 + v * 3) * 0.5 + 0.5;
        const t = clamp01(n * 0.55 + swirl * 0.28 + (field2[idx] - 0.5) * 0.3);
        return ramp([[0, [168, 116, 52]], [0.45, [214, 166, 88]], [0.75, [236, 196, 124]], [1, [246, 214, 154]]], t);
      });
      break;
    }
    case "mars": {
      fillFromField(ctx, w, h, field, (n, u, v, idx) => {
        const lat = Math.abs(v - 0.5) * 2;
        if (lat > 0.9 + (field2[idx] - 0.5) * 0.05) return [244, 240, 236];
        const t = clamp01(n * 0.8 + (field2[idx] - 0.5) * 0.35);
        return ramp([[0, [96, 48, 30]], [0.4, [150, 76, 44]], [0.7, [184, 104, 60]], [1, [212, 140, 92]]], t);
      });
      drawCraters(ctx, w, h, id, 260, 9, 0.35);
      break;
    }
    case "mercury": case "moon": {
      const dark = id === "moon"
        ? [[0, [120, 120, 124]], [0.25, [142, 142, 146]], [0.55, [168, 168, 170]], [1, [192, 192, 194]]]
        : [[0, [92, 88, 84]], [0.4, [122, 116, 110]], [0.75, [150, 142, 134]], [1, [176, 168, 158]]];
      fillFromField(ctx, w, h, field, (n) => ramp(dark, clamp01(n * 1.15 - 0.05)));
      if (id === "moon") {
        // dark maria blotches
        ctx.save(); ctx.globalAlpha = 0.55; ctx.fillStyle = "#6e6e72";
        const rand = mulberry32(hashSeed("moon-maria"));
        for (let i = 0; i < 14; i++) {
          ctx.beginPath();
          ctx.ellipse(rand() * w * 0.7 + w * 0.1, h * 0.3 + rand() * h * 0.35, 30 + rand() * 90, 20 + rand() * 55, rand() * 3, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      }
      drawCraters(ctx, w, h, id, id === "moon" ? 700 : 900, 8, 0.55);
      break;
    }
    case "jupiter": case "saturn": case "uranus": case "neptune": {
      const stops = GAS_BANDS[id];
      const turbo = id === "jupiter" ? 0.035 : id === "neptune" ? 0.02 : 0.012;
      fillFromField(ctx, w, h, field, (n, u, v, idx) => {
        const lat = clamp01(v + (n - 0.5) * 2 * turbo + Math.sin(u * 22 + v * 40) * turbo * 0.4);
        const bandEdge = Math.abs(((lat * 9) % 1) - 0.5) * 2;
        const shade = 0.9 + bandEdge * 0.1 + (field2[idx] - 0.5) * 0.14;
        const c = ramp(stops, lat);
        return [c[0] * shade, c[1] * shade, c[2] * shade];
      });
      if (id === "jupiter") {
        // Great Red Spot (~22°S) + white ovals
        const grd = ctx.createRadialGradient(w * 0.71, h * 0.64, 4, w * 0.71, h * 0.64, w * 0.055);
        grd.addColorStop(0, "rgba(214,120,82,0.95)");
        grd.addColorStop(0.55, "rgba(198,96,64,0.9)");
        grd.addColorStop(1, "rgba(198,96,64,0)");
        ctx.fillStyle = grd;
        ctx.save(); ctx.translate(w * 0.71, h * 0.64); ctx.scale(1, 0.52); ctx.translate(-w * 0.71, -h * 0.64);
        ctx.fillRect(w * 0.6, h * 0.53, w * 0.22, h * 0.22);
        ctx.restore();
      }
      if (id === "neptune") {
        // Great Dark Spot + bright cirrus streaks
        ctx.save(); ctx.fillStyle = "rgba(24,38,110,0.65)";
        ctx.beginPath(); ctx.ellipse(w * 0.42, h * 0.42, w * 0.045, h * 0.05, 0, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = "rgba(255,255,255,0.55)"; ctx.lineWidth = 3;
        for (let i = 0; i < 7; i++) {
          ctx.beginPath();
          ctx.moveTo(w * (0.3 + i * 0.07), h * (0.36 + (i % 3) * 0.06));
          ctx.lineTo(w * (0.36 + i * 0.07), h * (0.38 + (i % 3) * 0.06));
          ctx.stroke();
        }
        ctx.restore();
      }
      break;
    }
    case "io": {
      fillFromField(ctx, w, h, field, (n, u, v, idx) => {
        const t = clamp01(n * 0.75 + (field2[idx] - 0.5) * 0.5);
        return ramp([[0, [150, 92, 24]], [0.3, [214, 160, 48]], [0.6, [242, 208, 92]], [0.85, [248, 232, 166]], [1, [252, 246, 210]]], t);
      });
      ctx.save(); ctx.fillStyle = "rgba(70,40,16,0.8)";
      const rand = mulberry32(hashSeed("io-volcanoes"));
      for (let i = 0; i < 60; i++) { ctx.beginPath(); ctx.arc(rand() * w, rand() * h, 1 + rand() * 3, 0, 7); ctx.fill(); }
      ctx.restore();
      break;
    }
    case "europa": {
      fillFromField(ctx, w, h, field, (n) =>
        ramp([[0, [196, 178, 156]], [0.5, [224, 212, 196]], [1, [240, 234, 222]]], clamp01(n * 1.2 - 0.08)));
      // reddish lineae (cracks) — long thin polylines
      ctx.save();
      const rand = mulberry32(hashSeed("europa-lineae"));
      for (let i = 0; i < 90; i++) {
        ctx.strokeStyle = `rgba(158,84,58,${0.25 + rand() * 0.5})`;
        ctx.lineWidth = 0.6 + rand() * 2.4;
        let x = rand() * w, y = rand() * h;
        ctx.beginPath(); ctx.moveTo(x, y);
        const segs = 3 + (rand() * 5) | 0;
        for (let s = 0; s < segs; s++) { x += (rand() - 0.5) * w * 0.3; y += (rand() - 0.5) * h * 0.25; ctx.lineTo(x, y); }
        ctx.stroke();
      }
      ctx.restore();
      break;
    }
    case "ganymede": case "callisto": {
      fillFromField(ctx, w, h, field, (n, u, v, idx) => {
        const base = ramp(id === "ganymede"
          ? [[0, [104, 98, 88]], [0.5, [140, 132, 118]], [1, [176, 168, 152]]]
          : [[0, [72, 66, 60]], [0.5, [104, 98, 90]], [1, [138, 132, 122]]], clamp01(n * 1.15 - 0.05));
        const sp = field2[idx] > 0.9 ? 70 : 0; // bright crater speckles
        return [base[0] + sp, base[1] + sp, base[2] + sp];
      });
      drawCraters(ctx, w, h, id, id === "callisto" ? 800 : 350, 7, 0.5);
      break;
    }
    case "titan": {
      fillFromField(ctx, w, h, field, (n, u, v) => {
        const lat = Math.abs(v - 0.5) * 2;
        const duneBand = 1 - 0.15 * Math.max(0, 1 - lat / 0.55);
        const c = ramp([[0, [168, 104, 32]], [0.5, [216, 146, 52]], [1, [236, 170, 80]]], clamp01(n * 0.9 + 0.08));
        return [c[0] * duneBand, c[1] * duneBand * 0.94, c[2] * duneBand];
      });
      // polar hydrocarbon lakes (north, exaggerated slightly for visibility)
      ctx.save(); ctx.fillStyle = "rgba(40,26,14,0.85)";
      const rand = mulberry32(hashSeed("titan-lakes"));
      for (let i = 0; i < 9; i++) {
        ctx.beginPath();
        ctx.ellipse(w * (0.25 + rand() * 0.5), h * (0.04 + rand() * 0.05), 8 + rand() * 26, 4 + rand() * 8, 0, 0, 7);
        ctx.fill();
      }
      ctx.restore();
      break;
    }
    case "enceladus": {
      fillFromField(ctx, w, h, field, (n) =>
        ramp([[0, [204, 218, 232]], [0.6, [228, 238, 248]], [1, [246, 250, 254]]], clamp01(n * 1.1 - 0.03)));
      // tiger-stripe fractures near the south pole (v≈1 in canvas = south)
      ctx.save(); ctx.strokeStyle = "rgba(120,190,232,0.8)"; ctx.lineWidth = 2.5;
      for (let i = 0; i < 4; i++) {
        ctx.beginPath();
        ctx.moveTo(w * (0.28 + i * 0.15), h * 0.93);
        ctx.quadraticCurveTo(w * (0.34 + i * 0.15), h * 0.985, w * (0.42 + i * 0.15), h * 0.99);
        ctx.stroke();
      }
      ctx.restore();
      break;
    }
    case "ceres": {
      fillFromField(ctx, w, h, field, (n, u, v, idx) => {
        const c = ramp([[0, [96, 92, 86]], [0.55, [128, 122, 114]], [1, [158, 150, 140]]], clamp01(n * 1.15 - 0.05 + (field2[idx] - 0.5) * 0.15));
        return c;
      });
      // Occator bright facula
      const grd = ctx.createRadialGradient(w * 0.62, h * 0.42, 1, w * 0.62, h * 0.42, 26);
      grd.addColorStop(0, "rgba(250,250,244,0.95)"); grd.addColorStop(1, "rgba(250,250,244,0)");
      ctx.fillStyle = grd; ctx.fillRect(w * 0.55, h * 0.33, w * 0.14, h * 0.18);
      drawCraters(ctx, w, h, id, 500, 7, 0.45);
      break;
    }
    case "pluto": {
      fillFromField(ctx, w, h, field, (n, u, v, idx) =>
        ramp([[0, [108, 78, 58]], [0.4, [150, 116, 88]], [0.7, [184, 152, 118]], [1, [214, 188, 152]]],
          clamp01(n * 0.85 + (field2[idx] - 0.5) * 0.3)));
      // Sputnik Planitia — pale nitrogen-ice "heart" (stylised, at observed hemisphere)
      ctx.save(); ctx.translate(w * 0.63, h * 0.44); ctx.fillStyle = "rgba(246,238,222,0.92)";
      ctx.beginPath();
      ctx.arc(-w * 0.022, -h * 0.03, w * 0.028, 0, Math.PI * 2);
      ctx.arc(w * 0.024, -h * 0.035, w * 0.033, 0, Math.PI * 2);
      ctx.moveTo(-w * 0.05, -h * 0.005);
      ctx.quadraticCurveTo(0, h * 0.16, w * 0.057, -h * 0.01);
      ctx.quadraticCurveTo(0, h * 0.03, -w * 0.05, -h * 0.005);
      ctx.fill(); ctx.restore();
      break;
    }
    case "triton": {
      fillFromField(ctx, w, h, field, (n, u, v) => {
        const south = v > 0.62 ? 1 : 0.86; // N₂ frost cap (south)
        const c = ramp([[0, [176, 150, 132]], [0.55, [208, 188, 168]], [1, [236, 224, 208]]], clamp01(n * 1.05));
        return [c[0] * south, c[1] * south, c[2] * (0.94 + 0.06 * south)];
      });
      break;
    }
    default: { // generic rocky / icy dwarf planets (Eris, Haumea, Makemake …)
      fillFromField(ctx, w, h, field, (n, u, v, idx) => {
        const t = clamp01(n * 0.9 + (field2[idx] - 0.5) * 0.4);
        return ramp([[0, [104, 96, 92]], [0.5, [142, 134, 128]], [0.85, [178, 170, 162]], [1, [205, 198, 190]]], t);
      });
      drawCraters(ctx, w, h, id, 300, 7, 0.4);
    }
  }
  return toTexture(canvas);
}

export function createRockTexture(seedText) {
  const w = 512, h = 256;
  const canvas = makeCanvas(w, h);
  const ctx = canvas.getContext("2d");
  const field = noiseField(w, h, seedText, 10, 4);
  fillFromField(ctx, w, h, field, (n) =>
    ramp([[0, [96, 88, 82]], [0.55, [138, 130, 122]], [1, [182, 174, 166]]], clamp01(n * 1.2 - 0.05)));
  drawCraters(ctx, w, h, seedText, 160, 5, 0.45);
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
 *  the outer radius at 0.5, so bands are drawn as concentric annuli. */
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
    // B ring: bright, fine structure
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
    // Faint outer dusty sheet
    band(fr(136775), fr(140000), "rgba(200,190,170,0.10)");
  } else if (kind === "jupiter") {
    for (let r = 0.71; r < 1.0; r += 0.012) {
      band(r, r + 0.011, `rgba(206,186,160,${0.05 + rand() * 0.13})`);
    }
    band(0.78, 0.84, `rgba(220,202,176,${0.28})`); // main ring sheet
  } else if (kind === "uranus") {
    // Narrow, dark rings with a few bright ringlets (geometry spans 1.55–1.95 R♅)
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

/** Soft radial glow sprite (sun corona / atmosphere bleed). */
export function createGlowTexture(inner = "rgba(255,240,200,1)") {
  const s = 512;
  const canvas = makeCanvas(s, s);
  const ctx = canvas.getContext("2d");
  const g = ctx.createRadialGradient(s / 2, s / 2, 0, s / 2, s / 2, s / 2);
  g.addColorStop(0, inner);
  g.addColorStop(0.18, "rgba(255,214,130,0.55)");
  g.addColorStop(0.45, "rgba(255,170,70,0.16)");
  g.addColorStop(1, "rgba(255,140,40,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, s, s);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}
