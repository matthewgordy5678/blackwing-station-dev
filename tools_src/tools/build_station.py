"""Build only the portable launcher. All PyInstaller intermediates are private to this run."""
import datetime
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "BlackwingStation"


def git(*args):
    if not (ROOT / ".git").exists() or not shutil.which("git"):
        return ""
    result = subprocess.run(["git", *args], cwd=ROOT, text=True, capture_output=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def main():
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    windows, mac = sys.platform == "win32", sys.platform == "darwin"
    dest = ROOT / (NAME + (".exe" if windows else ".app" if mac else ""))
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    if dest.exists():
        dest = ROOT / "build_candidates" / stamp / dest.name
        print("Preserving existing launcher. Candidate:", dest, flush=True)
    with tempfile.TemporaryDirectory(prefix="BlackwingBuild-") as folder:
        temp = Path(folder)
        version = os.getenv("BUILD_VERSION") or git("describe", "--tags", "--abbrev=0") or "tools-v2"
        sha = (os.getenv("GITHUB_SHA") or git("rev-parse", "--short", "HEAD") or "local")[:10]
        date = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        (temp / "build_info.py").write_text(
            f"BUILD_VERSION = {version!r}\nBUILD_DATE = {date!r}\nGIT_COMMIT = {sha!r}\n", encoding="utf-8")
        cmd = [sys.executable, "-m", "PyInstaller", "--onefile", "--windowed", "--name", NAME,
               "--paths", folder, "--paths", str(ROOT / "tools"), "--specpath", folder,
               "--distpath", str(temp / "dist"), "--workpath", str(temp / "build"),
               "--hidden-import=build_info", "--hidden-import=blackwing_validate"]
        for heavy in ("matplotlib", "scipy", "pandas", "pytest", "IPython"):
            cmd += ["--exclude-module", heavy]
        modules = ("bw_ui", "bw_launcher_cli", "bw_launcher_scan", "bw_launcher_textures",
                   "bw_launcher_updates", "bw_launcher_summary_preview", "bw_launcher_stage",
                   "bw_launcher_import", "bw_launcher_handoff", "bw_universal_ingest",
                   "bw_host_registry", "bw_armory_core", "bw_armory_ui", "PIL.ImageTk")
        for module in modules:
            if importlib.util.find_spec(module):
                cmd.append("--hidden-import=" + module)
        if windows and (ROOT / "blackwing.ico").is_file():
            cmd += ["--icon", str(ROOT / "blackwing.ico")]
        if mac:
            cmd.append("--osx-bundle-identifier=com.matthewgordy.blackwingstation")
        subprocess.run(cmd + [str(ROOT / "blackwing_launcher.pyw")], check=True)
        source = temp / "dist" / dest.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if mac:
            shutil.copytree(source, dest, symlinks=True)
        else:
            with source.open("rb") as src, dest.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if not windows:
                dest.chmod(0o755)
    print("BUILD OK", dest)


if __name__ == "__main__":
    main()
