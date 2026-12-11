from support import Fixture, JOB, PROFILE, RAIL


MONITOR = RAIL | {'monitor': 'meter', 'reference_x': 0, 'reference_y': 1}


class TestCards(Fixture):
    def setUp(self):
        super().setUp()
        self.publish_scale()

    def test_indexed_capacity_counts_unique_exact_positions(self):
        card = self.prepare('indexed', points=[8, 2, 0, 6])
        self.assertEqual(card['positions']['ticks'], ['0', '2', '6', '8'])
        self.assertEqual((card['native_slots'], card['indexed_pockets']), (0, 4))
        self.reject(409, 'prepare', PROFILE | {'job': 'other', 'layout': 'indexed', 'window': [0, 8],
                                               'ticks': [0, 2, 4, 6, 8]}, 'exhausted')
        self.reject(400, 'prepare', PROFILE | {'job': 'other', 'layout': 'indexed', 'window': [0, 8],
                                               'ticks': [0, '4/2', 2, 8]}, 'repeated')

    def test_staged_work_replay_retains_shade_version_and_fingerprint(self):
        first = self.prepare()
        self.shadow([[1, 2]])
        again = self.prepare(points=[8, 6, 0, 2])
        self.assertEqual(again, first | {'created': False})
        self.assertEqual(again['shadow_at_prepare'], 0)
        self.reject(409, 'prepare', PROFILE | {'job': 'night', 'layout': 'native', 'window': [1, 8],
                                               'ticks': [2, 6, 8]}, 'different scope')

    def test_indexed_work_leaves_monitor_in_native_bay(self):
        monitor = self.run_op('mount-monitor', MONITOR)
        card = self.prepare('indexed')
        self.fit(card)
        self.assertEqual(self.run_op('monitor', RAIL | {'monitor': 'meter'}), {key: value for key, value in monitor.items() if key != 'created'})
        self.assertEqual(self.run_op('bay', RAIL)['used_pockets'], 4)
        self.assertEqual(self.run_op('bay', RAIL)['native']['kind'], 'monitor')

    def test_native_work_competes_for_real_slot_until_eject(self):
        card = self.prepare()
        self.fit(card)
        self.reject(409, 'mount-monitor', MONITOR, 'occupied')
        released = self.run_op('eject', JOB)
        self.assertTrue(released['ejected'])
        mounted = self.run_op('mount-monitor', MONITOR)
        self.assertTrue(mounted['created'])
        self.reject(409, 'fit', JOB | {'proof': card['proof']}, 'occupied')

    def test_fit_checks_proof_and_can_be_retried_without_spurious_events(self):
        card = self.prepare()
        self.reject(409, 'fit', JOB | {'proof': '0' * 64}, 'wrong work card proof')
        first = self.fit(card)
        self.assertEqual(self.fit(card), first | {'created': False})
        self.assertEqual(len(self.run_op('journal', RAIL | {'action': 'fit'})['events']), 1)

    def test_monitor_retries_and_release_are_scoped_to_owner(self):
        first = self.run_op('mount-monitor', MONITOR)
        self.assertEqual(self.run_op('mount-monitor', MONITOR), first | {'created': False})
        self.reject(404, 'release-monitor', RAIL | {'monitor': 'other'}, 'not mounted')
        self.assertTrue(self.run_op('release-monitor', RAIL | {'monitor': 'meter'})['released'])
        self.assertIsNone(self.run_op('bay', RAIL)['native'])
