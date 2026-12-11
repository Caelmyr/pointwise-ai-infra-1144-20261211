"""Operate the terminal and record each physical pulse exactly once."""

from ..cards.api import fitted, load, mounted
from ..rails.api import get
from ..shutters.api import revision
from ..wire import count, fields, key, need
from .api import last_emission, meters, recent, record, saved, totals
from .models import Pulse, material_at, outcome, position_view


def active_card(db, rail, job):
    current = fitted(db, rail)
    need(current is not None and current['job'] == job, 'requested calibration is not fitted', 409)
    if current['layout'] == 'native':
        slot = mounted(db, rail)
        need(slot is not None and slot['kind'] == 'calibration' and slot['owner'] == job,
             'fitted card disconnected from native slot', 409)
        need(slot['content']['proof'] == current['proof'], 'fitted card has different mounted material', 409)
    return current


def read_gate(db, card):
    # Batch-calibrated projective rulers are live conversion cards: every new
    # request is checked against the controller's current closed bands.  The
    # legacy manual piecewise card keeps the shade page captured at prepare.
    live = card.get('gate_policy') == 'live' or card['material'].get('format') == 'projective'
    if live:
        return revision(db, card['rail'])
    return revision(db, card['rail'], card['shadow_at_prepare'])


def check_position(card, geometry, tick, gate):
    value = material_at(card, tick)
    result = outcome(geometry, value, gate)
    band = None
    if value is not None and geometry.output.includes(value):
        matched = gate.band(value)
        if matched is not None:
            band = matched.wire()
    return position_view(tick, value, gate.revision, result, band)


def inspect_position(db, card, geometry, tick):
    return check_position(card, geometry, tick, read_gate(db, card))


def emit(db, packet):
    command = Pulse.parse(packet)
    geometry = get(db, command.rail)
    x = geometry.input.inspect(command.tick, 'x')
    previous = saved(db, command.rail, command.pulse)
    if previous is not None:
        need(previous['job'] == command.job and previous['x'] == str(x), 'pulse key already binds another request', 409)
        return previous | {'replayed': True}
    card = active_card(db, command.rail, command.job)
    return record(db, command, inspect_position(db, card, geometry, x)) | {'replayed': False}


def preview(db, packet):
    fields(packet, ('rail', 'job', 'x'))
    rail, job = (key(packet[label], label) for label in ('rail', 'job'))
    geometry = get(db, rail)
    x = geometry.input.inspect(packet['x'], 'x')
    return {'rail': rail, 'job': job, **inspect_position(db, active_card(db, rail, job), geometry, x)}


def receipt(db, packet):
    fields(packet, ('rail', 'pulse'))
    rail, pulse = (key(packet[label], label) for label in ('rail', 'pulse'))
    existing = saved(db, rail, pulse)
    need(existing is not None, 'no such pulse receipt', 404)
    return existing


def list_receipts(db, packet):
    fields(packet, ('rail',), ('after', 'limit'))
    rail = key(packet['rail'], 'rail')
    get(db, rail)
    after = count(packet.get('after', 0), 'after', 0, 10**12)
    limit = count(packet.get('limit', 20), 'limit', 1, 100)
    rows = recent(db, rail, after, limit)
    return {'rail': rail, 'receipts': rows[:limit], 'next_after': rows[limit - 1]['sequence'] if len(rows) > limit else None}


def activity(db, packet):
    fields(packet, ('rail',), ('job',))
    rail = key(packet['rail'], 'rail')
    get(db, rail)
    job = key(packet['job'], 'job') if 'job' in packet else None
    return {'rail': rail, 'job': job, **totals(db, rail, job)}


def inspect_output_meter(db, packet):
    fields(packet, ('rail', 'job'))
    rail, job = (key(packet[label], label) for label in ('rail', 'job'))
    card = load(db, rail, job)
    rows = meters(db, rail, job)
    latest = last_emission(db, rail, job)
    return {'rail': rail, 'job': job, 'proof': card['proof'], 'by_revision': rows, 'last_emission': latest}


def check_marks(db, packet):
    fields(packet, ('rail', 'job'))
    rail, job = (key(packet[label], label) for label in ('rail', 'job'))
    geometry = get(db, rail)
    card = active_card(db, rail, job)
    gate = read_gate(db, card)
    data = []
    for tick in card['positions']['ticks']:
        position = geometry.input.inspect(tick, 'tick')
        data.append(check_position(card, geometry, position, gate))
    return {'rail': rail, 'job': job, 'marks': data, 'can_energize': sum(row['energized'] for row in data),
            'shadow_revision': gate.revision, 'proof': card['proof']}
