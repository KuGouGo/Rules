#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--timeout", type=float, required=True)
    p.add_argument("command", nargs=argparse.REMAINDER)
    args = p.parse_args()
    if args.timeout <= 0: p.error("--timeout must be greater than zero")
    if not args.command: p.error("a command is required")
    try:
        proc = subprocess.Popen(args.command, start_new_session=(os.name == "posix"))
    except FileNotFoundError:
        print(f"command not found: {args.command[0]}", file=sys.stderr); return 127
    try:
        return proc.wait(timeout=args.timeout)
    except subprocess.TimeoutExpired:
        for sig, wait_s in ((signal.SIGTERM, 2), (signal.SIGKILL, None)):
            try: os.killpg(proc.pid, sig) if os.name == "posix" else (proc.terminate() if sig == signal.SIGTERM else proc.kill())
            except ProcessLookupError: pass
            try: proc.wait(timeout=wait_s); break
            except subprocess.TimeoutExpired: pass
        return 124


if __name__ == "__main__":
    sys.exit(main())
