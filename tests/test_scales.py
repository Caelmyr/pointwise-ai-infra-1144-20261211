from support import CAPTURE, Fixture, PROFILE, RAIL, SCALE


class TestScales(Fixture):
    def setUp(self):
        super().setUp()
        self.publish_scale()

    def test_manual_scale_exactly_interpolates_its_physical_segments(self):
        result = self.run_op('positions', PROFILE | {'ticks': [0, 1, 2, 5, 8]})
        self.assertEqual([row['y'] for row in result['positions']], ['1/2', '7/4', '3', '9/2', '6'])

    def test_profile_name_and_content_are_bound(self):
        original = self.run_op('scale', PROFILE)
        again = self.run_op('set-scale', SCALE)
        self.assertEqual(original['proof'], again['proof'])
        self.assertFalse(again['created'])
        changed = SCALE | {'knots': [{'x': -2, 'y': 0}, {'x': 8, 'y': 6}]}
        self.reject(409, 'set-scale', changed, 'already used')

    def test_missing_coverage_is_distinct_from_zero(self):
        other = RAIL | {'profile': 'local', 'knots': [{'x': 0, 'y': 0}, {'x': 3, 'y': 0}]}
        self.run_op('set-scale', other)
        result = self.run_op('positions', RAIL | {'profile': 'local', 'ticks': [-1, 0, 3, 4]})
        self.assertEqual([row['y'] for row in result['positions']], [None, '0', '0', None])

    def test_chord_only_uses_sealed_sights(self):
        self.begin()
        self.ingest([{'reading': '1', 'x': 0, 'y': 0, 'tag': 'sight'},
                     {'reading': '2', 'x': 2, 'y': 3, 'tag': 'sight'},
                     {'reading': '3', 'x': 4, 'y': 4, 'tag': 'sight'},
                     {'reading': '4', 'x': 8, 'tag': 'blank'}])
        self.reject(409, 'diagnose', CAPTURE, 'open')
        self.run_op('seal', CAPTURE)
        view = self.run_op('diagnose', CAPTURE)
        self.assertEqual(view['largest_error'], '1')
        self.assertEqual(view['mean_signed_error'], '1/3')
        self.assertEqual(view['observed'], 3)

    def test_profile_comparison_reports_unmatched_ticks_and_exact_difference(self):
        local = RAIL | {'profile': 'window', 'knots': [{'x': 0, 'y': 1}, {'x': 2, 'y': 2}]}
        self.run_op('set-scale', local)
        view = self.run_op('compare-profiles', RAIL | {'left': 'ruler', 'right': 'window', 'ticks': [-2, 0, 1, 2]})
        self.assertEqual([row['difference'] for row in view['results']], [None, '1/2', '-1/4', '-1'])

    def test_input_duplicate_or_decreasing_outputs_are_invalid(self):
        invalid = RAIL | {'profile': 'wrong', 'knots': [{'x': 2, 'y': 1}, {'x': 2, 'y': 3}]}
        self.reject(400, 'set-scale', invalid, 'knots must increase')
        invalid['knots'][1]['x'] = 3
        invalid['knots'][1]['y'] = 0
        self.reject(400, 'set-scale', invalid, 'must not decrease')
