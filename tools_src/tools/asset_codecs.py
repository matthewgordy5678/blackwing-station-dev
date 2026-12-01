"""Optional local executables for offline texture and game audio conversion."""

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def _run_codec(name, env_key, args, cwd):
    configured = os.environ.get(env_key)
    if configured:
        candidate = Path(configured).resolve()
    else:
        folder = Path(sys.executable).parent / "External Tools"
        candidate = folder / name / (name + ".exe")
        if not candidate.is_file():
            found = shutil.which(name)
            if not found:
                raise RuntimeError(f"Install {name} or set {env_key} to its executable.")
            candidate = Path(found).resolve()
    if not candidate.is_file():
        raise RuntimeError(f"{name} executable not found at {candidate}.")
    try:
        result = subprocess.run([str(candidate), *map(str, args)], cwd=cwd, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, errors="replace", timeout=120,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"{name} could not finish: {exc}") from exc
    if result.returncode:
        message = (result.stderr or result.stdout).strip()[-600:]
        raise RuntimeError(f"{name} could not convert the input: {message or result.returncode}")


def dds_to_png(dds, png):
    """Decode a DDS using DirectXTex into a private directory before publishing the PNG."""
    dds, png = Path(dds).resolve(), Path(png).resolve()
    with tempfile.TemporaryDirectory(prefix="bw-texture-") as temp:
        _run_codec("texconv", "TEXCONV", ["-nologo", "-ft", "png", "-f", "R8G8B8A8_UNORM",
                                            "-o", temp, dds], temp)
        rendered = Path(temp) / (dds.stem + ".png")
        if not rendered.is_file():
            raise RuntimeError("texconv did not write a PNG.")
        shutil.copyfile(rendered, png)


@contextmanager
def decoded_audio(path):
    """Pass regular audio through. Decode extracted WEM audio to a temporary WAV."""
    source = Path(path).resolve()
    if source.suffix.lower() != ".wem":
        yield os.fspath(path)
        return
    with tempfile.TemporaryDirectory(prefix="bw-audio-") as temp:
        wav = Path(temp) / "source.wav"
        _run_codec("vgmstream-cli", "VGMSTREAM", ["-i", "-o", wav, source], temp)
        if not wav.is_file():
            raise RuntimeError("vgmstream-cli did not write a WAV.")
        yield str(wav)
