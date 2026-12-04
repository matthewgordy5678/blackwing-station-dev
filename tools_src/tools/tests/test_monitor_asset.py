import sys, tempfile, unittest, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from runtime_bridge import make_server
from skeleton_compat import compare_skeletons
class Upgrade(unittest.TestCase):
    def test_monitor(self):
        with tempfile.TemporaryDirectory() as tmp:
            with make_server(tmp,0,poll_interval=.02) as server:
                self.assertTrue(server.monitor.is_alive())
                time.sleep(.06)
            self.assertFalse(server.monitor.is_alive())
    def test_skeleton(self):
        self.assertTrue(compare_skeletons({'root':None,'arm':'root'},{'root':None,'arm':'root'})['hierarchy_match'])
        self.assertEqual(compare_skeletons({'root':None,'arm':'root'},{'root':None})['missing_target_joints'],['arm'])
        with self.assertRaises(ValueError): compare_skeletons({'a':'a'},{'a':None})
