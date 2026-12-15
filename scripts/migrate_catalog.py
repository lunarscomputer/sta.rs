#!/usr/bin/env python3
"""One-off migration: legacy web/js/data.js BODIES -> per-body catalogue files.

Input:  a JSON dump of the legacy BODIES array (produced by importing
        data.js in a browser and stringifying BODIES).
Output: data/milkyway/solar-system/<body>/<body>.json for planets,
        dwarf planets and the Sun, and
        data/milkyway/solar-system/<parent>/moons/<moon>.json for moons.
        Each file is one body's slice of the layered schema
        (observations / entity / properties / models).

Usage: python3 scripts/migrate_catalog.py <bodies-dump.json> <out-root>
The per-body JSON files are the living catalogue from this point on:
add a body by adding a folder + JSON file (no code changes); the
sta-catalog compiler discovers and merges the whole tree.
"""
import json
import os
import sys

KIND_MAP = {"Star": "star", "Planet": "planet", "Dwarf planet": "dwarf_planet", "Moon": "moon"}

# (quantity, legacy field, unit)
PROPS = [
    ("radius_km", "radiusKm", "km"),
    ("mass_kg", "massKg", "kg"),
    ("density_g_cm3", "density", "g/cm3"),
    ("gravity_m_s2", "gravity", "m/s2"),
    ("rotation_hours", "rotationHours", "h"),
    ("rotation_note", "rotationNote", "text"),
    ("orbital_period_days", "orbitalPeriodDays", "d"),
    ("axial_tilt_deg", "axialTiltDeg", "deg"),
    ("mean_temp", "meanTemp", "text"),
    ("moon_count", "moons", "text"),
]

SBDB_IDS = {"ceres": "2000001", "eris": "136199", "haumea": "136108", "makemake": "136472"}

