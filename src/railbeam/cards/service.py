"""Prepare and install calibration cards and live monitor references."""

from ..rails.api import get, signpost
from ..scales.api import find
from ..shutters.api import revision
from ..wire import fields, key, need, proof
from .api import cached, decode, eject, fit, fitted, load, mount_monitor, mounted, stage
from .models import Order, build, identity, manual_reference


def prepare(db, packet):
    order = Order.parse(packet)
    geometry = get(db, order.rail)
    start, stop, ticks = order.scope(geometry)
    descriptor = identity(order.profile, order.layout, start, stop, ticks)
    exists = cached(db, order.rail, order.job)
    if exists is not None:
        need(exists['identity'] == descriptor, 'work card name already has a different scope', 409)
        return decode(exists, order.rail, order.job) | {'created': False}
    scale, source_proof = find(db, order.rail, order.profile)
    shutter = revision(db, order.rail)
    card = build(order, scale, source_proof, start, stop, ticks, shutter, geometry)
    return stage(db, card, descriptor)


def card_request(packet, extra=()):
    fields(packet, ('rail', 'job', *extra))
    return key(packet['rail'], 'rail'), key(packet['job'], 'job')


def load_card(db, packet):
    rail, job = card_request(packet, ('proof',))
    card = load(db, rail, job)
    need(card['proof'] == proof(packet['proof']), 'wrong work card proof', 409)
    created = fit(db, card)
    return {'rail': rail, 'job': job, 'proof': card['proof'], 'layout': card['layout'], 'created': created}


def view_card(db, packet):
    return load(db, *card_request(packet))


def eject_card(db, packet):
    rail, job = card_request(packet)
    eject(db, rail, job)
    return {'rail': rail, 'job': job, 'ejected': True}


def install_monitor(db, packet):
    fields(packet, ('rail', 'monitor', 'reference_x', 'reference_y'))
    rail = get(db, key(packet['rail'], 'rail'))
    monitor, content = manual_reference(rail, {label: val for label, val in packet.items() if label != 'rail'})
    created = mount_monitor(db, rail.rail, monitor, content)
    return {'rail': rail.rail, 'monitor': monitor, 'created': created, **content}


def read_monitor(db, packet):
    fields(packet, ('rail', 'monitor'))
    rail, monitor = (key(packet[field], field) for field in ('rail', 'monitor'))
    current = mounted(db, rail)
    need(current is not None and current['kind'] == 'monitor' and current['owner'] == monitor,
         'monitor is not mounted', 404)
    return {'rail': rail, 'monitor': monitor, **current['content']}


def release_monitor(db, packet):
    current = read_monitor(db, packet)
    db.execute('DELETE FROM mounted WHERE rail=?', (current['rail'],))
    signpost(db, current['rail'], 'unmount', current['monitor'], {})
    return current | {'released': True}


def state(db, packet):
    fields(packet, ('rail',))
    rail = key(packet['rail'], 'rail')
    geometry = get(db, rail)
    calibration = fitted(db, rail)
    occupant = mounted(db, rail)
    return {'rail': rail, 'native': occupant, 'fitted': None if calibration is None else calibration['job'],
            'used_pockets': 0 if calibration is None else calibration['indexed_pockets'], 'pockets': geometry.pockets}
