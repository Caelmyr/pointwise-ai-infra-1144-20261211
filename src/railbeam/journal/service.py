"""Inspection views for control-room handover."""

from ..rails.api import get
from ..shutters.api import revision
from ..wire import count, fields, key
from .api import job_transitions, physical_links, rows, summarize, verify_job, verify_pulse
from .models import page, relative_span, row_bounds


def timeline(db, packet):
    rail, lower, limit, kind, ref = row_bounds(packet)
    return {'rail': rail, **page(rows(db, rail, lower, limit, kind, ref), limit)}


def audit_job(db, packet):
    fields(packet, ('rail', 'job'))
    rail, job = (key(packet[label], label) for label in ('rail', 'job'))
    return verify_job(db, rail, job)


def audit_pulse(db, packet):
    fields(packet, ('rail', 'pulse'))
    rail, pulse = (key(packet[label], label) for label in ('rail', 'pulse'))
    return verify_pulse(db, rail, pulse)


def rollup(db, packet):
    rail, first, last = relative_span(packet)
    events = summarize(db, rail, first, last)
    return {'rail': rail, 'first': first, 'last': last,
            'count': sum(row['events'] for row in events), 'counts': events}


def state(db, packet):
    fields(packet, ('rail',))
    rail = key(packet['rail'], 'rail')
    geometry = get(db, rail)
    guard = revision(db, rail)
    last = db.execute('SELECT MAX(seq) FROM journal WHERE rail=?', (rail,)).fetchone()[0]
    preface = {'rail': rail, 'bench': geometry.bench, 'latest_sequence': last,
               'shadow_revision': guard.revision, 'shadow_proof': guard.proof}
    if last is None:
        return preface | {'last_action': None}
    events = rows(db, rail, last - 1, 1, None, None)
    return preface | {'last_action': events[0]['action']}


def job_events(db, packet):
    fields(packet, ('rail', 'job'), ('after', 'limit'))
    rail, job = (key(packet[label], label) for label in ('rail', 'job'))
    get(db, rail)
    after = count(packet.get('after', 0), 'after', 0, 10**12)
    limit = count(packet.get('limit', 20), 'limit', 1, 100)
    return {'rail': rail, 'job': job, **job_transitions(db, rail, job, after, limit)}


def probe_links(db, packet):
    fields(packet, ('rail',), ('after', 'limit'))
    rail = key(packet['rail'], 'rail')
    after = count(packet.get('after', 0), 'after', 0, 10**12)
    limit = count(packet.get('limit', 20), 'limit', 1, 100)
    return {'rail': rail, **physical_links(db, rail, after, limit)}
