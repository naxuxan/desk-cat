"""Desk Cat (打盹小黑猫 / 炫彩哈基米小挂件) - Main Entry Point."""

from __future__ import annotations

from datetime import datetime
import io
import json
import math
import os
import struct
import sys
import time
import wave
from pathlib import Path
from typing import Any, Dict, Optional

from PyQt5.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, qInstallMessageHandler
from PyQt5.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt5.QtWidgets import (
    QAction,
    QActionGroup,
    QApplication,
    QMenu,
    QSystemTrayIcon,
    QWidget,
)

from cat_renderer import BASE_HEIGHT, BASE_WIDTH, HEAD_CENTER, PERCH_Y, CatRenderer
from cat_state import CatBrain
from sensors import (
    BatteryMonitor,
    LeftClickEdgeSensor,
    SystemAudioPeakSensor,
    TypingRhythmSensor,
    get_system_io_idle_seconds,
)
from window_snap import (
    get_active_browser_perch,
    get_taskbar_perch_pos,
    snap_position_on_release,
)
from win_tray import NativeWinTray

# Capture startup Qt warnings (only written to tray_diag.txt if Qt tray fails)
_QT_STARTUP_WARNINGS: list[str] = []


def _qt_message_capture(mode, _ctx, message: str) -> None:
    if len(_QT_STARTUP_WARNINGS) < 32:
        _QT_STARTUP_WARNINGS.append(f"[{int(mode)}] {message}")

# PyInstaller-safe writable app directory (beside .exe when frozen, else beside main.py)
if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
else:
    APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"


# ----------------------------------------------------------------------
# Gentle Music-Box Break Chime (Pure Python Stdlib + Windows winsound)
# ----------------------------------------------------------------------
def _build_musicbox_chime_wav() -> bytes:
    """Synthesize a soft warm 3-note pentatonic chime (C5 -> E5 -> G5) in memory."""
    sample_rate = 22050
    notes = [
        (0.00, 523.25, 0.70),  # C5
        (0.18, 659.25, 0.75),  # E5
        (0.36, 783.99, 1.05),  # G5
    ]
    total_sec = 1.50
    n_samples = int(sample_rate * total_sec)
    buf = [0.0] * n_samples

    for start_t, freq, dur in notes:
        i0 = int(start_t * sample_rate)
        i1 = min(n_samples, int((start_t + dur) * sample_rate))
        for i in range(i0, i1):
            t = (i - i0) / sample_rate
            attack = min(1.0, t / 0.015)
            decay = math.exp(-t * 4.2)
            env = attack * decay
            # Soft sine + delicate 2nd harmonic for music-box sparkle
            val = (
                math.sin(math.tau * freq * t) * 0.75
                + math.sin(math.tau * freq * 2.0 * t) * 0.20 * math.exp(-t * 8.0)
            )
            buf[i] += val * env * 0.24

    pcm = bytearray()
    for s in buf:
        clamped = max(-0.95, min(0.95, s))
        pcm.extend(struct.pack("<h", int(clamped * 32767)))

    out = io.BytesIO()
    with wave.open(out, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(pcm))
    return out.getvalue()


_CHIME_WAV: Optional[bytes] = None
_SOFT_DING_WAV: Optional[bytes] = None


def _build_soft_ding_wav() -> bytes:
    """Synthesize a single whisper-soft high music-box bell note (E5) for hourly/water cues."""
    sample_rate = 22050
    dur = 0.85
    n_samples = int(sample_rate * dur)
    freq = 659.25  # E5
    pcm = bytearray()
    for i in range(n_samples):
        t = i / sample_rate
        env = min(1.0, t / 0.012) * math.exp(-t * 5.2)
        val = (
            math.sin(math.tau * freq * t) * 0.78
            + math.sin(math.tau * freq * 2.0 * t) * 0.18 * math.exp(-t * 9.0)
        ) * env * 0.17
        pcm.extend(struct.pack("<h", int(max(-0.95, min(0.95, val)) * 32767)))

    out = io.BytesIO()
    with wave.open(out, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(pcm))
    return out.getvalue()


def play_gentle_chime() -> None:
    """Play soft async 3-note chime when a focus session finishes."""
    global _CHIME_WAV
    try:
        import winsound

        if _CHIME_WAV is None:
            _CHIME_WAV = _build_musicbox_chime_wav()
        winsound.PlaySound(_CHIME_WAV, winsound.SND_MEMORY | winsound.SND_ASYNC)
    except Exception:
        pass


def play_soft_ding() -> None:
    """Play a whisper-soft single music-box bell for hourly greeting / water reminder."""
    global _SOFT_DING_WAV
    try:
        import winsound

        if _SOFT_DING_WAV is None:
            _SOFT_DING_WAV = _build_soft_ding_wav()
        winsound.PlaySound(_SOFT_DING_WAV, winsound.SND_MEMORY | winsound.SND_ASYNC)
    except Exception:
        pass


# ----------------------------------------------------------------------
# Dynamic Tray Icon Painting (No External .ico Dependency)
# ----------------------------------------------------------------------
def _resolve_ico_path(skin: str) -> Path:
    """Return the bundled multi-size Windows .ico path for the given skin."""
    base = (
        Path(sys._MEIPASS) / "assets"
        if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS")
        else Path(__file__).resolve().parent / "assets"
    )
    fname = "app_icon.ico" if skin == "hakimi" else "black_cat_icon.ico"
    p = base / fname
    return p if p.exists() else (base / "app_icon.ico")


