import json
import os
import subprocess
import sys
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen

from railbeam.daemon import Host
from railbeam.desk import Store
from railbeam.calibration.models import fit_ruler
from support import Fixture


PAPER = {'rail': 'paper', 'bench': 'sheet-bench', 'input': [0, 8], 'output': [0, 8], 'pockets': 4}
RUN = {'rail': 'paper', 'run': 'seal-1'}
# The four prompt observations, in the order given in the task.
OBS = [
    ('r1', 0, '1'),
    ('r2', 2, '10/3'),
    ('r3', 6, '26/5'),
    ('r4', 8, '17/3'),
]
CANONICAL = [8, 4, 1, 4]
EXACT_AT = {0: '1', 2: '10/3', 3: '4', 4: '9/2', 6: '26/5', 8: '17/3'}


def row(reading, x, y=None, tag='sight'):
    item = {'reading': reading, 'tag': tag, 'x': x}
    if y is not None:
        item['y'] = y
    return item


class CalibrationFixture(Fixture):
    def register_paper(self):
        return self.run_op('register', PAPER)

    def seed_sample(self, fragments, meter='camera-new', run='seal-1'):
        self.run_op('register', PAPER)
        self.run_op('open-capture', {'rail': 'paper', 'run': run, 'meter': meter})
        for fragment, rows in fragments:
            self.run_op('capture', {'rail': 'paper', 'run': run, 'fragment': fragment, 'rows': rows})
        return self.run_op('seal', {'rail': 'paper', 'run': run})

    def calibrate(self, profile='proj-paper', ticks=(0, 2, 3, 4, 6, 8), run='seal-1'):
        packet = {'rail': 'paper', 'run': run, 'ticks': list(ticks)}
        if profile is not None:
            packet['profile'] = profile
        return self.run_op('calibrate', packet)

    def fit_paper(self, card):
        return self.run_op('fit', {'rail': 'paper', 'job': card['job'], 'proof': card['proof']})

    def prepare_native(self, job='strip-native', profile='proj-paper', ticks=(0, 2, 6, 8)):
        card = self.run_op('prepare', {'rail': 'paper', 'job': job, 'profile': profile,
                                       'layout': 'native', 'window': [0, 8], 'ticks': list(ticks)})
        self.fit_paper(card)
        return card

    def prepare_indexed(self, job='strip-points', profile='proj-points', ticks=(0, 2, 6, 8)):
        card = self.run_op('prepare', {'rail': 'paper', 'job': job, 'profile': profile,
                                       'layout': 'indexed', 'window': [0, 8], 'ticks': list(ticks)})
        self.fit_paper(card)
        return card

    def pulse(self, name, x, job='strip-native'):
        return self.run_op('emit', {'rail': 'paper', 'job': job, 'pulse': name, 'x': x})

    def shade_paper(self, bands, change='screen', expect=0):
        return self.run_op('set-shade', {'rail': 'paper', 'change': change,
                                         'expect_revision': expect, 'bands': bands})


class TestBatchCalibrationMath(CalibrationFixture):
    def test_four_prompt_points_recover_canonical_integer_ruler_and_exact_outputs(self):
        from fractions import Fraction
        points = [(Fraction(x), Fraction(y)) for _, x, y in OBS]
        fit = fit_ruler(points)
        self.assertEqual(fit.status, 'ready')
        self.assertEqual(list(fit.coefficients), CANONICAL)
        self.assertTrue(fit.ruler.reversible())
        self.assertEqual(fit.rank, 3)
        for x, expected in EXACT_AT.items():
            self.assertEqual(str(fit.ruler.value(Fraction(x))), expected)
        # Order of evidence cannot change the recovered ruler.
        reversed_fit = fit_ruler(list(reversed(points)))
        self.assertEqual(list(reversed_fit.coefficients), CANONICAL)

    def test_cli_calibrate_and_http_routes_expose_the_operation(self):
        self.seed_sample([
            ('frag-13', [row('r1', 0, '1'), row('r3', 6, '26/5')]),
            ('frag-24', [row('r2', 2, '10/3'), row('r4', 8, '17/3')]),
        ])
        self.disk()
        call = [sys.executable, '-m', 'railbeam', '--ledger', str(self.path), 'calibrate', '--json',
                json.dumps({'rail': 'paper', 'run': 'seal-1', 'profile': 'proj-paper',
                            'ticks': [0, 3, 4, 6, 8]})]
        result = subprocess.run(call, capture_output=True, text=True, check=True, timeout=8,
                                env={**os.environ,
                                     'PYTHONPATH': str(Path(__file__).resolve().parent.parent / 'src')})
        data = json.loads(result.stdout)
        self.assertEqual(data['status'], 'ready')
        self.assertEqual(data['coefficients'], CANONICAL)
        self.assertEqual([p['y'] for p in data['positions']],
                         ['1', '4', '9/2', '26/5', '17/3'])
        self.assertTrue(data['profile_created'])
        with Host(('127.0.0.1', 0), self.store) as service:
            thread = Thread(target=service.serve_forever, kwargs={'poll_interval': 0.01})
            thread.start()
            try:
                base = f'http://127.0.0.1:{service.server_port}'
                with urlopen(base + '/routes', timeout=3) as answer:
                    routes = json.load(answer)
                self.assertIn('calibrate', routes['write'])
                self.assertIn('batch-calibrate', routes['write'])
                self.assertIn('calibration', routes['read'])
                request = Request(base + '/v1/calibration',
                                  data=json.dumps({'rail': 'paper', 'run': 'seal-1', 'ticks': [4]}).encode(),
                                  headers={'Content-Type': 'application/json'})
                with urlopen(request, timeout=3) as answer:
                    query = json.load(answer)
                self.assertEqual(query['coefficients'], CANONICAL)
                self.assertEqual(query['positions'], [{'x': '4', 'y': '9/2'}])
            finally:
                service.shutdown()
                thread.join(timeout=2)


