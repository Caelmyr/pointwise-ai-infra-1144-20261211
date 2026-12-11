import json
import subprocess
import sys
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from railbeam.daemon import Host
from railbeam.exercise import benchmark, faults
from support import Fixture, RAIL, REGISTER


class TestEntry(Fixture):
    def test_cli_material_available_to_real_http_process(self):
        self.disk()
        call = [sys.executable, '-m', 'railbeam', '--ledger', str(self.path), 'register',
                '--json', json.dumps(REGISTER)]
        result = subprocess.run(call, capture_output=True, text=True, check=True, timeout=4)
        self.assertTrue(json.loads(result.stdout)['created'])
        with Host(('127.0.0.1', 0), self.store) as service:
            thread = Thread(target=service.serve_forever, kwargs={'poll_interval': 0.01})
            thread.start()
            try:
                address = f'http://127.0.0.1:{service.server_port}'
                with urlopen(address + '/healthz', timeout=3) as answer:
                    self.assertEqual(json.load(answer), {'status': 'ready'})
                with urlopen(address + '/routes', timeout=3) as answer:
                    self.assertIn('emit', json.load(answer)['write'])
                request = Request(address + '/v1/rail', data=json.dumps(RAIL).encode())
                with urlopen(request, timeout=3) as answer:
                    self.assertEqual(json.load(answer)['bench'], 'paper')
                with self.assertRaises(HTTPError) as raised:
                    urlopen(Request(address + '/v1/rail', data=b']'), timeout=3)
                with raised.exception as answer:
                    self.assertEqual(answer.code, 400)
                    self.assertEqual(json.load(answer), {'error': 'malformed JSON'})
            finally:
                service.shutdown()
                thread.join(timeout=2)
                self.assertFalse(thread.is_alive())

    def test_benchmark_measures_real_fraction_evaluations(self):
        first = benchmark(20)
        second = benchmark(20)
        self.assertEqual(first['exact_sum'], second['exact_sum'])
        self.assertEqual(first['samples'], 20)
        self.assertGreater(first['p95_ms'], 0)
        self.assertGreater(first['peak_bytes'], 0)

    def test_fault_replay_confirms_no_physical_activity(self):
        replay = faults()
        self.assertEqual(replay['status']['energized'], 0)
        self.assertEqual([item['code'] for item in replay['checks']], [409, 409, 409, 400])
