#!/usr/bin/env python3
"""Import a planet's moons from a CSV catalogue into per-body JSON files.

Usage: python3 scripts/import_moons_csv.py <csv> <parent-id> [frame]
  frame: "equatorial" (moons orbit in the parent's equatorial plane;
         use for Uranus/Neptune) or "ecliptic" (default).

Rules (same honesty policy as the Saturn importer):
- Rows with semimajor axis + period + diameter -> full bodies with a
  circular-orbit model (eccentricity quoted in the description only).
- Rows without orbital elements -> catalogue-only `unknown_orbit`
  entries with no ingested radius/mass (nothing is invented).
- Non-individual rows (regime/population classes) are skipped.
- Bodies whose JSON already exists in the target moons/ directory are
  checked and reported, never overwritten.
Columns are read by header name; missing optional columns are fine.
"""
import csv
import hashlib
import json
import math
import os
import sys

CSV_PATH = sys.argv[1]
PARENT = sys.argv[2]
FRAME = sys.argv[3] if len(sys.argv) > 3 else "ecliptic"
PARENT_NAME = PARENT.capitalize()
OUT_DIR = f"data/milkyway/solar-system/{PARENT}/moons"


def slug(name):
    return "".join(ch if ch.isalnum() else "-" for ch in name.lower()).strip("-")


def parse_float(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def grey_from_name(name):
    v = 110 + (int(hashlib.sha256(name.encode()).hexdigest()[:6], 16) % 80)
    return "#%02x%02x%02x" % (v, int(v * 0.98), int(v * 0.95))


def palette_from_hex(hexcss):
    n = int(hexcss[1:], 16)
    base = [(n >> 16) & 255, (n >> 8) & 255, n & 255]
    return [[0, [round(c * 0.62) for c in base]], [0.5, base],
            [1, [round(c + (255 - c) * 0.22) for c in base]]]


def phase_deg(name):
    return round(int(hashlib.sha256(name.encode()).hexdigest()[:8], 16) % 3600) / 10.0


def main():
    rows = list(csv.DictReader(open(CSV_PATH)))
    os.makedirs(OUT_DIR, exist_ok=True)
    existing = {f[:-5] for f in os.listdir(OUT_DIR) if f.endswith(".json")}
    stats = {"full": 0, "catalogue_only": 0, "skipped": 0, "existing_checked": []}

    for row in rows:
        if (row.get("object_class") or "").strip() != "natural_satellite":
            stats["skipped"] += 1
            continue
        name = row["name"].strip()
        bid = slug(name)
        if bid in existing:
            stats["existing_checked"].append(name)
            continue

        obs = {
            "id": f"obs-{bid}",
            "source": (row.get("source") or "CSV import").strip(),
            "sourceId": (row.get("provisional_designation") or "").strip() or name,
            "entityId": bid,
            "epochJd": 2451545.0,
            "epochLabel": "J2000.0",
            "timescale": "TT",
            "frame": "planetocentric ecliptic (simplified circular model)",
            "note": f"Imported from {os.path.basename(CSV_PATH)} row '{name}'. {row.get('notes', '').strip()}",
        }
        colour = grey_from_name(name)
        entity = {
            "id": bid,
            "name": name,
            "kind": "moon",
            "parentId": PARENT,
            "systemId": "solar-system",
            "aliases": [row["provisional_designation"].strip()] if row.get("provisional_designation", "").strip() else [],
            "color": colour,
            "texture": bid,
            "atmosphere": None,
            "rings": None,
            "clouds": False,
        }
        a_km = parse_float(row.get("semimajor_axis_km"))
        period = parse_float(row.get("orbital_period_days"))
        diam = parse_float(row.get("mean_diameter_km"))
        mass = parse_float(row.get("mass_kg"))
        incl = parse_float(row.get("inclination_deg")) or 0.0
        props = []

        if a_km and period and diam:
            models = [{
                "entityId": bid, "kind": "circular_orbit", "epochJd": 2451545.0,
                "timescale": "TT",
                "params": {"distanceKm": a_km, "periodDays": period,
                           "inclinationDeg": incl, "phaseDeg": phase_deg(name),
                           "epochJd": 2451545.0, "frame": FRAME},
                "fittedFrom": [obs["id"]],
            }]
            radius_km = diam / 2
            props.append({"entityId": bid, "quantity": "radius_km", "value": radius_km,
                          "unit": "km", "sourceId": obs["id"]})
            if mass:
                props.append({"entityId": bid, "quantity": "mass_kg", "value": mass,
                              "unit": "kg", "sourceId": obs["id"]})
                vol_m3 = 4 / 3 * math.pi * (radius_km * 1000) ** 3
                props.append({"entityId": bid, "quantity": "density_g_cm3",
                              "value": round(mass / vol_m3 / 1000, 3), "unit": "g/cm3",
                              "sourceId": obs["id"]})
                props.append({"entityId": bid, "quantity": "gravity_m_s2",
                              "value": round(6.67430e-11 * mass / (radius_km * 1000) ** 2, 4),
                              "unit": "m/s2", "sourceId": obs["id"]})
            props.append({"entityId": bid, "quantity": "orbital_period_days", "value": period,
                          "unit": "d", "sourceId": obs["id"]})
            if period < 30:
                props.append({"entityId": bid, "quantity": "rotation_hours",
                              "value": round(period * 24, 2), "unit": "h", "sourceId": obs["id"]})
                props.append({"entityId": bid, "quantity": "rotation_note",
                              "value": "Tidally locked (synchronous)", "unit": "text", "sourceId": obs["id"]})
            entity["description"] = (
                f"{name} is a moon of {PARENT_NAME}. Semimajor axis "
                f"{row['semimajor_axis_km']} km, period {row['orbital_period_days']} d, "
                f"eccentricity {row.get('eccentricity', '')}, inclination {row.get('inclination_deg', '')}°, "
                f"mean diameter {row['mean_diameter_km']} km"
                + (f", mass {row['mass_kg']} kg" if (row.get("mass_kg") or "").strip() else "")
                + f". Imported from {os.path.basename(CSV_PATH)}; rendered with a simplified "
                  f"circular orbit in {PARENT_NAME}'s equatorial plane."
            )
            entity["composition"] = "Icy/rocky composition typical of this planet's moons (specific composition not in source CSV)."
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
            if row.get("catalogue_status", "").startswith("MPC"):
                desc = (f"{name} ({row['provisional_designation'].strip()}) is a moon of {PARENT_NAME} "
                        "with an MPC-confirmed provisional designation. No physical or orbital data "
                        "in the source CSV; catalogue-only entry pending sourced elements.")
            elif (row.get("catalogue_status") or "").strip() == "named":
                desc = (f"{name} is a named moon of {PARENT_NAME}. The source CSV reports no orbital "
                        "elements for this row; catalogue-only entry pending sourced elements.")
            else:
                desc = (f"{row['provisional_designation'].strip()} is a provisionally designated moon "
                        f"of {PARENT_NAME}. No physical or orbital data in the source CSV; catalogue-only entry.")
            entity["description"] = desc
            entity["composition"] = "Not specified in source CSV."
            stats["catalogue_only"] += 1

        slice_ = {"observations": [obs], "entity": entity, "properties": props, "models": models}
        with open(os.path.join(OUT_DIR, f"{bid}.json"), "w") as f:
            json.dump(slice_, f, indent=1, ensure_ascii=False)
            f.write("\n")

    print(f"{PARENT}: full={stats['full']} catalogue_only={stats['catalogue_only']} "
          f"skipped={stats['skipped']} existing_checked={stats['existing_checked']}")


if __name__ == "__main__":
    main()
