//! sta.rs HTTP server — standard library only, no external crates.
//!
//! Serves the static web app from `web/` and exposes the Rust ephemeris
//! engine over JSON:
//!   GET /api/health
//!   GET /api/ephemeris?jd=2460000.5
//!     -> {"jd":...,"frame":"heliocentric ecliptic J2000",
//!         "units":{"position":"AU","velocity":"AU/day"},
//!         "bodies":[{"name":"Mercury","x":..,"y":..,"z":..,
//!                     "vx":..,"vy":..,"vz":..}, ...]}
//!
//! Usage: sta-server [port]      (default 8080, or $PORT)
//! Env:   WEB_ROOT (default ./web), HOST (default 127.0.0.1)

use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::thread;

fn mime(path: &Path) -> &'static str {
    match path.extension().and_then(|e| e.to_str()) {
        Some("html") => "text/html; charset=utf-8",
        Some("css") => "text/css; charset=utf-8",
        Some("js") => "text/javascript; charset=utf-8",
        Some("wasm") => "application/wasm",
        Some("json") => "application/json",
        Some("svg") => "image/svg+xml",
        Some("png") => "image/png",
        Some("jpg") | Some("jpeg") => "image/jpeg",
        Some("ico") => "image/x-icon",
        Some("woff2") => "font/woff2",
        Some("md") => "text/markdown; charset=utf-8",
        _ => "application/octet-stream",
    }
}

fn respond(stream: &mut TcpStream, status: u16, ctype: &str, body: &[u8]) {
    let reason = match status {
        200 => "OK",
        400 => "Bad Request",
        403 => "Forbidden",
        404 => "Not Found",
        405 => "Method Not Allowed",
        _ => "Error",
    };
    let head = format!(
        "HTTP/1.1 {status} {reason}\r\nContent-Type: {ctype}\r\nContent-Length: {}\r\nConnection: close\r\nCache-Control: no-cache\r\n\r\n",
        body.len()
    );
    let _ = stream.write_all(head.as_bytes());
    let _ = stream.write_all(body);
}

fn respond_text(stream: &mut TcpStream, status: u16, text: &str) {
    respond(stream, status, "text/plain; charset=utf-8", text.as_bytes());
}

/// Resolve a URL path to a file under `web_root`, rejecting traversal.
/// `/ephemeris.wasm` also falls back to the cargo wasm build output.
fn resolve(web_root: &Path, url_path: &str) -> Option<PathBuf> {
    if url_path == "/ephemeris.wasm" {
        let preferred = web_root.join("ephemeris.wasm");
        if preferred.exists() {
            return Some(preferred);
        }
        let built = Path::new("target/wasm32-unknown-unknown/release/ephemeris.wasm");
        if built.exists() {
            return Some(built.to_path_buf());
        }
        return None;
    }
    let rel = url_path.trim_start_matches('/');
    let rel = if rel.is_empty() { "index.html" } else { rel };
    let candidate = web_root.join(rel);
    let root_canon = web_root.canonicalize().ok()?;
    let canon = candidate.canonicalize().ok()?;
    if canon.starts_with(&root_canon) {
        Some(canon)
    } else {
        None
    }
}

fn query_param(query: &str, key: &str) -> Option<String> {
    for pair in query.split('&') {
        if let Some((k, v)) = pair.split_once('=') {
            if k == key {
                return Some(v.to_string());
            }
        }
    }
    None
}

fn ephemeris_json(jd: f64) -> String {
    let bodies = ephemeris::all_bodies(jd);
    let mut items = String::new();
    for (i, (name, p, v)) in bodies.iter().enumerate() {
        if i > 0 {
            items.push_str(",");
        }
        items.push_str(&format!(
            "{{\"name\":\"{name}\",\"x\":{:.10},\"y\":{:.10},\"z\":{:.10},\"vx\":{:.12},\"vy\":{:.12},\"vz\":{:.12}}}",
            p[0], p[1], p[2], v[0], v[1], v[2]
        ));
    }
    format!(
        "{{\"jd\":{jd},\"frame\":\"heliocentric ecliptic J2000\",\"units\":{{\"position\":\"AU\",\"velocity\":\"AU/day\"}},\"bodies\":[{items}]}}"
    )
}

