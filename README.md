# sta.rs

*Pronounced “stars” — written `sta.rs` (the `.rs` is Rust), like lobste.rs.*

A scientific, true-scale Solar System in the browser, built around one
uncompromising idea: **1 scene unit = 1 AU** (149,597,870.7 km, the exact
IAU definition), so planet radii and orbital distances share a single
identical scale. At that scale Earth really is 4.26×10⁻⁵ AU wide and the
Sun really is 0.00465 AU in radius against Neptune's 30 AU orbit — the
planets are sub-pixel dots from system distance, and that is the point.
Search (top right) or click a label to fly to a body, where true
proportions, moons, rings, and axial tilts take over.

Positions are computed by a **Rust ephemeris engine** (JPL Keplerian
elements, Newton–Raphson Kepler solver) compiled to WebAssembly and
running in the page, and served natively by the same Rust engine behind
a zero-dependency HTTP server. Rendering is Three.js with real or
deterministic-procedural surfaces, a spring-driven UI in the Mirage
typeface, unlimited inertial zoom, and a catalogue of 471 bodies
(Sun, 8 planets, 5 dwarf planets, and the complete known moon
populations of Jupiter (115), Saturn (293), Uranus (29) and Neptune (16),
plus the moons of Earth, Mars and Pluto) with live physical data.

No loading screen: the scene starts rendering immediately and bodies
materialise progressively as they are built.

---

## Running it

Prerequisite: a Rust toolchain (`https://rustup.rs`) for the build.
The page itself needs only a modern browser with WebGL2 and ES modules.

```bash
scripts/build.sh            # builds Rust→WASM + Rust server, serves on :8080
scripts/build.sh 3000       # …or any port
# open http://127.0.0.1:8080/
```

Manual equivalent:

```bash
cargo build --release -p ephemeris --target wasm32-unknown-unknown
cp target/wasm32-unknown-unknown/release/ephemeris.wasm web/ephemeris.wasm
cargo run --release -p sta-server 8080
```

Any static file server also works as a fallback
(`python3 -m http.server -d web 8000`): the app then uses an identical
JavaScript mirror of the ephemeris maths (and the UI tells you so).
The Rust WASM path is the primary one; the JS mirror exists so the page
never hard-fails. Note: ES modules + WASM require `http://` origins —
opening `index.html` via `file://` will not work.

### Rust API

The server (`crates/server`, standard library only) exposes:

- `GET /` — the app, plus all static assets under `web/`
- `GET /api/health` → `{"status":"ok","engine":"rust",…}`
- `GET /api/ephemeris?jd=2460000.5` →
  `{"jd":…,"frame":"heliocentric ecliptic J2000", "units":{…},
    "bodies":[{"name":"Mercury","x":…,"y":…,"z":…,"vx":…,"vy":…,"vz":…}, …]}`
  Positions in AU, velocities in AU/day, for Mercury–Pluto
  (index 2, “Earth”, is the Earth–Moon barycentre, as in the JPL tables).

## Controls

| Input | Action |
|---|---|
| Drag | Orbit |
| Scroll / trackpad pinch | Zoom (unlimited, inertial, toward cursor) |
| Right-drag | Pan |
| Click a planet | Select + follow |
| Double-click | Fly to body |
| Click a label | Fly to body |
| Search (top right, or press `/`) | Universal search over all 471 catalogue bodies; ↑↓ + Enter flies there |
| `Space` | Pause / resume time |
| `+` / `−` | Simulation speed up / down |
| Time bar | Play/pause, reverse, speed steps, jump to any date (UTC), “Now” |
| Radii slider | Planet-radius exaggeration (spring-animated; keyboard arrows work when focused) |

Zoom is deliberately **unlimited** — no minimum or maximum distance. It
is implemented as an inertial, magnitude-proportional dolly (wheel
velocity eases in and decays), anchored at the cursor, integrated at
120 Hz sub-steps so travel distance is frame-rate independent. It
traverses from interplanetary range down to a planet's surface and
beyond. Zooming *out* is equally unbounded: you can retreat until the
whole system is a point of light, then keep going.

