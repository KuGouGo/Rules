"""Black-box CLI tests for domain rule parsing/export (ported from test-domain-parsing.sh)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _paths
from domain_rules import parse_classical_domain_file

ROOT = _paths.TOOLS_DIR.parents[1]
EXPORT_TOOL = _paths.TOOLS_DIR / "export-domain-rules.py"
AUDIT_TOOL = _paths.TOOLS_DIR / "audit-dlc-data.py"
FIXTURE_ROOT = ROOT / "scripts" / "tests" / "fixtures" / "domain"


def tool_env(**overrides: str) -> dict[str, str]:
    """Inherit the environment but drop SINGBOX_RULE_SET_VERSION so tool defaults apply unless overridden."""
    env = dict(os.environ)
    env.pop("SINGBOX_RULE_SET_VERSION", None)
    env.update(overrides)
    return env


def run_tool(tool: Path, *args: str | Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(tool), *(str(arg) for arg in args)],
        capture_output=True,
        text=True,
        check=False,
        env=env if env is not None else tool_env(),
    )


class DomainCliTestCase(unittest.TestCase):
    """Shared temp-dir and assertion helpers."""

    tmp: Path

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def write(self, rel: str, text: str) -> Path:
        path = self.tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_ok(self, tool: Path, *args: str | Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        proc = run_tool(tool, *args, env=env)
        self.assertEqual(proc.returncode, 0, f"{tool.name} {args} failed:\n{proc.stdout}\n{proc.stderr}")
        return proc

    def export(self, *args: str | Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return self.run_ok(EXPORT_TOOL, *args, env=env)

    def run_fails(self, tool: Path, *args: str | Path) -> subprocess.CompletedProcess[str]:
        proc = run_tool(tool, *args)
        self.assertNotEqual(proc.returncode, 0, f"{tool.name} {args} unexpectedly succeeded:\n{proc.stdout}\n{proc.stderr}")
        return proc

    def assertFileContent(self, actual: Path, expected: str, label: str) -> None:
        """Exact byte comparison (equivalent of `diff -u`)."""
        self.assertTrue(actual.is_file(), f"{label}: missing {actual}")
        self.assertEqual(actual.read_text(encoding="utf-8"), expected, label)

    def assertSameFile(self, actual: Path, expected: Path, label: str) -> None:
        self.assertFileContent(actual, expected.read_text(encoding="utf-8"), label)

    def assertSameText(self, actual: Path, expected: Path, label: str) -> None:
        """Comparison ignoring trailing newlines (equivalent of comparing `$(cat file)`)."""
        self.assertTrue(actual.is_file(), f"{label}: missing {actual}")
        self.assertEqual(actual.read_text(encoding="utf-8").rstrip("\n"), expected.read_text(encoding="utf-8").rstrip("\n"), label)

    def assertAbsent(self, path: Path, label: str) -> None:
        self.assertFalse(path.exists(), f"{label}: unexpected file exists: {path}")

    def assertNonEmpty(self, path: Path) -> None:
        self.assertTrue(path.is_file() and path.stat().st_size > 0, f"expected non-empty file: {path}")

    def assertHasLine(self, text_or_path: str | Path, line: str, label: str = "") -> None:
        """Whole-line fixed-string match (equivalent of `grep -Fx`)."""
        text = text_or_path.read_text(encoding="utf-8") if isinstance(text_or_path, Path) else text_or_path
        self.assertIn(line, text.splitlines(), f"{label or 'missing line'}: {line!r}\n{text}")


class ShellLibTest(DomainCliTestCase):
    def run_detect_compile_jobs(self, jobs: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", "-c", 'source scripts/lib/rules.sh; detect_compile_jobs'],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "ROOT": str(ROOT), "RULES_COMPILE_JOBS": jobs},
        )

    def test_compile_jobs_override_validation(self) -> None:
        proc = self.run_detect_compile_jobs("2")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "2", "RULES_COMPILE_JOBS override is honored")

        proc = self.run_detect_compile_jobs("0")
        self.assertNotEqual(proc.returncode, 0, "RULES_COMPILE_JOBS=0 should fail")
        self.assertHasLine(proc.stderr, "RULES_COMPILE_JOBS must be a positive integer", "missing RULES_COMPILE_JOBS validation message")


class ExportParsingTest(DomainCliTestCase):
    def test_export_alias_prefixes(self) -> None:
        self.write(
            "data/a",
            r"""domain-suffix:Example.COM.
domain_suffix:foo.com
suffix:bar.com
domain-full:Api.Example.com.
domain-keyword:YouTube
domain-regex:^Foo\\.
regex:^bar$
example.org
""",
        )
        self.export("export", self.tmp / "data", self.tmp / "out")
        self.assertFileContent(
            self.tmp / "out/a.list",
            r"""DOMAIN-SUFFIX,example.com
