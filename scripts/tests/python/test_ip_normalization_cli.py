"""Black-box CLI tests for scripts/tools/normalize-ip-rules.py.

Ported from the former scripts/tests/test-ip-normalization.sh.
"""

import gzip
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _paths

TOOL = _paths.TOOLS_DIR / "normalize-ip-rules.py"

SINGBOX_JSON_TEMPLATE = '{{"version":5,"rules":[{{"ip_cidr":[{cidrs}]}}]}}'


def _tool_env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("SINGBOX_RULE_SET_VERSION", None)
    return env


def run_tool(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), *(str(a) for a in args)],
        capture_output=True,
        text=True,
        check=False,
        env=_tool_env(),
    )


def singbox_json(*cidrs: str) -> str:
    return SINGBOX_JSON_TEMPLATE.format(cidrs=",".join(f'"{c}"' for c in cidrs))


def egern_yaml(v4: str, v6: str) -> str:
    return f"no_resolve: true\n\nip_cidr_set:\n  - '{v4}'\n\nip_cidr6_set:\n  - '{v6}'"


class _CliTestCase(unittest.TestCase):
    tmp: Path

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp = Path(self._tmpdir.name)

    def write(self, name: str, content: str) -> Path:
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def write_gz(self, name: str, content: str) -> Path:
        path = self.tmp / name
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            fh.write(content)
        return path

    def ok(self, *args: str | Path) -> subprocess.CompletedProcess[str]:
        result = run_tool(*args)
        self.assertEqual(result.returncode, 0, f"tool failed: {args}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}")
        return result

    def fails(self, *args: str | Path) -> subprocess.CompletedProcess[str]:
        result = run_tool(*args)
        self.assertNotEqual(result.returncode, 0, f"tool unexpectedly succeeded: {args}\nstdout:\n{result.stdout}")
        return result

    def assertContent(self, path: Path, expected: str) -> None:
        # Mirrors bash `$(cat file)`, which strips trailing newlines.
        self.assertTrue(path.is_file(), f"missing file: {path}")
        self.assertEqual(path.read_text(encoding="utf-8").rstrip("\n"), expected, f"unexpected content in {path}")

    def assertEmptyFile(self, path: Path) -> None:
        self.assertEqual(path.stat().st_size, 0, f"expected zero-byte file: {path}")

    # Ports of the scripts/tests/lib/test-helpers.sh wrappers.
    def normalize_ip_rule_source(self, source: Path, surge_out: Path, plain_out: Path) -> subprocess.CompletedProcess[str]:
        result = run_tool("custom-source", source, plain_out)
        if result.returncode != 0:
            return result
        return run_tool("render-classical", "surge", plain_out, surge_out)

    def normalize_ip_surge_list_to_plain(self, source: Path, plain_out: Path) -> None:
        values: list[str] = []
        for line in source.read_text(encoding="utf-8").splitlines():
            if re.match(r"^\s*(#|$)", line):
                continue
            fields = line.split(",")
            if fields[0] in ("IP-CIDR", "IP-CIDR6") and len(fields) > 1:
                value = fields[1].strip()
                if value:
                    values.append(value)
        raw = Path(f"{plain_out}.raw")
        raw.write_text("".join(f"{v}\n" for v in values), encoding="utf-8")
        self.ok("single", "text", raw, plain_out)
        raw.unlink()


