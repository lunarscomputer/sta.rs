#!/usr/bin/env python3
"""Import nearby stellar systems (<=12.5 ly) into the catalogue.

Sources (snapshots in tempdata/research/):
- nearest.html       Wikipedia "List of nearest stars" (system grouping,
                     RA/Dec J2000, distance ly, spectral class, mass Msun)
- gaia_nearby.csv    Gaia DR3 TAP query (parallax > 230 mas): RA/Dec epoch
                     J2016.0, Teff, radius (Rsun) — matched by sky position
- page_Alpha_Centauri.html / page_Proxima_Centauri.html /
  page_Barnard%27s_star.html  (alpha Cen AB + Proxima orbit elements;
                     Proxima and Barnard planetary systems)

Each system becomes data/milkyway/<system-slug>/ with a barycentre root
(fixed_offset at the system's RA/Dec/distance, ecliptic J2000), component
stars under <barycentre>/stars/, and planets under <star>/planets/.
Temperatures are Gaia measurements where matched, otherwise estimates
from spectral class via the standard calibration table below (labelled
as estimates in the observation notes). Masses are the wiki table's
values. Radii are Gaia's where available, otherwise absent (unknown,
never invented) — the renderer shows a marker, the panel shows unknown.

Usage: python3 scripts/import_nearby.py [max-distance-ly]
"""
import csv
import hashlib
import html.parser
import json
import math
import os
import re
import sys

MAX_LY = float(sys.argv[1]) if len(sys.argv) > 1 else 12.5
AU_KM = 149597870.7
LY_AU = 299792.458 * 365.25 * 86400 / AU_KM  # Julian light-year in AU
MSUN_KG = 1.9885e30
RSUN_KM = 695700.0
M_EARTH_KG = 5.972e24
R_EARTH_KM = 6371.0
BASE = "data/milkyway"

# Spectral-class -> Teff (K) calibration, for ESTIMATES only (labelled).
SPECTRAL_TEMP = [
    ("O5", 42000), ("B5", 15400), ("A0", 9600), ("A5", 8200), ("F0", 7200),
    ("F5", 6510), ("F9", 6050), ("G0", 5940), ("G2", 5778), ("G5", 5560),
    ("G8", 5300), ("K0", 5150), ("K2", 4900), ("K4", 4600), ("K5", 4450),
    ("K7", 4050), ("M0", 3850), ("M1", 3700), ("M2", 3560), ("M3", 3410),
    ("M4", 3200), ("M5", 2900), ("M6", 2800), ("M7", 2600), ("M8", 2400),
    ("M9", 2400), ("L0", 2200), ("L5", 1700), ("L8", 1400), ("T5", 1200), ("Y4", 600),
]


