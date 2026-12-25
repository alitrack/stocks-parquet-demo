#!/usr/bin/env python3
"""Build the stocks-parquet-demo data assets from the raw mirror archives.

Pipeline (same load semantics as the wiki benchmark session):
  raw archives (data.clickhouse.com mirror) -> extract -> DuckDB ->
  26 daily + 12 intraday + 3 small parquet files (zstd, sorted, row-group tuned)
  + stats.json (per-file / per-row-group index bounds for the estimate layer)
  + web/queries.js (14 query cards with file-requirement specs + reference numbers)
"""
import hashlib
from pathlib import Path
import argparse
import json
import os
import shutil
import sys
import tarfile
import time
import zipfile

import duckdb

LETTERS = [chr(c) for c in range(ord('A'), ord('Z') + 1)]
YEARS = ['2008', '2009', '2010', '2011']
CHUNKS = ['A_to_G', 'H_to_P', 'Q_to_Z']
MARKETS = ('nyse', 'amex', 'nasdaq', 'otcbb', 'pinksheets')

EXPECTED_ROWS = {
    'stocks_daily': 14910341,
    'stocks_intraday': 28386526,
    'stocks_symbols': 7084,
    'stocks_listings': 17963,
    'stocks_intraday_symbols': 38859,
}

# file-requirement modes:
#  none | daily_sym | intraday_symdate | daily_all | intraday_all | both_all
CARDS = [
    ('q01', 'IBM 37 年周线（点查）', '官方 q01：toMonday→date_trunc week',
     'q01.sql', 'daily_sym', 1931, 2.9, 11.0,
     {'symbol': ('IBM', r'[A-Z0-9^.\-]{1,8}')}),
    ('q02', '最长跟踪的 300 个 symbol（join 小表）', '官方 q02',
     'q02.sql', 'daily_all', 300, 28.8, 79.0, {}),
    ('q03', '黑色星期一 1987-10-19（窗口+lag）', '官方 q03',
     'q03.sql', 'daily_all', 328, 7.9, 22.0, {}),
    ('q04', '五个市场清单聚合', '官方 q04（仅小表，零数据 fetch）',
     'q04.sql', 'none', 7, 2.9, 13.0, {}),
    ('q05', '单票单日逐笔（AABVF 2011-01-03）', '官方 q05（点查）',
     'q05.sql', 'intraday_symdate', 12, 1.2, 13.0,
     {'symbol': ('AABVF', r'[A-Z0-9^.\-]{1,8}'),
      'date': ('2011-01-03', r'\d{4}-\d{2}-\d{2}')}),
    ('q06', '年度交易稀疏度（分位数）', '官方 q06（仅小表）',
     'q06.sql', 'none', 4, 1.7, 10.0, {}),
    ('q07', 'intraday 小时直方图（全表扫）', '官方 q07',
     'q07.sql', 'intraday_all', 14, 33.0, 34.0, {}),
    ('q08', '全库 shape（五表 count）', '官方 q08（全量扫）',
     'q08.sql', 'both_all', 5, 1.3, 12.0, {}),
    ('a1', 'daily 全表 GROUP BY symbol', '补充聚合',
     'a1.sql', 'daily_all', 100, 19.9, 52.0, {}),
    ('a2', 'daily 按年聚合', '补充聚合',
     'a2.sql', 'daily_all', 37, 11.2, 29.0, {}),
    ('a3', 'intraday 全表 GROUP BY symbol', '补充聚合',
     'a3.sql', 'intraday_all', 100, 27.8, 65.0, {}),
    ('a4', 'intraday 过滤计数', '补充聚合',
     'a4.sql', 'intraday_all', 1, 11.8, 44.0, {}),
    ('a5', 'intraday 平均价差', '补充聚合',
     'a5.sql', 'intraday_all', 1, 20.8, 33.0, {}),
    ('j1', '按代码关联并聚合', '补充 join：按代码共有 480,993,706 对',
     'j1.sql', 'both_all', 20, 36.7, 2579.0, {}),
]


def chunk_of(letter):
    if letter <= 'G':
        return 'A_to_G'
    if letter <= 'P':
        return 'H_to_P'
    return 'Q_to_Z'


def ensure_inputs(src):
    need = ['history.tar.gz', 'history.txt'] + \
        [f'penny_{y}_{c}.zip' for y in YEARS for c in CHUNKS] + \
        [f'penny_{y}_symbols.csv' for y in YEARS] + \
        [f'stocks_{m}.csv' for m in MARKETS]
    missing = [f for f in need if not os.path.exists(os.path.join(src, f))]
    if missing:
        sys.exit(f'MISSING raw inputs in {src}: {missing}')