class TextNormalizationTest(_CliTestCase):
    def test_single_text_dedupes_and_drops_comments(self) -> None:
        mixed = self.write("mixed.txt", "192.168.1.0/24\n192.168.1.0/24\n2001:db8::/32\n# comment\n")
        self.ok("single", "text", mixed, self.tmp / "mixed.out")
        self.assertContent(self.tmp / "mixed.out", "192.168.1.0/24\n2001:db8::/32")

    def test_single_text_rejects_host_bits_and_too_short_prefixes(self) -> None:
        for bad_line in ("192.168.1.1/24", "2001:db8::1/32", "1.0.0.0/7", "2000::/15"):
            with self.subTest(bad_line=bad_line):
                bad = self.write("strict-bad.txt", f"{bad_line}\n")
                self.fails("single", "text", bad, self.tmp / "strict-bad.out")

    def test_merge_collapses_overlaps(self) -> None:
        a = self.write("merge-a.txt", "10.0.0.0/8\n192.168.1.0/24\n2001:db8::/32\n")
        b = self.write("merge-b.txt", "10.1.0.0/16\n192.168.2.0/24\n2001:db8:1::/48\n")
        self.ok("merge", self.tmp / "merged.out", a, b)
        self.assertContent(self.tmp / "merged.out", "10.0.0.0/8\n192.168.1.0/24\n192.168.2.0/24\n2001:db8::/32")

    def test_merge_collapses_adjacent(self) -> None:
        a = self.write("adjacent-a.txt", "192.0.2.0/25\n2001:db8::/33\n")
        b = self.write("adjacent-b.txt", "192.0.2.128/25\n2001:db8:8000::/33\n")
        self.ok("merge", self.tmp / "adjacent-merged.out", a, b)
        self.assertContent(self.tmp / "adjacent-merged.out", "192.0.2.0/24\n2001:db8::/32")

    def test_invalid_text_line_reports_entry(self) -> None:
        src = self.write("invalid-text.txt", "192.0.2.0/24\nnot-a-cidr\n")
        result = self.fails("single", "text", src, self.tmp / "invalid-text.out")
        self.assertIn("invalid CIDR entry: not-a-cidr", result.stderr)

    def test_comment_only_input_yields_zero_byte_output(self) -> None:
        src = self.write("empty.txt", "# comment only\n")
        self.ok("single", "text", src, self.tmp / "empty.out")
        self.assertEmptyFile(self.tmp / "empty.out")

    def test_single_failure_preserves_existing_output(self) -> None:
        out = self.write("atomic-single.out", "preserved single output\n")
        bad = self.write("invalid-text.cidr", "not-a-cidr\n")
        self.fails("single", "text", bad, out)
        self.assertContent(out, "preserved single output")

    def test_batch_failure_is_atomic_and_leaves_no_temp_files(self) -> None:
        mixed = self.write("mixed.txt", "192.168.1.0/24\n192.168.1.0/24\n2001:db8::/32\n# comment\n")
        bad = self.write("invalid-text.cidr", "not-a-cidr\n")
        one = self.write("atomic-batch-one.out", "preserved batch one\n")
        two = self.write("atomic-batch-two.out", "preserved batch two\n")
        tasks = [
            {"source_type": "text", "input_file": str(mixed), "output_file": str(one)},
            {"source_type": "text", "input_file": str(bad), "output_file": str(two)},
        ]
        batch = self.write("atomic-batch.json", json.dumps(tasks))
        self.fails("batch", batch)
        self.assertContent(one, "preserved batch one")
        self.assertContent(two, "preserved batch two")
        leftovers = [p.name for p in self.tmp.iterdir() if p.is_file() and p.name.startswith(".") and p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [], "atomic normalization left temporary files")


