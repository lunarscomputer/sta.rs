//! sta-catalog CLI: validate a source catalogue and compile it.
//!
//! Usage:
//!   sta-catalog [source.json] [out.json] [provenance.json]
//! Defaults:
//!   catalog/sources/solar-system.json
//!   web/catalog.json
//!   web/catalog-provenance.json
//!
//! Exit code 1 (with every validation error printed) if the source is
//! invalid; nothing is written in that case.

use std::process::ExitCode;

fn main() -> ExitCode {
    let mut args = std::env::args().skip(1);
    let source_path = args.next().unwrap_or_else(|| "catalog/sources/solar-system.json".into());
    let out_path = args.next().unwrap_or_else(|| "web/catalog.json".into());
    let prov_path = args.next().unwrap_or_else(|| "web/catalog-provenance.json".into());

    let text = match std::fs::read_to_string(&source_path) {
        Ok(t) => t,
        Err(e) => {
            eprintln!("sta-catalog: cannot read {source_path}: {e}");
            return ExitCode::FAILURE;
        }
    };
    let cat: sta_catalog::SourceCatalog = match serde_json::from_str(&text) {
        Ok(c) => c,
        Err(e) => {
            eprintln!("sta-catalog: parse error in {source_path}: {e}");
            return ExitCode::FAILURE;
        }
    };

    let errors = sta_catalog::validate(&cat);
    if !errors.is_empty() {
        eprintln!("sta-catalog: {} validation error(s) in {source_path}:", errors.len());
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