class TableParser(html.parser.HTMLParser):
    """Rowspan-aware table parser: carried cells occupy their column in
    subsequent rows until their span expires."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.cur = None
        self.cells = None      # col -> text for the current row
        self.cell = None
        self.depth = 0
        self.carry = {}        # col -> [text, rows_remaining_after_this_one]
        self.next_col = 0
        self.cellcol = 0
        self.span = 1

    def handle_starttag(self, tag, attrs):
        ad = dict(attrs)
        if tag == "table":
            self.depth += 1
            if self.depth == 1:
                self.cur = []
                self.carry = {}
        elif self.depth == 1 and tag == "tr":
            self.cells = {}
            for col in sorted(self.carry):
                text, remaining = self.carry[col]
                if remaining > 0:
                    self.cells[col] = text
                    self.carry[col] = (text, remaining - 1)
            self.next_col = 0
        elif self.depth == 1 and tag in ("td", "th"):
            self.cell = ""
            self.span = int(ad.get("rowspan", "1"))
            while self.next_col in self.cells:
                self.next_col += 1
            self.cellcol = self.next_col
            self.next_col += 1
        elif self.cell is not None and tag == "br":
            self.cell += " "

    def handle_endtag(self, tag):
        if tag == "table" and self.depth == 1 and self.cur is not None:
            self.tables.append(self.cur)
            self.cur = None
            self.depth = 0
        elif self.depth == 1 and tag == "table":
            self.depth -= 1
        elif self.depth == 1 and tag == "tr" and self.cells is not None:
            if self.cells:
                self.cur.append([self.cells.get(i, "") for i in range(max(self.cells) + 1)])
            self.cells = None
        elif self.depth == 1 and tag in ("td", "th") and self.cell is not None:
            txt = re.sub(r"\s+", " ", self.cell).strip()
            if self.cells is not None:
                self.cells[self.cellcol] = txt
            if self.span > 1:
                self.carry[self.cellcol] = (txt, self.span - 1)
            self.cell = None

    def handle_data(self, data):
        if self.cell is not None and self.depth == 1:
            self.cell += data


def clean(s):
    return re.sub(r"\s+", " ", str(s)).strip()


def strip_notes(s):
    """Drop Wikipedia footnote markers that ride along in table cells
    ($, §, ‡, &, and [n] reference brackets) from display names."""
    s = re.sub(r"\[[^\]]*\]", "", str(s))
    s = re.sub(r"[$§‡&*]+\s*$", "", s.strip())
    return clean(s)


def base_name(s):
    """'Barnard's Star (BD+04°3561a)' -> \"Barnard's Star\"."""
    return strip_notes(re.sub(r"\(.*\)", "", str(s))).strip()


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def first_float(s):
    if s is None:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?(?:e[+-]?\d+)?", str(s).replace(",", ""))
    return float(m.group(0)) if m else None


def parse_radec(s):
    """'14h 29m 43.0s −62° 40′ 46″' -> (ra_deg, dec_deg) or None."""
    m = re.search(r"(\d+)h\s*(\d+)m\s*([\d.]+)s", s)
    d = re.search(r"([+\-−–])\s*(\d+)°\s*(\d+)′\s*([\d.]+)″", s)
    if not m or not d:
        return None
    ra = (int(m.group(1)) + int(m.group(2)) / 60 + float(m.group(3)) / 3600) * 15.0
    sign = -1 if d.group(1) in ("-", "−", "–") else 1
    dec = sign * (int(d.group(2)) + int(d.group(3)) / 60 + float(d.group(4)) / 3600)
    return ra, dec


def ecliptic_au(ra_deg, dec_deg, dist_ly):
    d = dist_ly * LY_AU
    ra, dec = math.radians(ra_deg), math.radians(dec_deg)
    eq = [d * math.cos(dec) * math.cos(ra), d * math.cos(dec) * math.sin(ra), d * math.sin(dec)]
    eps = math.radians(23.439281)
    return [eq[0], eq[1] * math.cos(eps) - eq[2] * math.sin(eps),
            eq[1] * math.sin(eps) + eq[2] * math.cos(eps)]


def spectral_temp(cls):
    cls = cls or ""
    # White dwarfs first: DA2/DB/DQZ... The subtype number is NOT a
    # main-sequence subclass (DA2 ≈ 25,200 K via the 50400/T convention);
    # matching 'A2' in 'DA2' would wrongly give Sirius B its primary's
    # ~9,600 K.estimate.
    if re.match(r"\s*D[A-Za-z]*\d", cls):
        num = float(re.search(r"D[A-Za-z]*\s*(\d(?:\.\d)?)", cls).group(1))
        return round(50400 / num) if num > 0 else 8000
    if re.match(r"\s*D[A-Za-z]", cls):
        return 8000  # e.g. DQZ (Procyon B): no subtype number; rough estimate
    m = re.search(r"([OBAFGKMLTY])\s*(\d(?:\.\d)?)", cls)
    if not m:
        letter = re.search(r"[OBAFGKMLTYD]", cls or "")
        defaults = {"D": 8000, "M": 3200, "L": 1600, "T": 1200, "Y": 600,
                    "K": 4800, "G": 5600, "F": 6500, "A": 8000}
        return defaults.get(letter.group(0)) if letter else None
    letter, sub = m.group(1), float(m.group(2))
    cands = [(l, float(s), t) for (ls, t) in SPECTRAL_TEMP for l, s in [(ls[0], ls[1:])]]
    same = [c for c in cands if c[0] == letter]
    if not same:
        return None
    return min(same, key=lambda c: abs(c[1] - sub))[2]