class CustomSourceAndRenderTest(_CliTestCase):
    def _custom_plain(self) -> Path:
        src = self.write("custom-source.list", "IP-CIDR,192.168.1.0/24\nIP-CIDR6,2001:db8::/32\n# comment\n")
        plain = self.tmp / "custom-source.plain"
        result = self.normalize_ip_rule_source(src, self.tmp / "custom-source.surge", plain)
        self.assertEqual(result.returncode, 0, result.stderr)
        return plain

    def test_custom_source_normalizes_and_renders_surge(self) -> None:
        plain = self._custom_plain()
        self.assertContent(plain, "192.168.1.0/24\n2001:db8::/32")
        self.assertContent(
            self.tmp / "custom-source.surge",
            "IP-CIDR,192.168.1.0/24,no-resolve\nIP-CIDR6,2001:db8::/32,no-resolve",
        )

    def test_custom_source_rejects_noncanonical_cidr(self) -> None:
        src = self.write("noncanonical-custom.list", "IP-CIDR,192.168.1.1/24\n")
        result = self.normalize_ip_rule_source(
            src, self.tmp / "noncanonical-custom.surge", self.tmp / "noncanonical-custom.plain"
        )
        self.assertNotEqual(result.returncode, 0, "custom IP normalizer should reject non-canonical CIDR")
        self.assertIn("CIDR must be canonical; use 192.168.1.0/24", result.stderr)

    def test_render_egern(self) -> None:
        plain = self._custom_plain()
        out = self.tmp / "custom-source.egern.yaml"
        self.ok("render-egern", plain, out)
        self.assertContent(out, egern_yaml("192.168.1.0/24", "2001:db8::/32"))

    def test_render_classical_quanx_requires_policy_tag(self) -> None:
        plain = self._custom_plain()
        out = self.tmp / "custom-source.quanx"
        self.ok("render-classical", "quanx", plain, out, "--policy-tag", "custom")
        self.assertContent(out, "IP-CIDR,192.168.1.0/24,custom\nIP6-CIDR,2001:db8::/32,custom")
        self.fails("render-classical", "quanx", plain, self.tmp / "custom-source-missing-tag.quanx")

    def test_surge_list_to_plain(self) -> None:
        src = self.write(
            "surge-source.list",
            "IP-CIDR,10.1.0.0/16,no-resolve\nIP-CIDR,10.0.0.0/8,no-resolve\nIP-CIDR6,2001:db8::/32,no-resolve\n",
        )
        plain = self.tmp / "surge-source.plain"
        self.normalize_ip_surge_list_to_plain(src, plain)
        self.assertContent(plain, "10.0.0.0/8\n2001:db8::/32")

    def test_singbox_json_normalizes_host_bits(self) -> None:
        src = self.write("singbox-source.txt", "192.168.1.1/24\n192.168.1.0/24\n2001:db8::1/32\n")
        out = self.tmp / "singbox.json"
        self.ok("singbox-json", src, out)
        self.assertContent(out, singbox_json("192.168.1.0/24", "2001:db8::/32"))


IPTOASN_V4 = (
    "167904256\t167904511\t15169\tUS\tGoogle\n"
    "167904512\t167904767\t15169\tUS\tGoogle\n"
    "167904768\t167905023\t139070\tUS\tGoogle\n"
    "167905024\t167905279\t714\tUS\tApple\n"
    "2822033664\t2822033919\t62041\tNL\tTelegram\n"
)


