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
    el = body.get("elements") or {}
    if bid == "sun":
        model = {"entityId": bid, "kind": "fixed", "epochJd": 2451545.0,
                 "timescale": "TT", "params": {}, "fittedFrom": [obs["id"]]}
    elif el.get("kind") == "jpl2000":
        params = {k: el[k] for k in ("a", "e", "i", "l", "varpi", "omega", "rates")}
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
    print(f"wrote {len(bodies)} per-body JSON files under {out_root}/")


if __name__ == "__main__":
    main()
