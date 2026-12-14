// sta.rs — true-scale (1:1) Solar System renderer.
// Scene unit = 1 AU. Planet radii (km / AU_KM) and heliocentric
// distances share the identical scale by default (×1). Enlargements
// are opt-in presets and are labelled non-physical in the UI.

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { BODIES, BODY_BY_ID, AU_KM, WASM_ORDER } from "./data.js";
import {
  createBodyTexture, createCloudTexture, createRingTexture, createGlowTexture,
} from "./textures.js";
import {
  loadRustEphemeris, rustEphemerisAvailable, computeEphemerisRust,
  computeBodyState, orbitPoints, julianDateFromUnix, unixFromJulianDate, J2000,
} from "./ephemeris.js";

const DEG = Math.PI / 180;
const $ = (id) => document.getElementById(id);
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

/* ---------------- state ---------------- */
const state = {
  jd: julianDateFromUnix(Date.now()),
  playing: true,
  direction: 1,
  speedIndex: 3, // 86400 = 1 day/sec
  radiusExagg: 1,
  distMode: "linear", // target mode; distBlend animates linear->power
  distBlend: 0, // 0 = linear distances, 1 = power-compressed (Cinematic)
  selectedId: "sun",
  follow: true,
  showOrbits: true,
  showLabels: true,
  showBelt: true,
  showKuiper: true,
  physicalFalloff: false,
  rustReady: false,
};
const SPEED_LEVELS = [
  { factor: 1, label: "Real time ×1" },
  { factor: 60, label: "1 min / sec" },
  { factor: 3600, label: "1 hr / sec" },
  { factor: 86400, label: "1 day / sec" },
  { factor: 604800, label: "7 days / sec" },
  { factor: 2592000, label: "30 days / sec" },
  { factor: 15552000, label: "180 days / sec" },
];

