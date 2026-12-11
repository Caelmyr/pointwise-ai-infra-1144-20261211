"""Batch calibration operations exposed by the CLI and the HTTP receiver."""

import json
from fractions import Fraction

from ..captures.api import observed, sealed
from ..rails.api import get, signpost
from ..scales.api import publish_projective
from ..scales.models import ProjectiveScale
from ..wire import fields, key, need
from .api import load_record, save_record
from .models import READY, fit_ruler


def target_ticks(geometry, raw):
    need(isinstance(raw, list) and 1 <= len(raw) <= 128, 'supply 1..128 target ticks')
    return [geometry.input.inspect(value, 'tick') for value in raw]


def position_view(ruler, ticks):
    positions = []
    for tick in ticks:
        value = ruler.value(tick) if ruler is not None else None
        positions.append({'x': str(tick), 'y': str(value) if value is not None else None})
    return positions


def calibrate(db, packet):
    """Fit one ruler from every valid sight of a sealed sample.

    With ``profile`` and a ready fit the canonical ruler is also published as
    a stored scale profile so the ordinary prepare/fit/emit chain can carry it.
    """
    fields(packet, ('rail', 'run'), ('profile', 'ticks'))
    rail = key(packet['rail'], 'rail')
    run = key(packet['run'], 'run')
    geometry = get(db, rail)
    seal_row = sealed(db, rail, run)
    rows = observed(db, rail, run)
    sights = [row for row in rows if row['tag'] == 'sight']
    blanks = [row for row in rows if row['tag'] == 'blank']
    evidence = [{'reading': row['reading'], 'x': row['x'], 'y': row['y']} for row in sights]
    fit = fit_ruler([(Fraction(row['x']), Fraction(row['y'])) for row in sights])
    ticks = target_ticks(geometry, packet['ticks']) if 'ticks' in packet else []
    positions = position_view(fit.ruler, ticks)
    record_created, proof = save_record(db, rail, run, seal_row['seal'], fit, evidence)
    if record_created:
        signpost(db, rail, 'calibrate', run,
                 {'status': fit.status, 'proof': proof, 'rank': fit.rank,
                  'coefficients': list(fit.coefficients) if fit.coefficients is not None else None,
                  'sight_count': len(sights), 'blank_count': len(blanks)})
    result = {
        'rail': rail,
        'run': run,
        'seal': seal_row['seal'],
        'status': fit.status,
        'ready': fit.status == READY,
        'reason': fit.reason,
        'rank': fit.rank,
        'sight_count': len(sights),
        'blank_count': len(blanks),
        'evidence': evidence,
        'coefficients': list(fit.coefficients) if fit.coefficients is not None else None,
        'ruler': fit.ruler.wire() if fit.ruler is not None else None,
        'proof': proof,
        'positions': positions,
        'record_created': record_created,
    }
    if 'profile' in packet:
        profile = key(packet['profile'], 'profile')
        result['profile'] = profile
        if fit.status == READY:
            ruler, profile_proof, published = publish_projective(db, rail, profile, fit.ruler)
            result['profile_proof'] = profile_proof
            result['profile_created'] = published
            result['published_ruler'] = ruler.wire()
        else:
            result['profile_proof'] = None
            result['profile_created'] = False
            result['publish_refused'] = fit.reason
    return result


def calibration_query(db, packet):
    """Re-query the recorded evidence, ruler and optional exact tick outputs."""
    fields(packet, ('rail', 'run'), ('ticks',))
    rail = key(packet['rail'], 'rail')
    run = key(packet['run'], 'run')
    geometry = get(db, rail)
    row = load_record(db, rail, run)
    coefficients = json.loads(row['coefficients']) if row['coefficients'] else None
    ruler = ProjectiveScale(tuple(coefficients)) if coefficients else None
    ticks = target_ticks(geometry, packet['ticks']) if 'ticks' in packet else []
    return {
        'rail': rail,
        'run': run,
        'seal': row['seal'],
        'status': row['status'],
        'ready': row['status'] == READY,
        'reason': row['reason'],
        'evidence': json.loads(row['evidence']),
        'coefficients': coefficients,
        'ruler': ruler.wire() if ruler is not None else None,
        'proof': row['proof'],
        'positions': position_view(ruler, ticks),
    }
