"""Native scale cartridges and finite indexed calibration pockets."""

from dataclasses import dataclass
from fractions import Fraction

from ..scales.models import ProjectiveScale
from ..wire import digest, fields, key, need, scalar


LAYOUTS = ('native', 'indexed')


@dataclass(frozen=True)
class Order:
    rail: str
    job: str
    profile: str
    layout: str
    raw_window: list
    raw_ticks: list

    @classmethod
    def parse(cls, packet):
        fields(packet, ('rail', 'job', 'profile', 'layout', 'window', 'ticks'))
        rail, job, profile = (key(packet[label], label) for label in ('rail', 'job', 'profile'))
        layout = packet['layout']
        need(layout in LAYOUTS, 'unknown card layout')
        return cls(rail, job, profile, layout, packet['window'], packet['ticks'])

    def scope(self, rail):
        return scope(rail, self.raw_window, self.raw_ticks)


def scope(rail, window, ticks):
    need(isinstance(window, list) and len(window) == 2, 'window needs both endpoints')
    start, stop = (rail.input.inspect(value, 'window') for value in window)
    need(start <= stop, 'window endpoints must increase')
    need(isinstance(ticks, list) and 1 <= len(ticks) <= 128, 'supply 1..128 requested ticks')
    positions = sorted(rail.input.inspect(value, 'tick') for value in ticks)
    need(len(set(positions)) == len(positions), 'repeated required tick')
    need(positions[0] >= start and positions[-1] <= stop, 'a requested tick is outside its window')
    return start, stop, positions


def card_layout(geometry, layout, marks):
    native = layout == 'native'
    need(native or len(marks) <= geometry.pockets, 'indexed pockets exhausted', 409)
    return {'native_slots': int(native), 'indexed_pockets': 0 if native else len(marks)}


def destinations(start, stop, markers):
    return {'window': [str(start), str(stop)], 'ticks': [str(value) for value in markers]}


def build(order, ruler, proof, start, stop, ticks, shutter, geometry):
    projective = isinstance(ruler, ProjectiveScale)
    if projective:
        # Native continuous certification: every input in the window must be
        # defined and the whole image must stay inside the physical output axis.
        ruler.certify_window(geometry, start, stop)
    else:
        need(ruler.covers(start, stop), 'manual scale does not cover the order window', 409)
    points = []
    for x in ticks:
        y = ruler.value(x)
        need(y is not None, 'scale is undefined at a required positioning mark', 409)
        points.append({'x': str(x), 'y': str(y)})
    if order.layout == 'native':
        if projective:
            material = {'format': 'projective', 'coefficients': list(ruler.coeffs)}
        else:
            material = {'format': 'piecewise', 'knots': ruler.wire()}
    else:
        # The indexed card carries only the finite certified mark table;
        # unlisted positions are answered as uncertified by the head.
        material = {'format': 'points'}
    return {'rail': order.rail, 'job': order.job, 'source': order.profile, 'source_proof': proof,
            'layout': order.layout, 'positions': destinations(start, stop, ticks), 'preview': points,
            'material': material,
            # Manual cards replay the shade page captured at prepare time; the
            # batch-calibrated projective ruler tracks the live controller band.
            'gate_policy': 'live' if projective else 'pinned',
            'shadow_at_prepare': shutter.revision, **card_layout(geometry, order.layout, ticks)}


def identity(profile, layout, start, stop, ticks):
    return digest([profile, layout, destinations(start, stop, ticks)])


def manual_reference(packet, raw):
    fields(raw, ('monitor', 'reference_x', 'reference_y'))
    monitor = key(raw['monitor'], 'monitor')
    reading = packet.input.inspect(raw['reference_x'], 'reference_x')
    mark = packet.output.inspect(raw['reference_y'], 'reference_y')
    return monitor, {'reference_x': str(reading), 'reference_y': str(mark)}
