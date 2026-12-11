"""Apply controller changes without replacing the currently fitted card."""

import json

from ..rails.api import get, signpost
from ..wire import canonical, need
from .models import Revision, clean, decode, signature


def interpret(row):
    bands = json.loads(row['intervals'])
    need(signature(bands) == row['fingerprint'], 'stored shutter bands changed', 500)
    entries = decode(bands)
    previous = None
    for entry in entries:
        need(entry.first <= entry.last, 'stored shutter interval reverses its endpoints', 500)
        need(previous is None or previous < entry.first, 'stored shutter interval overlaps its predecessor', 500)
        previous = entry.last
    return Revision(row['rail'], row['revision'], row['change_id'], entries, row['fingerprint'])


def revision(db, rail, sequence=None):
    if sequence is None:
        row = db.execute('SELECT * FROM shadow WHERE rail=? ORDER BY revision DESC LIMIT 1', (rail,)).fetchone()
    else:
        row = db.execute('SELECT * FROM shadow WHERE rail=? AND revision=?', (rail, sequence)).fetchone()
    need(row is not None, 'unknown shutter revision', 404)
    return interpret(row)


def publish(db, rail, change, expect, raw):
    geometry = get(db, rail)
    bands = clean(geometry, raw)
    fingerprint = signature(bands)
    row = db.execute('SELECT * FROM shadow WHERE rail=? AND change_id=?', (rail, change)).fetchone()
    if row is not None:
        need(row['fingerprint'] == fingerprint and row['revision'] == expect + 1,
             'change identity belongs to a different shutter request', 409)
        return interpret(row), False
    current = revision(db, rail)
    need(current.revision == expect, 'shutter revision advanced', 409)
    target = expect + 1
    db.execute('INSERT INTO shadow VALUES (?,?,?,?,?)', (rail, target, change, canonical(bands), fingerprint))
    signpost(db, rail, 'shade', change, {'revision': target, 'proof': fingerprint, 'bands': bands})
    return revision(db, rail, target), True


def revisions(db, rail, after, limit):
    query = 'SELECT * FROM shadow WHERE rail=? AND revision>? ORDER BY revision LIMIT ?'
    return [interpret(row).wire() for row in db.execute(query, (rail, after, limit + 1))]


def verify_book(db, rail, after, limit):
    current = revision(db, rail).revision
    need(after <= current, 'cursor exceeds current shutter revision')
    visible = revisions(db, rail, after, limit)
    observed = [row['revision'] for row in visible[:limit]]
    expected = list(range(after + 1, min(current, after + limit) + 1))
    return {'rail': rail, 'head': current, 'seen': observed, 'contiguous': observed == expected,
            'next_after': observed[-1] if len(visible) > limit else None}
