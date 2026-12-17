#!/usr/bin/env python3
"""Convert the Gaia 1 kpc TAP snapshot to a compact binary point cloud.

Input:  tempdata/research/gaia_1kpc.csv
        (parallax 1-13.05 mas => 250 ly-1 kpc band, phot_g_mean_mag < 12;
         fetched as one async TAP job — see README/commit for the query)
Output: web/gaia1kpc.bin
        Header: magic b"GAIA1KPC" + uint32 count (little-endian).
        Per point (16 bytes): float32 x,y,z world position in AU
        (three.js coords, J2000-propagated), uint8 r,g,b colour from
        BP-RP, uint8 absolute-G-magnitude bucket ((abs_mag+10)*10).
These are REAL Gaia-measured stars rendered as points (fly-to entity
catalogue covers <=81 ly; points tier 81 ly-1 kpc). Colours are a
BP-RP ramp approximation, documented in the commit/README.

Usage: python3 scripts/import_gaia1kpc_points.py
"""
import csv
import math
import struct
import sys

AU_KM = 149597870.7
LY_AU = 299792.458 * 365.25 * 86400 / AU_KM
PC_LY = 3.26156
IN_PATH = "tempdata/research/gaia_1kpc.csv"
OUT_PATH = "web/gaia1kpc.bin"


def bp_rp_color(bp_rp):
    """Piecewise ramp: blue-white (hot) -> white -> orange -> red."""
    if bp_rp is None:
        return (235, 238, 245)
    t = max(0.0, min(1.0, (bp_rp + 0.5) / 3.5))  # 0 blue .. 1 red
    stops = [(0.0, (165, 190, 255)), (0.35, (240, 244, 255)),
             (0.62, (255, 226, 170)), (0.82, (255, 166, 92)), (1.0, (255, 110, 70))]
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if t <= t1:
            f = (t - t0) / max(t1 - t0, 1e-9)
            return tuple(round(c0[i] + (c1[i] - c0[i]) * f) for i in range(3))
    return stops[-1][1]


def main():
    rows = 0
    seen_src = set()
    with open(IN_PATH, newline="") as fin, open(OUT_PATH, "wb") as fout:
        reader = csv.DictReader(fin)
        # First pass count via seeking is avoided: write to temp buffer list of packed records is
        # 1.86M * 16B = 30MB max — hold in memory list then write header+records.
        records = []
        for r in reader:
            # Dedupe by source_id: resumed band fetches can overlap ranges.
            if r.get("source_id") in seen_src:
                continue
            seen_src.add(r.get("source_id"))
            try:
                ra24 = float(r["ra"]); dec24 = float(r["dec"])
                parallax = float(r["parallax"])
                pmra = float(r["pmra"]) if r.get("pmra") else 0.0
                pmdec = float(r["pmdec"]) if r.get("pmdec") else 0.0
                gmag = float(r["phot_g_mean_mag"]) if r.get("phot_g_mean_mag") else None
                bprp = float(r["bp_rp"]) if r.get("bp_rp") else None
            except (TypeError, ValueError):
                continue
            if parallax <= 1.0 or parallax > 13.05:
                continue
            dec2000 = dec24 - pmdec * 16.0 / 3.6e6
            cosd = math.cos(math.radians(dec24)) or 1e-9
            ra2000 = (ra24 - pmra * 16.0 / 3.6e6 / cosd) % 360.0
            dist_pc = 1000.0 / parallax
            dist_au = dist_pc * PC_LY * LY_AU
            ra, dec = math.radians(ra2000), math.radians(dec2000)
            eq = [dist_au * math.cos(dec) * math.cos(ra), dist_au * math.cos(dec) * math.sin(ra), dist_au * math.sin(dec)]
            eps = math.radians(23.439281)
            ecl = [eq[0], eq[1] * math.cos(eps) - eq[2] * math.sin(eps),
                   eq[1] * math.sin(eps) + eq[2] * math.cos(eps)]
            x, y, z = ecl[0], ecl[2], -ecl[1]  # three coords
            cr, cg, cb = bp_rp_color(bprp)
            if gmag is not None:
                abs_mag = gmag - 5.0 * math.log10(max(dist_pc, 1e-6) / 10.0)
            else:
                abs_mag = 5.0
            bucket = max(0, min(255, round((abs_mag + 10) * 10)))
            records.append(struct.pack("<fffBBBB", x, y, z, cr, cg, cb, bucket))
            rows += 1
        fout.write(b"GAIA1KPC")
        fout.write(struct.pack("<I", rows))
        for rec in records:
            fout.write(rec)
    print(f"wrote {OUT_PATH}: {rows} points")


if __name__ == "__main__":
    main()
