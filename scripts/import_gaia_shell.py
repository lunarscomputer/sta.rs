#!/usr/bin/env python3
"""Import the Gaia DR3 real-star shell within 81 ly (parallax > 40 mas).

Sources with measured Teff + radius in gaiadr3.astrophysical_parameters
(2,254 of 5,323 sources with parallax > 40 mas; the rest lack
astrophysical parameters and are not imported — no invented data).
Each source becomes its own single-star system root placed by
fixed_offset at its J2000-propagated (from Gaia epoch J2016.0, using
its proper motion) RA/Dec + parallax distance. Sources already
catalogued (named systems <=20 ly, matched by sky position against
the compiled catalogue) are skipped. Multiplicity unresolved by Gaia
is stated in each description — one Gaia source may be an unresolved
multiple system.

Snapshot: tempdata/research/gaia_81ly.csv (TAP query in the commit).
Usage: python3 scripts/import_gaia_shell.py
"""
import csv
import json
import math
import os

AU_KM = 149597870.7
LY_AU = 299792.458 * 365.25 * 86400 / AU_KM
PC_LY = 3.26156
RSUN_KM = 695700.0
BASE = "data/milkyway"
CSV_PATH = "tempdata/research/gaia_81ly.csv"


def ecliptic_au(ra_deg, dec_deg, dist_ly):
    d = dist_ly * LY_AU
    ra, dec = math.radians(ra_deg), math.radians(dec_deg)
    eq = [d * math.cos(dec) * math.cos(ra), d * math.cos(dec) * math.sin(ra), d * math.sin(dec)]
    eps = math.radians(23.439281)
    return [eq[0], eq[1] * math.cos(eps) - eq[2] * math.sin(eps),
            eq[1] * math.sin(eps) + eq[2] * math.cos(eps)]


def radec_from_position_au(p):
    """Ecliptic AU [x,y,z] -> (ra_deg, dec_deg) equatorial."""
    eps = math.radians(23.439281)
    eq = [p[0], p[1] * math.cos(eps) + p[2] * math.sin(eps),
          -p[1] * math.sin(eps) + p[2] * math.cos(eps)]
    r = math.sqrt(sum(v * v for v in eq))
    return math.degrees(math.atan2(eq[1], eq[0])) % 360.0, math.degrees(math.asin(eq[2] / r))


def existing_star_radecs():
    """Sky positions of already-catalogued stars (from compiled catalog)."""
    cat = json.load(open("web/catalog.json"))["bodies"]
    by_id = {b["id"]: b for b in cat}
    out = []
    for b in cat:
        if b.get("type") != "Star" or b["id"] == "sun":
            continue
        # Position of the star's system root (barycentre or own offset).
        cur = b
        while cur.get("parentId") and by_id.get(cur["parentId"]):
            cur = by_id[cur["parentId"]]
        pos = cur.get("positionAu")
        if pos:
            out.append(radec_from_position_au(pos))
    return out


def sep_arcsec(ra1, dec1, ra2, dec2):
    dra = (ra1 - ra2 + 540) % 360 - 180
    return math.hypot(dra * math.cos(math.radians(dec1)), dec1 - dec2) * 3600


def main():
    existing = existing_star_radecs()
    print(f"existing catalogued star positions: {len(existing)}")
    created = skipped_known = skipped_exists = 0
    for r in csv.DictReader(open(CSV_PATH)):
        sid_source = r["source_id"]
        bid = f"gaia-{sid_source}"
        out_path = os.path.join(BASE, bid, bid, f"{bid}.json")
        if os.path.exists(out_path):
            skipped_exists += 1
            continue
        try:
            ra24 = float(r["ra"]); dec24 = float(r["dec"])
            parallax = float(r["parallax"])
            pmra = float(r["pmra"]) if r.get("pmra") else 0.0
            pmdec = float(r["pmdec"]) if r.get("pmdec") else 0.0
            teff = float(r["teff_gspphot"]); radius_rsun = float(r["radius_gspphot"])
            gmag = float(r["phot_g_mean_mag"]) if r.get("phot_g_mean_mag") else None
        except (TypeError, ValueError):
            continue
        # Propagate Gaia epoch J2016.0 position back to J2000.
        years = 16.0
        dec2000 = dec24 - pmdec * years / 3.6e6
        cosd = math.cos(math.radians(dec24)) or 1e-9
        ra2000 = (ra24 - pmra * years / 3.6e6 / cosd) % 360.0
        if any(sep_arcsec(ra2000, dec2000, er, ed) < 90 for er, ed in existing):
            skipped_known += 1
            continue
        dist_pc = 1000.0 / parallax
        dist_ly = dist_pc * PC_LY
        pos_au = ecliptic_au(ra2000, dec2000, dist_ly)
        oid = f"obs-{bid}"
        obs = {
            "id": oid, "source": "gaia-dr3", "sourceId": sid_source, "entityId": bid,
            "epochJd": 2457389.0, "epochLabel": "J2016.0 (Gaia DR3)", "timescale": "TT",
            "frame": "barycentric ICRS",
            "note": (f"Gaia DR3 source {sid_source}: parallax {parallax:.3f} mas "
                     f"(distance {dist_ly:.2f} ly), Teff {teff:.0f} K and radius "
                     f"{radius_rsun:g} Rsun from gaiadr3.astrophysical_parameters (GSP-Phot), "
                     f"G magnitude {gmag}. Position propagated J2016.0 -> J2000.0 with the "
                     f"source proper motion. Gaia source may be an unresolved multiple system."),
        }
        props = [
            {"entityId": bid, "quantity": "radius_km", "value": round(radius_rsun * RSUN_KM, 1), "unit": "km", "sourceId": oid},
            {"entityId": bid, "quantity": "effective_temp_k", "value": round(teff), "unit": "K", "sourceId": oid},
        ]
        entity = {
            "id": bid, "name": f"Gaia DR3 {sid_source}", "kind": "star", "parentId": None,
            "systemId": bid, "aliases": [], "color": "#ffb84d", "texture": bid,
            "atmosphere": None, "rings": None, "clouds": False,
            "appearance": {"kind": "star"},
            "description": (f"Gaia DR3 source {sid_source}, a real star {dist_ly:.1f} ly away "
                            f"(parallax {parallax:.2f} mas) with measured radius "
                            f"{radius_rsun:g} Rsun and Teff {teff:.0f} K. Single Gaia source; "
                            f"multiplicity unresolved at Gaia resolution."),
            "composition": "Hydrogen/helium plasma (main-sequence star, temperature from Gaia GSP-Phot).",
        }
        model = {
            "entityId": bid, "kind": "fixed_offset", "epochJd": 2457389.0, "timescale": "TT",
            "params": {"positionAu": pos_au}, "fittedFrom": [oid],
        }
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w") as f:
            json.dump({"observations": [obs], "entity": entity, "properties": props,
                       "models": [model]}, f, indent=1, ensure_ascii=False)
            f.write("\n")
        created += 1
    print(f"created={created} skipped_known={skipped_known} skipped_exists={skipped_exists}")


if __name__ == "__main__":
    main()
