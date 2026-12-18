import tempfile
import unittest
from pathlib import Path

import _paths
from ip_rules import (
    cidr_is_global_fast,
    collapse_cidr_strings,
    intervals_to_cidrs,
    merge_intervals,
    parse_cidr_interval,
    parse_classical_ip_intervals,
    subtract_intervals,
)


class IpRulesTest(unittest.TestCase):
    def test_parse_cidr_interval_valid(self):
        self.assertEqual(parse_cidr_interval("192.0.2.5/24"), (4, 0xC0000200, 0xC00002FF, 24))
        self.assertEqual(parse_cidr_interval("192.0.2.5"), (4, 0xC0000205, 0xC0000205, 32))
        ver, s, e, plen = parse_cidr_interval("2001:db8::1/32")
        self.assertEqual((ver, plen), (6, 32))
        self.assertEqual(e - s + 1, 1 << 96)
        ver_h, sh, eh, plenh = parse_cidr_interval("2001:db8::1")
        self.assertEqual((ver_h, sh, eh, plenh), (6, sh, sh, 128))

    def test_parse_cidr_interval_invalid(self):
        for bad in ("not-an-ip", "192.0.2.0/33", "192.0.2.0/08", "2001:db8::/129", "192.0.2.0/-1"):
            with self.assertRaises(ValueError, msg=bad):
                parse_cidr_interval(bad)

    def test_parse_cidr_interval_strict_and_min_prefix(self):
        self.assertEqual(parse_cidr_interval("192.0.2.0/24", strict=True), (4, 0xC0000200, 0xC00002FF, 24))
        self.assertEqual(parse_cidr_interval("192.0.2.5", strict=True), (4, 0xC0000205, 0xC0000205, 32))
        with self.assertRaisesRegex(ValueError, "host bits set"):
            parse_cidr_interval("192.0.2.1/24", strict=True)
        with self.assertRaisesRegex(ValueError, "host bits set"):
            parse_cidr_interval("2001:db8::1/32", strict=True)
        self.assertEqual(parse_cidr_interval("1.0.0.0/8", strict=True, min_prefix=(8, 16))[3], 8)
        self.assertEqual(parse_cidr_interval("2606::/16", strict=True, min_prefix=(8, 16))[3], 16)
        with self.assertRaisesRegex(ValueError, "shorter than minimum"):
            parse_cidr_interval("1.0.0.0/7", min_prefix=(8, 16))
        with self.assertRaisesRegex(ValueError, "shorter than minimum"):
            parse_cidr_interval("2000::/15", min_prefix=(8, 16))

    def test_merge_and_subtract_intervals(self):
        self.assertEqual(merge_intervals([]), [])
        self.assertEqual(merge_intervals([(10, 20)]), [(10, 20)])
        self.assertEqual(
            merge_intervals([(10, 15), (1, 5), (6, 8), (12, 18), (19, 20)]),
            [(1, 8), (10, 20)],
        )
        self.assertEqual(
            subtract_intervals([(0, 100), (200, 300)], [(10, 20), (80, 120), (250, 260)]),
            [(0, 9), (21, 79), (200, 249), (261, 300)],
        )
        self.assertEqual(subtract_intervals([(10, 20)], [(0, 30)]), [])
        self.assertEqual(subtract_intervals([(10, 20)], []), [(10, 20)])

    def test_intervals_to_cidrs_and_collapse(self):
        _, s1, e1, _ = parse_cidr_interval("192.0.2.0/25")
        _, s2, e2, _ = parse_cidr_interval("192.0.2.128/25")
        self.assertEqual(intervals_to_cidrs(merge_intervals([(s1, e1), (s2, e2)]), 4), ["192.0.2.0/24"])

        collapsed = collapse_cidr_strings(
            [
                "192.0.2.128/25",
                "192.0.2.0/25",
                "",
                "2001:db8:8000::/33",
                "2001:db8::/33",
            ]
        )
        self.assertEqual(collapsed, ["192.0.2.0/24", "2001:db8::/32"])

        with self.assertRaises(ValueError) as ctx:
            collapse_cidr_strings(["192.0.2.0/24", "bad1", "bad2", "bad3", "bad4", "bad5", "bad6"])
        self.assertIn("and 1 more", str(ctx.exception))

    def test_cidr_is_global_fast(self):
        for cidr, expected in (
            ("1.1.1.0/24", True),
            ("8.8.8.8/32", True),
            ("2606:4700::/32", True),
            ("10.0.0.0/8", False),
            ("100.64.0.0/10", False),
            ("127.0.0.0/8", False),
            ("192.0.2.0/24", False),
            ("fc00::/7", False),
            ("fe80::/10", False),
            ("2001:db8::/32", False),
        ):
            ver, s, e, _ = parse_cidr_interval(cidr)
            self.assertEqual(cidr_is_global_fast(ver, s, e, cidr), expected, cidr)
        for cidr in ("0.0.0.0/1", "10.0.0.0/7", "100.64.0.0/9", "192.168.0.0/15", "fe00::/7", "fc00::/6", "::/0"):
            ver, s, e, _ = parse_cidr_interval(cidr)
            self.assertFalse(cidr_is_global_fast(ver, s, e, cidr), cidr)
        for cidr in ("192.0.0.9/32", "2001:3::/32", "2001:20::/28"):
            ver, s, e, _ = parse_cidr_interval(cidr)
            self.assertTrue(cidr_is_global_fast(ver, s, e, cidr), cidr)

    def test_parse_classical_ip_intervals(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.list"
            source.write_text(
                "IP-CIDR,192.0.2.0/24\n"
                "IP-CIDR6,2001:db8::/32 # inline comment\n"
                "# comment\n",
                encoding="utf-8",
            )
            rows, errors = parse_classical_ip_intervals(source, require_canonical=True)
            self.assertEqual(errors, [])
            self.assertEqual([(k, v, c, ln) for k, v, _, _, c, ln in rows], [
                ("IP-CIDR", 4, "192.0.2.0/24", 1),
                ("IP-CIDR6", 6, "2001:db8::/32", 2),
            ])

            bad = Path(tmp) / "bad.list"
            bad.write_text(
                "ip-cidr,192.0.2.1/24\n"
                "IP-CIDR,192.0.2.0/24\n"
                "IP-CIDR,192.0.2.0/24\n"
                "IP-CIDR6,192.0.2.0/24\n"
                "BAD-SYNTAX\n",
                encoding="utf-8",
            )
            _, strict_errors = parse_classical_ip_intervals(bad, require_canonical=True)
            self.assertEqual(len(strict_errors), 4)
            self.assertTrue(any("rule type must be canonical" in e for e in strict_errors))
            self.assertTrue(any("duplicate CIDR" in e for e in strict_errors))
            self.assertTrue(any("requires an IPv6 CIDR" in e for e in strict_errors))
            self.assertTrue(any("invalid IP rule syntax" in e for e in strict_errors))

            non_strict = Path(tmp) / "non_strict.list"
            non_strict.write_text("ip_cidr, 192.0.2.7/24\n", encoding="utf-8")
            rows_ns, err_ns = parse_classical_ip_intervals(non_strict, require_canonical=False)
            self.assertEqual(err_ns, [])
            self.assertEqual(rows_ns[0][4], "192.0.2.0/24")


if __name__ == "__main__":
    unittest.main()