class IptoasnMultiAndExcludeTest(_CliTestCase):
    def test_multi_group_from_gzip_v4(self) -> None:
        gz = self.write_gz("iptoasn-v4.tsv.gz", IPTOASN_V4)
        pattern = str(self.tmp / "{name}_asn.cidr.txt")
        self.ok("iptoasn-tsv-multi", gz, pattern, "google=15169,139070", "apple=714", "telegram=62041")
        self.assertContent(self.tmp / "google_asn.cidr.txt", "10.2.4.0/23\n10.2.6.0/24")
        self.assertContent(self.tmp / "apple_asn.cidr.txt", "10.2.7.0/24")
        self.assertContent(self.tmp / "telegram_asn.cidr.txt", "168.52.209.0/24")

        # A group without matches must overwrite the previous output with an empty file.
        empty = self.write("iptoasn-empty.tsv", "167904256\t167904511\t99999\tUS\tOther\n")
        self.ok("iptoasn-tsv-multi", empty, pattern, "google=15169")
        self.assertEmptyFile(self.tmp / "google_asn.cidr.txt")

    def test_multi_group_v6(self) -> None:
        v6 = self.write(
            "iptoasn-v6.tsv",
            "2001:db8::\t2001:db8::00ff\t62041\tNL\tTelegram\n2001:db8:1::\t2001:db8:1::ffff\t714\tUS\tApple\n",
        )
        self.ok("iptoasn-tsv-multi", v6, self.tmp / "{name}_asn_v6.cidr.txt", "apple=714,6185", "telegram=62041")
        self.assertContent(self.tmp / "apple_asn_v6.cidr.txt", "2001:db8:1::/112")
        self.assertContent(self.tmp / "telegram_asn_v6.cidr.txt", "2001:db8::/120")

    def test_invalid_group_specs_and_rows_fail(self) -> None:
        v4 = self.write("iptoasn-v4.tsv", IPTOASN_V4)
        bad_pattern = self.tmp / "{name}_bad.cidr.txt"
        self.fails("iptoasn-tsv-multi", v4, bad_pattern, "google=15169", "google=714")
        self.fails("iptoasn-tsv-multi", v4, bad_pattern, "google=")
        malformed = self.write("iptoasn-malformed.tsv", "not-a-valid-row\n")
        result = self.fails("iptoasn-tsv-multi", malformed, bad_pattern, "google=15169")
        self.assertIn("malformed iptoasn row", result.stderr)

    def test_exclude_asns(self) -> None:
        registry = self.write("exclude-registry.txt", "198.51.100.0/23\n203.0.113.0/24\n2001:db8:10::/47\n")
        snap_v4 = self.write_gz(
            "exclude-snap-v4.tsv.gz",
            "3325256704\t3325256959\t132203\tCN\tTENCENT-NET-AP-CN\n"
            "3405803776\t3405803903\t45102\tCN\tALIBABA-CN-NET\n"
            "3405803904\t3405804031\t4134\tCN\tCHINANET-BACKBONE\n",
        )
        snap_v6 = self.write(
            "exclude-snap-v6.tsv",
            "2001:db8:10::\t2001:db8:10:ffff:ffff:ffff:ffff:ffff\t132203\tCN\tTENCENT-NET-AP-CN\n"
            "2001:db8:11::\t2001:db8:11:ffff:ffff:ffff:ffff:ffff\t4134\tCN\tCHINANET-BACKBONE\n",
        )
        out = self.tmp / "exclude-filtered.cidr.txt"
        self.ok(
            "exclude-asns", out, "--asns", "45102,132203", "--snapshots", snap_v4, snap_v6, "--inputs", registry
        )
        self.assertContent(out, "198.51.101.0/24\n203.0.113.128/25\n2001:db8:11::/48")


PROCESS_CONFIG = {
    "asn_groups": {"apple": [714], "google": [15169]},
    "asn_discovery": {
        "apple": {"include": ["^APPLE-AS"], "exclude": ["HOSTMYAPPLE"]},
        "google": {"include": ["^GOOGLE-AS"], "exclude": []},
    },
    "cn_exclude_registry_asns": [132203],
    "ip": {
        "iptoasn-ipv4": {
            "health": {"family": "ipv4", "min_entries": 4, "min_raw_bytes": 10, "requirement": "required"}
        },
        "iptoasn-ipv6": {
            "health": {"family": "ipv6", "min_entries": 2, "min_raw_bytes": 10, "requirement": "required"}
        },
    },
}

PROC_V4 = (
    "3325256704\t3325256959\t132203\tCN\tTENCENT-NET-AP-CN\n"
    "3405803776\t3405804031\t714\tUS\tAPPLE-AS1\n"
    "3405804032\t3405804287\t6185\tUS\tAPPLE-AS2\n"
    "167904256\t167904511\t15169\tUS\tGOOGLE-AS\n"
)
PROC_V6 = (
    "2001:db8:10::\t2001:db8:10:ffff:ffff:ffff:ffff:ffff\t132203\tCN\tTENCENT-NET-AP-CN\n"
    "2001:db8:20::\t2001:db8:20:ffff:ffff:ffff:ffff:ffff\t714\tUS\tAPPLE-AS1\n"
    "2001:db8:30::\t2001:db8:30:ffff:ffff:ffff:ffff:ffff\t15169\tUS\tGOOGLE-AS\n"
)


