"""Read and publish traceable live shutter revisions."""

from ..rails.api import get
from ..wire import count, fields, key
from .api import publish, revision, revisions, verify_book
from .models import change_fields, clearance, diff


def update(db, packet):
    rail, change, expect = change_fields(packet)
    made, created = publish(db, rail, change, expect, packet['bands'])
    return made.wire() | {'created': created}


def show(db, packet):
    fields(packet, ('rail',), ('revision',))
    rail = key(packet['rail'], 'rail')
    edition = count(packet['revision'], 'revision', 0, 10**12) if 'revision' in packet else None
    return revision(db, rail, edition).wire()


def check_position(db, packet):
    fields(packet, ('rail', 'output'), ('revision',))
    rail = key(packet['rail'], 'rail')
    geometry = get(db, rail)
    target = geometry.output.inspect(packet['output'], 'output')
    number = count(packet['revision'], 'revision', 0, 10**12) if 'revision' in packet else None
    checked = revision(db, rail, number)
    excluded = checked.band(target)
    return {'rail': rail, 'output': str(target), 'revision': checked.revision,
            'shadowed': excluded is not None, 'band': excluded.wire() if excluded is not None else None}


def history(db, packet):
    fields(packet, ('rail',), ('after', 'limit'))
    rail = key(packet['rail'], 'rail')
    get(db, rail)
    after = count(packet.get('after', -1), 'after', -1, 10**12)
    limit = count(packet.get('limit', 20), 'limit', 1, 100)
    rows = revisions(db, rail, after, limit)
    return {'rail': rail, 'history': rows[:limit], 'next_after': rows[limit - 1]['revision'] if len(rows) > limit else None}


def compare_shade(db, packet):
    fields(packet, ('rail', 'before', 'after'))
    rail = key(packet['rail'], 'rail')
    first = count(packet['before'], 'before', 0, 10**12)
    last = count(packet['after'], 'after', first, 10**12)
    return {'rail': rail, **diff(revision(db, rail, first), revision(db, rail, last))}


def check_window(db, packet):
    fields(packet, ('rail', 'first', 'last'), ('revision',))
    rail = key(packet['rail'], 'rail')
    geometry = get(db, rail)
    first = geometry.output.inspect(packet['first'], 'first')
    last = geometry.output.inspect(packet['last'], 'last')
    number = count(packet['revision'], 'revision', 0, 10**12) if 'revision' in packet else None
    return {'rail': rail, **clearance(revision(db, rail, number), first, last)}


def verify_history(db, packet):
    fields(packet, ('rail',), ('after', 'limit'))
    rail = key(packet['rail'], 'rail')
    after = count(packet.get('after', -1), 'after', -1, 10**12)
    limit = count(packet.get('limit', 20), 'limit', 1, 100)
    return verify_book(db, rail, after, limit)
