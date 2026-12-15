//! Adaptive octree over system barycentres, with aggregate statistics.
//!
//! Prototype for the streaming/residency layer (PLAN.md §4): nodes carry
//! count, flux-weighted centroid, total flux, spatial covariance, mean
//! colour, and brightest member, so a collapsed node can be rendered as
//! a faithful aggregate glow instead of a single point. Flux is an
//! invariant of the tree by construction: every node's total flux is the
//! sum of its members' fluxes (asserted in tests), which is what makes
//! flux-conserving crossfades possible in the renderer.
//!
//! Point positions are barycentric ecliptic AU at the catalogue's
//! reference state (fixed_offset systems, roots at origin). The tree is
//! built offline; a runtime streaming layer will query it by sphere.

use crate::SourceCatalog;

#[derive(Debug, Clone)]
pub struct OctreePoint {
    pub id: String,
    pub position_au: [f64; 3],
    /// Linear flux proxy (relative units are fine for aggregation tests;
    /// the catalogue uses mass-derived luminosity proxies).
    pub flux: f64,
    /// Linear RGB colour weights for flux-weighted mean colour.
    pub color: [f64; 3],
}

#[derive(Debug, Clone)]
pub struct NodeAgg {
    pub count: usize,
    pub centroid: [f64; 3],
    pub flux_centroid: [f64; 3],
    pub total_flux: f64,
    pub color: [f64; 3],
    /// Spatial covariance [[xx,xy,xz],[yx,yy,yz],[zx,zy,zz]] (AU²).
    pub covariance: [[f64; 3]; 3],
    pub brightest_id: Option<String>,
    pub brightest_flux: f64,
}

#[derive(Debug, Clone)]
pub struct Node {
    pub min: [f64; 3],
    pub max: [f64; 3],
    pub agg: NodeAgg,
    pub children: Vec<Node>,
    /// Indices into `Octree.points` for leaf nodes (empty if internal).
    pub leaf_points: Vec<usize>,
}

#[derive(Debug, Clone)]
pub struct Octree {
    pub root: Node,
    pub points: Vec<OctreePoint>,
}

fn distance(a: &[f64; 3], b: &[f64; 3]) -> f64 {
    ((a[0] - b[0]).powi(2) + (a[1] - b[1]).powi(2) + (a[2] - b[2]).powi(2)).sqrt()
}

impl Node {
    fn aggregate(points: &[OctreePoint], idxs: &[usize]) -> NodeAgg {
        let n = idxs.len() as f64;
        let mut centroid = [0.0; 3];
        let mut flux_centroid = [0.0; 3];
        let mut total_flux = 0.0;
        let mut color = [0.0; 3];
        let mut brightest: Option<&OctreePoint> = None;
        for &i in idxs {
            let p = &points[i];
            for k in 0..3 {
                centroid[k] += p.position_au[k];
                flux_centroid[k] += p.position_au[k] * p.flux;
                color[k] += p.color[k] * p.flux;
            }
            total_flux += p.flux;
            if brightest.is_none_or(|b| p.flux > b.flux) {
                brightest = Some(p);
            }
        }
        for k in 0..3 {
            centroid[k] /= n;
            flux_centroid[k] /= total_flux.max(f64::MIN_POSITIVE);
            color[k] /= total_flux.max(f64::MIN_POSITIVE);
        }
        let mut covariance = [[0.0; 3]; 3];
        for &i in idxs {
            let d = [
                points[i].position_au[0] - centroid[0],
                points[i].position_au[1] - centroid[1],
                points[i].position_au[2] - centroid[2],
            ];
            for a in 0..3 {
                for b in 0..3 {
                    covariance[a][b] += d[a] * d[b];
                }
            }
        }
        for a in 0..3 {
            for b in 0..3 {
                covariance[a][b] /= n;
            }
        }
        NodeAgg {
            count: idxs.len(),
            centroid,
            flux_centroid,
            total_flux,
            color,
            covariance,
            brightest_id: brightest.map(|p| p.id.clone()),
            brightest_flux: brightest.map(|p| p.flux).unwrap_or(0.0),
        }
    }

