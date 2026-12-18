import tempfile
import unittest
from pathlib import Path

import _paths
from domain_publish_policy import filter_geo_not_cn_against_cn
from domain_rules import (
    DlcRule,
    ParsedDomainRule,
    capability_supports_domain_rule,
    compact_domain_rules,
    domain_value_errors,
    expand_regex_to_domain_rules,
    glob_wildcards_from_regex,
    has_suffix_ancestor,
    load_dlc_tree,
    mihomo_wildcard_from_regex,
    normalize_domain_value,
    parse_classical_domain_file,
    render_classical_domain_lines,
    render_mihomo_domain_entry,
    strip_inline_comment,
    to_ascii_domain,
)
from platform_capabilities import load_platform_capabilities


class DomainRulesTest(unittest.TestCase):
    def test_has_suffix_ancestor(self):
        suffixes = {"example.com", "sub.example.org"}
        self.assertTrue(has_suffix_ancestor("api.example.com", suffixes))
        self.assertTrue(has_suffix_ancestor("a.b.example.com", suffixes))
        self.assertFalse(has_suffix_ancestor("example.com", suffixes))
        self.assertTrue(has_suffix_ancestor("example.com", suffixes, include_self=True))
        self.assertFalse(has_suffix_ancestor("notexample.com", suffixes, include_self=True))
        self.assertFalse(has_suffix_ancestor("example.org", suffixes, include_self=True))
        self.assertTrue(has_suffix_ancestor("api.sub.example.org", suffixes))

    def test_normalize_domain_value(self):
        self.assertEqual(
            normalize_domain_value("DOMAIN", "Example.COM."),
            "example.com",
        )
        self.assertEqual(
            normalize_domain_value("DOMAIN-SUFFIX", "EXAMPLE.com"),
            "example.com",
        )
        self.assertEqual(
            normalize_domain_value("DOMAIN-KEYWORD", "OpenAI"),
            "openai",
        )

    def test_domain_value_errors(self):
        self.assertEqual(
            domain_value_errors("DOMAIN", "ok.example", require_canonical=True),
            [],
        )
        self.assertTrue(
            domain_value_errors(
                "DOMAIN",
                "bad_label.example",
                require_canonical=True,
            )
        )
        self.assertTrue(
            domain_value_errors("DOMAIN", "UPPER.example", require_canonical=True)
        )
        self.assertTrue(
            domain_value_errors("DOMAIN", "example", require_canonical=True)
        )

    def test_strip_inline_comment(self):
        self.assertEqual(strip_inline_comment("# full line"), "")
        self.assertEqual(strip_inline_comment("   # indented comment"), "")
        self.assertEqual(strip_inline_comment("DOMAIN,a.com # comment"), "DOMAIN,a.com")
        self.assertEqual(strip_inline_comment("DOMAIN,a.com\t# tab comment\r"), "DOMAIN,a.com")
        self.assertEqual(strip_inline_comment(r"DOMAIN-REGEX,^foo$ # comment"), r"DOMAIN-REGEX,^foo$")
        self.assertEqual(strip_inline_comment(r"DOMAIN-REGEX,^foo#bar$"), r"DOMAIN-REGEX,^foo#bar$")
        self.assertEqual(strip_inline_comment("DOMAIN-KEYWORD,hash#value"), "DOMAIN-KEYWORD,hash#value")
        self.assertEqual(strip_inline_comment("DOMAIN,a.com  "), "DOMAIN,a.com  ")

    def test_parse_classical_inline_comments_and_trailing_space(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.list"
            p.write_text(
                "\n".join([
                    "# comment",
                    "DOMAIN,a.com # inline comment",
                    r"DOMAIN-REGEX,^foo$ # regex comment",
                    r"DOMAIN-REGEX,^foo#bar$",
                    "DOMAIN-KEYWORD,hash#value",
                ]) + "\n",
                encoding="utf-8",
            )
            rules, errors = parse_classical_domain_file(p, require_canonical=True)
            self.assertEqual(errors, [])
            self.assertEqual(
                [r.text for r in rules],
                [
                    "DOMAIN,a.com",
                    r"DOMAIN-REGEX,^foo$",
                    r"DOMAIN-REGEX,^foo#bar$",
                    "DOMAIN-KEYWORD,hash#value",
                ],
            )

            p_ws = Path(td) / "trailing-ws.list"
            p_ws.write_text("DOMAIN,a.com   \n", encoding="utf-8")
            _, ws_errors = parse_classical_domain_file(p_ws, require_canonical=True)
            self.assertTrue(ws_errors)

    def test_compact_domain_rules(self):
        rules = [
            ParsedDomainRule("DOMAIN", "sub.example.com", 1),
            ParsedDomainRule("DOMAIN-SUFFIX", "example.com", 2),
        ]
        compacted, removed = compact_domain_rules(rules)
        self.assertEqual(removed, 1)
        self.assertEqual([rule.text for rule in compacted], ["DOMAIN-SUFFIX,example.com"])

    def test_compact_preserves_semantic_coverage(self):
        rules = [
            ParsedDomainRule("DOMAIN-SUFFIX", "example.com", 1),
            ParsedDomainRule("DOMAIN", "api.example.com", 2),
            ParsedDomainRule("DOMAIN-SUFFIX", "cdn.example.com", 3),
            ParsedDomainRule("DOMAIN-SUFFIX", "deep.cdn.example.com", 4),
            ParsedDomainRule("DOMAIN-KEYWORD", "example", 5),
            ParsedDomainRule("DOMAIN-REGEX", "^foo", 6),
        ]
        compacted, removed = compact_domain_rules(rules)
        self.assertEqual(removed, 3)
        self.assertEqual(
            [(r.kind, r.value) for r in compacted],
            [
                ("DOMAIN-SUFFIX", "example.com"),
                ("DOMAIN-KEYWORD", "example"),
                ("DOMAIN-REGEX", "^foo"),
            ],
        )

    def test_mihomo_wildcard_from_regex(self):
        self.assertEqual(
            mihomo_wildcard_from_regex(r"^[^.]+\.lan$"),
            "*.lan",
        )
        self.assertEqual(
            mihomo_wildcard_from_regex(r"^[^.]+\.square-enix\.com$"),
            "*.square-enix.com",
        )
        self.assertEqual(
            mihomo_wildcard_from_regex(r"^[^.]+\.[^.]+\.xboxlive\.com$"),
            "*.*.xboxlive.com",
        )
        self.assertEqual(
            mihomo_wildcard_from_regex(r"^time\.[^.]+\.com$"),
            "time.*.com",
        )
        self.assertEqual(
            mihomo_wildcard_from_regex(r"^(?:[^.]+\.)+baidu\.com$"),
            ".baidu.com",
        )
        self.assertEqual(
            mihomo_wildcard_from_regex(r"^(?:[^.]+\.)*stun\.[^.]+\.[^.]+$"),
            "+.stun.*.*",
        )
        self.assertIsNone(mihomo_wildcard_from_regex(r"^[^.]+$"))
        self.assertIsNone(mihomo_wildcard_from_regex(r"^cn-regex\.example$"))
        self.assertIsNone(mihomo_wildcard_from_regex(r"^Foo\."))
        self.assertIsNone(mihomo_wildcard_from_regex(r"^hses[1-7]?\.akamaized\.net$"))

    def test_glob_wildcards_from_regex(self):
        self.assertEqual(
            glob_wildcards_from_regex(r"^(?:[^.]+\.)+lan$"),
            ("*.lan",),
        )
        self.assertEqual(
            glob_wildcards_from_regex(r"^time\.[^.]+\.com$"),
            ("time.*.com",),
        )
        self.assertEqual(
            glob_wildcards_from_regex(r"^(?:[^.]+\.)*stun\.[^.]+\.[^.]+$"),
            ("stun.*.*", "*.stun.*.*"),
        )
        self.assertEqual(
            glob_wildcards_from_regex(r"^(?:[^.]+\.)*example\.com$"),
            ("example.com", "*.example.com"),
        )
        self.assertEqual(
            glob_wildcards_from_regex(r"^xbox\.[^.]+\.[^.]+\.microsoft\.com$"),
            ("xbox.*.*.microsoft.com",),
        )
        for unsupported in (
            r"^Foo\.",
            r"^regex-only\.example$",
            r"^cn-regex\.example$",
            r"^example-regex$",
            r"^[^.]+$",
            r"^hses[1-7]?\.akamaized\.net$",
            r"^time\d\.[^.]+\.com$",
            r"time\.[^.]+\.com$",
        ):
            self.assertEqual(glob_wildcards_from_regex(unsupported), (), unsupported)

    def test_render_classical_domain_lines_and_subsumption(self):
        caps = load_platform_capabilities().platforms
        rules = [
            ParsedDomainRule("DOMAIN", "exact.example.com", 1),
            ParsedDomainRule("DOMAIN", "exact.example.com", 2),
            ParsedDomainRule("DOMAIN-SUFFIX", "example.org", 3),
            ParsedDomainRule("DOMAIN-KEYWORD", "sample", 4),
            ParsedDomainRule("DOMAIN-REGEX", r"^(?:[^.]+\.)+lan$", 5),
            ParsedDomainRule("DOMAIN-REGEX", r"^[^.]+\.lan$", 6),
            ParsedDomainRule("DOMAIN-REGEX", r"^(?:[^.]+\.)*stun\.[^.]+\.[^.]+$", 7),
            ParsedDomainRule("DOMAIN-REGEX", r"^(?:[^.]+\.)*stun\.[^.]+\.[^.]+\.[^.]+$", 8),
            ParsedDomainRule("DOMAIN-REGEX", r"^(?:[^.]+\.)*stun\.[^.]+\.[^.]+\.[^.]+\.[^.]+$", 9),
            ParsedDomainRule("DOMAIN-REGEX", r"^xbox\.[^.]+\.microsoft\.com$", 10),
            ParsedDomainRule("DOMAIN-REGEX", r"^xbox\.[^.]+\.[^.]+\.microsoft\.com$", 11),
            ParsedDomainRule("DOMAIN-REGEX", r"^unsupported-regex$", 12),
        ]

        surge_cap = caps["surge"].domain
        self.assertEqual(
            render_classical_domain_lines(rules, surge_cap.rule_mappings, surge_cap.unsupported_kinds),
            [
                "DOMAIN,exact.example.com",
                "DOMAIN-SUFFIX,example.org",
                "DOMAIN-KEYWORD,sample",
                "DOMAIN-WILDCARD,*.lan",
                "DOMAIN-WILDCARD,stun.*.*",
                "DOMAIN-WILDCARD,*.stun.*.*",
                "DOMAIN-WILDCARD,xbox.*.microsoft.com",
            ],
        )

        quanx_cap = caps["quanx"].domain
        self.assertEqual(
            render_classical_domain_lines(
                rules,
                quanx_cap.rule_mappings,
                quanx_cap.unsupported_kinds,
                policy_tag="fakeip-filter",
            ),
            [
                "HOST,exact.example.com,fakeip-filter",
                "HOST-SUFFIX,example.org,fakeip-filter",
                "HOST-KEYWORD,sample,fakeip-filter",
                "HOST-WILDCARD,*.lan,fakeip-filter",
                "HOST-WILDCARD,stun.*.*,fakeip-filter",
                "HOST-WILDCARD,*.stun.*.*,fakeip-filter",
                "HOST-WILDCARD,xbox.*.microsoft.com,fakeip-filter",
            ],
        )

        self.assertTrue(capability_supports_domain_rule(surge_cap, "DOMAIN-REGEX", r"^time\.[^.]+\.com$"))
        self.assertFalse(capability_supports_domain_rule(surge_cap, "DOMAIN-REGEX", r"^example-regex$"))
        self.assertTrue(capability_supports_domain_rule(quanx_cap, "DOMAIN-REGEX", r"^(?:[^.]+\.)+lan$"))
        self.assertFalse(capability_supports_domain_rule(quanx_cap, "DOMAIN-REGEX", r"^Foo\."))

    def test_expand_regex_and_re2_validation(self):
        self.assertEqual(
            expand_regex_to_domain_rules(r"(^|\.)foo\.(com|net)$"),
            [("DOMAIN-SUFFIX", "foo.com"), ("DOMAIN-SUFFIX", "foo.net")],
        )
        self.assertEqual(
            expand_regex_to_domain_rules(r"^foo\.bar$"),
            [("DOMAIN", "foo.bar")],
        )
        self.assertEqual(
            expand_regex_to_domain_rules(r"^a[1-3]\.x\.com$"),
            [("DOMAIN", "a1.x.com"), ("DOMAIN", "a2.x.com"), ("DOMAIN", "a3.x.com")],
        )
        self.assertIsNone(expand_regex_to_domain_rules(r"(^|\.)foo[0-9]{3}\.com$", cap=256))
        self.assertEqual(mihomo_wildcard_from_regex(r"^time\.[^\.]+\.com$"), "time.*.com")

        caps = load_platform_capabilities().platforms
        surge_cap = caps["surge"].domain
        mihomo_cap = caps["mihomo"].domain
        self.assertTrue(capability_supports_domain_rule(surge_cap, "DOMAIN-REGEX", r"(^|\.)foo\.(com|net)$"))
        self.assertTrue(capability_supports_domain_rule(mihomo_cap, "DOMAIN-REGEX", r"^foo\.bar$"))
        self.assertEqual(
            render_mihomo_domain_entry("DOMAIN-REGEX", r"(^|\.)foo\.(com|net)$", mihomo_cap.rule_mappings, mihomo_cap.unsupported_kinds),
            ["+.foo.com", "+.foo.net"],
        )
        self.assertEqual(
            render_classical_domain_lines(
                [ParsedDomainRule("DOMAIN-REGEX", r"(^|\.)foo\.(com|net)$", 1), ParsedDomainRule("DOMAIN-REGEX", r"^foo\.bar$", 2)],
                surge_cap.rule_mappings,
                surge_cap.unsupported_kinds,
            ),
            ["DOMAIN-SUFFIX,foo.com", "DOMAIN-SUFFIX,foo.net", "DOMAIN,foo.bar"],
        )

        for bad_re2 in (r"^(?=a)foo\.com$", r"^(a)\1\.com$"):
            errs = domain_value_errors("DOMAIN-REGEX", bad_re2, require_canonical=True)
            self.assertTrue(any("RE2" in e for e in errs), (bad_re2, errs))

        self.assertTrue(domain_value_errors("DOMAIN-REGEX", r"^Foo\.com$", require_canonical=True, require_lowercase_regex=True))
        self.assertEqual(domain_value_errors("DOMAIN-REGEX", r"^foo\D\.com$", require_canonical=True, require_lowercase_regex=True), [])

    def test_compact_drops_suffix_covered_expandable_regex(self):
        rules = [
            ParsedDomainRule("DOMAIN-SUFFIX", "b.com", 1),
            ParsedDomainRule("DOMAIN-REGEX", r"^(?:[^.]+\.)*b\.com$", 2),
        ]
        compacted, removed = compact_domain_rules(rules)
        self.assertEqual(removed, 1)
        self.assertEqual([r.text for r in compacted], ["DOMAIN-SUFFIX,b.com"])

    def test_m4_geo_not_cn_subtraction_preserves_narrower_override(self):
        cn_rules = [DlcRule("DOMAIN-SUFFIX", "ccb.com", frozenset())]
        not_cn_rules = [
            DlcRule("DOMAIN-SUFFIX", "ccb.com", frozenset()),
            DlcRule("DOMAIN-SUFFIX", "ru.ccb.com", frozenset()),
            DlcRule("DOMAIN-SUFFIX", "example.org", frozenset()),
        ]
        filtered = filter_geo_not_cn_against_cn(not_cn_rules, cn_rules)
        self.assertEqual([(r.kind, r.value) for r in filtered], [("DOMAIN-SUFFIX", "ru.ccb.com"), ("DOMAIN-SUFFIX", "example.org")])

    def test_m5_l1_l5_idna_numeric_tld_and_dlc_hash_in_regex(self):
        self.assertIsNone(to_ascii_domain("straße.de"))
        self.assertIsNone(to_ascii_domain("foo\u200dbar.example"))
        self.assertTrue(domain_value_errors("DOMAIN-KEYWORD", "谷歌", require_canonical=True))
        self.assertTrue(domain_value_errors("DOMAIN", "1.2.3.4", require_canonical=True))
        self.assertTrue(domain_value_errors("DOMAIN-SUFFIX", "123", require_canonical=True, allow_single_label_suffix=True))

        with tempfile.TemporaryDirectory() as td:
            data = Path(td)
            (data / "sample").write_text("regexp:^foo#bar$ # trailing comment\n", encoding="utf-8")
            direct, _, _ = load_dlc_tree(data)
            self.assertEqual(direct["sample"][0].value, r"^foo#bar$")


if __name__ == "__main__":
    unittest.main()
