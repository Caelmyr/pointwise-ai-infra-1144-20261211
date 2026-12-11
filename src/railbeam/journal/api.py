"""Cross-reference staged material, fitted cards and written receipts."""

import json
from fractions import Fraction

from ..cards.api import fitted, load, mounted
from ..head.api import recent, saved, totals
from ..rails.api import get
from ..shutters.api import revision
from ..wire import need
from .models import digest_view, links_mark, transition_summary


def rows(db, rail, after, limit, kind, ref):
    get(db, rail)
    query = '''SELECT seq,action,ref,details FROM journal WHERE rail=? AND seq>?
               AND (? IS NULL OR action=?) AND (? IS NULL OR ref=?) ORDER BY seq LIMIT ?'''
    args = (rail, after, kind, kind, ref, ref, limit + 1)
    return [{'sequence': row['seq'], 'action': row['action'], 'ref': row['ref'], 'data': json.loads(row['details'])}
            for row in db.execute(query, args)]


def summarize(db, rail, first, last):
    get(db, rail)
    query = '''SELECT action,count(*) AS n FROM journal WHERE rail=? AND seq>=? AND seq<=?
               GROUP BY action ORDER BY action'''
    return [{'action': row['action'], 'events': row['n']} for row in db.execute(query, (rail, first, last))]


def event_for(db, rail, action, ref):
    row = db.execute('SELECT seq,details FROM journal WHERE rail=? AND action=? AND ref=? ORDER BY seq LIMIT 1',
                     (rail, action, ref)).fetchone()
    if row is None:
        return None
    return {'seq': row['seq'], 'data': json.loads(row['details'])}


def verify_job(db, rail, job):
    calibration = load(db, rail, job)
    result = digest_view(calibration)
    active = fitted(db, rail)
    rack = mounted(db, rail)
    after = revision(db, rail)
    installed = active is not None and active['proof'] == calibration['proof']
    bound = False
    if installed and calibration['layout'] == 'native':
        bound = (rack is not None and rack['kind'] == 'calibration' and rack['owner'] == job
                 and rack['content']['proof'] == calibration['proof'])
    if installed and calibration['layout'] == 'indexed':
        bound = rack is None or rack['kind'] == 'monitor'
    stage = event_for(db, rail, 'stage', job)
    stage_proof = stage['data']['proof'] if stage is not None else None
    return result | {'fitted': installed, 'mounted_consistent': bound if installed else None,
                     'stage_logged': stage_proof == calibration['proof'],
                     'current_shadow': after.revision, **totals(db, rail, job)}


def verify_pulse(db, rail, pulse):
    receipt = saved(db, rail, pulse)
    need(receipt is not None, 'unknown pulse', 404)
    card = load(db, rail, receipt['job'])
    guard = revision(db, rail, receipt['shadow_revision'])
    output = Fraction(receipt['y']) if receipt['y'] is not None else None
    recorded_band = guard.band(output) if output is not None else None
    row = event_for(db, rail, 'pulse', pulse)
    linked = False
    if row is not None:
        detail = row['data']
        linked = detail['sequence'] == receipt['sequence'] and detail['outcome'] == receipt['outcome']
    return receipt | {'linked': linked, 'card_proof': card['proof'], 'is_in_recorded_band': recorded_band is not None}


def job_transitions(db, rail, job, after, limit):
    query = '''SELECT seq,action,details FROM journal WHERE rail=? AND ref=? AND seq>?
               AND action IN ('stage','fit','eject') ORDER BY seq LIMIT ?'''
    events = [{'sequence': row['seq'], 'action': row['action'], 'data': json.loads(row['details'])}
              for row in db.execute(query, (rail, job, after, limit + 1))]
    visible = events[:limit]
    return {'events': visible, 'next_after': visible[-1]['sequence'] if len(events) > limit else None,
            **transition_summary(visible)}


def physical_links(db, rail, after, limit):
    get(db, rail)
    entries = recent(db, rail, after, limit)
    refs = []
    for receipt in entries[:limit]:
        marker = event_for(db, rail, 'pulse', receipt['pulse'])
        if marker is not None:
            details = marker['data']
            if details['sequence'] != receipt['sequence'] or details['outcome'] != receipt['outcome']:
                marker = None
        refs.append(links_mark(receipt, marker))
    return {'links': refs, 'linked': sum(row['event_sequence'] is not None for row in refs),
            'next_after': entries[limit - 1]['sequence'] if len(entries) > limit else None}