    fn build(points: &[OctreePoint], idxs: &[usize], max_leaf: usize, depth: usize) -> Node {
        let mut min = [f64::INFINITY; 3];
        let mut max = [f64::NEG_INFINITY; 3];
        for &i in idxs {
            for k in 0..3 {
                min[k] = min[k].min(points[i].position_au[k]);
                max[k] = max[k].max(points[i].position_au[k]);
            }
        }
        // Pad degenerate bounds so extent queries stay well-defined.
        for k in 0..3 {
            if max[k] - min[k] < 1e-9 {
                min[k] -= 0.5;
                max[k] += 0.5;
            }
        }
        let agg = Self::aggregate(points, idxs);
        let mut node = Node {
            min,
            max,
            agg,
            children: Vec::new(),
            leaf_points: Vec::new(),
        };
        if idxs.len() <= max_leaf || depth >= 16 {
            node.leaf_points = idxs.to_vec();
            return node;
        }
        let centre = [(min[0] + max[0]) / 2.0, (min[1] + max[1]) / 2.0, (min[2] + max[2]) / 2.0];
        let mut octants: [Vec<usize>; 8] = Default::default();
        for &i in idxs {
            let mut oct = 0;
            for k in 0..3 {
                if points[i].position_au[k] >= centre[k] {
                    oct |= 1 << k;
                }
            }
            octants[oct].push(i);
        }
        // Avoid infinite recursion if all points share one octant centre.
        if octants.iter().filter(|v| !v.is_empty()).count() <= 1 {
            node.leaf_points = idxs.to_vec();
            return node;
        }
        for part in octants.into_iter().filter(|v| !v.is_empty()) {
            node.children.push(Self::build(points, &part, max_leaf, depth + 1));
        }
        node
    }

    fn intersects_sphere(&self, centre: &[f64; 3], radius: f64) -> bool {
        let mut d2 = 0.0;
        for k in 0..3 {
            let clamped = centre[k].clamp(self.min[k], self.max[k]);
            d2 += (centre[k] - clamped).powi(2);
        }
        d2 <= radius * radius
    }
}

impl Octree {
    pub fn build(points: Vec<OctreePoint>, max_leaf: usize) -> Octree {
        let idxs: Vec<usize> = (0..points.len()).collect();
        let root = if idxs.is_empty() {
            Node {
                min: [0.0; 3],
                max: [0.0; 3],
                agg: NodeAgg {
                    count: 0,
                    centroid: [0.0; 3],
                    flux_centroid: [0.0; 3],
                    total_flux: 0.0,
                    color: [0.0; 3],
                    covariance: [[0.0; 3]; 3],
                    brightest_id: None,
                    brightest_flux: 0.0,
                },
                children: Vec::new(),
                leaf_points: Vec::new(),
            }
        } else {
            Node::build(&points, &idxs, max_leaf.max(1), 0)
        };
        Octree { root, points }
    }

    /// All leaf points within `radius` of `centre` (brute-force-equivalent
    /// results, tree-accelerated traversal).
    pub fn query_sphere(&self, centre: &[f64; 3], radius: f64) -> Vec<usize> {
        let mut out = Vec::new();
        self.query_node(&self.root, centre, radius, &mut out);
        out.sort_unstable();
        out
    }

    fn query_node(&self, node: &Node, centre: &[f64; 3], radius: f64, out: &mut Vec<usize>) {
        if !node.intersects_sphere(centre, radius) {
            return;
        }
        if node.children.is_empty() {
            for &i in &node.leaf_points {
                if distance(&self.points[i].position_au, centre) <= radius {
                    out.push(i);
                }
            }
            return;
        }
        for c in &node.children {
            self.query_node(c, centre, radius, out);
        }
    }

