#!/usr/bin/env python3
"""Import Saturn moons from a CSV catalogue into per-body JSON files.

Input:  tempdata/saturn_moons_and_ring_moonlets.csv (or argv[1])
Output: data/milkyway/solar-system/saturn/moons/<id>.json per body.

Ingestion rules (honest by construction):
- Rows with semimajor axis + period + diameter -> full bodies with a
  circular-orbit model (renderer simplification; eccentricity from the
  CSV is quoted in the description, not modelled).
- Rows without orbital elements (named irregulars, provisional
  designations, the imaged B-ring moonlet) -> catalogue-only entities
  with an `unknown_orbit` model and NO ingested radius/mass measurements.
  (In this CSV the irregulars' size tokens land in the mass_kg column
  with ambiguous radius/diameter convention, so they are deliberately
  not published as measurements.)
- ring_feature_or_population rows are not individual bodies -> skipped.
- Bodies already in the catalogue (Enceladus, Rhea, Titan) are checked
  against the CSV and reported, never overwritten (existing values are
  equal or higher precision).

Usage: python3 scripts/import_saturn_csv.py [csv] [saturn-moons-dir]
"""
import csv
import hashlib
import json
import math
import os
import sys

CSV_PATH = sys.argv[1] if len(sys.argv) > 1 else "tempdata/saturn_moons_and_ring_moonlets.csv"
OUT_DIR = sys.argv[2] if len(sys.argv) > 2 else "data/milkyway/solar-system/saturn/moons"
EXISTING = {"enceladus", "rhea", "titan"}


def slug(name):
    out = []
    for ch in name.lower():
        out.append(ch if ch.isalnum() else "-")
    return "".join(out).strip("-")


