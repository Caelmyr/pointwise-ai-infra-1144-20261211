"""A local demonstration, exact evaluator benchmark and brief fault replay."""

import random
import statistics
import time
import tracemalloc
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from .desk import Store
from .route import execute
from .scales.models import Scale
from .wire import Fault, need


BASE = {'rail': 'pocket-a'}


def setup(store):
    execute(store, 'register', BASE | {'bench': 'inspection', 'input': [0, 8], 'output': [0, 8], 'pockets': 4})
    execute(store, 'set-scale', BASE | {'profile': 'paper', 'knots': [{'x': 0, 'y': 1}, {'x': 8, 'y': 5}]})
    plan = execute(store, 'prepare', BASE | {'job': 'arc', 'profile': 'paper', 'layout': 'native', 'window': [0, 8],
                                             'ticks': [0, 2, 6, 8]})
    execute(store, 'fit', BASE | {'job': plan['job'], 'proof': plan['proof']})
    return plan


def demo():
    with TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / 'rail.sqlite3')
        plan = setup(store)
        output = execute(store, 'emit', BASE | {'job': plan['job'], 'pulse': 'check-1', 'x': 3})
        return {'fitted': plan['job'], 'receipt': output, 'job': execute(store, 'audit-job', BASE | {'job': plan['job']})}


def faults():
    with TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / 'rail.sqlite3')
        plan = setup(store)
        scenarios = [('fit', BASE | {'job': 'arc', 'proof': '0' * 64}, 409),
                     ('set-shade', BASE | {'change': 'invalid', 'expect_revision': 9, 'bands': [[1, 2]]}, 409),
                     ('mount-monitor', BASE | {'monitor': 'cold', 'reference_x': 2, 'reference_y': 2}, 409),
                     ('emit', BASE | {'job': plan['job'], 'pulse': 'outside', 'x': 9}, 400)]
        checks = []
        for action, packet, expected in scenarios:
            try:
                execute(store, action, packet)
            except Fault as problem:
                need(problem.code == expected, f'unexpected response in {action}')
                checks.append({'action': action, 'code': problem.code, 'detail': str(problem)})
            else:
                raise RuntimeError(f'{action} accepted malformed state')
        status = execute(store, 'head-status', BASE)
        need(status['attempts'] == 0, 'fault replay energized the terminal')
        return {'status': status, 'checks': checks}


def benchmark(steps):
    need(10 <= steps <= 50_000, 'steps must be 10..50000')
    rng = random.Random(3341)
    table = Scale(tuple((Fraction(x), Fraction(x * 6, 5)) for x in range(32)))
    ticks = [Fraction(rng.randrange(124), 4) for _ in range(steps)]
    samples = []
    checksum = Fraction()
    tracemalloc.start()
    start = time.perf_counter()
    for tick in ticks:
        before = time.perf_counter_ns()
        checksum += table.value(tick)
        samples.append((time.perf_counter_ns() - before) / 1_000_000)
    elapsed = time.perf_counter() - start
    _, high = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {'samples': steps, 'seconds': elapsed, 'rows_per_second': steps / elapsed,
            'p95_ms': statistics.quantiles(samples, n=100, method='inclusive')[94],
            'peak_bytes': high, 'exact_sum': str(checksum)}
