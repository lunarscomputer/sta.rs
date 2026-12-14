//! Keplerian ephemeris engine.
//!
//! Computes heliocentric ecliptic (J2000) positions and velocities for the
//! eight major planets and Pluto from the JPL *Keplerian Elements for
//! Approximate Positions of the Major Planets* (Standish 1992, Table 1,
//! valid 1800-2050). Elements are given at J2000 with rates per Julian
//! century, then propagated to the requested date, Kepler's equation is
//! solved by Newton-Raphson iteration, and the orbital-plane coordinates
//! are rotated into the ecliptic J2000 frame.
//!
//! Accuracy: Table 1 elements reproduce planet positions to within a few
//! arc-minutes over 1800-2050 (better for the inner planets in the
//! near term). This is an *approximate* ephemeris, not DE440 integration;
//! it is ideal for visualisation and education and is labelled as such
//! in the UI. The fourth entry is the Earth-Moon barycentre (EM Bary),
//! as in the JPL tables.
//!
//! This crate compiles both as a native library (used by the HTTP
//! server's `/api/ephemeris` endpoint) and as a `wasm32-unknown-unknown`
//! cdylib (loaded directly by the browser, no wasm-bindgen needed).

/// Semi-major axis [AU], eccentricity, inclination [deg], mean longitude
/// [deg], longitude of perihelion [deg], longitude of ascending node
/// [deg] — and their rates of change per Julian century.
#[derive(Clone, Copy, Debug)]
pub struct Elements {
    pub name: &'static str,
    pub a: f64,
    pub e: f64,
    pub i_deg: f64,
    pub l_deg: f64,
    pub varpi_deg: f64,
    pub omega_deg: f64,
    pub a_rate: f64,
    pub e_rate: f64,
    pub i_rate: f64,
    pub l_rate: f64,
    pub varpi_rate: f64,
    pub omega_rate: f64,
}

/// JPL Standish (1992) Table 1. Index 2 is the Earth-Moon barycentre.
pub const ELEMENTS: [Elements; 9] = [
    // Mercury
    Elements { name: "Mercury", a: 0.387_099_27, e: 0.205_635_93, i_deg: 7.004_979_02, l_deg: 252.250_323_50, varpi_deg: 77.457_796_28, omega_deg: 48.330_765_93, a_rate: 0.000_000_37, e_rate: 0.000_019_06, i_rate: -0.005_947_49, l_rate: 149_472.674_111_75, varpi_rate: 0.160_476_89, omega_rate: -0.125_340_81 },
    // Venus
    Elements { name: "Venus", a: 0.723_335_66, e: 0.006_776_72, i_deg: 3.394_676_05, l_deg: 181.979_099_50, varpi_deg: 131.602_467_18, omega_deg: 76.679_842_55, a_rate: 0.000_003_90, e_rate: -0.000_041_07, i_rate: -0.000_788_90, l_rate: 58_517.815_387_29, varpi_rate: 0.002_683_29, omega_rate: -0.277_694_18 },
    // Earth-Moon barycentre
    Elements { name: "Earth", a: 1.000_002_61, e: 0.016_711_23, i_deg: -0.000_015_31, l_deg: 100.464_571_66, varpi_deg: 102.937_681_93, omega_deg: 0.0, a_rate: 0.000_005_62, e_rate: -0.000_043_92, i_rate: -0.012_946_68, l_rate: 35_999.372_449_81, varpi_rate: 0.323_273_64, omega_rate: 0.0 },
    // Mars
    Elements { name: "Mars", a: 1.523_710_34, e: 0.093_394_10, i_deg: 1.849_691_42, l_deg: -4.553_432_05, varpi_deg: -23.943_629_59, omega_deg: 49.559_538_91, a_rate: 0.000_018_47, e_rate: 0.000_078_82, i_rate: -0.008_131_31, l_rate: 19_140.302_684_99, varpi_rate: 0.444_410_88, omega_rate: -0.292_573_43 },
    // Jupiter
    Elements { name: "Jupiter", a: 5.202_887_00, e: 0.048_386_24, i_deg: 1.304_396_95, l_deg: 34.396_440_51, varpi_deg: 14.728_479_83, omega_deg: 100.473_909_09, a_rate: -0.000_116_07, e_rate: -0.000_132_53, i_rate: -0.001_837_14, l_rate: 3_034.746_127_75, varpi_rate: 0.212_526_68, omega_rate: 0.204_691_06 },
    // Saturn
    Elements { name: "Saturn", a: 9.536_675_94, e: 0.053_861_79, i_deg: 2.485_991_87, l_deg: 49.954_244_23, varpi_deg: 92.598_878_31, omega_deg: 113.662_424_48, a_rate: -0.001_250_60, e_rate: -0.000_509_91, i_rate: 0.001_936_09, l_rate: 1_222.493_622_01, varpi_rate: -0.418_972_16, omega_rate: -0.288_677_94 },
    // Uranus
    Elements { name: "Uranus", a: 19.189_164_64, e: 0.047_257_44, i_deg: 0.772_637_83, l_deg: 313.238_104_51, varpi_deg: 170.954_276_30, omega_deg: 74.016_925_03, a_rate: -0.001_961_76, e_rate: -0.000_043_97, i_rate: -0.002_429_39, l_rate: 428.482_027_85, varpi_rate: 0.408_052_81, omega_rate: 0.042_405_89 },
    // Neptune
    Elements { name: "Neptune", a: 30.069_922_76, e: 0.008_590_48, i_deg: 1.770_043_47, l_deg: -55.120_029_69, varpi_deg: 44.964_762_27, omega_deg: 131.784_225_74, a_rate: 0.000_262_91, e_rate: 0.000_051_05, i_rate: 0.000_353_72, l_rate: 218.459_453_25, varpi_rate: -0.322_414_64, omega_rate: -0.065_857_43 },
    // Pluto (dwarf planet; Table 1 row)
    Elements { name: "Pluto", a: 39.482_116_75, e: 0.248_827_30, i_deg: 17.140_012_06, l_deg: 238.929_038_33, varpi_deg: 224.068_916_29, omega_deg: 110.303_936_84, a_rate: -0.000_315_96, e_rate: 0.000_051_70, i_rate: -0.875_283_74, l_rate: 145.207_805_15, varpi_rate: -0.040_629_42, omega_rate: -0.011_834_82 },
];

