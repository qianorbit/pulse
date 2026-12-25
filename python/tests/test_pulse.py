"""End-to-end tests for the Pulse Python wrapper.

Every datetime semantic under test is computed by Blood; Python only
marshals arguments and compares results.
"""

import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("PULSE_LIBRARY", str(ROOT / "libpulse.so"))

from pulse import (  # noqa: E402
    Pulse, Context, FoldPolicy, GapPolicy,
    AmbiguousLocalError, GapLocalError, MalformedInputError,
    ZoneDataError, InvalidArgumentError,
)


class ConstructTests(unittest.TestCase):
    def test_utc_nanosecond_round_trip(self):
        p = Pulse.utc(2020, 1, 2, 3, 4, 5, nano=123456789)
        self.assertEqual(p.to_utc_string(), "2020-01-02T03:04:05.123456789Z")
        self.assertEqual(p.timestamp_ns, 1577934245123456789)

    def test_whole_seconds_have_no_fraction(self):
        p = Pulse.utc(2026, 12, 31, 23, 59, 0)
        self.assertEqual(p.to_utc_string(), "2026-12-31T23:59:00Z")

    def test_from_epoch_ns_and_epoch_seconds(self):
        ns = 1_700_000_000_000_000_000
        self.assertEqual(Pulse.from_epoch_ns(ns).timestamp_ns, ns)
        self.assertEqual(Pulse.from_epoch_seconds(1_700_000_000).timestamp_ns, ns)

    def test_invalid_field_is_malformed(self):
        with self.assertRaises(MalformedInputError):
            Pulse.utc(2020, 13, 1)
        with self.assertRaises(MalformedInputError):
            Pulse.utc(2020, 1, 1, hour=25)


class NamedZoneTests(unittest.TestCase):
    def test_paris_standard_and_daylight_offsets(self):
        winter = Pulse.zone("Europe/Paris", 2024, 1, 15, 12, 0, 0)
        summer = Pulse.zone("Europe/Paris", 2024, 7, 15, 12, 0, 0)
        wf = winter.to_fields()
        sf = summer.to_fields()
        self.assertEqual(wf.offset_secs, 3600)
        self.assertFalse(wf.is_dst)
        self.assertEqual(sf.offset_secs, 7200)
        self.assertTrue(sf.is_dst)
        self.assertEqual(winter.to_rfc3339(), "2024-01-15T12:00:00+01:00")
        self.assertEqual(summer.to_rfc3339(), "2024-07-15T12:00:00+02:00")

    def test_other_zone_offsets(self):
        self.assertEqual(Pulse.zone("Asia/Shanghai", 2024, 1, 1, 12).to_fields().offset_secs, 28800)
        self.assertEqual(Pulse.zone("America/New_York", 2024, 1, 15, 12).to_fields().offset_secs, -18000)

    def test_unknown_zone_raises_zone_data_error(self):
        with self.assertRaises(ZoneDataError):
            Pulse.zone("Not/AZone", 2024, 1, 1, 12)

    def test_empty_zone_name_is_invalid(self):
        with self.assertRaises(InvalidArgumentError):
            Pulse.zone("", 2024, 1, 1, 12)


class DstPolicyTests(unittest.TestCase):
    # 2024-10-27 02:30 is ambiguous in Europe/Paris (fall back).
    FOLD = (2024, 10, 27, 2, 30, 0)
    # 2024-03-31 02:30 does not exist in Europe/Paris (spring forward).
    GAP = (2024, 3, 31, 2, 30, 0)

    def test_fold_earlier_and_later_differ_by_an_hour(self):
        earlier = Pulse.zone_with_policy("Europe/Paris", FoldPolicy.EARLIER, GapPolicy.REJECT, *self.FOLD)
        later = Pulse.zone_with_policy("Europe/Paris", FoldPolicy.LATER, GapPolicy.REJECT, *self.FOLD)
        self.assertEqual(later.timestamp_ns - earlier.timestamp_ns, 3600 * 1_000_000_000)
        self.assertEqual(earlier.timestamp_ns, 1729989000000000000)
        self.assertEqual(later.timestamp_ns, 1729992600000000000)

    def test_fold_reject_raises(self):
        with self.assertRaises(AmbiguousLocalError):
            Pulse.zone_with_policy("Europe/Paris", FoldPolicy.REJECT, GapPolicy.REJECT, *self.FOLD)

    def test_gap_shift_forward_and_backward(self):
        forward = Pulse.zone_with_policy("Europe/Paris", FoldPolicy.REJECT, GapPolicy.SHIFT_FORWARD, *self.GAP)
        backward = Pulse.zone_with_policy("Europe/Paris", FoldPolicy.REJECT, GapPolicy.SHIFT_BACKWARD, *self.GAP)
        self.assertEqual(forward.timestamp_ns, 1711848600000000000)
        self.assertEqual(backward.timestamp_ns, 1711845000000000000)
        self.assertEqual(forward.timestamp_ns - backward.timestamp_ns, 3600 * 1_000_000_000)

    def test_gap_reject_raises(self):
        with self.assertRaises(GapLocalError):
            Pulse.zone_with_policy("Europe/Paris", FoldPolicy.REJECT, GapPolicy.REJECT, *self.GAP)


