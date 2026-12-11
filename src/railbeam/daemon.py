"""A bounded JSON receiver on the workbench network."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .route import VIEWS, WRITES, execute
from .wire import Fault, canonical, need


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def write_json(self, status, response):
        payload = canonical(response).encode('ascii')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/healthz':
            self.write_json(200, {'status': 'ready'})
        elif path == '/routes':
            self.write_json(200, {'read': sorted(VIEWS), 'write': sorted(WRITES)})
        else:
            self.write_json(404, {'error': 'unknown path'})

    def do_POST(self):
        path = urlsplit(self.path).path.split('/')
        try:
            need(len(path) == 3 and path[1] == 'v1', 'unknown path', 404)
            raw_length = self.headers.get('Content-Length', '')
            need(raw_length.isascii() and raw_length.isdecimal() and len(raw_length) < 9, 'invalid body length')
            length = int(raw_length)
            need(length <= 512 * 1024, 'body exceeds 512 KiB', 413)
            packet = json.loads(self.rfile.read(length))
            outcome = execute(self.server.store, path[-1], packet)
        except (UnicodeError, json.JSONDecodeError):
            self.write_json(400, {'error': 'malformed JSON'})
        except Fault as problem:
            self.write_json(problem.code, {'error': str(problem)})
        else:
            self.write_json(200, outcome)


class Host(ThreadingHTTPServer):
    def __init__(self, address, store):
        self.store = store
        super().__init__(address, Handler)


def run_host(store, host, port):
    with Host((host, port), store) as process:
        print(canonical({'status': 'ready', 'port': process.server_port}), flush=True)
        try:
            process.serve_forever()
        except KeyboardInterrupt:
            pass
