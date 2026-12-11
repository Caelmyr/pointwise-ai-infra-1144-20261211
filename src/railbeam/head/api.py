"""Write-once pulse receipts and physical activity accounting."""

import json

from ..rails.api import signpost
from ..wire import canonical, need


OUTCOMES = ('emitted', 'blanked', 'uncertified', 'outside-output')


def decode(row):
    if row is None:
        return None
    band = json.loads(row['band']) if row['band'] else None
    output = {field: row[field] for field in ('rail', 'job', 'pulse', 'x', 'y', 'shadow_revision', 'outcome')}
    need(output['outcome'] in OUTCOMES, 'invalid pulse outcome in ledger', 500)
    return output | {'sequence': row['id'], 'energized': output['outcome'] == 'emitted', 'band': band}


def saved(db, rail, pulse):
    return decode(db.execute('SELECT * FROM pulses WHERE rail=? AND pulse=?', (rail, pulse)).fetchone())


def record(db, command, view):
    band = canonical(view['band']) if view.get('band') else None
    sql = '''INSERT INTO pulses (rail,pulse,job,x,y,shadow_revision,outcome,band)
             VALUES (?,?,?,?,?,?,?,?)'''
    cursor = db.execute(sql, (command.rail, command.pulse, command.job, view['x'], view['y'],
                             view['shadow_revision'], view['outcome'], band))
    receipt = {'rail': command.rail, 'job': command.job, 'pulse': command.pulse, 'sequence': cursor.lastrowid, **view}
    signpost(db, command.rail, 'pulse', command.pulse, {'sequence': cursor.lastrowid, 'outcome': view['outcome']})
    return receipt


def last_emission(db, rail, job):
    row = db.execute('''SELECT * FROM pulses WHERE rail=? AND outcome='emitted'
                        AND (? IS NULL OR job=?) ORDER BY id DESC LIMIT 1''', (rail, job, job)).fetchone()
    return decode(row)


def recent(db, rail, after, limit):
    query = 'SELECT * FROM pulses WHERE rail=? AND id>? ORDER BY id LIMIT ?'
    return [decode(row) for row in db.execute(query, (rail, after, limit + 1))]


def totals(db, rail, job=None):
    counts = dict.fromkeys(OUTCOMES, 0)
    query = '''SELECT outcome,count(*) AS n FROM pulses WHERE rail=? AND (? IS NULL OR job=?) GROUP BY outcome'''
    for row in db.execute(query, (rail, job, job)):
        need(row['outcome'] in counts, 'invalid physical outcome', 500)
        counts[row['outcome']] = row['n']
    return {'attempts': sum(counts.values()), 'energized': counts['emitted'], 'outcomes': counts}


def meters(db, rail, job):
    sql = '''SELECT shadow_revision, outcome, count(*) AS n FROM pulses WHERE rail=? AND job=?
             GROUP BY shadow_revision,outcome ORDER BY shadow_revision,outcome'''
    revisions = {}
    for row in db.execute(sql, (rail, job)):
        number, outcome = row['shadow_revision'], row['outcome']
        need(outcome in OUTCOMES, 'invalid measured outcome', 500)
        counts = revisions.setdefault(number, dict.fromkeys(OUTCOMES, 0))
        counts[outcome] += row['n']
    return [{'revision': number, 'outcomes': counts, 'attempts': sum(counts.values())}
            for number, counts in revisions.items()]
