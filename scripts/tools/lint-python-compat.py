#!/usr/bin/env python3
from __future__ import annotations

import argparse
import io
import tokenize
from pathlib import Path

from common_utils import Reporter

ROOT = Path(__file__).resolve().parents[2]


def validate_python_fstrings(scripts_dir: Path, rep: Reporter) -> None:
    if not scripts_dir.is_dir():
        return
    fstart = getattr(tokenize, "FSTRING_START", None)
    fend = getattr(tokenize, "FSTRING_END", None)
    for py_path in sorted(scripts_dir.rglob("*.py")):
        if not py_path.is_file():
            continue
        try:
            rel = str(py_path.relative_to(ROOT))
        except ValueError:
            rel = str(py_path)
        text = py_path.read_text(encoding="utf-8")
        try:
            compile(text, str(py_path), "exec")
        except SyntaxError as exc:
            rep.error(f"{rel}:{exc.lineno or 1}", f"Python syntax error: {exc.msg}")
            continue
        if fstart is None or fend is None:
            continue
        raw_lines = text.splitlines()
        brace_stack: list[int] = []
        reported_lines: set[int] = set()
        prev_inside = False
        prev_end = (0, 0)
        try:
            for tok in tokenize.generate_tokens(io.StringIO(text).readline):
                inside_before = any(d > 0 for d in brace_stack)
                if prev_inside and inside_before and tok.start[0] > prev_end[0]:
                    tail = raw_lines[prev_end[0] - 1][prev_end[1]:]
                    if "\\" in tail and prev_end[0] not in reported_lines:
                        reported_lines.add(prev_end[0])
                        rep.error(f"{rel}:{prev_end[0]}", "f-string expression must not contain backslashes (Python 3.11 compatibility)")
                if tok.type == fstart:
                    brace_stack.append(0)
                elif tok.type == fend:
                    if brace_stack:
                        brace_stack.pop()
                elif brace_stack and tok.type == tokenize.OP and tok.string == "{":
                    brace_stack[-1] += 1
                elif brace_stack and tok.type == tokenize.OP and tok.string == "}":
                    if brace_stack[-1] > 0:
                        brace_stack[-1] -= 1
                elif inside_before and "\\" in tok.string:
                    line_no = tok.start[0]
                    if line_no not in reported_lines:
                        reported_lines.add(line_no)
                        rep.error(f"{rel}:{line_no}", "f-string expression must not contain backslashes (Python 3.11 compatibility)")
                prev_inside = any(d > 0 for d in brace_stack)
                prev_end = tok.end
        except tokenize.TokenError as exc:
            rep.error(rel, f"tokenize error: {exc}")


def main() -> int:
    p = argparse.ArgumentParser(description="Check Python 3.11 f-string compatibility across repository scripts.")
    p.add_argument("--scripts-dir", default=str(ROOT / "scripts"))
    args = p.parse_args()
    rep = Reporter()
    validate_python_fstrings(Path(args.scripts_dir), rep)
    if not rep.ok:
        rep.emit()
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
