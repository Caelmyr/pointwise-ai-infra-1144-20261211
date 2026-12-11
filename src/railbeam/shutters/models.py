"""Closed forbidden regions in the physical output scale."""

from dataclasses import dataclass
from fractions import Fraction

from ..wire import count, digest, fields, key, need


@dataclass(frozen=True, order=True)
class Band:
    first: Fraction
    last: Fraction

    def contains(self, output):
        return self.first <= output <= self.last

    def wire(self):
        return [str(self.first), str(self.last)]


def decode(bands):
    return tuple(Band(Fraction(first), Fraction(last)) for first, last in bands)


def clean(geometry, raw):
    need(isinstance(raw, list) and len(raw) <= 64, 'shutter accepts at most 64 intervals')
    bands = []
    for item in raw:
        need(isinstance(item, list) and len(item) == 2, 'each band needs both endpoints')
        start, stop = (geometry.output.inspect(value, 'band endpoint') for value in item)
        need(start <= stop, 'band endpoints must increase')
        bands.append(Band(start, stop))
    merged = []
    for band in sorted(bands):
        if merged and band.first <= merged[-1].last:
            tail = merged[-1]
            merged[-1] = Band(tail.first, max(tail.last, band.last))
        else:
            merged.append(band)
    return [band.wire() for band in merged]


@dataclass(frozen=True)
class Revision:
    rail: str
    revision: int
    change: str
    bands: tuple
    proof: str

    def wire(self):
        return {'rail': self.rail, 'revision': self.revision, 'change': self.change,
                'bands': [band.wire() for band in self.bands], 'proof': self.proof}

    def band(self, value):
        return next((band for band in self.bands if band.contains(value)), None)

    def intersections(self, first, last):
        slices = []
        for band in self.bands:
            low, high = max(first, band.first), min(last, band.last)
            if low <= high:
                slices.append(Band(low, high))
        return slices


def change_fields(packet):
    fields(packet, ('rail', 'change', 'expect_revision', 'bands'))
    rail = key(packet['rail'], 'rail')
    change = key(packet['change'], 'change')
    expect = count(packet['expect_revision'], 'expect_revision', 0, 10**12)
    return rail, change, expect


def signature(ranges):
    return digest(ranges)


def clearance(gate, first, last):
    need(first <= last, 'clearance limits must increase')
    overlap = gate.intersections(first, last)
    return {'window': [str(first), str(last)], 'revision': gate.revision,
            'blocked_width': str(sum((part.last - part.first for part in overlap), Fraction())),
            'overlaps': [part.wire() for part in overlap], 'clear': not overlap}


def diff(old, new):
    first, last = set(old.bands), set(new.bands)
    return {'before': old.revision, 'after': new.revision, 'same_material': old.proof == new.proof,
            'added': [band.wire() for band in sorted(last - first)],
            'removed': [band.wire() for band in sorted(first - last)],
            'kept': [band.wire() for band in sorted(first & last)]}
