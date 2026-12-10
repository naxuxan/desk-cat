"""Zero-dependency Windows lightweight sensors for typing rhythm and system audio beat.

Privacy & Safety guarantees:
- TypingRhythmSensor NEVER installs a global keyboard hook and NEVER inspects,
  stores, or returns which key was pressed — it only counts rising edges across
  standard typing keys as a single integer per tick.
- SystemAudioPeakSensor reads only the scalar output peak level (0.0..1.0) via
  Windows Core Audio IAudioMeterInformation (never captures/records audio samples).
"""

from __future__ import annotations

import ctypes
import time
import uuid
from typing import Tuple

_user32 = ctypes.windll.user32
_ole32 = ctypes.windll.ole32

# Standard typing keys only (A-Z, 0-9, Space, Enter, Backspace, Tab, common punctuation)
_TYPING_VKS: Tuple[int, ...] = (
    (0x08, 0x09, 0x0D, 0x20)
    + tuple(range(0x30, 0x3A))  # 0-9
    + tuple(range(0x41, 0x5B))  # A-Z
    + tuple(range(0x60, 0x6A))  # Numpad 0-9
    + (0xBA, 0xBB, 0xBC, 0xBD, 0xBE, 0xBF, 0xC0, 0xDB, 0xDC, 0xDD, 0xDE)
)


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint),
        ("dwTime", ctypes.c_uint),
    ]


def get_system_io_idle_seconds() -> float:
    """Return seconds elapsed since the last global mouse or keyboard input on Windows.

    Uses Win32 GetLastInputInfo (zero hooks, zero input content inspection).
    """
    try:
        lii = _LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if not _user32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        now_ms = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        elapsed_ms = (now_ms - lii.dwTime) & 0xFFFFFFFF
        return elapsed_ms / 1000.0
    except Exception:
        return 0.0


class TypingRhythmSensor:
    """Counts anonymous keystroke transitions without hooking the OS input queue."""

    def __init__(self) -> None:
        self._down: dict[int, bool] = {vk: False for vk in _TYPING_VKS}

    def poll_new_presses(self) -> int:
        """Return number of new typing key presses since the last poll (content-agnostic)."""
        count = 0
        try:
            get_state = _user32.GetAsyncKeyState
            for vk in _TYPING_VKS:
                is_down = bool(get_state(vk) & 0x8000)
                if is_down and not self._down[vk]:
                    count += 1
                self._down[vk] = is_down
        except Exception:
            return 0
        return count


# ----------------------------------------------------------------------
# Windows Core Audio Peak Meter (Pure ctypes COM)
# ----------------------------------------------------------------------
class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, text: str) -> "_GUID":
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


_CLSID_MMDeviceEnumerator = _GUID.from_str("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
_IID_IMMDeviceEnumerator = _GUID.from_str("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
_IID_IAudioMeterInformation = _GUID.from_str("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")
_CLSCTX_ALL = 23


def _com_release(ptr: ctypes.c_void_p) -> None:
    if not ptr or not ptr.value:
        return
    try:
        vt = ctypes.cast(
            ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p)).contents,
            ctypes.POINTER(ctypes.c_void_p),
        )
        release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])
        release(ptr)
    except Exception:
        pass


