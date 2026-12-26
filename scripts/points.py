"""Generate projected Parquet row groups for the two point lookup cards."""
import hashlib
import json
from pathlib import Path

import duckdb


WEB = Path(__file__).resolve().parents[1] / 'web'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(web):
    manifest = web / 'stats.json'
    stats = json.loads(manifest.read_text())
    out = web / 'points'
    out.mkdir(exist_ok=True)
    con = duckdb.connect(config={'threads': 1})
    for name, meta in stats['files'].items():
        path = web / 'data' / (name + '.parquet')
        meta['sha256'] = digest(path)
        if not name.startswith(('daily_', 'intraday_')):
            continue
        columns = (['symbol', 'date', 'price', 'high'] if name.startswith('daily_')
                   else ['symbol', 'time', 'price', 'volume', 'ask', 'bid'])
        projection = ', '.join(columns)
        con.execute(f'CREATE OR REPLACE TEMP TABLE src AS SELECT {projection} '
                    'FROM read_parquet(?)', [str(path)])
        total = con.execute('SELECT count(*) FROM src').fetchall()[0][0]
        start = 0
        for i, group in enumerate(meta['row_groups']):
            end = start + group['rows']
            rows = f'SELECT * FROM src WHERE rowid >= {start} AND rowid < {end}'
            bounds = con.execute(f'SELECT min(symbol), max(symbol) FROM ({rows})').fetchone()
            if bounds != (group['sym_min'], group['sym_max']):
                raise ValueError(f'{name}: bad row group {i}')
            dest = out / f'{name}_{i}.parquet'
            con.execute(f'COPY ({rows}) TO ? (FORMAT parquet, COMPRESSION zstd, '
                        'COMPRESSION_LEVEL 6, PARQUET_VERSION v2)', [str(dest)])
            group['point'] = dict(bytes=dest.stat().st_size, sha256=digest(dest))
            start = end
        if total != start or total != meta['rows']:
            raise ValueError(f'{name}: manifest mismatch')
    con.close()
    temp = manifest.with_suffix('.tmp')
    temp.write_text(json.dumps(stats, separators=(',', ':')))
    temp.replace(manifest)


if __name__ == '__main__':
    build(WEB)