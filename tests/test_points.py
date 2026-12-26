"""Run after scripts/points.py. Check every projected row in physical order."""
import hashlib
import json
from pathlib import Path

import duckdb
import pytest

WEB = Path(__file__).resolve().parents[1] / 'web'


def test_points():
    files = json.loads((WEB / 'stats.json').read_text())['files']
    if 'sha256' not in files['daily_I']:
        pytest.skip('run scripts/points.py to test projected data')
    with duckdb.connect(config={'threads': 1}) as db:
        for name, meta in files.items():
            path = WEB / 'data' / (name + '.parquet')
            assert hashlib.sha256(path.read_bytes()).hexdigest() == meta['sha256']
            if not name.startswith(('daily_', 'intraday_')):
                continue
            columns = ('symbol, date, price, high' if name.startswith('daily_')
                       else 'symbol, time, price, volume, ask, bid')
            parts = []
            for i, group in enumerate(meta['row_groups']):
                part = WEB / 'points' / f'{name}_{i}.parquet'
                data = part.read_bytes()
                assert len(data) == group['point']['bytes']
                assert hashlib.sha256(data).hexdigest() == group['point']['sha256']
                parts.append(str(part))
            sql = f"""SELECT count(*) FROM
                (SELECT {columns}, row_number() OVER () AS pos FROM read_parquet(?)) a
                POSITIONAL JOIN
                (SELECT *, row_number() OVER () AS pos FROM read_parquet(?)) b
                WHERE a IS DISTINCT FROM b"""
            assert db.execute(sql, [str(path), parts]).fetchall() == [(0,)], name
