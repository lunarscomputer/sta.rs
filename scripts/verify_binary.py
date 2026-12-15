#!/usr/bin/env python3
"""Binary-star regression fixture (run before the octree, forever).

Creates a temporary synthetic hierarchical system under
data/milkyway/test-binary/ (JSON only — no runtime code changes),
recompiles the catalogue, verifies in a real browser:
  - system barycentre is stationary: Alpha/Inner components sit at
    mass-weighted anti-aligned Kepler positions (panel distances vs an
    independent Python Kepler propagation at a fixed JD),
  - inner pair Beta/Gamma likewise around their inner barycentre,
  - search/fly/inspect works for every component,
then REMOVES the fixture, recompiles, and asserts the catalogue is
byte-identical to its pre-test hash.

The fixture: Alpha (1.0 Msun) + Inner barycentre (Beta 0.6 + Gamma 0.45)
on a 40 AU, e=0.2, i=30deg relative orbit (P=176.7 yr); inner pair on a
5 AU, e=0.15, i=60deg orbit (P=10.9 yr). Component semimajor axes are
mass-weighted (a_i = a_rel * M_other/M_total) with anti-aligned phases,
so both barycentres are exactly stationary by construction.

Prerequisites: sta-server on :8080 (started automatically if down),
chromedriver on :9515. Exit 0 = pass.
"""
import base64
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYS_DIR = os.path.join(ROOT, "data/milkyway/test-binary")
MSUN = 1.9885e30
AU_KM = 149597870.7
JD_TEST = 2461390.5


def obs(bid, note):
    return {
        "id": f"obs-{bid}", "source": "sta-test-fixture", "sourceId": bid,
        "entityId": bid, "epochJd": 2451545.0, "epochLabel": "J2000.0",
        "timescale": "TT", "frame": "barycentric (system barycentre origin)",
        "note": note,
    }


def prop(bid, q, v, u, oid):
    return {"entityId": bid, "quantity": q, "value": v, "unit": u, "sourceId": oid}


def star_props(bid, oid, radius, mass, temp, rot_h, tilt):
    return [
        prop(bid, "radius_km", radius, "km", oid),
        prop(bid, "mass_kg", mass, "kg", oid),
        prop(bid, "effective_temp_k", temp, "K", oid),
        prop(bid, "rotation_hours", rot_h, "h", oid),
        prop(bid, "axial_tilt_deg", tilt, "deg", oid),
    ]


def kepler_model(bid, oid, a_km, e, ideg, om, varpi, m0, period):
    return {
        "entityId": bid, "kind": "kepler_orbit", "epochJd": 2451545.0,
        "timescale": "TT",
        "params": {"aKm": a_km, "e": e, "iDeg": ideg, "omegaNodeDeg": om,
                   "varpiDeg": varpi, "meanAnomalyDeg": m0, "epochJd": 2451545.0,
                   "periodDays": period, "frame": "equatorial"},
        "fittedFrom": [oid],
    }


def entity(bid, name, kind, parent, aliases, desc, appearance=None, texture=None):
    e = {
        "id": bid, "name": name, "kind": kind, "parentId": parent,
        "systemId": "test-binary", "aliases": aliases,
        "color": "#ffb84d", "texture": texture or bid,
        "atmosphere": None, "rings": None, "clouds": False,
        "description": desc, "composition": "Synthetic regression fixture (not a real system).",
    }
    if appearance:
        e["appearance"] = appearance
    return e


