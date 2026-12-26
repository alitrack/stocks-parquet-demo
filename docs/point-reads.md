# From 7.42 MB to 124 KB for one IBM query

[中文](point-reads.zh.md) · [Run Q01](https://alitrack.github.io/stocks-parquet-demo/?lang=en#q01) · [Implementation](https://github.com/alitrack/stocks-parquet-demo/commit/10f6515)

Asking for IBM weekly prices used to pull in 361 other symbols. The browser fetched `daily_I.parquet` in full before DuckDB could discard rows. The SQL still runs in DuckDB-WASM. The change moves a small part of file selection ahead of the network request.

## What crossed the network

Local Chromium, original v2-data, first use of each price shard. Decimal units. These numbers count the encoded Parquet response bodies for the matching **price data only**. They exclude headers, the engine, reference tables and the manifest.

| Query | Full shard (bytes) | Selected files (bytes) | Reduction |
|---|---:|---:|---:|
| [Q01 · IBM weekly](https://alitrack.github.io/stocks-parquet-demo/?lang=en#q01) | 7,418,629 | 124,330 | 98.32% |
| [Q05 · AABVF, 2011-01-03](https://alitrack.github.io/stocks-parquet-demo/?lang=en#q05) | 15,754,698 | 386,004 | 97.55% |

On reload, both used zero additional Parquet bytes with a working Cache Storage hit. Browser storage is best effort. The first query still loads a 34,242,586-byte WASM binary before transport compression, plus supporting code. These percentages do not measure page speed or SQL latency.

## Why IBM needs two files

The I shard contains 718,894 daily rows across 362 symbols. Its zero-based row group 2 ends at IBM and group 3 starts at IBM. They contain 8,382 and 949 IBM rows respectively. Choosing only the first match would silently drop history.

At deployment, [points.py](../scripts/points.py) writes the columns used by each point query into standalone Parquet files. Q01 uses `symbol, date, price, high`. The two files weigh 65,597 and 58,733 bytes. They include neighboring symbols, so the SQL predicate still matters. Q05 also checks the date against timestamp bounds. The browser fetches whole projected files without relying on HTTP Range.

[The client](../web/stocks.js) prefers an original shard already in memory. It uses full shards for scans, previews and older manifests without point entries. Downloads run in batches of up to four. On secure origins with Web Crypto, it verifies lengths and SHA-256 on both network and cache reads. Clear site data to reclaim disk space.

## Cost and verification

The static host stores 1,361 additional files totaling 233,928,638 bytes. The manifest grew from 164,654 to 301,188 bytes before HTTP compression. The 41 original downloads remain unchanged. The extra copies make sense for repeated selective reads. A workload dominated by full scans gains little from them.

1. Follow [local setup](../README.md#local-run), including the projection step. Run `uv run --with duckdb==2.0.1 --with pytest python -m pytest tests -q` from the repository root. The [projection test](../tests/test_points.py) checks file hashes and compares projected rows in physical order.
2. Clear site data, open DevTools Network, filter for `.parquet` and run Q01 before any full scan. Expect `daily_I_2.parquet` and `daily_I_3.parquet`. Q05 should request `intraday_2011_A_to_G_0.parquet`. Reload and repeat with Cache Storage enabled.
3. Compare the full CSV exports with revision `6a70047` using the same release. The two exports matched byte for byte in our run. Q01 returned 1,931 rows and Q05 returned 12. All 14 cards matched their expected row counts in both languages.
