# Pulse

> Clear, type-aware timestamps for Blood. Create UTC or host-local instants, do arithmetic, format them, and compare them without mixing timestamp contexts by accident.

## Requirements

- Blood compiler 0.0.22 or compatible
- A supported host environment for local-time operations

## Get started

Clone this repository, then run the included example:

```sh
blood run
```

Run the test suite:

```sh
blood test
```

The example creates a UTC timestamp and prints it with its context label.

## Use from Python

The Python package requires Python 3.10 or newer. Build the native library from the repository root, then install the package in editable mode:

```sh
blood build --emit cdylib --emit-header pulse.h
python -m pip install -e ./python
```

On Linux, the package looks for `libpulse.so` in the repository root. If the library is elsewhere, point `PULSE_LIBRARY` to its full path (use the platform's generated library filename, such as `libpulse.dylib` on macOS or `pulse.dll` on Windows):

```sh
export PULSE_LIBRARY="$PWD/libpulse.so"
```

```python
from datetime import datetime, timezone
from pulse import Pulse

start = Pulse.from_datetime(datetime(2026, 12, 31, 23, 59, 0, tzinfo=timezone.utc))
later = start.add_seconds(90)
earlier = later.sub_seconds(30)

print(start.isoformat())            # 2026-12-31T23:59:00Z
print(later.to_datetime())         # 2027-01-01 00:00:30+00:00
print(earlier.epoch_seconds)
```

`Pulse.from_epoch_seconds(value)` is also available when you already have a Unix timestamp. `from_datetime` requires a timezone-aware `datetime` with whole-second precision; naive and sub-second values are rejected. The native Blood API currently performs whole-second UTC epoch arithmetic only. Python's standard library handles datetime conversion and display; Blood-backed local-time, IANA-zone, DST, and sub-second operations are not currently provided by the Python package.

## Create timestamps

```blood
let deadline = Pulse.utc(2026, 12, 31, 23, 59, 0)?
let local_meeting = Pulse.local(2026, 12, 31, 15, 0, 0)?
let named_meeting = Pulse.zone("Europe/Paris", 2026, 12, 31, 15, 0, 0)?

let current_utc = Pulse.utcnow()
let current_local = Pulse.localnow()
```

`utc` interprets the supplied fields as UTC. `local` interprets them using the host's local timezone. `utcnow` and `localnow` return the current instant in the corresponding context.

### Named-zone limitation

`Pulse.zone(name, ...)` currently resolves the supplied wall-clock fields using the host's local timezone and retains `name` as the display label. It does **not** currently ship or consult a complete IANA timezone database, so it does not guarantee that a name such as `Europe/Paris` determines the correct offset on every host. Use `Pulse.local` when you specifically want host-local timezone rules, including host DST behavior.

## Do timestamp arithmetic

```blood
let start = Pulse.utc(2026, 12, 31, 23, 59, 0)?
let after_two_minutes = start.add_secs(120)
let before_one_minute = start.sub_secs(60)

// Duration-based operations are also available.
let after_ninety_seconds = start.add(std.time.seconds(90))?
let one_minute_earlier = start.sub(std.time.seconds(60))?
```

Arithmetic preserves the timestamp's UTC, local, or named-zone context. `add` and `sub` report overflow through Blood's error handling; the second-based convenience functions return a `Pulse` directly.

## Format and compare

```blood
let a = Pulse.utc(2026, 12, 31, 23, 59, 0)?
let b = a.add_secs(120)

let iso = a.to_string()          // 2026-12-31T23:59:00Z
let labeled = a.to_string_zoned() // 2026-12-31T23:59:00Z [UTC]
let context = a.zone_label()     // UTC

if a < b {
    // Pulse values can be compared and sorted.
}
```

`to_string()` returns an RFC 3339 UTC rendering of the instant. `to_string_zoned()` adds the stored context label. Comparisons and ordering are available for `Pulse` values.

## API reference

| API | Purpose |
| --- | --- |
| `Pulse.utc(y, mo, d, h, mi, s)` | Build a UTC timestamp |
| `Pulse.local(y, mo, d, h, mi, s)` | Build a timestamp from host-local wall time |
| `Pulse.zone(name, y, mo, d, h, mi, s)` | Build a named-label timestamp using host-local resolution (see limitation above) |
| `Pulse.utcnow()` / `Pulse.localnow()` | Get the current instant in UTC / host-local context |
| `value.add(duration)` / `value.sub(duration)` | Add or subtract a `std.time.Duration` |
| `value.add_secs(n)` / `value.sub_secs(n)` | Add or subtract seconds |
| `value.to_string()` | Format the instant as RFC 3339 UTC |
| `value.to_string_zoned()` | Format the instant with its context label |
| `value.zone_label()` | Read `UTC`, `Local`, or the supplied zone name |
| `a < b`, `a == b`, `values.sort()` | Compare and sort timestamps |

Invalid date or time fields fail with `std.Malformed`. Operations that need the system clock or local timezone declare their Blood effects in their signatures.

## Project status

Pulse is an early-stage project. Its current API is small and may change as the project develops. The named-zone behavior described above is intentionally limited; do not rely on it for IANA-zone scheduling or compliance-sensitive calculations.
