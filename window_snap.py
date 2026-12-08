"""Taskbar and Win32 window-edge magnetic snapping helpers (zero extra deps)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from typing import List, Optional, Tuple

from PyQt5.QtCore import QPoint, QRect
from PyQt5.QtGui import QGuiApplication

# Known browser process basenames for optional "Follow Active Browser Edge" mode
BROWSER_EXES = {
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "brave.exe",
    "opera.exe",
    "vivaldi.exe",
    "arc.exe",
    "waterfox.exe",
    "floorp.exe",
    "zen.exe",
    "360chrome.exe",
    "qqbrowser.exe",
}

DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

_user32 = ctypes.windll.user32
_dwmapi = ctypes.windll.dwmapi
_kernel32 = ctypes.windll.kernel32


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


def _get_dpi_scale_for_physical_point(px: int, py: int) -> float:
    """Estimate Qt logical-to-physical scale factor for a screen coordinate."""
    screens = QGuiApplication.screens()
    if not screens:
        return 1.0
    for scr in screens:
        dpr = scr.devicePixelRatio() or 1.0
        geo = scr.geometry()
        phys_left = int(geo.left() * dpr)
        phys_top = int(geo.top() * dpr)
        phys_right = int((geo.left() + geo.width()) * dpr)
        phys_bottom = int((geo.top() + geo.height()) * dpr)
        if phys_left <= px <= phys_right and phys_top <= py <= phys_bottom:
            return float(dpr)
    primary = QGuiApplication.primaryScreen()
    return float(primary.devicePixelRatio() or 1.0) if primary else 1.0


def _get_window_rect_logical(hwnd: int) -> Optional[QRect]:
    """Return visible window bounds in Qt logical coordinates."""
    rect = RECT()
    hr = _dwmapi.DwmGetWindowAttribute(
        wintypes.HWND(hwnd),
        wintypes.DWORD(DWMWA_EXTENDED_FRAME_BOUNDS),
        ctypes.byref(rect),
        ctypes.sizeof(rect),
    )
    if hr != 0:
        if not _user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
            return None

    w = rect.right - rect.left
    h = rect.bottom - rect.top
    if w < 120 or h < 80:
        return None

    cx = (rect.left + rect.right) // 2
    cy = (rect.top + rect.bottom) // 2
    dpr = _get_dpi_scale_for_physical_point(cx, cy)
    return QRect(
        int(round(rect.left / dpr)),
        int(round(rect.top / dpr)),
        int(round(w / dpr)),
        int(round(h / dpr)),
    )


def _is_window_cloaked(hwnd: int) -> bool:
    cloaked = wintypes.DWORD(0)
    hr = _dwmapi.DwmGetWindowAttribute(
        wintypes.HWND(hwnd),
        wintypes.DWORD(DWMWA_CLOAKED),
        ctypes.byref(cloaked),
        ctypes.sizeof(cloaked),
    )
    return hr == 0 and cloaked.value != 0


def _get_process_basename(hwnd: int) -> str:
    pid = wintypes.DWORD(0)
    _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    if not pid.value:
        return ""
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(260)
        size = wintypes.DWORD(len(buf))
        if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        _kernel32.CloseHandle(handle)


def _screen_for_point(x: int, y: int):
    scr = QGuiApplication.screenAt(QPoint(x, y))
    return scr or QGuiApplication.primaryScreen()


def get_taskbar_perch_pos(
    widget_w: int,
    perch_y_px: int,
    preferred_x: Optional[int] = None,
    ref_point: Optional[Tuple[int, int]] = None,
) -> Tuple[int, int]:
    """Compute a cozy resting position right on top of the Windows taskbar."""
    if ref_point is not None:
        scr = _screen_for_point(ref_point[0], ref_point[1])
    else:
        scr = QGuiApplication.primaryScreen()

    avail = scr.availableGeometry()
    if preferred_x is None:
        # Default to bottom-right cozy corner above the taskbar
        x = avail.right() - widget_w - 28
    else:
        x = max(avail.left() - 20, min(avail.right() - widget_w + 20, preferred_x))

    y = avail.bottom() + 1 - perch_y_px
    return int(x), int(y)


def _enumerate_top_windows(own_hwnd: int) -> List[QRect]:
    """Return logical QRects of visible top-level desktop windows in Z-order."""
    results: List[QRect] = []

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd: int, _lparam: int) -> bool:
        if hwnd == own_hwnd:
            return True
        if not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd):
            return True
        ex_style = _user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if ex_style & WS_EX_TOOLWINDOW:
            return True
        if _is_window_cloaked(hwnd):
            return True
        if _user32.GetWindowTextLengthW(hwnd) == 0:
            return True

        qrect = _get_window_rect_logical(hwnd)
        if qrect is not None:
            results.append(qrect)
        return True

    _user32.EnumWindows(WNDENUMPROC(callback), 0)
    return results


def snap_position_on_release(
    x: int,
    y: int,
    widget_w: int,
    perch_y_px: int,
    own_hwnd: int,
    snap_dist: int = 28,
) -> Tuple[int, int, Optional[str]]:
    """Magnetically snap the cat's belly onto the taskbar or any visible window edge.

    Returns (new_x, new_y, snap_label_or_None).
    """
    center_x = x + widget_w // 2
    belly_y = y + perch_y_px

    scr = _screen_for_point(center_x, belly_y)
    avail = scr.availableGeometry()
    taskbar_y = avail.bottom() + 1

    # 1. Magnetic snap to taskbar top edge
    if abs(belly_y - taskbar_y) <= snap_dist:
        clamped_x = max(avail.left() - 20, min(avail.right() - widget_w + 20, x))
        return int(clamped_x), int(taskbar_y - perch_y_px), "taskbar"

    # 2. Magnetic snap to any visible window's top edge (e.g. browser / editor)
    try:
        win_rects = _enumerate_top_windows(own_hwnd)
    except Exception:
        win_rects = []

    best_rect: Optional[QRect] = None
    best_dist = snap_dist + 1
    for wr in win_rects:
        # Must have enough headroom above the window so cat head isn't clipped off-screen
        if wr.top() < avail.top() + int(perch_y_px * 0.58):
            continue
        if wr.left() + 10 <= center_x <= wr.right() - 10:
            dist = abs(belly_y - wr.top())
            if dist < best_dist:
                best_dist = dist
                best_rect = wr

    if best_rect is not None:
        clamped_x = max(best_rect.left() - 18, min(best_rect.right() - widget_w + 18, x))
        return int(clamped_x), int(best_rect.top() - perch_y_px), "window"

    # Keep inside visible virtual desktop bounds softly
    clamped_y = max(avail.top() - int(perch_y_px * 0.35), min(taskbar_y - perch_y_px, y))
    return int(x), int(clamped_y), None


def get_active_browser_perch(
    widget_w: int,
    perch_y_px: int,
    own_hwnd: int,
) -> Optional[Tuple[int, int]]:
    """If the active foreground window is a browser with headroom, return perch (x, y).

    Returns None when no browser is active or when the browser is maximized/fullscreen
    (in which case callers can gracefully fall back to the taskbar).
    """
    try:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd or hwnd == own_hwnd:
            return None
        if not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd):
            return None
        exe = _get_process_basename(hwnd)
        if exe not in BROWSER_EXES:
            return None

        wr = _get_window_rect_logical(hwnd)
        if wr is None:
            return None

        scr = _screen_for_point(wr.center().x(), wr.center().y())
        geo = scr.geometry()
        avail = scr.availableGeometry()

        # Skip fullscreen video/presentation windows
        if wr.width() >= geo.width() - 4 and wr.height() >= geo.height() - 4:
            return None

        # Only perch on top edge if there is enough room above the browser for the cat
        if wr.top() < avail.top() + int(perch_y_px * 0.62):
            return None

        # Perch cozily near the right side of the browser's top edge
        target_x = max(wr.left() + 8, wr.right() - widget_w - 24)
        target_y = wr.top() - perch_y_px
        return int(target_x), int(target_y)
    except Exception:
        return None
