# Pulse

> Nanosecond-precision timestamps with explicit timezone context — for Blood, and for Python through a native library.

Every `Pulse` value is an absolute instant plus a *presentation context*. The instant never changes when you change how it is displayed, so you cannot silently mix a UTC reading with a local one. Daylight-saving folds and gaps are never guessed: you choose a policy, and Pulse tells you exactly what happened.

All datetime semantics live in Blood — civil-to-instant conversion, IANA zone and DST resolution, RFC 3339 formatting and parsing, arithmetic and comparison. The Python package is a thin binding over the compiled library, so both languages produce identical results.

## Requirements

- Blood compiler **0.0.23**
- Python 3.10 or newer (only if you use the Python binding)
- Timezone data for named zones: the repository ships a bundled set, and the POSIX system directory is used as a fallback (see [Timezone data](#timezone-data))

## Quick start (Blood)

```sh
blood run     # print the bundled example
blood test    # run the test suite
```

## Timezone data

Named IANA zones need TZif data. Pulse looks for it in this order:

1. `PULSE_TZDIR`, when the environment variable is set and non-empty
2. The system zoneinfo directory, `/usr/share/zoneinfo`

This repository bundles a small set of high-traffic zones so named zones work on Windows, which has no `/usr/share/zoneinfo`:

| Zone | Zone | Zone |
| --- | --- | --- |
| `Etc/UTC` | `Europe/London` | `Europe/Berlin` |
| `Europe/Paris` | `America/New_York` | `America/Chicago` |
| `America/Denver` | `America/Los_Angeles` | `Asia/Shanghai` |
| `Asia/Tokyo` | `Asia/Kolkata` | `Australia/Sydney` |

The Python binding sets `PULSE_TZDIR` to that bundled directory when you have not set it yourself, so named zones work out of the box. A pure-Blood consumer should set `PULSE_TZDIR` or have system zoneinfo available.

Host-local time (`Pulse.local`, `Pulse.localnow`, the `.Local` context) needs no data files at all — it asks the operating system, which on Windows means the dynamic timezone API.

A zone outside the bundled set is resolved from system zoneinfo when present. If neither source has it, the call fails with `ZoneDataError` (Python) or `std.sys.IoError` (Blood) rather than silently falling back to UTC.

## Core concepts

A `Pulse` holds an absolute `std.time.Timestamp` (signed nanoseconds since the Unix epoch) plus a `ZoneContext` that only affects presentation:

| Context | Meaning |
| --- | --- |
| `.Utc` | Render in UTC |
| `.HostLocal` | Render in the host's local timezone, DST-aware |
| `.Iana(name)` | Render in a named IANA zone such as `Europe/Paris` |
| `.Fixed { offset_secs }` | Render at a fixed UTC offset |

`Pulse.in_utc`, `Pulse.in_local` and `Pulse.in_zone` change the context without touching the instant.

## Create timestamps

```blood
let deadline   = Pulse.utc(2026, 12, 31, 23, 59, 0)?
let precise    = Pulse.utc_nano(2026, 12, 31, 23, 59, 0, 123456789)?
let meeting    = Pulse.local(2026, 12, 31, 15, 0, 0)?
let paris      = Pulse.zone("Europe/Paris", 2026, 12, 31, 15, 0, 0)?

let now_utc    = Pulse.utcnow()
let now_local  = Pulse.localnow()
```

`utc` reads the fields as UTC and `utc_nano` adds nanosecond precision. `local` reads them in the host timezone; `zone` reads them in a named IANA zone. `fixed_offset` places a wall-clock reading at an explicit offset.

You can also build from an instant you already have:

```blood
let from_ts = Pulse.from_timestamp(std.time.Timestamp { ns: 1577934245123456789i64 })
let parsed  = Pulse.parse_rfc3339("2026-11-06T22:05:00.125+01:00")?
```

## Daylight-saving folds and gaps

A wall-clock time can occur twice when clocks fall back, or not exist at all when they spring forward. Pulse refuses to guess. Pick a policy:

| Enum | Options |
| --- | --- |
| `FoldPolicy` | `.Reject`, `.Earlier`, `.Later` |
| `GapPolicy` | `.Reject`, `.ShiftForward`, `.ShiftBackward` |

```blood
// 2024-10-27 02:30 occurs twice in Europe/Paris.
let first  = Pulse.zone_with_policy("Europe/Paris", wall, .Earlier, .Reject)?
let second = Pulse.zone_with_policy("Europe/Paris", wall, .Later, .Reject)?

// 2024-03-31 02:30 never occurs in Europe/Paris.
let forward = Pulse.zone_with_policy("Europe/Paris", gap, .Reject, .ShiftForward)?
```

The convenience constructors `Pulse.local` and `Pulse.zone` use `.Reject` for both policies. With rejection, an ambiguous input fails `PulseError.AmbiguousLocal` and a nonexistent one fails `PulseError.GapLocal`. Formatting can also fail `PulseError.OffsetNotMinuteAligned` or `PulseError.OffsetOutOfRange` when an offset cannot be written as `±HH:MM`.

## Arithmetic

```blood
let later   = start.add_seconds(90)?
let earlier = start.sub(std.time.seconds(30))?
let fine    = start.add_nanos(1500)?
```

Arithmetic preserves the context and reports overflow through `std.Overflow` rather than wrapping.

## Format, parse and compare

```blood
let iso    = a.to_utc_string()          // 2026-12-31T23:59:00Z
let zoned  = a.to_rfc3339()?            // RFC 3339 at the context offset
let fields = a.to_datetime()            // std.time.DateTime in the context

let order  = Pulse.compare(a, b)        // .Less / .Equal / .Greater
```

`parse_rfc3339` accepts offsets and fractional seconds and normalizes everything to the exact UTC instant.

## Python

### Install

Build the native library from the repository root, then install the package:

```sh
blood build --emit cdylib --emit-header pulse.h
python -m pip install -e ./python
```

The binding looks for `libpulse.so` (or `libpulse.dylib`, `pulse.dll`) next to the package and in the repository root. Point `PULSE_LIBRARY` at the file when it lives elsewhere:

```sh
export PULSE_LIBRARY="$PWD/libpulse.so"
```

### Use

```python
from pulse import Pulse, FoldPolicy, GapPolicy, GapLocalError

# Nanosecond precision.
start = Pulse.utc(2020, 1, 2, 3, 4, 5, nano=123456789)
print(start.to_utc_string())        # 2020-01-02T03:04:05.123456789Z
print(start.timestamp_ns)           # 1577934245123456789

# A named IANA zone, resolved from the host timezone database.
paris = Pulse.zone("Europe/Paris", 2024, 7, 15, 12, 0, 0)
print(paris.to_rfc3339())           # 2024-07-15T12:00:00+02:00
print(paris.to_fields().is_dst)     # True

# A fold: the same wall time, two instants. You choose.
fold = Pulse.zone_with_policy(
    "Europe/Paris", FoldPolicy.EARLIER, GapPolicy.REJECT, 2024, 10, 27, 2, 30, 0,
)
print(fold.timestamp_ns)            # 1729989000000000000

# Rejecting a gap raises instead of inventing a time.
try:
    Pulse.zone_with_policy(
        "Europe/Paris", FoldPolicy.REJECT, GapPolicy.REJECT, 2024, 3, 31, 2, 30, 0,
    )
except GapLocalError:
    print("that wall time never happened")

# Arithmetic and round-tripping.
later = start.add_seconds(90)
text  = later.to_rfc3339()
same  = Pulse.parse_rfc3339(text)
assert same.timestamp_ns == later.timestamp_ns
```

`to_fields()` returns `Fields(year, month, day, hour, minute, second, nano, offset_secs, is_dst)` — every value computed by Blood. `to_datetime()` only packs those fields into a `datetime`; it performs no arithmetic and no timezone maths.

### Exceptions

Blood reports a status code for each call; the binding maps it to a Python exception.

| Code | Exception | Raised when |
| --- | --- | --- |
| -1 | `MalformedInputError` (`ValueError`) | a field is out of range, or RFC 3339 text cannot be parsed |
| -2 | `AmbiguousLocalError` | the wall time occurs twice and the fold policy is `REJECT` |
| -3 | `GapLocalError` | the wall time does not exist and the gap policy is `REJECT` |
| -4 | `OffsetNotAlignedError` | the offset is not a whole number of minutes |
| -5 | `OffsetOutOfRangeError` | the offset is outside ±23:59 |
| -6 | `OverflowError` | the result leaves the representable range |
| -7, -8 | `ZoneDataError` | TZif data is invalid, or the zone is unknown or unreadable |
| -9, -10 | `InvalidArgumentError` (`ValueError`) | an argument is missing or unusable |

All of these except `OverflowError` derive from `PulseError`.

## API reference

### Blood

| API | Purpose |
| --- | --- |
| `Pulse.utc(y, mo, d, h, mi, s)` | UTC instant from civil fields |
| `Pulse.utc_nano(y, mo, d, h, mi, s, nano)` | UTC instant with nanoseconds |
| `Pulse.from_utc(dt)` / `Pulse.from_timestamp(ts)` | From a `DateTime` / `Timestamp` |
| `Pulse.local(y, ...)` / `Pulse.local_with_policy(dt, fold, gap)` | Host-local wall time |
| `Pulse.zone(name, ...)` / `Pulse.zone_with_policy(name, dt, fold, gap)` | Named IANA zone wall time |
| `Pulse.fixed_offset(dt, offset_secs)` | Wall time at a fixed offset |
| `Pulse.utcnow()` / `Pulse.localnow()` | Current instant read from the system clock |
| `Pulse.in_utc(p)` / `Pulse.in_local(p)` / `Pulse.in_zone(p, name)` | Re-contextualize, instant unchanged |
| `Pulse.add(p, dur)` / `Pulse.sub(p, dur)` | Duration arithmetic |
| `Pulse.add_nanos(p, n)` / `Pulse.add_seconds(p, n)` | Nanosecond / second arithmetic |
| `Pulse.to_datetime(p)` | `DateTime` in the context |
| `Pulse.to_utc_string(p)` / `Pulse.to_rfc3339(p)` | RFC 3339 rendering |
| `Pulse.parse_rfc3339(text)` | Parse RFC 3339 into a `Pulse` |
| `Pulse.compare(a, b)` / `Pulse.before(a, b)` / `Pulse.after(a, b)` / `Pulse.same_instant(a, b)` | Comparison |

### Python

| API | Purpose |
| --- | --- |
| `Pulse.utc(y, mo, d, h=0, mi=0, s=0, nano=0)` | UTC instant (alias `utc_nano`) |
| `Pulse.local(...)` / `Pulse.local_with_policy(fold, gap, ...)` | Host-local wall time |
| `Pulse.zone(name, ...)` / `Pulse.zone_with_policy(name, fold, gap, ...)` | Named IANA zone wall time |
| `Pulse.fixed_offset(..., offset_secs=0)` | Wall time at a fixed offset |
| `Pulse.from_epoch_ns(ns, context=Context.UTC, offset_secs=0)` | From nanoseconds (alias `from_timestamp`) |
| `Pulse.from_epoch_seconds(s)` / `Pulse.from_datetime(dt)` | From seconds / an aware `datetime` |
| `Pulse.utcnow()` / `Pulse.localnow()` / `Pulse.now(context)` | Current instant |
| `Pulse.parse_rfc3339(text)` | Parse RFC 3339 |
| `.in_utc()` / `.in_local()` / `.in_zone(name)` / `.in_fixed_offset(offset_secs)` | Re-contextualize |
| `.add_nanoseconds(n)` / `.add_seconds(n)` / `.sub_nanoseconds(n)` / `.sub_seconds(n)` | Arithmetic |
| `.add(duration)` / `.sub(duration)` | Arithmetic with an object exposing `.ns` |
| `.to_fields()` | `Fields` tuple in the current context |
| `.to_rfc3339()` / `.isoformat()` / `.to_utc_string()` | RFC 3339 rendering |
| `.to_datetime()` | Pack the fields into a `datetime` |
| `.compare(other)` / `.before(other)` / `.after(other)` / `.same_instant(other)` | Comparison, plus the usual operators |
| `.instant_ns` / `.timestamp_ns` / `.context` / `.offset_secs` / `.zone_name` | Properties |

## Limits

- An instant is a signed 64-bit count of nanoseconds, so the representable range is roughly 1677–2262.
- Leap seconds are ignored, matching Unix time.
- Named zones read TZif data from `PULSE_TZDIR` or the system zoneinfo directory. The bundled set covers 12 common zones; anything else needs system data or your own `PULSE_TZDIR`.
- Host-local time needs no data files on any platform; it uses the operating system's own timezone API.
- A machine with neither bundled nor system zoneinfo can still use UTC and fixed offsets.
- The Python binding reads the zone name from its own state, so keep it in mind when you serialize values across processes.