## Scale presets

In the **Menu** panel (top right, ≡ Menu or the sliders tool):

- **1:1 Real** (default) — radii ×1, distances linear. The truth. The
  animated white pill indicates the active preset; moving the slider
  by hand fades the pill out.
- **Survey** — radii ×40 (labelled non-physical): planets become
  findable dots at system distance. Distances stay true AU.
- **Cinematic** — radii ×180 plus power-law distance compression
  (1 AU is the fixed point): orientation aid only.

Preset switches are fully animated: the pill slides, the slider thumb
springs to its new position, planets scale smoothly, and distance
compression cross-fades (orbit lines morph with it).

Toggles: orbit lines, labels, asteroid belt, Kuiper belt, and true
1/d² sunlight falloff (off by default; on = physically inverse-square,
so Neptune receives 1/900 of Earth's flux and looks it). **Reset view**
returns to the system overview following the Sun.

## What's modelled

- **Ephemeris** — heliocentric ecliptic J2000 positions/velocities from
  JPL Standish (1992) Table 1 Keplerian elements (valid 1800–2050;
  accuracy a few arc-minutes over that range — this is an approximate
  ephemeris for visualisation/education, not DE440 integration; the
  UI/engine notes say so). Earth is corrected from the Earth–Moon
  barycentre to Earth's centre using the Moon's modelled offset.
  Dwarf planets Ceres, Eris, Haumea, and Makemake use JPL Small-Body
  Database osculating elements at epoch JD 2461200.5, propagated by
  Kepler's third law. Rust tests cover the Kepler solver round-trip,
  Earth's distance/speed at J2000, and Mercury's orbital bounds.
- **Bodies (541, all rendered)** — Sun; Mercury–Neptune; Ceres, Pluto, Eris,
  Haumea, Makemake; and the complete known moon populations: Earth 1, Mars 2,
  Jupiter 115, Saturn 293 (incl. B-ring moonlet S/2009 S1 with a published
  orbit), Uranus 29, Neptune 16, Pluto 1 (Charon). Populations were assembled
  from the `tempdata/*_moons.csv` files checked and completed against current
  JPL/Wikipedia moon lists (Dec 2026 counts: Jupiter 115, Saturn 293,
  Uranus 29, Neptune 16 — zero missing, zero extra vs those lists); every
  satellite has an individual JSON entity with observation provenance.
  The Saturn CSV's four ring-population rows are not individual bodies and
  were not ingested. Each rendered body carries mean radius, mass,
  density, surface gravity, sidereal rotation, orbital period, axial
  tilt, mean temperature, moon count, and a composition summary in the
  catalogue data (the panel shows the essentials: live distance and
  velocity, radius, mass, period). Beyond the Solar System, the 25
  nearest stellar systems (≤ 12.5 ly) are catalogued with barycentres
  at their true RA/Dec/distance: component stars (Gaia DR3 temperatures
  and radii matched by position with proper-motion back-propagation;
  Alpha Centauri AB and Proxima as mass-weighted Kepler components),
  plus Proxima b/c/d (c disputed in the source) and Barnard's b/c/d/e
  as circular equatorial models with labelled minimum masses. Distant
  systems render as star points at their true positions and build
  fully on approach or fly-to (streaming residency).
- **Rotation & tilt** — true sidereal periods and axial tilts,
  including retrograde Venus (177.4°), Uranus (97.77°), Pluto, and
  Triton's retrograde orbit. Spin phase is anchored at J2000.
- **Moons** — true orbital radii and periods; simplified circular
  orbits (labelled approximations). Moon phase is anchored to a known
  epoch; Galilean/other phases are approximate.
- **Rings** — Saturn's main rings at true radii (C: 74,658 km,
  B: 92,000–117,580 km, Cassini Division, A: 122,170–136,775 km with
  the Encke gap), Jupiter's faint sheet, Uranus' narrow ringlets
  (vertical, per its tilt), Neptune's arcs, and Haumea's ring.
