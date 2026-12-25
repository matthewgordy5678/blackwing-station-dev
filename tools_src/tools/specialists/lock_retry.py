"""lock_retry.py: in THIS process only, giving the shared acts lock back is tried for ten seconds. Another program that reads acts.lock at that moment made Windows refuse it once, and a whole build died (1aaa7ade, 12-24 15:42).
tools/bw_acts_lock.py is not changed."""
import time
import bw_acts_lock as L
_once = L.release


def release(*a, **k):
    for i in range(40):
        try: return _once(*a, **k)
        except PermissionError:
            if i == 39: raise
            time.sleep(.25)


L.release = release
