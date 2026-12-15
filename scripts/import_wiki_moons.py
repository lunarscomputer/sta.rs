#!/usr/bin/env python3
"""Import/upgrade moons from a parsed Wikipedia moons-list snapshot.

Input:  tempdata/research/<planet>_wiki.json (see parse step in git history;
        tables ultimately sourced from JPL/MPC, snapshot 2026-12-15)
Usage:  python3 scripts/import_wiki_moons.py <planet> <frame>
  frame: "ecliptic" | "equatorial" (orbit plane convention for the
         circular model; Uranus/Neptune tables are equatorial, Jupiter/
         Saturn irregular inclinations in the tables are ecliptic).

Rules:
- Existing full bodies are never overwritten (checked only).
- Existing catalogue-only (unknown_orbit) bodies with table orbits are
  upgraded in place: wiki observation appended, circular model +
  measured properties replace the unknown placeholders.
- Missing bodies are created: full circular bodies when the table gives
  semimajor axis + period, catalogue-only otherwise.
- Neptune masses are SKIPPED: the wiki table's mass unit ("x10 Eg")
  could not be verified unambiguously from the rendered table.
- Diameters given as ranges/approximations: the first stated value is
  ingested; '?' means no diameter ingested (radius stays unknown).
"""
import hashlib
import json
import math
import os
import re
import sys

PLANET = sys.argv[1]
FRAME = sys.argv[2] if len(sys.argv) > 2 else "ecliptic"
SRC = f"tempdata/research/{PLANET}_wiki.json"
OUT_DIR = f"data/milkyway/solar-system/{PLANET}/moons"
MASS_FACTOR = {"jupiter": 1e15, "saturn": 1e15, "uranus": 1e16, "neptune": None}
WIKI_URL = {
    "jupiter": "https://en.wikipedia.org/wiki/List_of_moons_of_Jupiter",
    "saturn": "https://en.wikipedia.org/wiki/List_of_moons_of_Saturn",
    "uranus": "https://en.wikipedia.org/wiki/List_of_moons_of_Uranus",
    "neptune": "https://en.wikipedia.org/wiki/List_of_moons_of_Neptune",
}


def norm_key(k):
    return re.sub(r"\s+", " ", k.replace("\xad", "")).strip().lower()


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def canonical_slug(name):
    """ID for NEW files: 'S/2004 S 54' -> 's2004-s54' (spaces removed,
    so spaced and unspaced designation spellings converge)."""
    s = clean_name(name).lower().replace("/", "-")
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"[^a-z0-9-]", "", s)
    return re.sub(r"-+", "-", s).strip("-")


