"""SQLite dispatcher storage. Independent head clients share the writer transaction."""

import sqlite3
from contextlib import contextmanager


SCHEMA = '''
CREATE TABLE IF NOT EXISTS rails (
    rail TEXT PRIMARY KEY, bench TEXT NOT NULL, spec TEXT NOT NULL, proof TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shadow (
    rail TEXT NOT NULL REFERENCES rails(rail), revision INTEGER NOT NULL,
    change_id TEXT NOT NULL, intervals TEXT NOT NULL, fingerprint TEXT NOT NULL,
    PRIMARY KEY(rail,revision), UNIQUE(rail,change_id)
);
CREATE TABLE IF NOT EXISTS capture (
    rail TEXT NOT NULL REFERENCES rails(rail), run TEXT NOT NULL, meter TEXT NOT NULL,
    seal TEXT, PRIMARY KEY(rail,run)
);
CREATE TABLE IF NOT EXISTS uploads (
    rail TEXT NOT NULL, run TEXT NOT NULL, fragment TEXT NOT NULL, proof TEXT NOT NULL,
    row_count INTEGER NOT NULL, PRIMARY KEY(rail,run,fragment),
    FOREIGN KEY(rail,run) REFERENCES capture(rail,run)
);
CREATE TABLE IF NOT EXISTS readings (
    rail TEXT NOT NULL, run TEXT NOT NULL, reading TEXT NOT NULL, fragment TEXT NOT NULL,
    x TEXT NOT NULL, y TEXT, tag TEXT NOT NULL,
    PRIMARY KEY(rail,run,reading), FOREIGN KEY(rail,run,fragment) REFERENCES uploads(rail,run,fragment)
);
CREATE TABLE IF NOT EXISTS scale (
    rail TEXT NOT NULL REFERENCES rails(rail), profile TEXT NOT NULL,
    content TEXT NOT NULL, proof TEXT NOT NULL, PRIMARY KEY(rail,profile)
);
CREATE TABLE IF NOT EXISTS calibrations (
    rail TEXT NOT NULL REFERENCES rails(rail), run TEXT NOT NULL,
    seal TEXT NOT NULL, status TEXT NOT NULL, reason TEXT,
    evidence TEXT NOT NULL, coefficients TEXT, proof TEXT NOT NULL,
    PRIMARY KEY(rail,run)
);
CREATE TABLE IF NOT EXISTS packets (
    rail TEXT NOT NULL REFERENCES rails(rail), job TEXT NOT NULL, identity TEXT NOT NULL,
    envelope TEXT NOT NULL, proof TEXT NOT NULL, PRIMARY KEY(rail,job)
);
CREATE TABLE IF NOT EXISTS fitted (
    rail TEXT PRIMARY KEY REFERENCES rails(rail), job TEXT NOT NULL,
    FOREIGN KEY(rail,job) REFERENCES packets(rail,job)
);
CREATE TABLE IF NOT EXISTS mounted (
    rail TEXT PRIMARY KEY REFERENCES rails(rail), owner TEXT NOT NULL, kind TEXT NOT NULL,
    content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pulses (
    id INTEGER PRIMARY KEY AUTOINCREMENT, rail TEXT NOT NULL, pulse TEXT NOT NULL,
    job TEXT NOT NULL, x TEXT NOT NULL, y TEXT, shadow_revision INTEGER NOT NULL,
    outcome TEXT NOT NULL, band TEXT, UNIQUE(rail,pulse),
    FOREIGN KEY(rail,job) REFERENCES packets(rail,job),
    FOREIGN KEY(rail,shadow_revision) REFERENCES shadow(rail,revision)
);
CREATE TABLE IF NOT EXISTS journal (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, rail TEXT NOT NULL REFERENCES rails(rail),
    action TEXT NOT NULL, ref TEXT NOT NULL, details TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS rail_journal ON journal(rail,seq);
CREATE INDEX IF NOT EXISTS rail_pulses ON pulses(rail,id);
'''


class Store:
    def __init__(self, location):
        self.location = location
        with self.connection() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('BEGIN IMMEDIATE;\n' + SCHEMA + '\nCOMMIT;')
            columns = {row['name'] for row in db.execute('PRAGMA table_info(pulses)')}
            if 'band' not in columns:
                # Ledgers created by the initial product lack the blocking-band column.
                db.execute('ALTER TABLE pulses ADD COLUMN band TEXT')

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.location, timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute('PRAGMA foreign_keys=ON')
            yield db
        finally:
            db.close()

    @contextmanager
    def session(self, writing=False):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE' if writing else 'BEGIN')
            try:
                yield db
            except BaseException:
                db.rollback()
                raise
            else:
                db.commit()
