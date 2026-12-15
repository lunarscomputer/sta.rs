#!/usr/bin/env python3
"""Import solar-system minor bodies (asteroids, comets, TNOs) from the
JPL Small-Body Database (SBDB) API.

Each object becomes data/milkyway/solar-system/<id>/<id>.json with an
osculating-elements model at the SBDB epoch, propagated by the same
two-body Kepler machinery as the dwarf planets. Raw API responses are
snapshotted to tempdata/research/sbdb/<id>.json (fetched once, then
the import runs offline and deterministically).

Honesty rules: radii come from SBDB phys_par diameters; masses only
where a GM/density measurement exists; rotation only where measured.
Hyperbolic (e >= 1) objects are skipped — the Kepler propagator is
elliptical. Comet orbits are osculating elements at their SBDB epoch;
non-gravitational forces are not modelled (stated in descriptions).

Usage: python3 scripts/import_minor_bodies.py
"""
import hashlib
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request

SNAP_DIR = "tempdata/research/sbdb"
OUT_DIR = "data/milkyway/solar-system"
API = "https://ssd-api.jpl.nasa.gov/sbdb.api"
G_KG = 6.67430e-11  # m^3 kg^-1 s^-2

# (sbdb query, entity id, display name, kind, palette-key)
OBJECTS = [
    # Main-belt + notable asteroids (SPK-style numbered queries)
    ("2000002", "pallas", "2 Pallas", "asteroid", "rocky"),
    ("2000004", "vesta", "4 Vesta", "asteroid", "rocky"),
    ("2000010", "hygiea", "10 Hygiea", "asteroid", "rocky"),
    ("2000433", "eros", "433 Eros", "asteroid", "rocky"),
    ("2002062", "aten", "2062 Aten", "asteroid", "rocky"),
    ("2001862", "apollo", "1862 Apollo", "asteroid", "rocky"),
    ("2004660", "nereus", "4660 Nereus", "asteroid", "rocky"),
    ("203753", "cruithne", "3753 Cruithne", "asteroid", "rocky"),
    ("2003200", "phaethon", "3200 Phaethon", "asteroid", "rocky"),
    ("2004179", "toutatis", "4179 Toutatis", "asteroid", "rocky"),
    ("225143", "itokawa", "25143 Itokawa", "asteroid", "rocky"),
    ("265803", "didymos", "65803 Didymos", "asteroid", "rocky"),
    ("2099942", "apophis", "99942 Apophis", "asteroid", "rocky"),
    ("2101955", "bennu", "101955 Bennu", "asteroid", "rocky"),
    ("2162173", "ryugu", "162173 Ryugu", "asteroid", "rocky"),
    # Trans-Neptunian objects / distant planetoids
    ("2090377", "sedna", "90377 Sedna", "asteroid", "icy"),
    ("2050000", "quaoar", "50000 Quaoar", "asteroid", "icy"),
    ("2090482", "orcus", "90482 Orcus", "asteroid", "icy"),
    ("2028978", "ixion", "28978 Ixion", "asteroid", "icy"),
    ("2020000", "varuna", "20000 Varuna", "asteroid", "icy"),
    ("2120347", "salacia", "120347 Salacia", "asteroid", "icy"),
    ("2225088", "gonggong", "225088 Gonggong", "asteroid", "icy"),
    ("2174567", "varda", "174567 Varda", "asteroid", "icy"),
    # Comets (designation queries)
    ("1P", "1p-halley", "1P/Halley", "comet", "comet"),
    ("2P", "2p-encke", "2P/Encke", "comet", "comet"),
    ("12P", "12p-pons-brooks", "12P/Pons–Brooks", "comet", "comet"),
    ("29P", "29p-schwassmann-wachmann", "29P/Schwassmann–Wachmann", "comet", "comet"),
    ("55P", "55p-tempel-tuttle", "55P/Tempel–Tuttle", "comet", "comet"),
    ("67P", "67p-churyumov-gerasimenko", "67P/Churyumov–Gerasimenko", "comet", "comet"),
    ("81P", "81p-wild", "81P/Wild", "comet", "comet"),
    ("103P", "103p-hartley", "103P/Hartley", "comet", "comet"),
    ("109P", "109p-swift-tuttle", "109P/Swift–Tuttle", "comet", "comet"),
    ("C/1995 O1", "hale-bopp", "C/1995 O1 (Hale–Bopp)", "comet", "comet"),
    ("C/1996 B2", "hyakutake", "C/1996 B2 (Hyakutake)", "comet", "comet"),
    ("C/2023 A3", "tsuchinshan-atlas", "C/2023 A3 (Tsuchinshan–ATLAS)", "comet", "comet"),
]

