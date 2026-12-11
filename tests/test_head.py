import sqlite3

from railbeam.desk import Store
from support import Fixture, JOB, RAIL


class TestHead(Fixture):
    def setUp(self):
        super().setUp()
        self.publish_scale()

    def test_actual_native_pulse_persists_through_reopen_and_replay(self):
        self.disk()
        card = self.prepare()
        self.fit(card)
        self.store = Store(self.path)
        first = self.pulse('a', 5)
        self.assertEqual(first['y'], '9/2')
        self.assertTrue(first['energized'])
        self.store = Store(self.path)
        repeat = self.pulse('a', '10/2')
        self.assertEqual(repeat, first | {'replayed': True})
        self.assertEqual(self.run_op('head-status', RAIL)['energized'], 1)

    def test_closed_shade_blocks_energy_at_both_exact_edges(self):
        self.shadow([[3, '9/2']])
        self.fit(self.prepare())
        for name, tick in [('left', 2), ('right', 5)]:
            receipt = self.pulse(name, tick)
            self.assertEqual(receipt['outcome'], 'blanked')
            self.assertFalse(receipt['energized'])
            self.assertEqual(receipt['shadow_revision'], 1)
        self.assertTrue(self.pulse('safe', 6)['energized'])
        self.assertEqual(self.run_op('head-status', RAIL)['energized'], 1)

    def test_indexed_hit_and_miss_in_same_loaded_window(self):
        self.fit(self.prepare('indexed'))
        extra = self.pulse('unsupported', 4)
        self.assertFalse(extra['energized'])
        self.assertEqual(extra['outcome'], 'uncertified')
        inside = self.pulse('known', 6)
        self.assertTrue(inside['energized'])
        self.assertEqual(inside['y'], '5')
        self.assertEqual(self.run_op('head-status', JOB)['attempts'], 2)

    def test_previous_receipt_survives_ejection_without_allowing_new_pulse(self):
        self.fit(self.prepare())
        first = self.pulse('before', 4)
        self.run_op('eject', JOB)
        self.assertEqual(self.pulse('before', 4), first | {'replayed': True})
        self.reject(409, 'emit', JOB | {'pulse': 'before', 'x': 5}, 'already binds')
        self.reject(409, 'emit', JOB | {'pulse': 'new', 'x': 4}, 'not fitted')
        self.assertEqual(self.run_op('head-status', RAIL)['energized'], 1)

    def test_preview_changes_no_meter_counters(self):
        self.fit(self.prepare())
        positions = self.run_op('check-marks', JOB)
        self.assertEqual(positions['can_energize'], 4)
        self.assertEqual(self.run_op('preview', JOB | {'x': 3})['y'], '7/2')
        empty = self.run_op('output-meter', JOB)
        self.assertIsNone(empty['last_emission'])
        self.assertEqual(empty['by_revision'], [])

    def test_failed_journal_write_rolls_back_pulse_state_and_allows_retry(self):
        self.fit(self.prepare())
        with self.store.session(True) as db:
            db.execute("CREATE TRIGGER failure BEFORE INSERT ON journal WHEN NEW.action='pulse' "
                       "BEGIN SELECT RAISE(ABORT,'connection broke'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'connection broke'):
            self.pulse('quiet', 2)
        self.assertEqual(self.run_op('head-status', RAIL)['attempts'], 0)
        with self.store.session(True) as db:
            db.execute('DROP TRIGGER failure')
        receipt = self.pulse('quiet', 2)
        self.assertFalse(receipt['replayed'])
        self.assertEqual(receipt['sequence'], 1)

    def test_native_card_requires_matching_mounted_material_before_new_shot(self):
        self.fit(self.prepare())
        with self.store.session(True) as db:
            db.execute("DELETE FROM mounted WHERE rail='fold'")
        self.reject(409, 'emit', JOB | {'pulse': 'test', 'x': 2}, 'disconnected')
        self.assertEqual(self.run_op('head-status', RAIL)['energized'], 0)

    def test_output_meter_records_attempt_count_by_receipt_guard(self):
        self.shadow([[3, 4]])
        self.fit(self.prepare())
        self.pulse('blocked', 2)
        self.pulse('seen', 7)
        self.pulse('seen', 7)
        data = self.run_op('output-meter', JOB)
        self.assertEqual(data['last_emission']['pulse'], 'seen')
        self.assertEqual(data['by_revision'], [{'revision': 1, 'attempts': 2,
                                               'outcomes': {'emitted': 1, 'blanked': 1, 'uncertified': 0,
                                                            'outside-output': 0}}])
