#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SINGBOX_RULE_SET_VERSION = 5
_MAX_PROBED_SINGBOX_VERSION = 32


def singbox_rule_set_version() -> int:
    raw = os.environ.get("SINGBOX_RULE_SET_VERSION")
    if raw is None or raw == "":
        return SINGBOX_RULE_SET_VERSION
    try:
        value = int(raw)
    except ValueError:
        raise SystemExit(f"invalid SINGBOX_RULE_SET_VERSION environment value: {raw!r}") from None
    if value < 1:
        raise SystemExit(f"invalid SINGBOX_RULE_SET_VERSION environment value: {raw!r}")
    return value


def detect_singbox_binary_rule_set_version(binary_path: str | Path) -> int:
    binary = str(binary_path)
    with tempfile.TemporaryDirectory() as tmp_dir:
        src = Path(tmp_dir) / "probe.json"
        out = Path(tmp_dir) / "probe.srs"

        def _supports(version: int) -> bool:
            src.write_text(
                json.dumps({"version": version, "rules": [{"domain": ["example.com"]}]}, separators=(",", ":")),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [binary, "rule-set", "compile", str(src), "-o", str(out)],
                capture_output=True,
                text=True,
                check=False,
            )
            return proc.returncode == 0

        if _supports(SINGBOX_RULE_SET_VERSION):
            best = SINGBOX_RULE_SET_VERSION
            for candidate in range(SINGBOX_RULE_SET_VERSION + 1, _MAX_PROBED_SINGBOX_VERSION + 1):
                if _supports(candidate):
                    best = candidate
                else:
                    break
            return best

        for candidate in range(SINGBOX_RULE_SET_VERSION - 1, 0, -1):
            if _supports(candidate):
                return candidate

    raise RuntimeError(f"failed to detect supported rule-set version for {binary}")


class Reporter:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def error(self, *parts: str) -> None:
        self.errors.append(": ".join(parts))

    def emit(self) -> None:
        if self.errors:
            print("\n".join(self.errors), file=sys.stderr)

    @property
    def ok(self) -> bool:
        return not self.errors


def atomic_write_text(output_file: Path, output_text: str) -> None:
    output_file.parent.mkdir(parents=True, exist_ok=True)
    tmp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=output_file.parent, prefix=f".{output_file.name}.", suffix=".tmp", delete=False) as fh:
            tmp = Path(fh.name)
            fh.write(output_text)
        os.replace(tmp, output_file)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _cli(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "detect-singbox-version":
        if os.environ.get("SINGBOX_RULE_SET_VERSION"):
            print(singbox_rule_set_version())
            return 0
        binary = argv[2] if len(argv) >= 3 else ""
        if binary:
            print(detect_singbox_binary_rule_set_version(binary))
        else:
            print(SINGBOX_RULE_SET_VERSION)
        return 0
    print("usage: common_utils.py detect-singbox-version [binary_path]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(_cli(sys.argv))
