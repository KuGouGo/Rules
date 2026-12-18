import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import _paths
from common_utils import atomic_write_text

RENDER_README = _paths.TOOLS_DIR / "render-branch-readme.py"
TIMEOUT_TOOL = _paths.TOOLS_DIR / "run-with-timeout.py"
LINT_CONFIG = _paths.TOOLS_DIR / "lint-config.py"


class MiscToolsTest(unittest.TestCase):
    def test_atomic_write_text_creates_and_overwrites_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "file.txt"
            atomic_write_text(target, "first\n")
            self.assertEqual(target.read_text(encoding="utf-8"), "first\n")
            atomic_write_text(target, "second\n")
            self.assertEqual(target.read_text(encoding="utf-8"), "second\n")
            self.assertEqual([p.name for p in target.parent.iterdir()], ["file.txt"])

    def test_render_branch_readme_generates_counts_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "domain" / "surge").mkdir(parents=True)
            (root / "ip" / "surge").mkdir(parents=True)
            (root / "domain" / "surge" / "cn.list").write_text("DOMAIN-SUFFIX,baidu.com\nDOMAIN,a.cn\n", encoding="utf-8")
            (root / "ip" / "surge" / "cn.list").write_text("IP-CIDR,1.1.1.0/24,no-resolve\n", encoding="utf-8")
            tpl = root / "tpl.md"
            tpl.write_text("# Header\n\n<!-- artifact-table -->\n\nFooter\n", encoding="utf-8")
            out = root / "README.md"

            proc = subprocess.run(
                [sys.executable, str(RENDER_README), "--platform", "surge", "--artifact-root", str(root), "--template", str(tpl), "--output", str(out)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rendered = out.read_text(encoding="utf-8")
            self.assertIn("| domain/cn.list | 2 |", rendered)
            self.assertIn("| ip/cn.list | 1 |", rendered)
            self.assertIn("Footer", rendered)

    def test_run_with_timeout_kills_child_and_returns_124(self):
        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "child.pid"
            script = f"import os, pathlib, time; pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid())); time.sleep(30)"
            proc = subprocess.run(
                [sys.executable, str(TIMEOUT_TOOL), "--timeout", "0.3", sys.executable, "-c", script],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 124)
            if pid_file.exists():
                child_pid = int(pid_file.read_text(encoding="utf-8").strip())
                time.sleep(0.1)
                with self.assertRaises(ProcessLookupError):
                    os.kill(child_pid, 0)

    def test_lint_config_dump_upstreams_tsv_rejects_invalid_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad-upstreams.json"
            bad.write_text(json.dumps({"domain": {}, "ip": {}}), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(LINT_CONFIG), "--upstreams", str(bad), "--dump-upstreams-tsv"],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("validation failed", proc.stderr)


if __name__ == "__main__":
    unittest.main()
