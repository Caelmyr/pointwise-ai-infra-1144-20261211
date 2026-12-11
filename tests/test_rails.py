from support import Fixture, RAIL, REGISTER


class TestRails(Fixture):
    def test_registration_binds_normalized_axes_and_creates_empty_shade(self):
        first = self.register()
        replay = self.run_op('register', REGISTER | {'input': ['-4/2', '16/2']})
        self.assertEqual(first, replay | {'created': True})
        self.assertEqual(first['input'], ['-2', '8'])
        shade = self.run_op('shade', RAIL)
        self.assertEqual((shade['revision'], shade['bands']), (0, []))

    def test_distinct_geometry_cannot_replace_existing_rail(self):
        self.register()
        self.reject(409, 'register', REGISTER | {'pockets': 5}, 'immutable')
        self.assertEqual(self.run_op('rail', RAIL)['pockets'], 4)
        self.reject(400, 'register', REGISTER | {'rail': 'new', 'input': [0, 0]}, 'increase')

    def test_exact_grid_uses_both_ends(self):
        self.register()
        grid = self.run_op('grid', RAIL | {'first': -1, 'last': 0, 'divisions': 3})
        self.assertEqual(grid['ticks'], ['-1', '-2/3', '-1/3', '0'])
        self.reject(400, 'grid', RAIL | {'first': 2, 'last': 1, 'divisions': 2}, 'increase')

    def test_axis_coordinates_convert_back_to_the_same_physical_value(self):
        self.register()
        request = RAIL | {'axis': 'output', 'positions': [-3, '9/2', 12]}
        view = self.run_op('normalize', request)
        fractions = [row['fraction'] for row in view['positions']]
        self.assertEqual(fractions, ['0', '1/2', '1'])
        position = self.run_op('denormalize', RAIL | {'axis': 'output', 'fraction': '1/2'})
        self.assertEqual(position['position'], '9/2')

    def test_bench_directory_respects_scope_and_cursor(self):
        self.register()
        self.run_op('register', REGISTER | {'rail': 'sheet'})
        self.run_op('register', REGISTER | {'rail': 'foil', 'bench': 'press'})
        first = self.run_op('rails', {'bench': 'paper', 'limit': 1})
        self.assertEqual(first['next_after'], 'fold')
        more = self.run_op('rails', {'bench': 'paper', 'after': first['next_after']})
        self.assertEqual([row['rail'] for row in more['rails']], ['sheet'])
        self.assertIsNone(more['next_after'])

    def test_bench_status_reads_physical_native_inventory(self):
        self.publish_scale()
        self.run_op('mount-monitor', RAIL | {'monitor': 'before', 'reference_x': 2, 'reference_y': 3})
        summary = self.run_op('bench-status', {'bench': 'paper'})
        self.assertEqual((summary['native_total'], summary['native_free'], summary['indexed_pockets']), (1, 0, 4))
        layout = self.run_op('bench-rails', {'bench': 'paper'})
        self.assertEqual(layout['rails'][0]['native'], {'kind': 'monitor', 'owner': 'before'})
