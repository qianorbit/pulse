"""Python wrapper for Pulse's full Blood datetime ABI.

Every datetime semantic -- civil-to-instant conversion, IANA zone and DST
resolution, RFC3339 formatting/parsing, field extraction, arithmetic and
comparison -- is computed in Blood. This module only marshals values across
the C boundary and maps Blood's status codes to exceptions.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import enum
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, NamedTuple, Optional

__version__ = "0.0.1"


def _default_tzdir() -> None:
    """Point ``PULSE_TZDIR`` at bundled tzdata unless the user set it.

    The Blood core resolves named IANA zones from ``PULSE_TZDIR`` when set and
    otherwise falls back to the POSIX system directory. Windows has no
    ``/usr/share/zoneinfo``, so the bundled set makes named zones work there
    out of the box; on POSIX hosts the system data still wins for any zone
    missing from the bundle because the Blood resolver falls through.
    """
    bundled = Path(__file__).resolve().parent.parent.parent / "tzdata"
    if bundled.is_dir():
        os.environ.setdefault("PULSE_TZDIR", str(bundled))


_default_tzdir()


# --------------------------------------------------------------------------
# Enums (numeric values match the Blood ABI exactly)
# --------------------------------------------------------------------------

class Context(enum.IntEnum):
    UTC = 0
    LOCAL = 1
    IANA = 2
    FIXED = 3


class FoldPolicy(enum.IntEnum):
    REJECT = 0
    EARLIER = 1
    LATER = 2


class GapPolicy(enum.IntEnum):
    REJECT = 0
    SHIFT_FORWARD = 1
    SHIFT_BACKWARD = 2


# --------------------------------------------------------------------------
# Exceptions
# --------------------------------------------------------------------------

class PulseError(Exception):
    """Base class for all Blood-side Pulse errors."""


class MalformedInputError(PulseError, ValueError):
    """Blood returned -1: a field is outside its valid range."""


class AmbiguousLocalError(PulseError):
    """Blood returned -2: the local wall time occurs twice (DST fall-back)."""


class GapLocalError(PulseError):
    """Blood returned -3: the local wall time does not exist (DST spring-forward)."""


class OffsetNotAlignedError(PulseError):
    """Blood returned -4: the offset is not a whole number of minutes."""


class OffsetOutOfRangeError(PulseError):
    """Blood returned -5: the UTC offset is outside +/- 23:59."""


class ZoneDataError(PulseError):
    """Blood returned -7 or -8: TZif data could not be parsed or the zone is unknown."""


class InvalidArgumentError(PulseError, ValueError):
    """Blood returned -9: an argument is null or otherwise invalid."""


_STATUS_MAP: Final = {
    -1: MalformedInputError,
    -2: AmbiguousLocalError,
    -3: GapLocalError,
    -4: OffsetNotAlignedError,
    -5: OffsetOutOfRangeError,
    -6: OverflowError,
    -7: ZoneDataError,
    -8: ZoneDataError,
    -9: InvalidArgumentError,
    -10: InvalidArgumentError,
}


# --------------------------------------------------------------------------
# ctypes structures (layouts fixed by the generated C header)
# --------------------------------------------------------------------------

class PulseValue(ctypes.Structure):
    _fields_ = [
        ("instant_ns", ctypes.c_int64),
        ("context", ctypes.c_uint8),
        ("offset_secs", ctypes.c_int32),
        ("reserved", ctypes.c_uint32),
    ]


class PulseFields(ctypes.Structure):
    _fields_ = [
        ("year", ctypes.c_int32),
        ("month", ctypes.c_uint8),
        ("day", ctypes.c_uint8),
        ("hour", ctypes.c_uint8),
        ("minute", ctypes.c_uint8),
        ("second", ctypes.c_uint8),
        ("nano", ctypes.c_uint32),
        ("offset_secs", ctypes.c_int32),
        ("is_dst", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8 * 3),
    ]


assert ctypes.sizeof(PulseValue) == 24, "PulseValue layout mismatch"
assert ctypes.sizeof(PulseFields) == 24, "PulseFields layout mismatch"


# --------------------------------------------------------------------------
# Native library loading
# --------------------------------------------------------------------------

def _library_names() -> tuple:
    if sys.platform == "darwin":
        return ("libpulse.dylib",)
    if os.name == "nt":
        return ("pulse.dll", "libpulse.dll")
    return ("libpulse.so",)


def _load_library() -> ctypes.CDLL:
    override = os.environ.get("PULSE_LIBRARY")
    candidates = [override] if override else []
    here = Path(__file__).resolve().parent
    repo_root = here.parents[1]
    for directory in (here, repo_root):
        candidates.extend(str(directory / name) for name in _library_names())
    found = ctypes.util.find_library("pulse")
    if found:
        candidates.append(found)

    errors = []
    for candidate in candidates:
        if not candidate:
            continue
        try:
            return ctypes.CDLL(candidate)
        except OSError as error:
            errors.append(f"{candidate}: {error}")
    detail = "; ".join(errors) if errors else "no candidate paths"
    raise RuntimeError(
        "Could not load Pulse's Blood library. Build it with "
        "`blood build --emit cdylib --emit-header pulse.h` from the repository "
        f"root and set PULSE_LIBRARY if needed. Tried: {detail}"
    )


_native = None


def _get_native() -> ctypes.CDLL:
    global _native
    if _native is None:
        lib = _load_library()
        _configure(lib)
        _native = lib
    return _native


_U8P = ctypes.POINTER(ctypes.c_uint8)
_VALP = ctypes.POINTER(PulseValue)
_FLDP = ctypes.POINTER(PulseFields)
_I64P = ctypes.POINTER(ctypes.c_int64)
_I32P = ctypes.POINTER(ctypes.c_int32)


def _configure(lib: ctypes.CDLL) -> None:
    c_u8 = ctypes.c_uint8
    c_i32 = ctypes.c_int32
    sz = ctypes.c_size_t

    lib.pulse_from_epoch_ns.restype = c_i32
    lib.pulse_from_epoch_ns.argtypes = [ctypes.c_int64, c_u8, c_i32, _U8P, sz, _VALP]

    lib.pulse_from_civil.restype = c_i32
    lib.pulse_from_civil.argtypes = [
        c_u8, _U8P, sz,
        c_i32, c_u8, c_u8, c_u8, c_u8, c_u8, ctypes.c_uint32,
        c_i32, c_u8, c_u8, _VALP,
    ]

    lib.pulse_now.restype = c_i32
    lib.pulse_now.argtypes = [c_u8, c_i32, _VALP]

    lib.pulse_parse_rfc3339.restype = c_i32
    lib.pulse_parse_rfc3339.argtypes = [_U8P, sz, _VALP]

    lib.pulse_in_context.restype = c_i32
    lib.pulse_in_context.argtypes = [_VALP, c_u8, c_i32, _VALP]

    lib.pulse_add_ns.restype = c_i32
    lib.pulse_add_ns.argtypes = [_VALP, ctypes.c_int64, _VALP]

    lib.pulse_compare.restype = c_i32
    lib.pulse_compare.argtypes = [_VALP, _VALP, _I32P]

    lib.pulse_format_rfc3339.restype = c_i32
    lib.pulse_format_rfc3339.argtypes = [_VALP, _U8P, sz, _U8P, sz, _I64P]

    lib.pulse_format_utc.restype = c_i32
    lib.pulse_format_utc.argtypes = [_VALP, _U8P, sz, _I64P]

    lib.pulse_to_fields.restype = c_i32
    lib.pulse_to_fields.argtypes = [_VALP, _U8P, sz, _FLDP]

    lib.pulse_add_seconds.restype = ctypes.c_int64
    lib.pulse_add_seconds.argtypes = [ctypes.c_int64, ctypes.c_int64]
    lib.pulse_sub_seconds.restype = ctypes.c_int64
    lib.pulse_sub_seconds.argtypes = [ctypes.c_int64, ctypes.c_int64]
    lib.pulse_abi_identity.restype = ctypes.c_int64
    lib.pulse_abi_identity.argtypes = [ctypes.c_int64]


# --------------------------------------------------------------------------
# Call helpers
# --------------------------------------------------------------------------

def _check(status: int) -> None:
    if status == 0:
        return
    cls = _STATUS_MAP.get(status, PulseError)
    if cls is OverflowError:
        raise OverflowError("pulse: instant would overflow the Blood i64 nanosecond range")
    raise cls(f"pulse: Blood returned status {status}")


def _zone_ptr(name: Optional[str]):
    """Return (pointer, length) for a UTF-8 zone name, or (None, 0)."""
    if name is None:
        return None, 0
    encoded = name.encode("utf-8")
    buf = (ctypes.c_uint8 * len(encoded)).from_buffer_copy(encoded)
    return buf, len(encoded)


def _format_zoned(lib, value: PulseValue, name: Optional[str]) -> str:
    """Render RFC 3339 using the instant's context offset (Blood computes it)."""
    name_ptr, name_len = _zone_ptr(name)
    cap = 64
    while True:
        buf = (ctypes.c_uint8 * cap)()
        written = ctypes.c_int64(0)
        status = lib.pulse_format_rfc3339(value, name_ptr, ctypes.c_size_t(name_len),
                                          buf, ctypes.c_size_t(cap), ctypes.byref(written))
        if status == -10:
            cap = max(int(written.value), cap * 2)
            continue
        _check(status)
        return bytes(buf[: int(written.value)]).decode("ascii")


