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

use std::path::Path;
use std::process::ExitCode;

fn main() -> ExitCode {
    let mut args = std::env::args().skip(1);
    let source = args.next().unwrap_or_else(|| "data/milkyway/solar-system".into());
    let out_path = args.next().unwrap_or_else(|| "web/catalog.json".into());
    let prov_path = args.next().unwrap_or_else(|| "web/catalog-provenance.json".into());
    let source_path = Path::new(&source);

    let cat = if source_path.is_dir() {
        match sta_catalog::load_source_dir(source_path) {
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
