//! Canonical catalogue schema: observations / entities / properties / models.
//!
//! The design (see PLAN.md §2) separates four concerns that hand-written
//! JS data used to mix together:
//! - **Observations** — immutable published measurements with epoch,
//!   timescale, frame and provenance. Append-only; a new catalogue
//!   release adds observations, it never rewrites old ones.
//! - **Entities** — stable internal identities (one per real body).
//! - **Properties** — physical quantities, each tied to the observation
//!   it came from, with explicit units.
//! - **Models** — versioned propagation models fitted *from*
//!   observations (Keplerian elements, osculating elements, circular
//!   approximations). Simulated positions are derived from models at
//!   query time and are never stored back as catalogue truth.
//!
//! This crate validates a source catalogue and compiles it to the
//! runtime JSON the browser consumes (`web/catalog.json`) plus a
//! provenance document (`web/catalog-provenance.json`) for the future
//! inspector. Compilation is deterministic: same inputs, same bytes.

use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};
use std::collections::{HashMap, HashSet};

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SourceCatalog {
    pub schema_version: u32,
    pub observations: Vec<Observation>,
    pub entities: Vec<Entity>,
    pub properties: Vec<Property>,
    pub models: Vec<Model>,
}

/// One published measurement record. Immutable once written.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Observation {
    pub id: String,
    pub source: String,
    pub source_id: String,
    pub entity_id: String,
    /// Authoritative epoch (Julian Date). Never hardcode a catalogue's
    /// epoch in engine code — e.g. Gaia DR3 is J2016.0, DR2 was J2015.5.
    pub epoch_jd: f64,
    /// Epoch label verbatim from the source (e.g. "J2016.0").
    pub epoch_label: String,
    /// "TT" | "TDB" | "TCB" | "UTC"
    pub timescale: String,
    pub frame: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub note: Option<String>,
}

/// A real astronomical body (or, in a separate namespace, a synthetic one).
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Entity {
    pub id: String,
    pub name: String,
    /// "star" | "planet" | "dwarf_planet" | "moon" | "minor_body" | …
    pub kind: String,
    #[serde(default)]
    pub parent_id: Option<String>,
    pub system_id: String,
    #[serde(default)]
    pub aliases: Vec<String>,
    pub color: String,
    pub texture: String,
    #[serde(default)]
    pub atmosphere: Option<Value>,
    #[serde(default)]
    pub rings: Option<Value>,
    #[serde(default)]
    pub clouds: bool,
    #[serde(default)]
    pub description: String,
    #[serde(default)]
    pub composition: String,
}

/// One physical quantity for an entity, with its source observation.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Property {
    pub entity_id: String,
    pub quantity: String,
    pub value: Value,
    pub unit: String,
    pub source_id: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub uncertainty: Option<f64>,
}

/// A versioned propagation model fitted from observations.
/// `kind`: "fixed" | "jpl2000" | "osculating" | "circular_orbit" | …
/// `params` shape depends on kind (validated in `validate`).
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Model {
    pub entity_id: String,
    pub kind: String,
    pub epoch_jd: f64,
    pub timescale: String,
    pub params: Value,
    pub fitted_from: Vec<String>,
}

/// One body's slice of the catalogue, as stored in its own JSON file
/// under `data/milkyway/<system>/…`. The directory layout mirrors the
/// physical hierarchy; `validate_placement` checks the two agree.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct BodyFile {
    pub observations: Vec<Observation>,
    pub entity: Entity,
    #[serde(default)]
    pub properties: Vec<Property>,
    pub models: Vec<Model>,
}

