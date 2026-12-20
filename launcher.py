#!/usr/bin/env python3
"""Entry point for the packaged desktop app (macOS/Windows) and dev runs.

Starts the local-only HTTP server on 127.0.0.1 and opens the default browser
when running as a packaged application.
"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.join(BASE, "server"), getattr(sys, "_MEIPASS", BASE)):
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

import server  # noqa: E402

if __name__ == "__main__":
    server.main()
