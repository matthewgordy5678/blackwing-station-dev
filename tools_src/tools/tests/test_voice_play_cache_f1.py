"""12-01 merge f1 (Muse voice_play_cache_fix): Voice Maker preview cache keys on CONTENT, a failed encode
leaves no partial wav, a missing source is a named error. Fake ffmpeg (a .bat/.py pair in a temp dir);
no game files, no real Maker cache. Run: py -3 tests\\test_voice_play_cache_f1.py"""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import voice_maker_core as V  # noqa: E402

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok or not detail else " - " + str(detail)[:200]))


tmp = tempfile.mkdtemp(prefix="bw_vpc_")
original_ffmpeg_exe = V.ffmpeg_exe
original_nowin = V.NOWIN
try:
    log = os.path.join(tmp, "calls.txt")
    fake = os.path.join(tmp, "fake_ff.py")
    with open(fake, "w", encoding="utf-8") as fh:
        fh.write("import os, shutil, sys\n"
                 "open(%r, 'a').write('call\\n')\n"
                 "a = sys.argv[1:]; dst = a[-1]; src = a[a.index('-i') + 1]\n"
                 "if os.path.isfile(%r):\n"
                 "    open(dst, 'wb').write(b'PARTIAL'); sys.exit(1)\n"
                 "shutil.copyfile(src, dst)\n" % (log, os.path.join(tmp, "FAIL")))
    bat = os.path.join(tmp, "ffmpeg.bat")
    with open(bat, "w", encoding="utf-8") as fh:
        fh.write('@"%s" -I "%s" %%*\r\n' % (sys.executable, fake))
    V.ffmpeg_exe = lambda: bat
    V.NOWIN = 0
    calls = lambda: len(open(log).read().splitlines()) if os.path.isfile(log) else 0  # noqa: E731
    pl = V.Player(os.path.join(tmp, "cache"))
    src = os.path.join(tmp, "line.ogg")
    with open(src, "wb") as fh:
        fh.write(b"A" * 1000)
    st = os.stat(src)
    d1 = pl.as_wav(src)
    pl.as_wav(src)
    check("same content: second play is a cache hit (1 encode)", calls() == 1, calls())
    with open(src, "wb") as fh:
        fh.write(b"B" * 1000)                      # same size ...
    os.utime(src, (st.st_atime, st.st_mtime))      # ... and same mtime: the old key would reuse d1
    d2 = pl.as_wav(src)
    check("same size + mtime, new content: new preview (re-encoded)", d2 != d1 and calls() == 2, (d1, d2, calls()))
    with open(d2, "rb") as fh:
        check("new preview holds the new line", fh.read() == b"B" * 1000)
    open(os.path.join(tmp, "FAIL"), "w").close()
    with open(src, "wb") as fh:
        fh.write(b"C" * 1000)
    try:
        pl.as_wav(src)
        check("failed encode raises", False, "no error")
    except RuntimeError:
        key = V._play_fingerprint(src)
        check("failed encode raises and leaves no partial wav", not os.path.isfile(os.path.join(pl.dir, key + ".wav")))
    try:
        pl.as_wav(os.path.join(tmp, "missing.ogg"))
        check("missing source -> RuntimeError", False, "no error")
    except RuntimeError as e:
        check("missing source -> named RuntimeError 'cannot read'", "cannot read" in str(e), e)
finally:
    # The compatibility test suite imports test_*.py modules in-process. Restore
    # these shared globals before another audio tool test asks for real ffmpeg.
    V.ffmpeg_exe = original_ffmpeg_exe
    V.NOWIN = original_nowin
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("TOTAL: %d PASS, %d FAIL" % (len(PASS), len(FAIL)))
if FAIL:
    sys.exit(1)
print("ALL TESTS PASSED")