def extract_all(src, work):
    os.makedirs(f'{work}/history', exist_ok=True)
    if not os.path.exists(f'{work}/history/history/IBM.csv'):
        with tarfile.open(f'{src}/history.tar.gz') as t:
            t.extractall(f'{work}/history')
    for y in YEARS:
        for c in CHUNKS:
            d = f'{work}/{y}_{c}'
            os.makedirs(d, exist_ok=True)
            if not os.listdir(d):
                with zipfile.ZipFile(f'{src}/penny_{y}_{c}.zip') as z:
                    z.extractall(d)
    for f in (['history.txt'] + [f'stocks_{m}.csv' for m in MARKETS] +
              [f'penny_{y}_symbols.csv' for y in YEARS]):
        dst = os.path.join(work, f)
        if not os.path.exists(dst):
            shutil.copy2(os.path.join(src, f), dst)


SQL_SMALL = [
    ('stocks_symbols', '''
    COPY (SELECT regexp_extract(line, '^([^,]+),', 1) AS symbol,
                 trim(regexp_replace(line, '^[^,]+,', '')) AS name
          FROM read_csv('__WORK__/history.txt', columns={'line':'VARCHAR'},
                        delim='\x01', quote='\x07', header=false)
          WHERE line NOT LIKE '#%' AND trim(line) != '')
    TO '__OUT__/stocks_symbols.parquet' (FORMAT parquet, COMPRESSION zstd, COMPRESSION_LEVEL 9, PARQUET_VERSION V2)'''),
    ('stocks_listings', '''
    COPY (SELECT regexp_extract(filename, 'stocks_([a-z]+)\\.csv$', 1) AS market,
                 regexp_extract(line, '([^,\\s]+)\\s*,?\\s*$', 1) AS symbol,
                 trim(trim(trim(regexp_replace(line, '[^,\\s]+\\s*,?\\s*$', ''),
                           ', '), '"'), ' ') AS name
          FROM read_csv('__WORK__/stocks_*.csv', columns={'line':'VARCHAR'},
                        delim='\x01', quote='\x07', header=false, filename=true)
          WHERE line NOT LIKE '#%' AND trim(line) != '')
    TO '__OUT__/stocks_listings.parquet' (FORMAT parquet, COMPRESSION zstd, COMPRESSION_LEVEL 9, PARQUET_VERSION V2)'''),
    ('stocks_intraday_symbols', '''
    COPY (SELECT year, symbol, name, quotes, first_seen, last_seen FROM (
          SELECT TRY_CAST(regexp_extract(filename, 'penny_(\\d{4})_symbols\\.csv$', 1) AS INT) AS year,
                 regexp_extract(line, '^"([^"]*)"', 1) AS symbol,
                 trim(BOTH '"' FROM regexp_extract(
                      line, '^"[^"]*",(.*),"[0-9]+","[^"]*","[^"]*"$', 1)) AS name,
                 TRY_CAST(regexp_extract(line, '"([0-9]+)","[^"]*","[^"]*"$', 1) AS UINTEGER) AS quotes,
                 TRY_CAST(regexp_extract(line, '"([^"]*)","[^"]*","[^"]*"$', 1) AS TIMESTAMP) AS first_seen,
                 TRY_CAST(regexp_extract(line, '"([^"]*)"$', 1) AS TIMESTAMP) AS last_seen
          FROM read_csv('__WORK__/penny_????_symbols.csv', columns={'line':'VARCHAR'},
                        delim='\x01', quote='\x07', header=false, filename=true)
          WHERE line NOT LIKE '##%' AND line NOT LIKE '"SYMBOL"%' AND trim(line) != '')
          WHERE year IS NOT NULL)
    TO '__OUT__/stocks_intraday_symbols.parquet' (FORMAT parquet, COMPRESSION zstd, COMPRESSION_LEVEL 9, PARQUET_VERSION V2)'''),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', default='raw_cache')
    ap.add_argument('--out', default='web')
    ap.add_argument('--qsrc', default='scripts/queries_src')
    args = ap.parse_args()

    t_start = time.time()
    ensure_inputs(args.src)
    work = os.path.abspath(os.path.join(args.out, '.build'))
    out = os.path.abspath(os.path.join(args.out, 'data'))
    extract_all(args.src, work)
    os.makedirs(out, exist_ok=True)

    con = duckdb.connect()
    con.execute('SET threads TO 4')
    report = {'files': {}, 'timings': {}}

    # ---- small tables ----
    t0 = time.time()
    for name, sql in SQL_SMALL:
        con.execute(sql.replace('__WORK__', work).replace('__OUT__', out))
    report['timings']['small'] = round(time.time() - t0, 2)

    # ---- daily: temp table then 26 letter files ----
    t0 = time.time()
    con.execute(r'''
    CREATE TABLE daily_tmp AS
    SELECT regexp_extract(filename, '([^/]+)\.csv$', 1) AS symbol,
           CASE WHEN c1 = '0000-00-00' THEN DATE '1970-01-01' ELSE TRY_CAST(c1 AS DATE) END AS date,
           TRY_CAST(c2 AS DECIMAL(10,3)) AS price,
           COALESCE(TRY_CAST(c3 AS UINTEGER), 0) AS volume,
           TRY_CAST(c4 AS DECIMAL(10,3)) AS open,
           TRY_CAST(c5 AS DECIMAL(10,3)) AS low,
           TRY_CAST(c6 AS DECIMAL(10,3)) AS high
    FROM read_csv('__WORK__/history/history/*.csv', filename=true, skip=2, header=false,
                  columns={'c1':'VARCHAR','c2':'VARCHAR','c3':'VARCHAR',
                           'c4':'VARCHAR','c5':'VARCHAR','c6':'VARCHAR'},
                  delim=',')'''.replace('__WORK__', work))
    letters = [r[0] for r in con.execute(
        "SELECT DISTINCT upper(substr(symbol,1,1)) FROM daily_tmp ORDER BY 1").fetchall()]
    assert letters == LETTERS, f'unexpected symbol initials: {letters}'
    for L in LETTERS:
        con.execute(f'''
        COPY (SELECT * FROM daily_tmp WHERE upper(substr(symbol,1,1)) = '{L}'
               ORDER BY symbol, date)
        TO '{out}/daily_{L}.parquet'
        (FORMAT parquet, COMPRESSION zstd, COMPRESSION_LEVEL 9, PARQUET_VERSION V2, ROW_GROUP_SIZE 16384)''')
    report['timings']['daily'] = round(time.time() - t0, 2)

    # ---- intraday: 12 per-(year,chunk) files straight from CSVs ----
    t0 = time.time()
    INTRADAY_SQL = r'''
            COPY (
            SELECT regexp_extract(filename, '([^/]+)\.csv$', 1) AS symbol,
                   TRY_CAST(c1 AS TIMESTAMP) AS time,
                   TRY_CAST(c2 AS DECIMAL(18,3)) AS price,
                   COALESCE(TRY_CAST(c3 AS UINTEGER), 0) AS volume,
                   TRY_CAST(c4 AS DECIMAL(18,3)) AS ask,
                   COALESCE(TRY_CAST(c5 AS UINTEGER), 0) AS ask_size,
                   TRY_CAST(c6 AS DECIMAL(18,3)) AS bid,
                   COALESCE(TRY_CAST(c7 AS UINTEGER), 0) AS bid_size
            FROM read_csv('__WORK__/@@Y@@_@@C@@/*.csv', filename=true, header=false,
                          columns={'c1':'VARCHAR','c2':'VARCHAR','c3':'VARCHAR',
                                   'c4':'VARCHAR','c5':'VARCHAR','c6':'VARCHAR',
                                   'c7':'VARCHAR'},
                          delim=',', quote='"')
            ORDER BY symbol, time)
            TO '__OUT__/intraday_@@Y@@_@@C@@.parquet'
            (FORMAT parquet, COMPRESSION zstd, COMPRESSION_LEVEL 9, PARQUET_VERSION V2, ROW_GROUP_SIZE 65536)'''
    for y in YEARS:
        for c in CHUNKS:
            con.execute(INTRADAY_SQL
                        .replace('__WORK__', work).replace('__OUT__', out)
                        .replace('@@Y@@', y).replace('@@C@@', c))
    report['timings']['intraday'] = round(time.time() - t0, 2)

    # ---- stats.json ----
    t0 = time.time()
    stats = {'files': {}, 'parquet_version': 2, 'zstd_level': 9}
    for f in sorted(os.listdir(out)):
        if not f.endswith('.parquet'):
            continue
        p = os.path.join(out, f)
        rows = con.execute(
            f"SELECT num_rows FROM parquet_file_metadata('{p}')").fetchone()[0]
        q = f'''
        SELECT row_group_id, row_group_num_rows,
               max(CASE WHEN path_in_schema='symbol' THEN stats_min_value END),
               max(CASE WHEN path_in_schema='symbol' THEN stats_max_value END),
               max(CASE WHEN path_in_schema='date' THEN stats_min_value END),
               max(CASE WHEN path_in_schema='date' THEN stats_max_value END),
               max(CASE WHEN path_in_schema='time' THEN stats_min_value END),
               max(CASE WHEN path_in_schema='time' THEN stats_max_value END)
        FROM parquet_metadata('{p}') GROUP BY row_group_id, row_group_num_rows
        ORDER BY row_group_id'''
        rgs = []
        for rg, n, smin, smax, dmin, dmax, tmin, tmax in con.execute(q).fetchall():
            e = {'rg': rg, 'rows': n, 'sym_min': smin, 'sym_max': smax}
            if dmin is not None:
                e['date_min'], e['date_max'] = str(dmin)[:10], str(dmax)[:10]
            if tmin is not None:
                e['time_min'], e['time_max'] = str(tmin)[:19], str(tmax)[:19]
            rgs.append(e)
        stats['files'][f[:-8]] = {
            'raw': con.execute(f"SELECT sum(total_uncompressed_size) FROM parquet_metadata('{p}')").fetchall()[0][0],
            'sha256': hashlib.sha256(Path(p).read_bytes()).hexdigest(),
            'bytes': os.path.getsize(p), 'rows': rows,
            'columns': [list(r[:2]) for r in con.execute(f"DESCRIBE FROM '{p}'").fetchall()],
            'row_groups': rgs, 'path': f'data/{f}'}
    stats['built'] = time.strftime('%Y-%m-%d %H:%M:%S')
    with open(os.path.join(args.out, 'stats.json'), 'w') as fp:
        json.dump(stats, fp, separators=(',', ':'))
    report['timings']['stats'] = round(time.time() - t0, 2)

    # ---- queries.js ----
    cards = []
    for cid, title, note, sqlf, fmode, nrows, dms, cms, params in CARDS:
        sql = open(os.path.join(args.qsrc, sqlf)).read().strip().rstrip(';')
        for pname, (pdefault, _pat) in params.items():
            sql = sql.replace(f"'{pdefault}'", f"@@{pname}@@")
        cards.append({'id': cid, 'title': title, 'note': note, 'sql': sql,
                      'files': fmode, 'expectRows': nrows,
                      'refNativeMs': dms, 'refChMs': cms,
                      'params': {k: {'default': v[0], 'pattern': v[1]}
                                 for k, v in params.items()}})
    qjs = ('// generated by scripts/build.py — do not edit\n'
           'window.QUERIES = ' +
           json.dumps(cards, ensure_ascii=False, indent=1) + ';\n')
    with open(os.path.join(args.out, 'queries.js'), 'w') as fp:
        fp.write(qjs)

    # ---- validation + report ----
    total_rows = {k: 0 for k in EXPECTED_ROWS}
    for name, meta in stats['files'].items():
        if name.startswith('daily_'):
            total_rows['stocks_daily'] += meta['rows']
        elif name.startswith('intraday_2'):
            total_rows['stocks_intraday'] += meta['rows']
        else:
            total_rows[name] = meta['rows']
    for k, v in EXPECTED_ROWS.items():
        assert total_rows[k] == v, f'{k}: {total_rows[k]} != {v}'
    assert sum(total_rows.values()) == 43360773, \
        f'total rows {sum(total_rows.values())} != 43360773'
    for name, meta in stats['files'].items():
        if name.startswith('daily_') or name.startswith('intraday_'):
            syms = [g['sym_min'] for g in meta['row_groups']]
            assert all(a <= b for a, b in zip(syms, syms[1:])), \
                f'{name}: sym_min not monotonic across row groups'
    report['row_counts'] = total_rows
    report['total_bytes'] = sum(m['bytes'] for m in stats['files'].values())
    report['wall_s'] = round(time.time() - t_start, 1)
    with open(os.path.join(args.out, 'build_report.json'), 'w') as fp:
        json.dump(report, fp, indent=1)
    print(json.dumps(report, indent=1, ensure_ascii=False))
    print('BUILD OK')


if __name__ == '__main__':
    main()