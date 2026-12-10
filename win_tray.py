"""Zero-dependency native Win32 Shell_NotifyIconW tray fallback for PyQt5 on Windows.

Used automatically if Qt5's QSystemTrayIcon fails to register a visible tray rect
in a PyInstaller frozen build on Windows 10/11.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
from pathlib import Path
from typing import Callable, Optional, Tuple

from PyQt5.QtWidgets import QWidget

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32", use_last_error=True)

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002

NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
SM_CXSMICON = 49
SM_CYSMICON = 50

WM_TRAYICON = 0x8065  # WM_APP + 101
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("hWnd", wt.HWND),
        ("uID", wt.UINT),
        ("uFlags", wt.UINT),
        ("uCallbackMessage", wt.UINT),
        ("hIcon", wt.HICON),
        ("szTip", ctypes.c_wchar * 128),
        ("dwState", wt.DWORD),
        ("dwStateMask", wt.DWORD),
        ("szInfo", ctypes.c_wchar * 256),
        ("uTimeoutOrVersion", wt.UINT),
        ("szInfoTitle", ctypes.c_wchar * 64),
        ("dwInfoFlags", wt.DWORD),
        ("guidItem", _GUID),
        ("hBalloonIcon", wt.HICON),
    ]


_shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]
_shell32.Shell_NotifyIconW.restype = wt.BOOL

_user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
_user32.LoadImageW.restype = wt.HANDLE

_user32.DestroyIcon.argtypes = [wt.HICON]
_user32.DestroyIcon.restype = wt.BOOL

_user32.GetSystemMetrics.argtypes = [ctypes.c_int]
_user32.GetSystemMetrics.restype = ctypes.c_int

_user32.RegisterWindowMessageW.argtypes = [wt.LPCWSTR]
_user32.RegisterWindowMessageW.restype = wt.UINT

_user32.SetForegroundWindow.argtypes = [wt.HWND]
_user32.SetForegroundWindow.restype = wt.BOOL

_user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
_user32.PostMessageW.restype = wt.BOOL

_user32.LoadIconW.argtypes = [wt.HINSTANCE, wt.LPCWSTR]
_user32.LoadIconW.restype = wt.HICON


def _load_small_hicon(ico_path: Optional[Path]) -> Tuple[int, bool]:
    """Load an HICON sized for the Windows system tray. Returns (hicon, owned)."""
    cx = max(16, int(_user32.GetSystemMetrics(SM_CXSMICON) or 16))
    cy = max(16, int(_user32.GetSystemMetrics(SM_CYSMICON) or 16))
    if ico_path is not None and ico_path.exists():
        h = _user32.LoadImageW(None, str(ico_path), IMAGE_ICON, cx, cy, LR_LOADFROMFILE)
        if h:
            return int(h), True
    # Fallback to stock system application icon (not owned)
    h_def = _user32.LoadIconW(None, ctypes.cast(ctypes.c_void_p(32512), wt.LPCWSTR))
    return int(h_def or 0), False


class NativeWinTray(QWidget):
    """Hidden top-level QWidget owning a native Win32 Shell_NotifyIconW tray icon."""

    def __init__(
        self,
        on_left_click: Callable[[], None],
        on_right_click: Callable[[], None],
    ) -> None:
        super().__init__(None)
        self._on_left_click = on_left_click
        self._on_right_click = on_right_click
        self._hicon: int = 0
        self._hicon_owned: bool = False
        self._added: bool = False
        self._tooltip: str = "桌角小猫"
        self._uid: int = 101
        self._wm_taskbar_created: int = int(_user32.RegisterWindowMessageW("TaskbarCreated") or 0)
        # Ensure native HWND is created without ever showing this helper window
        self.setFixedSize(0, 0)
        self._hwnd: int = int(self.winId())

    def _make_nid(self, flags: int) -> _NOTIFYICONDATAW:
        nid = _NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = self._uid
        nid.uFlags = flags
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = self._hicon
        nid.szTip = (self._tooltip or "")[:127]
        return nid

    def install(self, ico_path: Optional[Path], tooltip: str) -> Tuple[bool, int]:
        """Add the icon to the Windows system tray. Returns (ok, win32_last_error)."""
        self._tooltip = tooltip or "桌角小猫"
        self._replace_hicon(ico_path)
        nid = self._make_nid(NIF_MESSAGE | NIF_ICON | NIF_TIP)
        ctypes.set_last_error(0)
        ok = bool(_shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
        err = ctypes.get_last_error()
        self._added = ok
        return ok, err

    def set_icon(self, ico_path: Optional[Path]) -> bool:
        self._replace_hicon(ico_path)
        if not self._added:
            return False
        nid = self._make_nid(NIF_ICON)
        return bool(_shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid)))

    def set_tooltip(self, tooltip: str) -> bool:
        self._tooltip = tooltip or "桌角小猫"
        if not self._added:
            return False
        nid = self._make_nid(NIF_TIP)
        return bool(_shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid)))

    def remove(self) -> None:
        if self._added:
            nid = self._make_nid(0)
            _shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            self._added = False
        self._destroy_hicon()

    def _replace_hicon(self, ico_path: Optional[Path]) -> None:
        new_h, owned = _load_small_hicon(ico_path)
        if new_h:
            self._destroy_hicon()
            self._hicon = new_h
            self._hicon_owned = owned

    def _destroy_hicon(self) -> None:
        if self._hicon and self._hicon_owned:
            try:
                _user32.DestroyIcon(self._hicon)
            except Exception:
                pass
        self._hicon = 0
        self._hicon_owned = False

    def nativeEvent(self, eventType, message):
        try:
            msg = wt.MSG.from_address(int(message))
            if msg.message == WM_TRAYICON:
                ev = int(msg.lParam) & 0xFFFF
                if ev in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    _user32.SetForegroundWindow(self._hwnd)
                    self._on_right_click()
                    _user32.PostMessageW(self._hwnd, 0, 0, 0)
                    return True, 0
                if ev in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    self._on_left_click()
                    return True, 0
            elif self._wm_taskbar_created and msg.message == self._wm_taskbar_created:
                if self._added:
                    nid = self._make_nid(NIF_MESSAGE | NIF_ICON | NIF_TIP)
                    _shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        except Exception:
            pass
        return super().nativeEvent(eventType, message)
