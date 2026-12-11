from support import Fixture, RAIL


class TestShutters(Fixture):
    def setUp(self):
        super().setUp()
        self.register()

    def test_closed_endpoints_including_single_blocked_point(self):
        view = self.shadow([['1/2', '3/2'], [2, 2]])
        self.assertEqual(view['bands'], [['1/2', '3/2'], ['2', '2']])
        outcomes = [self.run_op('passable', RAIL | {'output': x})['shadowed']
                    for x in ('1/2', '3/2', '7/4', 2, '9/4')]
        self.assertEqual(outcomes, [True, True, False, True, False])

    def test_overlap_normalization_is_independent_of_endpoint_format(self):
        value = self.shadow([[0, 2], [2, 3], [1, 3]])
        self.assertEqual(value['bands'], [['0', '3']])
        choice = self.shadow([['0/8', '12/4']])
        self.assertEqual(choice, value | {'created': False})

    def test_change_key_binds_parent_and_canonical_replacement(self):
        self.shadow([[1, 2]])
        request = RAIL | {'change': 'screen', 'expect_revision': 1, 'bands': [[1, 2]]}
        self.reject(409, 'set-shade', request, 'different shutter request')
        self.reject(409, 'set-shade', request | {'change': 'second', 'expect_revision': 0}, 'advanced')
        self.assertEqual(self.run_op('shade', RAIL)['revision'], 1)

    def test_history_cursor_and_revision_content_stay_readable(self):
        self.shadow([[0, 1]])
        self.shadow([[3, 4]], 'second', 1)
        historical = self.run_op('shade', RAIL | {'revision': 1})
        self.assertEqual(historical['bands'], [['0', '1']])
        page = self.run_op('shade-history', RAIL | {'after': 0, 'limit': 1})
        self.assertEqual(page['next_after'], 1)
        self.assertEqual(page['history'], [historical])
        compared = self.run_op('compare-shade', RAIL | {'before': 1, 'after': 2})
        self.assertEqual((compared['added'], compared['removed']), ([['3', '4']], [['0', '1']]))

    def test_clearance_reports_zero_width_contact_and_blocked_measure(self):
        self.shadow([[2, 4], [6, 7]])
        touching = self.run_op('clearance', RAIL | {'first': 1, 'last': 2})
        self.assertFalse(touching['clear'])
        self.assertEqual(touching['blocked_width'], '0')
        partial = self.run_op('clearance', RAIL | {'first': 3, 'last': '13/2'})
        self.assertEqual(partial['blocked_width'], '3/2')
        self.assertEqual(partial['overlaps'], [['3', '4'], ['6', '13/2']])

    def test_outside_axis_update_does_not_advance_revision(self):
        request = RAIL | {'change': 'bad', 'expect_revision': 0, 'bands': [[0, 13]]}
        self.reject(400, 'set-shade', request, 'outside the rail')
        self.assertEqual(self.run_op('shade', RAIL)['revision'], 0)

    def test_history_check_is_paged_against_current_controller_state(self):
        self.shadow([[2, 4]])
        self.shadow([], 'remove', 1)
        first = self.run_op('verify-shade', RAIL | {'limit': 2})
        self.assertEqual((first['seen'], first['next_after']), ([0, 1], 1))
        self.assertTrue(first['contiguous'])
        last = self.run_op('verify-shade', RAIL | {'after': 1})
        self.assertEqual(last['seen'], [2])
        self.assertIsNone(last['next_after'])
        self.reject(400, 'verify-shade', RAIL | {'after': 3}, 'exceeds')
