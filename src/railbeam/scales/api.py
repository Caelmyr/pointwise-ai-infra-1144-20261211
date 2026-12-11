"""Stored manual scales and comparison to recorded sight positions."""

import json

from ..captures.api import observed, sealed
from ..rails.api import get, signpost
from ..wire import canonical, digest, need
from .models import Scale, chord, distribution, paired, residuals


def find(db, rail, name):
    row = db.execute('SELECT content,proof FROM scale WHERE rail=? AND profile=?', (rail, name)).fetchone()
    need(row is not None, 'unknown manual scale', 404)
    values = json.loads(row['content'])
    need(digest(values) == row['proof'], 'manual scale check failed', 500)
    return Scale.decoded(values), row['proof']


def publish(db, rail, name, points):
    config = get(db, rail)
    scale = Scale.parse(config, points)
    values = scale.wire()
    fingerprint = digest(values)
    current = db.execute('SELECT proof FROM scale WHERE rail=? AND profile=?', (rail, name)).fetchone()
    if current is not None:
        need(current['proof'] == fingerprint, 'manual scale name already used', 409)
        material, recorded = find(db, rail, name)
        need(material == scale, 'existing scale material differs from published values', 500)
        return material, recorded, False
    db.execute('INSERT INTO scale VALUES (?,?,?,?)', (rail, name, canonical(values), fingerprint))
    signpost(db, rail, 'scale', name, {'proof': fingerprint, 'knots': len(values)})
    return scale, fingerprint, True


def gather(db, rail, run):
    seal = sealed(db, rail, run)['seal']
    return seal, observed(db, rail, run)


def evaluate(db, rail, run, scale=None):
    seal, rows = gather(db, rail, run)
    points = paired(rows)
    if scale is None:
        scale = chord(points)
    if scale is None:
        return {'seal': seal, 'observed': len(points), 'state': 'insufficient', 'rows': []}
    values = residuals(points, scale)
    return {'seal': seal, 'observed': len(points), 'state': 'ready', 'knots': scale.wire(),
            **distribution(values), 'rows': values}


def catalog(db, rail, after, limit):
    get(db, rail)
    query = 'SELECT profile,proof,content FROM scale WHERE rail=? AND profile>? ORDER BY profile LIMIT ?'
    rows = db.execute(query, (rail, after, limit + 1))
    return [{'profile': row['profile'], 'proof': row['proof'], 'knot_count': len(json.loads(row['content']))}
            for row in rows]