/// Check that a body file's path (relative to its system root, e.g.
/// `jupiter/jupiter.json` or `jupiter/moons/ganymede.json`) agrees with
/// the entity it contains: folder name == file stem == entity id, and
/// the parent implied by the path matches `parentId`.
pub fn placement_errors(rel_components: &[String], entity: &Entity) -> Vec<String> {
    let mut errs = Vec::new();
    let mut err = |m: String| errs.push(m);
    let file = rel_components.last().map(|s| s.as_str()).unwrap_or("");
    let stem = file.strip_suffix(".json").unwrap_or(file);
    if stem != entity.id {
        err(format!("placement: file stem '{stem}' != entity id '{}'", entity.id));
    }
    match rel_components.len() {
        2 => {
            // <body>/<body>.json — top-level body of the system.
            if rel_components[0] != entity.id {
                err(format!("placement: folder '{}' != entity id '{}'", rel_components[0], entity.id));
            }
            if entity.kind == "moon" {
                err(format!("placement: moon '{}' must live under its parent's moons/ folder", entity.id));
            }
            match entity.parent_id.as_deref() {
                None => {
                    if entity.kind != "star" {
                        err(format!("placement: '{}' has no parentId but is not a star", entity.id));
                    }
                }
                Some("sun") => {}
                Some(p) => err(format!("placement: top-level '{}' parentId '{p}' != 'sun'", entity.id)),
            }
        }
        3 => {
            // <parent>/moons/<moon>.json
            if rel_components[1] != "moons" {
                err(format!("placement: '{}' must be under a moons/ folder", rel_components.join("/")));
            }
            if entity.kind != "moon" {
                err(format!("placement: non-moon '{}' under moons/ folder", entity.id));
            }
            match entity.parent_id.as_deref() {
                Some(p) if p == rel_components[0] => {}
                other => err(format!(
                    "placement: moon '{}' parentId '{:?}' != folder parent '{}'",
                    entity.id, other, rel_components[0]
                )),
            }
        }
        _ => err(format!("placement: unsupported depth {} for '{}'", rel_components.len(), rel_components.join("/"))),
    }
    errs
}

/// Merge per-body slices (in deterministic path order) into one catalogue,
/// enforcing placement rules. Does not run full `validate` — callers do.
pub fn merge_slices(mut slices: Vec<(Vec<String>, BodyFile)>) -> Result<SourceCatalog, Vec<String>> {
    slices.sort_by(|a, b| a.0.cmp(&b.0));
    let mut errs = Vec::new();
    let mut cat = SourceCatalog {
        schema_version: 1,
        observations: Vec::new(),
        entities: Vec::new(),
        properties: Vec::new(),
        models: Vec::new(),
    };
    for (rel, slice) in &slices {
        errs.extend(placement_errors(rel, &slice.entity));
        cat.observations.extend(slice.observations.iter().cloned());
        cat.entities.push(slice.entity.clone());
        cat.properties.extend(slice.properties.iter().cloned());
        cat.models.extend(slice.models.iter().cloned());
    }
    if errs.is_empty() {
        Ok(cat)
    } else {
        Err(errs)
    }
}

const KINDS: &[&str] = &["star", "planet", "dwarf_planet", "moon", "minor_body"];
const MODEL_KINDS: &[&str] = &["fixed", "jpl2000", "osculating", "circular_orbit"];

fn expected_unit(quantity: &str) -> Option<&'static str> {
    Some(match quantity {
        "radius_km" => "km",
        "mass_kg" => "kg",
        "density_g_cm3" => "g/cm3",
        "gravity_m_s2" => "m/s2",
        "rotation_hours" => "h",
        "rotation_note" => "text",
        "orbital_period_days" => "d",
        "axial_tilt_deg" => "deg",
        "mean_temp" => "text",
        "moon_count" => "text",
        _ => return None,
    })
}

fn num(params: &Value, key: &str) -> Option<f64> {
    params.get(key).and_then(Value::as_f64)
}

fn finite(v: f64) -> bool {
    v.is_finite()
}

