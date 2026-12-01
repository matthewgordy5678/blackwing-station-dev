"""map_audio sound gate tests (12-01, adapted from Muse's map_audio_gate tests). Synthetic Ogg Opus only.

Run:  py -3.12 tools\tests\test_map_audio_gate.py
"""
import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import map_audio  # noqa: E402
import sound_budget  # noqa: E402

PASS = []


def check(name, cond, extra=""):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(extra)) if extra and not cond else ""))


def make_opus(folder, name, packets):
    """Minimal mono Ogg Opus: OpusHead + OpusTags + `packets` 20 ms packets (960 samples each)."""
    os.makedirs(folder, exist_ok=True)
    head = b"OpusHead" + bytes([1, 1, 0, 0]) + struct.pack("<I", 48000) + struct.pack("<h", 0) + bytes([0])
    tags = b"OpusTags" + struct.pack("<I", 4) + b"test" + struct.pack("<I", 0)
    pkts = [head, tags] + [bytes([248]) + b"\x00" * 10 for _ in range(packets)]
    out, done = bytearray(), 0
    for seq, i in enumerate(range(0, len(pkts), 200)):
        chunk = pkts[i:i + 200]
        done += len([p for p in chunk if p not in (head, tags)])
        out += (b"OggS" + bytes([0, 0]) + struct.pack("<q", done * 960) + struct.pack("<I", 1) + struct.pack("<I", seq)
                + struct.pack("<I", 0) + bytes([len(chunk)]) + bytes(len(p) for p in chunk) + b"".join(chunk))
    with open(os.path.join(folder, name), "wb") as fh:
        fh.write(bytes(out))
    return folder


def base():
    return {"totals": {"samples": sound_budget.CAL_BASE_SAMPLES, "files": sound_budget.CAL_BASE_FILES},
            "folders": [], "calibration": {"base_samples": sound_budget.CAL_BASE_SAMPLES}}


def quiet(*a, **k):
    pass


def main():
    tmp = tempfile.mkdtemp(prefix="bw_gate_")
    safe = make_opus(os.path.join(tmp, "safe"), "a.ogg", 50)       # 48,000 samples (1 s)
    risky = make_opus(os.path.join(tmp, "risky"), "a.ogg", 200)    # 192,000 (4 s)
    crash = make_opus(os.path.join(tmp, "crash"), "a.ogg", 600)    # 576,000 (12 s)
    r = map_audio.audio_gate(safe, log=quiet, base=base())
    check("SAFE pack passes", r["verdict"] == "SAFE" and not r["refuse"], r.get("verdict"))
    r = map_audio.audio_gate(risky, log=quiet, base=base())
    check("RISKY pack warns, not refused", r["verdict"] == "RISKY" and not r["refuse"], r.get("verdict"))
    try:
        map_audio.audio_gate(crash, log=quiet, base=base())
        check("WILL CRASH pack is refused (SystemExit)", False)
    except SystemExit as ex:
        check("WILL CRASH pack is refused (SystemExit)", "REFUSE" in str(ex), ex)
    r = map_audio.audio_gate(crash, log=quiet, base=base(), warn_only=True)
    check("warn_only reports WILL CRASH without refusing", r["verdict"] == "WILL CRASH" and not r["refuse"])
    check("fitting lengths come from sound_budget.plan", isinstance(r.get("fitting"), list) and r["fitting"]
          and "mono_seconds" in r["fitting"][0], r.get("fitting"))
    bad = [n for n, ok in PASS if not ok]
    print("\n%d checks, %d failed" % (len(PASS), len(bad)))
    print("ALL TESTS PASSED" if not bad else "FAILURES: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