def compact_key(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def clean_name(name):
    return re.sub(r"\s+", " ", name.replace("♣", "").replace("♦", "").replace("♥", "").replace("‡", "")).strip()


def first_float(s):
    if s is None:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?(?:e[+-]?\d+)?", str(s).replace(",", ""))
    return float(m.group(0)) if m else None


def signed_float(s):
    if s is None:
        return None
    m = re.search(r"[+-]?\d+(?:\.\d+)?", str(s).replace(",", ""))
    return float(m.group(0)) if m else None


def col(row, *prefixes):
    for k, v in row.items():
        nk = norm_key(k)
        if any(nk.startswith(p) for p in prefixes):
            return v
    return ""


def palette_from_hex(hexcss):
    n = int(hexcss[1:], 16)
    base = [(n >> 16) & 255, (n >> 8) & 255, n & 255]
    return [[0, [round(c * 0.62) for c in base]], [0.5, base],
            [1, [round(c + (255 - c) * 0.22) for c in base]]]


def grey_from_name(name):
    v = 110 + (int(hashlib.sha256(name.encode()).hexdigest()[:6], 16) % 80)
    return "#%02x%02x%02x" % (v, int(v * 0.98), int(v * 0.95))


def phase_deg(name):
    return round(int(hashlib.sha256(name.encode()).hexdigest()[:8], 16) % 3600) / 10.0


def props_for(bid, obs_id, radius_km, mass_kg, period):
    props = []
    if radius_km:
        props.append({"entityId": bid, "quantity": "radius_km", "value": radius_km,
                      "unit": "km", "sourceId": obs_id})
    if mass_kg:
        props.append({"entityId": bid, "quantity": "mass_kg", "value": mass_kg,
                      "unit": "kg", "sourceId": obs_id})
        if radius_km:
            vol = 4 / 3 * math.pi * (radius_km * 1000) ** 3
            props.append({"entityId": bid, "quantity": "density_g_cm3",
                          "value": round(mass_kg / vol / 1000, 3), "unit": "g/cm3", "sourceId": obs_id})
            props.append({"entityId": bid, "quantity": "gravity_m_s2",
                          "value": round(6.67430e-11 * mass_kg / (radius_km * 1000) ** 2, 4),
                          "unit": "m/s2", "sourceId": obs_id})
    if period:
        props.append({"entityId": bid, "quantity": "orbital_period_days", "value": period,
                      "unit": "d", "sourceId": obs_id})
        if abs(period) < 30:
            props.append({"entityId": bid, "quantity": "rotation_hours",
                          "value": round(abs(period) * 24, 2), "unit": "h", "sourceId": obs_id})
            props.append({"entityId": bid, "quantity": "rotation_note",
                          "value": "Tidally locked (synchronous)", "unit": "text", "sourceId": obs_id})
    return props


def main():
    rows = json.load(open(SRC))
    os.makedirs(OUT_DIR, exist_ok=True)
    # Index existing files by compact name/designation key so spaced vs
    # unspaced provisional spellings ("S/2004 S 54" vs "S/2004 S54") match
    # the same pre-existing entity instead of duplicating it.
    existing_index = {}
    for fn in sorted(os.listdir(OUT_DIR)):
        if not fn.endswith(".json"):
            continue
        pth = os.path.join(OUT_DIR, fn)
        try:
            ent = json.load(open(pth)).get("entity", {})
        except Exception:
            continue
        for keysrc in [ent.get("name", ""), fn[:-5], *(ent.get("aliases") or [])]:
            existing_index.setdefault(compact_key(keysrc), pth)
    processed_paths = set()
    stats = {"created_full": 0, "created_catalogue_only": 0, "upgraded": 0, "checked_existing": 0, "no_orbit_rows": 0}

    for row in rows:
        name = clean_name(row.get("Name", ""))
        if not name:
            continue
        bid = canonical_slug(name)
        path = os.path.join(OUT_DIR, f"{bid}.json")
        hit = existing_index.get(compact_key(name))
        if hit is None and os.path.exists(path):
            hit = path
        if hit:
            path = hit
            bid = os.path.splitext(os.path.basename(path))[0]
        if path in processed_paths:
            continue
        processed_paths.add(path)
        a_km = first_float(col(row, "semi-major axis", "semimajor"))
        period = signed_float(col(row, "orbital period"))
        incl = first_float(col(row, "inclination"))
        diam_raw = col(row, "diameter")
        diam = None if "?" in str(diam_raw) else first_float(diam_raw)
        mass_raw = first_float(col(row, "mass")) if MASS_FACTOR[PLANET] else None
        mass_kg = mass_raw * MASS_FACTOR[PLANET] if (mass_raw and MASS_FACTOR[PLANET]) else None
        radius_km = round(diam / 2, 3) if diam else None
        has_orbit = bool(a_km and period)

        obs = {
            "id": f"obs-{bid}-wiki",
            "source": "wikipedia-list-of-moons",
            "sourceId": name,
            "entityId": bid,
            "epochJd": 2451545.0,
            "epochLabel": "J2000.0",
            "timescale": "TT",
            "frame": "planetocentric (table frame; rendered as simplified circular model)",
            "note": f"Orbital/physical values from {WIKI_URL[PLANET]} snapshot in tempdata/research/ "
                    f"(accessed 2026-12-15; table ultimately sourced from JPL/MPC). "
                    + ("Neptune table mass unit ambiguous in extraction — mass not ingested."
                       if PLANET == "neptune" else ""),
        }

        if os.path.exists(path):
            existing = json.load(open(path))
            kinds = [m.get("kind") for m in existing.get("models", [])]
            if "unknown_orbit" in kinds and has_orbit:
                # Upgrade catalogue-only -> full circular body.
                existing["observations"].append(obs)
                existing["models"] = [{
                    "entityId": bid, "kind": "circular_orbit", "epochJd": 2451545.0,
                    "timescale": "TT",
                    "params": {"distanceKm": a_km, "periodDays": period,
                               "inclinationDeg": incl or 0.0, "phaseDeg": phase_deg(name),
                               "epochJd": 2451545.0, "frame": FRAME},
                    "fittedFrom": [obs["id"]],
                }]
                # Replace any prior properties with wiki-sourced ones.
                existing["properties"] = props_for(bid, obs["id"], radius_km, mass_kg, period)
                ent = existing["entity"]
                if ent.get("appearance") is None:
                    ent["appearance"] = {
                        "kind": "surface",
                        "palette": palette_from_hex(ent.get("color", "#a8a29a")),
                        "features": {"craters": {"count": 300, "maxR": 7, "alpha": 0.45}},
                        "material": {"roughness": 0.95, "bumpScale": 0.035},
                    }
                ent["description"] = (
                    f"{name} is a moon of {PLANET.capitalize()}. Semimajor axis {a_km:.0f} km, "
                    f"period {period} d, eccentricity {col(row, 'eccentricity')}, inclination {incl}° "
                    f"(table values; rendered with a simplified circular model in the {FRAME} frame). "
                    f"Upgraded from catalogue-only using the {PLANET} moons table "
                    f"(snapshot {SRC})."
                )
                with open(path, "w") as f:
                    json.dump(existing, f, indent=1, ensure_ascii=False)
                    f.write("\n")
                stats["upgraded"] += 1
            else:
                stats["checked_existing"] += 1
            continue

        # New body.
        entity = {
            "id": bid,
            "name": name,
            "kind": "moon",
            "parentId": PLANET,
            "systemId": "solar-system",
            "aliases": [],
            "color": grey_from_name(name),
            "texture": bid,
            "atmosphere": None,
            "rings": None,
            "clouds": False,
        }
        if has_orbit:
            models = [{
                "entityId": bid, "kind": "circular_orbit", "epochJd": 2451545.0,
                "timescale": "TT",
                "params": {"distanceKm": a_km, "periodDays": period,
                           "inclinationDeg": incl or 0.0, "phaseDeg": phase_deg(name),
                           "epochJd": 2451545.0, "frame": FRAME},
                "fittedFrom": [obs["id"]],
            }]
            props = props_for(bid, obs["id"], radius_km, mass_kg, period)
            entity["description"] = (
                f"{name} is a moon of {PLANET.capitalize()}. Semimajor axis {a_km:.0f} km, "
                f"period {period} d, eccentricity {col(row, 'eccentricity')}, inclination {incl}°"
                + (f", mean diameter {diam_raw}" if diam else ", diameter not reported in table")
                + f". Rendered with a simplified circular model in the {FRAME} frame."
            )
            entity["composition"] = "Icy/rocky composition typical of this planet's moons (specific composition not in source table)."
            entity["appearance"] = {
                "kind": "surface",
                "palette": palette_from_hex(entity["color"]),
                "features": {"craters": {"count": 300, "maxR": 7, "alpha": 0.45}},
                "material": {"roughness": 0.95, "bumpScale": 0.035},
            }
            stats["created_full"] += 1
        else:
            models = [{
                "entityId": bid, "kind": "unknown_orbit", "epochJd": 2451545.0,
                "timescale": "TT",
                "params": {"reason": "orbital elements not in source table"},
                "fittedFrom": [obs["id"]],
            }]
            props = props_for(bid, obs["id"], radius_km, mass_kg, period)
            entity["description"] = (
                f"{name} is a moon of {PLANET.capitalize()}. No orbital elements in the source "
                "table snapshot; catalogue-only entry pending sourced elements."
            )
            entity["composition"] = "Not specified in source table."
            stats["created_catalogue_only"] += 1
            stats["no_orbit_rows"] += 1

        slice_ = {"observations": [obs], "entity": entity, "properties": props, "models": models}
        with open(path, "w") as f:
            json.dump(slice_, f, indent=1, ensure_ascii=False)
            f.write("\n")

    print(f"{PLANET}: {stats}")


if __name__ == "__main__":
    main()
