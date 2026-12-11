"""Exact rational recovery of the unique reversible projective ruler.

The ruler has the form ``y = (a*x + b) / (c*x + d)``.  Every sight reading
``(x_i, y_i)`` contributes one homogeneous linear equation in the coefficient
vector ``(a, b, c, d)``::

    x_i*a + b - x_i*y_i*c - y_i*d = 0.

Gauss-Jordan elimination over :class:`Fraction` keeps integers and integer
ratios exact.  A rank-3 system has a one-dimensional nullspace: exactly one
projective ruler class (the four coefficients are only defined up to a common
non-zero factor).  Rank 4 means the evidence contradicts every ruler; rank at
most 2 leaves several rulers, so the evidence is insufficient.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import gcd

from ..scales.models import ProjectiveScale

READY = 'ready'
INSUFFICIENT = 'insufficient'
CONFLICT = 'conflict'
UNDEFINED = 'undefined'
DEGENERATE = 'degenerate'

STATUSES = (READY, INSUFFICIENT, CONFLICT, UNDEFINED, DEGENERATE)


@dataclass(frozen=True)
class Fit:
    status: str
    reason: str | None
    rank: int
    coefficients: tuple | None
    ruler: ProjectiveScale | None


def nullspace(matrix, width):
    """Return ``(rank, basis_vectors)`` of the exact nullspace of ``matrix``."""
    rows = [row[:] for row in matrix]
    height = len(rows)
    rank = 0
    pivot_row = [-1] * width
    for column in range(width):
        pivot = next((i for i in range(rank, height) if rows[i][column] != 0), None)
        if pivot is None:
            continue
        rows[rank], rows[pivot] = rows[pivot], rows[rank]
        pivot_value = rows[rank][column]
        rows[rank] = [value / pivot_value for value in rows[rank]]
        for i in range(height):
            if i != rank and rows[i][column] != 0:
                factor = rows[i][column]
                rows[i] = [rows[i][j] - factor * rows[rank][j] for j in range(width)]
        pivot_row[column] = rank
        rank += 1
        if rank == height:
            break
    basis = []
    for free_column in range(width):
        if pivot_row[free_column] != -1:
            continue
        vector = [Fraction(0) for _ in range(width)]
        vector[free_column] = Fraction(1)
        for column in range(width):
            if pivot_row[column] != -1:
                vector[column] = -rows[pivot_row[column]][free_column]
        basis.append(tuple(vector))
    return rank, basis


def canonical_coefficients(vector):
    """Reduce a rational coefficient vector to primitive signed integers."""
    common_denominator = 1
    for value in vector:
        denominator = value.denominator
        common_denominator = common_denominator // gcd(common_denominator, denominator) * denominator
    integers = [int(value * common_denominator) for value in vector]
    common_divisor = 0
    for value in integers:
        common_divisor = gcd(common_divisor, abs(value))
    integers = [value // common_divisor for value in integers]
    for value in integers:
        if value != 0:
            if value < 0:
                integers = [-item for item in integers]
            break
    return tuple(integers)


def fit_ruler(points):
    """Fit the unique admissible ruler for ``points`` as exact ``(x, y)`` pairs."""
    if not points:
        return Fit(INSUFFICIENT, 'sealed sample has no sight readings', 0, None, None)
    matrix = [[x, Fraction(1), -x * y, -y] for x, y in points]
    rank, basis = nullspace(matrix, 4)
    if rank >= 4 or not basis:
        return Fit(CONFLICT,
                   f'{len(points)} sight readings contradict every projective ruler '
                   f'(linear rank {rank} of 3)', rank, None, None)
    if rank < 3 or len(basis) != 1:
        return Fit(INSUFFICIENT,
                   f'evidence does not uniquely determine one projective ruler '
                   f'(linear rank {rank} of 3, {len(points)} sight readings)',
                   rank, None, None)
    coefficients = canonical_coefficients(basis[0])
    ruler = ProjectiveScale(coefficients)
    for x, y in points:
        denominator = ruler.c * x + ruler.d
        if denominator == 0:
            return Fit(UNDEFINED, f'projective ruler is undefined at evidence x={x}',
                       rank, coefficients, ruler)
        if ruler.a * x + ruler.b != y * denominator:
            return Fit(CONFLICT, 'canonical ruler does not reproduce a sealed sight reading',
                       rank, coefficients, ruler)
    if ruler.determinant() == 0:
        return Fit(DEGENERATE,
                   'the fitted ruler is degenerate and not reversible (a*d-b*c=0)',
                   rank, coefficients, ruler)
    return Fit(READY, None, rank, coefficients, ruler)
