"""Engineering desk operations for known rail geometry."""

from ..wire import count, fields, key, need, scalar
from .api import bench_inventory, bench_layout, get, names, register
from .models import Rail, fraction_grid, relative_marks


def register_rail(db, packet):
    rail = Rail.parse(packet)
    made, proof = register(db, rail)
    return rail.wire() | {'created': made, 'proof': proof}


def describe_rail(db, packet):
    fields(packet, ('rail',))
    rail = get(db, key(packet['rail'], 'rail'))
    return rail.wire() | {'input_width': str(rail.input.high - rail.input.low),
                          'output_width': str(rail.output.high - rail.output.low), 'native_slots': 1}


def list_rails(db, packet):
    fields(packet, (), ('bench', 'after', 'limit'))
    bench = key(packet['bench'], 'bench') if 'bench' in packet else None
    after = key(packet['after'], 'after') if 'after' in packet else ''
    limit = count(packet.get('limit', 20), 'limit', 1, 100)
    rows = names(db, bench, after, limit)
    return {'rails': rows[:limit], 'next_after': rows[limit - 1]['rail'] if len(rows) > limit else None}


def inspect_axes(db, packet):
    fields(packet, ('rail', 'x', 'y'))
    rail = get(db, key(packet['rail'], 'rail'))
    x, y = (scalar(packet[name], name) for name in ('x', 'y'))
    return {'rail': rail.rail, 'x': str(x), 'y': str(y),
            'input_ok': rail.input.includes(x), 'output_ok': rail.output.includes(y)}


def reference_grid(db, packet):
    fields(packet, ('rail', 'first', 'last', 'divisions'))
    rail = get(db, key(packet['rail'], 'rail'))
    ticks = fraction_grid(rail.input, packet['first'], packet['last'], packet['divisions'])
    return {'rail': rail.rail, 'ticks': ticks}


def bench_status(db, packet):
    fields(packet, ('bench',))
    return bench_inventory(db, key(packet['bench'], 'bench'))


def bench_rails(db, packet):
    fields(packet, ('bench',))
    bench = key(packet['bench'], 'bench')
    return {'bench': bench, 'rails': bench_layout(db, bench)}


def normalize(db, packet):
    fields(packet, ('rail', 'axis', 'positions'))
    geometry = get(db, key(packet['rail'], 'rail'))
    return {'rail': geometry.rail, 'axis': packet['axis'],
            'positions': relative_marks(geometry, packet['axis'], packet['positions'])}


def denormalize(db, packet):
    fields(packet, ('rail', 'axis', 'fraction'))
    geometry = get(db, key(packet['rail'], 'rail'))
    label = packet['axis']
    need(label in ('input', 'output'), 'axis must be input or output')
    axis = geometry.input if label == 'input' else geometry.output
    fraction = scalar(packet['fraction'], 'fraction')
    return {'rail': geometry.rail, 'axis': label, 'fraction': str(fraction), 'position': str(axis.position(fraction))}
