#!/usr/bin/env python3
"""Fetch Gaia DR3 point-shell bands via sync TAP with adaptive parallax
slicing (each band < 60k rows, under the sync cap). Parts land in
tempdata/research/gaia_1kpc_parts/ (resumable: existing parts skipped).
Bands already fetched at 16 Dec 2026 cover parallax 1-6.5 mas.

Usage: python3 scripts/fetch_gaia_bands.py
"""
import os
import time
import urllib.parse
import urllib.request

OUTDIR = "tempdata/research/gaia_1kpc_parts"
BASE = ("https://gea.esac.esa.int/tap-server/tap/sync?REQUEST=doQuery"
        "&LANG=ADQL&FORMAT=csv&MAXREC=60000&QUERY=")


def fetch(lo, hi, depth=0):
    name = f"p{lo:.4f}_{hi:.4f}.csv".replace(".", "_")
    path = os.path.join(OUTDIR, name)
    if os.path.exists(path) and os.path.getsize(path) > 100:
        return
    q = (f"SELECT source_id, ra, dec, parallax, pmra, pmdec, phot_g_mean_mag, bp_rp "
         f"FROM gaiadr3.gaia_source WHERE parallax > {lo} AND parallax <= {hi} "
         f"AND phot_g_mean_mag < 12 ORDER BY parallax DESC")
    url = BASE + urllib.parse.quote(q)
    data = None
    for attempt in range(8):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "sta.rs-research"})
            data = urllib.request.urlopen(req, timeout=900).read()
            break
        except Exception as e:
            print(f"band {lo}-{hi} attempt {attempt} err {e}", flush=True)
            time.sleep(30)
    if data is None:
        print(f"band {lo}-{hi} FAILED after retries", flush=True)
        return
    lines = data.count(bytes([10])) - 1
    print(f"band {lo}-{hi}: {lines} rows", flush=True)
    if lines >= 60000 and depth < 14:
        mid = (lo + hi) / 2
        print(f"  trunc -> split at {mid}", flush=True)
        fetch(lo, mid, depth + 1)
        fetch(mid, hi, depth + 1)
        return
    open(path, "wb").write(data)


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    # Frontier at restart (17 Dec): bands below 1.8125 mas already fetched
    # (42 part files in gaia_1kpc_parts/); resume from there.
    for lo, hi in [(1.8125, 2), (2, 3), (3, 4.5), (4.5, 6.5), (6.5, 9), (9, 13.05)]:
        fetch(lo, hi)
    print("ALL_BANDS_DONE", flush=True)


if __name__ == "__main__":
    main()