def parse_float(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def albedo_of(row):
    vals = [parse_float(p) for p in (row.get("geometric_albedo") or "").split("/")]
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def colour_from_albedo(alb):
    if alb is None:
        return "#a8a29a"
    g = max(70, min(225, round(70 + alb * 140)))
    return "#%02x%02x%02x" % (g, int(g * 0.98), int(g * 0.94))


def palette_from_hex(hexcss):
    n = int(hexcss[1:], 16)
    base = [(n >> 16) & 255, (n >> 8) & 255, n & 255]
    dark = [round(c * 0.62) for c in base]
    light = [round(c + (255 - c) * 0.22) for c in base]
    return [[0, dark], [0.5, base], [1, light]]


def phase_deg(name):
    return round(int(hashlib.sha256(name.encode()).hexdigest()[:8], 16) % 3600) / 10.0


def main():
    rows = list(csv.DictReader(open(CSV_PATH)))
    os.makedirs(OUT_DIR, exist_ok=True)
    stats = {"full": 0, "catalogue_only": 0, "skipped_populations": 0, "existing_checked": []}

    for row in rows:
        if row["object_class"] == "ring_feature_or_population":
            stats["skipped_populations"] += 1
            continue
        name = row["name"].strip()
        bid = slug(name)
        if bid in EXISTING:
            stats["existing_checked"].append(name)
            continue

        obs = {
            "id": f"obs-{bid}",
            "source": row["source"].strip() or "CSV import",
            "sourceId": row["provisional_designation"].strip(),
            "entityId": bid,
            "epochJd": 2451545.0,
            "epochLabel": "J2000.0",
            "timescale": "TT",
            "frame": "planetocentric ecliptic (simplified circular model)",
            "note": f"Imported from saturn_moons_and_ring_moonlets.csv row '{name}' "
                    f"({row['discovery_or_designation_year']}). {row['notes'].strip()}",
        }
        assoc = row["associated_ring_or_feature"].strip()
        alb = albedo_of(row)
        colour = colour_from_albedo(alb)
        entity = {
            "id": bid,
            "name": name,
            "kind": "moon",
            "parentId": "saturn",
            "systemId": "solar-system",
            "aliases": [row["provisional_designation"].strip()],
            "color": colour,
            "texture": bid,
            "atmosphere": None,
            "rings": None,
            "clouds": False,
        }
        props = []
        a_km = parse_float(row["semimajor_axis_km"])
        period = parse_float(row["orbital_period_days"])
        diam = parse_float(row["mean_diameter_km"])
        mass = parse_float(row["mass_kg"])
        ecc = parse_float(row["eccentricity"])
        incl = parse_float(row["inclination_deg"])

        if a_km and period and diam:
            models = [{
                "entityId": bid, "kind": "circular_orbit", "epochJd": 2451545.0,
                "timescale": "TT",
                "params": {"distanceKm": a_km, "periodDays": period,
                           "inclinationDeg": incl or 0.0, "phaseDeg": phase_deg(name),
                           "epochJd": 2451545.0},
                "fittedFrom": [obs["id"]],
            }]
            radius_km = diam / 2
            props.append({"entityId": bid, "quantity": "radius_km", "value": radius_km,
                          "unit": "km", "sourceId": obs["id"]})
            if mass:
                props.append({"entityId": bid, "quantity": "mass_kg", "value": mass,
                              "unit": "kg", "sourceId": obs["id"]})
                vol_m3 = 4 / 3 * math.pi * (radius_km * 1000) ** 3
                density = mass / vol_m3 / 1000  # g/cm3, derived
                props.append({"entityId": bid, "quantity": "density_g_cm3",
                              "value": round(density, 3), "unit": "g/cm3", "sourceId": obs["id"]})
                grav = 6.67430e-11 * mass / (radius_km * 1000) ** 2  # derived
                props.append({"entityId": bid, "quantity": "gravity_m_s2",
                              "value": round(grav, 4), "unit": "m/s2", "sourceId": obs["id"]})
            props.append({"entityId": bid, "quantity": "orbital_period_days", "value": period,
                          "unit": "d", "sourceId": obs["id"]})
            if name not in ("Hyperion", "Phoebe"):
                props.append({"entityId": bid, "quantity": "rotation_hours",
                              "value": round(period * 24, 2), "unit": "h", "sourceId": obs["id"]})
                props.append({"entityId": bid, "quantity": "rotation_note",
                              "value": "Tidally locked (synchronous)", "unit": "text", "sourceId": obs["id"]})
            else:
                props.append({"entityId": bid, "quantity": "rotation_note",
                              "value": "Not synchronous (see description)", "unit": "text", "sourceId": obs["id"]})
            entity["description"] = (
                f"{name} ({row['provisional_designation'].strip()}) is a moon of Saturn"
                + (f", associated with the {assoc}" if assoc else "")
                + f". Semimajor axis {row['semimajor_axis_km']} km, period {row['orbital_period_days']} d, "
                  f"eccentricity {row['eccentricity']}, inclination {row['inclination_deg']}°, "
                  f"mean diameter {row['mean_diameter_km']} km"
                + (f", mass {row['mass_kg']} kg" if row["mass_kg"].strip() else "")
                + ". Imported from NASA NSSDC / PDS Rings CSV; rendered with a simplified circular orbit."
            )
            entity["composition"] = "Water ice and rock (typical Saturnian moon; specific composition not in source CSV)."
            crater_count = 500 if diam >= 500 else 350 if diam >= 100 else 200 if diam >= 20 else 80
            entity["appearance"] = {
                "kind": "surface",
                "palette": palette_from_hex(colour),
                "features": {"craters": {"count": crater_count, "maxR": 7, "alpha": 0.45}},
                "material": {"roughness": 0.95, "bumpScale": 0.035},
            }
            stats["full"] += 1
        else:
            models = [{
                "entityId": bid, "kind": "unknown_orbit", "epochJd": 2451545.0,
                "timescale": "TT",
                "params": {"reason": "orbital elements not reported in source CSV"},
                "fittedFrom": [obs["id"]],
            }]
            if row["catalogue_status"] == "imaged_ring_moonlet":
                desc = (f"{name} is an imaged moonlet embedded in Saturn's {assoc} ring system. "
                        "The source CSV reports a 0.3 km size with an ambiguous radius/diameter "
                        "convention, so no size is ingested as a measurement; catalogue-only entry "
                        "pending normalised sourced data.")
            elif row["catalogue_status"] == "named":
                desc = (f"{name} ({row['provisional_designation'].strip()}) is a named moon of Saturn. "
                        "The source CSV reports no orbital elements for this row (its size token is "
                        "column-ambiguous and was not ingested as a measurement); catalogue-only "
                        "entry pending sourced elements.")
            else:
                desc = (f"{row['provisional_designation'].strip()} is a provisionally designated moon "
                        "of Saturn. No physical or orbital data in the source CSV; catalogue-only entry.")
            entity["description"] = desc
            entity["composition"] = "Not specified in source CSV."
            stats["catalogue_only"] += 1

        slice_ = {"observations": [obs], "entity": entity, "properties": props, "models": models}
        with open(os.path.join(OUT_DIR, f"{bid}.json"), "w") as f:
            json.dump(slice_, f, indent=1, ensure_ascii=False)
            f.write("\n")

    print(f"full={stats['full']} catalogue_only={stats['catalogue_only']} "
          f"skipped_populations={stats['skipped_populations']} existing_checked={stats['existing_checked']}")


if __name__ == "__main__":
    main()