DOMAIN-SUFFIX,foo.com
DOMAIN-SUFFIX,bar.com
DOMAIN-KEYWORD,youtube
DOMAIN-REGEX,^Foo\\.
DOMAIN-REGEX,^bar$
DOMAIN-SUFFIX,example.org
""",
            "export supports domain prefix aliases",
        )

    def test_export_unknown_prefix_fails(self) -> None:
        self.write("data/b", "unknownprefix:example.com\n")
        (self.tmp / "out").mkdir()
        proc = self.run_fails(EXPORT_TOOL, "export", self.tmp / "data", self.tmp / "out")
        self.assertIn("unsupported rule prefix: unknownprefix", proc.stderr, "missing unknown-prefix error message")

    def test_upstream_single_label_suffix(self) -> None:
        self.write("data/brand-tld", "alibaba\n")
        self.export("export", self.tmp / "data", self.tmp / "out")
        surge = self.tmp / "brand-tld.surge.list"
        self.export("surge-list", self.tmp / "out/brand-tld.list", surge)
        self.assertHasLine(surge, "DOMAIN-SUFFIX,alibaba", "upstream brand TLD suffix was not rendered")

        _, errors = parse_classical_domain_file(self.tmp / "out/brand-tld.list")
        self.assertTrue(errors, errors)
        self.assertIn("too broad", errors[0])

    def test_classical_domain_fixture_outputs(self) -> None:
        name = "mixed"
        expected = FIXTURE_ROOT / "expected"
        normalized = self.tmp / f"{name}.normalized.list"
        outputs = {
            "surge": self.tmp / f"{name}.surge.list",
            "quanx": self.tmp / f"{name}.quanx.list",
            "egern": self.tmp / f"{name}.egern.yaml",
            "mihomo": self.tmp / f"{name}.mihomo.txt",
            "singbox": self.tmp / f"{name}.singbox.json",
        }
        self.export("normalize-classical", FIXTURE_ROOT / "input" / f"{name}.list", normalized)
        self.export("surge-list", normalized, outputs["surge"])
        self.export("quanx-list", normalized, outputs["quanx"], name)
        self.export("egern-yaml", normalized, outputs["egern"])
        self.export("mihomo-text", normalized, outputs["mihomo"])
        self.export("singbox-json", normalized, outputs["singbox"])

        self.assertSameFile(normalized, expected / f"{name}.normalized.list", "normalized domain fixture output is stable")
        self.assertSameFile(outputs["surge"], expected / f"{name}.surge.list", "surge domain fixture output is stable")
        self.assertSameFile(outputs["quanx"], expected / f"{name}.quanx.list", "quanx domain fixture output is stable")
        self.assertSameFile(outputs["egern"], expected / f"{name}.egern.yaml", "egern domain fixture output is stable")
        self.assertSameFile(outputs["mihomo"], expected / f"{name}.mihomo.txt", "mihomo domain text fixture output is stable")
        self.assertSameText(outputs["singbox"], expected / f"{name}.singbox.json", "sing-box domain json fixture output is stable")

    def test_batch_domain_dir_outputs(self) -> None:
        expected = FIXTURE_ROOT / "expected"
        batch = self.tmp / "batch"
        for sub in ("input", "surge", "quanx", "egern", "binary"):
            (batch / sub).mkdir(parents=True)
        (batch / "input/mixed.list").write_bytes((FIXTURE_ROOT / "input/mixed.list").read_bytes())
        self.write("batch/input/regex-only.list", "DOMAIN-REGEX,^regex-only-[0-9]+\\.example$\n")

        self.export("text-platform-dirs", batch / "input", batch / "surge", batch / "quanx", batch / "egern")
        self.export("binary-input-dir", batch / "input", batch / "binary")

        self.assertSameFile(batch / "surge/mixed.list", expected / "mixed.surge.list", "batch surge domain fixture output is stable")
        self.assertSameFile(batch / "quanx/mixed.list", expected / "mixed.quanx.list", "batch quanx domain fixture output is stable")
        self.assertSameFile(batch / "egern/mixed.yaml", expected / "mixed.egern.yaml", "batch egern domain fixture output is stable")
        self.assertAbsent(batch / "surge/regex-only.list", "Surge skips regex-only domain lists")
        self.assertAbsent(batch / "quanx/regex-only.list", "QuanX skips regex-only domain lists")
        self.assertHasLine(batch / "egern/regex-only.yaml", "domain_regex_set:", "Egern should keep regex-only domain lists")
        self.assertSameText(batch / "binary/mixed.json", expected / "mixed.singbox.json", "batch sing-box domain json fixture output is stable")
        self.assertSameFile(batch / "binary/mixed.mihomo.txt", expected / "mixed.mihomo.txt", "batch mihomo domain text fixture output is stable")

    def test_include_filter_semantics(self) -> None:
        self.write(
            "data/base",
            r"""domain:example.com @cn
