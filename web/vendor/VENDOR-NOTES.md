# Vendor notes — stocks-parquet-demo

All runtime dependencies are same-origin (zero CDN at page run; China-network safe).

| file | size | source | notes |
|---|---|---|---|
| duckdb-wasm.esm.js | 28KB | jsdelivr `@duckdb/duckdb-wasm@1.32.0/+esm` | jsDelivr's +esm bundle (Rollup). Its only dep is rewritten below. |
| apache-arrow.esm.js | 200KB | jsdelivr `apache-arrow@17.0.0/+esm` | root-relative `/npm/...` specifiers rewritten to `./` local files (1 place) |
| flatbuffers.esm.js | 9.3KB | jsdelivr `flatbuffers@24.3.25/+esm` | no further deps |
| tslib.esm.js | 10.7KB | jsdelivr `tslib@2.6.3/+esm` | no further deps |
| duckdb-eh.wasm | 34,242,586B | npm registry tarball `@duckdb/duckdb-wasm@1.32.0/dist/duckdb-eh.wasm` | **not in git** — deploy-fetched; jsDelivr truncates >10MB files (frontend-vendorization Pitfall 10) |
| duckdb-browser-eh.worker.js | 772,759B | same npm tarball | not in git, deploy-fetched |
| extensions/v1.4.3/wasm_eh/parquet.duckdb_extension.wasm | 3,045,039B | copied from places-parquet-demo's self-hosted copy | matches the 1.32.0 engine (kernel 1.4.3); unsigned → engine opened with `allowUnsignedExtensions: true` |

## Rewrite log

- `duckdb-wasm.esm.js`: `"/npm/apache-arrow@17.0.0/+esm"` → `"./apache-arrow.esm.js"` (1 occurrence)
- `apache-arrow.esm.js`: `"/npm/flatbuffers@24.3.25/+esm"` → `"./flatbuffers.esm.js"`,
  `"/npm/tslib@2.6.3/+esm"` → `"./tslib.esm.js"` (1 occurrence each)
- Closure check: zero `/npm/` specifiers remain in any vendored .js (verified 2026-12-25).

## Why eh (not mvp)

The parquet extension wasm build used here is wasm_eh; mvp would also work for
parquet alone but eh matches the blueprint-proven combo (duckdb-wasm 1.32.0 eh +
parquet ext v1.4.3 wasm_eh). eh costs nothing on plain http.server (no COI
headers needed — no pthreads either, hence single-threaded execution).

## Upgrade steps

1. Pick new `@duckdb/duckdb-wasm@X` + matching parquet extension version
   (engine kernel version = the directory under `extensions/`).
2. Re-download the four esm files, re-apply the `/npm/...` → `./` rewrites
   (grep for `"/npm/` in each file), re-check the closure.
3. Update `test $(stat -c%s web/vendor/duckdb-eh.wasm)` in
   `.github/workflows/deploy.yml` and the registry URL version.
4. Re-run the browser dogfood (14 cards) — the in-app ✓ badges are the
   row-count regression gate.
