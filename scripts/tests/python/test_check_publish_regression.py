import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _paths
from artifact_stats import MRS_MAGIC, check_mrs_magic, count_entries, count_ip_entries

SPEC = importlib.util.spec_from_file_location(
    "check_publish_regression",
    _paths.TOOLS_DIR / "check-publish-regression.py",
)
assert SPEC is not None and SPEC.loader is not None
reg_mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reg_mod)

TOOL = _paths.TOOLS_DIR / "check-publish-regression.py"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def _create_repo_with_origin_branches(base: Path, domain_lines: int) -> tuple[Path, Path]:
    remote = base / "remote.git"
    seed = base / "seed"
    repo = base / "repo"
    artifacts = base / "artifacts"

    subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
    subprocess.run(["git", "init", "-q", str(seed)], check=True)
    _git(seed, "config", "user.name", "test")
    _git(seed, "config", "user.email", "test@example.com")
    _git(seed, "remote", "add", "origin", str(remote))

    for branch, ext in (("surge", "list"), ("egern", "yaml"), ("sing-box", "srs")):
        _git(seed, "checkout", "--orphan", branch)
        for p in list(seed.iterdir()):
            if p.name == ".git":
                continue
            if p.is_dir():
                for sub in sorted(p.rglob("*"), reverse=True):
                    if sub.is_file():
                        sub.unlink()
                    else:
                        sub.rmdir()
                p.rmdir()
            else:
                p.unlink()
        (seed / "domain").mkdir()
        (seed / "ip").mkdir()
        if ext == "list":
            content = "\n".join(f"DOMAIN-SUFFIX,d{i}.example" for i in range(domain_lines)) + "\n"
            ip_content = "IP-CIDR,1.1.1.0/24,no-resolve\n"
        elif ext == "yaml":
            content = "domain_suffix_set:\n" + "\n".join(f"  - 'd{i}.example'" for i in range(domain_lines)) + "\n"
            ip_content = "no_resolve: true\nip_cidr_set:\n  - '1.1.1.0/24'\n"
        else:
            content = "srs-dom"
            ip_content = "srs-ip"
        (seed / "domain" / f"sample.{ext}").write_text(content, encoding="utf-8")
        (seed / "ip" / f"sample.{ext}").write_text(ip_content, encoding="utf-8")
        _git(seed, "add", "domain", "ip")
        _git(seed, "commit", "-m", f"seed {branch}")
        _git(seed, "push", "origin", branch)

    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*")

    for plat, ext in (("surge", "list"), ("egern", "yaml"), ("sing-box", "srs")):
        (artifacts / "domain" / plat).mkdir(parents=True)
        (artifacts / "ip" / plat).mkdir(parents=True)
        if ext == "list":
            content = "\n".join(f"DOMAIN-SUFFIX,d{i}.example" for i in range(domain_lines)) + "\n"
            ip_content = "IP-CIDR,1.1.1.0/24,no-resolve\n"
        elif ext == "yaml":
            content = "domain_suffix_set:\n" + "\n".join(f"  - 'd{i}.example'" for i in range(domain_lines)) + "\n"
            ip_content = "no_resolve: true\nip_cidr_set:\n  - '1.1.1.0/24'\n"
        else:
            content = "srs-dom"
            ip_content = "srs-ip"
        (artifacts / "domain" / plat / f"sample.{ext}").write_text(content, encoding="utf-8")
        (artifacts / "ip" / plat / f"sample.{ext}").write_text(ip_content, encoding="utf-8")

    return repo, artifacts


class ArtifactStatsAndRegressionTest(unittest.TestCase):
    def test_artifact_stats_counts_and_mrs_magic(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lst = root / "sample.list"
            lst.write_text("# comment\n\nIP-CIDR,1.1.1.0/24,no-resolve\nIP-CIDR6,2606::/32,no-resolve\n", encoding="utf-8")
            self.assertEqual(count_entries(lst), 2)
            self.assertEqual(count_ip_entries(lst), (1, 1))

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

    def test_regression_passes_when_counts_hold(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, artifacts = _create_repo_with_origin_branches(Path(tmp), 40)
            errors, checked = reg_mod.check_publish_regression(repo, artifacts)
            self.assertEqual(errors, [])
            self.assertEqual(checked, 3)

    def test_regression_detects_drop_and_missing_file_and_allows_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, artifacts = _create_repo_with_origin_branches(Path(tmp), 40)
            # Drop surge sample from 40 -> 10 (-75%) and remove sing-box sample
            (artifacts / "domain" / "surge" / "sample.list").write_text(
                "\n".join(f"DOMAIN-SUFFIX,d{i}.example" for i in range(10)) + "\n",
                encoding="utf-8",
            )
            (artifacts / "domain" / "sing-box" / "sample.srs").unlink()

            errors, _ = reg_mod.check_publish_regression(repo, artifacts)
            self.assertEqual(len(errors), 2)
            self.assertTrue(any("dropped from 40 to 10" in e for e in errors))
            self.assertTrue(any("missing previously published file domain/sample.srs" in e for e in errors))

            env = {**os.environ, "RULES_ALLOW_REGRESSION": "1"}
            proc = subprocess.run(
                [sys.executable, str(TOOL), "--repo", str(repo), "--artifacts", str(artifacts)],
                env=env,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0)
            self.assertIn("::warning::", proc.stderr)


if __name__ == "__main__":
    unittest.main()