# Procedural appearance parameters, formerly hardcoded palettes/feature
# branches in textures.js/main.js. The renderer is now generic by
# kind; everything per-body lives here in the data.
ROCKY_MAT = {"roughness": 0.95, "bumpScale": 0.035}
GENERIC_ROCK = [[0, [104, 96, 92]], [0.5, [142, 134, 128]], [0.85, [178, 170, 162]], [1, [205, 198, 190]]]
APPEARANCE = {
    "sun": {"kind": "star"},
    "mercury": {"kind": "surface", "palette": [[0, [92, 88, 84]], [0.4, [122, 116, 110]], [0.75, [150, 142, 134]], [1, [176, 168, 158]]],
                "features": {"craters": {"count": 900, "maxR": 8, "alpha": 0.55}}, "material": ROCKY_MAT},
    "venus": {"kind": "bands", "turbulence": 0.08,
              "palette": [[0, [168, 116, 52]], [0.45, [214, 166, 88]], [0.75, [236, 196, 124]], [1, [246, 214, 154]]]},
    "earth": {"kind": "earthlike", "seaLevel": 0.545, "iceLat": 0.86,
              "ocean": [[0, [8, 32, 86]], [0.55, [16, 62, 128]], [1, [38, 106, 168]]],
              "land": [[0, [82, 122, 58]], [0.3, [118, 150, 72]], [0.7, [176, 158, 102]], [1, [198, 186, 146]]],
              "realTexture": "./textures/earth_atmos_2048.jpg",
              "material": {"roughness": 0.72, "bumpScale": 0.035}},
    "moon": {"kind": "surface", "palette": [[0, [120, 120, 124]], [0.25, [142, 142, 146]], [0.55, [168, 168, 170]], [1, [192, 192, 194]]],
             "features": {"craters": {"count": 700, "maxR": 8, "alpha": 0.55}, "maria": {"count": 14, "alpha": 0.55}},
             "realTexture": "./textures/moon_1024.jpg", "material": ROCKY_MAT},
    "mars": {"kind": "surface", "palette": [[0, [96, 48, 30]], [0.4, [150, 76, 44]], [0.7, [184, 104, 60]], [1, [212, 140, 92]]],
             "features": {"craters": {"count": 260, "maxR": 9, "alpha": 0.35},
                          "polarCaps": {"lat": 0.9, "color": [244, 240, 236]}}, "material": ROCKY_MAT},
    "phobos": {"kind": "surface", "palette": GENERIC_ROCK, "features": {"craters": {"count": 160, "maxR": 5, "alpha": 0.45}}, "material": ROCKY_MAT},
    "deimos": {"kind": "surface", "palette": GENERIC_ROCK, "features": {"craters": {"count": 160, "maxR": 5, "alpha": 0.45}}, "material": ROCKY_MAT},
    "ceres": {"kind": "surface", "palette": [[0, [96, 92, 86]], [0.55, [128, 122, 114]], [1, [158, 150, 140]]],
              "features": {"craters": {"count": 500, "maxR": 7, "alpha": 0.45}, "brightFacula": {"u": 0.62, "v": 0.42}}, "material": ROCKY_MAT},
    "jupiter": {"kind": "bands", "turbulence": 0.035,
                "palette": [[0, [168, 138, 108]], [0.18, [196, 168, 132]], [0.3, [226, 208, 182]], [0.38, [172, 120, 84]], [0.46, [232, 214, 190]], [0.52, [198, 148, 104]], [0.58, [236, 220, 196]], [0.66, [176, 124, 88]], [0.76, [210, 184, 150]], [0.88, [182, 152, 120]], [1, [160, 134, 110]]],
                "features": {"spot": {"u": 0.71, "v": 0.64, "color": [198, 96, 64]}}},
    "io": {"kind": "surface", "palette": [[0, [150, 92, 24]], [0.3, [214, 160, 48]], [0.6, [242, 208, 92]], [0.85, [248, 232, 166]], [1, [252, 246, 210]]],
           "features": {"volcanoSpecks": 60}},
    "europa": {"kind": "surface", "palette": [[0, [196, 178, 156]], [0.5, [224, 212, 196]], [1, [240, 234, 222]]],
               "features": {"lineae": 90}},
    "ganymede": {"kind": "surface", "palette": [[0, [104, 98, 88]], [0.5, [140, 132, 118]], [1, [176, 168, 152]]],
                 "features": {"speckles": True, "craters": {"count": 350, "maxR": 7, "alpha": 0.5}}},
    "callisto": {"kind": "surface", "palette": [[0, [72, 66, 60]], [0.5, [104, 98, 90]], [1, [138, 132, 114]]],
                 "features": {"speckles": True, "craters": {"count": 800, "maxR": 7, "alpha": 0.5}}},
    "saturn": {"kind": "bands", "turbulence": 0.012,
               "palette": [[0, [190, 168, 128]], [0.25, [216, 196, 156]], [0.45, [228, 210, 170]], [0.55, [214, 192, 150]], [0.75, [222, 202, 164]], [1, [192, 172, 134]]]},
    "titan": {"kind": "bands", "turbulence": 0.015, "equatorDarken": 0.15,
              "palette": [[0, [168, 104, 32]], [0.5, [216, 146, 52]], [1, [236, 170, 80]]],
              "features": {"polarLakes": 9}},
    "enceladus": {"kind": "surface", "palette": [[0, [204, 218, 232]], [0.6, [228, 238, 248]], [1, [246, 250, 254]]],
                  "features": {"tigerStripes": True}},
    "uranus": {"kind": "bands", "turbulence": 0.012,
               "palette": [[0, [140, 216, 218]], [0.5, [160, 226, 228]], [1, [134, 212, 216]]]},
    "neptune": {"kind": "bands", "turbulence": 0.02,
                "palette": [[0, [44, 64, 168]], [0.3, [62, 96, 206]], [0.5, [52, 82, 196]], [0.7, [72, 112, 216]], [1, [40, 58, 158]]],
                "features": {"darkSpot": {"u": 0.42, "v": 0.42}, "streaks": 7}},
    "triton": {"kind": "surface", "palette": [[0, [176, 150, 132]], [0.55, [208, 188, 168]], [1, [236, 224, 208]]],
               "features": {"frostCap": {"fromV": 0.62, "factor": 0.86}}},
    "pluto": {"kind": "surface", "palette": [[0, [108, 78, 58]], [0.4, [150, 116, 88]], [0.7, [184, 152, 118]], [1, [214, 188, 152]]],
              "features": {"heart": {"u": 0.63, "v": 0.44, "color": [246, 238, 222]}}, "material": ROCKY_MAT},
    "charon": {"kind": "surface", "palette": GENERIC_ROCK, "features": {"craters": {"count": 300, "maxR": 7, "alpha": 0.4}}, "material": ROCKY_MAT},
    "eris": {"kind": "surface", "palette": GENERIC_ROCK, "features": {"craters": {"count": 300, "maxR": 7, "alpha": 0.4}}},
    "haumea": {"kind": "surface", "palette": GENERIC_ROCK, "features": {"craters": {"count": 300, "maxR": 7, "alpha": 0.4}}},
    "makemake": {"kind": "surface", "palette": GENERIC_ROCK, "features": {"craters": {"count": 300, "maxR": 7, "alpha": 0.4}}},
}

BELTS = {
    "mainBelt": {"count": 4200, "aMin": 2.2, "aMax": 3.25, "aPower": 1.15,
                 "eccentricityMax": 0.32, "inclinationMaxDeg": 13.5,
                 "gaps": [[2.47, 2.53], [2.8, 2.84], [2.93, 2.97], [3.24, 3.3]],
                 "rockMinKm": 8, "rockMaxKm": 228},
    "kuiperBelt": {"count": 2600, "aMin": 30, "aMax": 56, "aPower": 1.4,
                   "eccentricityMax": 0.38, "inclinationMaxDeg": 18,
                   "rockMinKm": 30, "rockMaxKm": 230},
}
SKY = {"starCount": 9000, "milkyWayCount": 6000, "radius": 3000}


