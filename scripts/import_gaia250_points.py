#!/usr/bin/env python3
"""Build the <=250 ly Gaia point shell (real measured stars as points).

TAP snapshot: tempdata/research/gaia_250ly.csv (parallax > 13.05 mas,
Teff + radius measured; 38,046 sources). Sources already catalogued
as entities (named systems <=20 ly and the 81 ly entity shell,
matched by sky position) are excluded to avoid double-rendering.

Output: web/gaia250.json — compact columns (source_id, world position
in AU three-coords rounded to 1 AU, Teff K, radius Rsun). These are
REAL stars (Gaia-measured positions/temperatures/radii) rendered as
points; they are not individual catalogue entities (fly-to catalogue
covers <=81 ly) — the honest tiering is documented in README.

Usage: python3 scripts/import_gaia250_points.py
"""
import csv
import json
import math
import os

AU_KM = 149597870.7
LY_AU = 299792.458 * 365.25 * 86400 / AU_KM
PC_LY = 3.26156


def ecliptic_three(ra_deg, dec_deg, dist_ly):
    d = dist_ly * LY_AU
    ra, dec = math.radians(ra_deg), math.radians(dec_deg)
    eq = [d * math.cos(dec) * math.cos(ra), d * math.cos(dec) * math.sin(ra), d * math.sin(dec)]
    eps = math.radians(23.439281)
    ecl = [eq[0], eq[1] * math.cos(eps) - eq[2] * math.sin(eps),
           eq[1] * math.sin(eps) + eq[2] * math.cos(eps)]
    return [round(ecl[0]), round(ecl[2]), round(-ecl[1])]  # three coords (x, z, -y)


def radec_from_position_au(p):
    eps = math.radians(23.439281)
    eq = [p[0], p[1] * math.cos(eps) + p[2] * math.sin(eps),
          -p[1] * math.sin(eps) + p[2] * math.cos(eps)]
    r = math.sqrt(sum(v * v for v in eq))
    return math.degrees(math.atan2(eq[1], eq[0])) % 360.0, math.degrees(math.asin(eq[2] / r))


def sep_arcsec(ra1, dec1, ra2, dec2):
    dra = (ra1 - ra2 + 540) % 360 - 180
    return math.hypot(dra * math.cos(math.radians(dec1)), dec1 - dec2) * 3600


def existing_star_radecs():
    cat = json.load(open("web/catalog.json"))["bodies"]
    by_id = {b["id"]: b for b in cat}
    out = []
    for b in cat:
        if b.get("type") != "Star" or b["id"] == "sun":
            continue
        cur = b
        while cur.get("parentId") and by_id.get(cur["parentId"]):
            cur = by_id[cur["parentId"]]
        if cur.get("positionAu"):
            out.append(radec_from_position_au(cur["positionAu"]))
    return out


def main():
    existing = existing_star_radecs()
    srcs, pos, teff, rad = [], [], [], []
    skipped = 0
    for r in csv.DictReader(open("tempdata/research/gaia_250ly.csv")):
        try:
            ra24 = float(r["ra"]); dec24 = float(r["dec"])
            parallax = float(r["parallax"])
            pmra = float(r["pmra"]) if r.get("pmra") else 0.0
            pmdec = float(r["pmdec"]) if r.get("pmdec") else 0.0
            t = float(r["teff_gspphot"]); rr = float(r["radius_gspphot"])
            if parallax > 40.0:
                continue  # inside the <=81 ly entity shell: handled there (or named systems)
            dec2000 = dec24 - pmdec * 16.0 / 3.6e6
            cosd = math.cos(math.radians(dec24)) or 1e-9
            ra2000 = (ra24 - pmra * 16.0 / 3.6e6 / cosd) % 360.0
            if any(sep_arcsec(ra2000, dec2000, er, ed) < 90 for er, ed in existing):
                skipped += 1
                continue
            dist_ly = (1000.0 / parallax) * PC_LY
            srcs.append(r["source_id"])
            pos.extend(ecliptic_three(ra2000, dec2000, dist_ly))
            teff.append(round(t))
            rad.append(round(rr, 4))
        except (TypeError, ValueError):
            continue
    out = {"count": len(srcs), "src": srcs, "pos": pos, "teff": teff, "rad": rad}
    with open("web/gaia250.json", "w") as f:
        json.dump(out, f, separators=(",", ":"))
        f.write("\n")
    print(f"wrote web/gaia250.json: {len(srcs)} points (skipped {skipped} already-catalogued, "
          f"{os.path.getsize('web/gaia250.json')/1e6:.2f} MB)")


if __name__ == "__main__":
    main()
