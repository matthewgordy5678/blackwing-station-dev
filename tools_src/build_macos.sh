#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "Run this build on macOS." >&2
  exit 1
fi
if ! python3 -c 'import tkinter, PyInstaller, PIL.ImageTk'; then
  echo "Check Python 3, PyInstaller and Pillow in your build environment. For Tk try brew install python-tk." >&2
  exit 1
fi
python3 -B tools/build_station.py
