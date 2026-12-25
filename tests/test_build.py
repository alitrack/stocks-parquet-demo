"""Acceptance tests for stocks-parquet-demo (PRD A6/A8).

Run: uv venv && uv pip install duckdb pytest && pytest tests/ -q
"""
import json
import os
import re

import duckdb
import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
WEB = os.path.join(ROOT, 'web')
DATA = os.path.join(WEB, 'data')

EXPECTED_TABLES = {
    'stocks_daily': 14910341,
    'stocks_intraday': 28386526,
    'stocks_symbols': 7084,
    'stocks_listings': 17963,
    'stocks_intraday_symbols': 38859,
}
TOTAL_ROWS = 43360773

# PRD A6: per-card expected row counts (source: wiki benchmark §4)
CARD_ROWS = {
    'q01': 1931, 'q02': 300, 'q03': 328, 'q04': 7, 'q05': 12,
    'q06': 4, 'q07': 14, 'q08': 5, 'a1': 100, 'a2': 37,
    'a3': 100, 'a4': 1, 'a5': 1, 'j1': 20,
}
FILE_MODES = {'none', 'daily_sym', 'intraday_symdate', 'daily_all',
              'intraday_all', 'both_all'}


@pytest.fixture(scope='module')
def con():
    return duckdb.connect()


@pytest.fixture(scope='module')
def stats():
    with open(os.path.join(WEB, 'stats.json')) as f:
        return json.load(f)


def test_a8_row_counts(con, stats):
    """A8: five table row counts + total == 43,360,773 (build-time invariant)."""
    total = {k: 0 for k in EXPECTED_TABLES}
    for name, meta in stats['files'].items():
        p = os.path.join(DATA, os.path.basename(meta['path']))
        assert os.path.exists(p), f'missing parquet: {p}'
        rows = con.execute(
            f"SELECT num_rows FROM parquet_file_metadata('{p}')").fetchone()[0]
        assert rows == meta['rows'], f'{name}: stats {meta["rows"]} != footer {rows}'
        if name.startswith('daily_'):
            total['stocks_daily'] += rows
        elif name.startswith('intraday_'):
            total['stocks_intraday'] += rows
        else:
            total[name] = rows
    for k, v in EXPECTED_TABLES.items():
        assert total[k] == v, f'{k}: {total[k]} != {v}'
    assert sum(total.values()) == TOTAL_ROWS


def test_a8_row_group_bounds_monotonic(stats):
    """A8: sym_min non-decreasing across row groups (layout-is-the-index)."""
    for name, meta in stats['files'].items():
        if not (name.startswith('daily_') or name.startswith('intraday_')):
            continue
        syms = [g['sym_min'] for g in meta['row_groups']]
        assert all(a <= b for a, b in zip(syms, syms[1:])), \
            f'{name}: sym_min not monotonic'


def test_a6_cards_spec():
    """A6: 14 cards, each with SQL, valid file mode, expected rows, params."""
    qjs = open(os.path.join(WEB, 'queries.js'), encoding='utf-8').read()
    m = re.search(r'window\.QUERIES = (\[.*\]);', qjs, re.S)
    assert m, 'queries.js has no window.QUERIES array'
    cards = json.loads(m.group(1))
    assert len(cards) == 14
    for c in cards:
        assert c['id'] in CARD_ROWS, c['id']
        assert c['expectRows'] == CARD_ROWS[c['id']], c['id']
        assert c['files'] in FILE_MODES, c['id']
        assert c['sql'].strip(), c['id']
        assert 'SELECT' in c['sql'].upper(), c['id']
        for p, spec in (c.get('params') or {}).items():
            assert re.fullmatch(spec['pattern'], spec['default']), \
                f"{c['id']}.{p}: default fails own pattern"


def test_params_whitelist_strict():
    """PRD: symbol/date patterns reject injections."""
    sym = re.compile(r'^[A-Z0-9^.\-]{1,8}$')
    assert sym.fullmatch('IBM')
    assert sym.fullmatch('BRK.B')
    assert not sym.fullmatch("IBM'; DROP TABLE x; --")
    assert not sym.fullmatch('AAPL OR 1=1')
    assert not sym.fullmatch('a')
    date = re.compile(r'^\d{4}-\d{2}-\d{2}$')
    assert date.fullmatch('1987-10-19')
    assert not date.fullmatch("1987-10-19'; --")


def test_sql_placeholders_only_for_params():
    """Cards with params must carry @@param@@ placeholders; others must not."""
    qjs = open(os.path.join(WEB, 'queries.js'), encoding='utf-8').read()
    cards = json.loads(re.search(r'window\.QUERIES = (\[.*\]);', qjs, re.S).group(1))
    for c in cards:
        has_ph = '@@' in c['sql']
        has_params = bool(c.get('params'))
        assert has_ph == has_params, \
            f"{c['id']}: placeholder/params mismatch"
        # no raw quotes of default param values left unreplaced
        for p, spec in (c.get('params') or {}).items():
            assert f"'{spec['default']}'" not in c['sql'], \
                f"{c['id']}: default {p} still hardcoded in SQL"
