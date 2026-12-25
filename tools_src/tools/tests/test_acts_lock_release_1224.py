"""release() while another program has the lock file open (WinError 32, 12-24 15:42)"""
import json, os, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import bw_acts_lock as L


class T(unittest.TestCase):
    def setUp(s):
        s.p = os.path.join(tempfile.mkdtemp(), "acts.lock"); s.nap = mock.patch.object(L.time, "sleep"); s.nap.start(); s.addCleanup(s.nap.stop)

    def test_refused_three_times(s):
        s.assertTrue(L.try_acquire("t", s.p)); real, n = os.remove, []

        def rm(p):
            n.append(p)
            if len(n) < 4: raise PermissionError(13, "in use")
            real(p)
        with mock.patch.object(L.os, "remove", rm): s.assertTrue(L.release(s.p))
        s.assertFalse(os.path.exists(s.p)); s.assertEqual(len(n), 4)

    def test_refused_for_ever_is_no_error(s):
        L.try_acquire("t", s.p)
        with mock.patch.object(L.os, "remove", side_effect=PermissionError(13, "in use")): s.assertFalse(L.release(s.p))

    def test_somebody_elses_lock_stays(s):
        L.try_acquire("t", s.p, pid=1); s.assertFalse(L.release(s.p)); s.assertTrue(os.path.exists(s.p)); s.assertFalse(L.release(s.p + "x"))


if __name__ == "__main__": unittest.main()
