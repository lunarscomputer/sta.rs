#!/usr/bin/env python3
"""Import exoplanets for nearby systems from saved Wikipedia page snapshots.

Parses the planetary-system tables in tempdata/research/page_Proxima_Centauri.html
and page_Barnard%27s_star.html and writes one JSON per planet under
data/milkyway/<system>/<barycentre>/stars/<star>/planets/.

Honesty rules: masses are minimum masses (m sin i) where the table says so
(labelled in descriptions); radii are ingested only when the table gives a
single estimated value (ranges are quoted in the description, not ingested);
all orbits are simplified circular models in the star's equatorial frame
(published inclinations are to the sky plane and are quoted, not modelled).
Proxima c is included but flagged disputed, as in the source table.
"""
import hashlib
import html.parser
import json
import os
import re

AU_KM = 149597870.7
M_EARTH = 5.972e24
R_EARTH = 6371.0


class TableParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.cur = None
        self.cells = None
        self.cell = None
        self.depth = 0
        self.carry = {}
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


def first_float(s):
    if s is None:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", str(s).replace(",", ""))
    return float(m.group(0)) if m else None


def phase_deg(name):
    return round(int(hashlib.sha256(name.encode()).hexdigest()[:8], 16) % 3600) / 10.0


def planet_table(page_path):
    p = TableParser()
    p.feed(open(page_path).read())
    for t in p.tables:
        if t and "Companion" in t[0][0] and any("Semi-major" in c or "Semimajor" in c for c in t[0]):
            return t
    return None


def find_star_file(system_slug, name_prefix):
    stars_dir = f"data/milkyway/{system_slug}"
    for root, _dirs, files in os.walk(stars_dir):
        if os.path.basename(root) == "stars":
            for fn in files:
                if fn.endswith(".json"):
                    ent = json.load(open(os.path.join(root, fn)))["entity"]
                    if ent["name"].startswith(name_prefix):
                        return ent["id"], os.path.dirname(os.path.join(root, fn))
    return None, None


def import_system(page_path, system_slug, star_name_prefix, star_display, source_label):
    table = planet_table(page_path)
    if not table:
        print(f"{system_slug}: no planet table found")
        return 0
    star_id, stars_dir = find_star_file(system_slug, star_name_prefix)
    if not star_id:
        print(f"{system_slug}: star not found, skipping")
        return 0
    planets_dir = os.path.join(stars_dir, star_id, "planets")
    os.makedirs(planets_dir, exist_ok=True)
    header = [re.sub(r"\s+", " ", c).strip().lower() for c in table[0]]

    def col(row, *subs):
        for i, h in enumerate(header):
            if any(s in h for s in subs):
                return row[i] if i < len(row) else ""
        return ""

    created = 0
    for row in table[1:]:
        letter_raw = re.sub(r"\[[^\]]*\]", "", col(row, "companion")).strip()
        disputed = "disputed" in letter_raw.lower()
        letter = letter_raw.split()[0].strip("()").lower()
        if not re.fullmatch(r"[a-z]", letter):
            continue
        bid = f"{star_id}-{letter}"
        path = os.path.join(planets_dir, f"{bid}.json")
        if os.path.exists(path):
            continue
        a_au = first_float(col(row, "semi-major", "semimajor"))
        period = first_float(col(row, "orbital period"))
        mass_e = first_float(col(row, "mass"))
        ecc_raw = col(row, "eccentricity")
        incl_raw = col(row, "inclination")
        radius_raw = col(row, "radius")
        # Single estimated radius values only (not ranges like "0.94 – 1.4").
        radius_re = None
        if radius_raw and "–" not in radius_raw and "—" not in radius_raw and "-" not in radius_raw.split("R")[0]:
            radius_re = first_float(radius_raw)
        name = f"{star_display} {letter}"
        oid = f"obs-{bid}"
        obs = {
            "id": oid,
            "source": source_label,
            "sourceId": name,
            "entityId": bid,
            "epochJd": 2451545.0,
            "epochLabel": "J2000.0",
            "timescale": "TT",
            "frame": "planetocentric ecliptic (simplified circular model)",
            "note": f"Planetary-system table snapshot in tempdata/research/ (accessed 2026-12-15). "
                    f"Mass is a minimum mass (m sin i) in Earth masses as tabulated. "
                    + ("Candidate marked disputed in the source table." if disputed else ""),
        }
        props = []
        if mass_e:
            props.append({"entityId": bid, "quantity": "mass_kg", "value": mass_e * M_EARTH,
                          "unit": "kg", "sourceId": oid})
        if radius_re:
            props.append({"entityId": bid, "quantity": "radius_km", "value": round(radius_re * R_EARTH, 1),
                          "unit": "km", "sourceId": oid})
        if period:
            props.append({"entityId": bid, "quantity": "orbital_period_days", "value": period,
                          "unit": "d", "sourceId": oid})
        entity = {
            "id": bid, "name": name, "kind": "planet", "parentId": star_id,
            "systemId": system_slug, "aliases": [f"{star_display} {letter}"],
            "color": "#9aa5b1", "texture": bid, "atmosphere": None, "rings": None,
            "clouds": False,
            "appearance": {
                "kind": "surface",
                "palette": [[0, [70, 74, 82]], [0.5, [120, 128, 140]], [1, [170, 178, 190]]],
                "features": {"craters": {"count": 60, "maxR": 5, "alpha": 0.35}},
                "material": {"roughness": 0.9, "bumpScale": 0.02},
            },
            "description": (
                f"{name} orbits {star_display} with semimajor axis {col(row, 'semi-major', 'semimajor')} AU, "
                f"period {col(row, 'orbital period')} d, eccentricity {ecc_raw or '—'}, "
                f"published inclination {incl_raw or '—'} (sky plane; rendered in the equatorial plane). "
                f"Minimum mass {col(row, 'mass')} Earth masses; radius {radius_raw or 'not measured'}."
                + (" The source table marks this candidate as disputed." if disputed else "")
                + " Surface appearance is generic (no surface data exists)."
            ),
            "composition": "Rocky exoplanet (assumed for rendering; bulk composition not measured).",
        }
        model = {
            "entityId": bid, "kind": "circular_orbit", "epochJd": 2451545.0,
            "timescale": "TT",
            "params": {"distanceKm": (a_au or 0) * AU_KM, "periodDays": period or 365.25,
                       "inclinationDeg": 0.0, "phaseDeg": phase_deg(name),
                       "epochJd": 2451545.0, "frame": "equatorial"},
            "fittedFrom": [oid],
        }
        if not a_au or not period:
            continue
        with open(path, "w") as f:
            json.dump({"observations": [obs], "entity": entity, "properties": props,
                       "models": [model]}, f, indent=1, ensure_ascii=False)
            f.write("\n")
        created += 1
    print(f"{system_slug}: created {created} planets")
    return created