class ProcessIptoasnTest(_CliTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.config = self.write("process-upstreams.json", json.dumps(PROCESS_CONFIG, indent=2))
        self.official = self.write("proc-off.cidr.txt", "198.51.100.0/25\n")

    def _process(self) -> subprocess.CompletedProcess[str]:
        v4 = self.write_gz("proc-v4.tsv.gz", PROC_V4)
        v6 = self.write("proc-v6.tsv", PROC_V6)
        # Non-official CN includes the AS132203 range plus normal CN, and half of
        # Apple's 203.0.113.0/24 to verify CN subtraction from service ASN groups.
        non_official = self.write("proc-non-off.cidr.txt", "198.51.100.0/23\n203.0.113.0/25\n2001:db8:10::/47\n")
        groups = self.tmp / "proc-groups"
        groups.mkdir()
        return self.ok(
            "process-iptoasn",
            "--config", self.config,
            "--snapshots", f"iptoasn-ipv4={v4}", f"iptoasn-ipv6={v6}",
            "--non-official-cn", non_official,
            "--official-cn", self.official,
            "--cn-output", groups / "cn.cidr.txt",
            "--effective-asn-output", self.tmp / "proc-effective.json",
            "--group-output-dir", groups,
        )  # fmt: skip

    def _process_failing_snapshot(self, label: str, snapshot: Path) -> None:
        self.fails(
            "process-iptoasn",
            "--config", self.config,
            "--snapshots", f"iptoasn-ipv4={snapshot}",
            "--official-cn", self.official,
            "--cn-output", self.tmp / f"proc-{label}-cn.cidr.txt",
            "--effective-asn-output", self.tmp / f"proc-{label}-eff.json",
            "--group-output-dir", self.tmp / f"proc-{label}-groups",
        )  # fmt: skip

    def test_process_outputs_logs_groups_and_effective_json(self) -> None:
        stdout = self._process().stdout
        self.assertIn("iptoasn snapshot health gate: iptoasn-ipv4 lines=4/4", stdout)
        self.assertIn("::warning::ASN discovery candidate for apple: AS6185 APPLE-AS2", stdout)
        self.assertIn("asn groups effective: apple seed=1 discovered=0 effective=1", stdout)

        groups = self.tmp / "proc-groups"
        self.assertContent(groups / "cn.cidr.txt", "198.51.101.0/24\n203.0.113.0/25\n2001:db8:11::/48")
        # Apple seed AS714 minus CN 203.0.113.0/25; candidate AS6185 is report-only.
        self.assertContent(groups / "apple.cidr.txt", "203.0.113.128/25\n2001:db8:20::/48")
        self.assertContent(groups / "google.cidr.txt", "10.2.4.0/24\n2001:db8:30::/48")

        data = json.loads((self.tmp / "proc-effective.json").read_text(encoding="utf-8"))
        self.assertEqual(
            data["groups"]["apple"], {"seed": [714], "discovered": [], "candidates": [6185], "effective": [714]}
        )
        self.assertEqual(
            data["groups"]["google"], {"seed": [15169], "discovered": [], "candidates": [], "effective": [15169]}
        )

    def test_health_gate_rejects_truncated_snapshot(self) -> None:
        short = self.write("proc-v4-short.tsv", PROC_V4.splitlines(keepends=True)[0])
        self._process_failing_snapshot("short", short)

    def test_rejects_family_mismatch_in_snapshot(self) -> None:
        badfam = self.write(
            "proc-v4-badfam.tsv",
            "2001:db8:20::\t2001:db8:20:ffff:ffff:ffff:ffff:ffff\t714\tUS\tAPPLE-AS1\n"
            "167904256\t167904511\t15169\tUS\tGOOGLE-AS\n"
            "167904512\t167904767\t15169\tUS\tGOOGLE-AS\n"
            "167904768\t167905023\t15169\tUS\tGOOGLE-AS\n",
        )
        self._process_failing_snapshot("badfam", badfam)

    def test_render_dir_from_process_groups(self) -> None:
        self._process()
        t = self.tmp
        self.ok(
            "render-dir",
            t / "proc-groups",
            t / "render-canonical",
            t / "render-surge",
            t / "render-quanx",
            t / "render-egern",
            "--binary-input-dir",
            t / "render-bin",
            "--names",
            "apple",
            "google",
        )
        self.assertContent(t / "render-canonical/google.list", "IP-CIDR,10.2.4.0/24\nIP-CIDR6,2001:db8:30::/48")
        self.assertContent(
            t / "render-surge/google.list",
            "IP-CIDR,10.2.4.0/24,no-resolve\nIP-CIDR6,2001:db8:30::/48,no-resolve",
        )
        self.assertContent(
            t / "render-quanx/google.list", "IP-CIDR,10.2.4.0/24,google\nIP6-CIDR,2001:db8:30::/48,google"
        )
        self.assertContent(t / "render-egern/google.yaml", egern_yaml("10.2.4.0/24", "2001:db8:30::/48"))
        self.assertContent(t / "render-bin/google.txt", "10.2.4.0/24\n2001:db8:30::/48")
        self.assertContent(t / "render-bin/google.json", singbox_json("10.2.4.0/24", "2001:db8:30::/48"))


class CustomDirAndGoogleTest(_CliTestCase):
    def test_custom_dir_renders_all_targets(self) -> None:
        t = self.tmp
        self.write(
            "custom-src/myip.list", "IP-CIDR,192.0.2.0/25\nIP-CIDR,192.0.2.128/25\nIP-CIDR6,2001:db8::/32\n"
        )
        result = self.ok(
            "custom-dir", t / "custom-src", t / "custom-canonical", t / "custom-stage", t / "custom-tmp",
            "--binary-inputs",
        )  # fmt: skip
        self.assertEqual(result.stdout.rstrip("\n"), "Building IP rules for myip: 2 CIDRs (IPv4=1, IPv6=1)")
        self.assertContent(t / "custom-canonical/myip.list", "IP-CIDR,192.0.2.0/24\nIP-CIDR6,2001:db8::/32")
        self.assertContent(
            t / "custom-stage/surge/myip.list",
            "IP-CIDR,192.0.2.0/24,no-resolve\nIP-CIDR6,2001:db8::/32,no-resolve",
        )
        self.assertContent(t / "custom-stage/quanx/myip.list", "IP-CIDR,192.0.2.0/24,myip\nIP6-CIDR,2001:db8::/32,myip")
        self.assertContent(t / "custom-stage/egern/myip.yaml", egern_yaml("192.0.2.0/24", "2001:db8::/32"))
        self.assertContent(t / "custom-tmp/myip.txt", "192.0.2.0/24\n2001:db8::/32")
        self.assertContent(t / "custom-tmp/myip.json", singbox_json("192.0.2.0/24", "2001:db8::/32"))

    def test_google_ipranges_json_and_subtract(self) -> None:
        t = self.tmp
        goog = self.write(
            "goog.json",
            json.dumps(
                {
                    "prefixes": [
                        {"ipv4Prefix": "8.8.8.0/24"},
                        {"ipv4Prefix": "34.0.0.0/16"},
                        {"ipv6Prefix": "2001:4860::/32"},
                        {"ipv6Prefix": "2600:1900::/32"},
                    ]
                }
            ),
        )
        cloud = self.write(
            "cloud.json",
            json.dumps({"prefixes": [{"ipv4Prefix": "34.0.0.0/16"}, {"ipv6Prefix": "2600:1900::/32"}]}),
        )
        self.ok("single", "google-ipranges-json", goog, t / "goog.cidr.txt")
        self.ok("single", "google-ipranges-json", cloud, t / "cloud.cidr.txt")
        self.assertContent(t / "goog.cidr.txt", "8.8.8.0/24\n34.0.0.0/16\n2001:4860::/32\n2600:1900::/32")

        cn_sub = self.write("cn-sub.cidr.txt", "8.8.8.128/25\n")
        self.ok(
            "subtract", t / "google-fp.cidr.txt",
            "--base", t / "goog.cidr.txt",
            "--exclude", t / "cloud.cidr.txt", cn_sub,
        )  # fmt: skip
        self.assertContent(t / "google-fp.cidr.txt", "8.8.8.0/25\n2001:4860::/32")

    def test_google_ipranges_json_rejects_invalid_prefix(self) -> None:
        bad = self.write("bad-goog.json", '{"prefixes":[{"ipv4Prefix":"not-a-cidr"}]}\n')
        self.fails("single", "google-ipranges-json", bad, self.tmp / "bad-goog.out")


if __name__ == "__main__":
    unittest.main()