def make_tray_icon(skin: str, renderer: Optional[CatRenderer] = None) -> QIcon:
    """Create a crisp multi-size QIcon, preferring native Windows .ico assets."""
    ico_path = _resolve_ico_path(skin)
    if ico_path.exists():
        ic = QIcon(str(ico_path))
        if not ic.isNull():
            return ic

    src_crop: Optional[QPixmap] = None
    if renderer is not None:
        src = renderer.get_tray_pixmap(skin)
        if src is not None and not src.isNull():
            src_crop = src.copy(40, 20, 320, 300) if skin == "hakimi" else src.copy(35, 35, 320, 290)

    if src_crop is not None and not src_crop.isNull():
        icon = QIcon()
        for sz in (16, 24, 32, 48, 64):
            scaled = src_crop.scaled(sz, sz, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            canvas = QPixmap(sz, sz)
            canvas.fill(Qt.transparent)
            p = QPainter(canvas)
            p.drawPixmap((sz - scaled.width()) // 2, (sz - scaled.height()) // 2, scaled)
            p.end()
            icon.addPixmap(canvas)
        return icon

    pix = QPixmap(32, 32)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    is_hakimi = skin == "hakimi"
    p.setBrush(QBrush(QColor("#989CFF") if is_hakimi else QColor("#2A2734")))
    p.setPen(Qt.NoPen)
    p.drawEllipse(4, 4, 24, 24)
    p.end()
    return QIcon(pix)


# ----------------------------------------------------------------------
# Configuration Persistence
# ----------------------------------------------------------------------
DEFAULT_STATS: Dict[str, Any] = {
    "fish_count": 3,
    "total_fed": 0,
    "total_pets": 0,
    "total_focus_sessions": 0,
    "total_focus_minutes": 0,
    "today_date": "",
    "today_focus_sessions": 0,
    "today_focus_minutes": 0,
}

DEFAULT_CONFIG: Dict[str, Any] = {
    "skin": "hakimi",  # "hakimi" or "black_cat"
    "scale": 1.0,
    "sound_enabled": True,
    "follow_browser": False,
    "always_on_top": True,
    "typing_rhythm": True,
    "music_groove": True,
    "hourly_chime": True,
    "water_reminder": False,
    "battery_alert": True,
    "ambient_murmur": True,
    "pos_x": None,
    "pos_y": None,
    "stats": dict(DEFAULT_STATS),
}


def compute_affinity(stats: Dict[str, Any]) -> tuple[int, str, int]:
    """Return (level_1_to_5, title_str, score) from local companion stats."""
    score = (
        int(stats.get("total_fed", 0)) * 5
        + int(stats.get("total_focus_sessions", 0)) * 8
        + int(stats.get("total_pets", 0)) // 3
    )
    tiers = [
        (300, 5, "Lv.5 永恒四芒星贴贴挚友"),
        (150, 4, "Lv.4 极其极其信赖的灵魂猫友"),
        (70, 3, "Lv.3 心有灵犀的专注搭档"),
        (25, 2, "Lv.2 桌角常驻呼噜伙伴"),
        (0, 1, "Lv.1 初次相遇的小搭子"),
    ]
    for thresh, lv, title in tiers:
        if score >= thresh:
            return lv, title, score
    return 1, "Lv.1 初次相遇的小搭子", score


def load_config() -> Dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    cfg["stats"] = dict(DEFAULT_STATS)
    try:
        if CONFIG_PATH.exists():
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                saved_stats = data.get("stats")
                cfg.update(data)
                merged_stats = dict(DEFAULT_STATS)
                if isinstance(saved_stats, dict):
                    merged_stats.update(saved_stats)
                cfg["stats"] = merged_stats
    except Exception:
        pass
    return cfg


def save_config(cfg: Dict[str, Any]) -> None:
    try:
        CONFIG_PATH.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


# ----------------------------------------------------------------------
# Click-Through Glowing Laser Dot / Four-Pointed Star Toy Overlay
# ----------------------------------------------------------------------
class ToyDotOverlay(QWidget):
    """Tiny click-through glowing toy dot that follows the cursor without blocking clicks."""

    def __init__(self) -> None:
        super().__init__()
        self.skin: str = "hakimi"
        self._phase: float = 0.0
        self._pulse: float = 0.0
        self._fx: float = 0.0
        self._fy: float = 0.0
        self._inited: bool = False

        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowTransparentForInput
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFixedSize(56, 56)

    def trigger_pulse(self) -> None:
        self._pulse = 1.0

    def step(self, dt: float, skin: str) -> None:
        self.skin = skin
        self._phase += dt
        self._pulse = max(0.0, self._pulse - dt * 4.0)

        gpos = QCursor.pos()
        # Slightly offset bottom-right of cursor tip so it never covers text under the arrow
        tx = float(gpos.x() + 14 - self.width() // 2)
        ty = float(gpos.y() + 14 - self.height() // 2)
        if not self._inited:
            self._fx, self._fy = tx, ty
            self._inited = True
        else:
            # Smooth playful laser-pointer follow lag
            s = min(1.0, dt * 18.0)
            self._fx += (tx - self._fx) * s
            self._fy += (ty - self._fy) * s

        self.move(int(round(self._fx)), int(round(self._fy)))
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        cx, cy = self.width() * 0.5, self.height() * 0.5
        breathe = 1.0 + math.sin(self._phase * 6.5) * 0.12 + self._pulse * 0.35

        if self.skin == "hakimi":
            # Glowing holographic 4-pointed star toy (✦)!
            aura = QRadialGradient(cx, cy, 24.0 * breathe)
            aura.setColorAt(0.0, QColor(180, 232, 255, 195))
            aura.setColorAt(0.45, QColor(196, 162, 255, 110))
            aura.setColorAt(1.0, QColor(255, 196, 245, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(aura))
            p.drawEllipse(QPointF(cx, cy), 24.0 * breathe, 24.0 * breathe)

            # Click ripple ring
            if self._pulse > 0.02:
                rr = 10.0 + (1.0 - self._pulse) * 16.0
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(255, 236, 165, int(self._pulse * 220)), 2.0))
                p.drawEllipse(QPointF(cx, cy), rr, rr)

            p.save()
            p.translate(cx, cy)
            p.rotate(math.sin(self._phase * 2.6) * 18.0)
            outer_r = 12.0 * breathe
            inner_r = 4.0 * breathe
            star = QPainterPath()
            pts = [
                (0.0, -outer_r),
                (inner_r, -inner_r),
                (outer_r * 0.92, 0.0),
                (inner_r, inner_r),
                (0.0, outer_r),
                (-inner_r, inner_r),
                (-outer_r * 0.92, 0.0),
                (-inner_r, -inner_r),
            ]
            star.moveTo(*pts[0])
            for x, y in pts[1:]:
                star.lineTo(x, y)
            star.closeSubpath()

            sgrad = QLinearGradient(-outer_r, -outer_r, outer_r, outer_r)
            sgrad.setColorAt(0.0, QColor("#A6F0FF"))
            sgrad.setColorAt(0.45, QColor("#CDB8FF"))
            sgrad.setColorAt(0.8, QColor("#FFB4F0"))
            sgrad.setColorAt(1.0, QColor("#FFF4B8"))
            p.setBrush(QBrush(sgrad))
            p.setPen(QPen(QColor("#5C4C8A"), 1.4))
            p.drawPath(star)

            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(255, 255, 255, 245)))
            p.drawEllipse(QPointF(0.0, 0.0), 2.5, 2.5)
            p.restore()
        else:
            # Crisp glowing crimson laser-pointer dot!
            bloom = QRadialGradient(cx, cy, 20.0 * breathe)
            bloom.setColorAt(0.0, QColor(255, 60, 80, 235))
            bloom.setColorAt(0.45, QColor(255, 30, 55, 130))
            bloom.setColorAt(1.0, QColor(255, 20, 45, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(bloom))
            p.drawEllipse(QPointF(cx, cy), 20.0 * breathe, 20.0 * breathe)

            if self._pulse > 0.02:
                rr = 8.0 + (1.0 - self._pulse) * 16.0
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(255, 110, 125, int(self._pulse * 220)), 2.0))
                p.drawEllipse(QPointF(cx, cy), rr, rr)

            p.setBrush(QBrush(QColor("#FF2A42")))
            p.drawEllipse(QPointF(cx, cy), 5.8 * breathe, 5.8 * breathe)
            p.setBrush(QBrush(QColor("#FFF2F4")))
            p.drawEllipse(QPointF(cx, cy), 2.6 * breathe, 2.6 * breathe)
        p.end()


