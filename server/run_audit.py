#!/usr/bin/env python3
"""CLI entry point: runs (or resumes) the storage audit in read-only mode."""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import db  # noqa: E402
import scanner as scanner_mod  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Read-only storage audit (macOS / Windows)")
    ap.add_argument("--mode", choices=["full", "resume"], default="resume")
    args = ap.parse_args()
    db.ensure_data_dir()
    db.init_schema()
    prev = {}

    def progress(st):
        key = (st.get("phase"), st.get("state"))
        now = time.time()
        if key != prev.get("key") or now - prev.get("t", 0) > 5 or st.get("state") in ("done", "error", "paused"):
            prev["key"] = key
            prev["t"] = now
            pct = ""
            if st.get("total_entries_est"):
                pct = " (%.0f%% des entrées)" % min(100.0, 100.0 * st.get("entries", 0) / max(1, st["total_entries_est"]))
            print("[%s] %s/%s units=%s/%s entries=%s%s bytes=%.1fGB errors=%s current=%s" % (
                st.get("state"), st.get("phase"), "", st.get("units_done"), st.get("units_total"),
                st.get("entries"), pct, (st.get("bytes") or 0) / 1e9, st.get("errors", 0),
                st.get("current", "")), flush=True)

    sc = scanner_mod.Scanner(progress=progress)
    t0 = time.time()
    st = sc.run(mode=args.mode)
    print("Finished in %.1fs: state=%s entries=%s bytes=%.2fGB" % (
        time.time() - t0, st.get("state"), st.get("entries"), (st.get("bytes") or 0) / 1e9), flush=True)


if __name__ == "__main__":
    main()