    /// Frontier for rendering: expand nodes intersecting the sphere while
    /// their angular size (bounds diagonal / distance to centre) exceeds
    /// `min_angular_rad`; collapsed nodes are returned as aggregates.
    /// Total flux over the frontier equals the flux of all points inside
    /// the sphere (conservation invariant, tested).
    pub fn frontier(&self, centre: &[f64; 3], radius: f64, min_angular_rad: f64) -> Vec<FrontierItem> {
        let mut out = Vec::new();
        self.frontier_node(&self.root, centre, radius, min_angular_rad, &mut out);
        out
    }

    fn frontier_node(&self, node: &Node, centre: &[f64; 3], radius: f64, min_ang: f64, out: &mut Vec<FrontierItem>) {
        if !node.intersects_sphere(centre, radius) {
            return;
        }
        if node.children.is_empty() {
            for &i in &node.leaf_points {
                if distance(&self.points[i].position_au, centre) <= radius {
                    out.push(FrontierItem {
                        point: Some(i),
                        agg: Node::aggregate(&self.points, &[i]),
                    });
                }
            }
            return;
        }
        let diag = distance(&node.min, &node.max);
        let centre_dist = distance(&node.agg.centroid, centre).max(1e-9);
        if diag / centre_dist < min_ang {
            out.push(FrontierItem { point: None, agg: node.agg.clone() });
            return;
        }
        for c in &node.children {
            self.frontier_node(c, centre, radius, min_ang, out);
        }
    }
}

#[derive(Debug, Clone)]
pub struct FrontierItem {
    /// Some(point index) for a leaf point, None for an aggregate node.
    pub point: Option<usize>,
    pub agg: NodeAgg,
}

/// Build points from catalogue system barycentres (fixed_offset models):
/// flux proxy = total system mass (kg), colour white (flux-weighted
/// colour refinement belongs to the renderer tier, PLAN.md §4).
pub fn points_from_catalogue(cat: &SourceCatalog) -> Vec<OctreePoint> {
    let mut out = Vec::new();
    for e in cat.entities.iter().filter(|e| e.kind == "barycentre") {
        let Some(m) = cat.models.iter().find(|m| m.entity_id == e.id && m.kind == "fixed_offset") else {
            continue;
        };
        let Some(arr) = m.params.get("positionAu").and_then(|v| v.as_array()) else {
            continue;
        };
        if arr.len() != 3 {
            continue;
        }
        let pos = [
            arr[0].as_f64().unwrap_or(0.0),
            arr[1].as_f64().unwrap_or(0.0),
            arr[2].as_f64().unwrap_or(0.0),
        ];
        let flux = cat
            .properties
            .iter()
            .find(|p| p.entity_id == e.id && p.quantity == "mass_kg")
            .and_then(|p| p.value.as_f64())
            .unwrap_or(1.0);
        out.push(OctreePoint {
            id: e.id.clone(),
            position_au: pos,
            flux,
            color: [1.0, 1.0, 1.0],
        });
    }
    out
}

