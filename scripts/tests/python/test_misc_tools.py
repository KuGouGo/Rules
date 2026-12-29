import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import _paths
from artifact_stats import MRS_MAGIC, check_mrs_magic, count_entries
from common_utils import (
    SINGBOX_RULE_SET_VERSION,
    atomic_write_text,
    detect_singbox_binary_rule_set_version,
    singbox_rule_set_version,
)

RENDER_README = _paths.TOOLS_DIR / "render-branch-readme.py"
TIMEOUT_TOOL = _paths.TOOLS_DIR / "run-with-timeout.py"
LINT_CONFIG = _paths.TOOLS_DIR / "lint-config.py"


class MiscToolsTest(unittest.TestCase):
    def test_artifact_stats_counts_and_mrs_magic(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lst = root / "sample.list"
            lst.write_text("# comment\n\nIP-CIDR,1.1.1.0/24\nIP-CIDR6,2606::/32\n", encoding="utf-8")
            self.assertEqual(count_entries(lst), 2)

            yml = root / "sample.yaml"
            yml.write_text("no_resolve: true\nip_cidr_set:\n  - '1.1.1.0/24'\n  - '8.8.8.0/24'\n", encoding="utf-8")
            self.assertEqual(count_entries(yml), 2)

            mrs_ok = root / "ok.mrs"
            mrs_ok.write_bytes(MRS_MAGIC + b"\x00\x01")
            mrs_bad = root / "bad.mrs"
            mrs_bad.write_bytes(b"NOTMRS")
            self.assertIsNone(count_entries(mrs_ok))
            self.assertEqual(check_mrs_magic([mrs_ok]), [])
            self.assertEqual(len(check_mrs_magic([mrs_bad])), 1)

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
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rendered = out.read_text(encoding="utf-8")
            self.assertIn("| domain/cn.list | 2 |", rendered)
            self.assertIn("| ip/cn.list | 1 |", rendered)
            self.assertIn("Footer", rendered)

            tpl_lic = root / "tpl-license.md"
            tpl_lic.write_text("# Header\n\n<!-- artifact-table -->\n\n<!-- license-footer -->\n", encoding="utf-8")
            missing_proc = subprocess.run(
                [sys.executable, str(RENDER_README), "--platform", "surge", "--artifact-root", str(root), "--template", str(tpl_lic), "--output", str(out)],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(missing_proc.returncode, 0)
            self.assertIn("missing shared license fragment", missing_proc.stderr)

            (root / "_license.md").write_text("## 许可与来源\n\nMIT\n", encoding="utf-8")
            ok_proc = subprocess.run(
                [sys.executable, str(RENDER_README), "--platform", "surge", "--artifact-root", str(root), "--template", str(tpl_lic), "--output", str(out)],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(ok_proc.returncode, 0, ok_proc.stderr)
            rendered_lic = out.read_text(encoding="utf-8")
            self.assertIn("## 许可与来源\n\nMIT", rendered_lic)
            self.assertNotIn("<!-- license-footer -->", rendered_lic)

    def test_run_with_timeout_kills_child_and_returns_124(self):
        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "child.pid"
            script = f"import os, pathlib, time; pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid())); time.sleep(30)"
            proc = subprocess.run(
                [sys.executable, str(TIMEOUT_TOOL), "--timeout", "0.3", sys.executable, "-c", script],
                check=False,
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
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("validation failed", proc.stderr)

    def test_singbox_rule_set_version_defaults_and_validates_env(self):
        prev = os.environ.pop("SINGBOX_RULE_SET_VERSION", None)
        try:
            self.assertEqual(singbox_rule_set_version(), 5)
            self.assertEqual(SINGBOX_RULE_SET_VERSION, 5)
            os.environ["SINGBOX_RULE_SET_VERSION"] = ""
            self.assertEqual(singbox_rule_set_version(), 5)
            os.environ["SINGBOX_RULE_SET_VERSION"] = "6"
            self.assertEqual(singbox_rule_set_version(), 6)
            for bad in ("0", "-1", "abc"):
                os.environ["SINGBOX_RULE_SET_VERSION"] = bad
                with self.assertRaises(SystemExit):
                    singbox_rule_set_version()
        finally:
            if prev is None:
                os.environ.pop("SINGBOX_RULE_SET_VERSION", None)
            else:
                os.environ["SINGBOX_RULE_SET_VERSION"] = prev

    def test_detect_singbox_binary_rule_set_version_probes_up_and_down(self):
        with tempfile.TemporaryDirectory() as tmp:
            for max_ver in (6, 4):
                fake_bin = Path(tmp) / f"fake-sing-box-{max_ver}.py"
                fake_bin.write_text(
                    f"""#!{sys.executable}
import json, pathlib, sys
src = pathlib.Path(sys.argv[3])
out = pathlib.Path(sys.argv[5])
ver = json.loads(src.read_text(encoding="utf-8"))["version"]
if 1 <= ver <= {max_ver}:
    out.write_bytes(b"SRS")
    raise SystemExit(0)
print(f"unknown rule-set version: {{ver}}", file=sys.stderr)
raise SystemExit(1)
""",
                    encoding="utf-8",
                )
                fake_bin.chmod(0o755)
                self.assertEqual(detect_singbox_binary_rule_set_version(fake_bin), max_ver)


if __name__ == "__main__":
    unittest.main()