domain:ads.example.com @cn @ads
full:exact.example.com @cn
keyword:cn-keyword @cn
regexp:^cn-regex\.example$ @cn
domain:global.example
""",
        )
        self.write("data/filtered", "include:base @cn @-ads\n")
        out = self.tmp / "out"
        self.export("export", self.tmp / "data", out)
        self.export("text-platform-dirs", out, self.tmp / "surge", self.tmp / "quanx", self.tmp / "egern")
        self.export("binary-input-dir", out, self.tmp / "binary")

        self.assertFileContent(
            out / "filtered.list",
            "DOMAIN-SUFFIX,example.com\nDOMAIN-KEYWORD,cn-keyword\nDOMAIN-REGEX,^cn-regex\\.example$\n",
            "include filters match required attrs, exclude blocked attrs, and preserve rule kinds",
        )
        self.assertFileContent(
            self.tmp / "surge/filtered.list",
            "DOMAIN-SUFFIX,example.com\nDOMAIN-KEYWORD,cn-keyword\nDOMAIN,cn-regex.example\n",
            "Surge renders supported include-filtered rule kinds",
        )
        self.assertFileContent(
            self.tmp / "binary/filtered.mihomo.txt",
            "+.example.com\ncn-regex.example\n",
            "mihomo keeps only supported include-filtered domain kinds",
        )
        self.assertHasLine(self.tmp / "egern/filtered.yaml", "domain_regex_set:", "Egern should render include-filtered regex rules")

        payload = json.loads((self.tmp / "binary/filtered.json").read_text(encoding="utf-8"))["rules"][0]
        self.assertEqual(payload["domain_suffix"], ["example.com"])
        self.assertNotIn("domain", payload)
        self.assertEqual(payload["domain_keyword"], ["cn-keyword"])
        self.assertEqual(payload["domain_regex"], [r"^cn-regex\.example$"])

    def test_domain_capability_summary(self) -> None:
        self.write("data/base", "domain:example.com\nkeyword:example-keyword\nregexp:^example-regex$\n")
        proc = self.export("export", self.tmp / "data", self.tmp / "out")
        for line in (
            "domain batch summary: mihomo skips unsupported rules in 1 list(s): DOMAIN-KEYWORD=1, DOMAIN-REGEX=1",
            "domain batch summary: surge skips unsupported rules in 1 list(s): DOMAIN-REGEX=1",
            "domain batch summary: quanx skips unsupported rules in 1 list(s): DOMAIN-REGEX=1",
        ):
            self.assertHasLine(proc.stderr, line, "missing capability summary")

    def test_mihomo_mrs_skip_summary(self) -> None:
        src = self.write(
            "mihomo_summary_in.list",
            "DOMAIN,exact.example.com\nDOMAIN-SUFFIX,example.org\nDOMAIN-KEYWORD,ignored-keyword\nDOMAIN-REGEX,^ignored$\n",
        )
        proc = self.export("mihomo-text", src, self.tmp / "mihomo_summary_out.txt")
        self.assertHasLine(
            proc.stderr,
            "mihomo mrs summary: mihomo_summary_in.list skips unsupported rules: DOMAIN-KEYWORD=1, DOMAIN-REGEX=1",
            "missing mihomo mrs skip summary",
        )
        self.assertHasLine(
            proc.stderr,
            "mihomo mrs warning: mihomo_summary_in.list skips 50% unsupported rules (threshold 30%)",
            "missing mihomo mrs skip warning",
        )

    def test_classical_comments_preserve_hash_values(self) -> None:
        src = self.write(
            "hash-values.list",
            "# full-line comment\n   # indented full-line comment\nDOMAIN-REGEX,^foo#bar$\nDOMAIN-KEYWORD,hash#value\n",
        )
        rules, errors = parse_classical_domain_file(src)
        self.assertFalse(errors, errors)
        self.assertEqual([rule.text for rule in rules], [r"DOMAIN-REGEX,^foo#bar$", "DOMAIN-KEYWORD,hash#value"])

    def test_mihomo_domain_text_generation(self) -> None:
        src = self.write(
            "mihomo_domain_in.list",
            r"""DOMAIN,exact.example.com
