#!/usr/bin/env python3
"""Import Milky Way landmarks: stellar + supermassive black holes,
globular/open star clusters, nebulae, and dark molecular clouds.

Curated table below; every coordinate/distance/mass was extracted from
the object's Wikipedia infobox (accessed 2026-12-15; pages fetched for
verification during development) and is cited in each observation note.
Each landmark is its own system root placed by fixed_offset at
RA/Dec J2000 + distance (equatorial -> ecliptic conversion, same as
scripts/import_nearby.py). Radii: black holes use the Schwarzschild
radius from their mass; clusters/nebulae/dust use the infobox physical
radius (sprite scale in the renderer); the panel shows the same value.

Usage: python3 scripts/import_landmarks.py
"""
import json
import math
import os

AU_KM = 149597870.7
LY_AU = 299792.458 * 365.25 * 86400 / AU_KM
MSUN_KG = 1.9885e30
BASE = "data/milkyway"

# id, display, kind, aliases, (ra h,m,s), (dec sign,d,m,s), dist_ly,
# radius_ly (None for black holes), mass_msun, color, fact blurb
OBJECTS = [
    # ---- black holes ----
    ("sagittarius-a-star", "Sagittarius A*", "black_hole", ["Sgr A*"],
     (17, 45, 40.0409), (-1, 29, 0, 28.118), 26996, None, 4.297e6, "#ffb37a",
     "Supermassive black hole at the Galactic centre, imaged by the Event Horizon Telescope (2022); it anchors the Milky Way's rotation."),
    ("gaia-bh1", "Gaia BH1", "black_hole", ["Gaia DR3 4373465352415301632"],
     (17, 28, 41.09661), (-1, 0, 34, 51.5234), 1560, None, 9.27, "#ff9a3c",
     "Nearest known black hole to the Sun (Gaia astrometry, 2022) with a Sun-like companion in a 185.6-day orbit."),
    ("gaia-bh2", "Gaia BH2", "black_hole", [],
     (13, 50, 16.748), (-1, 59, 14, 20.33), 3800, None, 8.94, "#ff9a3c",
     "Dormant black hole with a red-giant companion (Gaia DR3, 2023)."),
    ("gaia-bh3", "Gaia BH3", "black_hole", [],
     (19, 39, 18.71), (1, 14, 55, 54.0), 1936, None, 33.08, "#ff9a3c",
     "Most massive stellar black hole yet found in the Milky Way (33 solar masses, Gaia DR3 2024), from the metal-poor early Galaxy."),
    ("cygnus-x-1", "Cygnus X-1", "black_hole", ["Cyg X-1"],
     (19, 58, 21.67574), (1, 35, 12, 5.7845), 7300, None, 15.6, "#ff9a3c",
     "First widely accepted stellar black hole: a ~15 solar-mass object accreting from a supergiant companion, ~7,300 ly away."),
    ("v404-cygni", "V404 Cygni", "black_hole", [],
     (20, 24, 3.82), (1, 33, 52, 2.0), 7795, None, 9.0, "#ff9a3c",
     "Recurrent X-ray nova/microquasar; distance 2.39 kpc in the infobox."),
    ("gro-j1655-40", "GRO J1655-40", "black_hole", ["V1033 Scorpii"],
     (16, 54, 0.14), (-1, 39, 50, 44.9), 10400, None, 7.02, "#ff9a3c",
     "Microquasar with relativistic jets; black hole mass 7.02 solar masses."),
    ("xte-j1118-480", "XTE J1118+480", "black_hole", ["KV Ursae Majoris"],
     (11, 18, 10.80), (1, 48, 2, 12.3), 5610, None, 7.24, "#ff9a3c",
     "Low-mass X-ray binary halo object; distance ~1.72 kpc from VLBI parallax."),
    ("grs-1915-105", "GRS 1915+105", "black_hole", ["V1487 Aquilae"],
     (19, 15, 11.6), (1, 10, 56, 44), 28000, None, 12.4, "#ff9a3c",
     "Microquasar famous for its decades-long outburst and quasi-periodic oscillations; distance still debated."),
    ("a0620-00", "A0620-00", "black_hole", ["V616 Monocerotis"],
     (6, 22, 44.542), (-1, 0, 20, 44.29), 4700, None, 5.86, "#ff9a3c",
     "Quiet black-hole X-ray binary with a K-type companion; among the first dynamically confirmed stellar black holes."),
    ("maxi-j1820-070", "MAXI J1820+070", "black_hole", ["ASASSN-18ey"],
     (18, 20, 21.942), (1, 7, 11, 7.28), 9700, None, 7.5, "#ff9a3c",
     "Bright 2018 X-ray transient/microquasar at ~2.96 kpc (mass range 5-10 solar masses in the infobox)."),
    # ---- globular clusters ----
    ("omega-centauri", "Omega Centauri", "star_cluster", ["NGC 5139"],
     (13, 26, 47.28), (-1, 47, 28, 46.1), 15800, 86, 4.05e6, "#ffd9a0",
     "Largest globular cluster in the Milky Way (~10 million stars); may be the stripped core of a dwarf galaxy."),
    ("47-tucanae", "47 Tucanae", "star_cluster", ["NGC 104"],
     (0, 24, 5.539), (-1, 72, 4, 53.2), 14500, 60, 7.0e5, "#ffd9a0",
     "Second-brightest globular cluster; dense second core of stars."),
    ("messier-13", "Messier 13", "star_cluster", ["M13", "NGC 6205"],
     (16, 41, 41.24), (1, 36, 27, 35.5), 24100, 84, 6.0e5, "#ffd9a0",
     "Great Hercules Cluster, the finest northern globular cluster."),
    ("messier-4", "Messier 4", "star_cluster", ["M4", "NGC 6121"],
     (16, 23, 35.22), (-1, 26, 31, 32.7), 6033, 35, 8.4e4, "#ffd9a0",
     "Nearest globular cluster to Earth in the Scorpius direction."),
    ("messier-22", "Messier 22", "star_cluster", ["M22", "NGC 6656"],
     (18, 36, 23.94), (-1, 23, 54, 17.1), 10600, 50, 2.9e5, "#ffd9a0",
     "Bright bulge globular; unusually elliptical with a diffuse envelope."),
    ("ngc-6397", "NGC 6397", "star_cluster", [],
     (17, 40, 42.09), (-1, 53, 40, 27.6), 7800, 36, 1.14e5, "#ffd9a0",
     "One of the Galaxy's oldest clusters (collapsed core), metal-poor ancient halo object."),
    ("messier-5", "Messier 5", "star_cluster", ["M5", "NGC 5904"],
     (15, 18, 33.22), (1, 2, 4, 51.7), 24500, 80, 8.57e5, "#ffd9a0",
     "Massive halo globular, nearly as bright as M13."),
    # ---- open clusters ----
    ("pleiades", "Pleiades", "star_cluster", ["M45", "Seven Sisters"],
     (3, 46, 38.0), (1, 24, 10, 41), 444, 20.34, 800, "#bcd4ff",
     "Young open cluster (~100 Myr) with blue reflection nebulosity, 444 ly away."),
    ("hyades", "Hyades", "star_cluster", ["Melotte 25", "Caldwell 41"],
     (4, 28, 17), (1, 15, 45, 40), 153, 10, 400, "#ffd9a0",
     "Nearest open cluster; ~625 Myr old, V-shaped head of Taurus."),
    ("double-cluster", "Double Cluster", "star_cluster", ["NGC 869/884"],
     (2, 20, 0), (1, 57, 8, 0), 7550, 30, None, "#ffe8c0",
     "Pair of young open clusters (h/χ Persei) in the Perseus Arm, ~7,550 ly away."),
    ("beehive-cluster", "Beehive Cluster", "star_cluster", ["M44", "Praesepe"],
     (8, 40, 24), (1, 19, 59, 0), 610, 11.42, 550, "#cfe0ff",
     "Large naked-eye open cluster (Praesepe) in Cancer, ~600 Myr old."),
    # ---- nebulae ----
    ("orion-nebula", "Orion Nebula", "nebula", ["M42", "NGC 1976"],
     (5, 35, 16.8), (-1, 5, 23, 15), 1267, 13, None, "#8fb7ff",
     "Nearest large star-forming nebula; the Trapezium cluster ionizes it."),
    ("carina-nebula", "Carina Nebula", "nebula", ["NGC 3372", "Eta Carinae region"],
     (10, 45, 8.5), (-1, 59, 52, 4), 8500, 230, None, "#ff9a8a",
     "One of the largest diffuse nebulae; home to η Carinae, a luminous unstable giant."),
    ("crab-nebula", "Crab Nebula", "nebula", ["M1", "NGC 1952"],
     (5, 34, 31.8), (1, 22, 1, 3), 6500, 5.5, 4.6, "#a8d8ff",
     "Supernova remnant of SN 1054, powered by a pulsar; ejecta mass ~4.6 solar masses."),
    ("helix-nebula", "Helix Nebula", "nebula", ["NGC 7293"],
     (22, 29, 38.55), (-1, 20, 50, 13.6), 650, 2.87, None, "#7fd0c0",
     "Nearest large planetary nebula, the expelled envelope of a dying sun-like star."),
    ("ring-nebula", "Ring Nebula", "nebula", ["M57", "NGC 6720"],
     (18, 53, 35.097), (1, 33, 1, 44.88), 2570, 0.5, None, "#8fd8e8",
     "Classic planetary nebula in Lyra, ~2,570 ly away."),
    ("eagle-nebula", "Eagle Nebula", "nebula", ["M16", "NGC 6611"],
     (18, 18, 45.1), (-1, 13, 47, 13), 5700, 32, None, "#e8a0b8",
     "Star-forming nebula famous for the Pillars of Creation (Hubble, 1995)."),
    ("lagoon-nebula", "Lagoon Nebula", "nebula", ["M8", "NGC 6523"],
     (18, 3, 37), (-1, 24, 23, 12), 4100, 27, None, "#ff8a7a",
     "Giant H II region in Sagittarius with the Hourglass Nebula at its core."),
    ("dumbbell-nebula", "Dumbbell Nebula", "nebula", ["M27", "NGC 6853"],
     (19, 59, 36.319), (1, 22, 43, 16.312), 1269, 1.44, None, "#8ad0ff",
     "First planetary nebula catalogued (M27, 1764); distance 389 pc in the infobox."),
    ("rosette-nebula", "Rosette Nebula", "nebula", ["NGC 2237", "Caldwell 49"],
     (6, 33, 45), (1, 4, 59, 54), 5200, 65, None, "#ff9ab0",
     "Emission nebula + open cluster in Monoceros, shaped by the cluster's stellar winds."),
    ("california-nebula", "California Nebula", "nebula", ["NGC 1499"],
     (4, 3, 18), (1, 36, 25, 18), 1300, 22, None, "#ff8a7a",
     "Emission nebula in Perseus, ionised by the runaway O-type star ξ Persei."),
    ("heart-nebula", "Heart Nebula", "nebula", ["IC 1805", "W4"],
     (2, 33, 22), (1, 61, 26, 36), 7000, 165, None, "#ff8aa0",
     "Emission nebula in Cassiopeia (~7,000 ly), lit by the Melotte 15 cluster."),
    ("soul-nebula", "Soul Nebula", "nebula", ["IC 1848", "W5"],
     (2, 55, 24), (1, 60, 24, 36), 7500, 165, None, "#ff9a90",
     "Companion emission nebula to the Heart, hosting the Westerhout 5 cluster core."),
    ("north-america-nebula", "North America Nebula", "nebula", ["NGC 7000"],
     (20, 59, 17.1), (1, 44, 31, 44), 2590, 45, None, "#ffa0a8",
     "Emission nebula whose shape evokes North America; ionised by Deneb's companion region."),
    # ---- dark molecular clouds (dust) ----
    ("taurus-molecular-cloud", "Taurus Molecular Cloud", "dust_cloud", ["TMC-1"],
     (4, 41, 0), (1, 25, 52, 0), 430, 20, None, "#5a4632",
     "Nearest large dark molecular cloud; dense cores forming low-mass stars."),
    ("ophiuchus-cloud-complex", "Ophiuchus Cloud Complex", "dust_cloud", ["Rho Ophiuchi cloud complex"],
     (16, 28, 6), (-1, 24, 32, 30), 460, 22, None, "#5a4632",
     "Nearest star-forming cloud complex (ρ Ophiuchi), ~460 ly away."),
    ("chamaeleon-cloud-complex", "Chamaeleon Cloud Complex", "dust_cloud", [],
     (11, 55, 0), (-1, 78, 0, 0), 620, 35, None, "#5a4632",
     "Southern molecular cloud complex associated with Scorpius–Centaurus, ~590–650 ly."),
    ("perseus-molecular-cloud", "Perseus Molecular Cloud", "dust_cloud", [],
     (3, 35, 0), (1, 31, 13, 0), 1000, 35, None, "#5a4632",
     "Dark cloud hosting IC 348 and NGC 1333 star-forming regions, ~300 pc away."),
    ("veil-nebula", "Veil Nebula", "nebula", ["Cygnus Loop", "NGC 6960/6992"],
     (20, 45, 38.0), (1, 30, 42, 30), 2400, 57, None, "#9fd8ff",
     "Supernova remnant (Cygnus Loop), ~20,000 years after explosion; 3° across."),
    ("bubble-nebula", "Bubble Nebula", "nebula", ["NGC 7635", "Sh2-162"],
     (23, 20, 48.3), (1, 61, 12, 6), 9100, 4, None, "#ffb8c8",
     "Wind-blown bubble around the hot star BD+60°2522 in Cassiopeia."),
    ("trifid-nebula", "Trifid Nebula", "nebula", ["M20", "NGC 6514"],
     (18, 2, 23), (-1, 23, 1, 48), 4100, 21, None, "#ff8a9a",
     "Emission and reflection nebula split by dark dust lanes, in Sagittarius."),
    ("omega-nebula", "Omega Nebula", "nebula", ["M17", "Swan Nebula"],
     (18, 20, 26), (-1, 16, 10, 36), 5500, 11, None, "#ff9a8a",
     "Bright H II region in Sagittarius, one of the most luminous star-forming regions near us."),
    ("pelican-nebula", "Pelican Nebula", "nebula", ["IC 5070"],
     (20, 50, 48.0), (1, 44, 21, 0), 1800, 13, None, "#ff8a7a",
     "Emission nebula in Cygnus next to the North America Nebula, ionised by an unseen hot star."),
    ("crescent-nebula", "Crescent Nebula", "nebula", ["NGC 6888", "Sh2-105"],
     (20, 12, 7), (1, 38, 21, 18), 5000, 8, None, "#9ad0ff",
     "Wolf-Rayet ring nebula: stellar wind colliding with earlier ejecta."),
    ("thors-helmet", "Thor's Helmet", "nebula", ["NGC 2359"],
     (7, 18, 30), (-1, 13, 13, 48), 11960, 12, None, "#ffb37a",
     "Wolf-Rayet bubble nebula in Canis Major, ~12,000 ly away."),
    ("monkey-head-nebula", "Monkey Head Nebula", "nebula", ["NGC 2174", "Sh2-252"],
     (6, 9, 42), (1, 20, 30, 0), 6400, 35, None, "#ff9a8a",
     "Emission nebula in Orion, ~6,400 ly away."),
    ("jellyfish-nebula", "Jellyfish Nebula", "nebula", ["IC 443", "Sharpless 248"],
     (6, 17, 13), (1, 22, 31, 5), 5000, 30, None, "#ffab8a",
     "Supernova remnant interacting with a molecular cloud, in Gemini."),
    ("seagull-nebula", "Seagull Nebula", "nebula", ["IC 2177", "Sh2-292"],
     (7, 4, 25), (-1, 10, 27, 18), 3650, 45, None, "#ff8aa0",
     "Large faint emission nebula on the Monoceros/Canis Major border."),
    ("pacman-nebula", "Pacman Nebula", "nebula", ["NGC 281", "Sh2-184"],
     (0, 52, 59.3), (1, 56, 37, 19), 9500, 48, None, "#ff9ab8",
     "Emission nebula in Cassiopeia with Bok globules at its dark bay."),
    ("cave-nebula", "Cave Nebula", "nebula", ["Sh2-155", "Caldwell 9"],
     (22, 57, 17.14), (1, 62, 28, 33.4), 2400, 35, None, "#9ab8ff",
     "Emission/reflection complex in Cepheus, 2,400 ly away."),
    ("horsehead-nebula", "Horsehead Nebula", "dust_cloud", ["Barnard 33", "B33"],
     (5, 40, 59.0), (-1, 2, 27, 30), 1375, 3.5, None, "#3a2a1c",
     "Dark nebula silhouetted against the emission of IC 434 in Orion."),
    ("coalsack-nebula", "Coalsack Nebula", "dust_cloud", ["Caldwell 99"],
     (12, 50, 0), (-1, 62, 30, 0), 587, 32, None, "#2e2118",
     "Nearest prominent dark nebula, a Southern Cross-shaped hole in the Milky Way star clouds."),
    ("pipe-nebula", "Pipe Nebula", "dust_cloud", ["Barnard 59-78", "LDN 1773"],
     (17, 27, 0), (-1, 26, 56, 0), 650, 30, None, "#33241a",
     "Dark nebula complex (Pipe Stem and Bowl) in Ophiuchus, ~650 ly away."),
    ("cone-nebula", "Cone Nebula", "dust_cloud", ["NGC 2264 cone"],
     (6, 41, 15), (1, 9, 21, 0), 2700, 4, None, "#2e2118",
     "Dark cone of dust in the Christmas Tree Cluster region, Monoceros."),
]

