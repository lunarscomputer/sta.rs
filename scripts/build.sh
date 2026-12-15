#!/usr/bin/env bash
# Build the Rust ephemeris (WebAssembly + server) and run sta.rs.
# Usage:  scripts/build.sh [port]     (default 8080)
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.cargo/bin:$PATH"

command -v cargo >/dev/null || { echo "error: cargo not found — install Rust: https://rustup.rs"; exit 1; }

echo "▸ Catalogue (validate + compile)"
cargo run --quiet --release -p sta-catalog -- catalog/sources/solar-system.json web/catalog.json web/catalog-provenance.json

echo "▸ Rust ephemeris → WebAssembly"
rustup target add wasm32-unknown-unknown >/dev/null 2>&1 || true
cargo build --release -p ephemeris --target wasm32-unknown-unknown
cp target/wasm32-unknown-unknown/release/ephemeris.wasm web/ephemeris.wasm
echo "  web/ephemeris.wasm  ($(du -h web/ephemeris.wasm | cut -f1))"

echo "▸ Rust HTTP server"
cargo build --release -p sta-server

PORT="${1:-${PORT:-8080}}"
echo "▸ http://127.0.0.1:${PORT}/   (Ctrl-C to stop)"
exec ./target/release/sta-server "$PORT"