# ----------------------------------------------------------------------
# Main Translucent Desktop Cat Widget
# ----------------------------------------------------------------------
class DeskCatWidget(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.cfg = load_config()

        self.skin: str = self.cfg.get("skin", "hakimi")
        if self.skin not in ("hakimi", "black_cat"):
            self.skin = "hakimi"
        self.scale_factor: float = float(self.cfg.get("scale", 1.0))
        self.sound_enabled: bool = bool(self.cfg.get("sound_enabled", True))
        self.follow_browser: bool = bool(self.cfg.get("follow_browser", False))
        self.always_on_top: bool = bool(self.cfg.get("always_on_top", True))
        self.typing_rhythm: bool = bool(self.cfg.get("typing_rhythm", True))
        self.music_groove: bool = bool(self.cfg.get("music_groove", True))
        self.hourly_chime: bool = bool(self.cfg.get("hourly_chime", True))
        self.water_reminder: bool = bool(self.cfg.get("water_reminder", False))
        self.battery_alert: bool = bool(self.cfg.get("battery_alert", True))
        self.ambient_murmur: bool = bool(self.cfg.get("ambient_murmur", True))
        self.stats: Dict[str, Any] = dict(self.cfg.get("stats") or DEFAULT_STATS)

        self.brain = CatBrain(skin=self.skin)
        self.brain.ambient_murmur_enabled = self.ambient_murmur
        self.renderer = CatRenderer()
        self.typing_sensor = TypingRhythmSensor()
        self.audio_sensor = SystemAudioPeakSensor()
        self.battery_monitor = BatteryMonitor()
        self.click_sensor = LeftClickEdgeSensor()
        self.toy_overlay = ToyDotOverlay()

        # Hourly chime & 45-min hydration timers
        now_dt = datetime.now()
        self._last_chime_hour: int = now_dt.hour
        self._water_elapsed_sec: float = 0.0
        self._unsaved_pets: int = 0
        daily_bonus = self._rollover_daily_stats(now_dt)
        self._sync_affinity_to_brain()

        # Interaction state
        self._press_global: Optional[QPoint] = None
        self._last_drag_global: Optional[QPoint] = None
        self._drag_offset: QPoint = QPoint()
        self._moved_during_press: bool = False
        self._hovering_cat: bool = False
        self._glide_target: Optional[QPoint] = None

        self._setup_window_flags()
        self._apply_scale(self.scale_factor, reposition=False)
        self._restore_initial_position()

        # System Tray
        self._setup_tray()

        # Main animation loop (adaptive FPS)
        self._last_tick = time.monotonic()
        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._on_tick)
        self._anim_timer.start(33)

        # Optional browser-edge follow polling timer
        self._follow_timer = QTimer(self)
        self._follow_timer.timeout.connect(self._on_follow_poll)
        self._follow_timer.start(400)

        # Wall-clock scheduler (1s tick for hourly greeting, midnight rollover, water reminder)
        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._on_clock_tick)
        self._clock_timer.start(1000)

        # Gentle greeting on launch (mentioning daily fish gift if a new day!)
        if daily_bonus:
            self.brain.show_bubble(
                f"新的一天打卡！领到 +2 条今日份 Token 小鱼干喵✦"
                if self.skin == "hakimi"
                else "新的一天早安～领到 +2 条今日份小鱼干啦！",
                4.0,
            )
        elif self.skin == "hakimi":
            self.brain.show_bubble("哈基米趴好啦，今天也要极其开心喵✦", 3.4)
        else:
            self.brain.show_bubble("小黑猫趴好啦，摸摸头就能呼噜哦～", 3.4)

    def _setup_window_flags(self) -> None:
        flags = Qt.FramelessWindowHint | Qt.Tool
        if self.always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setWindowTitle("桌角小猫挂件")

    def _perch_y_px(self) -> int:
        return int(round(PERCH_Y * self.scale_factor))

    def _apply_scale(self, scale: float, reposition: bool = True) -> None:
        old_perch_bottom = self.y() + self._perch_y_px()
        old_center_x = self.x() + self.width() // 2

        self.scale_factor = scale
        new_w = int(round(BASE_WIDTH * scale))
        new_h = int(round(BASE_HEIGHT * scale))
        self.setFixedSize(new_w, new_h)

        if reposition:
            new_x = old_center_x - new_w // 2
            new_y = old_perch_bottom - self._perch_y_px()
            self.move(new_x, new_y)
            self._persist_state()

    def _restore_initial_position(self) -> None:
        px = self.cfg.get("pos_x")
        py = self.cfg.get("pos_y")
        if isinstance(px, int) and isinstance(py, int):
            # Verify saved position is still inside an available screen
            scr = QApplication.screenAt(QPoint(px + self.width() // 2, py + self._perch_y_px()))
            if scr is not None:
                self.move(px, py)
                return
        self._dock_to_taskbar(save=False)

    def _dock_to_taskbar(self, preferred_x: Optional[int] = None, save: bool = True) -> None:
        x, y = get_taskbar_perch_pos(self.width(), self._perch_y_px(), preferred_x=preferred_x)
        self.move(x, y)
        if save:
            self._persist_state()

    def _rollover_daily_stats(self, now_dt: datetime) -> bool:
        """Reset daily counters on a new calendar day and award +2 daily fish snacks."""
        today_str = now_dt.strftime("%Y-%m-%d")
        prev_date = str(self.stats.get("today_date") or "")
        if prev_date == today_str:
            return False
        self.stats["today_date"] = today_str
        self.stats["today_focus_sessions"] = 0
        self.stats["today_focus_minutes"] = 0
        awarded = False
        if prev_date != "":
            # Returning on a new day: grant +2 daily free fish snacks!
            self.stats["fish_count"] = int(self.stats.get("fish_count", 0)) + 2
            awarded = True
        self._persist_state()
        return awarded

    def _sync_affinity_to_brain(self) -> None:
        lv, _title, _score = compute_affinity(self.stats)
        self.brain.affinity_level = lv

    def _persist_state(self) -> None:
        self.cfg.update(
            {
                "skin": self.skin,
                "scale": self.scale_factor,
                "sound_enabled": self.sound_enabled,
                "follow_browser": self.follow_browser,
                "always_on_top": self.always_on_top,
                "typing_rhythm": self.typing_rhythm,
                "music_groove": self.music_groove,
                "hourly_chime": self.hourly_chime,
                "water_reminder": self.water_reminder,
                "battery_alert": self.battery_alert,
                "ambient_murmur": self.ambient_murmur,
                "pos_x": self.x(),
                "pos_y": self.y(),
                "stats": dict(self.stats),
            }
        )
        save_config(self.cfg)

    # ------------------------------------------------------------------
    # System Tray & Context Menu
    # ------------------------------------------------------------------
    def _setup_tray(self) -> None:
        icon = make_tray_icon(self.skin, self.renderer)
        self.setWindowIcon(icon)
        app = QApplication.instance()
        if app is not None:
            app.setWindowIcon(icon)

        self._last_tray_tip: str = "桌角小猫（左键摸头/拖动，右键菜单）"
        self._native_tray: Optional[NativeWinTray] = None
        # Attach QSystemTrayIcon to QApplication rather than the Qt.Tool overlay widget
        self.tray = QSystemTrayIcon(icon, app if app is not None else self)
        self.tray.setToolTip(self._last_tray_tip)
        self.tray.activated.connect(self._on_tray_activated)
        self._rebuild_tray_menu()
        self.tray.show()
        # Verify registration after event loop settles; auto-fallback to native Win32 Shell_NotifyIconW if needed
        QTimer.singleShot(650, self._verify_or_fallback_tray)

    def _verify_or_fallback_tray(self) -> None:
        geom = self.tray.geometry()
        qt_ok = (
            QSystemTrayIcon.isSystemTrayAvailable()
            and self.tray.isVisible()
            and not geom.isEmpty()
        )
        if qt_ok:
            return

        # Qt5's QSystemTrayIcon failed to obtain a real taskbar rect -> switch to native Win32 Shell_NotifyIconW
        self.tray.hide()
        ico_path = _resolve_ico_path(self.skin)
        native = NativeWinTray(
            on_left_click=self._on_native_tray_left_click,
            on_right_click=self._on_native_tray_right_click,
        )
        ok, win_err = native.install(ico_path, self._last_tray_tip)
        if ok:
            self._native_tray = native
        else:
            native.remove()
            # Keep Qt tray attempted as last resort
            self.tray.show()

        # Write compact diagnostic ONLY when Qt tray failed so issues can be pinpointed immediately
        try:
            diag_lines = [
                f"time={datetime.now().isoformat(timespec='seconds')}",
                f"exe={sys.executable}",
                f"frozen={getattr(sys, 'frozen', False)}",
                f"ico_path={ico_path} exists={ico_path.exists()}",
                f"qt_avail={QSystemTrayIcon.isSystemTrayAvailable()} qt_vis={self.tray.isVisible()}",
                f"qt_icon_null={self.tray.icon().isNull()} qt_icon_sizes={[(s.width(), s.height()) for s in self.tray.icon().availableSizes()]}",
                f"qt_geom=({geom.x()},{geom.y()},{geom.width()},{geom.height()})",
                f"native_Shell_NotifyIconW_ok={ok} win32_err={win_err}",
                f"qt_warnings={_QT_STARTUP_WARNINGS}",
            ]
            (APP_DIR / "tray_diag.txt").write_text("\n".join(diag_lines) + "\n", encoding="utf-8")
        except Exception:
            pass

    def _on_native_tray_left_click(self) -> None:
        if not self.isVisible():
            self.show()
        self.raise_()
        self.brain.on_pet_head(0.0, -14.0)

    def _on_native_tray_right_click(self) -> None:
        menu = self._build_menu()
        menu.exec_(QCursor.pos())

    def _rebuild_tray_menu(self) -> None:
        self._tray_menu = self._build_menu()
        self.tray.setContextMenu(self._tray_menu)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            if not self.isVisible():
                self.show()
            self.raise_()
            self.brain.on_pet_head(0.0, -14.0)

    def _build_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setStyleSheet(
            """
            QMenu {
                background-color: #FFFDFB;
                border: 1px solid #C8C2E0;
                border-radius: 10px;
                padding: 6px;
                color: #2E2942;
                font-family: "Microsoft YaHei UI";
                font-size: 9pt;
            }
            QMenu::item {
                padding: 6px 22px 6px 14px;
                border-radius: 6px;
            }
            QMenu::item:selected {
                background-color: #ECE9FF;
                color: #2B2454;
            }
            QMenu::separator {
                height: 1px;
                background: #E7E3F3;
                margin: 4px 8px;
            }
            """
        )

        # 1. Focus mode controls
        if self.brain.focus_active:
            rem = self.brain.format_focus_remaining()
            act_stop = QAction(f"⏱ 专注陪写中 ({rem}) — 点击结束", menu)
            act_stop.triggered.connect(lambda: self._stop_focus())
            menu.addAction(act_stop)
        else:
            act_focus = QAction("👓 开启 25 分钟专注陪写", menu)
            act_focus.triggered.connect(lambda: self._start_focus(25.0))
            menu.addAction(act_focus)

            sub_focus = menu.addMenu("⏱ 更多专注时长")
            for label, mins in [("15 分钟轻专注", 15.0), ("45 分钟深度专注", 45.0), ("1 分钟体验测试", 1.0)]:
                a = QAction(label, sub_focus)
                a.triggered.connect(lambda _chk=False, m=mins: self._start_focus(m))
                sub_focus.addAction(a)

        act_stretch = QAction("🐾 让小猫伸个懒腰", menu)
        act_stretch.setEnabled(not self.brain.focus_active)
        act_stretch.triggered.connect(self.brain.trigger_stretch)
        menu.addAction(act_stretch)

        toy_label = (
            "✦ 发光四芒星逗猫模式" if self.skin == "hakimi" else "🔴 激光红点逗猫模式"
        )
        act_toy = QAction(toy_label, menu, checkable=True)
        act_toy.setChecked(self.brain.toy_mode)
        act_toy.setEnabled(not self.brain.focus_active)
        act_toy.triggered.connect(self._toggle_toy_mode)
        menu.addAction(act_toy)

        # Token dried fish feeding & lightweight companion stats ledger
        fish_n = int(self.stats.get("fish_count", 0))
        feed_label = (
            f"🐟 投喂 Token 小鱼干 (余 {fish_n} 条)"
            if self.skin == "hakimi"
            else f"🐟 投喂小鱼干 (余 {fish_n} 条)"
        )
        act_feed = QAction(feed_label, menu)
        act_feed.triggered.connect(self._feed_fish)
        menu.addAction(act_feed)

        lv, title, score = compute_affinity(self.stats)
        stats_menu = menu.addMenu(f"📊 陪伴小账本 ({title.split(' ')[0]})")
        for line in (
            f"🏅 {title}（好感 {score}）",
            f"🐟 小鱼干库存：{fish_n} 条（累计投喂 {int(self.stats.get('total_fed', 0))} 次）",
            f"🍅 今日专注：{int(self.stats.get('today_focus_minutes', 0))} 分钟（{int(self.stats.get('today_focus_sessions', 0))} 次）",
            f"📈 累计专注：{int(self.stats.get('total_focus_minutes', 0))} 分钟（{int(self.stats.get('total_focus_sessions', 0))} 次）",
            f"💕 累计摸头：{int(self.stats.get('total_pets', 0))} 次",
        ):
            info_act = QAction(line, stats_menu)
            info_act.setEnabled(False)
            stats_menu.addAction(info_act)

        menu.addSeparator()

        # 2. Skin selector
        skin_menu = menu.addMenu("🎨 切换猫猫皮肤")
        skin_group = QActionGroup(skin_menu)
        skin_group.setExclusive(True)
        for label, key in [("✦ 炫彩哈基米（Gemini娘）", "hakimi"), ("🐈 打盹小黑猫", "black_cat")]:
            a = QAction(label, skin_menu, checkable=True)
            a.setChecked(self.skin == key)
            a.triggered.connect(lambda _chk=False, k=key: self._set_skin(k))
            skin_group.addAction(a)
            skin_menu.addAction(a)

        # 3. Scale selector
        scale_menu = menu.addMenu("📐 尺寸大小")
        scale_group = QActionGroup(scale_menu)
        scale_group.setExclusive(True)
        for label, val in [("小巧 (0.85x)", 0.85), ("标准 (1.0x)", 1.0), ("大号 (1.25x)", 1.25)]:
            a = QAction(label, scale_menu, checkable=True)
            a.setChecked(abs(self.scale_factor - val) < 0.05)
            a.triggered.connect(lambda _chk=False, v=val: self._set_scale(v))
            scale_group.addAction(a)
            scale_menu.addAction(a)

        # 4. Docking & Snapping options
        dock_menu = menu.addMenu("🧲 停靠与吸附")
        act_dock_tb = QAction("回到任务栏右下角", dock_menu)
        act_dock_tb.triggered.connect(self._on_return_taskbar)
        dock_menu.addAction(act_dock_tb)

        act_follow = QAction("自动跟随浏览器上沿", dock_menu, checkable=True)
        act_follow.setChecked(self.follow_browser)
        act_follow.triggered.connect(self._toggle_follow_browser)
        dock_menu.addAction(act_follow)

        # 5. Interactive rhythm & sound toggles
        act_typing = QAction("⌨️ 打字陪写律动", menu, checkable=True)
        act_typing.setChecked(self.typing_rhythm)
        act_typing.triggered.connect(self._toggle_typing_rhythm)
        menu.addAction(act_typing)

        act_music = QAction("🎵 听歌跟随摇摆", menu, checkable=True)
        act_music.setChecked(self.music_groove)
        act_music.triggered.connect(self._toggle_music_groove)
        menu.addAction(act_music)

        remind_menu = menu.addMenu("🕰️ 温柔提醒设置")
        act_hourly = QAction("整点温柔报时", remind_menu, checkable=True)
        act_hourly.setChecked(self.hourly_chime)
        act_hourly.triggered.connect(self._toggle_hourly_chime)
        remind_menu.addAction(act_hourly)

        act_water = QAction("每 45 分钟喝水提醒", remind_menu, checkable=True)
        act_water.setChecked(self.water_reminder)
        act_water.triggered.connect(self._toggle_water_reminder)
        remind_menu.addAction(act_water)

        act_bat = QAction("⚡ 笔记本低电量提醒 (≤20%)", remind_menu, checkable=True)
        act_bat.setChecked(self.battery_alert)
        act_bat.triggered.connect(self._toggle_battery_alert)
        remind_menu.addAction(act_bat)

        act_murmur = QAction("💬 随机发呆碎碎念", remind_menu, checkable=True)
        act_murmur.setChecked(self.ambient_murmur)
        act_murmur.triggered.connect(self._toggle_ambient_murmur)
        remind_menu.addAction(act_murmur)

        remind_menu.addSeparator()

        act_test_murmur = QAction("偷听一句小猫碎碎念", remind_menu)
        act_test_murmur.triggered.connect(self._test_ambient_murmur)
        remind_menu.addAction(act_test_murmur)

        act_test_hr = QAction("试听一次当前时段报时", remind_menu)
        act_test_hr.triggered.connect(self._test_hourly_chime)
        remind_menu.addAction(act_test_hr)

        act_test_bat = QAction("预览一次低电量急急猫提醒", remind_menu)
        act_test_bat.triggered.connect(self._test_battery_alert)
        remind_menu.addAction(act_test_bat)

        act_sound = QAction("🔔 到点轻柔提示音", menu, checkable=True)
        act_sound.setChecked(self.sound_enabled)
        act_sound.triggered.connect(self._toggle_sound)
        menu.addAction(act_sound)

        act_top = QAction("📌 始终置顶", menu, checkable=True)
        act_top.setChecked(self.always_on_top)
        act_top.triggered.connect(self._toggle_always_on_top)
        menu.addAction(act_top)

        menu.addSeparator()

        act_vis = QAction("👁 暂时隐藏小猫" if self.isVisible() else "👁 唤出小猫", menu)
        act_vis.triggered.connect(self._toggle_visible)
        menu.addAction(act_vis)

        act_quit = QAction("👋 退出挂件", menu)
        act_quit.triggered.connect(self._quit_app)
        menu.addAction(act_quit)

        return menu

    # ------------------------------------------------------------------
    # Menu Action Handlers
    # ------------------------------------------------------------------
    def _start_focus(self, minutes: float) -> None:
        self.toy_overlay.hide()
        self.brain.start_focus(minutes)
        self._rebuild_tray_menu()

    def _stop_focus(self) -> None:
        self.brain.stop_focus()
        self._rebuild_tray_menu()

    def _set_skin(self, skin: str) -> None:
        self.skin = skin
        self.brain.set_skin(skin)
        icon = make_tray_icon(skin, self.renderer)
        self.setWindowIcon(icon)
        app = QApplication.instance()
        if app is not None:
            app.setWindowIcon(icon)
        if self._native_tray is not None:
            self._native_tray.set_icon(_resolve_ico_path(skin))
        else:
            self.tray.setIcon(icon)
        self._persist_state()
        self._rebuild_tray_menu()

    def _set_scale(self, scale: float) -> None:
        self._apply_scale(scale, reposition=True)
        self._rebuild_tray_menu()

    def _on_return_taskbar(self) -> None:
        self.follow_browser = False
        self._glide_target = None
        self._dock_to_taskbar(save=True)
        self.brain.show_bubble("啪嗒～回到任务栏趴好啦！", 2.4)
        self._rebuild_tray_menu()

    def _toggle_follow_browser(self, checked: bool) -> None:
        self.follow_browser = checked
        self._glide_target = None
        self._persist_state()
        if checked:
            self.brain.show_bubble("开启浏览器边沿跟随啦，非全屏时会趴过去哦～", 3.2)
        else:
            self.brain.show_bubble("已切换回自由停靠 + 边缘磁吸模式～", 2.8)
        self._rebuild_tray_menu()

    def _feed_fish(self) -> None:
        fish_n = int(self.stats.get("fish_count", 0))
        if fish_n <= 0:
            self.brain.on_feed_fish(False, 0)
            return
        self.stats["fish_count"] = fish_n - 1
        self.stats["total_fed"] = int(self.stats.get("total_fed", 0)) + 1
        self._sync_affinity_to_brain()
        self._persist_state()
        self.brain.on_feed_fish(True, self.stats["fish_count"])
        self._rebuild_tray_menu()

    def _toggle_hourly_chime(self, checked: bool) -> None:
        self.hourly_chime = checked
        self._last_chime_hour = datetime.now().hour
        self._persist_state()
        self.brain.show_bubble(
            "开启整点温柔报时啦，每个整点都会提醒你喵🕰️" if checked else "已关闭整点报时～",
            2.8,
        )
        self._rebuild_tray_menu()

    def _toggle_water_reminder(self, checked: bool) -> None:
        self.water_reminder = checked
        self._water_elapsed_sec = 0.0
        self._persist_state()
        self.brain.show_bubble(
            "开启 45 分钟喝水提醒啦，记得多喝温水喵💧" if checked else "已关闭喝水提醒～",
            2.8,
        )
        self._rebuild_tray_menu()

    def _toggle_toy_mode(self, checked: bool) -> None:
        self.brain.set_toy_mode(checked)
        if checked:
            self.toy_overlay._inited = False
            self.toy_overlay.step(0.016, self.skin)
            self.toy_overlay.show()
        else:
            self.toy_overlay.hide()
        self._rebuild_tray_menu()

    def _toggle_battery_alert(self, checked: bool) -> None:
        self.battery_alert = checked
        self._persist_state()
        self.brain.show_bubble(
            "开启低电量急急猫提醒啦，掉到 20% 以下我会立刻喊你插电喵⚡"
            if checked
            else "已关闭低电量提醒～",
            3.0,
        )
        self._rebuild_tray_menu()

    def _test_battery_alert(self) -> None:
        self.brain.on_low_battery(18, critical=False)
        if self.sound_enabled:
            play_soft_ding()

    def _test_hourly_chime(self) -> None:
        self.brain.on_hourly_chime(datetime.now().hour)
        if self.sound_enabled:
            play_soft_ding()

    def _toggle_ambient_murmur(self, checked: bool) -> None:
        self.ambient_murmur = checked
        self.brain.ambient_murmur_enabled = checked
        self._persist_state()
        if checked:
            self.brain.show_bubble("好呀，偶尔偷偷念叨两句喵w", 2.6, whisper=True)
        else:
            self.brain.show_bubble("明白，乖乖闭嘴安静陪你～", 2.4, whisper=True)
        self._rebuild_tray_menu()

    def _test_ambient_murmur(self) -> None:
        self.brain.trigger_random_murmur()

    def _toggle_typing_rhythm(self, checked: bool) -> None:
        self.typing_rhythm = checked
        self._persist_state()
        self.brain.show_bubble(
            "开启打字陪写律动啦，你敲代码我给你打节拍喵～" if checked else "已关闭打字律动，安静打盹～",
            2.6,
        )
        self._rebuild_tray_menu()

    def _toggle_music_groove(self, checked: bool) -> None:
        self.music_groove = checked
        self._persist_state()
        self.brain.show_bubble(
            "开启听歌摇摆啦，放 BGM 我就跟着晃耳朵喵♪" if checked else "已关闭听歌摇摆，安静打盹～",
            2.6,
        )
        self._rebuild_tray_menu()

    def _toggle_sound(self, checked: bool) -> None:
        self.sound_enabled = checked
        self._persist_state()
        if checked:
            play_gentle_chime()
        self._rebuild_tray_menu()

    def _toggle_always_on_top(self, checked: bool) -> None:
        self.always_on_top = checked
        was_vis = self.isVisible()
        self._setup_window_flags()
        if was_vis:
            self.show()
        self._persist_state()
        self._rebuild_tray_menu()

    def _toggle_visible(self) -> None:
        if self.isVisible():
            self.toy_overlay.hide()
            if self.brain.toy_mode:
                self.brain.set_toy_mode(False)
            self.hide()
        else:
            self.show()
            self.raise_()
        self._rebuild_tray_menu()

    def _quit_app(self) -> None:
        self._persist_state()
        self.toy_overlay.hide()
        self.audio_sensor.close()
        if self._native_tray is not None:
            self._native_tray.remove()
        self.tray.hide()
        QApplication.quit()

    # ------------------------------------------------------------------
    # Mouse Events (Petting vs Dragging & Right-Click Menu)
    # ------------------------------------------------------------------
    def _is_point_on_cat(self, local_pos: QPoint) -> bool:
        lx = local_pos.x() / self.scale_factor
        ly = local_pos.y() / self.scale_factor
        cat_box = QRectF(28.0, 56.0, 184.0, 166.0)
        return cat_box.contains(lx, ly)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._press_global = event.globalPos()
            self._last_drag_global = event.globalPos()
            self._drag_offset = event.globalPos() - self.frameGeometry().topLeft()
            self._moved_during_press = False
            event.accept()
        elif event.button() == Qt.RightButton:
            menu = self._build_menu()
            menu.exec_(event.globalPos())
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._press_global is not None and (event.buttons() & Qt.LeftButton):
            dist = (event.globalPos() - self._press_global).manhattanLength()
            if dist > 6:
                if not self._moved_during_press:
                    self._moved_during_press = True
                    self.brain.is_dragging = True
                    self._glide_target = None
                    self.setCursor(Qt.ClosedHandCursor)
                if self._last_drag_global is not None:
                    delta = event.globalPos() - self._last_drag_global
                    self.brain.on_drag_motion(
                        delta.x() / self.scale_factor,
                        delta.y() / self.scale_factor,
                    )
                self._last_drag_global = event.globalPos()
                self.move(event.globalPos() - self._drag_offset)
            event.accept()
        else:
            if self._is_point_on_cat(event.pos()):
                self.setCursor(Qt.PointingHandCursor)
            else:
                self.setCursor(Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._press_global is not None:
            if self._moved_during_press:
                self.brain.is_dragging = False
                self.setCursor(Qt.ArrowCursor)

                # If user manually drags while follow_browser is on, respect their placement
                if self.follow_browser:
                    self.follow_browser = False
                    self._rebuild_tray_menu()

                nx, ny, snap_kind = snap_position_on_release(
                    self.x(),
                    self.y(),
                    self.width(),
                    self._perch_y_px(),
                    own_hwnd=int(self.winId()),
                )
                self.move(nx, ny)
                self._persist_state()
                if snap_kind == "taskbar":
                    self.brain.show_bubble("啪嗒～吸在任务栏上啦", 1.8)
                elif snap_kind == "window":
                    self.brain.show_bubble("啪嗒～趴在窗口边沿啦", 1.8)
            else:
                # Short click = pet the cat's head!
                lx = event.pos().x() / self.scale_factor - HEAD_CENTER[0]
                ly = event.pos().y() / self.scale_factor - HEAD_CENTER[1]
                self.brain.on_pet_head(lx, ly)
                self.stats["total_pets"] = int(self.stats.get("total_pets", 0)) + 1
                self._sync_affinity_to_brain()
                self._unsaved_pets += 1
                if self._unsaved_pets >= 5:
                    self._unsaved_pets = 0
                    self._persist_state()
            self._press_global = None
            self._moved_during_press = False
            event.accept()

    # ------------------------------------------------------------------
    # Animation Tick & Browser Edge Glide
    # ------------------------------------------------------------------
    def _on_tick(self) -> None:
        now = time.monotonic()
        dt = now - self._last_tick
        self._last_tick = now

        # Smooth glide toward auto-follow target if active
        if self._glide_target is not None and not self.brain.is_dragging:
            cx, cy = self.x(), self.y()
            tx, ty = self._glide_target.x(), self._glide_target.y()
            dx, dy = tx - cx, ty - cy
            if abs(dx) <= 2 and abs(dy) <= 2:
                self.move(tx, ty)
                self._glide_target = None
            else:
                step = min(1.0, dt * 9.5)
                self.move(int(round(cx + dx * step)), int(round(cy + dy * step)))

        # Global cursor proximity check (so cat peeks up as mouse passes over its head!)
        gpos = QCursor.pos()
        head_gx = self.x() + HEAD_CENTER[0] * self.scale_factor
        head_gy = self.y() + HEAD_CENTER[1] * self.scale_factor
        rel_x = (gpos.x() - head_gx) / self.scale_factor
        rel_y = (gpos.y() - head_gy) / self.scale_factor

        # Elliptical proximity zone biased slightly above the cat's head
        norm_dx = rel_x / 135.0
        norm_dy = (rel_y + 28.0) / 115.0
        is_near = (norm_dx * norm_dx + norm_dy * norm_dy) <= 1.0

        self.brain.on_mouse_relative(rel_x / 95.0, rel_y / 85.0, is_near)
        self._hovering_cat = (-85.0 <= rel_x <= 85.0) and (-68.0 <= rel_y <= 82.0)

        # Sample lightweight typing rhythm, global I/O idle time & Windows audio peak sensors
        if self.typing_rhythm:
            presses = self.typing_sensor.poll_new_presses()
            if presses > 0:
                self.brain.on_typing_beat(presses)

        level, is_playing, beat_hit = self.audio_sensor.sample(dt)
        io_idle_sec = get_system_io_idle_seconds()
        # Smart sleep: only doze off when BOTH no audio playing AND no mouse/keyboard I/O!
        self.brain.on_activity_status(io_idle_sec, is_playing)

        if self.music_groove:
            self.brain.on_audio_sample(level, is_playing, beat_hit)
        else:
            self.brain.on_audio_sample(0.0, False, False)

        # Toy mode click-through glowing star / laser dot update & click pounce!
        if self.brain.toy_mode and self.isVisible():
            self.toy_overlay.step(dt, self.skin)
            if self.click_sensor.poll_clicked():
                self.toy_overlay.trigger_pulse()
                self.brain.on_toy_click()
        elif self.toy_overlay.isVisible():
            self.toy_overlay.hide()

        # Advance simulation
        self.brain.update(dt)

        # Play gentle chime, award Token fish snacks & record focus stats when session finishes
        if self.brain.consume_focus_finished_event():
            mins = max(1, int(round(self.brain.focus_last_completed_minutes)))
            reward = max(1, int(round(self.brain.focus_last_completed_minutes / 12.0)))
            self._rollover_daily_stats(datetime.now())
            self.stats["fish_count"] = int(self.stats.get("fish_count", 0)) + reward
            self.stats["today_focus_sessions"] = int(self.stats.get("today_focus_sessions", 0)) + 1
            self.stats["today_focus_minutes"] = int(self.stats.get("today_focus_minutes", 0)) + mins
            self.stats["total_focus_sessions"] = int(self.stats.get("total_focus_sessions", 0)) + 1
            self.stats["total_focus_minutes"] = int(self.stats.get("total_focus_minutes", 0)) + mins
            self._sync_affinity_to_brain()
            self._persist_state()
            if self.sound_enabled:
                play_gentle_chime()
            self._rebuild_tray_menu()
            if self.isVisible():
                self.raise_()

        # Update tray tooltip ONLY when text actually changes (never spam Shell_NotifyIconW at 30Hz!)
        if self.brain.focus_active:
            rem = self.brain.format_focus_remaining()
            new_tip = f"桌角小猫 — 专注陪写中 {rem}"
        else:
            new_tip = "桌角小猫（左键摸头/拖动，右键菜单）"
        if new_tip != self._last_tray_tip:
            self._last_tray_tip = new_tip
            if self._native_tray is not None:
                self._native_tray.set_tooltip(new_tip)
            else:
                self.tray.setToolTip(new_tip)

        # Adaptive FPS to keep background CPU ultra-low
        target_interval = max(16, int(1000 / self.brain.recommended_fps()))
        if abs(self._anim_timer.interval() - target_interval) >= 6:
            self._anim_timer.setInterval(target_interval)

        self.update()

    def _on_clock_tick(self) -> None:
        """1-second wall-clock scheduler for daily rollover, hourly greeting, and water reminder."""
        now_dt = datetime.now()
        if self._rollover_daily_stats(now_dt):
            self._rebuild_tray_menu()
            self.brain.show_bubble(
                "零点新一天啦！领到 +2 条今日份 Token 小鱼干，记得早点睡喵✦"
                if self.skin == "hakimi"
                else "新的一天开始啦～领到 +2 条小鱼干，早点休息哦！",
                4.5,
            )

        if self.hourly_chime and now_dt.hour != self._last_chime_hour and now_dt.minute == 0:
            self._last_chime_hour = now_dt.hour
            self.brain.on_hourly_chime(now_dt.hour)
            if self.sound_enabled:
                play_soft_ding()

        if self.water_reminder:
            self._water_elapsed_sec += 1.0
            if self._water_elapsed_sec >= 45 * 60:
                self._water_elapsed_sec = 0.0
                self.brain.on_water_reminder()
                if self.sound_enabled:
                    play_soft_ding()

        if self.battery_alert:
            ev, pct = self.battery_monitor.poll_event()
            if ev == "low_20":
                self.brain.on_low_battery(pct, critical=False)
                if self.sound_enabled:
                    play_soft_ding()
            elif ev == "low_10":
                self.brain.on_low_battery(pct, critical=True)
                if self.sound_enabled:
                    play_gentle_chime()
            elif ev == "plugged_in":
                self.brain.on_battery_plugged_in()
                if self.sound_enabled:
                    play_soft_ding()

    def _on_follow_poll(self) -> None:
        if not self.follow_browser or self.brain.is_dragging or not self.isVisible():
            return
        target = get_active_browser_perch(
            self.width(), self._perch_y_px(), own_hwnd=int(self.winId())
        )
        if target is None:
            target = get_taskbar_perch_pos(self.width(), self._perch_y_px())
        tx, ty = target
        if abs(tx - self.x()) > 4 or abs(ty - self.y()) > 4:
            self._glide_target = QPoint(tx, ty)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        pill_text = None
        if self.brain.focus_active and self._hovering_cat:
            pill_text = f"专注中 {self.brain.format_focus_remaining()}"
        self.renderer.render(
            painter,
            self.brain.pose,
            self.brain.particles,
            skin=self.skin,
            scale=self.scale_factor,
            focus_pill_text=pill_text,
            state=self.brain.state,
            is_dragging=self.brain.is_dragging,
        )


def main() -> int:
    qInstallMessageHandler(_qt_message_capture)
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    cat = DeskCatWidget()
    cat.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