/// Validate a source catalogue. Returns all errors found (empty = valid).
pub fn validate(cat: &SourceCatalog) -> Vec<String> {
    let mut errs: Vec<String> = Vec::new();
    if cat.schema_version != 1 {
        errs.push(format!("unsupported schemaVersion {}", cat.schema_version));
    }

    // Entities: unique ids, known kinds, parents resolve, no cycles.
    let mut entity_ids: HashSet<&str> = HashSet::new();
    let mut by_id: HashMap<&str, &Entity> = HashMap::new();
    for e in &cat.entities {
        if !entity_ids.insert(e.id.as_str()) {
            errs.push(format!("duplicate entity id '{}'", e.id));
        }
        by_id.insert(e.id.as_str(), e);
        if !KINDS.contains(&e.kind.as_str()) {
            errs.push(format!("entity '{}': unknown kind '{}'", e.id, e.kind));
        }
        if let Some(p) = &e.parent_id {
            if p == &e.id {
                errs.push(format!("entity '{}' is its own parent", e.id));
            } else if !cat.entities.iter().any(|x| &x.id == p) {
                errs.push(format!("entity '{}': dangling parentId '{}'", e.id, p));
            }
        }
    }
    for e in &cat.entities {
        // Cycle walk (bounded).
        let mut cur = e.parent_id.as_deref();
        let mut steps = 0;
        while let Some(p) = cur {
            steps += 1;
            if steps > cat.entities.len() + 1 {
                errs.push(format!("entity '{}': parent cycle", e.id));
                break;
            }
            cur = by_id.get(p).and_then(|x| x.parent_id.as_deref());
        }
    }

    // Observations: unique ids, entity resolves, epoch finite.
    let mut obs_by_id: HashMap<&str, &Observation> = HashMap::new();
    for o in &cat.observations {
        if obs_by_id.insert(o.id.as_str(), o).is_some() {
            errs.push(format!("duplicate observation id '{}'", o.id));
        }
        if !entity_ids.contains(o.entity_id.as_str()) {
            errs.push(format!("observation '{}': unknown entityId '{}'", o.id, o.entity_id));
        }
        if !finite(o.epoch_jd) {
            errs.push(format!("observation '{}': non-finite epochJd", o.id));
        }
    }

    // Properties: entity + source resolve and agree, known quantity,
    // correct unit, numeric quantities are finite numbers.
    let mut seen_prop: HashSet<(String, String)> = HashSet::new();
    for p in &cat.properties {
        let key = (p.entity_id.clone(), p.quantity.clone());
        if !seen_prop.insert(key) {
            errs.push(format!("duplicate property {} for '{}'", p.quantity, p.entity_id));
        }
        if !entity_ids.contains(p.entity_id.as_str()) {
            errs.push(format!("property {}: unknown entityId '{}'", p.quantity, p.entity_id));
            continue;
        }
        match expected_unit(&p.quantity) {
            None => errs.push(format!("property: unknown quantity '{}'", p.quantity)),
            Some(u) if u != p.unit => errs.push(format!(
                "property {} for '{}': unit '{}' != expected '{}'",
                p.quantity, p.entity_id, p.unit, u
            )),
            _ => {}
        }
        match obs_by_id.get(p.source_id.as_str()) {
            None => errs.push(format!(
                "property {} for '{}': unknown sourceId '{}'",
                p.quantity, p.entity_id, p.source_id
            )),
            Some(o) if o.entity_id != p.entity_id => errs.push(format!(
                "property {} for '{}': source '{}' belongs to '{}'",
                p.quantity, p.entity_id, p.source_id, o.entity_id
            )),
            _ => {}
        }
        if p.unit != "text" {
            match p.value.as_f64() {
                Some(v) if finite(v) => {}
                _ => errs.push(format!(
                    "property {} for '{}': value is not a finite number",
                    p.quantity, p.entity_id
                )),
            }
        }
    }
    // Required properties per entity.
    for e in &cat.entities {
        for req in ["radius_km", "mass_kg"] {
            if !cat.properties.iter().any(|p| p.entity_id == e.id && p.quantity == req) {
                errs.push(format!("entity '{}': missing required property {}", e.id, req));
            }
        }
    }

    // Models: exactly one per entity, fitted-from resolves and agrees,
    // parameter sanity per kind.
    let mut model_count: HashMap<&str, usize> = HashMap::new();
    for m in &cat.models {
        *model_count.entry(m.entity_id.as_str()).or_insert(0) += 1;
        if !MODEL_KINDS.contains(&m.kind.as_str()) {
            errs.push(format!("model for '{}': unknown kind '{}'", m.entity_id, m.kind));
            continue;
        }
        if m.fitted_from.is_empty() {
            errs.push(format!("model for '{}': fittedFrom is empty", m.entity_id));
        }
        for f in &m.fitted_from {
            match obs_by_id.get(f.as_str()) {
                None => errs.push(format!("model for '{}': unknown fittedFrom '{}'", m.entity_id, f)),
                Some(o) if o.entity_id != m.entity_id => errs.push(format!(
                    "model for '{}': fittedFrom '{}' belongs to '{}'",
                    m.entity_id, f, o.entity_id
                )),
                _ => {}
            }
        }
        if !finite(m.epoch_jd) {
            errs.push(format!("model for '{}': non-finite epochJd", m.entity_id));
        }
        validate_model_params(m, &mut errs);
    }
    for e in &cat.entities {
        match model_count.get(e.id.as_str()).copied().unwrap_or(0) {
            0 => errs.push(format!("entity '{}': missing model", e.id)),
            1 => {}
            n => errs.push(format!("entity '{}': {} models (expected 1)", e.id, n)),
        }
    }

    errs
}