class Rfc3339Tests(unittest.TestCase):
    def test_parse_normalizes_offset_to_utc(self):
        p = Pulse.parse_rfc3339("2026-11-06T22:05:00.125+01:00")
        self.assertEqual(p.to_utc_string(), "2026-11-06T21:05:00.125Z")

    def test_parse_zulu(self):
        p = Pulse.parse_rfc3339("2026-12-31T23:59:00Z")
        self.assertEqual(p.to_utc_string(), "2026-12-31T23:59:00Z")

    def test_format_parse_round_trip(self):
        original = Pulse.zone("Europe/Paris", 2024, 7, 15, 12, 34, 56, nano=789000000)
        text = original.to_rfc3339()
        reparsed = Pulse.parse_rfc3339(text)
        self.assertEqual(reparsed.timestamp_ns, original.timestamp_ns)

    def test_malformed_text_raises(self):
        with self.assertRaises(MalformedInputError):
            Pulse.parse_rfc3339("not a timestamp")


class ContextTests(unittest.TestCase):
    def test_recontext_preserves_instant(self):
        p = Pulse.utc(2024, 7, 15, 10, 0, 0)
        self.assertEqual(p.in_zone("Europe/Paris").timestamp_ns, p.timestamp_ns)
        self.assertEqual(p.in_local().timestamp_ns, p.timestamp_ns)
        self.assertEqual(p.in_zone("Europe/Paris").to_rfc3339(), "2024-07-15T12:00:00+02:00")

    def test_fixed_offset(self):
        p = Pulse.fixed_offset(2024, 7, 15, 12, 0, 0, offset_secs=7200)
        self.assertEqual(p.to_rfc3339(), "2024-07-15T12:00:00+02:00")
        self.assertEqual(p.to_utc_string(), "2024-07-15T10:00:00Z")


class ArithmeticTests(unittest.TestCase):
    def test_add_and_sub_seconds(self):
        start = Pulse.utc(2026, 12, 31, 23, 59, 0)
        self.assertEqual(start.add_seconds(90).to_utc_string(), "2027-01-01T00:00:30Z")
        self.assertEqual(start.sub_seconds(60).to_utc_string(), "2026-12-31T23:58:00Z")

    def test_add_nanoseconds(self):
        p = Pulse.utc(2020, 1, 1, 0, 0, 0, nano=1)
        self.assertEqual(p.add_nanoseconds(999_999_999).timestamp_ns % 1_000_000_000, 0)

    def test_overflow_raises(self):
        edge = Pulse.from_epoch_ns(2**63 - 1)
        with self.assertRaises(OverflowError):
            edge.add_nanoseconds(1)

    def test_arithmetic_preserves_zone(self):
        p = Pulse.zone("Europe/Paris", 2024, 7, 15, 12)
        self.assertEqual(p.add_seconds(3600).zone_name, "Europe/Paris")
        self.assertEqual(p.add_seconds(3600).to_rfc3339(), "2024-07-15T13:00:00+02:00")


class ComparisonTests(unittest.TestCase):
    def test_ordering(self):
        a = Pulse.utc(2020, 1, 1)
        b = Pulse.utc(2021, 1, 1)
        self.assertTrue(a < b)
        self.assertTrue(b > a)
        self.assertEqual(a.compare(b), -1)
        self.assertEqual(b.compare(a), 1)
        self.assertEqual(a.compare(a), 0)
        self.assertTrue(a.before(b))
        self.assertTrue(b.after(a))
        self.assertTrue(a.same_instant(a.in_zone("Europe/Paris")))

    def test_equality_ignores_context(self):
        a = Pulse.utc(2024, 7, 15, 10)
        self.assertEqual(a, a.in_zone("Europe/Paris"))
        self.assertNotEqual(a, a.add_seconds(1))

    def test_sorting(self):
        values = [Pulse.utc(2021, 1, 1), Pulse.utc(2020, 1, 1), Pulse.utc(2022, 1, 1)]
        self.assertEqual([v.to_utc_string() for v in sorted(values)],
                         ["2020-01-01T00:00:00Z", "2021-01-01T00:00:00Z", "2022-01-01T00:00:00Z"])


class BufferTests(unittest.TestCase):
    def test_long_formatting_needs_growth(self):
        # A maximal-length rendering exercises the two-phase buffer path.
        p = Pulse.zone("America/Argentina/Buenos_Aires", 1999, 12, 31, 23, 59, 59, nano=999999999)
        text = p.to_rfc3339()
        self.assertTrue(text.endswith("-03:00"))
        self.assertIn(".999999999", text)

    def test_utc_string_of_extremes(self):
        # -1 ns is one nanosecond before the epoch, so Blood keeps the fraction.
        p = Pulse.from_epoch_ns(-1)
        self.assertEqual(p.to_utc_string(), "1969-12-31T23:59:59.999999999Z")
        whole = Pulse.from_epoch_ns(-1_000_000_000)
        self.assertEqual(whole.to_utc_string(), "1969-12-31T23:59:59Z")


class LegacyAbiTests(unittest.TestCase):
    def test_seconds_helpers_still_work(self):
        p = Pulse.from_epoch_seconds(1_700_000_000)
        self.assertEqual(p.add_seconds(90).timestamp_ns // 1_000_000_000, 1_700_000_090)


if __name__ == "__main__":
    unittest.main()
