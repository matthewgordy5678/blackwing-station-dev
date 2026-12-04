import sys, tempfile, unittest, threading, json
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runtime_bridge import make_server
from loader_contract import build_asset_package

class BridgeTests(unittest.TestCase):
    def test_live_preflight(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp); (p/'a.bin').write_bytes(b'fixture')
            build_asset_package(p, {'assets':[{'id':'mesh','kind':'model','files':['a.bin']}]})
            with make_server(p, 0) as server:
                t = threading.Thread(target=server.serve_forever, daemon=True); t.start()
                url = f'http://127.0.0.1:{server.server_port}/status'
                try:
                    with urlopen(url, timeout=5) as r: result = json.load(r)
                    self.assertTrue(result['bridge_online']); self.assertFalse(result['native_connected'])
                    self.assertEqual(result['plan']['steps'][0]['id'], 'mesh')
                    (p/'a.bin').write_bytes(b'changed')
                    with urlopen(url, timeout=5) as r: self.assertIn('error', json.load(r))
                    with self.assertRaises(HTTPError): urlopen(Request(url, headers={'Origin':'https://example.org'}), timeout=5)
                finally: server.shutdown(); t.join()