fn validate_model_params(m: &Model, errs: &mut Vec<String>) {
    let mut bad = |msg: &str| errs.push(format!("model for '{}': {}", m.entity_id, msg));
    match m.kind.as_str() {
        "fixed" => {}
        "jpl2000" => {
            for k in ["a", "e", "i", "l", "varpi", "omega"] {
                match num(&m.params, k) {
                    Some(v) if finite(v) => {}
                    _ => bad(&format!("jpl2000 param '{}' missing/non-finite", k)),
                }
            }
            if let Some(a) = num(&m.params, "a") {
                if a <= 0.0 { bad("jpl2000 a must be > 0"); }
            }
            if let Some(e) = num(&m.params, "e") {
                if !(0.0..1.0).contains(&e) { bad("jpl2000 e must be in [0,1)"); }
            }
            match m.params.get("rates") {
                Some(r) => {
                    for k in ["a", "e", "i", "l", "varpi", "omega"] {
                        match r.get(k).and_then(Value::as_f64) {
                            Some(v) if finite(v) => {}
                            _ => bad(&format!("jpl2000 rates.{} missing/non-finite", k)),
                        }
                    }
                }
                None => bad("jpl2000 rates missing"),
            }
        }
        "osculating" => {
            for k in ["epochJD", "a", "e", "i", "om", "w", "ma"] {
                match num(&m.params, k) {
                    Some(v) if finite(v) => {}
                    _ => bad(&format!("osculating param '{}' missing/non-finite", k)),
                }
            }
            if let Some(a) = num(&m.params, "a") {
                if a <= 0.0 { bad("osculating a must be > 0"); }
            }
            if let Some(e) = num(&m.params, "e") {
                if !(0.0..1.0).contains(&e) { bad("osculating e must be in [0,1)"); }
            }
        }
        "circular_orbit" => {
            for k in ["distanceKm", "periodDays", "inclinationDeg", "phaseDeg", "epochJd"] {
                match num(&m.params, k) {
                    Some(v) if finite(v) => {}
                    _ => bad(&format!("circular_orbit param '{}' missing/non-finite", k)),
                }
            }
            if let Some(d) = num(&m.params, "distanceKm") {
                if d <= 0.0 { bad("circular_orbit distanceKm must be > 0"); }
            }
            if let Some(p) = num(&m.params, "periodDays") {
                if p == 0.0 { bad("circular_orbit periodDays must be != 0"); }
            }
        }
        _ => {}
    }
}