class TestCalibrationEvidenceInvariance(CalibrationFixture):
    def test_fragment_boundaries_order_and_retry_do_not_change_ruler(self):
        seal_a = self.seed_sample([
            ('frag-13', [row('r1', 0, '1'), row('r3', 6, '26/5')]),
            ('frag-24', [row('r2', 2, '10/3'), row('r4', 8, '17/3')]),
        ])
        first = self.run_op('capture', {
            'rail': 'paper', 'run': 'seal-1', 'fragment': 'frag-13',
            'rows': [row('r3', '6', '52/10'), row('r1', '0/1', '1/1')]})
        self.assertFalse(first['created'])
        self.assertEqual(first['proof'],
                         self.run_op('fragment', RUN | {'fragment': 'frag-13'})['proof'])
        calibrated_a = self.calibrate(profile='proj-a')
        self.assertEqual(calibrated_a['coefficients'], CANONICAL)

        # Independent ledger: different partition, shuffled rows, singleton-ish shards.
        self.store = self.memory()
        seal_b = self.seed_sample([
            ('shard-low', [row('r2', 2, '10/3'), row('r1', 0, 1)]),
            ('shard-high', [row('r4', 8, '17/3'), row('r3', 6, '26/5')]),
        ], run='seal-1')
        self.assertEqual(seal_b['seal'], seal_a['seal'])
        calibrated_b = self.calibrate(profile='proj-b')
        self.assertEqual(calibrated_b['coefficients'], CANONICAL)
        self.assertEqual(calibrated_b['proof'], calibrated_a['proof'])
        self.assertEqual(calibrated_b['ruler'], calibrated_a['ruler'])
        # Re-querying the recorded calibration is stable in the reopened store.
        queried = self.run_op('calibration', RUN | {'ticks': [4]})
        self.assertEqual(queried['proof'], calibrated_b['proof'])
        self.assertEqual(queried['positions'], [{'x': '4', 'y': '9/2'}])

    def test_blank_rows_are_evidence_absent_but_counted(self):
        self.seed_sample([
            ('mixed', [row('r1', 0, 1), row('r2', 2, '10/3'),
                       row('blank-5', 5, tag='blank'), row('r3', 6, '26/5'),
                       row('r4', 8, '17/3')]),
        ])
        result = self.calibrate(profile='proj-blank')
        self.assertEqual((result['status'], result['sight_count'], result['blank_count']),
                         ('ready', 4, 1))
        self.assertEqual(result['coefficients'], CANONICAL)