class SystemAudioPeakSensor:
    """Reads scalar Windows default-output audio peak (0..1) and detects musical beats."""

    def __init__(self) -> None:
        self._meter_ptr = ctypes.c_void_p()
        self._get_peak_fn = None
        self._com_inited = False
        self._last_bind_time = 0.0

        # Beat & playback smoothing state
        self._avg_level = 0.0
        self._active_hold = 0.0
        self._silent_hold = 0.0
        self._last_beat_time = 0.0
        self.is_playing = False
        self.smooth_level = 0.0

        self._bind_default_endpoint()

    def _bind_default_endpoint(self) -> bool:
        self._release_meter()
        self._last_bind_time = time.monotonic()
        try:
            if not self._com_inited:
                _ole32.CoInitialize(None)
                self._com_inited = True

            enum_ptr = ctypes.c_void_p()
            hr = _ole32.CoCreateInstance(
                ctypes.byref(_CLSID_MMDeviceEnumerator),
                None,
                _CLSCTX_ALL,
                ctypes.byref(_IID_IMMDeviceEnumerator),
                ctypes.byref(enum_ptr),
            )
            if hr != 0 or not enum_ptr.value:
                return False

            dev_ptr = ctypes.c_void_p()
            try:
                enum_vt = ctypes.cast(
                    ctypes.cast(enum_ptr, ctypes.POINTER(ctypes.c_void_p)).contents,
                    ctypes.POINTER(ctypes.c_void_p),
                )
                get_default = ctypes.WINFUNCTYPE(
                    ctypes.c_long,
                    ctypes.c_void_p,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.POINTER(ctypes.c_void_p),
                )(enum_vt[4])
                hr2 = get_default(enum_ptr, 0, 0, ctypes.byref(dev_ptr))  # eRender, eConsole
                if hr2 != 0 or not dev_ptr.value:
                    return False

                dev_vt = ctypes.cast(
                    ctypes.cast(dev_ptr, ctypes.POINTER(ctypes.c_void_p)).contents,
                    ctypes.POINTER(ctypes.c_void_p),
                )
                activate = ctypes.WINFUNCTYPE(
                    ctypes.c_long,
                    ctypes.c_void_p,
                    ctypes.POINTER(_GUID),
                    ctypes.c_uint,
                    ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_void_p),
                )(dev_vt[3])
                meter_ptr = ctypes.c_void_p()
                hr3 = activate(
                    dev_ptr,
                    ctypes.byref(_IID_IAudioMeterInformation),
                    _CLSCTX_ALL,
                    None,
                    ctypes.byref(meter_ptr),
                )
                if hr3 != 0 or not meter_ptr.value:
                    return False

                m_vt = ctypes.cast(
                    ctypes.cast(meter_ptr, ctypes.POINTER(ctypes.c_void_p)).contents,
                    ctypes.POINTER(ctypes.c_void_p),
                )
                self._get_peak_fn = ctypes.WINFUNCTYPE(
                    ctypes.c_long,
                    ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_float),
                )(m_vt[3])
                self._meter_ptr = meter_ptr
                return True
            finally:
                _com_release(dev_ptr)
                _com_release(enum_ptr)
        except Exception:
            self._release_meter()
            return False

    def _release_meter(self) -> None:
        if self._meter_ptr and self._meter_ptr.value:
            _com_release(self._meter_ptr)
        self._meter_ptr = ctypes.c_void_p()
        self._get_peak_fn = None

    def read_raw_peak(self) -> float:
        now = time.monotonic()
        # Periodically refresh binding in case user plugged in headphones/Bluetooth speakers
        if (not self._get_peak_fn) or (now - self._last_bind_time > 18.0):
            if not self._get_peak_fn or self.smooth_level < 0.01:
                self._bind_default_endpoint()

        if not self._get_peak_fn or not self._meter_ptr.value:
            return 0.0

        peak = ctypes.c_float(0.0)
        try:
            hr = self._get_peak_fn(self._meter_ptr, ctypes.byref(peak))
            if hr != 0:
                self._bind_default_endpoint()
                return 0.0
            return max(0.0, min(1.0, float(peak.value)))
        except Exception:
            self._release_meter()
            return 0.0

    def sample(self, dt: float) -> Tuple[float, bool, bool]:
        """Sample audio state.

        Returns:
            (level_0_to_1, is_music_playing, is_beat_hit)
        """
        raw = self.read_raw_peak()
        dt = max(0.005, min(0.1, dt))

        # Smooth envelope (fast attack, gentle decay)
        if raw > self.smooth_level:
            self.smooth_level += (raw - self.smooth_level) * min(1.0, dt * 18.0)
        else:
            self.smooth_level += (raw - self.smooth_level) * min(1.0, dt * 6.0)

        # Rolling baseline (~0.9s) for transient beat detection
        self._avg_level += (raw - self._avg_level) * min(1.0, dt * 2.2)

        # Debounce sustained audio (>0.8s) so brief OS notification chimes don't trigger music mode
        if self.smooth_level > 0.028:
            self._active_hold += dt
            self._silent_hold = 0.0
            if self._active_hold >= 0.85:
                self.is_playing = True
        else:
            self._silent_hold += dt
            self._active_hold = max(0.0, self._active_hold - dt * 1.5)
            if self._silent_hold >= 1.4:
                self.is_playing = False

        # Transient beat hit detection (min 0.24s between beats -> up to ~250 BPM)
        now = time.monotonic()
        beat_hit = False
        if self.is_playing and (now - self._last_beat_time >= 0.24):
            if raw > max(0.06, self._avg_level * 1.24 + 0.032):
                beat_hit = True
                self._last_beat_time = now

        return self.smooth_level, self.is_playing, beat_hit

    def close(self) -> None:
        self._release_meter()


# ----------------------------------------------------------------------
# Windows Laptop Battery Monitor (Pure ctypes kernel32.GetSystemPowerStatus)
# ----------------------------------------------------------------------
class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


class BatteryMonitor:
    """Monitors Windows laptop battery state and emits low-battery / plugged-in events."""

    def __init__(self) -> None:
        self._warned_20: bool = False
        self._warned_10: bool = False
        self._was_warned: bool = False

    @staticmethod
    def read_status() -> Tuple[bool, bool, int]:
        """Return (has_battery, is_plugged_in, percent_0_to_100)."""
        try:
            st = _SYSTEM_POWER_STATUS()
            if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
                return False, True, 100
            # BatteryFlag 128 = no system battery; 255 = unknown
            if st.BatteryFlag == 128 or st.BatteryLifePercent == 255:
                return False, True, 100
            is_plugged = st.ACLineStatus == 1
            pct = max(0, min(100, int(st.BatteryLifePercent)))
            return True, is_plugged, pct
        except Exception:
            return False, True, 100

    def poll_event(self) -> Tuple[str, int]:
        """Poll battery state and return (event_name, percent).

        event_name is one of: "", "low_20", "low_10", "plugged_in".
        """
        has_bat, plugged, pct = self.read_status()
        if not has_bat:
            return "", 100

        if plugged:
            ev = "plugged_in" if self._was_warned else ""
            self._warned_20 = False
            self._warned_10 = False
            self._was_warned = False
            return ev, pct

        if pct <= 10 and not self._warned_10:
            self._warned_10 = True
            self._warned_20 = True
            self._was_warned = True
            return "low_10", pct

        if pct <= 20 and not self._warned_20:
            self._warned_20 = True
            self._was_warned = True
            return "low_20", pct

        if pct > 25:
            self._warned_20 = False
            self._warned_10 = False
            self._was_warned = False

        return "", pct


class LeftClickEdgeSensor:
    """Lightweight global left-button click edge detector used only in Toy Mode."""

    def __init__(self) -> None:
        self._was_down: bool = False

    def poll_clicked(self) -> bool:
        try:
            is_down = bool(_user32.GetAsyncKeyState(0x01) & 0x8000)
            clicked = is_down and not self._was_down
            self._was_down = is_down
            return clicked
        except Exception:
            return False

