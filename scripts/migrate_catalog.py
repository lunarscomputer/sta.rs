#!/usr/bin/env python3
"""One-off migration: legacy web/js/data.js BODIES -> layered catalogue sources.

Input:  a JSON dump of the legacy BODIES array (produced by importing
        data.js in a browser and stringifying BODIES/WASM_ORDER).
Output: catalog/sources/solar-system.json with separate
        observations / entities / properties / models layers.

Usage: python3 scripts/migrate_catalog.py <bodies-dump.json> <out.json>
The dump is a historical artefact of the migration; the generated
source JSON is the living catalogue from this point on.
"""
import json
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


def main():
    src_path, out_path = sys.argv[1], sys.argv[2]
    bodies = json.load(open(src_path))["bodies"]

    observations, entities, properties, models = [], [], [], []
    for body in bodies:
        bid = body["id"]
        obs = observation_for(body)
        observations.append(obs)

        entities.append({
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
        })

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
        if body["id"] == "sun":
            models.append({"entityId": bid, "kind": "fixed", "epochJd": 2451545.0,
                           "timescale": "TT", "params": {}, "fittedFrom": [obs["id"]]})
        elif el.get("kind") == "jpl2000":
            params = {k: el[k] for k in ("a", "e", "i", "l", "varpi", "omega", "rates")}
            models.append({"entityId": bid, "kind": "jpl2000", "epochJd": 2451545.0,
                           "timescale": "TT", "params": params, "fittedFrom": [obs["id"]]})
        elif el.get("kind") == "osculating":
            params = {k: el[k] for k in ("epochJD", "a", "e", "i", "om", "w", "ma")}
            models.append({"entityId": bid, "kind": "osculating", "epochJd": el["epochJD"],
                           "timescale": "TDB", "params": params, "fittedFrom": [obs["id"]]})
        elif body.get("moonOrbit"):
            mo = body["moonOrbit"]
            params = {"distanceKm": mo["distanceKm"], "periodDays": mo["periodDays"],
                      "inclinationDeg": mo["inclinationDeg"], "phaseDeg": mo["phaseDeg"],
                      "epochJd": mo["epochJD"]}
            models.append({"entityId": bid, "kind": "circular_orbit", "epochJd": mo["epochJD"],
                           "timescale": "TT", "params": params, "fittedFrom": [obs["id"]]})
        else:
            raise SystemExit(f"no model derivation for body {bid!r}")

    out = {
        "schemaVersion": 1,
        "observations": observations,
        "entities": entities,
        "properties": properties,
        "models": models,
    }
    with open(out_path, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print(f"wrote {out_path}: {len(entities)} entities, {len(observations)} observations, "
          f"{len(properties)} properties, {len(models)} models")


if __name__ == "__main__":
    main()
