"""Start the receiver or use its terminal against the SQLite working file."""

import argparse
import json
import sys
from pathlib import Path

from .daemon import run_host
from .desk import Store
from .exercise import benchmark, demo, faults
from .route import VIEWS, WRITES, execute
from .wire import Fault, canonical


def get_args(argv):
    root = argparse.ArgumentParser(prog='railbeam')
    root.add_argument('--ledger', default='rail.sqlite3')
    sub = root.add_subparsers(dest='operation', required=True)
    for action in sorted(set(VIEWS) | set(WRITES)):
        command = sub.add_parser(action)
        source = command.add_mutually_exclusive_group(required=True)
        source.add_argument('--json')
        source.add_argument('--file', type=Path)
    server = sub.add_parser('serve')
    server.add_argument('--host', default='127.0.0.1')
    server.add_argument('--port', type=int, default=23341)
    bench = sub.add_parser('bench')
    bench.add_argument('--steps', type=int, default=1000)
    sub.add_parser('demo')
    sub.add_parser('fault-replay')
    return root.parse_args(argv)


def main(argv=None):
    args = get_args(argv)
    action = args.operation
    try:
        if action == 'serve':
            run_host(Store(args.ledger), args.host, args.port)
            return 0
        if action == 'demo':
            result = demo()
        elif action == 'bench':
            result = benchmark(args.steps)
        elif action == 'fault-replay':
            result = faults()
        else:
            text = args.file.read_text(encoding='utf-8') if args.file is not None else args.json
            result = execute(Store(args.ledger), action, json.loads(text))
    except (Fault, OSError, UnicodeError, json.JSONDecodeError) as err:
        print(canonical({'error': str(err), 'code': getattr(err, 'code', 400)}), file=sys.stderr)
        return 1
    print(canonical(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