fn handle(mut stream: TcpStream, web_root: PathBuf) {
    let _ = stream.set_read_timeout(Some(std::time::Duration::from_secs(10)));
    let mut reader = BufReader::new(match stream.try_clone() {
        Ok(s) => s,
        Err(_) => return,
    });
    let mut request_line = String::new();
    if reader.read_line(&mut request_line).is_err() {
        return;
    }
    // Drain headers (not needed, but keeps the connection clean).
    let mut line = String::new();
    loop {
        line.clear();
        match reader.read_line(&mut line) {
            Ok(0) | Err(_) => break,
            Ok(_) => {
                if line == "\r\n" || line == "\n" {
                    break;
                }
            }
        }
    }

    let mut parts = request_line.split_whitespace();
    let method = parts.next().unwrap_or("");
    let target = parts.next().unwrap_or("/");
    if method != "GET" && method != "HEAD" {
        respond_text(&mut stream, 405, "Method Not Allowed\n");
        return;
    }
    let (path, query) = match target.split_once('?') {
        Some((p, q)) => (p, q),
        None => (target, ""),
    };

    if path == "/api/health" {
        respond(
            &mut stream,
            200,
            "application/json",
            b"{\"status\":\"ok\",\"engine\":\"rust\",\"crate\":\"ephemeris\"}",
        );
        return;
    }
    if path == "/api/ephemeris" {
        match query_param(query, "jd").and_then(|s| s.parse::<f64>().ok()) {
            Some(jd) if jd.is_finite() => {
                let body = ephemeris_json(jd);
                respond(&mut stream, 200, "application/json", body.as_bytes());
            }
            _ => respond_text(
                &mut stream,
                400,
                "{\"error\":\"missing or invalid ?jd=<julian date>\"}\n",
            ),
        }
        return;
    }

    match resolve(&web_root, path) {
        Some(file) => {
            let mut f = match std::fs::File::open(&file) {
                Ok(f) => f,
                Err(_) => {
                    respond_text(&mut stream, 404, "Not Found\n");
                    return;
                }
            };
            let mut buf = Vec::new();
            if f.read_to_end(&mut buf).is_err() {
                respond_text(&mut stream, 404, "Not Found\n");
                return;
            }
            respond(&mut stream, 200, mime(&file), &buf);
        }
        None => respond_text(&mut stream, 404, "Not Found\n"),
    }
}

/// Load orbital elements from the canonical catalogue (the ephemeris
/// engine ships no built-in table) and inject them into the engine.
/// Fails fast: a server with wrong/empty ephemeris data is worse than
/// no server. Set CATALOG_DIR to override the default source tree.
fn load_elements_from_catalogue() {
    let dir = std::env::var("CATALOG_DIR")
        .unwrap_or_else(|_| "data/milkyway/solar-system".to_string());
    let cat = match sta_catalog::load_source_dir(Path::new(&dir)) {
        Ok(c) => c,
        Err(es) => {
            eprintln!("sta-server: cannot load catalogue from {dir}: {es:?}");
            std::process::exit(1);
        }
    };
    let errs = sta_catalog::validate(&cat);
    if !errs.is_empty() {
        eprintln!("sta-server: catalogue in {dir} is invalid:");
        for e in &errs {
            eprintln!("  - {e}");
        }
        std::process::exit(1);
    }
    let g = |v: &serde_json::Value, k: &str| v.get(k).and_then(|x| x.as_f64()).unwrap_or(0.0);
    let mut list: Vec<ephemeris::Elements> = Vec::new();
    for id in sta_catalog::RUST_WASM_ORDER {
        let Some(m) = cat.models.iter().find(|m| m.entity_id == id && m.kind == "jpl2000") else {
            continue;
        };
        let name: &'static str = Box::leak(
            cat.entities
                .iter()
                .find(|e| e.id == id)
                .map(|e| e.name.clone())
                .unwrap_or_else(|| id.to_string())
                .into_boxed_str(),
        );
        let rates = m.params.get("rates");
        let gr = |k: &str| rates.and_then(|r| r.get(k)).and_then(|x| x.as_f64()).unwrap_or(0.0);
        list.push(ephemeris::Elements {
            name,
            a: g(&m.params, "a"), e: g(&m.params, "e"), i_deg: g(&m.params, "i"),
            l_deg: g(&m.params, "l"), varpi_deg: g(&m.params, "varpi"), omega_deg: g(&m.params, "omega"),
            a_rate: gr("a"), e_rate: gr("e"), i_rate: gr("i"), l_rate: gr("l"),
            varpi_rate: gr("varpi"), omega_rate: gr("omega"),
        });
    }
    ephemeris::set_runtime_elements(&list);
    println!("catalogue: loaded {} ephemeris bodies from {dir}", list.len());
}

fn main() {
    load_elements_from_catalogue();
    let port: u16 = std::env::args()
        .nth(1)
        .and_then(|a| a.parse().ok())
        .or_else(|| std::env::var("PORT").ok().and_then(|p| p.parse().ok()))
        .unwrap_or(8080);
    let host = std::env::var("HOST").unwrap_or_else(|_| "127.0.0.1".to_string());
    let web_root = PathBuf::from(
        std::env::var("WEB_ROOT").unwrap_or_else(|_| "web".to_string()),
    );
    if !web_root.join("index.html").exists() {
        eprintln!(
            "warning: {}/index.html not found — run from the workspace root or set WEB_ROOT",
            web_root.display()
        );
    }
    let listener = TcpListener::bind((host.as_str(), port))
        .unwrap_or_else(|e| panic!("failed to bind {host}:{port}: {e}"));
    println!("sta.rs  Solar System (Rust ephemeris + static web)");
    println!("         http://{host}:{port}/");
    println!("         GET  /api/ephemeris?jd=2460000.5");
    for stream in listener.incoming() {
        match stream {
            Ok(s) => {
                let root = web_root.clone();
                thread::spawn(move || handle(s, root));
            }
            Err(e) => eprintln!("connection error: {e}"),
        }
    }
}
