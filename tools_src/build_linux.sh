#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [[ "$(uname -s)" != "Linux" ]]; then
  echo "Run this build on Linux." >&2
  exit 1
fi
if ! python3 -c 'import tkinter, PyInstaller, PIL.ImageTk'; then
  echo "Check Python 3, PyInstaller and Pillow in your build environment. For Tk try sudo apt install python3-tk python3-venv binutils." >&2
  exit 1
fi
python3 -B tools/build_station.py
