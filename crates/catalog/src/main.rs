//! sta-catalog CLI: validate a catalogue source and compile it.
//!
//! Usage:
//!   sta-catalog [source] [out.json] [provenance.json]
//!
//! `source` may be:
//!   - a directory (default `data/milkyway/solar-system`): every
//!     `*.json` per-body file under it is discovered recursively,
//!     placement-checked against the directory hierarchy, merged in
//!     deterministic path order, validated, and compiled;
//!   - a single legacy SourceCatalog JSON file.
//!
//! Defaults: data/milkyway/solar-system, web/catalog.json,
//! web/catalog-provenance.json. Exit 1 (all errors printed, nothing
//! written) if the source is invalid.

use std::path::{Path, PathBuf};
use std::process::ExitCode;

fn collect_json_files(dir: &Path, base: &Path, out: &mut Vec<PathBuf>) {
    let mut entries: Vec<PathBuf> = match std::fs::read_dir(dir) {
        Ok(rd) => rd.flatten().map(|e| e.path()).collect(),
        Err(_) => return,
    };
    entries.sort();
    for p in entries {
        if p.is_dir() {
            collect_json_files(&p, base, out);
        } else if p.extension().map(|e| e == "json").unwrap_or(false) {
            out.push(p);
        }
    }
    let _ = base;
}

fn load_source_dir(dir: &Path) -> Result<sta_catalog::SourceCatalog, Vec<String>> {
    let mut files = Vec::new();
    collect_json_files(dir, dir, &mut files);
    if files.is_empty() {
        return Err(vec![format!("no .json body files found under {}", dir.display())]);
    }
    let mut slices = Vec::new();
    for f in &files {
        let text = std::fs::read_to_string(f)
            .map_err(|e| vec![format!("cannot read {}: {e}", f.display())])?;
        let slice: sta_catalog::BodyFile = serde_json::from_str(&text)
            .map_err(|e| vec![format!("parse error in {}: {e}", f.display())])?;
        let rel: Vec<String> = f
            .strip_prefix(dir)
            .unwrap_or(f)
            .components()
            .map(|c| c.as_os_str().to_string_lossy().into_owned())
            .collect();
        slices.push((rel, slice));
    }
    sta_catalog::merge_slices(slices)
}

fn main() -> ExitCode {
    let mut args = std::env::args().skip(1);
    let source = args.next().unwrap_or_else(|| "data/milkyway/solar-system".into());
    let out_path = args.next().unwrap_or_else(|| "web/catalog.json".into());
    let prov_path = args.next().unwrap_or_else(|| "web/catalog-provenance.json".into());
    let source_path = Path::new(&source);

    let cat = if source_path.is_dir() {
        match load_source_dir(source_path) {
            Ok(c) => c,
            Err(es) => {
                eprintln!("sta-catalog: {} error(s) loading {source}:", es.len());
                for e in &es {
                    eprintln!("  - {e}");
                }
                return ExitCode::FAILURE;
            }
        }
    } else {
        let text = match std::fs::read_to_string(source_path) {
            Ok(t) => t,
            Err(e) => {
                eprintln!("sta-catalog: cannot read {source}: {e}");
                return ExitCode::FAILURE;
            }
        };
        match serde_json::from_str::<sta_catalog::SourceCatalog>(&text) {
            Ok(c) => c,
            Err(e) => {
                eprintln!("sta-catalog: parse error in {source}: {e}");
                return ExitCode::FAILURE;
            }
        }
    };

    let errors = sta_catalog::validate(&cat);
    if !errors.is_empty() {
        eprintln!("sta-catalog: {} validation error(s) in {source}:", errors.len());
        for e in &errors {
            eprintln!("  - {e}");
        }
        return ExitCode::FAILURE;
    }

    let compiled = match sta_catalog::compile(&cat) {
        Ok(v) => v,
        Err(es) => {
            eprintln!("sta-catalog: compile failed:");
            for e in &es {
                eprintln!("  - {e}");
            }
            return ExitCode::FAILURE;
        }
    };
    let provenance = sta_catalog::compile_provenance(&cat);

    for (path, value) in [(&out_path, &compiled), (&prov_path, &provenance)] {
        let text = serde_json::to_string_pretty(value).unwrap() + "\n";
        if let Err(e) = std::fs::write(path, text) {
            eprintln!("sta-catalog: cannot write {path}: {e}");
            return ExitCode::FAILURE;
        }
    }

    let bodies = compiled["bodies"].as_array().map(|b| b.len()).unwrap_or(0);
    let wasm = compiled["wasmOrder"].as_array().map(|b| b.len()).unwrap_or(0);
    println!(
        "sta-catalog: {bodies} entities, {} observations, {} properties, {} models -> {out_path} (+ provenance {prov_path}); wasmOrder={wasm}",
        cat.observations.len(),
        cat.properties.len(),
        cat.models.len(),
    );
    ExitCode::SUCCESS
}