class TestCalibrationFailures(CalibrationFixture):
    def test_insufficient_evidence_returns_status_and_refuses_profile(self):
        self.seed_sample([('two', [row('r1', 0, 1), row('r2', 2, '10/3')])], run='short')
        result = self.calibrate(profile='cannot-install', run='short', ticks=[1])
        self.assertEqual(result['status'], 'insufficient')
        self.assertFalse(result['ready'])
        self.assertIsNone(result['ruler'])
        self.assertEqual(result['positions'], [{'x': '1', 'y': None}])
        self.assertFalse(result['profile_created'])
        self.assertTrue(result['publish_refused'])
        self.reject(404, 'scale', {'rail': 'paper', 'profile': 'cannot-install'}, 'unknown manual scale')

    def test_contradictory_evidence_is_conflict(self):
        self.run_op('register', {'rail': 'wide', 'bench': 'b', 'input': [0, 8], 'output': [0, 100], 'pockets': 4})
        self.run_op('open-capture', {'rail': 'wide', 'run': 'mess', 'meter': 'm'})
        self.run_op('capture', {'rail': 'wide', 'run': 'mess', 'fragment': 'f', 'rows': [
            row('a', 0, 0), row('b', 1, 1), row('c', 2, 4), row('d', 3, 9)]})
        self.run_op('seal', {'rail': 'wide', 'run': 'mess'})
        result = self.run_op('calibrate', {'rail': 'wide', 'run': 'mess', 'profile': 'bad'})
        self.assertEqual(result['status'], 'conflict')
        self.assertEqual(result['rank'], 4)
        self.assertIsNone(result['coefficients'])
        self.reject(404, 'scale', {'rail': 'wide', 'profile': 'bad'}, 'unknown manual scale')

    def test_ruler_undefined_at_an_evidence_position_is_rejected(self):
        self.seed_sample([('root', [row('a', 0, 1), row('b', 8, 1), row('c', 2, '5/3')])], run='root')
        result = self.calibrate(profile=None, run='root')
        self.assertEqual(result['status'], 'undefined')
        self.assertIn('undefined', result['reason'])


class TestNativeProjectiveDelivery(CalibrationFixture):
    def test_full_prompt_sequence_restart_replay_and_live_band(self):
        self.seed_sample([
            ('frag-13', [row('r1', 0, '1'), row('r3', 6, '26/5')]),
            ('frag-24', [row('r2', 2, '10/3'), row('r4', 8, '17/3')]),
        ])
        self.calibrate(profile='proj-paper')
        # The single native slot is usable by the independent monitor before
        # the native job is fitted; it must be released for the job.
        monitor = self.run_op('mount-monitor',
                              {'rail': 'paper', 'monitor': 'cam-ref', 'reference_x': 0, 'reference_y': 1})
        self.assertEqual(self.run_op('monitor', {'rail': 'paper', 'monitor': 'cam-ref'})['reference_y'], '1')
        self.assertTrue(monitor['created'])
        self.run_op('release-monitor', {'rail': 'paper', 'monitor': 'cam-ref'})

        card = self.prepare_native()
        self.assertEqual(card['material'], {'format': 'projective', 'coefficients': CANONICAL})
        self.assertEqual(card['gate_policy'], 'live')
        self.assertEqual(card['shadow_at_prepare'], 0)
        marks = self.run_op('check-marks', {'rail': 'paper', 'job': 'strip-native'})
        self.assertEqual([m['y'] for m in marks['marks']], ['1', '10/3', '26/5', '17/3'])
        self.assertEqual(marks['can_energize'], 4)

        first = self.pulse('shot-x6-first', 6)
        self.assertEqual((first['sequence'], first['y'], first['outcome'], first['shadow_revision']),
                         (1, '26/5', 'emitted', 0))
        self.assertIsNone(first['band'])
        self.assertEqual(self.run_op('head-status', {'rail': 'paper'})['energized'], 1)

        self.shade_paper([[4, '21/4']], change='band-after-first', expect=0)

        # Persist to disk and reopen the receiver exactly like a process restart.
        self.disk()
        self.store = Store(self.path)

        replay = self.pulse('shot-x6-first', 6)
        self.assertEqual(replay, first | {'replayed': True})
        self.assertEqual(self.run_op('head-status', {'rail': 'paper'})['attempts'], 1)

        blocked = self.pulse('shot-x6-blocked', 6)
        self.assertEqual((blocked['outcome'], blocked['energized'], blocked['shadow_revision'], blocked['band']),
                         ('blanked', False, 1, ['4', '21/4']))
        safe = self.pulse('shot-x8-safe', 8)
        self.assertEqual((safe['outcome'], safe['y'], safe['shadow_revision'], safe['band']),
                         ('emitted', '17/3', 1, None))

        edge = self.run_op('preview', {'rail': 'paper', 'job': 'strip-native', 'x': 3})
        middle = self.run_op('preview', {'rail': 'paper', 'job': 'strip-native', 'x': 4})
        self.assertEqual((edge['y'], edge['outcome'], edge['band']), ('4', 'blanked', ['4', '21/4']))
        self.assertEqual((middle['y'], middle['outcome'], middle['band']),
                         ('9/2', 'blanked', ['4', '21/4']))

        status = self.run_op('head-status', {'rail': 'paper', 'job': 'strip-native'})
        self.assertEqual(status['attempts'], 3)
        self.assertEqual(status['energized'], 2)
        self.assertEqual(status['outcomes']['blanked'], 1)
        meter = self.run_op('output-meter', {'rail': 'paper', 'job': 'strip-native'})
        self.assertEqual([row['revision'] for row in meter['by_revision']], [0, 1])
        self.assertEqual(meter['by_revision'][0]['outcomes'],
                         {'emitted': 1, 'blanked': 0, 'uncertified': 0, 'outside-output': 0})
        self.assertEqual(meter['by_revision'][1]['outcomes'],
                         {'emitted': 1, 'blanked': 1, 'uncertified': 0, 'outside-output': 0})
        audit_blocked = self.run_op('audit-pulse', {'rail': 'paper', 'pulse': 'shot-x6-blocked'})
        self.assertTrue(audit_blocked['linked'])
        self.assertTrue(audit_blocked['is_in_recorded_band'])
        self.assertEqual(audit_blocked['band'], ['4', '21/4'])
        # The replayed original receipt still audits against the empty revision 0 page.
        audit_first = self.run_op('audit-pulse', {'rail': 'paper', 'pulse': 'shot-x6-first'})
        self.assertFalse(audit_first['is_in_recorded_band'])
        self.assertEqual(audit_first['shadow_revision'], 0)


