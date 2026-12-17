#!/usr/bin/env python3
"""Launch the Thor Stress Test Monitor.  Use --sim to run without a Thor."""
import ctypes
import os
import sys

try:
    # as AxonDrive's launcher: Xlib is not thread-safe unless told so before the display is opened, and Tk never asks
    if sys.platform.startswith("linux") and os.environ.get("DISPLAY"):
        ctypes.CDLL("libX11.so.6").XInitThreads()
except Exception:
    pass

if sys.platform.startswith("win"):
    try:                                          # what the tool prints, in a Windows console (nothing when started from the icon)
        for stream in (sys.stdout, sys.stderr):
            if stream is not None:
                stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from src.gui_thor_monitor import main

if __name__ == "__main__":
    main()