COMPOSITION = {
    "black_hole": "Gravitational singularity (event horizon shown at its Schwarzschild radius; accretion glow is indicative, scaled for visibility).",
    "star_cluster": "Bound stellar population (aggregate sprite; individual stars are not catalogued here).",
    "nebula": "Ionized gas and dust (aggregate sprite; morphology is a seeded procedural impression, not an image).",
    "dust_cloud": "Cold molecular gas and dust silhouetted against background light (dark aggregate sprite).",
}


def hms(h, m, s):
    return (h + m / 60 + s / 3600) * 15.0


def dms(sign, d, m, s):
    return sign * (d + m / 60 + s / 3600)


def ecliptic_au(ra_deg, dec_deg, dist_ly):
    d = dist_ly * LY_AU
    ra, dec = math.radians(ra_deg), math.radians(dec_deg)
    eq = [d * math.cos(dec) * math.cos(ra), d * math.cos(dec) * math.sin(ra), d * math.sin(dec)]
    eps = math.radians(23.439281)
    return [eq[0], eq[1] * math.cos(eps) - eq[2] * math.sin(eps),
            eq[1] * math.sin(eps) + eq[2] * math.cos(eps)]


def prop(bid, q, v, u, oid):
    return {"entityId": bid, "quantity": q, "value": v, "unit": u, "sourceId": oid}


