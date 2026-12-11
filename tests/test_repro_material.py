import json
import os
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
REPRO_SCRIPT = ROOT / 'repro' / 'reproduce.py'
SUMMARY = ROOT / 'repro' / 'run' / 'artifacts' / 'summary.json'


class TestReproMaterial(unittest.TestCase):
    def test_checked_reproduction_runs_through_real_entries(self):
        proc = subprocess.run(
            [sys.executable, str(REPRO_SCRIPT)], cwd=ROOT,
            env={**os.environ, 'PYTHONPATH': str(ROOT / 'src')},
            capture_output=True, text=True, timeout=240)
        self.assertEqual(proc.returncode, 0,
                         msg='\n'.join([proc.stdout[-4000:], proc.stderr[-4000:]]))
        summary = json.loads(SUMMARY.read_text(encoding='utf-8'))
        self.assertEqual(summary['failed'], 0)
        self.assertEqual(summary['passed'], len(summary['checks']))
        self.assertGreaterEqual(summary['passed'], 40)
        self.assertEqual(summary['canonical_coefficients'], [8, 4, 1, 4])


if __name__ == '__main__':
    unittest.main()