- **Belts** — ~4,200 main-belt asteroids between 2.2–3.25 AU with the
  Kirkwood gaps (3:1, 5:2, 7:3, 2:1 resonances) carved out, ~2,600
  Kuiper-belt objects, all propagated by the same Kepler machinery in
  JS. Individual rocks are km-scale and would be unresolvable at 1:1,
  so they are rendered as markers with a size floor — the data
  distribution is real, the marker size is not.
- **Surfaces** — Earth and Moon use real NASA-derived maps
  (`web/textures/`, from the three.js example texture set, themselves
  derived from NASA Blue Marble data). All other bodies use
  deterministic procedural equirectangular textures generated in JS
  from seeded value noise: Jovian banding with the Great Red Spot,
  Martian polar caps, Venusian sulphuric swirls, Europan lineae,
  Enceladus' tiger stripes, Pluto's Sputnik Planitia, cratered
  mercurian/lunar surfaces, and so on. The same seed always produces
  the same planet.
- **Atmospheres & clouds** — fresnel-glow atmosphere shells (Earth's
  thickest-looking, Venus' haze, Titan's orange veil) and a rotating
  cloud layer over Earth.
- **Sky** — no decorative starfield: the sky points are the real
  catalogued stars (blackbody colours, luminosity-scaled brightness).
  Real-star coverage: individual fly-to-able catalogue entities to
  81 ly (2,211 Gaia DR3 stars with measured Teff/radius, plus the
  named systems to ~20 ly), a real Gaia point shell from 81–250 ly
  (35,790 measured stars), and a real Gaia point shell from
  250 ly–1 kpc (~1.9M stars brighter than G=12, measured positions
  and BP−RP colours; loaded lazily as a compact binary). Beyond
  1 kpc the aggregate population below takes over, plus named
  landmarks (black holes, clusters, nebulae) across the galaxy.
- **Milky Way aggregate model** — a world-fixed particle population
  (70k star tracers, 16k H II gas tracers, 30k dust grains) sampled
  from a parametric disc model: exponential thin disc (scale length
  3.6 kpc) + thick disc, four log-spiral arms (pitch ~12.7°, Sun in
  the Orion Spur between Sagittarius and Perseus), central bar
  (half-length ~4.3 kpc, 25° to the Sun–centre line) and bulge, dust
  lanes on the arms' inner edges. This is an *aggregate statistical
  model* (PLAN §4), **not** a star catalogue, hydrodynamic gas
  simulation, or radiative transfer — individual point brightness is
  statistical. It is one fixed 3D distribution (no camera-following
  textures): from inside it reads as the dust-rifted galactic band,
  from outside as the spiral galaxy. Parameters and sources are
  documented in `web/js/main.js` (`galacticParticles`).

## Interface

- Mirage typeface (`web/assets/type/Mirage.woff2`, supplied with the
  project; sans-serif fallback). The chrome follows NASA's *Eyes on
  the Solar System* layout 1:1: wordmark + selected-body breadcrumb
  top-left, search / Share / Menu top-right, `»` info toggle at the
  left edge, icon toolbar at the right edge (information, labels,
  zoom +/−, sunlight falloff, fullscreen, view menu), and a bottom
  time bar — collapsed to **LIVE** + **TIME CONTROLS**, expanded to
  date · REAL RATE · time over an arc rate slider. Body labels are
  hollow ring markers with letterspaced names, Eyes-style. The app
  boots at REAL RATE following the Sun with a clean view (no panel);
  selecting a body opens its panel. LIVE green is reserved for
  live/rate/selection status.
- Selecting a body shows its live distance/velocity and key physical
  data, with a soft content-switch animation. **Fly** flies the camera
  to it; **Follow** toggles camera tracking as it orbits (on by default).
- Everything interactive animates: sliding preset pill, spring slider
  thumb (click-to-position glides instead of jumping), press scaling
  on buttons, play/pause pop, dropdown entrance, panel entrances —
  all suppressed under `prefers-reduced-motion`.

## Project structure

