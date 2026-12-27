"""Sequential, resumable offline copy through the existing Blackwing readers."""
import os
import tempfile
import threading
from pathlib import Path


class CopyQueue:
    def __init__(self, rows, tell, factory, kinds):
        self.rows, self.results = [], []
        self.tell, self.factory = tell, factory
        self.active, self.cancel = None, threading.Event()
        self.progress = lambda *args: None
        seen = set()
        for row in rows:
            key = row.get("id", "")
            if (not key or not key.replace("_", "").replace("-", "").isalnum()
                    or key.casefold() in seen or row.get("reader") not in ("own", "graywolf")
                    or row.get("state") not in ("ready", "part") or not kinds(row)):
                self.results.append((row.get("name", key), "Skipped duplicate or unsupported source."))
                continue
            seen.add(key.casefold())
            self.rows.append(row)

    def stop(self):
        self.cancel.set()
        worker = self.active
        if worker is not None:
            worker.stop()

    def take(self, selected=None, resume=False):
        total = len(self.rows)
        if not total:
            return "No supported installed games found."
        for index, row in enumerate(self.rows, 1):
            if self.cancel.is_set():
                break
            prefix = f"{index}/{total}  {row['name']}  |  "
            self.tell(prefix + "Checking files...")
            try:
                worker = self.factory(row, tell=lambda msg, p=prefix: self.tell(p + msg))
                self.active = worker
                if self.cancel.is_set():
                    break
                worker.progress = lambda phase, *args, p=prefix: self.progress(p + phase, *args)
                result = worker.take(selected, resume)
                self.results.append((row["name"], result))
                if worker.full or worker.stopping:
                    return result
            except Exception as exc:
                self.results.append((row["name"], f"Error: {exc}"))
            finally:
                self.active = None
        if self.cancel.is_set():
            return "Stopped. Copy again to resume."
        return f"Checked {total} games. Review the per-game results. Offline only."


def run_exclusive(worker, selected=None, resume=False):
    """Release the lock on exit, including a crash."""
    with (Path(tempfile.gettempdir()) / "blackwing_take_all.lock").open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Cannot lock the export queue. Check for another running copy.") from exc
        return worker.take(selected, resume)

