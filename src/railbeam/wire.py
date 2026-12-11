"""JSON field validation and the wire representation of rational positions."""

import hashlib
import json
import re
from fractions import Fraction


class Fault(ValueError):
    def __init__(self, detail, code=400):
        super().__init__(detail)
        self.code = code


def need(value, detail, code=400):
    if not value:
        raise Fault(detail, code)


def fields(payload, required, optional=()):
    need(isinstance(payload, dict), 'expected a JSON object')
    keys = payload.keys()
    missing = set(required) - keys
    extra = keys - set(required) - set(optional)
    need(not missing, 'missing fields: ' + ', '.join(sorted(missing)))
    need(not extra, 'unexpected fields: ' + ', '.join(sorted(extra)))
    return payload


def key(value, label):
    need(isinstance(value, str) and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}', value),
         f'{label} must be a short identifier')
    return value


def count(value, label, low, high):
    need(type(value) is int and low <= value <= high, f'{label} must be an integer in {low}..{high}')
    return value


def scalar(value, label):
    if type(value) is int:
        need(abs(value) <= 10**14, f'{label} is too large')
        return Fraction(value)
    need(isinstance(value, str) and re.fullmatch(r'-?(?:0|[1-9][0-9]{0,39})(?:/[1-9][0-9]{0,39})?', value),
         f'{label} requires an exact rational')
    return Fraction(value)


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(',', ':'))


def digest(data):
    return hashlib.sha256(canonical(data).encode('ascii')).hexdigest()


def proof(value):
    need(isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value), 'invalid proof')
    return value
