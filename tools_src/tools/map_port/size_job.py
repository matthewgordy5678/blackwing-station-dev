"""size_job.py <tools> <script> ... - child of map_port.gate.memory; runs INSIDE the acts lock: how big scripts without a compiled copy really are
(gsc_pool_check keeps the answer, so each version of a script is compiled once)."""
import sys

sys.path.insert(0, sys.argv[1])
import gsc_pool_check as Q  # noqa: E402

for p in sys.argv[2:]:
    print(*Q.compiled_size(p, True), p)
