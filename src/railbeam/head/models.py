"""A pulse request targets a fitted job and an input-scale position."""

from dataclasses import dataclass
from fractions import Fraction

from ..scales.models import Scale
from ..wire import fields, key, need


@dataclass(frozen=True)
class Pulse:
    rail: str
    job: str
    pulse: str
    tick: object

    @classmethod
    def parse(cls, packet):
        fields(packet, ('rail', 'job', 'pulse', 'x'))
        return cls(*(key(packet[field], field) for field in ('rail', 'job', 'pulse')), packet['x'])


def material_at(card, tick):
    left, right = (Fraction(value) for value in card['positions']['window'])
    if not left <= tick <= right:
        return None
    if card['layout'] == 'indexed':
        for marker in card['preview']:
            if Fraction(marker['x']) == tick:
                return Fraction(marker['y'])
        return None
    need(card['material']['format'] == 'piecewise', 'unsupported native material', 409)
    scale = Scale.decoded(card['material']['knots'])
    return scale.value(tick)


def outcome(geometry, value, shutter):
    if value is None:
        return 'uncertified'
    if not geometry.output.includes(value):
        return 'outside-output'
    return 'blanked' if shutter.band(value) is not None else 'emitted'


def position_view(tick, value, revision, result):
    return {'x': str(tick), 'y': str(value) if value is not None else None, 'shadow_revision': revision,
            'outcome': result, 'energized': result == 'emitted'}
