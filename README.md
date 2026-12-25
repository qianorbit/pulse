# Pulse

> Clear, type-aware timestamps for Blood. Every `Pulse` pairs an absolute nanosecond instant with a presentation context — UTC, host-local, a named IANA zone, or a fixed offset — so the same moment can be rendered without ever losing the instant.

## Requirements

- Blood compiler 0.0.23 or compatible
- A host timezone database for local and named-zone operations (`/etc/localtime` and `/usr/share/zoneinfo`)

## Get started

Clone this repository, then run the included example:

```sh
blood run
```

Run the test suite:

```sh
blood test
```

The example creates a UTC timestamp with nanosecond precision and prints it as RFC 3339.

## Core concepts

A `Pulse` stores an absolute `std.time.Timestamp` (nanoseconds since the Unix epoch) plus a `ZoneContext` that controls presentation only:

| Context | Meaning |
| --- | --- |
| `.Utc` | Render in UTC |
| `.HostLocal` | Render in the host's local timezone (DST-aware) |
| `.Iana(name)` | Render in a named IANA zone such as `Europe/Paris` |
| `.Fixed { offset_secs }` | Render at a fixed UTC offset |

The instant is always an absolute point in time; the context only chooses how it is displayed. `Pulse.in_utc`, `Pulse.in_local`, and `Pulse.in_zone` re-contextualize a value without changing the instant.

## Create timestamps

```blood
let utc = Pulse.utc(2026, 12, 31, 23, 59, 0)?
let with_nanos = Pulse.utc_nano(2026, 12, 31, 23, 59, 0, 123456789)?
let local_meeting = Pulse.local(2026, 12, 31, 15, 0, 0)?
let paris = Pulse.zone("Europe/Paris", 2026, 12, 31, 15, 0, 0)?

let now_utc = Pulse.utcnow()
let now_local = Pulse.localnow()
```

`utc` and `utc_nano` read the fields as UTC (the latter with nanosecond precision). `local` and `local_with_policy` read them in the host timezone. `zone` and `zone_with_policy` resolve them against a named IANA zone loaded from the system timezone database. `fixed_offset(dt, offset_secs)` places a wall-clock `DateTime` at an explicit UTC offset.

### DST folds and gaps

A local wall-clock time can be ambiguous (a fall-back fold) or nonexistent (a spring-forward gap). Choose how to resolve them with a `FoldPolicy` and a `GapPolicy`:

```blood
// `wall` is a std.time.DateTime wall-clock reading.
let p = Pulse.local_with_policy(wall, .Earlier, .ShiftForward)?
```

| Policy | Options |
| --- | --- |
| `FoldPolicy` | `.Reject`, `.Earlier`, `.Later` |
| `GapPolicy` | `.Reject`, `.ShiftForward`, `.ShiftBackward` |

The convenience constructors `Pulse.local` and `Pulse.zone` use `.Reject` for both; use the `_with_policy` variants to choose explicitly. Ambiguous or gapped inputs fail with `PulseError.AmbiguousLocal` or `PulseError.GapLocal` when the policy is `.Reject`.

## Do timestamp arithmetic

```blood
let start = Pulse.utc(2026, 12, 31, 23, 59, 0)?
let later = start.add_seconds(90)?
let earlier = start.sub_seconds(30)?
let fine = start.add_nanos(1500)?
```

Arithmetic preserves the context and reports overflow through Blood's error handling. `add` and `sub` also accept a `std.time.Duration`.

## Format and compare

```blood
let a = Pulse.utc(2026, 12, 31, 23, 59, 0)?
let b = a.add_seconds(120)?

let iso = a.to_utc_string()                       // 2026-12-31T23:59:00Z
let rfc = a.to_rfc3339()?                         // RFC 3339 with the context offset
let parsed = Pulse.parse_rfc3339("2026-12-31T23:59:00Z")?

let order = Pulse.compare(a, b)                   // .Less / .Equal / .Greater
let a_is_earlier = Pulse.before(a, b)             // true when a is earlier
```

`to_datetime` converts the instant to a `std.time.DateTime` in the Pulse's context. `parse_rfc3339` normalizes offsets and fractional seconds to the exact UTC instant.

## Use from Python

The Python package is a thin FFI wrapper; the datetime semantics live in Blood. Build the native library from the repository root, then install the package in editable mode:

```sh
blood build --emit cdylib --emit-header pulse.h
python -m pip install -e ./python
```

On Linux the package looks for `libpulse.so` in the repository root. If the library is elsewhere, point `PULSE_LIBRARY` at its full path (use the platform's library filename, such as `libpulse.dylib` on macOS or `pulse.dll` on Windows):

```sh
export PULSE_LIBRARY="$PWD/libpulse.so"
```

```python
from datetime import datetime, timezone
from pulse import Pulse

start = Pulse.from_datetime(datetime(2026, 12, 31, 23, 59, 0, tzinfo=timezone.utc))
later = start.add_seconds(90)
earlier = later.sub_seconds(30)

print(start.isoformat())    # 2026-12-31T23:59:00Z
print(later.to_datetime())  # 2027-01-01 00:00:30+00:00
```

`Pulse.from_epoch_seconds(value)` is also available when you already have a Unix timestamp. `from_datetime` requires a timezone-aware `datetime` with whole-second precision; naive and sub-second values are rejected at the FFI boundary. The Python wrapper performs whole-second UTC epoch arithmetic through the native ABI; the local-time, IANA-zone, DST, and sub-second behaviour above is provided by the Blood API.

## API reference

| API | Purpose |
| --- | --- |
| `Pulse.utc(y, mo, d, h, mi, s)` | Build a UTC timestamp (whole seconds) |
| `Pulse.utc_nano(y, mo, d, h, mi, s, nano)` | Build a UTC timestamp with nanoseconds |
| `Pulse.from_utc(dt)` / `Pulse.from_timestamp(ts)` | Build from a `DateTime` / `Timestamp` |
| `Pulse.local(y, ...)` / `Pulse.local_with_policy(dt, fold, gap)` | Build from host-local wall time |
| `Pulse.zone(name, ...)` / `Pulse.zone_with_policy(name, dt, fold, gap)` | Build from a named IANA zone |
| `Pulse.fixed_offset(dt, offset_secs)` | Build at a fixed UTC offset |
| `Pulse.utcnow()` / `Pulse.localnow()` | Current instant in UTC / host-local context |
| `Pulse.in_utc(p)` / `Pulse.in_local(p)` / `Pulse.in_zone(p, name)` | Re-contextualize without changing the instant |
| `Pulse.add(p, dur)` / `Pulse.sub(p, dur)` | Add or subtract a `std.time.Duration` |
| `Pulse.add_nanos(p, n)` / `Pulse.add_seconds(p, n)` | Add nanoseconds / seconds |
| `Pulse.to_datetime(p)` | Convert to a `DateTime` in the context |
| `Pulse.to_utc_string(p)` / `Pulse.to_rfc3339(p)` | Format as RFC 3339 |
| `Pulse.parse_rfc3339(text)` | Parse RFC 3339 into a Pulse |
| `Pulse.compare(a, b)` / `Pulse.before(a, b)` / `Pulse.after(a, b)` | Compare instants |

Invalid date or time fields fail with `std.Malformed`; DST choices fail with `PulseError`. Operations that need the system clock or timezone declare their Blood effects in their signatures.

## Project status

Pulse is an early-stage project. Its API is small and may change as the project develops. Named IANA zones are resolved from the host timezone database, so the target host must provide the required zones.