fn display_type(kind: &str) -> &'static str {
    match kind {
        "star" => "Star",
        "planet" => "Planet",
        "dwarf_planet" => "Dwarf planet",
        "moon" => "Moon",
        _ => "Minor body",
    }
}

fn prop<'a>(cat: &'a SourceCatalog, entity: &str, quantity: &str) -> Option<&'a Value> {
    cat.properties
        .iter()
        .find(|p| p.entity_id == entity && p.quantity == quantity)
        .map(|p| &p.value)
}

/// Compile the runtime catalogue the browser consumes. The body objects
/// keep the exact field shapes the renderer already uses
/// (`elements` kinds jpl2000/osculating, `moonOrbit`, …) so Phase 1 is
/// a pure data-path swap with no rendering changes.
pub fn compile(cat: &SourceCatalog) -> Result<Value, Vec<String>> {
    let errs = validate(cat);
    if !errs.is_empty() {
        return Err(errs);
    }
    let models: HashMap<&str, &Model> = cat.models.iter().map(|m| (m.entity_id.as_str(), m)).collect();
    let mut bodies: Vec<Value> = Vec::new();
    let mut jpl_ids: Vec<String> = Vec::new();

    for e in &cat.entities {
        let model = models[e.id.as_str()];
        let num_or_null = |q: &str| -> Value {
            prop(cat, &e.id, q).cloned().unwrap_or(Value::Null)
        };
        let str_or = |q: &str, d: &str| -> String {
            prop(cat, &e.id, q)
                .and_then(Value::as_str)
                .unwrap_or(d)
                .to_string()
        };

        let mut body = Map::new();
        body.insert("id".into(), json!(e.id));
        body.insert("name".into(), json!(e.name));
        body.insert("type".into(), json!(display_type(&e.kind)));
        body.insert("parentId".into(), json!(e.parent_id));
        body.insert("radiusKm".into(), num_or_null("radius_km"));
        body.insert("massKg".into(), num_or_null("mass_kg"));
        body.insert("density".into(), num_or_null("density_g_cm3"));
        body.insert("gravity".into(), num_or_null("gravity_m_s2"));
        body.insert("rotationHours".into(), num_or_null("rotation_hours"));
        body.insert("rotationNote".into(), json!(str_or("rotation_note", "")));
        body.insert("orbitalPeriodDays".into(), num_or_null("orbital_period_days"));
        body.insert("axialTiltDeg".into(), num_or_null("axial_tilt_deg"));
        body.insert("meanTemp".into(), json!(str_or("mean_temp", "")));
        body.insert("moons".into(), json!(str_or("moon_count", "")));
        body.insert("color".into(), json!(e.color));
        body.insert("texture".into(), json!(e.texture));
        body.insert("atmosphere".into(), e.atmosphere.clone().unwrap_or(Value::Null));
        body.insert("rings".into(), e.rings.clone().unwrap_or(Value::Null));
        if e.clouds {
            body.insert("clouds".into(), json!(true));
        }
        body.insert("aliases".into(), json!(e.aliases));
        body.insert("description".into(), json!(e.description));
        body.insert("composition".into(), json!(e.composition));

        match model.kind.as_str() {
            "jpl2000" => {
                let mut el = Map::new();
                el.insert("kind".into(), json!("jpl2000"));
                for k in ["a", "e", "i", "l", "varpi", "omega", "rates"] {
                    el.insert(k.into(), model.params.get(k).cloned().unwrap_or(Value::Null));
                }
                body.insert("elements".into(), Value::Object(el));
                jpl_ids.push(e.id.clone());
            }
            "osculating" => {
                let mut el = Map::new();
                el.insert("kind".into(), json!("osculating"));
                for k in ["epochJD", "a", "e", "i", "om", "w", "ma"] {
                    el.insert(k.into(), model.params.get(k).cloned().unwrap_or(Value::Null));
                }
                body.insert("elements".into(), Value::Object(el));
            }
            "circular_orbit" => {
                let p = &model.params;
                body.insert("moonOrbit".into(), json!({
                    "distanceKm": num(p, "distanceKm").unwrap_or(0.0),
                    "periodDays": num(p, "periodDays").unwrap_or(0.0),
                    "inclinationDeg": num(p, "inclinationDeg").unwrap_or(0.0),
                    "phaseDeg": num(p, "phaseDeg").unwrap_or(0.0),
                    "epochJD": num(p, "epochJd").unwrap_or(2451545.0),
                }));
            }
            _ => {} // "fixed": no elements/moonOrbit keys, as before
        }
        bodies.push(Value::Object(body));
    }

    // wasmOrder MUST match the Rust ephemeris buffer order
    // (crates/ephemeris ELEMENTS: Mercury..Pluto), NOT catalogue order —
    // directory-merged entities arrive in path order. Pin it explicitly.
    const RUST_WASM_ORDER: [&str; 9] = [
        "mercury", "venus", "earth", "mars", "jupiter", "saturn", "uranus", "neptune", "pluto",
    ];
    let wasm_order: Vec<String> = RUST_WASM_ORDER
        .iter()
        .filter(|id| jpl_ids.iter().any(|j| j == *id))
        .map(|s| s.to_string())
        .collect();

    Ok(json!({
        "schemaVersion": 1,
        "wasmOrder": wasm_order,
        "bodies": bodies,
    }))
}