def phase_deg(name):
    return round(int(hashlib.sha256(name.encode()).hexdigest()[:8], 16) % 3600) / 10.0


def load_gaia():
    # Merge the <=12.5 ly sample (gaia_nearby.csv) and the <=25 ly sample
    # (gaia_25ly.csv, parallax > 130 mas), deduped by source_id.
    out = []
    seen = set()
    for path in ("tempdata/research/gaia_25ly.csv", "tempdata/research/gaia_nearby.csv"):
        if not os.path.exists(path):
            continue
        for r in csv.DictReader(open(path)):
            if r.get("source_id") in seen:
                continue
            seen.add(r.get("source_id"))
            try:
                out.append({
                    "ra": float(r["ra"]), "dec": float(r["dec"]),
                    "parallax": float(r["parallax"]) if r["parallax"] else None,
                    "teff": float(r["teff_gspphot"]) if r.get("teff_gspphot") else None,
                    "radius_rsun": float(r["radius_gspphot"]) if r.get("radius_gspphot") else None,
                    "pmra": float(r["pmra"]) if r.get("pmra") else None,
                    "pmdec": float(r["pmdec"]) if r.get("pmdec") else None,
                    "source_id": r["source_id"],
                })
            except (TypeError, ValueError):
                continue
    return out


def match_gaia(ra, dec, gaia, used):
    """Match a J2000 table position to a Gaia DR3 source (epoch J2016.0).

    Gaia positions are propagated BACK to J2000 with each source's proper
    motion before comparing — without this, Barnard's Star (10.3 arcsec/yr)
    is ~165 arcsec away from its J2000 position by 2016 and misses any
    sane threshold. Threshold 90 arcsec absorbs table-coordinate rounding.
    """
    cands = []
    for g in gaia:
        if g["source_id"] in used:
            continue
        gra, gdec = g["ra"], g["dec"]
        if g["pmra"] is not None and g["pmdec"] is not None:
            years = 16.0  # J2016.0 (Gaia DR3 epoch) -> J2000.0
            gdec -= g["pmdec"] * years / 3.6e6
            cosd = math.cos(math.radians(g["dec"])) or 1e-9
            gra = (gra - g["pmra"] * years / 3.6e6 / cosd) % 360.0
        dra = (ra - gra + 540.0) % 360.0 - 180.0
        dra *= math.cos(math.radians(dec))
        ddec = dec - gdec
        cands.append((math.hypot(dra, ddec) * 3600, g))
    cands.sort(key=lambda x: x[0])
    if cands and cands[0][0] < 90:
        used.add(cands[0][1]["source_id"])
        return cands[0][1]
    return None


def prop(bid, q, v, u, oid):
    return {"entityId": bid, "quantity": q, "value": v, "unit": u, "sourceId": oid}


def obs(bid, source, source_id, note, epoch_jd=2451545.0, label="J2000.0", frame="barycentric ICRS (approx. ecliptic conversion in compiler)"):
    return {"id": f"obs-{bid}", "source": source, "sourceId": source_id, "entityId": bid,
            "epochJd": epoch_jd, "epochLabel": label, "timescale": "TT",
            "frame": frame, "note": note}