def _format_utc(lib, value: PulseValue) -> str:
    """Render RFC 3339 in UTC (Blood formats it)."""
    cap = 64
    while True:
        buf = (ctypes.c_uint8 * cap)()
        written = ctypes.c_int64(0)
        status = lib.pulse_format_utc(value, buf, ctypes.c_size_t(cap), ctypes.byref(written))
        if status == -10:
            cap = max(int(written.value), cap * 2)
            continue
        _check(status)
        return bytes(buf[: int(written.value)]).decode("ascii")


# --------------------------------------------------------------------------
# Field tuple returned by Blood
# --------------------------------------------------------------------------

class Fields(NamedTuple):
    year: int
    month: int
    day: int
    hour: int
    minute: int
    second: int
    nano: int
    offset_secs: int
    is_dst: bool


# --------------------------------------------------------------------------
# Public value type
# --------------------------------------------------------------------------

class Pulse:
    """An absolute instant plus the context it is presented in.

    All arithmetic, timezone resolution, DST handling and formatting are
    performed by Blood; this object only carries state across calls.
    """

    __slots__ = ("_instant_ns", "_context", "_offset_secs", "_zone_name")

    def __init__(self, instant_ns: int, context: Context = Context.UTC,
                 offset_secs: int = 0, zone_name: Optional[str] = None) -> None:
        self._instant_ns = int(instant_ns)
        self._context = Context(context)
        self._offset_secs = int(offset_secs)
        self._zone_name = zone_name

    # -- properties --------------------------------------------------------
    @property
    def instant_ns(self) -> int:
        return self._instant_ns

    @property
    def timestamp_ns(self) -> int:
        return self._instant_ns

    @property
    def context(self) -> Context:
        return self._context

    @property
    def offset_secs(self) -> int:
        return self._offset_secs

    @property
    def zone_name(self) -> Optional[str]:
        return self._zone_name

    # -- marshalling -------------------------------------------------------
    def _value(self) -> PulseValue:
        return PulseValue(
            instant_ns=self._instant_ns,
            context=ctypes.c_uint8(int(self._context)),
            offset_secs=ctypes.c_int32(self._offset_secs),
            reserved=ctypes.c_uint32(0),
        )

    @classmethod
    def _wrap(cls, value: PulseValue, zone_name: Optional[str] = None) -> "Pulse":
        return cls(
            instant_ns=int(value.instant_ns),
            context=Context(int(value.context)),
            offset_secs=int(value.offset_secs),
            zone_name=zone_name,
        )

    @classmethod
    def _from_civil(cls, context: Context, zone_name: Optional[str],
                    year: int, month: int, day: int,
                    hour: int, minute: int, second: int, nano: int,
                    offset_secs: int, fold: FoldPolicy, gap: GapPolicy) -> "Pulse":
        lib = _get_native()
        name_ptr, name_len = _zone_ptr(zone_name)
        out = PulseValue()
        _check(lib.pulse_from_civil(
            ctypes.c_uint8(int(context)), name_ptr, ctypes.c_size_t(name_len),
            ctypes.c_int32(year),
            ctypes.c_uint8(month), ctypes.c_uint8(day),
            ctypes.c_uint8(hour), ctypes.c_uint8(minute), ctypes.c_uint8(second),
            ctypes.c_uint32(nano), ctypes.c_int32(offset_secs),
            ctypes.c_uint8(int(fold)), ctypes.c_uint8(int(gap)),
            ctypes.byref(out),
        ))
        return cls._wrap(out, zone_name)

    # -- constructors ------------------------------------------------------
    @classmethod
    def utc(cls, year, month, day, hour=0, minute=0, second=0, nano=0):
        """A UTC instant built from civil fields (nanoseconds supported)."""
        return cls._from_civil(Context.UTC, None, year, month, day,
                               hour, minute, second, nano, 0,
                               FoldPolicy.REJECT, GapPolicy.REJECT)

    utc_nano = utc

    @classmethod
    def local(cls, year, month, day, hour=0, minute=0, second=0, nano=0):
        """A host-local wall time; DST folds and gaps are rejected."""
        return cls.local_with_policy(FoldPolicy.REJECT, GapPolicy.REJECT,
                                     year, month, day, hour, minute, second, nano)

    @classmethod
    def local_with_policy(cls, fold, gap, year, month, day, hour=0, minute=0, second=0, nano=0):
        """A host-local wall time with explicit DST fold/gap policies."""
        return cls._from_civil(Context.LOCAL, None, year, month, day,
                               hour, minute, second, nano, 0,
                               FoldPolicy(fold), GapPolicy(gap))

    @classmethod
    def zone(cls, name, year, month, day, hour=0, minute=0, second=0, nano=0):
        """A named IANA zone wall time; DST folds and gaps are rejected."""
        return cls.zone_with_policy(name, FoldPolicy.REJECT, GapPolicy.REJECT,
                                    year, month, day, hour, minute, second, nano)

    @classmethod
    def zone_with_policy(cls, name, fold, gap, year, month, day, hour=0, minute=0, second=0, nano=0):
        """A named IANA zone wall time with explicit DST fold/gap policies."""
        if not isinstance(name, str) or not name:
            raise InvalidArgumentError("zone name must be a non-empty string")
        return cls._from_civil(Context.IANA, name, year, month, day,
                               hour, minute, second, nano, 0,
                               FoldPolicy(fold), GapPolicy(gap))

    @classmethod
    def fixed_offset(cls, year, month, day, hour=0, minute=0, second=0, nano=0, offset_secs=0):
        """A wall-clock reading at an explicit UTC offset."""
        return cls._from_civil(Context.FIXED, None, year, month, day,
                               hour, minute, second, nano, offset_secs,
                               FoldPolicy.REJECT, GapPolicy.REJECT)

    @classmethod
    def from_epoch_ns(cls, ns, context=Context.UTC, offset_secs=0):
        """An instant from nanoseconds since the Unix epoch."""
        lib = _get_native()
        out = PulseValue()
        _check(lib.pulse_from_epoch_ns(
            ctypes.c_int64(ns), ctypes.c_uint8(int(context)),
            ctypes.c_int32(offset_secs), None, ctypes.c_size_t(0),
            ctypes.byref(out),
        ))
        return cls._wrap(out)

    from_timestamp = from_epoch_ns

    @classmethod
    def from_epoch_seconds(cls, seconds):
        return cls.from_epoch_ns(int(seconds) * 1_000_000_000)

    @classmethod
    def from_datetime(cls, value):
        """Build a UTC instant from an aware, whole-second datetime.

        Python is used only to read the fields; Blood performs the conversion.
        """
        from datetime import datetime as _dt
        if not isinstance(value, _dt):
            raise TypeError("value must be a datetime")
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("datetime must be timezone-aware")
        if value.microsecond:
            raise ValueError("datetime must have whole-second precision")
        # Shift to UTC civil fields; the arithmetic is a fixed offset shift,
        # which Blood then re-derives from the civil fields.
        offset = int(value.utcoffset().total_seconds())
        return cls.fixed_offset(value.year, value.month, value.day,
                                value.hour, value.minute, value.second, 0,
                                offset).in_utc()

    @classmethod
    def now(cls, context=Context.UTC):
        """The current instant, read from Blood's clock."""
        lib = _get_native()
        out = PulseValue()
        _check(lib.pulse_now(ctypes.c_uint8(int(context)), ctypes.c_int32(0), ctypes.byref(out)))
        return cls._wrap(out)

    @classmethod
    def utcnow(cls):
        return cls.now(Context.UTC)

    @classmethod
    def localnow(cls):
        return cls.now(Context.LOCAL)

    @classmethod
    def parse_rfc3339(cls, text):
        """Parse RFC 3339 text (with offset and optional fraction) in Blood."""
        if not isinstance(text, str):
            raise TypeError("text must be a string")
        encoded = text.encode("ascii")
        buf = (ctypes.c_uint8 * len(encoded)).from_buffer_copy(encoded)
        lib = _get_native()
        out = PulseValue()
        _check(lib.pulse_parse_rfc3339(buf, ctypes.c_size_t(len(encoded)), ctypes.byref(out)))
        return cls._wrap(out)

    # -- re-contextualisation (instant unchanged) --------------------------
    def _recontext(self, context, zone_name=None):
        lib = _get_native()
        name_ptr, name_len = _zone_ptr(zone_name)
        out = PulseValue()
        _check(lib.pulse_in_context(
            ctypes.byref(self._value()), ctypes.c_uint8(int(context)),
            ctypes.c_int32(self._offset_secs), ctypes.byref(out),
        ))
        return Pulse._wrap(out, zone_name)

    def in_utc(self):
        return self._recontext(Context.UTC)

    def in_local(self):
        return self._recontext(Context.LOCAL)

    def in_zone(self, name):
        if not isinstance(name, str) or not name:
            raise InvalidArgumentError("zone name must be a non-empty string")
        return self._recontext(Context.IANA, name)

    def in_fixed_offset(self, offset_secs):
        result = self._recontext(Context.FIXED)
        return Pulse(result.instant_ns, Context.FIXED, offset_secs, None)

    # -- arithmetic --------------------------------------------------------
    def add_nanoseconds(self, delta):
        """Add nanoseconds; overflow is reported by Blood as OverflowError."""
        lib = _get_native()
        out = PulseValue()
        _check(lib.pulse_add_ns(ctypes.byref(self._value()),
                                ctypes.c_int64(int(delta)), ctypes.byref(out)))
        return Pulse._wrap(out, self._zone_name)

    def add_seconds(self, delta):
        return self.add_nanoseconds(int(delta) * 1_000_000_000)

    def sub_nanoseconds(self, delta):
        return self.add_nanoseconds(-int(delta))

    def sub_seconds(self, delta):
        return self.add_nanoseconds(-int(delta) * 1_000_000_000)

    def add(self, duration):
        return self.add_nanoseconds(duration.ns)

    def sub(self, duration):
        return self.sub_nanoseconds(duration.ns)

    # -- output ------------------------------------------------------------
    def to_fields(self):
        """(year, month, day, hour, minute, second, nano, offset_secs, is_dst) from Blood."""
        lib = _get_native()
        name_ptr, name_len = _zone_ptr(self._zone_name)
        out = PulseFields()
        _check(lib.pulse_to_fields(ctypes.byref(self._value()), name_ptr,
                                   ctypes.c_size_t(name_len), ctypes.byref(out)))
        return Fields(int(out.year), int(out.month), int(out.day), int(out.hour),
                      int(out.minute), int(out.second), int(out.nano),
                      int(out.offset_secs), bool(out.is_dst))

    def to_rfc3339(self):
        """RFC 3339 text rendered at this instant's context offset, by Blood."""
        lib = _get_native()
        return _format_zoned(lib, self._value(), self._zone_name)

    def to_utc_string(self):
        """RFC 3339 text in UTC, formatted by Blood."""
        lib = _get_native()
        return _format_utc(lib, self._value())

    isoformat = to_rfc3339

    def to_datetime(self):
        """Package Blood's fields into a datetime. No arithmetic happens here."""
        from datetime import datetime as _dt, timedelta, timezone
        f = self.to_fields()
        tz = timezone(timedelta(seconds=f.offset_secs)) if f.offset_secs else None
        return _dt(f.year, f.month, f.day, f.hour, f.minute, f.second,
                   f.nano // 1000, tzinfo=tz)

    # -- comparison --------------------------------------------------------
    def compare(self, other):
        """-1, 0 or 1 as computed by Blood."""
        if not isinstance(other, Pulse):
            return NotImplemented
        lib = _get_native()
        out = ctypes.c_int32(0)
        _check(lib.pulse_compare(ctypes.byref(self._value()),
                                 ctypes.byref(other._value()), ctypes.byref(out)))
        return int(out.value)

    def before(self, other):
        return self.compare(other) < 0

    def after(self, other):
        return self.compare(other) > 0

    def same_instant(self, other):
        return isinstance(other, Pulse) and self._instant_ns == other._instant_ns

    def __eq__(self, other):
        return isinstance(other, Pulse) and self._instant_ns == other._instant_ns

    def __ne__(self, other):
        return not self.__eq__(other)

    def __lt__(self, other):
        return self.compare(other) < 0

    def __le__(self, other):
        return self.compare(other) <= 0

    def __gt__(self, other):
        return self.compare(other) > 0

    def __ge__(self, other):
        return self.compare(other) >= 0

    def __hash__(self):
        return hash(self._instant_ns)

    def __repr__(self):
        label = self._zone_name or self._context.name.lower()
        return f"Pulse({self._instant_ns} ns, {label})"


__all__ = [
    "Pulse", "Fields", "Context", "FoldPolicy", "GapPolicy",
    "PulseError", "MalformedInputError", "AmbiguousLocalError", "GapLocalError",
    "OffsetNotAlignedError", "OffsetOutOfRangeError", "ZoneDataError",
    "InvalidArgumentError", "PulseValue", "PulseFields",
]
