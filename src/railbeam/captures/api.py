"""Store individual observations and seal a whole camera run."""

from ..rails.api import get, signpost
from ..wire import digest, need
from .models import header


def run(db, rail, name):
    row = db.execute('SELECT * FROM capture WHERE rail=? AND run=?', (rail, name)).fetchone()
    need(row is not None, 'unknown capture run', 404)
    return dict(row)


def open_run(db, rail, name, meter):
    get(db, rail)
    existing = db.execute('SELECT meter FROM capture WHERE rail=? AND run=?', (rail, name)).fetchone()
    if existing is not None:
        need(existing['meter'] == meter, 'capture belongs to a different meter', 409)
        return False
    db.execute('INSERT INTO capture VALUES (?,?,?,NULL)', (rail, name, meter))
    return True


def observed(db, rail, name, fragment=None):
    sql = '''SELECT reading,fragment,x,y,tag FROM readings WHERE rail=? AND run=?
             AND (? IS NULL OR fragment=?) ORDER BY reading'''
    return [dict(row) for row in db.execute(sql, (rail, name, fragment, fragment))]


def fragment_record(db, rail, name, fragment):
    return db.execute('SELECT proof,row_count FROM uploads WHERE rail=? AND run=? AND fragment=?',
                      (rail, name, fragment)).fetchone()


def append_rows(db, fragment):
    rail = get(db, fragment.rail)
    current = run(db, fragment.rail, fragment.run)
    rows = fragment.normalized(rail)
    check = digest(rows)
    args = (fragment.rail, fragment.run, fragment.fragment)
    saved = fragment_record(db, *args)
    if saved:
        need(saved['proof'] == check, 'fragment already carries other readings', 409)
        return {'proof': check, 'rows': len(rows), 'created': False}
    need(current['seal'] is None, 'capture is sealed', 409)
    names = db.execute('SELECT reading FROM readings WHERE rail=? AND run=?', (fragment.rail, fragment.run))
    existing = {row['reading'] for row in names}
    need(len(existing) + len(rows) <= 4096, 'capture capacity reached', 409)
    need(not any(row['reading'] in existing for row in rows), 'reading already ingested in another fragment', 409)
    db.execute('INSERT INTO uploads VALUES (?,?,?,?,?)', (*args, check, len(rows)))
    db.executemany('INSERT INTO readings VALUES (?,?,?,?,?,?,?)',
                   ((fragment.rail, fragment.run, row['reading'], fragment.fragment, row['x'], row['y'], row['tag'])
                    for row in rows))
    return {'proof': check, 'rows': len(rows), 'created': True}


def sealed(db, rail, name):
    state = run(db, rail, name)
    need(state['seal'] is not None, 'capture is open', 409)
    return state


def seal(db, rail, name):
    state = run(db, rail, name)
    rows = observed(db, rail, name)
    need(any(row['tag'] == 'sight' for row in rows), 'capture has no sight readings', 409)
    signed = header(rail, name, state['meter'], rows)
    if state['seal'] is not None:
        need(state['seal'] == signed, 'sealed readings have changed', 500)
        return state | {'created': False}
    db.execute('UPDATE capture SET seal=? WHERE rail=? AND run=?', (signed, rail, name))
    signpost(db, rail, 'seal', name, {'proof': signed, 'count': len(rows)})
    return state | {'seal': signed, 'created': True}


def verify_fragment(db, rail, run_name, fragment):
    run(db, rail, run_name)
    record = fragment_record(db, rail, run_name, fragment)
    need(record is not None, 'unknown fragment', 404)
    rows = observed(db, rail, run_name, fragment)
    need(len(rows) == record['row_count'], 'stored fragment size changed', 500)
    material = [{key: row[key] for key in ('reading', 'x', 'y', 'tag')} for row in rows]
    need(digest(material) == record['proof'], 'fragment proof no longer matches readings', 500)
    return record, rows


def fragments(db, rail, name, after, limit):
    run(db, rail, name)
    sql = 'SELECT fragment,row_count,proof FROM uploads WHERE rail=? AND run=? AND fragment>? ORDER BY fragment LIMIT ?'
    return [dict(row) for row in db.execute(sql, (rail, name, after, limit + 1))]


def audit_seal(db, rail, name):
    state = sealed(db, rail, name)
    rows = observed(db, rail, name)
    proof = header(rail, name, state['meter'], rows)
    query = 'SELECT count(*) AS fragments,coalesce(sum(row_count),0) AS recorded FROM uploads WHERE rail=? AND run=?'
    uploads = db.execute(query, (rail, name)).fetchone()
    return state | {'current_proof': proof, 'verified': proof == state['seal'] and uploads['recorded'] == len(rows),
                    'fragments': uploads['fragments'], 'recorded': uploads['recorded']}, rows
