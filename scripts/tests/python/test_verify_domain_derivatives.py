import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _paths

TOOL = _paths.TOOLS_DIR / "verify-domain-derivatives.py"


def build_manifest(required=True, valid_attr=True, aggregate_rules=600):
    lists = [
        {"name": "cn", "kind": "regional", "region_suffix": "cn"},
        {"name": "proxy", "kind": "base"},
        {
            "name": "proxy@cn",
            "kind": "attr" if valid_attr else "base",
            "base": "proxy" if valid_attr else "other",
            "attr": "cn",
            "rules": aggregate_rules,
        },
    ]
    if not required:
        lists = [entry for entry in lists if entry["name"] != "cn"]
    return {"lists": lists, "region_pairs": {}}


class VerifyDomainDerivativesTest(unittest.TestCase):
    def run_tool(self, manifest_path):
        return subprocess.run(
            [sys.executable, str(TOOL), str(manifest_path), "500"],
            check=False,
            capture_output=True,
            text=True,
        )

    def test_passing_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "manifest.json"
            manifest.write_text(
                json.dumps(build_manifest()),
                encoding="utf-8",
            )
            result = self.run_tool(manifest)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("domain derivative rule sets: proxy@cn=600", result.stdout)

    def test_aggregate_too_small(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "manifest.json"
            manifest.write_text(
                json.dumps(build_manifest(aggregate_rules=10)),
                encoding="utf-8",
            )
            result = self.run_tool(manifest)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("proxy@cn rules too low", result.stderr)

    def test_missing_required_rule_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "manifest.json"
            manifest.write_text(
                json.dumps(build_manifest(required=False)),
                encoding="utf-8",
            )
            result = self.run_tool(manifest)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("missing required derivative rule sets", result.stderr)

    def test_invalid_proxy_cn_classification(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "manifest.json"
            manifest.write_text(
                json.dumps(build_manifest(valid_attr=False)),
                encoding="utf-8",
            )
            result = self.run_tool(manifest)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("proxy@cn must be a cn attribute derivative of proxy", result.stderr)

    def test_category_cn_derivative_validated_when_category_published(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "manifest.json"
            data = build_manifest()
            data["lists"].append({"name": "apple", "kind": "base", "rules": 100})
            manifest.write_text(json.dumps(data), encoding="utf-8")
            result = self.run_tool(manifest)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("apple@cn derivative is missing", result.stderr)

            data["lists"].append({"name": "apple@cn", "kind": "attr", "base": "apple", "attr": "cn", "rules": 10})
            manifest.write_text(json.dumps(data), encoding="utf-8")
            ok = self.run_tool(manifest)
            self.assertEqual(ok.returncode, 0, ok.stderr)


if __name__ == "__main__":
    unittest.main()