```
Cargo.toml                  workspace (ephemeris + server)
crates/
  ephemeris/                Rust Kepler/ephemeris engine
    src/lib.rs              JPL Table 1 elements, Kepler solver, WASM exports
                            (compute_ephemeris, kepler_solve_wasm, …)
  catalog/                  canonical catalogue schema + validator/compiler
    src/lib.rs              observations/entities/properties/models, validation
    src/main.rs             CLI: source JSON → web/catalog.json (+ provenance)
  server/                   zero-dependency std HTTP server
    src/main.rs             static files + /api/ephemeris + /api/health
web/
  index.html                page shell (import map → vendored three.js)
  css/main.css              Mirage @font-face + Eyes-style UI + motion system
  js/main.js                renderer, controls, custom zoom, custom slider,
                            preset animation, search, picking, boot
  js/ephemeris.js           WASM loader/reader + identical JS mirror +
                            Julian-date/element propagation helpers
  catalog.json              GENERATED by sta-catalog — do not edit
  catalog-provenance.json   GENERATED observations/models (future inspector)
  js/textures.js            deterministic procedural surface/cloud/ring maps
  vendor/                   three.js r160 + OrbitControls (vendored, offline-safe
                            except native touch handling which OrbitControls owns)
  textures/                 NASA-derived Earth/Moon photo textures
  assets/type/              Mirage.woff2 (also supplied at repo-root assets/)
assets/type/Mirage.woff2    the supplied font source
data/milkyway/solar-system/ canonical catalogue sources: one JSON file
                            per body mirroring the physical hierarchy
                            (jupiter/jupiter.json, jupiter/moons/io.json, …),
                            each with observations/entity/properties/models
scripts/build.sh            compile catalogue + WASM + server, then serve
scripts/migrate_catalog.py  one-off migration tool (legacy data.js → sources)
PLAN.md                     development plan (gitignored working document)
```

## Architecture notes

- **Rust is the ephemeris authority.** `compute_ephemeris(jd)` fills a
  static f64 buffer (9 bodies × position/velocity) in WASM linear
  memory; JS reads it per frame. The WASM binary ships **no element
  table**: at boot JS writes the catalogue's jpl2000 elements into WASM
  memory (`elements_ptr`/`set_element_count`, in Mercury..Pluto order),
  and the native server loads them from the catalogue at startup
  (failing fast if missing/invalid). The same crate powers the HTTP API.
  The JS mirror replicates the maths exactly and is used only if WASM
  is unavailable (e.g. `file://`), plus for bodies outside the Rust
  table. Bodies/Moons/belts beyond the nine use the same Kepler
  propagation in JS.
- **Catalogue pipeline.** Canonical data lives in per-body JSON files
  under `data/milkyway/solar-system/<body>/<body>.json` (moons under
  `<parent>/moons/<moon>.json`) — add a body by adding a folder + file,
  no code changes (Rhea, Saturn's fifth moon here, joined exactly that
  way). The compiler discovers and merges the tree, placement-checking
  every file against the hierarchy (folder == file stem == entity id,
  parent matches `parentId`), then validates the merged layers:
  **observations** (published measurements with epoch JD + timescale +
  frame + provenance), **entities** (stable identities), **properties**
  (each physical quantity tied to its source observation, with units),
  and **models** (versioned propagation models fitted from observations
  — JPL Table 1 elements today, osculating elements for SBDB dwarfs,
  circular approximations for moons). The Rust `sta-catalog` crate
  validates the whole graph (referential integrity, units, orbital
  sanity, required properties) and compiles it deterministically to
  `web/catalog.json`, which the browser loads at boot (a failed fetch
  is fatal — there is deliberately no hand-coded fallback catalogue).
  `scripts/build.sh` runs the compiler first, so edits to a body's
  radius/elements/etc. are: edit its JSON → rebuild. Appearance is
  data too: each entity's `appearance` (generator kind, palette stops,
  surface features, material parameters, optional photo texture)
  drives a generic texture/material renderer — stars are coloured from
  their `effective_temp_k` property via a blackbody ramp (light and
  corona tint included), sizes and tessellation from `radiusKm`, and
  belt/sky-field generation parameters live in
  `data/milkyway/solar-system/_belts.json` / `_sky.json`, compiled
  into the catalogue. The runtime JS contains no per-body constants
  (grep for body ids in `web/js/` — only the ring-profile generator
  keys off the JSON `rings.kind`). Simulated positions are always
  derived from models at runtime and never written back as catalogue
  truth — see `PLAN.md` for the full provenance design.
