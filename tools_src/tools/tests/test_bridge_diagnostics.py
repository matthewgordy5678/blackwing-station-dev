import sys, tempfile, unittest, threading, json
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runtime_bridge import make_server
from loader_contract import build_asset_package

class Diagnostics(unittest.TestCase):
    def test_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); (p/'a.bin').write_bytes(b'fixture')
            build_asset_package(p, {'assets':[{'id':'mesh','kind':'model','files':['a.bin']}]})
            with make_server(p,0) as server:
                t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
                base=f'http://127.0.0.1:{server.server_port}'
                def get(path):
                    with urlopen(base+path,timeout=5) as r:
                        self.assertEqual(r.headers['X-Content-Type-Options'],'nosniff')
                        return json.load(r)
                try:
                    self.assertTrue(get('/health')['bridge_online'])
                    self.assertGreaterEqual(get('/health')['uptime_seconds'],0)
                    self.assertFalse(get('/capabilities')['native_registration'])
                    a=get('/status'); self.assertEqual(a['protocol_version'],1)
                    self.assertEqual(a['fingerprint'],get('/status')['fingerprint'])
                    (p/'a.bin').write_bytes(b'changed')
                    self.assertNotEqual(a['fingerprint'],get('/status')['fingerprint'])
                    self.assertEqual(get('/metrics'),{'checks':3,'failures':1,'changes':1})
                    self.assertEqual(len(get('/events')['events']),2)
                    self.assertEqual(get('/events')['capacity'],50)
                    with self.assertRaises(HTTPError): urlopen(Request(base+'/status',headers={'Origin':'https://example.org'}),timeout=5)
                finally: server.shutdown(); t.join()
