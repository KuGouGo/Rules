#!/usr/bin/env python3
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

SINGBOX_RULE_SET_VERSION = 2


def singbox_rule_set_version() -> int:
    raw = os.environ.get("SINGBOX_RULE_SET_VERSION")
    if raw is None:
        return SINGBOX_RULE_SET_VERSION
    try:
        return int(raw)
    except ValueError:
        raise SystemExit(f"invalid SINGBOX_RULE_SET_VERSION environment value: {raw!r}") from None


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