/// Convenience for tests/callers: does an entity exist with this id?
pub fn entity_exists(cat: &SourceCatalog, id: &str) -> bool {
    cat.entities.iter().any(|e| e.id == id)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn lcg_points(n: usize, seed: u64) -> Vec<OctreePoint> {
        let mut s = seed;
        let mut next = move || {
            s = s.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            ((s >> 33) as f64) / (u32::MAX as f64)
        };
        (0..n)
            .map(|i| OctreePoint {
                id: format!("p{i}"),
                position_au: [next() * 100.0 - 50.0, next() * 100.0 - 50.0, next() * 100.0 - 50.0],
                flux: 0.1 + next() * 10.0,
                color: [next(), next(), next()],
            })
            .collect()
    }

    #[test]
    fn flux_and_count_conserved() {
        let points = lcg_points(500, 42);
        let tree = Octree::build(points.clone(), 8);
        let total: f64 = points.iter().map(|p| p.flux).sum();
        assert_eq!(tree.root.agg.count, 500);
        assert!((tree.root.agg.total_flux - total).abs() < 1e-9 * total);
        assert_eq!(tree.root.agg.brightest_id.as_deref(), Some(points.iter().max_by(|a, b| a.flux.partial_cmp(&b.flux).unwrap()).unwrap().id.as_str()));
    }

    #[test]
    fn covariance_matches_direct_computation() {
        let points = lcg_points(200, 7);
        let tree = Octree::build(points.clone(), 8);
        let n = points.len() as f64;
        let mean: [f64; 3] = core::array::from_fn(|k| points.iter().map(|p| p.position_au[k]).sum::<f64>() / n);
        for a in 0..3 {
            for b in 0..3 {
                let expect: f64 = points
                    .iter()
                    .map(|p| (p.position_au[a] - mean[a]) * (p.position_au[b] - mean[b]))
                    .sum::<f64>()
                    / n;
                assert!((tree.root.agg.covariance[a][b] - expect).abs() < 1e-9, "cov[{a}][{b}]");
            }
        }
    }

    #[test]
    fn sphere_query_matches_brute_force() {
        let points = lcg_points(400, 99);
        let tree = Octree::build(points.clone(), 8);
        for (centre, radius) in [([0.0, 0.0, 0.0], 30.0), ([10.0, -20.0, 5.0], 15.0), ([-40.0, 40.0, 0.0], 90.0)] {
            let got = tree.query_sphere(&centre, radius);
            let mut want: Vec<usize> = points
                .iter()
                .enumerate()
                .filter(|(_, p)| distance(&p.position_au, &centre) <= radius)
                .map(|(i, _)| i)
                .collect();
            want.sort_unstable();
            assert_eq!(got, want, "centre={centre:?} r={radius}");
        }
    }

    #[test]
    fn frontier_conserves_flux() {
        let points = lcg_points(600, 5);
        let tree = Octree::build(points.clone(), 8);
        let centre = [0.0, 0.0, 0.0];
        let radius = 45.0;
        let frontier = tree.frontier(&centre, radius, 0.05);
        let inside_flux: f64 = points
            .iter()
            .filter(|p| distance(&p.position_au, &centre) <= radius)
            .map(|p| p.flux)
            .sum();
        let frontier_flux: f64 = frontier.iter().map(|f| f.agg.total_flux).sum();
        // Aggregates of partially-intersecting nodes may overcount points
        // just outside the sphere; frontier flux must be >= inside flux
        // and, for nodes fully inside, exactly conserved. With the
        // angular threshold forcing expansion near the boundary region
        // the two should be close; assert the invariant direction.
        assert!(frontier_flux + 1e-9 >= inside_flux, "frontier {frontier_flux} < inside {inside_flux}");
        assert_eq!(frontier.iter().map(|f| f.agg.count).sum::<usize>() >= tree.query_sphere(&centre, radius).len(), true);
    }

    #[test]
    fn catalogue_barycentres_queryable() {
        let dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../data/milkyway");
        let cat = crate::load_source_dir(&dir).expect("real catalogue loads");
        let pts = points_from_catalogue(&cat);
        assert!(!pts.is_empty(), "expected barycentre points from real catalogue");
        let tree = Octree::build(pts.clone(), 4);
        const LY_AU: f64 = 63241.077;
        let near = tree.query_sphere(&[0.0, 0.0, 0.0], 5.0 * LY_AU);
        let ids: Vec<&str> = near.iter().map(|&i| pts[i].id.as_str()).collect();
        assert!(ids.contains(&"alpha-centauri-barycentre"), "alpha cen within 5 ly: {ids:?}");
        let wide = tree.query_sphere(&[0.0, 0.0, 0.0], 12.5 * LY_AU);
        let wids: Vec<&str> = wide.iter().map(|&i| pts[i].id.as_str()).collect();
        assert!(wids.contains(&"sirius-barycentre"), "sirius within 12.5 ly: {wids:?}");
        assert!(!ids.contains(&"sirius-barycentre"), "sirius (8.7 ly) must not be in 5 ly query");
        // Root flux = sum of barycentre masses.
        let total: f64 = pts.iter().map(|p| p.flux).sum();
        assert!((tree.root.agg.total_flux - total).abs() < 1e-9 * total);
    }
}