def main():
    created = 0
    for (bid, display, kind, aliases, ra_hms, dec_dms, dist_ly, radius_ly,
         mass_msun, color, blurb) in OBJECTS:
        out_path = os.path.join(BASE, bid, bid, f"{bid}.json")
        if os.path.exists(out_path):
            print(f"exists {bid}, skip")
            continue
        ra_deg = hms(*ra_hms)
        dec_deg = dms(*dec_dms)
        pos_au = ecliptic_au(ra_deg, dec_deg, dist_ly)
        oid = f"obs-{bid}"
        if kind == "black_hole":
            radius_km = round(2.95325 * mass_msun, 1)  # Schwarzschild radius, km
            size_desc = f"mass {mass_msun:g} solar masses; Schwarzschild radius {radius_km:g} km"
            appearance = {"kind": "blackhole"}
        else:
            radius_km = round(radius_ly * LY_AU * AU_KM)
            size_desc = f"radius ~{radius_ly:g} ly"
            appearance = {"kind": "dust" if kind == "dust_cloud" else "glow"}
        obs = {
            "id": oid,
            "source": f"wikipedia-{bid}",
            "sourceId": display,
            "entityId": bid,
            "epochJd": 2451545.0,
            "epochLabel": "J2000.0",
            "timescale": "TT",
            "frame": "barycentric ICRS (approx. ecliptic conversion in compiler)",
            "note": (f"Wikipedia infobox values accessed 2026-12-15: RA/Dec J2000 as listed, "
                     f"distance {dist_ly} ly, {size_desc}. Placed by fixed_offset at that "
                     f"position; distance is to the system's centre."),
        }
        props = [prop(bid, "radius_km", radius_km, "km", oid)]
        if mass_msun:
            props.append(prop(bid, "mass_kg", mass_msun * MSUN_KG, "kg", oid))
        entity = {
            "id": bid, "name": display, "kind": kind, "parentId": None,
            "systemId": bid, "aliases": aliases, "color": color, "texture": bid,
            "atmosphere": None, "rings": None, "clouds": False,
            "appearance": appearance,
            "description": f"{blurb} Distance {dist_ly} ly from the Sun (infobox value); {size_desc}.",
            "composition": COMPOSITION[kind],
        }
        model = {
            "entityId": bid, "kind": "fixed_offset", "epochJd": 2451545.0,
            "timescale": "TT", "params": {"positionAu": pos_au}, "fittedFrom": [oid],
        }
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w") as f:
            json.dump({"observations": [obs], "entity": entity, "properties": props,
                       "models": [model]}, f, indent=1, ensure_ascii=False)
            f.write("\n")
        created += 1
        print(f"created {bid} ({kind}) {dist_ly} ly")
    print(f"done: created={created}")


if __name__ == "__main__":
    main()