PALETTES = {
    "rocky": ([[0, [84, 76, 68]], [0.5, [126, 116, 104]], [1, [164, 154, 140]]], "#a89880"),
    "icy": ([[0, [96, 92, 96]], [0.5, [140, 134, 128]], [1, [186, 176, 162]]], "#b0a090"),
    "comet": ([[0, [146, 168, 190]], [0.5, [202, 220, 236]], [1, [238, 246, 252]]], "#bcd8f0"),
}


def fetch(query, slug):
    os.makedirs(SNAP_DIR, exist_ok=True)
    path = os.path.join(SNAP_DIR, f"{slug}.json")
    if os.path.exists(path):
        return json.load(open(path))
    url = API + "?" + urllib.parse.urlencode({"sstr": query, "phys-par": "true"})
    req = urllib.request.Request(url, headers={"User-Agent": "sta.rs-importer/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.load(resp)
    with open(path, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write("\n")
    return data


def elem(orbit, name):
    for e in orbit.get("elements", []):
        if e.get("name") == name:
            try:
                return float(e["value"])
            except (TypeError, ValueError):
                return None
    return None


def phys(phys_par, name):
    for p in phys_par or []:
        if p.get("name") == name:
            return p
    return None


def first_float(s):
    if s is None:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?(?:e[+-]?\d+)?", str(s))
    return float(m.group(0)) if m else None


def prop(bid, q, v, u, oid):
    return {"entityId": bid, "quantity": q, "value": v, "unit": u, "sourceId": oid}


def main():
    created = skipped = 0
    for query, bid, display, kind, pal_key in OBJECTS:
        out_path = os.path.join(OUT_DIR, bid, f"{bid}.json")
        if os.path.exists(out_path):
            print(f"exists {bid}, skip")
            continue
        data = fetch(query, bid)
        obj = data.get("object") or {}
        orbit = data.get("orbit") or {}
        epoch = first_float(orbit.get("epoch"))
        el = {k: elem(orbit, k) for k in ("a", "e", "i", "om", "w", "ma", "per")}
        if epoch is None or any(el[k] is None for k in ("a", "e", "i", "om", "w", "ma")):
            print(f"skip {bid}: incomplete elements (code={data.get('code')})")
            skipped += 1
            continue
        if el["e"] >= 1.0:
            print(f"skip {bid}: hyperbolic e={el['e']} (elliptical propagator)")
            skipped += 1
            continue
        phys_par = data.get("phys_par", [])
        diameter = phys(phys_par, "diameter")
        rad_km = round(first_float(diameter["value"]) / 2, 2) if diameter else None
        props = []
        oid = f"obs-{bid}"
        if rad_km:
            props.append(prop(bid, "radius_km", rad_km, "km", oid))
        gm = phys(phys_par, "GM")
        mass = None
        if gm:
            gm_val = first_float(gm["value"])  # km^3/s^2
            if gm_val:
                mass = gm_val * 1e9 / G_KG
                props.append(prop(bid, "mass_kg", mass, "kg", oid))
        dens = phys(phys_par, "density")
        if dens and first_float(dens["value"]):
            props.append(prop(bid, "density_g_cm3", first_float(dens["value"]), "g/cm3", oid))
        elif mass and rad_km:
            dens_est = mass / (4.18879 * (rad_km * 1000) ** 3) / 1000
            props.append(prop(bid, "density_g_cm3", round(dens_est, 3), "g/cm3", oid))
        rot = phys(phys_par, "rot_per")
        if rot and first_float(rot["value"]):
            props.append(prop(bid, "rotation_hours", first_float(rot["value"]), "h", oid))
        period = el["per"] or (el["a"] ** 1.5 * 365.256)
        props.append(prop(bid, "orbital_period_days", round(period, 4), "d", oid))

        orbit_class = (obj.get("orbit_class") or {}).get("name", "")
        fullname = obj.get("fullname", display)
        des = obj.get("des", query)
        palette, color = PALETTES[pal_key]
        note_bits = [
            f"JPL Small-Body Database snapshot (tempdata/research/sbdb/{bid}.json, fetched 2026-12-15): "
            f"osculating heliocentric ecliptic J2000 elements at epoch JD {epoch:g} "
            f"(a={el['a']:g} AU, e={el['e']:g}, i={el['i']:g} deg). Two-body Kepler propagation; "
            "non-gravitational forces and planetary perturbations are not modelled."
        ]
        if diameter:
            note_bits.append(f"Diameter {diameter['value']} km ({diameter.get('ref', 'SBDB phys_par')}); radius is diameter/2.")
        if mass:
            note_bits.append(f"Mass from GM = {gm['value']} km^3/s^2.")
        obs = {
            "id": oid, "source": "jpl-sbdb", "sourceId": str(des), "entityId": bid,
            "epochJd": epoch, "epochLabel": f"JD {epoch:g}", "timescale": "TT",
            "frame": "heliocentric ecliptic J2000 (SBDB osculating elements)",
            "note": " ".join(note_bits),
        }
        comp_bits = {
            "comet": "Icy nucleus (water ice, dust, organic material); coma and tail grow near perihelion (activity modelled in the renderer, not in the orbit).",
            "icy": "Icy/rocky trans-Neptunian body; bulk composition from SBDB phys_par where measured.",
            "rocky": "Rocky/metallic minor planet; surface appearance procedural (no resolved surface maps in catalogue).",
        }
        desc = (f"{display}" + (f" — {orbit_class}" if orbit_class else "") +
                f". Orbit: a={el['a']:.4g} AU, e={el['e']:.4g}, i={el['i']:.3g}°, period {period:.4g} d. " +
                (f"Mean radius {rad_km:g} km. " if rad_km else "Radius unmeasured. ") +
                "Osculating elements at the SBDB epoch above, propagated as a two-body Kepler orbit.")
        if kind == "comet":
            desc += " Coma/tail rendering scales with heliocentric distance (activity), the orbit is purely gravitational."
        entity = {
            "id": bid, "name": display, "kind": kind, "parentId": "sun",
            "systemId": "solar-system",
            "aliases": [a for a in {fullname, des} if a and a != display],
            "color": color, "texture": bid, "atmosphere": None, "rings": None,
            "clouds": False,
            "appearance": {
                "kind": "surface", "palette": palette,
                "features": {"craters": {"count": 90 if kind == "asteroid" else 18, "maxR": 6, "alpha": 0.35 if kind == "asteroid" else 0.15}},
                "material": {"roughness": 0.85 if kind == "asteroid" else 0.55, "bumpScale": 0.03},
            },
            "description": desc,
            "composition": comp_bits[pal_key],
        }
        model = {
            "entityId": bid, "kind": "osculating", "epochJd": epoch, "timescale": "TT",
            "params": {"epochJD": epoch, "a": el["a"], "e": el["e"], "i": el["i"],
                       "om": el["om"], "w": el["w"], "ma": el["ma"]},
            "fittedFrom": [oid],
        }
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w") as f:
            json.dump({"observations": [obs], "entity": entity, "properties": props,
                       "models": [model]}, f, indent=1, ensure_ascii=False)
            f.write("\n")
        created += 1
        print(f"created {bid} ({kind}) a={el['a']:g} e={el['e']:g} r={rad_km}")
    print(f"done: created={created} skipped={skipped}")


if __name__ == "__main__":
    main()
