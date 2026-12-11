"""Fit-free manual authoring, reference queries and the ordinary chord report."""

from ..rails.api import get
from ..wire import count, fields, key, need
from .api import catalog, evaluate, find, publish
from .models import compare_profiles


def select(packet, more=(), optional=()):
    fields(packet, ('rail', 'profile', *more), optional)
    return key(packet['rail'], 'rail'), key(packet['profile'], 'profile')


def make_scale(db, packet):
    rail, profile = select(packet, ('knots',))
    scale, proof, created = publish(db, rail, profile, packet['knots'])
    return {'rail': rail, 'profile': profile, 'knots': scale.wire(), 'proof': proof, 'created': created}


def inspect_scale(db, packet):
    rail, profile = select(packet)
    scale, proof = find(db, rail, profile)
    return {'rail': rail, 'profile': profile, 'knots': scale.wire(), 'proof': proof}


def check_positions(db, packet):
    rail, profile = select(packet, ('ticks',))
    geometry = get(db, rail)
    scale, proof = find(db, rail, profile)
    ticks = packet['ticks']
    need(isinstance(ticks, list) and 1 <= len(ticks) <= 128, 'supply 1..128 ticks')
    values = []
    for raw in ticks:
        x = geometry.input.inspect(raw, 'tick')
        y = scale.value(x)
        values.append({'x': str(x), 'y': str(y) if y is not None else None})
    return {'rail': rail, 'profile': profile, 'proof': proof, 'positions': values}


def lesson(db, packet):
    fields(packet, ('rail', 'run'), ('profile',))
    rail, run = (key(packet[label], label) for label in ('rail', 'run'))
    scale = None
    if 'profile' in packet:
        scale, _ = find(db, rail, key(packet['profile'], 'profile'))
    return {'rail': rail, 'run': run, **evaluate(db, rail, run, scale)}


def list_profiles(db, packet):
    fields(packet, ('rail',), ('after', 'limit'))
    rail = key(packet['rail'], 'rail')
    after = key(packet['after'], 'after') if 'after' in packet else ''
    limit = count(packet.get('limit', 20), 'limit', 1, 100)
    data = catalog(db, rail, after, limit)
    return {'rail': rail, 'profiles': data[:limit], 'next_after': data[limit - 1]['profile'] if len(data) > limit else None}


def side_by_side(db, packet):
    fields(packet, ('rail', 'left', 'right', 'ticks'))
    rail, before, after = (key(packet[label], label) for label in ('rail', 'left', 'right'))
    geometry = get(db, rail)
    first, first_proof = find(db, rail, before)
    second, second_proof = find(db, rail, after)
    raw = packet['ticks']
    need(isinstance(raw, list) and 1 <= len(raw) <= 128, 'supply 1..128 ticks')
    coords = [geometry.input.inspect(v, 'tick') for v in raw]
    return {'rail': rail, 'left_proof': first_proof, 'right_proof': second_proof,
            'results': [compare_profiles(first, second, at) for at in coords]}
