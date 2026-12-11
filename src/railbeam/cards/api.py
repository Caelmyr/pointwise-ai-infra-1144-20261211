"""Staged card identity, the installed card, and the physical native slot."""

import json

from ..rails.api import signpost
from ..wire import canonical, digest, need


def cached(db, rail, job):
    return db.execute('SELECT identity,envelope,proof FROM packets WHERE rail=? AND job=?', (rail, job)).fetchone()


def decode(row, rail, job):
    card = json.loads(row['envelope'])
    need(card['rail'] == rail and card['job'] == job, 'staged card has wrong identity', 500)
    need(digest(card) == row['proof'], 'staged card proof failed', 500)
    return card | {'proof': row['proof']}


def load(db, rail, job):
    row = cached(db, rail, job)
    need(row is not None, 'unknown work card', 404)
    return decode(row, rail, job)


def stage(db, card, identity):
    rail, job = card['rail'], card['job']
    initial = cached(db, rail, job)
    if initial is not None:
        need(initial['identity'] == identity, 'work card name already has a different scope', 409)
        return decode(initial, rail, job) | {'created': False}
    proof = digest(card)
    db.execute('INSERT INTO packets VALUES (?,?,?,?,?)', (rail, job, identity, canonical(card), proof))
    signpost(db, rail, 'stage', job, {'proof': proof, 'layout': card['layout']})
    return card | {'proof': proof, 'created': True}


def mounted(db, rail):
    row = db.execute('SELECT owner,kind,content FROM mounted WHERE rail=?', (rail,)).fetchone()
    return {'owner': row['owner'], 'kind': row['kind'], 'content': json.loads(row['content'])} if row is not None else None


def fitted(db, rail):
    row = db.execute('SELECT job FROM fitted WHERE rail=?', (rail,)).fetchone()
    return None if row is None else load(db, rail, row['job'])


def fit(db, card):
    rail, job, proof = (card[field] for field in ('rail', 'job', 'proof'))
    existing = fitted(db, rail)
    if existing is not None:
        need(existing['proof'] == proof, 'another calibration is fitted', 409)
        return False
    if card['layout'] == 'native':
        need(mounted(db, rail) is None, 'native slot is occupied', 409)
        db.execute('INSERT INTO mounted VALUES (?,?,?,?)', (rail, job, 'calibration', canonical({'proof': proof})))
    db.execute('INSERT INTO fitted VALUES (?,?)', (rail, job))
    signpost(db, rail, 'fit', job, {'proof': proof, 'layout': card['layout']})
    return True


def eject(db, rail, job):
    current = fitted(db, rail)
    need(current is not None and current['job'] == job, 'card is not currently fitted', 409)
    if current['layout'] == 'native':
        db.execute("DELETE FROM mounted WHERE rail=? AND owner=? AND kind='calibration'", (rail, job))
    db.execute('DELETE FROM fitted WHERE rail=?', (rail,))
    signpost(db, rail, 'eject', job, {'proof': current['proof']})


def mount_monitor(db, rail, monitor, content):
    inside = mounted(db, rail)
    if inside is not None:
        need(inside == {'owner': monitor, 'kind': 'monitor', 'content': content}, 'native slot is occupied', 409)
        return False
    db.execute('INSERT INTO mounted VALUES (?,?,?,?)', (rail, monitor, 'monitor', canonical(content)))
    signpost(db, rail, 'mount', monitor, content)
    return True
