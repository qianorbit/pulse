"""Small Python wrapper around Pulse's Blood UTC arithmetic ABI.

Current native support is intentionally narrow: Blood performs whole-second
addition and subtraction on signed 64-bit Unix epoch values. Python's standard library handles
aware-datetime conversion and display. This wrapper does not provide Blood-backed
calendar parsing, named IANA zones, local-time conversion, DST resolution, or
sub-second arithmetic.

Build the native library from the repository root with::

    blood build --emit cdylib --emit-header pulse.h

Then install the Python package (``python -m pip install -e ./python``) and set
``PULSE_LIBRARY`` to the resulting ``libpulse.so`` path when it is not adjacent
to this package.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Final

_I64_MIN: Final = -(1 << 63)
_I64_MAX: Final = (1 << 63) - 1


def _i64(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int")
    if not _I64_MIN <= value <= _I64_MAX:
        raise OverflowError(f"{name} is outside the signed 64-bit range")
    return value


def _library_names() -> tuple[str, ...]:
    if sys.platform == "darwin":
        return ("libpulse.dylib",)
    if os.name == "nt":
        return ("pulse.dll", "libpulse.dll")
    return ("libpulse.so",)


def _load_library() -> ctypes.CDLL:
    override = os.environ.get("PULSE_LIBRARY")
    candidates: list[str] = [override] if override else []
    here = Path(__file__).resolve().parent
    repo_root = here.parents[1]
    for directory in (here, repo_root):
        candidates.extend(str(directory / name) for name in _library_names())
    found = ctypes.util.find_library("pulse")
    if found:
        candidates.append(found)

    errors: list[str] = []
    for candidate in candidates:
        if not candidate:
            continue
        try:
            library = ctypes.CDLL(candidate)
            library.pulse_add_seconds.argtypes = (ctypes.c_int64, ctypes.c_int64)
            library.pulse_add_seconds.restype = ctypes.c_int64
            library.pulse_sub_seconds.argtypes = (ctypes.c_int64, ctypes.c_int64)
            library.pulse_sub_seconds.restype = ctypes.c_int64
            return library
        except (OSError, AttributeError) as error:
            errors.append(f"{candidate}: {error}")
    detail = "; ".join(errors) if errors else "no candidate paths"
    raise RuntimeError(
        "Could not load Pulse's Blood library. Build it with `blood build "
        "--emit cdylib --emit-header pulse.h` and set PULSE_LIBRARY if needed. "
        f"Tried: {detail}"
    )


_native: ctypes.CDLL | None = None


def _get_native() -> ctypes.CDLL:
    global _native
    if _native is None:
        _native = _load_library()
    return _native


@dataclass(frozen=True, slots=True)
class Pulse:
    """A UTC instant represented as signed 64-bit whole Unix seconds."""

    epoch_seconds: int

    def __post_init__(self) -> None:
        _i64(self.epoch_seconds, "epoch_seconds")

    @classmethod
    def from_epoch_seconds(cls, value: int) -> "Pulse":
        return cls(_i64(value, "epoch_seconds"))

    @classmethod
    def from_datetime(cls, value: datetime) -> "Pulse":
        if not isinstance(value, datetime):
            raise TypeError("value must be a datetime")
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("datetime must be timezone-aware")
        if value.microsecond:
            raise ValueError("Pulse currently supports whole seconds only")
        utc_value = value.astimezone(timezone.utc)
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        elapsed = utc_value - epoch
        seconds = elapsed.days * 86400 + elapsed.seconds
        return cls(_i64(seconds, "epoch_seconds"))

    def add_seconds(self, delta: int) -> "Pulse":
        delta = _i64(delta, "delta")
        expected = self.epoch_seconds + delta
        if not _I64_MIN <= expected <= _I64_MAX:
            raise OverflowError("result is outside the signed 64-bit range")
        result = _get_native().pulse_add_seconds(self.epoch_seconds, delta)
        return Pulse(result)

    def sub_seconds(self, delta: int) -> "Pulse":
        delta = _i64(delta, "delta")
        expected = self.epoch_seconds - delta
        if not _I64_MIN <= expected <= _I64_MAX:
            raise OverflowError("result is outside the signed 64-bit range")
        result = _get_native().pulse_sub_seconds(self.epoch_seconds, delta)
        return Pulse(result)

    def to_datetime(self) -> datetime:
        return datetime.fromtimestamp(self.epoch_seconds, tz=timezone.utc)

    def isoformat(self) -> str:
        return self.to_datetime().isoformat().replace("+00:00", "Z")