const DEG2RAD: f64 = core::f64::consts::PI / 180.0;
/// Gaussian gravitational constant, AU^(3/2)/day (GM_sun = k^2 in these units).
const K_GAUSS: f64 = 0.017_202_098_95;
/// Julian Date of J2000.0 (2000-01-01 12:00 TT).
pub const J2000: f64 = 2_451_545.0;

fn wrap_pi(mut x: f64) -> f64 {
    while x > core::f64::consts::PI {
        x -= 2.0 * core::f64::consts::PI;
    }
    while x < -core::f64::consts::PI {
        x += 2.0 * core::f64::consts::PI;
    }
    x
}

/// Solve Kepler's equation `E - e*sin(E) = M` for eccentric anomaly E
/// (radians) by Newton-Raphson iteration. Converges to <1e-12 rad.
pub fn kepler_solve(mean_anomaly: f64, ecc: f64) -> f64 {
    let m = wrap_pi(mean_anomaly);
    let mut e_anom = m + ecc * m.sin();
    for _ in 0..24 {
        let f = e_anom - ecc * e_anom.sin() - m;
        let fp = 1.0 - ecc * e_anom.cos();
        let step = f / fp;
        e_anom -= step;
        if step.abs() < 1e-13 {
            break;
        }
    }
    e_anom
}

/// Elements propagated to `t` Julian centuries past J2000.
/// Returns (a [AU], e, I, L, varpi, Omega) with angles in radians.
fn elements_at(el: &Elements, t: f64) -> (f64, f64, f64, f64, f64, f64) {
    (
        el.a + el.a_rate * t,
        el.e + el.e_rate * t,
        (el.i_deg + el.i_rate * t) * DEG2RAD,
        (el.l_deg + el.l_rate * t) * DEG2RAD,
        (el.varpi_deg + el.varpi_rate * t) * DEG2RAD,
        (el.omega_deg + el.omega_rate * t) * DEG2RAD,
    )
}

/// Heliocentric ecliptic J2000 position [AU] and velocity [AU/day] of one
/// body at Julian Date `jd`, plus its true anomaly [rad].
pub fn position_velocity(
    el: &Elements,
    jd: f64,
) -> ([f64; 3], [f64; 3], f64) {
    let t = (jd - J2000) / 36_525.0;
    let (a, e, inc, l_mean, varpi, omega) = elements_at(el, t);

    let arg_peri = varpi - omega; // argument of perihelion ω
    let mean_anom = l_mean - varpi; // M
    let e_anom = kepler_solve(mean_anom, e);

    let cos_e = e_anom.cos();
    let sin_e = e_anom.sin();
    let sqrt_1me2 = (1.0 - e * e).sqrt();

    // Position in the orbital plane (perifocal), origin at the focus (Sun).
    let xp = a * (cos_e - e);
    let yp = a * sqrt_1me2 * sin_e;

    let true_anom = (sqrt_1me2 * sin_e).atan2(cos_e - e);

    // Velocity in the orbital plane. n = k / a^(3/2) [rad/day];
    // dE/dt = n / (1 - e cosE).
    let n = K_GAUSS / a.powf(1.5);
    let de_dt = n / (1.0 - e * cos_e);
    let vxp = -a * sin_e * de_dt;
    let vyp = a * sqrt_1me2 * cos_e * de_dt;

    // Rotate perifocal -> ecliptic J2000: R3(-Ω) R1(-I) R3(-ω)
    // Implemented as three explicit axis rotations applied to (x, y, z).
    let rot = |x: f64, y: f64, vx: f64, vy: f64| -> ([f64; 3], [f64; 3]) {
        // (1) rotate by argument of perihelion about z
        let (cw, sw) = (arg_peri.cos(), arg_peri.sin());
        let x1 = cw * x - sw * y;
        let y1 = sw * x + cw * y;
        let vx1 = cw * vx - sw * vy;
        let vy1 = sw * vx + cw * vy;
        // (2) rotate by inclination about x
        let (ci, si) = (inc.cos(), inc.sin());
        let y2 = ci * y1;
        let z2 = si * y1;
        let vy2 = ci * vy1;
        let vz2 = si * vy1;
        // (3) rotate by longitude of ascending node about z
        let (co, so) = (omega.cos(), omega.sin());
        let x3 = co * x1 - so * y2;
        let y3 = so * x1 + co * y2;
        (
            [x3, y3, z2],
            [co * vx1 - so * vy2, so * vx1 + co * vy2, vz2],
        )
    };

    let (pos, vel) = rot(xp, yp, vxp, vyp);
    (pos, vel, true_anom)
}