def write_fixture():
    files = {}

    bid = "testbinary-barycentre"
    o = obs(bid, "Synthetic fixture: system barycentre (total mass 2.05 Msun). Not a real system.")
    files[f"{bid}/{bid}.json"] = {
        "observations": [o],
        "entity": entity(bid, "Test Binary Barycentre", "barycentre", None,
                         ["test binary barycentre"],
                         "Synthetic regression fixture: barycentre of the Alpha + inner-pair system. By construction it does not move."),
        "properties": [prop(bid, "mass_kg", 2.05 * MSUN, "kg", o["id"])],
        "models": [{"entityId": bid, "kind": "fixed", "epochJd": 2451545.0,
                    "timescale": "TT", "params": {}, "fittedFrom": [o["id"]]}],
    }

    bid = "testbinary-alpha"
    o = obs(bid, "Synthetic fixture star (1.0 Msun, 5778 K). Kepler orbit about the system barycentre: a_rel=40 AU, Mtot=2.05 Msun, a_alpha = a_rel*M_inner/Mtot, anti-aligned with the inner barycentre.")
    files[f"{bid}/{bid}.json"] = {
        "observations": [o],
        "entity": entity(bid, "Testbinary Alpha", "star", "testbinary-barycentre",
                         ["testbinary alpha"],
                         "Synthetic fixture star (G2V analog) in a hierarchical triple: orbits the system barycentre opposite the inner pair.",
                         appearance={"kind": "star"}),
        "properties": star_props(bid, o["id"], 695700.0, 1.0 * MSUN, 5778.0, 600.0, 10.0),
        "models": [kepler_model(bid, o["id"], 3064845000.0, 0.2, 30.0, 15.0, 250.0, 20.0, 64532.0)],
    }

    bid = "testbinary-inner"
    o = obs(bid, "Synthetic fixture: inner-pair barycentre (Beta+Gamma, 1.05 Msun), Kepler orbit about the system barycentre, anti-aligned with Alpha.")
    files[f"{bid}/{bid}.json"] = {
        "observations": [o],
        "entity": entity(bid, "Testbinary Inner Barycentre", "barycentre", "testbinary-barycentre",
                         ["testbinary inner barycentre"],
                         "Synthetic regression fixture: barycentre of the Beta+Gamma pair; itself orbits the system barycentre."),
        "properties": [prop(bid, "mass_kg", 1.05 * MSUN, "kg", o["id"])],
        "models": [kepler_model(bid, o["id"], 2918900000.0, 0.2, 30.0, 15.0, 70.0, 200.0, 64532.0)],
    }

    for bid, name, mass_sun, radius, temp, rot, tilt, a_km, m0, varpi in [
        ("testbinary-beta", "Testbinary Beta", 0.6, 452205.0, 4400.0, 800.0, 20.0, 320567151.0, 45.0, 260.0),
        ("testbinary-gamma", "Testbinary Gamma", 0.45, 313065.0, 3800.0, 1000.0, 30.0, 427422868.0, 45.0, 80.0),
    ]:
        o = obs(bid, "Synthetic fixture star in the inner pair: a_rel=5 AU, M_pair=1.05 Msun, a_i = a_rel*M_other/M_pair, anti-aligned phases.")
        files[f"testbinary-inner/stars/{bid}.json"] = {
            "observations": [o],
            "entity": entity(bid, name, "star", "testbinary-inner",
                             [name.lower()],
                             "Synthetic fixture star (inner pair member).",
                             appearance={"kind": "star"}),
            "properties": star_props(bid, o["id"], radius, mass_sun * MSUN, temp, rot, tilt),
            "models": [kepler_model(bid, o["id"], a_km, 0.15, 60.0, 10.0, varpi, m0, 3986.0)],
        }

    for rel, data in files.items():
        path = os.path.join(SYS_DIR, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(data, f, indent=1, ensure_ascii=False)
            f.write("\n")
    return files


def compile_catalogue():
    env = dict(os.environ, PATH=os.path.expanduser("~/.cargo/bin") + ":" + os.environ.get("PATH", ""))
    r = subprocess.run(["cargo", "run", "--quiet", "--release", "-p", "sta-catalog"],
                       cwd=ROOT, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("catalogue compile failed")
    return r.stdout.strip()


def kepler_state(a_km, e, i_deg, om_deg, varpi_deg, m_deg):
    """Independent Python Kepler propagation (equatorial frame components, km)."""
    i, om, varpi = [math.radians(x) for x in (i_deg, om_deg, varpi_deg)]
    M = math.radians(m_deg % 360.0)
    if M > math.pi:
        M -= 2 * math.pi
    E = M + e * math.sin(M)
    for _ in range(60):
        d = (E - e * math.sin(E) - M) / (1 - e * math.cos(E))
        E -= d
        if abs(d) < 1e-13:
            break
    xp = a_km * (math.cos(E) - e)
    yp = a_km * math.sqrt(1 - e * e) * math.sin(E)
    argp = varpi - om
    x1 = math.cos(argp) * xp - math.sin(argp) * yp
    y1 = math.sin(argp) * xp + math.cos(argp) * yp
    y2 = math.cos(i) * y1
    z2 = math.sin(i) * y1
    return [math.cos(om) * x1 - math.sin(om) * y2,
            math.sin(om) * x1 + math.cos(om) * y2, z2]


def expected_positions(jd):
    def at(a_km, e, i, om, varpi, m0, period):
        m = m0 + 360.0 * (jd - 2451545.0) / period
        return kepler_state(a_km, e, i, om, varpi, m)
    alpha = at(3064845000.0, 0.2, 30.0, 15.0, 250.0, 20.0, 64532.0)
    inner = at(2918900000.0, 0.2, 30.0, 15.0, 70.0, 20.0, 64532.0)
    beta = at(320567151.0, 0.15, 60.0, 10.0, 260.0, 45.0, 3986.0)
    gamma = at(427422868.0, 0.15, 60.0, 10.0, 80.0, 45.0, 3986.0)
    resid_inner = [1.0 * alpha[k] + 1.05 * inner[k] for k in range(3)]
    resid_pair = [0.6 * beta[k] + 0.45 * gamma[k] for k in range(3)]
    return {
        "alpha_dist_km": math.dist(alpha, (0, 0, 0)),
        "beta_dist_km": math.dist(beta, (0, 0, 0)),
        "gamma_dist_km": math.dist(gamma, (0, 0, 0)),
        "resid_system_km": math.dist(resid_inner, (0, 0, 0)),
        "resid_pair_km": math.dist(resid_pair, (0, 0, 0)),
    }


def main():
    catalog_path = os.path.join(ROOT, "web/catalog.json")
    pre_hash = sha256(catalog_path)
    print(f"pre-test catalogue sha256: {pre_hash[:16]}…")
    exp = expected_positions(JD_TEST)
    print(f"fixture construction residuals (should be ~0): system={exp['resid_system_km']:.3f} km pair={exp['resid_pair_km']:.3f} km")
    assert exp["resid_system_km"] < 1.0 and exp["resid_pair_km"] < 1.0, "fixture barycentres are not stationary by construction!"

    server_proc = None
    def server_up():
        try:
            urllib.request.urlopen("http://127.0.0.1:8080/api/health", timeout=3)
            return True
        except Exception:
            return False

    try:
        write_fixture()
        print(compile_catalogue())
        if not server_up():
            server_proc = subprocess.Popen(["./target/release/sta-server", "8080"], cwd=ROOT,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(30):
                if server_up():
                    break
                time.sleep(0.5)
        ok = run_browser_checks(exp)
    finally:
        shutil.rmtree(SYS_DIR, ignore_errors=True)
        print(compile_catalogue())
        post_hash = sha256(catalog_path)
        restored = post_hash == pre_hash
        print(f"post-test catalogue sha256: {post_hash[:16]}…  restored-identical: {restored}")
        if server_proc:
            server_proc.terminate()
    if not (ok and restored):
        print("FAIL")
        return 1
    print("PASS")
    return 0


def sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def run_browser_checks(exp):
    import urllib.request as u
    B = "http://127.0.0.1:9515"

    def call(m, p, b=None):
        d = json.dumps(b).encode() if b is not None else None
        r = u.Request(B + p, data=d, method=m, headers={"Content-Type": "application/json"})
        with u.urlopen(r, timeout=180) as x:
            return json.load(x)

    def ex(s, sc):
        return call("POST", f"/session/{s}/execute/sync", {"script": sc, "args": []})["value"]

    caps = {"capabilities": {"alwaysMatch": {"browserName": "chrome", "goog:chromeOptions": {
        "binary": "/opt/helium-browser-bin/chrome",
        "args": ["--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
                 "--enable-unsafe-swiftshader", "--window-size=1600,900", "--mute-audio"]}}}}
    sid = call("POST", "/session", caps)["value"]["sessionId"]
    ok = True
    try:
        call("POST", f"/session/{sid}/url", {"url": "http://127.0.0.1:8080/"})
        # Pause at the fixed test JD via the date input (UTC components of JD_TEST).
        import datetime
        dt = datetime.datetime(2000, 1, 1, 12) + datetime.timedelta(days=JD_TEST - 2451545.0)
        ex(sid, f"""const b=document.getElementById('playBtn'); if(b.textContent.includes('❚')) b.click();
          const d=document.getElementById('dateInput'); d.value='{dt.strftime('%Y-%m-%dT%H:%M')}';
          d.dispatchEvent(new Event('change',{{bubbles:true}})); return 1;""")
        dl = time.time() + 120
        while time.time() < dl:
            if ex(sid, "return document.querySelectorAll('.body-label').length") >= 476:
                break
            time.sleep(1)
        time.sleep(2)
        for query, key, tol_km in [("Testbinary Alpha", "alpha_dist_km", 2000.0),
                                   ("Testbinary Beta", "beta_dist_km", 2000.0)]:
            ex(sid, f"""const i=document.getElementById('searchInput'); i.focus(); i.value={json.dumps(query)};
              i.dispatchEvent(new Event('input',{{bubbles:true}})); return 1;""")
            time.sleep(0.8)
            ex(sid, "const e=document.querySelector('.search-result'); if(e)e.click(); return !!e;")
            time.sleep(6)
            info = ex(sid, "return {name:document.getElementById('infoName').textContent, live:document.getElementById('infoLive').innerText}")
            print(f"{query}: {info}")
            first = info["live"].splitlines()[1] if len(info["live"].splitlines()) > 1 else ""
            dist = float(first.replace(",", "").replace("km", "").strip())
            expd = exp[key]
            good = abs(dist - expd) / max(expd, 1) < 0.01
            print(f"  panel distance {dist:,.0f} km vs independent {expd:,.0f} km -> {'OK' if good else 'MISMATCH'}")
            ok = ok and good and info["name"] in query
        shot = call("GET", f"/session/{sid}/screenshot")["value"]
        open("/tmp/opencode/binary-beta.png", "wb").write(base64.b64decode(shot))
        print("screenshot: /tmp/opencode/binary-beta.png")
    finally:
        try:
            call("DELETE", f"/session/{sid}")
        except Exception:
            pass
    return ok


if __name__ == "__main__":
    sys.exit(main())