def main():
    gaia = load_gaia()
    html_text = open("tempdata/research/nearest.html").read()
    parser = TableParser()
    parser.feed(html_text)
    table = [t for t in parser.tables if t and "Designation" in t[0][0]][0]

    systems = {}
    order = []
    current_system = None
    for row in table[2:]:
        if len(row) < 7 or clean(row[0]) == "Solar System":
            continue
        # 11-col rows are multi-component systems (System|Name|Dist|…);
        # 10-col rows are single stars (System|Dist|… with Name == System).
        if len(row) >= 11:
            sys_raw, name_raw, dist_s, radec_s, class_s, mass_s = row[0], row[1], row[2], row[4], row[5], row[6]
        else:
            sys_raw, name_raw, dist_s, radec_s, class_s, mass_s = row[0], row[0], row[1], row[3], row[4], row[5]
        dist = first_float(dist_s)
        if dist is None or dist > MAX_LY:
            continue
        system = clean(sys_raw) or current_system
        if not system:
            continue
        current_system = system
        if system not in systems:
            systems[system] = []
            order.append(system)
        systems[system].append({"name": clean(name_raw), "dist": dist_s,
                                 "radec": radec_s, "class": class_s, "mass": mass_s})

    # Alpha Centauri AB relative-orbit elements (Wikipedia infobox,
    # ultimately JPL): a=23.299 AU, e=0.51947, i=79.243deg, node=205.073deg,
    # omega=231.519deg, periastron epoch T=1875.66 (Julian years).
    ALPHA_REL = {"a_au": 23.299, "e": 0.51947, "i": 79.243, "om": 205.073, "omega": 231.519, "T": 1875.66}
    PROX_REL = {"a_au": 8700.0, "e": 0.50, "i": 107.6, "om": 126.0, "omega": 72.3, "T": 2283.0}

    created = 0
    used_gaia = set()
    for system_name in order:
        rows = systems[system_name]
        system_base = base_name(system_name)
        sys_slug = slug(system_base)
        if sys_slug == "alpha-centauri":
            pass
        bary_id = f"{sys_slug}-barycentre"
        first = rows[0]
        if sys_slug == "alpha-centauri":
            first = next((r for r in rows if "Rigil" in r["name"]), first)
        coords = parse_radec(first["radec"])
        dist0 = first_float(first["dist"])
        if not coords or not dist0:
            print(f"skip {system_name}: no coords/dist")
            continue
        pos_au = ecliptic_au(coords[0], coords[1], dist0)

        sys_dir = os.path.join(BASE, sys_slug)
        bary_dir = os.path.join(sys_dir, f"{bary_id}")
        stars_dir = os.path.join(bary_dir, "stars")
        os.makedirs(stars_dir, exist_ok=True)

        b_obs = obs(bary_id, "wikipedia-nearest-stars", system_name,
                    f"System barycentre placed at RA/Dec J2000 + distance {dist0} ly from the "
                    "List of nearest stars table (accessed 2026-12-15), converted equatorial->ecliptic.")
        masses = {}
        for r in rows:
            mv = first_float(r["mass"]) if "-" not in str(r["mass"]) else None
            masses[strip_notes(r["name"])] = mv
        total_mass = None
        if all(masses.values()):
            total_mass = sum(masses.values()) * MSUN_KG

        bary_entity = {
            "id": bary_id, "name": f"{system_base} Barycentre",
            "kind": "barycentre", "parentId": None, "systemId": sys_slug,
            "aliases": [f"{strip_notes(system_name)} barycentre"], "color": "#8a8f98", "texture": bary_id,
            "atmosphere": None, "rings": None, "clouds": False,
            "description": f"Barycentre of the {system_base} system (anchor for its components' orbits).",
            "composition": "Not applicable (dynamical anchor point).",
        }
        bary_props = [prop(bary_id, "mass_kg", total_mass, "kg", b_obs["id"])] if total_mass else []
        bary_file = {
            "observations": [b_obs], "entity": bary_entity, "properties": bary_props,
            "models": [{"entityId": bary_id, "kind": "fixed_offset", "epochJd": 2451545.0,
                        "timescale": "TT", "params": {"positionAu": pos_au}, "fittedFrom": [b_obs["id"]]}],
        }
        with open(os.path.join(bary_dir, f"{bary_id}.json"), "w") as f:
            json.dump(bary_file, f, indent=1, ensure_ascii=False)
            f.write("\n")
        created += 1

        is_alpha = sys_slug == "alpha-centauri"
        # Component semimajor axes for alpha Cen from the relative orbit.
        comp_a = {}
        if is_alpha:
            m_a = next((v for k, v in masses.items() if "Rigil" in k), None) or 1.079
            m_b = next((v for k, v in masses.items() if "Toliman" in k), None) or 0.909
            mtot = m_a + m_b
            a_rel_km = ALPHA_REL["a_au"] * AU_KM
            comp_a["rigil-kentaurus-a"] = a_rel_km * m_b / mtot
            comp_a["toliman-b"] = a_rel_km * m_a / mtot

        for r in rows:
            raw_name = strip_notes(r["name"])
            cname = base_name(raw_name)
            # Component designators are bare letters in the table
            # ("A", "B§", "Ba§", "A (BL Ceti)"): qualify with the system name.
            bare = re.fullmatch(r"([A-D][a-z]?)", raw_name)
            paren_letter = re.match(r"^([A-D][a-z]?) \(", raw_name)
            paren_comp = re.search(r"\(([A-D][a-z]?)\)\s*$", raw_name)
            if len(rows) > 1 and bare:
                desig = bare.group(1)
                disp = f"{system_base} {desig}"
                sid = f"{sys_slug}-{desig.lower()}"
            elif len(rows) > 1 and paren_letter:
                desig = paren_letter.group(1)
                disp = f"{system_base} {desig}"
                sid = f"{sys_slug}-{desig.lower()}"
            elif len(rows) > 1 and paren_comp and len(cname.split()) >= 1 and cname != system_base:
                desig = paren_comp.group(1)
                disp = f"{cname} {desig}"
                sid = f"{slug(cname)}-{desig.lower()}"
            elif len(rows) == 1:
                disp = cname
                sid = slug(cname)
            else:
                disp = cname
                sid = slug(raw_name)
            if cname == "Proxima" or raw_name.startswith("Proxima"):
                sid = "proxima-centauri"
                disp = "Proxima Centauri"
            path = os.path.join(stars_dir, f"{sid}.json")
            if os.path.exists(path):
                continue
            coords_r = parse_radec(r["radec"])
            g = match_gaia(coords_r[0], coords_r[1], gaia, used_gaia) if coords_r else None
            mass_v = first_float(r["mass"]) if "-" not in str(r["mass"]) else None
            temp_est = spectral_temp(r["class"])
            temp = g["teff"] if g and g["teff"] else temp_est
            radius_km = round(g["radius_rsun"] * RSUN_KM, 1) if g and g["radius_rsun"] else None

            note_bits = [f"System {system_base}, distance {r['dist']} ly (nearest-stars table)."]
            if g and g["teff"]:
                note_bits.append(
                    f"Gaia DR3 source {g['source_id']} matched by position (epoch J2016.0): "
                    f"Teff {g['teff']} K, radius {g['radius_rsun']} Rsun" if g["radius_rsun"] else
                    f"Gaia DR3 source {g['source_id']} matched by position (epoch J2016.0): Teff {g['teff']} K.")
            elif g:
                note_bits.append(f"Gaia DR3 source {g['source_id']} matched by position (epoch J2016.0) but has no Teff/radius.")
            if not (g and g["teff"]) and temp_est:
                note_bits.append(f"Teff {temp_est} K estimated from spectral class {strip_notes(r['class'])} via standard calibration (estimate, not measurement).")
            o = obs(sid, "wikipedia-nearest-stars+gaia-dr3", cname, " ".join(note_bits),
                    epoch_jd=2457389.0 if g else 2451545.0,
                    label="J2016.0 (Gaia DR3)" if g else "J2000.0")
            props = []
            if radius_km:
                props.append(prop(sid, "radius_km", radius_km, "km", o["id"]))
            if mass_v:
                props.append(prop(sid, "mass_kg", mass_v * MSUN_KG, "kg", o["id"]))
            if temp:
                props.append(prop(sid, "effective_temp_k", round(temp), "K", o["id"]))

            entity = {
                "id": sid, "name": disp, "kind": "star", "parentId": bary_id,
                "systemId": sys_slug, "aliases": [raw_name] if raw_name != cname else [],
                "color": "#ffb84d", "texture": sid, "atmosphere": None, "rings": None,
                "clouds": False, "appearance": {"kind": "star"},
                "description": f"{disp} ({strip_notes(r['class'])}) in the {system_base} system, {r['dist']} ly from the Sun (source table).",
                "composition": "Hydrogen/helium plasma (main-sequence star).",
            }

            if is_alpha and sid in comp_a:
                mtot = 1.988
                p_years = math.sqrt(ALPHA_REL["a_au"] ** 3 / mtot)
                m0 = (360.0 * (2000.0 - ALPHA_REL["T"]) / p_years) % 360.0
                varpi_rel = (ALPHA_REL["om"] + ALPHA_REL["omega"]) % 360.0
                is_b = sid == "toliman-b"
                model = {"entityId": sid, "kind": "kepler_orbit", "epochJd": 2451545.0,
                         "timescale": "TT",
                         "params": {"aKm": comp_a[sid], "e": ALPHA_REL["e"], "iDeg": ALPHA_REL["i"],
                                    "omegaNodeDeg": ALPHA_REL["om"],
                                    "varpiDeg": (varpi_rel + 180.0) % 360.0 if sid == "rigil-kentaurus-a" else varpi_rel,
                                    "meanAnomalyDeg": m0, "epochJd": 2451545.0,
                                    "periodDays": p_years * 365.256, "frame": "ecliptic"},
                         "fittedFrom": [o["id"]]}
                entity["description"] += " Component of the Alpha Centauri AB binary (relative orbit a=23.299 AU, e=0.519)."
            elif is_alpha and sid == "proxima-centauri":
                mtot = 1.988 + 0.122
                p_years = math.sqrt(PROX_REL["a_au"] ** 3 / mtot)
                m0 = (360.0 * (2000.0 - PROX_REL["T"]) / p_years) % 360.0
                model = {"entityId": sid, "kind": "kepler_orbit", "epochJd": 2451545.0,
                         "timescale": "TT",
                         "params": {"aKm": PROX_REL["a_au"] * AU_KM, "e": PROX_REL["e"],
                                    "iDeg": PROX_REL["i"], "omegaNodeDeg": PROX_REL["om"],
                                    "varpiDeg": (PROX_REL["om"] + PROX_REL["omega"]) % 360.0,
                                    "meanAnomalyDeg": m0, "epochJd": 2451545.0,
                                    "periodDays": p_years * 365.256, "frame": "ecliptic"},
                         "fittedFrom": [o["id"]]}
                entity["description"] += " Distant third component of the Alpha Centauri system (a~8700 AU, e~0.5)."
            else:
                model = {"entityId": sid, "kind": "fixed", "epochJd": 2451545.0,
                         "timescale": "TT", "params": {}, "fittedFrom": [o["id"]]}

            slice_ = {"observations": [o], "entity": entity, "properties": props, "models": [model]}
            with open(path, "w") as f:
                json.dump(slice_, f, indent=1, ensure_ascii=False)
                f.write("\n")
            created += 1

    print(f"created {created} entities across {len(systems)} systems (<= {MAX_LY} ly)")


if __name__ == "__main__":
    main()