/// All bodies at `jd`: (name, position AU, velocity AU/day) per entry.
/// Order matches [`ELEMENTS`] (Mercury … Pluto; index 2 = EM barycentre).
pub fn all_bodies(jd: f64) -> [(&'static str, [f64; 3], [f64; 3]); 9] {
    let mut out = [("", [0.0; 3], [0.0; 3]); 9];
    for (i, el) in ELEMENTS.iter().enumerate() {
        let (p, v, _nu) = position_velocity(el, jd);
        out[i] = (el.name, p, v);
    }
    out
}

/// Julian Date from Unix seconds (1970-01-01 00:00 UTC = JD 2440587.5).
#[no_mangle]
pub extern "C" fn julian_date_from_unix(unix_seconds: f64) -> f64 {
    unix_seconds / 86_400.0 + 2_440_587.5
}

/// Solve Kepler's equation. Exported for the browser (and tests).
#[no_mangle]
pub extern "C" fn kepler_solve_wasm(mean_anomaly_rad: f64, ecc: f64) -> f64 {
    kepler_solve(mean_anomaly_rad, ecc)
}

/// Number of bodies in the ephemeris table.
#[no_mangle]
pub extern "C" fn body_count() -> i32 {
    ELEMENTS.len() as i32
}

// Static result buffer read by JS via WASM linear memory.
// Layout per body (9 bodies × 6 f64 = 54): x, y, z [AU], vx, vy, vz [AU/day].
static mut BUFFER: [f64; 54] = [0.0; 54];

/// Compute all positions/velocities at `jd` into the static buffer and
/// return a pointer to it (as a WASM i32 byte offset). JS reads the
/// Float64 view of linear memory starting at that offset.
#[no_mangle]
pub extern "C" fn compute_ephemeris(jd: f64) -> *const f64 {
    #[allow(static_mut_refs)]
    unsafe {
        for (i, el) in ELEMENTS.iter().enumerate() {
            let (p, v, _nu) = position_velocity(el, jd);
            BUFFER[i * 6] = p[0];
            BUFFER[i * 6 + 1] = p[1];
            BUFFER[i * 6 + 2] = p[2];
            BUFFER[i * 6 + 3] = v[0];
            BUFFER[i * 6 + 4] = v[1];
            BUFFER[i * 6 + 5] = v[2];
        }
        BUFFER.as_ptr()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn kepler_roundtrip() {
        for e in [0.0, 0.1, 0.249, 0.44] {
            for m in [-3.0, -1.0, 0.0, 0.7, 2.9] {
                let e_anom = kepler_solve(m, e);
                let residual = e_anom - e * e_anom.sin() - wrap_pi(m);
                assert!(residual.abs() < 1e-10, "e={e} m={m} residual={residual}");
            }
        }
    }

    #[test]
    fn earth_near_1au_at_j2000() {
        // EM barycentre distance from Sun at J2000 is ~0.983 AU
        // (early January, just past perihelion on ~Jan 3).
        let (p, v, _nu) = position_velocity(&ELEMENTS[2], J2000);
        let r = (p[0] * p[0] + p[1] * p[1] + p[2] * p[2]).sqrt();
        assert!((0.98..0.99).contains(&r), "r={r}");
        // Orbital speed ~29.8 km/s = 0.0172 AU/day.
        let speed = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt();
        assert!(speed > 0.0168 && speed < 0.0176, "speed={speed}");
    }

    #[test]
    fn mercury_orbit_bounds() {
        // Over a full orbit sampled finely, Mercury's heliocentric
        // distance stays within [a(1-e), a(1+e)].
        let (a, e) = (ELEMENTS[0].a, ELEMENTS[0].e);
        for i in 0..200 {
            let jd = J2000 + (i as f64) * 0.5;
            let (p, _, _) = position_velocity(&ELEMENTS[0], jd);
            let r = (p[0] * p[0] + p[1] * p[1] + p[2] * p[2]).sqrt();
            assert!(r > a * (1.0 - e) - 1e-6 && r < a * (1.0 + e) + 1e-6, "r={r}");
        }
    }
}
