"""Read-only local bridge smoke test; never starts or modifies a game."""
import argparse
import json
import threading
from pathlib import Path
from urllib.request import urlopen
from runtime_bridge import make_server


def check(folder):
    with make_server(folder, 0, poll_interval=5) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            base = f'http://127.0.0.1:{server.server_port}'
            report = {}
            for endpoint in ('health', 'capabilities', 'status', 'summary', 'metrics', 'history'):
                with urlopen(f'{base}/{endpoint}', timeout=15) as response:
                    report[endpoint] = json.load(response)
            report['local_bridge_passed'] = bool(report['health']['bridge_online'])
            report['package_plan_available'] = 'plan' in report['status']
            report['native_loading_tested'] = False
            return report
        finally:
            server.shutdown()
            worker.join()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    report = check(args.folder)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['local_bridge_passed'] and report['package_plan_available'] else 1)
