r"""bo7_recorder.py - films the BO7 window while the testers play (only that window, never the rest of the screen, no sound).

    py -3.12 tools\bo7_recorder.py watch [--hours 8] [--out D:\zm_bo7_logs\videos]   wait for BO7, film every run
    py -3.12 tools\bo7_recorder.py clip <video> <start s> <seconds> <out.mp4>         cut one part out
It starts nothing and clicks nothing. It stops filming when the disk has less than 15 GB left.
"""
import argparse
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import auto_tester_core as C  # noqa: E402

OUT = r"D:\zm_bo7_logs\videos"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def command(hwnd, path, fps=30):
    src = "gfxcapture=hwnd=%d:max_framerate=%d:width=1920:height=1080:resize_mode=scale_aspect:capture_cursor=1,hwdownload,format=bgra,fps=%d" % (
        hwnd, fps, fps)
    return ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-y", "-filter_complex", src, "-c:v", "h264_nvenc", "-preset", "p4",
            "-rc", "vbr", "-cq", "28", "-b:v", "0", "-maxrate", "12M", "-bufsize", "24M", "-pix_fmt", "yuv420p", "-g", "60", path]


def record(hwnd, out):
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "bo7_%s.mkv" % time.strftime("%Y%m%d_%H%M%S"))   # mkv: still plays when it is cut off
    with open(path + ".log", "wb") as log:
        p = subprocess.Popen(command(hwnd, path), stdin=subprocess.PIPE, stdout=log, stderr=log, creationflags=NOWIN)
        while p.poll() is None:
            time.sleep(1)
            w = C.game_windows()
            if hwnd not in [x[0] for x in w] or shutil.disk_usage(out).free < 15 * 2 ** 30:
                try:
                    p.communicate(b"q", timeout=20)
                except (subprocess.TimeoutExpired, OSError):
                    p.kill()
                break
    return path


def watch(hours, out):
    end = time.time() + hours * 3600
    print("waiting for BO7", flush=True)
    while time.time() < end:
        w = C.game_windows()
        if w and shutil.disk_usage(os.path.splitdrive(out)[0] + os.sep).free > 15 * 2 ** 30:
            big = max(w, key=lambda x: (x[4][2] - x[4][0]) * (x[4][3] - x[4][1]))
            if big[4][2] - big[4][0] >= 1280:              # 12-06: the Kronos console (about 1000 wide) is a BO7 window too: film only the game
                t = time.time()
                p = record(big[0], out)
                print("%s  %.0f s  %.0f MB" % (p, time.time() - t, os.path.getsize(p) / 1e6 if os.path.isfile(p) else 0), flush=True)
        time.sleep(2)


def clip(src, start, secs, dst):
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", str(start), "-i", src, "-t", str(secs), "-c:v", "h264_nvenc",
                           "-cq", "26", "-pix_fmt", "yuv420p", "-movflags", "+faststart", dst], creationflags=NOWIN).returncode


def main(argv=None):
    ap = argparse.ArgumentParser(description="films the BO7 window")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("watch")
    p.add_argument("--hours", type=float, default=8)
    p.add_argument("--out", default=OUT)
    p = sp.add_parser("clip")
    for a in ("src", "start", "secs", "dst"):
        p.add_argument(a)
    a = ap.parse_args(argv)
    if a.cmd == "clip":
        return clip(a.src, a.start, a.secs, a.dst)
    watch(a.hours, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
