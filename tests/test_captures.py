from support import CAPTURE, Fixture


def sight(name, x, y):
    return {'reading': name, 'tag': 'sight', 'x': x, 'y': y}


A = sight('ledge', 0, '3/2')
B = sight('peak', 8, 6)
BLANK = {'reading': 'blank-mark', 'tag': 'blank', 'x': 4}


class TestCaptures(Fixture):
    def setUp(self):
        super().setUp()
        self.begin()

    def test_reordered_equivalent_fragment_is_same_upload(self):
        first = self.ingest([A, B, BLANK])
        again = self.ingest([BLANK, B, A | {'y': '6/4'}])
        self.assertEqual(first, again | {'created': True})
        data = self.run_op('fragment', CAPTURE | {'fragment': 'packet-a'})
        self.assertEqual(data['counts'], {'sight': 2, 'blank': 1, 'measured_ticks': 2})
        self.assertEqual(data['proof'], first['proof'])

    def test_repartitioned_capture_gives_identical_seal(self):
        self.ingest([A, B, BLANK])
        first = self.run_op('seal', CAPTURE)
        self.store = self.memory()
        self.begin()
        self.ingest([B], 'first')
        self.ingest([BLANK, A], 'second')
        second = self.run_op('seal', CAPTURE)
        self.assertEqual(first['seal'], second['seal'])
        self.assertEqual(self.run_op('seal', CAPTURE), second | {'created': False})

    def test_duplicate_across_fragments_rejects_entire_second_upload(self):
        self.ingest([A])
        request = CAPTURE | {'fragment': 'later', 'rows': [B, A]}
        self.reject(409, 'capture', request, 'already ingested')
        self.assertEqual(self.run_op('readings', CAPTURE)['rows'][0]['reading'], 'ledge')
        self.assertEqual(self.run_op('readings', CAPTURE)['counts']['sight'], 1)
        self.reject(404, 'fragment', CAPTURE | {'fragment': 'later'}, 'unknown fragment')

    def test_closed_capture_allows_replay_only(self):
        self.ingest([A])
        sealed = self.run_op('seal', CAPTURE)
        self.assertFalse(self.ingest([A])['created'])
        self.reject(409, 'capture', CAPTURE | {'fragment': 'late', 'rows': [B]}, 'sealed')
        self.assertEqual(self.run_op('seal', CAPTURE)['seal'], sealed['seal'])

    def test_blanks_stay_absent_from_the_y_axis(self):
        bad = BLANK | {'y': 0}
        self.reject(400, 'capture', CAPTURE | {'fragment': 'packet-a', 'rows': [bad]}, 'blank')
        self.ingest([BLANK])
        self.assertIsNone(self.run_op('readings', CAPTURE)['rows'][0]['y'])
        self.reject(409, 'seal', CAPTURE, 'no sight')

    def test_fragment_and_sample_paging_are_independent(self):
        self.ingest([B], 'z')
        self.ingest([A, BLANK], 'a')
        preview = self.run_op('fragments', CAPTURE | {'limit': 1})
        self.assertEqual(preview['next_after'], 'a')
        self.assertEqual(preview['fragments'][0]['row_count'], 2)
        readings = self.run_op('readings', CAPTURE | {'offset': 1, 'limit': 1})
        self.assertEqual(readings['next_offset'], 2)
        self.assertEqual(readings['rows'][0]['reading'], 'ledge')

    def test_same_row_count_does_not_hide_a_modified_reading(self):
        self.ingest([A, B])
        with self.store.session(True) as db:
            db.execute("UPDATE readings SET y='1' WHERE reading='ledge'")
        self.reject(500, 'fragment', CAPTURE | {'fragment': 'packet-a'}, 'proof')

    def test_capture_audit_detects_changes_after_sealing(self):
        self.ingest([A, BLANK])
        self.ingest([B], 'other')
        sealed = self.run_op('seal', CAPTURE)
        intact = self.run_op('verify-run', CAPTURE)
        self.assertEqual(intact['fragments'], 2)
        self.assertEqual(intact['actual'], 3)
        self.assertEqual(intact['current_proof'], sealed['seal'])
        self.assertTrue(intact['verified'])
        with self.store.session(True) as db:
            db.execute("UPDATE readings SET y='-1' WHERE reading='peak'")
        self.assertFalse(self.run_op('verify-run', CAPTURE)['verified'])
