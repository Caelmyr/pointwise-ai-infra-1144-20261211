"""The two axes of a rail and its receiver capacities."""

from dataclasses import dataclass
from fractions import Fraction

from ..wire import count, fields, key, need, scalar


@dataclass(frozen=True)
class Axis:
    low: Fraction
    high: Fraction

    @classmethod
    def parse(cls, pair, label):
        need(isinstance(pair, list) and len(pair) == 2, f'{label} must contain two limits')
        a, b = (scalar(value, label) for value in pair)
        need(a < b, f'{label} limits must increase')
        return cls(a, b)

    def includes(self, value):
        return self.low <= value <= self.high

    def inspect(self, raw, label):
        value = scalar(raw, label)
        need(self.includes(value), f'{label} is outside the rail')
        return value

    def wire(self):
        return [str(self.low), str(self.high)]

    def fraction(self, value):
        return (value - self.low) / (self.high - self.low)

    def position(self, fraction):
        need(0 <= fraction <= 1, 'axis fraction outside 0..1')
        return self.low + fraction * (self.high - self.low)


@dataclass(frozen=True)
class Rail:
    rail: str
    bench: str
    input: Axis
    output: Axis
    pockets: int

    @classmethod
    def parse(cls, packet):
        fields(packet, ('rail', 'bench', 'input', 'output', 'pockets'))
        rail, bench = (key(packet[label], label) for label in ('rail', 'bench'))
        return cls(rail, bench, Axis.parse(packet['input'], 'input'), Axis.parse(packet['output'], 'output'),
                   count(packet['pockets'], 'pockets', 1, 128))

    def wire(self):
        return {'rail': self.rail, 'bench': self.bench, 'input': self.input.wire(),
                'output': self.output.wire(), 'pockets': self.pockets}


def fraction_grid(axis, first, last, divisions):
    start = axis.inspect(first, 'first')
    finish = axis.inspect(last, 'last')
    need(start <= finish, 'scan limits must increase')
    pieces = count(divisions, 'divisions', 1, 128)
    spacing = (finish - start) / pieces
    return [str(start + spacing * i) for i in range(pieces + 1)]


def relative_marks(geometry, axis, positions):
    need(axis in ('input', 'output'), 'axis must be input or output')
    need(isinstance(positions, list) and 1 <= len(positions) <= 128, 'supply 1..128 positions')
    coordinates = geometry.input if axis == 'input' else geometry.output
    marks = []
    for item in positions:
        absolute = coordinates.inspect(item, 'position')
        marks.append({'absolute': str(absolute), 'fraction': str(coordinates.fraction(absolute))})
    return marks
