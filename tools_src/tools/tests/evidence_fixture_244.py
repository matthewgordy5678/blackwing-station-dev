# owner: Claude 10 (TESTER-EVIDENCE-244b / 244c / 244d, 2026-12-07)
"""Test helpers for gameplay evidence (bw_live_evidence): a real PNG screenshot, and a fake world in which only the given
pids exist with the given start times and images. The pid ledger and the game root are moved into a temp dir, so no test
reads the real BO7 logs, asks real Windows about a pid, or writes the real ledger. Not a test module itself."""
import os
import struct
import tempfile
import zlib
from unittest import mock

import bw_live_evidence as EV


def png_bytes(w=1280, h=720, seed=b"bw"):
    """a valid PNG (IHDR w x h, 8-bit RGB) with noise, so it is larger than EV.MIN_SHOT_BYTES"""
    raw = bytearray()
    blk = (seed * 64)[:64]
    n = 0
    for _y in range(h):
        raw.append(0)
        row = bytearray()
        while len(row) < w * 3:
            n += 1
            row += zlib.crc32(blk + n.to_bytes(4, "little")).to_bytes(4, "little")
        raw += row[:w * 3]

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 1)) + chunk(b"IEND", b""))


PNG = png_bytes()


class World:
    """patches EV so only these pids exist. starts / images / exits: {pid: value}; tests change them while running.
    exits: the exit time Windows still gives for an ENDED process someone holds open (244d); absent = running / unknown."""

    def __init__(self, tc, starts=None, images=None, exits=None):
        self.root = tempfile.mkdtemp(prefix="ev244w_")
        tc.addCleanup(__import__("shutil").rmtree, self.root, True)
        self.game = os.path.join(self.root, "cod25")
        os.makedirs(os.path.join(self.game, "kronos", "Logs"))
        os.makedirs(os.path.join(self.game, "kronos", "crash"))
        self.bo7 = os.path.join(self.game, EV.BO7_EXE)
        self.ledger = os.path.join(self.root, "bo7_pid_ledger.jsonl")
        self.starts = dict(starts or {})
        self.images = dict(images or {})
        self.exits = dict(exits or {})
        for name, val in (("proc_start_time", lambda pid: self.starts.get(pid)),
                          ("proc_exit_time", lambda pid: self.exits.get(pid)),
                          ("proc_image", lambda pid: self.images.get(pid, self.bo7 if pid in self.starts else None)),
                          ("LEDGER", self.ledger), ("GAME_ROOT", self.game)):
            p = mock.patch.object(EV, name, val)
            p.start()
            tc.addCleanup(p.stop)

    def ledger_rows(self):
        try:
            with open(self.ledger, encoding="utf-8") as fh:
                return [ln for ln in fh if ln.strip()]
        except OSError:
            return []

    def note_running(self, pid, start, seen=None):
        """what the tester / watch writes while Windows names that pid cod25-cod.exe (the ledger's 'running' row)"""
        EV._ledger_add({"pid": pid, "start": start, "image": self.bo7, "seen": start + 5 if seen is None else seen,
                        "by": "test"})
