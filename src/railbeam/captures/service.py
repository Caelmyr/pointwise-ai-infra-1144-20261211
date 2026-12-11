"""Expose capture ingestion and sealed evidence without choosing a scale."""

from ..wire import count, fields, key
from .api import append_rows, audit_seal, fragments, observed, open_run, run, seal, verify_fragment
from .models import Fragment, tally


def selector(packet, extra=(), optional=()):
    fields(packet, ('rail', 'run', *extra), optional)
    return key(packet['rail'], 'rail'), key(packet['run'], 'run')


def create_run(db, packet):
    rail, name = selector(packet, ('meter',))
    meter = key(packet['meter'], 'meter')
    created = open_run(db, rail, name, meter)
    return run(db, rail, name) | {'created': created}


def record(db, packet):
    fragment = Fragment.parse(packet)
    return {'rail': fragment.rail, 'run': fragment.run, 'fragment': fragment.fragment,
            **append_rows(db, fragment)}


def seal_run(db, packet):
    return seal(db, *selector(packet))


def list_readings(db, packet):
    rail, name = selector(packet, optional=('offset', 'limit'))
    current = run(db, rail, name)
    rows = observed(db, rail, name)
    offset = count(packet.get('offset', 0), 'offset', 0, 4096)
    limit = count(packet.get('limit', 80), 'limit', 1, 256)
    stop = offset + limit
    return current | {'counts': tally(rows), 'rows': rows[offset:stop],
                      'next_offset': stop if stop < len(rows) else None}


def inspect_fragment(db, packet):
    rail, name = selector(packet, ('fragment',))
    fragment = key(packet['fragment'], 'fragment')
    record, rows = verify_fragment(db, rail, name, fragment)
    return {'rail': rail, 'run': name, 'fragment': fragment, 'proof': record['proof'],
            'counts': tally(rows), 'rows': rows}


def list_fragments(db, packet):
    rail, name = selector(packet, optional=('after', 'limit'))
    after = key(packet['after'], 'after') if 'after' in packet else ''
    limit = count(packet.get('limit', 20), 'limit', 1, 100)
    listed = fragments(db, rail, name, after, limit)
    return {'rail': rail, 'run': name, 'fragments': listed[:limit],
            'next_after': listed[limit - 1]['fragment'] if len(listed) > limit else None}


def verify_run(db, packet):
    state, rows = audit_seal(db, *selector(packet))
    return state | {'counts': tally(rows), 'actual': len(rows)}