DOMAIN-SUFFIX,example.org
DOMAIN-REGEX,^[^.]+\.sub\.example\.org$
DOMAIN-REGEX,^(?:[^.]+\.)+onlysub\.example\.org$
DOMAIN-REGEX,^(?:[^.]+\.)*stun\.[^.]+\.[^.]+$
DOMAIN-KEYWORD,ignored-keyword
DOMAIN-REGEX,^ignored$
""",
        )
        out = self.tmp / "mihomo_domain_out.txt"
        self.export("mihomo-text", src, out)
        self.assertFileContent(
            out,
            "exact.example.com\n+.example.org\n*.sub.example.org\n.onlysub.example.org\n+.stun.*.*\n",
            "mihomo domain text keeps DOMAIN, DOMAIN-SUFFIX, and wildcard-compatible DOMAIN-REGEX entries",
        )

        keyword_only = self.write("mihomo_keyword_only.list", "DOMAIN-KEYWORD,only-keyword\nDOMAIN-REGEX,^only-regex$\n")
        keyword_out = self.tmp / "mihomo_keyword_only_out.txt"
        self.export("mihomo-text", keyword_only, keyword_out)
        self.assertFalse(
            keyword_out.exists() and keyword_out.stat().st_size > 0,
            "keyword/regex-only input should produce empty mihomo domain text",
        )


class RegionalPolicyTest(DomainCliTestCase):
    def test_suffix_compaction_keeps_attr_derivative(self) -> None:
        self.write(
            "data/base",
            "domain:example.com\nfull:exact.example.com @cn\nfull:deeper.example.com @!cn\ndomain:child.example.com\n",
        )
        out = self.tmp / "out"
        self.export("export", self.tmp / "data", out)
        self.assertFileContent(out / "base.list", "DOMAIN-SUFFIX,example.com\n", "base export drops suffix-covered rules")
        self.assertAbsent(out / "base@cn.list", "per-category @cn derivative is folded into the geographic partition")
        self.assertAbsent(out / "base@!cn.list", "per-category @!cn derivative is folded into the geographic partition")

    def test_export_preserves_upstream_order_and_cn_regex_policy(self) -> None:
        self.write(
            "data/base",
            r"""regexp:^cn-regex\.example$ @cn
keyword:cn-keyword @cn
domain:cn.example @cn
regexp:^not-cn-regex\.example$ @!cn
full:not-cn.example @!cn
""",
        )
        out = self.tmp / "out"
        self.export("export", self.tmp / "data", out)
        self.assertFileContent(
            out / "base.list",
            r"""DOMAIN-REGEX,^cn-regex\.example$