/* ---------------- formatting helpers ---------------- */
function fmtInt(n) { return Math.round(n).toLocaleString("en-US"); }
function fmtSig(n, sig = 5) {
  if (n === 0) return "0";
  return Number(n.toPrecision(sig)).toLocaleString("en-US", { maximumFractionDigits: 10 });
}
const SUPER = { "-": "⁻", "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹" };
function fmtSci(v) {
  if (!v || !isFinite(v)) return "—";
  const exp = Math.floor(Math.log10(Math.abs(v)));
  const mant = v / Math.pow(10, exp);
  const sup = String(exp).split("").map((c) => SUPER[c]).join("");
  return `${mant.toFixed(3)}×10${sup}`;
}
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function formatDateUTC(jd) {
  const d = new Date(unixFromJulianDate(jd));
  const p = (n, l = 2) => String(n).padStart(l, "0");
  return `${d.getUTCFullYear()} ${MONTHS[d.getUTCMonth()]} ${p(d.getUTCDate())} · ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())} UTC`;
}
function jdToInputValue(jd) {
  const d = new Date(unixFromJulianDate(jd));
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())}T${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`;
}
function fmtDistKm(km) {
  if (km >= 1e8) return `${fmtInt(km)} km`;
  if (km >= 1000) return `${fmtSig(km, 5)} km`;
  return `${fmtSig(km, 4)} km`;
}

/* ---------------- three.js scene ---------------- */
const container = $("scene-container");
const renderer = new THREE.WebGLRenderer({ antialias: true, logarithmicDepthBuffer: true, powerPreference: "high-performance" });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.08;
renderer.outputColorSpace = THREE.SRGBColorSpace;
container.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x010207);
const camera = new THREE.PerspectiveCamera(46, window.innerWidth / window.innerHeight, 0.001, 20000);
camera.position.set(-16, 25, 60);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.rotateSpeed = 0.55;
// Zoom is the primary movement method and is deliberately UNLIMITED
// (no min/max distance): it must traverse from interplanetary range
// down to a planet's surface and beyond. Wheel zoom uses the custom
// inertial handler below (OrbitControls' per-event dolly ignores delta
// size and its zoom-to-cursor teleports the target on zoom-out).
// OrbitControls zoom still applies to touch pinch only.
controls.zoomSpeed = 1.2;
controls.zoomToCursor = false;
controls.minDistance = 0;
controls.maxDistance = Infinity;
controls.target.set(0, 0, 0);

const sunLight = new THREE.PointLight(0xfff1d6, 2.7, 0, 0);
scene.add(sunLight);
const ambient = new THREE.AmbientLight(0x8899bb, 0.16);
scene.add(ambient);

/* Stars: bright-star sphere + concentrated Milky Way band. */
function makeStars() {
  let seed = 1234567;
  const rand = () => { seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0; return seed / 4294967296; };
  const starGroup = new THREE.Group();
  const SPECTRAL = [[0.62, 0.74, 1.0], [0.82, 0.89, 1.0], [1, 1, 1], [1, 0.96, 0.88], [1, 0.88, 0.68], [1, 0.74, 0.5], [1, 0.62, 0.42]];
  const weights = [0.06, 0.18, 0.34, 0.22, 0.12, 0.06, 0.02];
  const pickColour = () => {
    let r = rand(), acc = 0;
    for (let i = 0; i < SPECTRAL.length; i++) { acc += weights[i]; if (r <= acc) return SPECTRAL[i]; }
    return SPECTRAL[2];
  };
  const addPoints = (count, genPos, size, opacity) => {
    const pos = new Float32Array(count * 3), col = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const p = genPos(i), c = pickColour(); const b = 0.35 + Math.pow(rand(), 2.4) * 0.65;
      pos.set(p, i * 3); col.set([c[0] * b, c[1] * b, c[2] * b], i * 3);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
    const mat = new THREE.PointsMaterial({ size, sizeAttenuation: false, vertexColors: true, transparent: true, opacity, depthWrite: false });
    const pts = new THREE.Points(geo, mat);
    pts.frustumCulled = false;
    starGroup.add(pts);
  };
  // Isotropic sphere r = 3000 (group follows camera)
  addPoints(9000, () => {
    let x, y, z, l;
    do { x = rand() * 2 - 1; y = rand() * 2 - 1; z = rand() * 2 - 1; l = x * x + y * y + z * z; } while (l > 1 || l < 0.01);
    l = 3000 / Math.sqrt(l);
    return [x * l, y * l, z * l];
  }, 1.5, 0.95);
  // Milky Way: concentrated near a tilted galactic plane
  const normal = new THREE.Vector3(0.38, 1, -0.22).normalize();
  const u = new THREE.Vector3().crossVectors(normal, new THREE.Vector3(1, 0, 0)).normalize();
  const v = new THREE.Vector3().crossVectors(normal, u);
  addPoints(6000, () => {
    const a = rand() * Math.PI * 2;
    const lat = (rand() + rand() + rand() - 1.5) * 0.14; // gaussian-ish latitude
    const dir = new THREE.Vector3()
      .addScaledVector(u, Math.cos(a) * Math.cos(lat))
      .addScaledVector(v, Math.sin(a) * Math.cos(lat))
      .addScaledVector(normal, Math.sin(lat)).normalize();
    return [dir.x * 2900, dir.y * 2900, dir.z * 2900];
  }, 1.15, 0.5);
  scene.add(starGroup);
  return starGroup;
}
const starGroup = makeStars();

/* ---------------- body nodes ---------------- */
const nodes = new Map(); // id -> node
const pickMeshes = [];
const labelLayer = $("labels");

const atmosphereVert = `
  varying vec3 vNormal;
  void main() {
    vNormal = normalize(normalMatrix * normal);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }`;
const atmosphereFrag = `
  uniform vec3 uColor;
  uniform float uIntensity;
  uniform float uPower;
  varying vec3 vNormal;
  void main() {
    float intensity = pow(max(0.0, 0.66 - dot(vNormal, vec3(0.0, 0.0, 1.0))), uPower);
    gl_FragColor = vec4(uColor, 1.0) * intensity * uIntensity;
  }`;

function globeGeo(body) {
  const major = ["sun", "jupiter", "saturn", "earth", "neptune", "uranus", "venus", "mars"].includes(body.id);
  return new THREE.SphereGeometry(1, major ? 64 : 40, major ? 48 : 28);
}

function buildBodyNode(body) {
  const group = new THREE.Group();
  const tiltGroup = new THREE.Group();
  tiltGroup.rotation.z = (body.axialTiltDeg || 0) * DEG;
  const spinGroup = new THREE.Group();
  group.add(tiltGroup); tiltGroup.add(spinGroup);

  let material;
  if (body.id === "sun") {
    material = new THREE.MeshBasicMaterial({ map: createBodyTexture("sun"), toneMapped: false, side: THREE.DoubleSide });
  } else {
    let map = null;
    try { map = createBodyTexture(body.id); } catch (e) { console.warn("texture failed", body.id, e); }
    const rocky = ["mercury", "moon", "mars", "earth", "ceres", "pluto", "phobos", "deimos"].includes(body.id);
    material = new THREE.MeshStandardMaterial({
      map: map || undefined,
      color: map ? 0xffffff : new THREE.Color(body.color),
      bumpMap: (map && rocky) ? map : undefined,
      bumpScale: rocky ? 0.035 : 0,
      roughness: body.id === "earth" ? 0.72 : rocky ? 0.95 : 0.82,
      metalness: 0.02,
      side: THREE.DoubleSide, // zoom is unlimited now: show the far side from inside, not a void
    });
    // Real NASA-derived surface maps for Earth/Moon (vendored in
    // web/textures/, from the three.js example set). The procedural
    // map above shows until the photo texture loads, then swaps in.
    const realTexURL = body.id === "earth" ? "./textures/earth_atmos_2048.jpg"
      : body.id === "moon" ? "./textures/moon_1024.jpg" : null;
    if (realTexURL) {
      new THREE.TextureLoader().load(realTexURL, (tex) => {
        tex.colorSpace = THREE.SRGBColorSpace;
        tex.anisotropy = 8;
        material.map = tex;
        if (body.id === "moon") material.bumpMap = tex; // crater luminance relief
        else material.bumpMap = null; // (colour map is not a heightfield)
        material.needsUpdate = true;
      }, undefined, (err) => console.warn("[sta.rs] photo texture failed, keeping procedural:", body.id, err));
    }
  }
  const mesh = new THREE.Mesh(globeGeo(body), material);
  mesh.userData.bodyId = body.id;
  spinGroup.add(mesh);
  pickMeshes.push(mesh);

  let cloudMesh = null;
  if (body.clouds) {
    cloudMesh = new THREE.Mesh(
      new THREE.SphereGeometry(1.018, 48, 32),
      new THREE.MeshStandardMaterial({ map: createCloudTexture(), transparent: true, depthWrite: false, opacity: 0.55, roughness: 1, side: THREE.DoubleSide })
    );
    cloudMesh.userData.bodyId = body.id;
    spinGroup.add(cloudMesh);
  }

  if (body.atmosphere) {
    const atm = body.atmosphere;
    const shell = new THREE.Mesh(
      new THREE.SphereGeometry(atm.shell || 1.08, 48, 32),
      new THREE.ShaderMaterial({
        vertexShader: atmosphereVert, fragmentShader: atmosphereFrag,
        uniforms: {
          uColor: { value: new THREE.Color(atm.color) },
          uIntensity: { value: atm.intensity ?? 0.5 },
          uPower: { value: atm.power ?? 3.0 },
        },
        blending: THREE.AdditiveBlending, side: THREE.BackSide,
        transparent: true, depthWrite: false,
      })
    );
    group.add(shell);
  }

  let ringMesh = null;
  if (body.rings) {
    const r = body.rings;
    ringMesh = new THREE.Mesh(
      new THREE.RingGeometry(r.inner, r.outer, 160, 1),
      new THREE.MeshBasicMaterial({
        map: createRingTexture(r.kind), transparent: true, side: THREE.DoubleSide,
        depthWrite: false, opacity: r.opacity ?? 1, color: 0xd8d8d8,
      })
    );
    ringMesh.rotation.x = -Math.PI / 2;
    ringMesh.userData.bodyId = body.id;
    tiltGroup.add(ringMesh);
    pickMeshes.push(ringMesh);
  }

  // Label
  const labelEl = document.createElement("div");
  labelEl.className = "body-label";
  labelEl.innerHTML = `<span class="dot" style="background:${body.color}"></span>${body.name}`;
  labelEl.addEventListener("click", (ev) => { ev.stopPropagation(); selectBody(body.id, { fly: true, follow: true }); });
  labelLayer.appendChild(labelEl);

  scene.add(group);
  const node = {
    body, group, tiltGroup, spinGroup, mesh, cloudMesh,
    realPos: new THREE.Vector3(), realVel: new THREE.Vector3(),
    displayPos: new THREE.Vector3(), lastDisplayPos: new THREE.Vector3(),
    initialized: false, labelEl, orbitLine: null, moonOrbitLine: null,
    parentOffset: new THREE.Vector3(), jsState: null,
  };
  nodes.set(body.id, node);
  return node;
}

/* Sun corona sprites (world-space, rescaled with Sun blend) */
const coronaTex = createGlowTexture();
function makeSprite(scaleMul, opacity) {
  const m = new THREE.SpriteMaterial({ map: coronaTex, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false });
  const s = new THREE.Sprite(m);
  s.scale.setScalar(scaleMul);
  scene.add(s);
  return s;
}
const coronaOuter = makeSprite(1, 0.85);
const coronaInner = makeSprite(1, 0.95);

/* Selection reticle: screen-facing sprite with a thin circle + ticks,
   so its line weight stays constant at every zoom (a world-space ring
   looked like a thick gold band when close to a planet). */
function makeReticleTexture() {
  const s = 512, c = document.createElement("canvas");
  c.width = s; c.height = s;
  const ctx = c.getContext("2d");
  ctx.strokeStyle = "rgba(17,68,255,0.95)"; // #1144ff — the single accent, for selection only
  ctx.lineWidth = 7;
  ctx.beginPath(); ctx.arc(s / 2, s / 2, 185, 0, Math.PI * 2); ctx.stroke();
  ctx.lineWidth = 9;
  for (let i = 0; i < 4; i++) {
    const a = (i * Math.PI) / 2 + Math.PI / 4;
    ctx.beginPath();
    ctx.moveTo(s / 2 + Math.cos(a) * 205, s / 2 + Math.sin(a) * 205);
    ctx.lineTo(s / 2 + Math.cos(a) * 240, s / 2 + Math.sin(a) * 240);
    ctx.stroke();
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}
const reticle = new THREE.Sprite(new THREE.SpriteMaterial({
  map: makeReticleTexture(), transparent: true, depthTest: false, toneMapped: false,
}));
reticle.renderOrder = 50;
scene.add(reticle);

/* ---------------- orbit lines ---------------- */
const orbitGroup = new THREE.Group();
scene.add(orbitGroup);

function eclToThree(x, y, z) { return [x, z, -y]; }

function displayTransformVec(v3, out) {
  const blend = state.distBlend;
  if (blend <= 0.001) { out.copy(v3); return out; }
  const len = v3.length();
  if (len < 1e-12) { out.set(0, 0, 0); return out; }
  // Exponent interpolates 1 (linear) -> 0.55 (power); 1 AU stays fixed.
  const nl = Math.pow(len, 1 - 0.45 * blend);
  out.copy(v3).multiplyScalar(nl / len);
  return out;
}
const _tmpV = new THREE.Vector3();
function refreshOrbitLines() {
  // heliocentric ellipses
  for (const node of nodes.values()) {
    const { body } = node;
    if (node.orbitLine) { orbitGroup.remove(node.orbitLine); node.orbitLine.geometry.dispose(); node.orbitLine = null; }
    if (!body.elements || body.parentId !== "sun") continue;
    const pts = orbitPoints(body, state.jd, 288);
    if (!pts) continue;
    // Raw (true-AU) points are kept so preset transitions can re-project
    // the lines every frame while distBlend animates, with no Kepler work.
    const raw = new Float32Array(pts.length * 3);
    pts.forEach((p, i) => {
      const [x, y, z] = eclToThree(p[0], p[1], p[2]);
      raw.set([x, y, z], i * 3);
    });
    node.orbitRaw = raw;
    const arr = new Float32Array(raw.length);
    for (let i = 0; i < pts.length; i++) {
      _tmpV.set(raw[i * 3], raw[i * 3 + 1], raw[i * 3 + 2]);
      const d = displayTransformVec(_tmpV, new THREE.Vector3());
      arr.set([d.x, d.y, d.z], i * 3);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(arr, 3));
    const line = new THREE.LineLoop(geo, new THREE.LineBasicMaterial({
      color: new THREE.Color(body.color), transparent: true,
      opacity: body.type === "Dwarf planet" ? 0.32 : 0.5, depthWrite: false,
    }));
    line.frustumCulled = false;
    orbitGroup.add(line);
    node.orbitLine = line;
  }
  orbitGroup.visible = state.showOrbits;
}

const _orbitV = new THREE.Vector3();
function updateOrbitLineTransforms() {
  for (const node of nodes.values()) {
    if (!node.orbitLine || !node.orbitRaw) continue;
    const attr = node.orbitLine.geometry.getAttribute("position");
    const raw = node.orbitRaw;
    for (let i = 0; i < attr.count; i++) {
      _orbitV.set(raw[i * 3], raw[i * 3 + 1], raw[i * 3 + 2]);
      displayTransformVec(_orbitV, _orbitV);
      attr.setXYZ(i, _orbitV.x, _orbitV.y, _orbitV.z);
    }
    attr.needsUpdate = true;
  }
}

/* Moon orbit circles (unit circle, scaled/positioned per frame) */
function buildMoonOrbitLines() {
  for (const node of nodes.values()) {
    const { body } = node;
    if (!body.moonOrbit) continue;
    const pts = [];
    for (let i = 0; i < 128; i++) { const a = (i / 128) * Math.PI * 2; pts.push(Math.cos(a), 0, Math.sin(a)); }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    const line = new THREE.LineLoop(geo, new THREE.LineBasicMaterial({
      color: new THREE.Color(body.color), transparent: true, opacity: 0.4, depthWrite: false,
    }));
    line.rotation.x = body.moonOrbit.inclinationDeg * DEG;
    line.frustumCulled = false;
    scene.add(line);
    node.moonOrbitLine = line;
  }
}

/* ---------------- asteroid + Kuiper belts ---------------- */
function seededRand(seedText) {
  let a = 2166136261;
  for (let i = 0; i < seedText.length; i++) { a ^= seedText.charCodeAt(i); a = Math.imul(a, 16777619); }
  return () => { a = (Math.imul(a, 1664525) + 1013904223) >>> 0; return a / 4294967296; };
}
const K_GAUSS_EPH = 0.01720209895;
function smallBodyPos(el, jd, out) {
  // Minimal Kepler propagation for belt particles (elements epoch J2000 mean longitude in el.L0)
  const { a, e, i, varpi, omega, L0 } = el;
  const n = K_GAUSS_EPH / Math.pow(a, 1.5);
  const L = L0 + n * (jd - J2000);
  const M = L - varpi;
  let E = M;
  for (let k = 0; k < 6; k++) E = E - (E - e * Math.sin(E) - M) / (1 - e * Math.cos(E));
  const xp = a * (Math.cos(E) - e), yp = a * Math.sqrt(1 - e * e) * Math.sin(E);
  const argP = varpi - omega;
  const x1 = Math.cos(argP) * xp - Math.sin(argP) * yp;
  const y1 = Math.sin(argP) * xp + Math.cos(argP) * yp;
  const y2 = Math.cos(i) * y1, z2 = Math.sin(i) * y1;
  const x = Math.cos(omega) * x1 - Math.sin(omega) * y2;
  const y = Math.sin(omega) * x1 + Math.cos(omega) * y2;
  out.set(x, z2, -y); // ecliptic -> three
  return out;
}
const BELT_GAPS = [[2.47, 2.53], [2.80, 2.84], [2.93, 2.97], [3.24, 3.30]]; // Kirkwood gaps (3:1, 5:2, 7:3, 2:1)
function makeBeltParticles(count, generator, seedText) {
  const rand = seededRand(seedText);
  const els = [];
  while (els.length < count) {
    const el = generator(rand);
    if (el && !BELT_GAPS.some(([lo, hi]) => el.a > lo && el.a < hi)) els.push(el);
  }
  return els;
}
let asteroidMesh, asteroidPoints, kuiperPoints, beltEls, kuiperEls;
const _dummy = new THREE.Object3D();
const _sv = new THREE.Vector3();
function buildBelts() {
  const rand = seededRand("belt-meta");
  beltEls = makeBeltParticles(4200, (r) => {
    const a = 2.2 + Math.pow(r(), 1.15) * 1.05;
    const e = Math.min(0.32, Math.abs(r() + r() - 1) * 0.32);
    const inc = Math.abs(r() + r() + r() - 1.5) * 9 * DEG;
    return { a, e, i: inc, varpi: r() * Math.PI * 2, omega: r() * Math.PI * 2, L0: r() * Math.PI * 2, sizeKm: 8 + Math.pow(r(), 3) * 220, spin: r() * 9, phase: r() * 9 };
  }, "main-belt");
  asteroidMesh = new THREE.InstancedMesh(
    new THREE.IcosahedronGeometry(1, 0),
    new THREE.MeshStandardMaterial({ color: 0x9a8d7c, roughness: 1, metalness: 0.05 }),
    beltEls.length
  );
  asteroidMesh.frustumCulled = false;
  scene.add(asteroidMesh);

  const mkPoints = (els, colourHex, size, opacity) => {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(els.length * 3), 3));
    const pts = new THREE.Points(geo, new THREE.PointsMaterial({
      color: colourHex, size, sizeAttenuation: false, transparent: true, opacity, depthWrite: false,
    }));
    pts.frustumCulled = false;
    scene.add(pts);
    return pts;
  };
  asteroidPoints = mkPoints(beltEls, 0xc0b096, 1.6, 0.6);
  void rand;

  kuiperEls = makeBeltParticles(2600, (r) => {
    const a = 30 + Math.pow(r(), 1.4) * 26;
    const e = Math.min(0.38, r() * 0.38);
    const inc = Math.abs(r() + r() - 1) * 18 * DEG;
    return { a, e, i: inc, varpi: r() * Math.PI * 2, omega: r() * Math.PI * 2, L0: r() * Math.PI * 2, sizeKm: 30 + r() * 200, spin: r() * 9, phase: r() * 9 };
  }, "kuiper");
  kuiperPoints = mkPoints(kuiperEls, 0x9db8d8, 1.4, 0.45);
}
function updateBeltParticles(jd) {
  if (!beltEls) return;
  const showB = state.showBelt, showK = state.showKuiper;
  asteroidMesh.visible = showB; asteroidPoints.visible = showB; kuiperPoints.visible = showK;
  if (showB) {
    const posAttr = asteroidPoints.geometry.getAttribute("position");
    beltEls.forEach((el, idx) => {
      smallBodyPos(el, jd, _sv);
      const rp = displayTransformVec(_sv, _tmpV);
      posAttr.setXYZ(idx, rp.x, rp.y, rp.z);
      _dummy.position.copy(rp);
      // Belt rocks are km-scale; at 1:1 they are unresolvable, so they are
      // rendered as markers with a floor size (noted in the guide).
      const sz = clamp((el.sizeKm / AU_KM) * state.radiusExagg, 0.00022, 0.01);
      _dummy.scale.setScalar(sz);
      _dummy.rotation.set(el.phase, el.spin + jd * 0.01, 0);
      _dummy.updateMatrix();
      asteroidMesh.setMatrixAt(idx, _dummy.matrix);
    });
    posAttr.needsUpdate = true;
    asteroidMesh.instanceMatrix.needsUpdate = true;
  }
  if (showK) {
    const posAttr = kuiperPoints.geometry.getAttribute("position");
    kuiperEls.forEach((el, idx) => {
      smallBodyPos(el, jd, _sv);
      const rp = displayTransformVec(_sv, _tmpV);
      posAttr.setXYZ(idx, rp.x, rp.y, rp.z);
    });
    posAttr.needsUpdate = true;
  }
}

/* ---------------- ephemeris update ---------------- */
function moonOffsetThree(body, jd, out) {
  const mo = body.moonOrbit;
  const ang = (mo.phaseDeg + 360 * (jd - mo.epochJD) / mo.periodDays) * DEG;
  const r = mo.distanceKm / AU_KM;
  const ci = Math.cos(mo.inclinationDeg * DEG), si = Math.sin(mo.inclinationDeg * DEG);
  // ecliptic (x, y, z) -> three (x, z, -y)
  out.set(r * Math.cos(ang), r * Math.sin(ang) * si, -r * Math.sin(ang) * ci);
  return out;
}

const _newPos = new THREE.Vector3();
function updatePositions() {
  const jd = state.jd;
  const rust = computeEphemerisRust(jd); // Float64Array(54) | null

  // Earth-Moon barycentre correction needs Moon offset first
  const moonBody = BODY_BY_ID.moon;
  const moonOff = moonOffsetThree(moonBody, jd, new THREE.Vector3());
  const embToEarth = moonBody.massKg / (BODY_BY_ID.earth.massKg + moonBody.massKg);

  for (const body of BODIES) {
    const node = nodes.get(body.id);
    if (!node) continue;
    node.jsState = null;

    if (body.id === "sun") {
      node.realPos.set(0, 0, 0); node.realVel.set(0, 0, 0);
    } else if (body.parentId === "sun") {
      const wi = WASM_ORDER.indexOf(body.id);
      if (rust && wi >= 0) {
        const o = wi * 6;
        node.realPos.set(rust[o], rust[o + 2], -rust[o + 1]);
        node.realVel.set(rust[o + 3], rust[o + 5], -rust[o + 4]);
      } else {
        const st = computeBodyState(body, jd);
        node.jsState = st;
        if (st) {
          node.realPos.set(st.pos[0], st.pos[2], -st.pos[1]);
          node.realVel.set(st.vel[0], st.vel[2], -st.vel[1]);
        }
      }
      if (body.id === "earth") {
        node.realPos.addScaledVector(moonOff, -embToEarth);
      }
    } else {
      // moon: parent heliocentric + geocentric offset (true km -> AU, linear)
      const parent = nodes.get(body.parentId);
      moonOffsetThree(body, jd, node.parentOffset);
      node.realPos.copy(parent.realPos).add(node.parentOffset);
      node.realVel.copy(parent.realVel);
    }

    // display position
    if (body.parentId && body.parentId !== "sun") {
      const parent = nodes.get(body.parentId);
      _newPos.copy(parent.displayPos).add(node.parentOffset);
    } else {
      displayTransformVec(node.realPos, _newPos);
    }
    if (!node.initialized) {
      node.displayPos.copy(_newPos); node.lastDisplayPos.copy(_newPos); node.initialized = true;
    } else {
      node.lastDisplayPos.copy(node.displayPos);
      node.displayPos.copy(_newPos);
    }
    node.group.position.copy(node.displayPos);

    // spin (axial tilt encodes retrograde for Venus/Uranus/Pluto)
    const rotH = Math.abs(body.rotationHours || 24);
    const days = (jd - J2000) / (rotH / 24);
    node.spinGroup.rotation.y = days * Math.PI * 2;
    if (node.cloudMesh) node.cloudMesh.rotation.y = days * Math.PI * 0.16;

    if (node.moonOrbitLine) {
      const parent = nodes.get(body.parentId);
      node.moonOrbitLine.position.copy(parent.displayPos);
      node.moonOrbitLine.scale.setScalar(body.moonOrbit.distanceKm / AU_KM);
      node.moonOrbitLine.visible = state.showOrbits;
    }
  }

  // Sun-following bits (guard: during progressive boot the Sun may
  // not have been built yet while the render loop is already running)
  const sunNode = nodes.get("sun");
  if (!sunNode) return;
  sunLight.position.copy(sunNode.displayPos);
  const sunR = sunNode.body.radiusKm / AU_KM * state.radiusExagg;
  coronaOuter.position.copy(sunNode.displayPos);
  coronaInner.position.copy(sunNode.displayPos);
  // At system distance the resolved solar disc is sub-pixel at 1:1, but a
  // star's image is a point-source PSF — floor the glow at a small angular
  // size (tied to camera distance) so the Sun reads as a bright point.
  const camToSun = camera.position.distanceTo(sunNode.displayPos);
  coronaOuter.scale.setScalar(Math.max(sunR * 11, camToSun * 0.018));
  coronaInner.scale.setScalar(Math.max(sunR * 4.2, camToSun * 0.007));
}

/* ---------------- scaling / presets ---------------- */
function applyRadiusScale() {
  for (const node of nodes.values()) {
    const r = node.body.radiusKm / AU_KM * state.radiusExagg;
    node.group.scale.setScalar(Math.max(r, 1e-12));
    node.displayRadius = r;
  }
}
function updateScaleBadge() {
  // The active preset segment + this value are the only scale indicators.
  $("radiusValue").textContent = "×" + (state.radiusExagg < 10 ? state.radiusExagg.toFixed(2).replace(/0$/, "") : fmtSig(state.radiusExagg, 3));
}
/* ---- animated presets + custom slider ----
   Preset changes and slider drags never jump: sliderShown (the applied
   log-exaggeration) eases toward sliderTarget every frame, planets
   scale along with it, and Cinematic distance compression cross-fades
   via distBlend. The preset pill slides behind the active segment. */
const PRESET_CFG = {
  real: { log: 0, power: false },
  survey: { log: Math.log10(40), power: false },
  cinematic: { log: Math.log10(180), power: true },
};
let distTarget = 0;
const presetPill = document.querySelector(".preset-pill");
function movePresetPill(btn) {
  if (!presetPill || !btn) return;
  presetPill.style.opacity = "1";
  presetPill.style.left = btn.offsetLeft + "px";
  presetPill.style.width = btn.offsetWidth + "px";
}
function hidePresetPill() { if (presetPill) presetPill.style.opacity = "0"; }
function clearPresetActive() {
  document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
  hidePresetPill();
}
function applyPreset(name) {
  const cfg = PRESET_CFG[name];
  if (!cfg) return;
  state.distMode = cfg.power ? "power" : "linear";
  distTarget = cfg.power ? 1 : 0;
  document.querySelectorAll(".preset-btn").forEach((b) => b.classList.toggle("active", b.dataset.preset === name));
  movePresetPill(document.querySelector(`.preset-btn[data-preset="${name}"]`));
  sliderTarget = cfg.log;
}
document.querySelectorAll(".preset-btn").forEach((b) => b.addEventListener("click", () => applyPreset(b.dataset.preset)));

const sliderEl = $("radiusSlider");
const sliderThumb = sliderEl.querySelector(".slider-thumb");
const sliderFill = sliderEl.querySelector(".slider-fill");
let sliderShown = 0, sliderTarget = 0, sliderDragging = false, sliderVel = 0;
function renderSlider() {
  const pct = (sliderShown / 4) * 100;
  sliderThumb.style.left = pct + "%";
  sliderFill.style.width = pct + "%";
  sliderEl.setAttribute("aria-valuenow", sliderShown.toFixed(2));
}
function setSliderTarget(v, fromPreset = false) {
  sliderTarget = clamp(v, 0, 4);
  if (!fromPreset) clearPresetActive();
}
function updateSliderAnim(dt) {
  if (!dt) return;
  const prevShown = sliderShown;
  // Damped spring toward the target (sub-stepped at 240 Hz): presets and
  // click-to-position glides ease in/out instead of jumping, and thumb
  // drags follow the pointer with a smooth mechanical lag.
  let remaining = dt;
  while (remaining > 0) {
    const h = Math.min(remaining, 1 / 240);
    const acc = (sliderTarget - sliderShown) * 110 - sliderVel * 17;
    sliderVel += acc * h;
    sliderShown += sliderVel * h;
    if (sliderShown < 0) { sliderShown = 0; sliderVel = Math.max(0, sliderVel); }
    if (sliderShown > 4) { sliderShown = 4; sliderVel = Math.min(0, sliderVel); }
    remaining -= h;
  }
  if (Math.abs(sliderTarget - sliderShown) < 0.0005 && Math.abs(sliderVel) < 0.005) {
    sliderShown = sliderTarget; sliderVel = 0;
  }
  if (sliderShown === prevShown) return;
  state.radiusExagg = Math.pow(10, sliderShown);
  applyRadiusScale();
  updateScaleBadge();
  renderSlider();
}
function updateDistBlend(dt) {
  if (Math.abs(state.distBlend - distTarget) < 0.001) {
    if (state.distBlend !== distTarget) { state.distBlend = distTarget; updateOrbitLineTransforms(); }
    return false;
  }
  state.distBlend += (distTarget - state.distBlend) * (1 - Math.exp(-dt * 6));
  if (Math.abs(state.distBlend - distTarget) < 0.001) state.distBlend = distTarget;
  updateOrbitLineTransforms();
  return true;
}
function sliderValueFromEvent(e) {
  const r = sliderEl.getBoundingClientRect();
  return clamp((e.clientX - r.left) / r.width, 0, 1) * 4;
}
sliderEl.addEventListener("pointerdown", (e) => {
  sliderDragging = true;
  sliderEl.classList.add("dragging");
  try { sliderEl.setPointerCapture(e.pointerId); } catch (_) { /* noop */ }
  setSliderTarget(sliderValueFromEvent(e));
  e.preventDefault();
});
sliderEl.addEventListener("pointermove", (e) => {
  if (sliderDragging) setSliderTarget(sliderValueFromEvent(e));
});
const endSliderDrag = () => { sliderDragging = false; sliderEl.classList.remove("dragging"); };
sliderEl.addEventListener("pointerup", endSliderDrag);
sliderEl.addEventListener("pointercancel", endSliderDrag);
sliderEl.addEventListener("keydown", (e) => {
  const step = e.shiftKey ? 0.5 : 0.1;
  if (e.key === "ArrowRight" || e.key === "ArrowUp") { setSliderTarget(sliderTarget + step); e.preventDefault(); }
  else if (e.key === "ArrowLeft" || e.key === "ArrowDown") { setSliderTarget(sliderTarget - step); e.preventDefault(); }
  else if (e.key === "Home") { setSliderTarget(0); e.preventDefault(); }
  else if (e.key === "End") { setSliderTarget(4); e.preventDefault(); }
});
$("tglOrbits").addEventListener("change", (e) => { state.showOrbits = e.target.checked; orbitGroup.visible = state.showOrbits; });
$("tglLabels").addEventListener("change", (e) => { state.showLabels = e.target.checked; });
$("tglBelt").addEventListener("change", (e) => { state.showBelt = e.target.checked; lastBeltJD = -1e9; });
$("tglKuiper").addEventListener("change", (e) => { state.showKuiper = e.target.checked; lastBeltJD = -1e9; });
$("tglFalloff").addEventListener("change", (e) => {
  state.physicalFalloff = e.target.checked;
  if (state.physicalFalloff) { sunLight.decay = 2; sunLight.intensity = 3.0; ambient.intensity = 0.015; }
  else { sunLight.decay = 0; sunLight.intensity = 2.7; ambient.intensity = 0.16; }
});
$("resetViewBtn").addEventListener("click", resetView);
function resetView() {
  flyAnim = null;
  state.follow = true; syncFollowBtn();
  selectBody("sun", { fly: false });
  const d = state.distMode === "linear" ? 66 : 18;
  camera.position.set(-d * 0.24, d * 0.38, d * 0.88);
  controls.target.set(0, 0, 0);
}

/* ---------------- selection / info panel ---------------- */
function statRows(pairs) {
  return pairs.filter((p) => p && p[1] !== null && p[1] !== undefined && p[1] !== "")
    .map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("");
}
function orbitalPeriodText(body, elm) {
  if (body.moonOrbit) return `${fmtSig(body.orbitalPeriodDays, 4)} days`;
  if (elm) {
    const days = Math.pow(elm.a, 1.5) * 365.256;
    return days > 1000 ? `${fmtSig(days / 365.256, 5)} yr (${fmtInt(days)} d)` : `${fmtSig(days, 5)} d`;
  }
  return body.orbitalPeriodDays ? `${fmtSig(body.orbitalPeriodDays, 5)} d` : "—";
}
function populateInfo(body) {
  const panel = $("infoPanel");
  panel.style.display = "";
  panel.classList.remove("switching");
  void panel.offsetWidth;
  panel.classList.add("switching");
  $("infoType").textContent = body.type;
  const parent = body.parentId && body.parentId !== "sun" ? BODY_BY_ID[body.parentId] : null;
  $("infoParent").textContent = parent ? `orbiting ${parent.name}` : (body.parentId === "sun" ? "orbiting the Sun" : "");
  $("infoName").textContent = body.name;

  const elm = body.elements ? computeBodyState(body, state.jd)?.elements : null;
  $("infoStats").innerHTML = statRows([
    ["Radius", `${fmtInt(body.radiusKm)} km`],
    ["Mass", `${fmtSci(body.massKg)} kg`],
    body.id === "sun" ? ["Surface", "5,778 K"] : ["Period", orbitalPeriodText(body, elm)],
  ]);
  $("infoLive").innerHTML = "";
  updateLiveInfo(body, true);
}
function updateLiveInfo(body, force = false) {
  const node = nodes.get(body.id);
  if (!node || !node.initialized) return;
  const rows = [];
  if (body.id === "sun") {
    rows.push(["Rotation", "25.38 days"]);
  } else if (body.parentId === "sun" || !body.parentId) {
    const distAU = node.realPos.length();
    const velKmS = node.realVel.length() * AU_KM / 86400;
    rows.push(["From Sun", `${fmtSig(distAU, 5)} AU`]);
    rows.push(["Velocity", `${fmtSig(velKmS, 4)} km/s`]);
  } else {
    const parent = nodes.get(body.parentId);
    rows.push([`From ${parent.body.name}`, fmtDistKm(body.moonOrbit.distanceKm)]);
    const orbVel = 2 * Math.PI * body.moonOrbit.distanceKm / (Math.abs(body.moonOrbit.periodDays) * 86400);
    rows.push(["Velocity", `${fmtSig(orbVel, 4)} km/s`]);
  }
  $("infoLive").innerHTML = statRows(rows);
}
function selectBody(id, opts = {}) {
  state.selectedId = id;
  const body = BODY_BY_ID[id];
  document.querySelectorAll(".body-label").forEach((el) => el.classList.remove("selected"));
  const node = nodes.get(id);
  if (node) node.labelEl.classList.add("selected");
  populateInfo(body);
  if (opts.follow) { state.follow = true; syncFollowBtn(); }
  if (opts.fly) flyToBody(id);
}
function syncFollowBtn() {
  const btn = $("followBtn");
  btn.textContent = "Follow";
  btn.setAttribute("aria-pressed", String(state.follow));
}
$("followBtn").addEventListener("click", () => { state.follow = !state.follow; syncFollowBtn(); });
$("flyBtn").addEventListener("click", () => { state.follow = true; syncFollowBtn(); flyToBody(state.selectedId); });
$("infoClose").addEventListener("click", () => { $("infoPanel").style.display = "none"; });

/* ---------------- fly-to ---------------- */
let flyAnim = null;
function flyToBody(id) {
  const node = nodes.get(id);
  if (!node || !node.initialized) return;
  const targetPos = node.displayPos.clone();
  const r = Math.max(node.displayRadius || (node.body.radiusKm / AU_KM * state.radiusExagg), 1e-9);
  let dir = new THREE.Vector3().subVectors(camera.position, targetPos);
  if (dir.length() < r * 2) dir.set(0.4, 0.5, 1);
  dir.normalize();
  // Keep a pleasing elevated offset for heliocentric bodies
  if (!node.body.moonOrbit) dir.lerp(new THREE.Vector3(0.25, 0.55, 0.8).normalize(), 0.25).normalize();
  const dist = Math.max(r * 7, r + (node.body.moonOrbit ? r * 4 : 0));
  const offset = dir.multiplyScalar(dist);
  flyAnim = {
    start: performance.now(),
    dur: clamp(900 + 700 * Math.log10(1 + camera.position.distanceTo(targetPos) / Math.max(dist, 1e-6)), 1100, 2800),
    fromCam: camera.position.clone(),
    fromTarget: controls.target.clone(),
    offset, id,
  };
  state.follow = true; syncFollowBtn();
}
function updateFlyAnim(now) {
  if (!flyAnim) return;
  const node = nodes.get(flyAnim.id);
  if (!node) { flyAnim = null; return; }
  let t = (now - flyAnim.start) / flyAnim.dur;
  if (t >= 1) t = 1;
  const e = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; // easeInOutCubic
  const desiredTarget = node.displayPos;
  const desiredCam = _tmpV.copy(desiredTarget).add(flyAnim.offset);
  camera.position.lerpVectors(flyAnim.fromCam, desiredCam, e);
  controls.target.lerpVectors(flyAnim.fromTarget, desiredTarget, e);
  if (t === 1) flyAnim = null;
}
renderer.domElement.addEventListener("pointerdown", () => { flyAnim = null; });
renderer.domElement.addEventListener("wheel", () => { flyAnim = null; }, { passive: true });
// Custom wheel zoom (capture phase on window, so it runs before
// OrbitControls' canvas handler and stops it): the dolly factor is
// proportional to the wheel delta actually delivered — a mouse notch
// (100 units) and a trackpad flood of 2-unit events therefore travel
// the same total distance for the same total gesture, instead of the
// trackpad compounding a fixed step per event into a yeet.
// The zoom is anchored at the cursor's point on the target plane,
// clamped to within 0.9x the camera distance of the target, and the
// resulting distance is clamped to [minDistance, maxDistance].
const _zoomRay = new THREE.Raycaster();
// Inertial zoom state: wheel/trackpad input accumulates into zoomVel
// (log-distance per second; negative = in, positive = out) and the
// render loop eases the camera along it, decaying exponentially.
// A single mouse notch (delta -100) therefore glides ~0.16 in log
// distance over ~0.5 s instead of jumping instantly, while sustained
// input (pinch, rapid notches) builds up to the velocity clamp.
let zoomVel = 0;
const zoomCursor = { x: window.innerWidth / 2, y: window.innerHeight / 2 };
const ZOOM_DECAY = 7; // 1/s
const ZOOM_MAX_VEL = 4.5; // log-units/s (~90x/s at full tilt)

function zoomAnchor(clientX, clientY, dist, target) {
  // Camera matrixWorld is from the last render, but follow-tracking has
  // since translated the camera (a moving body at high sim speed moves
  // thousands of km/frame) — refresh it or the anchor ray originates
  // from a stale position and the target drifts off the body.
  camera.updateMatrixWorld();
  const rect = renderer.domElement.getBoundingClientRect();
  const ndc = new THREE.Vector2(
    ((clientX - rect.left) / rect.width) * 2 - 1,
    -(((clientY - rect.top) / rect.height) * 2 - 1)
  );
  _zoomRay.setFromCamera(ndc, camera);
  const fwd = new THREE.Vector3().subVectors(target, camera.position).normalize();
  const anchor = target.clone();
  const denom = _zoomRay.ray.direction.dot(fwd);
  if (denom > 0.35) {
    anchor.copy(_zoomRay.ray.origin).addScaledVector(_zoomRay.ray.direction, dist / denom);
    const off = new THREE.Vector3().subVectors(anchor, target);
    const maxOff = dist * 0.9;
    if (off.length() > maxOff) off.multiplyScalar(maxOff / off.length());
    anchor.copy(target).add(off);
  }
  return anchor;
}

function handleWheelZoom(e) {
  if (e.target !== renderer.domElement) return;
  e.preventDefault();
  e.stopPropagation();
  flyAnim = null;
  zoomCursor.x = e.clientX;
  zoomCursor.y = e.clientY;
  const delta = e.deltaMode === 1 ? e.deltaY * 33
    : e.deltaMode === 2 ? e.deltaY * window.innerHeight
    : e.deltaY;
  if (!delta) return;
  zoomVel = clamp(zoomVel + delta * 0.0112, -ZOOM_MAX_VEL, ZOOM_MAX_VEL);
}

function applySmoothZoom(dt) {
  if (!zoomVel || !dt) return;
  const dist = camera.position.distanceTo(controls.target);
  if (!(dist > 0) || !isFinite(dist)) { zoomVel = 0; return; }
  const anchor = zoomAnchor(zoomCursor.x, zoomCursor.y, dist, controls.target);
  // Sub-step at 120 Hz so travel is frame-rate independent: with a
  // single Euler step at low FPS, one frame would apply 0.1 s of
  // velocity in one jump and inflate the total distance travelled.
  const H = 1 / 120;
  for (let t = 0; t < dt; t += H) {
    const step = Math.min(H, dt - t);
    const factor = Math.exp(zoomVel * step);
    camera.position.sub(anchor).multiplyScalar(factor).add(anchor);
    controls.target.sub(anchor).multiplyScalar(factor).add(anchor);
    zoomVel *= Math.exp(-step * ZOOM_DECAY);
    if (Math.abs(zoomVel) < 0.02) { zoomVel = 0; break; }
  }
}
window.addEventListener("wheel", handleWheelZoom, { capture: true, passive: false });

/* ---------------- picking ---------------- */
const raycaster = new THREE.Raycaster();
const pointerNDC = new THREE.Vector2();
let downPos = null, downTime = 0;
renderer.domElement.addEventListener("pointerdown", (e) => { downPos = [e.clientX, e.clientY]; downTime = performance.now(); });
renderer.domElement.addEventListener("pointerup", (e) => {
  if (!downPos) return;
  const dx = e.clientX - downPos[0], dy = e.clientY - downPos[1];
  downPos = null;
  if (Math.hypot(dx, dy) > 6 || performance.now() - downTime > 450) return;
  pickAt(e.clientX, e.clientY, false);
});
renderer.domElement.addEventListener("dblclick", (e) => pickAt(e.clientX, e.clientY, true));

const _proj = new THREE.Vector3();
function pickAt(clientX, clientY, fly) {
  pointerNDC.set((clientX / window.innerWidth) * 2 - 1, -(clientY / window.innerHeight) * 2 + 1);
  raycaster.setFromCamera(pointerNDC, camera);
  const hits = raycaster.intersectObjects(pickMeshes, false);
  let id = hits.length ? hits[0].object.userData.bodyId : null;
  if (!id) {
    // Screen-space fallback (essential at 1:1 where planets are sub-pixel dots)
    let best = null, bestD = 16;
    for (const node of nodes.values()) {
      _proj.copy(node.displayPos).project(camera);
      if (_proj.z > 1) continue;
      const sx = (_proj.x * 0.5 + 0.5) * window.innerWidth;
      const sy = (-_proj.y * 0.5 + 0.5) * window.innerHeight;
      const d = Math.hypot(sx - clientX, sy - clientY);
      if (d < bestD) { bestD = d; best = node.body.id; }
    }
    id = best;
  }
  if (id) selectBody(id, { fly, follow: true });
}

/* ---------------- search (top right) ---------------- */
const searchInput = $("searchInput"), searchResults = $("searchResults"), searchClear = $("searchClear");
let searchItems = [], searchActive = -1;
function bodySearchText(body) {
  const parent = body.parentId ? BODY_BY_ID[body.parentId]?.name || "" : "";
  return `${body.name.toLowerCase()} ${body.type.toLowerCase()} ${parent.toLowerCase()} ${(body.aliases || []).join(" ").toLowerCase()}`;
}
function runSearch(qRaw) {
  const q = qRaw.trim().toLowerCase();
  const tokens = q.split(/\s+/).filter(Boolean);
  let results;
  if (!q) {
    results = BODIES.slice();
  } else {
    results = BODIES.map((body) => {
      const text = bodySearchText(body);
      let score = 0;
      if (body.name.toLowerCase().startsWith(q)) score += 100;
      if (body.name.toLowerCase().includes(q)) score += 70;
      if ((body.aliases || []).some((a) => a.includes(q))) score += 55;
      for (const t of tokens) { if (text.includes(t)) score += 12; }
      if (tokens.every((t) => text.includes(t))) score += 30;
      return { body, score };
    }).filter((r) => r.score > 0).sort((a, b) => b.score - a.score).map((r) => r.body);
  }
  searchItems = results.slice(0, 14);
  searchActive = searchItems.length ? 0 : -1;
  renderSearchResults(q);
}
function renderSearchResults(q) {
  searchClear.hidden = !searchInput.value;
  if (!searchItems.length) {
    searchResults.innerHTML = `<li class="search-empty">No body matches “${q}”. Try “Mars”, “Titan”, “Eris”, “Europa”…</li>`;
    searchResults.hidden = false;
    return;
  }
  searchResults.innerHTML = searchItems.map((b, i) => {
    const parent = b.parentId ? BODY_BY_ID[b.parentId] : null;
    const sub = b.moonOrbit ? `orbiting ${parent?.name || ""} · ${fmtInt(b.moonOrbit.distanceKm)} km`
      : b.elements ? `${fmtSig(Math.pow(b.elements.a, 1.5), 4)} yr orbit`
      : "centre of the system";
    return `<li class="search-result ${i === searchActive ? "active" : ""}" data-idx="${i}" role="option">
      <span class="swatch" style="background:${b.color};color:${b.color}"></span>
      <span><span class="sr-name">${b.name}</span><br><span class="sr-sub">${sub}</span></span>
      <span class="sr-type">${b.type}</span></li>`;
  }).join("");
  searchResults.hidden = false;
  searchResults.querySelectorAll(".search-result").forEach((el) => {
    el.addEventListener("click", () => chooseSearch(parseInt(el.dataset.idx, 10)));
    el.addEventListener("mouseenter", () => { searchActive = parseInt(el.dataset.idx, 10); paintSearchActive(); });
  });
}
function paintSearchActive() {
  searchResults.querySelectorAll(".search-result").forEach((el, i) => el.classList.toggle("active", i === searchActive));
}
function hideSearch() { searchResults.hidden = true; }
function chooseSearch(idx) {
  const body = searchItems[idx];
  if (!body) return;
  hideSearch();
  searchInput.value = body.name;
  searchClear.hidden = false;
  selectBody(body.id, { fly: true, follow: true });
  searchInput.blur();
}
searchInput.addEventListener("input", () => runSearch(searchInput.value));
searchInput.addEventListener("focus", () => runSearch(searchInput.value));
searchInput.addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown") { e.preventDefault(); searchActive = Math.min(searchItems.length - 1, searchActive + 1); paintSearchActive(); }
  else if (e.key === "ArrowUp") { e.preventDefault(); searchActive = Math.max(0, searchActive - 1); paintSearchActive(); }
  else if (e.key === "Enter") { e.preventDefault(); chooseSearch(Math.max(0, searchActive)); }
  else if (e.key === "Escape") { hideSearch(); searchInput.blur(); }
});
searchClear.addEventListener("click", () => { searchInput.value = ""; searchClear.hidden = true; runSearch(""); searchInput.focus(); });
document.addEventListener("click", (e) => {
  if (!$("searchWrap").contains(e.target)) hideSearch();
});

/* ---------------- time controls ---------------- */
function syncSpeedUI() { $("speedLabel").textContent = (state.direction < 0 ? "−" : "") + SPEED_LEVELS[state.speedIndex].label; }
function setPlaying(p) {
  state.playing = p;
  const btn = $("playBtn");
  btn.textContent = p ? "❚❚" : "▶";
  btn.setAttribute("aria-label", p ? "Pause simulation" : "Play simulation");
  btn.classList.remove("pop");
  void btn.offsetWidth;
  btn.classList.add("pop");
}
$("playBtn").addEventListener("click", () => setPlaying(!state.playing));
$("reverseBtn").addEventListener("click", (e) => {
  state.direction *= -1;
  e.currentTarget.classList.toggle("off", state.direction < 0);
  syncSpeedUI();
});
$("speedMinus").addEventListener("click", () => { state.speedIndex = Math.max(0, state.speedIndex - 1); syncSpeedUI(); });
$("speedPlus").addEventListener("click", () => { state.speedIndex = Math.min(SPEED_LEVELS.length - 1, state.speedIndex + 1); syncSpeedUI(); });
$("nowBtn").addEventListener("click", () => {
  state.jd = julianDateFromUnix(Date.now());
  refreshOrbitLines(); lastBeltJD = -1e9;
  if (document.activeElement !== $("dateInput")) $("dateInput").value = jdToInputValue(state.jd);
});
$("dateInput").addEventListener("change", (e) => {
  const m = e.target.value.match(/(\d+)-(\d+)-(\d+)T(\d+):(\d+)/);
  if (!m) return;
  const ms = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]);
  state.jd = julianDateFromUnix(ms);
  refreshOrbitLines(); lastBeltJD = -1e9;
});
document.addEventListener("keydown", (e) => {
  const tag = (e.target.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") return;
  if (e.code === "Space") { e.preventDefault(); setPlaying(!state.playing); }
  else if (e.key === "/") { e.preventDefault(); searchInput.focus(); searchInput.select(); }
  else if (e.key === "-" || e.key === "_") { state.speedIndex = Math.max(0, state.speedIndex - 1); syncSpeedUI(); }
  else if (e.key === "=" || e.key === "+") { state.speedIndex = Math.min(SPEED_LEVELS.length - 1, state.speedIndex + 1); syncSpeedUI(); }
  else if (e.key === "Escape") { hideSearch(); }
});

/* ---------------- labels ---------------- */
const _labelV = new THREE.Vector3();
const _camUp = new THREE.Vector3();
function updateLabels() {
  const show = state.showLabels;
  // Sun screen position for de-overlap
  const sunNode = nodes.get("sun");
  let sunSx = -1e9, sunSy = -1e9;
  if (sunNode) {
    _labelV.copy(sunNode.displayPos).project(camera);
    sunSx = (_labelV.x * 0.5 + 0.5) * window.innerWidth;
    sunSy = (-_labelV.y * 0.5 + 0.5) * window.innerHeight;
  }
  for (const node of nodes.values()) {
    const el = node.labelEl;
    if (!show || !node.initialized) { el.style.opacity = "0"; el.style.pointerEvents = "none"; continue; }
    const body = node.body;
    // Anchor above the limb so labels don't sit on a close-up planet face
    _labelV.copy(node.displayPos);
    const rDisp = node.displayRadius || 0;
    if (rDisp > 0) {
      _camUp.set(0, 1, 0).applyQuaternion(camera.quaternion);
      const dCam = camera.position.distanceTo(node.displayPos);
      _labelV.addScaledVector(_camUp, Math.max(rDisp * 1.3, dCam * 0.006));
    }
    _labelV.project(camera);
    if (_labelV.z > 1 || _labelV.z < -1) { el.style.opacity = "0"; el.style.pointerEvents = "none"; continue; }
    const sx = (_labelV.x * 0.5 + 0.5) * window.innerWidth;
    const sy = (-_labelV.y * 0.5 + 0.5) * window.innerHeight;
    if (sx < -80 || sx > window.innerWidth + 80 || sy < -40 || sy > window.innerHeight + 40) {
      el.style.opacity = "0"; el.style.pointerEvents = "none"; continue;
    }
    // Moons: only label when the camera is in their parent system (or selected)
    let visible = true;
    if (body.moonOrbit && body.id !== state.selectedId) {
      const parent = nodes.get(body.parentId);
      const dParent = camera.position.distanceTo(parent.displayPos);
      const orbitR = body.moonOrbit.distanceKm / AU_KM;
      visible = dParent < orbitR * 60 + (parent.displayRadius || 0) * 40;
    }
    // Hide inner labels crowded onto the Sun at system zoom
    if (visible && body.id !== "sun" && body.id !== state.selectedId) {
      if (Math.hypot(sx - sunSx, sy - sunSy) < 58) visible = false;
    }
    el.style.opacity = visible ? "1" : "0";
    el.style.pointerEvents = visible ? "auto" : "none";
    if (visible) el.style.transform = `translate(${sx.toFixed(1)}px, ${sy.toFixed(1)}px) translate(-50%, -130%)`;
  }
}

/* ---------------- main loop ---------------- */
const clock = new THREE.Clock();
let lastBeltJD = -1e9;
let infoTimer = 0, dateInputTimer = 0;
const _followDelta = new THREE.Vector3();

function animate() {
  requestAnimationFrame(animate);
  const dt = Math.min(clock.getDelta(), 0.1);
  const now = performance.now();

  if (state.playing) {
    state.jd += state.direction * SPEED_LEVELS[state.speedIndex].factor * dt / 86400;
  }
  updatePositions();

  // Follow selected body (camera translates with the body)
  const followNode = state.follow ? nodes.get(state.selectedId) : null;
  if (followNode && !flyAnim) {
    _followDelta.subVectors(followNode.displayPos, followNode.lastDisplayPos);
    if (_followDelta.lengthSq() > 0) {
      camera.position.add(_followDelta);
      controls.target.add(_followDelta);
    }
  }

  updateFlyAnim(now);
  applySmoothZoom(dt);
  updateSliderAnim(dt);
  const distAnim = updateDistBlend(dt);
  controls.update();

  // Belt recompute throttled (orbits are slow; 8 Hz is plenty)
  if (distAnim || Math.abs(state.jd - lastBeltJD) > 0.004 || now - (animate._beltT || 0) > 140) {
    updateBeltParticles(state.jd);
    lastBeltJD = state.jd; animate._beltT = now;
  }

  // Reticle (sprite: thin at every scale; floor keeps it visible when
  // the selected body is an unresolved point at system distance)
  const selNode = nodes.get(state.selectedId);
  if (selNode && selNode.initialized) {
    reticle.visible = true;
    reticle.position.copy(selNode.displayPos);
    const dCam = camera.position.distanceTo(selNode.displayPos);
    const diameter = Math.max((selNode.displayRadius || 0) * 3.1, dCam * 0.04);
    reticle.scale.set(diameter, diameter, 1);
  } else reticle.visible = false;

  starGroup.position.copy(camera.position);

  // Dynamic clipping across AU <-> planet radii scales
  const targetDist = camera.position.distanceTo(controls.target);
  const near = clamp(targetDist * 1e-4, 1e-13, 0.5);
  const far = Math.max(9000, targetDist * 30);
  if (Math.abs(camera.near - near) / near > 0.25 || Math.abs(camera.far - far) / far > 0.25) {
    camera.near = near; camera.far = far; camera.updateProjectionMatrix();
  }

  updateLabels();

  // Time readouts
  $("dateDisplay").textContent = formatDateUTC(state.jd);
  infoTimer += dt;
  if (infoTimer > 0.12) {
    infoTimer = 0;
    const sel = BODY_BY_ID[state.selectedId];
    if (sel && $("infoPanel").style.display !== "none") updateLiveInfo(sel);
  }
  dateInputTimer += dt;
  if (dateInputTimer > 0.6) {
    dateInputTimer = 0;
    if (document.activeElement !== $("dateInput")) $("dateInput").value = jdToInputValue(state.jd);
  }

  renderer.render(scene, camera);
}

window.addEventListener("resize", () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
  const ab = document.querySelector(".preset-btn.active");
  if (ab) movePresetPill(ab);
});

/* ---------------- boot ---------------- */
async function boot() {
  // No loading screen: the render loop starts first and bodies appear
  // progressively as their textures are generated, yielding to rAF
  // every couple of bodies so startup never blocks for long.
  const tick = () => new Promise((r) => requestAnimationFrame(r));

  state.rustReady = await loadRustEphemeris("./ephemeris.wasm");
  if (state.rustReady) {
    try {
      const sample = computeEphemerisRust(state.jd);
      console.log("[sta.rs] Rust ephemeris sample (Earth EMB, AU):", sample && Array.from(sample.slice(12, 15)));
    } catch (e) { console.warn(e); }
  }

  applyRadiusScale();
  updateScaleBadge();
  renderSlider();
  syncSpeedUI(); setPlaying(true); syncFollowBtn();
  $("dateInput").value = jdToInputValue(state.jd);
  const syncPill = () => { const ab = document.querySelector(".preset-btn.active"); if (ab) movePresetPill(ab); };
  requestAnimationFrame(syncPill);
  if (document.fonts?.ready) document.fonts.ready.then(syncPill);

  animate();

  let done = 0;
  for (const body of BODIES) {
    buildBodyNode(body);
    applyRadiusScale(); // each body must enter at true size, not unit-sphere size
    done++;
    if (body.id === "sun") selectBody("sun", { follow: true });
    if (done % 2 === 0) await tick();
  }
  buildMoonOrbitLines();
  buildBelts();
  applyRadiusScale();
  refreshOrbitLines();
  updateBeltParticles(state.jd); lastBeltJD = state.jd;
}
boot().catch((err) => {
  console.error("[sta.rs] boot failed (serve over HTTP, not file://):", err);
});