/// Provenance document: observations + models + entity index, for the
/// future inspector. Not consumed by the renderer yet (Phase 1).
pub fn compile_provenance(cat: &SourceCatalog) -> Value {
    json!({
        "schemaVersion": 1,
        "observations": cat.observations,
        "models": cat.models,
        "entities": cat.entities.iter().map(|e| json!({
            "id": e.id, "name": e.name, "kind": e.kind, "parentId": e.parent_id,
        })).collect::<Vec<_>>(),
        "properties": cat.properties,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    const MINIMAL: &str = r##"{
      "schemaVersion": 1,
      "observations": [{
        "id": "obs-sun", "source": "iau-nominal", "sourceId": "sun",
        "entityId": "sun", "epochJd": 2451545.0, "epochLabel": "J2000.0",
        "timescale": "TT", "frame": "barycentric (origin)"
      }],
      "entities": [{
        "id": "sun", "name": "Sun", "kind": "star", "parentId": null,
        "systemId": "solar-system", "aliases": [], "color": "#ffb84d",
        "texture": "sun", "atmosphere": null, "rings": null,
        "description": "", "composition": ""
      }],
      "properties": [
        {"entityId": "sun", "quantity": "radius_km", "value": 695700.0, "unit": "km", "sourceId": "obs-sun"},
        {"entityId": "sun", "quantity": "mass_kg", "value": 1.9885e30, "unit": "kg", "sourceId": "obs-sun"}
      ],
      "models": [{
        "entityId": "sun", "kind": "fixed", "epochJd": 2451545.0,
        "timescale": "TT", "params": {}, "fittedFrom": ["obs-sun"]
      }]
    }"##;

    fn minimal() -> SourceCatalog {
        serde_json::from_str(MINIMAL).expect("minimal catalogue parses")
    }

    #[test]
    fn minimal_validates_and_compiles() {
        let cat = minimal();
        assert!(validate(&cat).is_empty(), "{:?}", validate(&cat));
        let out = compile(&cat).expect("compiles");
        let bodies = out["bodies"].as_array().unwrap();
        assert_eq!(bodies.len(), 1);
        assert_eq!(bodies[0]["type"], "Star");
        assert_eq!(bodies[0]["radiusKm"], 695700.0);
        assert!(out["wasmOrder"].as_array().unwrap().is_empty());
    }

    #[test]
    fn duplicate_entity_rejected() {
        let mut cat = minimal();
        cat.entities.push(cat.entities[0].clone());
        assert!(validate(&cat).iter().any(|e| e.contains("duplicate entity")));
    }

    #[test]
    fn dangling_parent_rejected() {
        let mut cat = minimal();
        cat.entities[0].parent_id = Some("nowhere".into());
        assert!(validate(&cat).iter().any(|e| e.contains("dangling parentId")));
    }

    #[test]
    fn bad_eccentricity_rejected() {
        let mut cat = minimal();
        cat.models[0].kind = "jpl2000".into();
        cat.models[0].params = json!({
            "a": 1.0, "e": 1.5, "i": 0.0, "l": 0.0, "varpi": 0.0, "omega": 0.0,
            "rates": {"a":0.0,"e":0.0,"i":0.0,"l":36000.0,"varpi":0.0,"omega":0.0}
        });
        assert!(validate(&cat).iter().any(|e| e.contains("e must be in [0,1)")));
    }

    fn entity(id: &str, kind: &str, parent: Option<&str>) -> Entity {
        Entity {
            id: id.into(), name: id.into(), kind: kind.into(),
            parent_id: parent.map(|s| s.to_string()), system_id: "solar-system".into(),
            aliases: vec![], color: "#ffffff".into(), texture: id.into(),
            atmosphere: None, rings: None, clouds: false,
            description: String::new(), composition: String::new(),
        }
    }

    #[test]
    fn placement_planet_and_moon_ok() {
        let jupiter = entity("jupiter", "planet", Some("sun"));
        assert!(placement_errors(&["jupiter".into(), "jupiter.json".into()], &jupiter).is_empty());
        let ganymede = entity("ganymede", "moon", Some("jupiter"));
        assert!(placement_errors(
            &["jupiter".into(), "moons".into(), "ganymede.json".into()], &ganymede).is_empty());
        let sun = entity("sun", "star", None);
        assert!(placement_errors(&["sun".into(), "sun.json".into()], &sun).is_empty());
    }

    #[test]
    fn placement_mismatches_rejected() {
        // Moon filed under the wrong parent folder.
        let ganymede = entity("ganymede", "moon", Some("saturn"));
        assert!(!placement_errors(
            &["jupiter".into(), "moons".into(), "ganymede.json".into()], &ganymede).is_empty());
        // File stem disagrees with entity id.
        let io = entity("io", "moon", Some("jupiter"));
        assert!(!placement_errors(
            &["jupiter".into(), "moons".into(), "europa.json".into()], &io).is_empty());
        // Moon at top level.
        let moon = entity("moon", "moon", Some("earth"));
        assert!(!placement_errors(&["moon".into(), "moon.json".into()], &moon).is_empty());
    }

    #[test]
    fn merge_slices_orders_and_merges() {
        let jupiter = BodyFile {
            observations: vec![], entity: entity("jupiter", "planet", Some("sun")),
            properties: vec![], models: vec![],
        };
        let rhea = BodyFile {
            observations: vec![], entity: entity("rhea", "moon", Some("jupiter")),
            properties: vec![], models: vec![],
        };
        let cat = merge_slices(vec![
            (vec!["jupiter".into(), "moons".into(), "rhea.json".into()], rhea),
            (vec!["jupiter".into(), "jupiter.json".into()], jupiter),
        ]).expect("merge ok");
        // Path order puts the planet before its moons regardless of input order.
        assert_eq!(cat.entities.len(), 2);
        assert_eq!(cat.entities[0].id, "jupiter");
        assert_eq!(cat.entities[1].id, "rhea");
    }

    #[test]
    fn wrong_unit_rejected() {
        let mut cat = minimal();
        cat.properties[0].unit = "AU".into();
        assert!(validate(&cat).iter().any(|e| e.contains("unit")));
    }
}