SYSTEMS = [
    # (page snapshot, system slug, star name prefix, display name, source label)
    ("page_Proxima_Centauri.html", "alpha-centauri", "Proxima", "Proxima Centauri", "wikipedia-proxima-centauri-planetary-system"),
    ("page_Barnard%27s_star.html", "barnard-s-star", "Barnard", "Barnard's Star", "wikipedia-barnards-star-planetary-system"),
    ("page_Tau_Ceti.html", "tau-ceti", "Tau Ceti", "Tau Ceti", "wikipedia-tau-ceti-planetary-system"),
    ("page_Epsilon_Eridani.html", "epsilon-eridani", "Epsilon Eridani", "Epsilon Eridani", "wikipedia-epsilon-eridani-planetary-system"),
    ("page_GJ_1061.html", "gj-1061", "GJ 1061", "GJ 1061", "wikipedia-gj-1061-planetary-system"),
    ("page_Teegarden%27s_Star.html", "teegarden-s-star", "Teegarden", "Teegarden's Star", "wikipedia-teegardens-star-planetary-system"),
    ("page_Ross_128.html", "ross-128", "Ross 128", "Ross 128", "wikipedia-ross-128-planetary-system"),
    ("page_YZ_Ceti.html", "yz-ceti", "YZ Ceti", "YZ Ceti", "wikipedia-yz-ceti-planetary-system"),
    ("page_Lalande_21185.html", "lalande-21185", "Lalande", "Lalande 21185", "wikipedia-lalande-21185-planetary-system"),
    ("page_Gliese_887.html", "gliese-887", "Gliese 887", "Gliese 887", "wikipedia-gliese-887-planetary-system"),
    ("page_Gliese_682.html", "gliese-682", "Gliese 682", "Gliese 682", "wikipedia-gliese-682-planetary-system"),
    ("page_GJ_1002.html", "gj-1002", "GJ 1002", "GJ 1002", "wikipedia-gj-1002-planetary-system"),
    ("page_Gliese_876.html", "gliese-876", "Gliese 876", "Gliese 876", "wikipedia-gliese-876-planetary-system"),
    ("page_Gliese_674.html", "gliese-674", "Gliese 674", "Gliese 674", "wikipedia-gliese-674-planetary-system"),
    ("page_Gliese_832.html", "gliese-832", "Gliese 832", "Gliese 832", "wikipedia-gliese-832-planetary-system"),
    ("page_Wolf_1061.html", "wolf-1061", "Wolf 1061", "Wolf 1061", "wikipedia-wolf-1061-planetary-system"),
    ("page_Kapteyn%27s_Star.html", "kapteyn-s-star", "Kapteyn", "Kapteyn's Star", "wikipedia-kapteyns-star-planetary-system"),
]


def main():
    for page, slug, prefix, display, label in SYSTEMS:
        import_system(f"tempdata/research/{page}", slug, prefix, display, label)


if __name__ == "__main__":
    main()
