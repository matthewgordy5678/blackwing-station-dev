"""Loopback-only read-only diagnostics bridge; no native engine calls."""
import argparse
import hashlib
import json
import time
import threading
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from runtime_plan import build_plan


def make_server(folder, port=8765, poll_interval=None):
    if poll_interval is not None and poll_interval <= 0:
        raise ValueError("poll_interval must be positive")
    folder = Path(folder).resolve()
    started = time.monotonic()
    lock = threading.Lock()
    history = deque(maxlen=50)
    stats = {'checks': 0, 'failures': 0, 'changes': 0}
    previous = None
    revision = 0
    stop = threading.Event()
    def snapshot():
        nonlocal previous, revision
        with lock:
            start = time.monotonic()
            result = {'bridge_online': True, 'native_connected': False,
                      'runtime_ready': False, 'mode': 'local_preflight'}
            try:
                result['plan'] = build_plan(folder)
            except (ValueError, OSError, KeyError, TypeError, AttributeError, RecursionError):
                result['error'] = 'Package unavailable or invalid'
                stats['failures'] += 1
            digest = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
            stats['checks'] += 1
            if digest != previous:
                stats['changes'] += int(previous is not None)
                revision += 1
                history.append({'revision': revision, 'valid': 'error' not in result,
                                'utc_epoch': time.time(), 'digest': digest})
                previous = digest
            result['revision'] = revision
            result.update(fingerprint=digest, protocol_version=1)
            return result
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)
        def do_GET(self):
            if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}' or self.headers.get('Origin'):
                self.send_error(403); return
            if self.path == '/health':
                result = {'bridge_online': True, 'native_connected': False, 'uptime_seconds': round(time.monotonic()-started, 2)}
            elif self.path == '/capabilities':
                result = {'protocol': 'blackwing_local/2', 'native_connected': False, 'native_registration': False,
                          'endpoints': ['/health','/status','/summary','/history','/metrics','/capabilities']}
            elif self.path in ('/status', '/summary'):
                result = snapshot()
                if self.path == '/summary':
                    plan = result.pop('plan', {})
                    result.update(asset_count=len(plan.get('steps', [])), blocker_count=len(plan.get('blockers', [])), map_candidates=plan.get('map_candidates', []))
            elif self.path in ('/history', '/events'):
                with lock: result = {'events': list(history), 'capacity': history.maxlen}
            elif self.path == '/metrics':
                with lock: result = dict(stats)
            else:
                self.send_error(404); return
            payload = json.dumps(result).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers(); self.wfile.write(payload)
        def log_message(self, *args): pass
    class Server(ThreadingHTTPServer):
        def server_close(self):
            stop.set()
            if self.monitor is not None:
                self.monitor.join()
            super().server_close()
    server = Server(('127.0.0.1', port), Handler)
    server.monitor = None
    if poll_interval is not None:
        def monitor():
            while not stop.wait(poll_interval):
                snapshot()
        server.monitor = threading.Thread(target=monitor, daemon=True)
        server.monitor.start()
    return server

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--poll-interval', type=float, default=5)
    args = parser.parse_args()
    with make_server(args.folder, args.port, args.poll_interval) as server:
        print(f'Local preflight bridge: http://127.0.0.1:{server.server_port}/status', flush=True)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
