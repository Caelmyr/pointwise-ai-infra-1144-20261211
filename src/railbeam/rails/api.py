"""Registration, physical bay inventory and location reads."""

import json

from ..wire import canonical, digest, need
from .models import Rail


def get(db, rail):
    row = db.execute('SELECT spec,proof FROM rails WHERE rail=?', (rail,)).fetchone()
    need(row is not None, 'unknown rail', 404)
    body = json.loads(row['spec'])
    need(digest(body) == row['proof'], 'rail geometry failed verification', 500)
    return Rail.parse(body)


def signpost(db, rail, action, ref, values):
    cursor = db.execute('INSERT INTO journal (rail,action,ref,details) VALUES (?,?,?,?)',
                        (rail, action, ref, canonical(values)))
    return cursor.lastrowid


def register(db, rail):
    content = rail.wire()
    proof = digest(content)
    prior = db.execute('SELECT proof FROM rails WHERE rail=?', (rail.rail,)).fetchone()
    if prior is not None:
        need(proof == prior['proof'], 'rail geometry is immutable', 409)
        need(get(db, rail.rail) == rail, 'stored geometry no longer matches registration', 500)
        initial = db.execute('SELECT fingerprint FROM shadow WHERE rail=? AND revision=0', (rail.rail,)).fetchone()
        need(initial is not None and initial['fingerprint'] == digest([]),
             'historical rail was not initialized with an empty shutter', 500)
        return False, proof
    db.execute('INSERT INTO rails VALUES (?,?,?,?)', (rail.rail, rail.bench, canonical(content), proof))
    db.execute('INSERT INTO shadow VALUES (?,0,?,?,?)', (rail.rail, 'initial', '[]', digest([])))
    signpost(db, rail.rail, 'registration', rail.bench, {'proof': proof})
    return True, proof


def names(db, bench, after, take):
    query = 'SELECT rail,spec FROM rails WHERE rail>? AND (? IS NULL OR bench=?) ORDER BY rail LIMIT ?'
    rows = db.execute(query, (after, bench, bench, take + 1))
    return [json.loads(row['spec']) for row in rows]


def bench_inventory(db, bench):
    rows = db.execute('SELECT rail,spec FROM rails WHERE bench=? ORDER BY rail', (bench,))
    rails = [Rail.parse(json.loads(row['spec'])) for row in rows]
    counts = db.execute('''SELECT m.kind,count(*) AS n FROM mounted m JOIN rails r USING(rail)
                           WHERE r.bench=? GROUP BY m.kind''', (bench,))
    occupation = {row['kind']: row['n'] for row in counts}
    return {'bench': bench, 'rails': len(rails), 'indexed_pockets': sum(rail.pockets for rail in rails),
            'native_total': len(rails), 'mounted': occupation,
            'native_free': len(rails) - sum(occupation.values())}


def bench_layout(db, bench):
    sql = '''SELECT r.spec,m.kind,m.owner,f.job FROM rails r LEFT JOIN mounted m USING(rail)
             LEFT JOIN fitted f USING(rail) WHERE r.bench=? ORDER BY r.rail'''
    layout = []
    for row in db.execute(sql, (bench,)):
        geometry = Rail.parse(json.loads(row['spec']))
        native = None if row['kind'] is None else {'kind': row['kind'], 'owner': row['owner']}
        layout.append({'rail': geometry.rail, 'input': geometry.input.wire(), 'output': geometry.output.wire(),
                       'native': native, 'fitted': row['job'], 'pockets': geometry.pockets})
    return layout