- **Scale handling.** Scene unit = 1 AU. Body groups are unit spheres
  scaled by `radiusKm / AU_KM × exaggeration`; positions come from
  f64 ephemeris values mapped ecliptic→XYZ. A logarithmic-depth
  renderer with a dynamically adjusted near plane spans planet-surface
  to interplanetary distances without z-fighting.
- **Zoom** is custom (not OrbitControls'): capture-phase wheel
  handling accumulates an inertial log-distance velocity from actual
  wheel deltas, anchored at the cursor with a clamped offset, and
  integrates it with 120 Hz sub-steps in the render loop. Touch pinch
  still goes through OrbitControls. There are no distance limits.
- **Boot** is progressive: the render loop starts first; bodies are
  built in yielding chunks and appear at true scale immediately.
  There is no loading screen.
- **Textures** are generated on first load (a few hundred ms of
  chunked work in the test environment, less on a real GPU machine);
  Earth/Moon photo maps swap in asynchronously over the procedural
  base.

## Data sources and honesty box

- JPL SSD, *Keplerian Elements for Approximate Positions of the Major
  Planets* (Standish 1992, Table 1; valid 1800–2050).
- JPL Small-Body Database (dwarf-planet elements, epoch JD 2461200.5).
- NASA NSSDC planetary fact sheets / IAU nominal constants for radii,
  masses, densities, gravities, periods, tilts, temperatures.
- NASA Blue Marble-derived Earth/Moon textures via the three.js
  example set (`web/textures/`).
- Mirage typeface file as supplied with the project (`assets/type/`).

Known limitations, by design or by physics: approximate Keplerian
ephemeris (not DE440); simplified circular moon orbits with approximate
phases; asteroid/Kuiper belts are statistical distributions, not
individual numbered objects, rendered as markers (true sizes would be
invisible); lighting is normalised by default (the 1/d² toggle shows
the physical falloff); at ×1 a planet is a sub-pixel dot from system
distance — search/labels/double-click exist precisely for that.

## Roadmap

The next-generation architecture (hierarchical spatial index, detail
shells as rendering policy rather than loading boundaries, streaming
residency with flux-conserving multi-component aggregates, focus/
camera/streaming-region separation) is specified in `PLAN.md` in the
working tree. Its deliberately boring Phase 1 is done: canonical
schema crate, the bodies migrated to layered per-body JSON sources under
`data/milkyway/solar-system/` (field-by-field identical to the legacy
literals for the original 25, plus Rhea added as a drop-in file, and the
Saturn/Jupiter/Uranus/Neptune CSV imports — 38 additional full-orbit moons
rendered (Saturn 21, Jupiter 4, Uranus 5, Neptune 8), then completed against
the Dec-2026 JPL/Wikipedia lists so every known satellite of the four giant
planets is present and rendered (Jupiter 115, Saturn 293, Uranus 29,
Neptune 16; catalogue-only `unknown_orbit` support remains for future
partial records), existing moons checked against the CSVs and kept at
their higher-precision values),
deterministic compilation from the tree alone, the renderer consuming
the compiled catalogue, and the Saturn gate (rings/tilt/Titan/ephemeris)
reverified after the restructure. Next is the Phase 1.5 octree
prototype (offline, with flux-conservation tests) before any streaming
or new-scope work.

## License

MIT — see `LICENSE` (Copyright © 2026 Lunars Computer Company).
Vendored three.js (r160) retains its own MIT license in
`web/vendor/`. The Mirage font file is included as supplied with the
project.
