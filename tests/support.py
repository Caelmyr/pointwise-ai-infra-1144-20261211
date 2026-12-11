import sqlite3
import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from railbeam.desk import SCHEMA, Store
from railbeam.route import execute
from railbeam.wire import Fault


RAIL = {'rail': 'fold'}
REGISTER = RAIL | {'bench': 'paper', 'input': [-2, 8], 'output': [-3, 12], 'pockets': 4}
CAPTURE = RAIL | {'run': 'late'}
PROFILE = RAIL | {'profile': 'ruler'}
SCALE = PROFILE | {'knots': [{'x': -2, 'y': -2}, {'x': 2, 'y': 3}, {'x': 8, 'y': 6}]}
JOB = RAIL | {'job': 'night'}


class Volatile:
    def __init__(self):
        self.db = sqlite3.connect(':memory:', isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript(SCHEMA)

    @contextmanager
    def session(self, writing=False):
        self.db.execute('BEGIN IMMEDIATE' if writing else 'BEGIN')
        try:
            yield self.db
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'rail.sqlite3'
        self.store = self.memory()

    def memory(self):
        store = Volatile()
        self.addCleanup(store.db.close)
        return store

    def disk(self):
        with sqlite3.connect(self.path) as target:
            self.store.db.backup(target)
        self.store = Store(self.path)

    def run_op(self, action, packet):
        return execute(self.store, action, packet)

    def reject(self, code, action, packet, text):
        with self.assertRaises(Fault) as raised:
            self.run_op(action, packet)
        self.assertEqual(raised.exception.code, code)
        self.assertIn(text, str(raised.exception))

    def register(self):
        return self.run_op('register', REGISTER)

    def begin(self, meter='measure-x'):
        self.register()
        return self.run_op('open-capture', CAPTURE | {'meter': meter})

    def ingest(self, rows, fragment='packet-a'):
        return self.run_op('capture', CAPTURE | {'fragment': fragment, 'rows': rows})

    def publish_scale(self):
        self.register()
        return self.run_op('set-scale', SCALE)

    def prepare(self, layout='native', job='night', points=None):
        return self.run_op('prepare', PROFILE | {'job': job, 'layout': layout,
                                                 'window': [0, 8], 'ticks': [0, 2, 6, 8] if points is None else points})

    def fit(self, card):
        return self.run_op('fit', RAIL | {'job': card['job'], 'proof': card['proof']})

    def pulse(self, name, value, job='night'):
        return self.run_op('emit', RAIL | {'job': job, 'pulse': name, 'x': value})

    def shadow(self, bands, change='screen', expect=0):
        return self.run_op('set-shade', RAIL | {'change': change, 'expect_revision': expect, 'bands': bands})
