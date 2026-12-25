import os
import unittest
from datetime import datetime, timezone
from pathlib import Path

from pulse import Pulse


ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("PULSE_LIBRARY", str(ROOT / "libpulse.so"))


class PulseTests(unittest.TestCase):
    def test_native_add_and_subtract(self) -> None:
        start = Pulse.from_epoch_seconds(1_700_000_000)
        self.assertEqual(start.add_seconds(90).epoch_seconds, 1_700_000_090)
        self.assertEqual(start.sub_seconds(60).epoch_seconds, 1_699_999_940)

    def test_aware_datetime_round_trip(self) -> None:
        value = datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc)
        pulse = Pulse.from_datetime(value)
        self.assertEqual(pulse.to_datetime(), value)
        self.assertEqual(pulse.isoformat(), "2023-11-14T22:13:20Z")

    def test_naive_and_subsecond_values_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Pulse.from_datetime(datetime(2023, 11, 14, 22, 13, 20))
        with self.assertRaises(ValueError):
            Pulse.from_datetime(
                datetime(2023, 11, 14, 22, 13, 20, 1, tzinfo=timezone.utc)
            )

    def test_overflow_is_rejected_before_ffi(self) -> None:
        with self.assertRaises(OverflowError):
            Pulse.from_epoch_seconds((1 << 63) - 1).add_seconds(1)
        edge = Pulse.from_epoch_seconds(-(1 << 63)).sub_seconds(-(1 << 63))
        self.assertEqual(edge.epoch_seconds, 0)


if __name__ == "__main__":
    unittest.main()