class TestIndexedProjectiveDelivery(CalibrationFixture):
    def test_point_table_serves_four_marks_and_monitor_keeps_native_slot(self):
        self.seed_sample([('all', [row(reading, x, y) for reading, x, y in OBS])])
        self.calibrate(profile='proj-points')
        self.run_op('mount-monitor',
                    {'rail': 'paper', 'monitor': 'monitor-idx', 'reference_x': 0, 'reference_y': 1})
        card = self.prepare_indexed()
        self.assertEqual((card['native_slots'], card['indexed_pockets']), (0, 4))
        self.assertEqual(card['material'], {'format': 'points'})
        bay = self.run_op('bay', {'rail': 'paper'})
        self.assertEqual(bay['native'], {'kind': 'monitor', 'owner': 'monitor-idx',
                                         'content': {'reference_x': '0', 'reference_y': '1'}})
        self.assertEqual(bay['used_pockets'], 4)
        for name, x, expected in [('m0', 0, '1'), ('m2', 2, '10/3'), ('m6', 6, '26/5'), ('m8', 8, '17/3')]:
            receipt = self.pulse(name, x, job='strip-points')
            self.assertEqual((receipt['y'], receipt['outcome']), (expected, 'emitted'))
        self.shade_paper([[4, '21/4']], change='b1', expect=0)
        blocked = self.pulse('after-x6', 6, job='strip-points')
        self.assertEqual((blocked['outcome'], blocked['band']), ('blanked', ['4', '21/4']))
        # x=4 is a real intermediate coordinate but not a listed mark: the
        # finite table must not invent an output for the receiver to guess.
        missing = self.pulse('after-x4', 4, job='strip-points')
        self.assertEqual((missing['outcome'], missing['y'], missing['band']),
                         ('uncertified', None, None))
        safe = self.pulse('after-x2', 2, job='strip-points')
        self.assertEqual(safe['outcome'], 'emitted')
        monitor = self.run_op('monitor', {'rail': 'paper', 'monitor': 'monitor-idx'})
        self.assertEqual(monitor['reference_y'], '1')
        status = self.run_op('head-status', {'rail': 'paper', 'job': 'strip-points'})
        self.assertEqual((status['attempts'], status['energized']), (7, 5))


class TestManualCardGatePreserved(CalibrationFixture):
    def test_manual_card_keeps_prepare_time_shade_page_for_new_shots(self):
        self.run_op('register', PAPER)
        self.run_op('set-scale', {'rail': 'paper', 'profile': 'paper-manual',
                                  'knots': [{'x': 0, 'y': 1}, {'x': 8, 'y': 5}]})
        card = self.run_op('prepare', {'rail': 'paper', 'job': 'manual-job',
                                       'profile': 'paper-manual', 'layout': 'native',
                                       'window': [0, 8], 'ticks': [0, 2, 6, 8]})
        self.fit_paper(card)
        first = self.pulse('before-shade', 6, job='manual-job')
        self.assertEqual(first['y'], '4')
        self.assertEqual(first['outcome'], 'emitted')
        self.shade_paper([[4, '21/4']], change='late', expect=0)
        # The installed manual card replays the shade page captured at prepare.
        again = self.pulse('after-shade-pinned', 6, job='manual-job')
        self.assertEqual(again['shadow_revision'], 0)
        self.assertEqual(again['outcome'], 'emitted')
        self.assertIsNone(again['band'])
        self.assertEqual(self.run_op('head-status', {'rail': 'paper', 'job': 'manual-job'})['energized'], 2)