DOMAIN-KEYWORD,cn-keyword
DOMAIN-SUFFIX,cn.example
DOMAIN-REGEX,^not-cn-regex\.example$
DOMAIN,not-cn.example
""",
            "export preserves upstream order and regex in full list",
        )
        self.assertAbsent(out / "base@cn.list", "per-category @cn derivative is folded into the geographic partition")
        self.assertAbsent(out / "base@!cn.list", "per-category @!cn derivative is folded into the geographic partition")

    def test_attr_derivatives_merge_duplicate_rule_attrs(self) -> None:
        self.write(
            "data/base",
            "domain:shared.example @cn\ndomain:shared.example @custom\ndomain:shared.example @cn\ndomain:unique.example @cn\n",
        )
        out = self.tmp / "out"
        self.export("export", self.tmp / "data", out)
        self.assertFileContent(out / "base.list", "DOMAIN-SUFFIX,shared.example\nDOMAIN-SUFFIX,unique.example\n", "base output deduplicates repeated rules")
        self.assertAbsent(out / "base@cn.list", "per-category @cn derivative is folded into the geographic partition")
        self.assertAbsent(out / "base@custom.list", "non-regional attribute derivatives are not published")

    def test_regional_base_lists_apply_safe_attribute_policy(self) -> None:
        self.write(
            "data/shared",
            "domain:plain.example\ndomain:cn.example @cn\ndomain:not-cn.example @!cn\ndomain:ads.example @ads\ndomain:cn-ads.example @cn @ads\n",
        )
        self.write("data/cn", "include:shared\n")
        self.write("data/geolocation-cn", "include:shared @-ads\n")
        self.write("data/geolocation-!cn", "include:shared\ndomain:foreign-cn.example @cn\n")
        self.write("data/category-standalone-cn", "domain:standalone.example\n")
        out = self.tmp / "out"
        self.export("export", self.tmp / "data", out)

        cn_expected = "DOMAIN-SUFFIX,plain.example\nDOMAIN-SUFFIX,cn.example\n"
        self.assertFileContent(out / "cn.list", cn_expected, "cn excludes ads and !cn rules from its default output")
        self.assertFileContent(out / "geolocation-cn.list", cn_expected, "geolocation-cn excludes ads and !cn rules from its default output")
        self.assertFileContent(
            out / "geolocation-!cn.list",
            "DOMAIN-SUFFIX,not-cn.example\n",
            "geolocation-!cn excludes attributes and exact rules owned by geolocation-cn",
        )
        self.assertAbsent(out / "cn@ads.list", "ads derivatives are not published")
        self.assertAbsent(out / "cn@!cn.list", "per-category cn@!cn derivative is folded into geolocation-!cn")
        self.assertFileContent(
            out / "geolocation-!cn@cn.list",
            "DOMAIN-SUFFIX,foreign-cn.example\n",
            "geolocation-!cn@cn aggregate covers @cn rules not in the cn base list",
        )

        audit = self.run_ok(AUDIT_TOOL, self.tmp / "data")
        self.assertHasLine(audit.stdout, "DLC data audit passed", f"handled geographic root overlap should not warn\n{audit.stderr}")

    def test_publish_policy_prunes_geographic_children(self) -> None:
        data = {
            "cn-provider": "domain:cn-provider.example\n",
            "cn-selected": "domain:cn-selected.example\n",
            "foreign-common": "domain:foreign-common.example\n",
            "foreign-rare": "domain:foreign-rare.example\n",
            "standalone": "domain:standalone.example\n",
            "category-raw": "domain:renamed.example\n",
            "canonical-name": "domain:compat.example\n",
            "compat-name": "include:canonical-name\n",
            "cn": "include:cn-provider\ninclude:cn-selected\n",
            "geolocation-cn": "include:cn-provider\ninclude:cn-selected\n",
            "geolocation-!cn": "include:foreign-common\ninclude:foreign-rare\n",
        }
        for name, text in data.items():
            self.write(f"data/{name}", text)
        policy = self.write(
            "policy.json",
            json.dumps(
                {
                    "compatibility_replacements": {"compat-name": "canonical-name"},
                    "geographic_roots": ["geolocation-!cn"],
                    "geolocation_cn": ["cn-selected"],
                    "geolocation_not_cn": ["foreign-common"],
                    "output_renames": {"category-raw": "clean-name", "geolocation-!cn": "proxy"},
                    "schema_version": 6,
                    "standalone": ["canonical-name", "category-raw", "standalone"],
                },
                indent=2,
            ),
        )
        out = self.tmp / "out"
        self.export("export", self.tmp / "data", out, "--publish-policy", policy)

        for name in ("canonical-name", "clean-name", "cn", "cn-selected", "foreign-common", "proxy", "standalone"):
            self.assertNonEmpty(out / f"{name}.list")
        self.assertAbsent(out / "category-raw.list", "output_renames omits the raw upstream filename")
        self.assertAbsent(out / "geolocation-!cn.list", "output_renames omits the raw geolocation-!cn filename")
        self.assertAbsent(out / "cn-provider.list", "publish policy omits unselected geolocation-cn children")
        self.assertAbsent(out / "geolocation-cn.list", "common profile uses the smaller cn compatibility aggregate")
        self.assertAbsent(out / "compat-name.list", "common profile omits a validated compatibility alias")
        self.assertAbsent(out / "foreign-rare.list", "publish policy omits uncommon geolocation-!cn children")
        self.assertHasLine(out / "cn.list", "DOMAIN-SUFFIX,cn-provider.example", "pruned CN child rules must remain covered by cn")
        self.assertHasLine(out / "proxy.list", "DOMAIN-SUFFIX,foreign-rare.example", "pruned foreign child rules must remain in proxy")

        bad_policy = self.write(
            "bad-geo-cn.json",
            json.dumps(
                {
                    "compatibility_replacements": {},
                    "geographic_roots": ["geolocation-!cn"],
                    "geolocation_cn": ["foreign-common"],
                    "geolocation_not_cn": ["foreign-common"],
                    "output_renames": {},
                    "schema_version": 6,
                    "standalone": [],
                },
                indent=2,
            ),
        )
        proc = self.run_fails(EXPORT_TOOL, "export", self.tmp / "data", self.tmp / "bad-geo-cn-out", "--publish-policy", bad_policy)
        self.assertIn("no longer reachable from geolocation-cn: foreign-common", proc.stderr, "geolocation-cn classification guard message missing")

        with (self.tmp / "data/compat-name").open("a", encoding="utf-8") as handle:
            handle.write("domain:compat-only.example\n")
        proc = self.run_fails(EXPORT_TOOL, "export", self.tmp / "data", self.tmp / "unsafe-common", "--publish-policy", policy)
        self.assertIn(
            "compatibility replacement is no longer semantically safe: compat-name -> canonical-name",
            proc.stderr,
            "uncovered compatibility guard message missing",
        )

    def test_export_materializes_attr_derivatives_with_sing_geosite_filter(self) -> None:
        data = {
            "vendor": "domain:vendor-cn.example @cn\ndomain:vendor-ads.example @ads\ndomain:vendor-global.example\n",
            "cn": "include:vendor\ndomain:mainland.example @cn\nfull:not-mainland.example @!cn\n",
            "vendor-cn": "domain:vendor-region.example @cn\n",
            "vendor-!cn": "domain:vendor-overseas.example @!cn\ndomain:vendor-overseas-cn.example @cn\n",
            "geolocation-cn": "include:cn\n",
            "geolocation-!cn": "include:vendor-!cn\n",
            "category-ai-!cn": "domain:ai-overseas.example @!cn\n",
            "category-games-!cn": "domain:games-mainland.example @cn\n",
            "apple": "domain:apple-cn.example @cn\ndomain:sub.mainland.example @cn\ndomain:apple-global.example\n",
            "tracking-ads": "domain:tracking-ad.example @ads\n",
        }
        for name, text in data.items():
            self.write(f"data/{name}", text)
        out = self.tmp / "out"
        manifest_path = self.tmp / "manifest.json"
        self.export("export", self.tmp / "data", out)
        self.export("domain-rule-manifest", out, manifest_path)

        self.assertFileContent(
            out / "geolocation-!cn.list",
            "DOMAIN-SUFFIX,vendor-overseas.example\nDOMAIN-SUFFIX,ai-overseas.example\nDOMAIN,not-mainland.example\n",
            "geolocation-!cn folds in orphaned @!cn rules from the whole tree",
        )
        self.assertFileContent(
            out / "geolocation-!cn@cn.list",
            "DOMAIN-SUFFIX,vendor-overseas-cn.example\nDOMAIN-SUFFIX,apple-cn.example\nDOMAIN-SUFFIX,games-mainland.example\nDOMAIN-SUFFIX,vendor-region.example\n",
            "geolocation-!cn@cn aggregates @cn rules not in the cn base list",
        )
        self.assertFileContent(
            out / "cn.list",
            "DOMAIN-SUFFIX,mainland.example\nDOMAIN-SUFFIX,vendor-cn.example\nDOMAIN-SUFFIX,vendor-global.example\n",
            "cn base list stays pure mainland",
        )
        for name, label in (
            ("vendor@cn", "per-category @cn derivative is folded into the geographic partition"),
            ("vendor-!cn@cn", "per-category @cn derivative is folded into the geographic partition"),
            ("geolocation-cn@!cn", "per-category @!cn derivative is folded into geolocation-!cn"),
            ("cn@!cn", "per-category @!cn derivative is folded into geolocation-!cn"),
            ("category-games-!cn@cn", "per-category @cn derivative is folded into the geographic partition"),
            ("tracking-ads@ads", "ads derivatives are not published"),
        ):
            self.assertAbsent(out / f"{name}.list", label)

        self.assertFileContent(
            out / "apple@cn.list",
            "DOMAIN-SUFFIX,apple-cn.example\nDOMAIN-SUFFIX,sub.mainland.example\n",
            "apple@cn derivative is published for front-loaded direct routing",
        )
        for name, label in (
            ("apple-global@cn", "non-cn attrs do not generate derivatives"),
            ("cn@cn", "cn should not generate redundant @cn derivative"),
            ("geolocation-cn@cn", "geolocation-cn should not generate redundant @cn derivative"),
            ("vendor-cn@cn", "region-suffixed cn list should not generate redundant @cn derivative"),
            ("vendor-!cn@!cn", "region-suffixed !cn list should not generate redundant @!cn derivative"),
            ("geolocation-!cn@!cn", "geolocation-!cn should not generate redundant @!cn derivative"),
            ("category-ai-!cn@!cn", "category-ai-!cn should not generate redundant @!cn derivative"),
        ):
            self.assertAbsent(out / f"{name}.list", label)

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        by_name = {entry["name"]: entry for entry in manifest["lists"]}
        self.assertEqual(by_name["geolocation-cn"]["kind"], "regional")
        self.assertEqual(by_name["geolocation-cn"]["region_suffix"], "cn")
        self.assertEqual(by_name["geolocation-cn"]["region_base"], "geolocation")
        self.assertEqual(by_name["vendor-!cn"]["kind"], "regional")
        self.assertEqual(by_name["vendor-!cn"]["region_suffix"], "!cn")
        geo_attr = by_name["geolocation-!cn@cn"]
        self.assertEqual(geo_attr["kind"], "attr")
        self.assertEqual(geo_attr["base"], "geolocation-!cn")
        self.assertEqual(geo_attr["attr"], "cn")
        self.assertEqual(geo_attr["base_kind"], "regional")
        self.assertEqual(geo_attr["base_region_suffix"], "!cn")
        self.assertEqual(geo_attr["base_region_base"], "geolocation")
        self.assertEqual(by_name["apple@cn"]["kind"], "attr")
        self.assertEqual(by_name["apple@cn"]["base"], "apple")
        self.assertEqual(by_name["apple@cn"]["attr"], "cn")
        for name in ("vendor@cn", "geolocation-cn@!cn", "cn@cn", "geolocation-cn@cn", "category-ai-!cn@!cn", "tracking-ads@ads"):
            self.assertNotIn(name, by_name)
        self.assertEqual(manifest["by_attr"], {"cn": 2})
        self.assertEqual(manifest["by_region_suffix"], {"!cn": 4, "cn": 3})

    def test_service_lists_strip_ads_rules(self) -> None:
        data = {
            "cn": "domain:mainland.example\n",
            "geolocation-cn": "include:cn\n",
            "geolocation-!cn": "include:apple\n",
            "ad-sdk": "domain:appsflyersdk.example\n",
            "category-ads-all": "include:ad-sdk\n",
            "apple": (
                "domain:apple.example\n"
                "domain:iad.apple.example @ads\n"
                "full:c.iad.apple.example @cn\n"
                "full:telemetry.apple.example @telemetry\n"
                "full:track.appsflyersdk.example\n"
                "domain:apple-cn.example @cn\n"
                "domain:apple-cn-ad.example @cn @ads\n"
            ),
        }
        for name, text in data.items():
            self.write(f"data/{name}", text)
        out = self.tmp / "out"
        self.export("export", self.tmp / "data", out)

        apple_cn = "DOMAIN-SUFFIX,apple-cn.example\n"
        self.assertFileContent(out / "apple.list", "DOMAIN-SUFFIX,apple.example\nDOMAIN-SUFFIX,apple-cn.example\n", "service list strips @ads rules")
        self.assertFileContent(out / "apple@cn.list", apple_cn, "service @cn derivative strips @ads rules")
        self.assertFileContent(out / "geolocation-!cn@cn.list", apple_cn, "geographic @cn aggregate strips @ads rules")

    def test_geographic_partition_folds_regional_attributes(self) -> None:
        data = {
            "cn": "domain:mainland.example @cn\ndomain:covered.example @cn\n",
            "geolocation-cn": "include:cn\n",
            "geolocation-!cn": "domain:foreign.example\n",
            "tencent": "domain:tencent-cn.example @cn\ndomain:tencent-overseas.example @!cn\n",
            "icbc": "domain:icbc-overseas.example @!cn\n",
            "vendor": (
                "domain:vendor-foreign-cn.example @cn\n"
                "full:api.covered.example @cn\n"
                "domain:child.covered.example @cn\n"
                "full:api.notcovered.example @cn\n"
            ),
        }
        for name, text in data.items():
            self.write(f"data/{name}", text)
        out = self.tmp / "out"
        self.export("export", self.tmp / "data", out)

        self.assertFileContent(
            out / "geolocation-!cn.list",
            "DOMAIN-SUFFIX,foreign.example\nDOMAIN-SUFFIX,icbc-overseas.example\nDOMAIN-SUFFIX,tencent-overseas.example\n",
            "orphaned @!cn rules fold into geolocation-!cn for proxy coverage",
        )
        self.assertFileContent(
            out / "geolocation-!cn@cn.list",
            "DOMAIN-SUFFIX,tencent-cn.example\nDOMAIN-SUFFIX,vendor-foreign-cn.example\nDOMAIN,api.notcovered.example\n",
            "orphaned @cn rules fold into the geolocation-!cn@cn aggregate",
        )
        self.assertFileContent(out / "cn.list", "DOMAIN-SUFFIX,mainland.example\nDOMAIN-SUFFIX,covered.example\n", "cn base list keeps only its own rules")
        self.assertAbsent(out / "tencent@cn.list", "per-category @cn derivative is folded into the geographic partition")
        self.assertAbsent(out / "tencent@!cn.list", "per-category @!cn derivative is folded into geolocation-!cn")
        self.assertAbsent(out / "vendor@cn.list", "per-category @cn derivative is folded into the geographic partition")

    def test_geo_cn_suffix_exclusion_and_single_label_tld(self) -> None:
        self.write("data/cn", "domain:cn\ndomain:baidu.com\n")
        self.write("data/geolocation-cn", "include:cn\n")
        self.write(
            "data/geolocation-!cn",
            "domain:baidu.com\nfull:sub.baidu.com\ndomain:cdn.baidu.com\ndomain:google.cn\ndomain:example.org\n",
        )
        out = self.tmp / "out"
        self.export("export", self.tmp / "data", out)
        self.assertFileContent(
            out / "geolocation-!cn.list",
            "DOMAIN,sub.baidu.com\nDOMAIN-SUFFIX,cdn.baidu.com\nDOMAIN-SUFFIX,google.cn\nDOMAIN-SUFFIX,example.org\n",
            "geolocation-!cn subtracts only exact geolocation-cn duplicates and keeps narrower overrides",
        )
        audit = self.run_ok(AUDIT_TOOL, self.tmp / "data")
        self.assertHasLine(audit.stdout, "DLC data audit passed")

    def test_httpdns_cn_preserves_ads_while_cn_strips_them(self) -> None:
        self.write("data/category-httpdns-cn", "domain:httpdns.aliyuncs.com @ads\ndomain:httpdns.qq.com @ads\n")
        self.write("data/cn", "domain:mainland.example\ninclude:category-httpdns-cn\n")
        self.write("data/geolocation-cn", "include:cn\n")
        self.write("data/geolocation-!cn", "domain:overseas.example\n")
        policy = self.write(
            "policy.json",
            json.dumps(
                {
                    "compatibility_replacements": {},
                    "geographic_roots": ["geolocation-!cn"],
                    "geolocation_cn": ["category-httpdns-cn"],
                    "geolocation_not_cn": [],
                    "output_renames": {"category-httpdns-cn": "httpdns-cn", "geolocation-!cn": "proxy"},
                    "schema_version": 6,
                    "standalone": [],
                },
                indent=2,
            ),
        )
        out = self.tmp / "out"
        self.export("export", self.tmp / "data", out, "--publish-policy", policy)
        self.assertFileContent(
            out / "httpdns-cn.list",
            "DOMAIN-SUFFIX,httpdns.aliyuncs.com\nDOMAIN-SUFFIX,httpdns.qq.com\n",
            "category-httpdns-cn preserves @ads-tagged HTTPDNS domains",
        )
        self.assertFileContent(out / "cn.list", "DOMAIN-SUFFIX,mainland.example\n", "cn still strips @ads-tagged HTTPDNS domains")


class CustomDirTest(DomainCliTestCase):
    def test_custom_dir_batch_and_egern_empty_skip(self) -> None:
        base = self.tmp / "custom_dir"
        self.write(
            "custom_dir/src/sample.list",
            "# comment\nDOMAIN,a.example.com # inline comment\nDOMAIN-SUFFIX,example.org\nDOMAIN-REGEX,^time\\.[^.]+\\.com$\n",
        )
        self.write("custom_dir/src/keyword-only.list", "DOMAIN-KEYWORD,onlykw\n")
        empty = self.write("custom_dir/empty.list", "# comment only\n")

        proc = self.export(
            "custom-dir",
            base / "src",
            base / "canonical",
            base / "stage",
            base / "tmp",
            "--binary-inputs",
            env=tool_env(SINGBOX_RULE_SET_VERSION="4"),
        )
        self.assertHasLine(proc.stdout, "Building domain rules for sample: 3 rules (DOMAIN=1, SUFFIX=1, KEYWORD=0, REGEX=1)")
        self.assertHasLine(proc.stdout, "Building domain rules for keyword-only: 1 rules (DOMAIN=0, SUFFIX=0, KEYWORD=1, REGEX=0)")
        self.assertHasLine(base / "stage/surge/sample.list", "DOMAIN-WILDCARD,time.*.com")
        self.assertHasLine(base / "stage/quanx/sample.list", "HOST-WILDCARD,time.*.com,sample")
        self.assertHasLine(base / "tmp/sample.mihomo.txt", "time.*.com")
        self.assertNonEmpty(base / "canonical/sample.list")
        self.assertNonEmpty(base / "stage/egern/sample.yaml")
        self.assertNonEmpty(base / "tmp/sample.json")
        self.assertNonEmpty(base / "tmp/keyword-only.json")
        self.assertAbsent(base / "tmp/keyword-only.mihomo.txt", "custom-dir skips creating empty mihomo text for keyword-only list")
        self.assertHasLine(proc.stderr, "custom domain list keyword-only has no DOMAIN/DOMAIN-SUFFIX entries; skip mihomo mrs")

        proc = self.export("egern-yaml", empty, base / "empty.yaml")
        self.assertAbsent(base / "empty.yaml", "egern-yaml skips writing 0-byte file for empty input")
        self.assertIn("warning: skipping empty artifact output:", proc.stderr)


if __name__ == "__main__":
    unittest.main()