def observation_for(body):
    bid = body["id"]
    el = body.get("elements") or {}
    if el.get("kind") == "osculating":
        source, source_id = "jpl-sbdb", SBDB_IDS.get(bid, bid)
        epoch_jd, label, ts = el["epochJD"], f"JD {el['epochJD']}", "TDB"
        frame = "heliocentric ecliptic J2000"
        note = ("Osculating orbital elements from the JPL Small-Body Database "
                "at the stated epoch; physical constants from NASA NSSDC.")
    elif el.get("kind") == "jpl2000":
        source, source_id = "jpl-keplerian-table1", bid
        epoch_jd, label, ts = 2451545.0, "J2000.0", "TT"
        frame = "heliocentric ecliptic J2000"
        note = ("Standish (1992) Table 1 elements at J2000 with rates per "
                "Julian century; physical constants from NASA NSSDC.")
    elif body.get("moonOrbit"):
        source, source_id = "nasa-nssdc", bid
        epoch_jd, label, ts = body["moonOrbit"]["epochJD"], "J2000.0", "TT"
        frame = "planetocentric ecliptic (simplified circular model)"
        note = ("Physical constants from NASA NSSDC; satellite orbit is a "
                "simplified circular model with true period/distance.")
    else:  # Sun
        source, source_id = "iau-nominal", bid
        epoch_jd, label, ts = 2451545.0, "J2000.0", "TT"
        frame = "barycentric (origin)"
        note = "IAU nominal solar radius; constants from NASA NSSDC."
    return {
        "id": f"obs-{bid}",
        "source": source,
        "sourceId": source_id,
        "entityId": bid,
        "epochJd": epoch_jd,
        "epochLabel": label,
        "timescale": ts,
        "frame": frame,
        "note": note,
    }


def slice_for(body):
    bid = body["id"]
    obs = observation_for(body)
    entity = {
        "id": bid,
        "name": body["name"],
        "kind": KIND_MAP[body["type"]],
        "parentId": body.get("parentId"),
        "systemId": "solar-system",
        "aliases": body.get("aliases", []),
        "color": body["color"],
        "texture": body.get("texture", bid),
        "atmosphere": body.get("atmosphere"),
        "rings": body.get("rings"),
        "clouds": bool(body.get("clouds", False)),
        "description": body.get("description", ""),
        "composition": body.get("composition", ""),
    }
    if bid in APPEARANCE:
        entity["appearance"] = APPEARANCE[bid]
    properties = []
    for quantity, field, unit in PROPS:
        if field in body and body[field] is not None:
            properties.append({
                "entityId": bid,
                "quantity": quantity,
                "value": body[field],
                "unit": unit,
                "sourceId": obs["id"],
            })
    if bid == "sun":
        properties.append({"entityId": bid, "quantity": "effective_temp_k",
                           "value": 5778.0, "unit": "K", "sourceId": obs["id"]})

    el = body.get("elements") or {}
    if bid == "sun":
        model = {"entityId": bid, "kind": "fixed", "epochJd": 2451545.0,
                 "timescale": "TT", "params": {}, "fittedFrom": [obs["id"]]}
    elif el.get("kind") == "jpl2000":
        params = {k: el[k] for k in ("a", "e", "i", "l", "varpi", "omega", "rates")}
        if bid == "earth":
            params["barycentre"] = True  # Table 1 Earth row is the Earth-Moon barycentre
        model = {"entityId": bid, "kind": "jpl2000", "epochJd": 2451545.0,
                 "timescale": "TT", "params": params, "fittedFrom": [obs["id"]]}
    elif el.get("kind") == "osculating":
        params = {k: el[k] for k in ("epochJD", "a", "e", "i", "om", "w", "ma")}
        model = {"entityId": bid, "kind": "osculating", "epochJd": el["epochJD"],
                 "timescale": "TDB", "params": params, "fittedFrom": [obs["id"]]}
    elif body.get("moonOrbit"):
        mo = body["moonOrbit"]
        params = {"distanceKm": mo["distanceKm"], "periodDays": mo["periodDays"],
                  "inclinationDeg": mo["inclinationDeg"], "phaseDeg": mo["phaseDeg"],
                  "epochJd": mo["epochJD"]}
        model = {"entityId": bid, "kind": "circular_orbit", "epochJd": mo["epochJD"],
                 "timescale": "TT", "params": params, "fittedFrom": [obs["id"]]}
    else:
        raise SystemExit(f"no model derivation for body {bid!r}")
    return {"observations": [obs], "entity": entity, "properties": properties, "models": [model]}


def rel_path_for(body):
    if body["id"] == "sun" or body.get("parentId") in (None, "sun"):
        return os.path.join(body["id"], f"{body['id']}.json")
    return os.path.join(body["parentId"], "moons", f"{body['id']}.json")


def main():
    src_path, out_root = sys.argv[1], sys.argv[2]
    bodies = json.load(open(src_path))["bodies"]
    for body in bodies:
        rel = rel_path_for(body)
        path = os.path.join(out_root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(slice_for(body), f, indent=1, ensure_ascii=False)
            f.write("\n")
    for name, cfg in (("_belts.json", BELTS), ("_sky.json", SKY)):
        with open(os.path.join(out_root, name), "w") as f:
            json.dump(cfg, f, indent=1, ensure_ascii=False)
            f.write("\n")
    print(f"wrote {len(bodies)} per-body JSON files + _belts.json/_sky.json under {out_root}/")


if __name__ == "__main__":
    main()
