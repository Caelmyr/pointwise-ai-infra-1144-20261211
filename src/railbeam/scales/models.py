"""Hand-entered piecewise straight scales, evaluated exactly."""

from bisect import bisect_left
from dataclasses import dataclass
from fractions import Fraction

from ..wire import fields, need


@dataclass(frozen=True)
class Scale:
    marks: tuple

    @classmethod
    def parse(cls, rail, points):
        need(isinstance(points, list) and 2 <= len(points) <= 64, 'a scale needs 2..64 knots')
        parsed = []
        for point in points:
            fields(point, ('x', 'y'))
            x = rail.input.inspect(point['x'], 'x')
            y = rail.output.inspect(point['y'], 'y')
            parsed.append((x, y))
        for (x0, y0), (x1, y1) in zip(parsed, parsed[1:]):
            need(x0 < x1, 'scale input knots must increase')
            need(y0 <= y1, 'scale output knots must not decrease')
        return cls(tuple(parsed))

    @classmethod
    def decoded(cls, wire):
        return cls(tuple((Fraction(record['x']), Fraction(record['y'])) for record in wire))

    def wire(self):
        return [{'x': str(x), 'y': str(y)} for x, y in self.marks]

    def value(self, tick):
        positions = [x for x, _ in self.marks]
        left = bisect_left(positions, tick)
        if left < len(positions) and positions[left] == tick:
            return self.marks[left][1]
        if left == 0 or left == len(positions):
            return None
        x0, y0 = self.marks[left - 1]
        x1, y1 = self.marks[left]
        return y0 + (y1 - y0) * (tick - x0) / (x1 - x0)

    def covers(self, lower, upper):
        return self.marks[0][0] <= lower <= upper <= self.marks[-1][0]


def paired(rows):
    return [(Fraction(row['x']), Fraction(row['y'])) for row in rows if row['tag'] == 'sight']


def chord(points):
    if not points:
        return None
    first, last = min(points), max(points)
    if first[0] == last[0]:
        return None
    return Scale((first, last))


def residuals(points, scale):
    errors = []
    for x, y in points:
        at = scale.value(x)
        errors.append({'x': str(x), 'measured': str(y), 'estimate': str(at) if at is not None else None,
                       'error': str(y - at) if at is not None else None})
    return errors


def distribution(errors):
    measured = [Fraction(row['error']) for row in errors if row['error'] is not None]
    if not measured:
        return {'rated': 0, 'out_of_scope': len(errors), 'largest_error': None, 'mean_signed_error': None}
    return {'rated': len(measured), 'out_of_scope': len(errors) - len(measured),
            'largest_error': str(max(abs(error) for error in measured)),
            'mean_signed_error': str(sum(measured, Fraction()) / len(measured))}


def compare_profiles(left, right, ticks):
    one, two = (profile.value(ticks) for profile in (left, right))
    return {'x': str(ticks), 'left': str(one) if one is not None else None,
            'right': str(two) if two is not None else None,
            'difference': str(two - one) if one is not None and two is not None else None}
