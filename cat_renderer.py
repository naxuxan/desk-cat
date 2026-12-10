"""Hand-drawn Q-version Live2D-style sprite renderer with dynamic eyes and ears.

Loads layered transparent high-DPI PNG sprites from `assets/<skin>/rig/` (with
graceful fallback to flat `assets/<skin>/<pose>.png`) and renders:
- Independently articulated left & right cat ears (twitching, airplane ears, bouncing)
- Real hand-drawn watercolor irises/pupils smoothly tracking the global mouse cursor
- Natural smooth blinking (including blinking behind focus glasses!)
- Seamless pose cross-fading, volume-preserving breathing squash & stretch,
  petting squish, purr micro-rumble, rising hearts, Zzz, sparkles, and bubbles.
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)

from cat_state import AnimPose, CatState, Particle

def _resolve_assets_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "assets"
    return Path(__file__).resolve().parent / "assets"


ASSETS_DIR = _resolve_assets_dir()

# Logical widget coordinate space (scaled by user_scale)
BASE_WIDTH = 240.0
BASE_HEIGHT = 242.0
PERCH_Y = 200.0  # Baseline where cat belly / sleeves rest on taskbar or window edge
CAT_CENTER_X = 120.0
HEAD_CENTER = (120.0, 128.0)

# High-DPI sprite source geometry (400x330 @2x -> 200x165 logical)
SRC_W = 400.0
SRC_H = 330.0
SPRITE_LOGICAL_W = 200.0
SPRITE_LOGICAL_H = 165.0
SPRITE_PERCH_LOCAL_Y = 143.0  # 286 * 0.5

POSE_KEYS = ("idle", "doze", "curious", "purr", "hiss", "focus", "stretch", "break")


def _c(hex_str: str, alpha: int = 255) -> QColor:
    col = QColor(hex_str)
    col.setAlpha(alpha)
    return col


def _make_pen(color: QColor, width: float = 2.0) -> QPen:
    return QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


@dataclass
class RigEyeItem:
    pixmap: QPixmap
    cx: float
    cy: float
    rx: float
    ry: float
    max_dx: float = 4.2
    max_dy: float = 2.8
    lash_pixmap: Optional[QPixmap] = None
    lash_cx: float = 0.0
    lash_cy: float = 0.0


@dataclass
class RigPoseLayers:
    body: QPixmap
    ear_l: Optional[QPixmap] = None
    ear_l_pivot: Tuple[float, float] = (0.0, 0.0)
    ear_r: Optional[QPixmap] = None
    ear_r_pivot: Tuple[float, float] = (0.0, 0.0)
    ahoge: Optional[QPixmap] = None
    ahoge_pivot: Tuple[float, float] = (0.0, 0.0)
    hair_back: Optional[QPixmap] = None
    hair_y_min: float = 140.0
    hair_y_max: float = 290.0
    hair_wave_start: float = 164.0
    tail: Optional[QPixmap] = None
    tail_pivot: Tuple[float, float] = (0.0, 0.0)
    perch_y_src: float = 286.0
    eye_mode: Optional[str] = None  # "stencil_iris" or "stencil_pupil"
    eyelid_color: QColor = field(default_factory=lambda: QColor(254, 232, 224))
    lash_color: QColor = field(default_factory=lambda: QColor(74, 48, 70))
    eye_fg: Optional[QPixmap] = None
    eyes: List[RigEyeItem] = field(default_factory=list)


class CatRenderer:
    """Renders high-DPI hand-drawn cat sprites with Live2D eye/ear articulation."""

    def __init__(self) -> None:
        self._font_bubble = QFont("Microsoft YaHei UI", 9)
        self._font_bubble.setWeight(QFont.Medium)
        self._font_whisper = QFont("Microsoft YaHei UI")
        self._font_whisper.setPointSizeF(8.5)
        self._font_whisper.setWeight(QFont.Medium)
        self._font_pill = QFont("Microsoft YaHei UI", 8)
        self._font_pill.setWeight(QFont.DemiBold)
        self._font_zzz = QFont("Comic Sans MS", 11, QFont.Bold)
        self._font_note = QFont("Segoe UI Symbol", 11, QFont.Bold)

        self._flat_sprites: Dict[str, Dict[str, QPixmap]] = {}
        self._rig_layers: Dict[str, Dict[str, RigPoseLayers]] = {}
        self._load_all_sprites()

        # Cross-fade state
        self._current_key: str = "doze"
        self._prev_key: str = "doze"
        self._fade_progress: float = 1.0
        self._last_pose_time: float = 0.0

    def _load_all_sprites(self) -> None:
        for skin in ("hakimi", "black_cat"):
            skin_dir = ASSETS_DIR / skin
            flat: Dict[str, QPixmap] = {}
            for key in POSE_KEYS:
                path = skin_dir / f"{key}.png"
                if path.exists():
                    pm = QPixmap(str(path))
                    if not pm.isNull():
                        flat[key] = pm
            self._flat_sprites[skin] = flat

            # Load Live2D rigged layers if present
            rig_dir = skin_dir / "rig"
            manifest_path = rig_dir / "rig.json"
            rigged: Dict[str, RigPoseLayers] = {}
            if manifest_path.exists():
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    for key, meta in manifest.items():
                        body_pm = QPixmap(str(rig_dir / meta["body"]))
                        if body_pm.isNull():
                            continue
                        ear_l_pm = QPixmap(str(rig_dir / meta["ear_l"]["file"]))
                        ear_r_pm = QPixmap(str(rig_dir / meta["ear_r"]["file"]))
                        layer = RigPoseLayers(
                            body=body_pm,
                            ear_l=ear_l_pm if not ear_l_pm.isNull() else None,
                            ear_l_pivot=(
                                float(meta["ear_l"]["pivot"][0]),
                                float(meta["ear_l"]["pivot"][1]),
                            ),
                            ear_r=ear_r_pm if not ear_r_pm.isNull() else None,
                            ear_r_pivot=(
                                float(meta["ear_r"]["pivot"][0]),
                                float(meta["ear_r"]["pivot"][1]),
                            ),
                        )
                        if "ahoge" in meta:
                            apm = QPixmap(str(rig_dir / meta["ahoge"]["file"]))
                            if not apm.isNull():
                                layer.ahoge = apm
                                layer.ahoge_pivot = (
                                    float(meta["ahoge"]["pivot"][0]),
                                    float(meta["ahoge"]["pivot"][1]),
                                )
                        if "hair_back" in meta:
                            hpm = QPixmap(str(rig_dir / meta["hair_back"]["file"]))
                            if not hpm.isNull():
                                layer.hair_back = hpm
                                layer.hair_y_min = float(meta["hair_back"].get("y_min", 140.0))
                                layer.hair_y_max = float(meta["hair_back"].get("y_max", 290.0))
                                layer.hair_wave_start = float(
                                    meta["hair_back"].get("wave_start", layer.hair_y_min + 28.0)
                                )
                        if "tail" in meta:
                            tpm = QPixmap(str(rig_dir / meta["tail"]["file"]))
                            if not tpm.isNull():
                                layer.tail = tpm
                                layer.tail_pivot = (
                                    float(meta["tail"]["pivot"][0]),
                                    float(meta["tail"]["pivot"][1]),
                                )
                        if "perch_y_src" in meta:
                            layer.perch_y_src = float(meta["perch_y_src"])
                        if "eyes" in meta:
                            em = meta["eyes"]
                            layer.eye_mode = em.get("mode")
                            layer.eyelid_color = QColor(*em["eyelid_color"])
                            layer.lash_color = QColor(*em["lash_color"])
                            fg_pm = QPixmap(str(rig_dir / em["fg_file"]))
                            layer.eye_fg = fg_pm if not fg_pm.isNull() else None
                            for item in em.get("items", []):
                                ipm = QPixmap(str(rig_dir / item["file"]))
                                if not ipm.isNull():
                                    lpm = None
                                    if "lash_file" in item:
                                        cand = QPixmap(str(rig_dir / item["lash_file"]))
                                        if not cand.isNull():
                                            lpm = cand
                                    layer.eyes.append(
                                        RigEyeItem(
                                            pixmap=ipm,
                                            cx=float(item["cx"]),
                                            cy=float(item["cy"]),
                                            rx=float(item["rx"]),
                                            ry=float(item["ry"]),
                                            max_dx=float(item.get("max_dx", 4.2)),
                                            max_dy=float(item.get("max_dy", 2.8)),
                                            lash_pixmap=lpm,
                                            lash_cx=float(item.get("lash_cx", item["cx"])),
                                            lash_cy=float(item.get("lash_cy", item["cy"])),
                                        )
                                    )
                        rigged[key] = layer
                except Exception:
                    rigged = {}
            self._rig_layers[skin] = rigged

    def get_tray_pixmap(self, skin: str) -> Optional[QPixmap]:
        """Return a crisp avatar pixmap for the Windows system tray icon."""
        skin_map = self._flat_sprites.get(skin) or {}
        return skin_map.get("idle") or skin_map.get("curious") or skin_map.get("doze")

    @staticmethod
    def _state_to_pose_key(state: CatState, is_dragging: bool = False, skin: str = "hakimi") -> str:
        if is_dragging:
            return "curious"
        if state == CatState.AWAKE:
            # Everyday active companion: Hakimi props her chin on both hands; Black Cat sits awake
            return "idle" if skin == "hakimi" else "curious"
        if state == CatState.CURIOUS:
            # Mouse approaches near head: leans forward with hands flat on the edge tracking cursor!
            return "curious"
        if state in (CatState.DOZE, CatState.EAR_TWITCH):
            return "doze"
        if state == CatState.PURR:
            return "purr"
        if state == CatState.HISS:
            return "hiss"
        if state == CatState.FOCUS:
            return "focus"
        if state == CatState.STRETCH:
            return "stretch"
        if state == CatState.BREAK_REMIND:
            return "break"
        return "idle" if skin == "hakimi" else "doze"

    def render(
        self,
        painter: QPainter,
        pose: AnimPose,
        particles: List[Particle],
        skin: str = "hakimi",
        scale: float = 1.0,
        focus_pill_text: Optional[str] = None,
        state: CatState = CatState.DOZE,
        is_dragging: bool = False,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.scale(scale, scale)

        is_hakimi = skin == "hakimi"

        # Update cross-fade between poses
        dt = max(0.0, min(0.1, pose.time - self._last_pose_time))
        self._last_pose_time = pose.time
        target_key = self._state_to_pose_key(state, is_dragging, skin=skin)
        if target_key != self._current_key:
            self._prev_key = self._current_key
            self._current_key = target_key
            self._fade_progress = 0.0
        elif self._fade_progress < 1.0:
            self._fade_progress = min(1.0, self._fade_progress + dt * 7.5)

        # 1. Soft grounding shadow along the perch baseline
        self._draw_shadow(painter, pose, is_hakimi)

        # 2. Compute live tween transform anchored at bottom-center (CAT_CENTER_X, PERCH_Y)
        breath_amp = 0.018 if state in (CatState.DOZE, CatState.FOCUS, CatState.AWAKE) else 0.024
        sx = 1.0 - pose.breath * (breath_amp * 0.45) + pose.squash * 0.14
        sy = 1.0 + pose.breath * breath_amp - pose.squash * 0.12

        rot_deg = 0.0
        dx = 0.0
        dy = 0.0

        if is_dragging:
            rot_deg = math.sin(pose.time * 7.5) * 4.5
        elif state == CatState.AWAKE:
            rot_deg = pose.look_x * 1.6
            dx = pose.look_x * 1.0
        elif state == CatState.CURIOUS:
            rot_deg = pose.look_x * 3.4
            dx = pose.look_x * 2.2
            dy = pose.look_y * 1.1
        elif state == CatState.FOCUS:
            rot_deg = pose.look_x * 1.6
            dx = pose.look_x * 1.0
        elif state == CatState.PURR:
            rot_deg = math.sin(pose.time * 3.6) * 2.4
            dx = math.sin(pose.time * 42.0) * 0.8 * pose.purr_vib
            dy = math.cos(pose.time * 37.0) * 0.5 * pose.purr_vib
        elif state == CatState.HISS:
            # Bristling puffed-up tremble!
            dx = math.sin(pose.time * 58.0) * 1.25 * pose.hiss_tremble
            dy = math.cos(pose.time * 51.0) * 0.55 * pose.hiss_tremble
            sy += 0.025 * pose.hiss_tremble
            rot_deg = math.sin(pose.time * 18.0) * 1.6 * pose.hiss_tremble
        elif state == CatState.EAR_TWITCH:
            twitch_imp = (pose.left_ear_twitch + pose.right_ear_twitch) / 18.0
            rot_deg = twitch_imp * 1.4
        elif state == CatState.STRETCH:
            sx += pose.stretch * 0.045
            sy += pose.stretch * 0.032
        elif state == CatState.BREAK_REMIND:
            rot_deg = math.sin(pose.time * 5.2) * 3.6
            dy = -abs(math.sin(pose.time * 5.2)) * 2.4

        # Subtle additive overlays: typing rhythm bounce + BGM music groove sway + toy pounce hop!
        if not is_dragging and state != CatState.HISS:
            if pose.toy_pounce > 0.02:
                dy -= math.sin(pose.toy_pounce * math.pi) * 8.5
                sy += pose.toy_pounce * 0.055
                sx -= pose.toy_pounce * 0.028
            if pose.typing_bounce > 0.02:
                sy += pose.typing_bounce * 0.022
                sx -= pose.typing_bounce * 0.010
                rot_deg += math.sin(pose.time * 15.0) * 1.5 * pose.typing_bounce
            if pose.music_groove > 0.04:
                rot_deg += math.sin(pose.music_phase) * 3.6 * pose.music_groove
                dy -= pose.music_beat_kick * 2.6
                sy += pose.music_beat_kick * 0.028
                sx -= pose.music_beat_kick * 0.014

        # Draw articulated sprite(s) anchored cleanly on PERCH_Y
        painter.save()
        painter.translate(CAT_CENTER_X + dx, PERCH_Y + dy)
        painter.rotate(rot_deg)
        painter.scale(sx, sy)

        if self._fade_progress < 0.99 and self._prev_key != self._current_key:
            u = self._fade_progress
            eased = u * u * (3.0 - 2.0 * u)
            self._draw_rigged_pose(painter, skin, self._prev_key, pose, opacity=1.0 - eased)
            self._draw_rigged_pose(painter, skin, self._current_key, pose, opacity=eased)
        else:
            self._draw_rigged_pose(painter, skin, self._current_key, pose, opacity=1.0)

        # Playful subtle motion flick lines near twitching ear during EAR_TWITCH
        if state == CatState.EAR_TWITCH:
            self._draw_ear_twitch_marks(painter, pose, is_hakimi)

        painter.restore()

        # 3. Floating particles (Zzz, hearts, 4-point sparkles, notes)
        self._draw_particles(painter, particles, is_hakimi)

        # 4. Focus countdown pill (shown cleanly on hover)
        if focus_pill_text and pose.bubble_alpha < 0.25:
            self._draw_focus_pill(painter, focus_pill_text, is_hakimi)

        # 5. Hand-drawn speech / whisper bubble
        if pose.bubble_alpha > 0.02 and pose.bubble_text:
            self._draw_bubble(
                painter,
                pose.bubble_text,
                pose.bubble_alpha,
                is_hakimi,
                whisper=pose.bubble_whisper,
            )

        painter.restore()

    # ------------------------------------------------------------------
    # Live2D Layered Pose Drawing (Articulated Ears + Tracking/Blinking Eyes)
    # ------------------------------------------------------------------
    def _draw_rigged_pose(
        self,
        painter: QPainter,
        skin: str,
        pose_key: str,
        pose: AnimPose,
        opacity: float = 1.0,
    ) -> None:
        if opacity <= 0.01:
            return

        rig = (self._rig_layers.get(skin) or {}).get(pose_key)
        if rig is None:
            # Graceful fallback to flat sprite
            pm = (self._flat_sprites.get(skin) or {}).get(pose_key)
            if pm is not None:
                painter.save()
                painter.setOpacity(opacity)
                dst_rect = QRectF(
                    -SPRITE_LOGICAL_W * 0.5,
                    -SPRITE_PERCH_LOCAL_Y,
                    SPRITE_LOGICAL_W,
                    SPRITE_LOGICAL_H,
                )
                painter.drawPixmap(dst_rect, pm, QRectF(pm.rect()))
                painter.restore()
            return

        painter.save()
        painter.setOpacity(opacity)
        # Map 400x330 source space into logical sprite box anchored flush on per-pose perch_y_src!
        scale_x = SPRITE_LOGICAL_W / SRC_W
        scale_y = SPRITE_LOGICAL_H / SRC_H
        perch_local_y = rig.perch_y_src * scale_y
        painter.translate(-SPRITE_LOGICAL_W * 0.5, -perch_local_y)
        painter.scale(scale_x, scale_y)

        # 0. Flowing back-hair wind-wave deformer (Hakimi) drawn BEHIND body/sleeves!
        # Static upward overlap + weld zone (y_min..wave_start) stays strictly dx=0.0 so ZERO alpha crack appears!
        if rig.hair_back is not None:
            y0 = rig.hair_y_min
            y1 = rig.hair_y_max
            wave_y0 = min(y1 - 8.0, max(y0, rig.hair_wave_start))
            if wave_y0 > y0:
                weld_r = QRectF(0.0, y0, SRC_W, (wave_y0 - y0) + 2.0)
                painter.drawPixmap(weld_r, rig.hair_back, weld_r)

            strips = 16
            sh = max(1.0, (y1 - wave_y0) / strips)
            sway_px = pose.hair_sway * 7.2
            t_now = pose.time
            for i in range(strips):
                sy = wave_y0 + i * sh
                t = i / float(strips)  # starts at exact 0.0 -> quadratic ease-in with zero slope!
                wind = math.sin(t * 3.4 - t_now * 2.5) * 3.2 + math.sin(t * 5.8 - t_now * 4.1) * 0.9
                dx = max(-9.5, min(9.5, (t * t) * (wind + sway_px)))
                src_r = QRectF(0.0, sy, SRC_W, sh + 1.8)
                dst_r = QRectF(dx, sy, SRC_W, sh + 1.8)
                painter.drawPixmap(dst_r, rig.hair_back, src_r)

        # 0b. Articulated fluffy tail (Black Cat) drawn BEHIND body!
        if rig.tail is not None:
            tx, ty = rig.tail_pivot
            tail_deg = max(-14.0, min(14.0, pose.tail_angle))
            painter.save()
            painter.translate(tx, ty)
            painter.rotate(tail_deg)
            painter.translate(-tx, -ty)
            painter.drawPixmap(0, 0, rig.tail)
            painter.restore()

        # 0c. Articulated bouncy curly ahoge (Hakimi) drawn BEHIND bangs!
        if rig.ahoge is not None:
            ax, ay = rig.ahoge_pivot
            ahoge_deg = max(-16.0, min(16.0, pose.ahoge_angle))
            painter.save()
            painter.translate(ax, ay)
            painter.rotate(ahoge_deg)
            painter.translate(-ax, -ay)
            painter.drawPixmap(0, 0, rig.ahoge)
            painter.restore()

        # Clamp ear angles softly so tucked base skirt always stays seamless
        ear_l_deg = max(-14.0, min(14.0, pose.left_ear_twitch))
        ear_r_deg = max(-14.0, min(14.0, pose.right_ear_twitch))

        # 1. Articulated left & right ears drawn BEHIND head/bangs/star-clip
        if rig.ear_l is not None:
            px, py = rig.ear_l_pivot
            painter.save()
            painter.translate(px, py)
            painter.rotate(ear_l_deg)
            painter.translate(-px, -py)
            painter.drawPixmap(0, 0, rig.ear_l)
            painter.restore()

        if rig.ear_r is not None:
            px, py = rig.ear_r_pivot
            painter.save()
            painter.translate(px, py)
            painter.rotate(ear_r_deg)
            painter.translate(-px, -py)
            painter.drawPixmap(0, 0, rig.ear_r)
            painter.restore()

        # 2. Body layer (head, bangs, star clip, outfit, empty eye sockets)
        painter.drawPixmap(0, 0, rig.body)

        # 3. Dynamic mouse-tracking eyes + animated descending upper eyelashes behind stencil FG
        if rig.eyes:
            is_hakimi = skin == "hakimi"
            blink = max(0.0, min(1.0, pose.blink))

            for eye in rig.eyes:
                cx, cy, rx, ry = eye.cx, eye.cy, eye.rx, eye.ry
                gaze_x = pose.look_x * eye.max_dx
                gaze_y = pose.look_y * eye.max_dy

                painter.save()
                # Elliptical clip strictly inside the 14px FG stencil frame (zero corner bleed!)
                eclip = QPainterPath()
                eclip.addEllipse(QRectF(cx - rx * 1.15, cy - ry * 1.15, rx * 2.30, ry * 2.30))
                painter.setClipPath(eclip)

                # Moving genuine hand-drawn iris/pupil
                if blink < 0.90:
                    painter.save()
                    painter.translate(cx + gaze_x, cy + gaze_y)
                    painter.scale(1.0, max(0.10, 1.0 - blink * 0.88))
                    painter.translate(-cx, -cy)
                    painter.drawPixmap(0, 0, eye.pixmap)
                    painter.restore()

                # Smooth descending eyelid curtain
                if blink > 0.02:
                    lid_h = (ry * 2.55) * blink
                    lid_y = cy - ry * 1.28
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(QBrush(rig.eyelid_color))
                    painter.drawRect(QRectF(cx - rx * 1.25, lid_y, rx * 2.5, lid_h))

                painter.restore()

                # Real hand-drawn upper eyelash smoothly descending & flattening with the eyelid!
                drop_y = blink * ((cy + ry * 0.28) - eye.lash_cy)
                if eye.lash_pixmap is not None:
                    lash_sy = max(0.28, 1.0 - blink * 0.72)
                    lash_opacity = max(0.0, 1.0 - max(0.0, (blink - 0.65) / 0.35))
                    if lash_opacity > 0.01:
                        painter.save()
                        painter.setOpacity(opacity * lash_opacity)
                        painter.translate(eye.lash_cx, eye.lash_cy + drop_y)
                        painter.scale(1.0, lash_sy)
                        painter.translate(-eye.lash_cx, -eye.lash_cy)
                        painter.drawPixmap(0, 0, eye.lash_pixmap)
                        painter.restore()

                # Seamless closed sleeping lash curve fading in at the bottom of the blink
                if blink > 0.45:
                    close_alpha = min(1.0, (blink - 0.45) / 0.40)
                    edge_y = eye.lash_cy + drop_y + 1.5
                    arc = QPainterPath()
                    arc.moveTo(cx - rx * 1.02, edge_y - 2.0)
                    arc.quadTo(cx, edge_y + 5.2 * close_alpha, cx + rx * 1.02, edge_y - 2.0)
                    painter.save()
                    painter.setOpacity(opacity * close_alpha)
                    painter.setPen(
                        QPen(
                            rig.lash_color,
                            4.0 if is_hakimi else 3.6,
                            Qt.SolidLine,
                            Qt.RoundCap,
                            Qt.RoundJoin,
                        )
                    )
                    painter.setBrush(Qt.NoBrush)
                    painter.drawPath(arc)
                    painter.restore()

            # Pixel-exact stencil foreground frame ALWAYS on top (real bangs, cheeks, gold glasses!)
            if rig.eye_fg is not None:
                painter.drawPixmap(0, 0, rig.eye_fg)

        painter.restore()

    # ------------------------------------------------------------------
    # Soft Ground Contact Shadow
    # ------------------------------------------------------------------
    def _draw_shadow(self, painter: QPainter, pose: AnimPose, is_hakimi: bool) -> None:
        w = 132.0 if is_hakimi else 118.0
        grad = QRadialGradient(CAT_CENTER_X, PERCH_Y + 1.0, w * 0.5)
        grad.setColorAt(0.0, QColor(24, 20, 42, 68))
        grad.setColorAt(0.65, QColor(24, 20, 42, 24))
        grad.setColorAt(1.0, QColor(24, 20, 42, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(grad))
        painter.drawEllipse(QRectF(CAT_CENTER_X - w * 0.5, PERCH_Y - 4.0, w, 12.0))

    # ------------------------------------------------------------------
    # Cute Anime Ear-Twitch Motion Marks
    # ------------------------------------------------------------------
    def _draw_ear_twitch_marks(
        self, painter: QPainter, pose: AnimPose, is_hakimi: bool
    ) -> None:
        side = -1 if abs(pose.left_ear_twitch) >= abs(pose.right_ear_twitch) else 1
        mag = max(abs(pose.left_ear_twitch), abs(pose.right_ear_twitch)) / 18.0
        alpha = int(min(1.0, mag * 1.4) * 200)
        if alpha < 18:
            return
        ex = side * (48.0 if is_hakimi else 42.0)
        ey = -114.0 if is_hakimi else -92.0
        col = _c("#B2A4FF", alpha) if is_hakimi else _c("#F5CB69", alpha)
        painter.setPen(_make_pen(col, 2.0))
        painter.drawLine(QPointF(ex, ey), QPointF(ex + side * 7.0, ey - 6.0))
        painter.drawLine(QPointF(ex + side * 3.5, ey + 6.0), QPointF(ex + side * 11.0, ey + 2.0))

    # ------------------------------------------------------------------
    # Floating Particles (Zzz, Hearts, Sparkles, Notes)
    # ------------------------------------------------------------------
    def _draw_particles(
        self, painter: QPainter, particles: List[Particle], is_hakimi: bool
    ) -> None:
        hx = CAT_CENTER_X
        hy = 88.0 if is_hakimi else 104.0

        for pt in particles:
            u = pt.age / pt.lifetime
            alpha = math.sin(min(1.0, u / 0.18) * math.pi * 0.5) * (
                1.0 - max(0.0, (u - 0.55) / 0.45)
            )
            alpha_i = int(max(0.0, min(1.0, alpha)) * 240)
            if alpha_i <= 4:
                continue

            wobble = math.sin(pt.age * 3.8 + pt.wobble_phase) * 4.5
            px = hx + pt.x + wobble
            py = hy + pt.y

            if pt.kind == "zzz":
                painter.save()
                sc = pt.size * (0.75 + u * 0.45)
                painter.translate(px, py)
                painter.scale(sc, sc)
                painter.setFont(self._font_zzz)
                painter.setPen(_c("#292344", int(alpha_i * 0.72)))
                painter.drawText(QPointF(1.2, 1.2), "z")
                col = _c("#C8BAFF", alpha_i) if is_hakimi else _c("#F7E4AE", alpha_i)
                painter.setPen(col)
                painter.drawText(QPointF(0.0, 0.0), "z")
                painter.restore()

            elif pt.kind == "heart":
                colors = (
                    [_c("#FF7EB6", alpha_i), _c("#C79BFF", alpha_i), _c("#FFD466", alpha_i)]
                    if is_hakimi
                    else [_c("#FF769D", alpha_i), _c("#FFA6C1", alpha_i), _c("#FFD685", alpha_i)]
                )
                col = colors[pt.color_variant % len(colors)]
                s = 6.2 * pt.size * (0.85 + 0.25 * math.sin(u * math.pi))
                self._draw_heart(painter, px, py, s, col, alpha_i)

            elif pt.kind == "sparkle":
                s = 6.4 * pt.size * math.sin(u * math.pi)
                if s > 0.8:
                    self._draw_four_point_star(
                        painter,
                        px,
                        py,
                        outer_r=s,
                        inner_r=s * 0.34,
                        outline_col=_c("#4A3E70", int(alpha_i * 0.72)),
                        holographic=is_hakimi,
                    )

            elif pt.kind == "note":
                painter.save()
                painter.setFont(self._font_note)
                painter.setPen(_c("#292344", int(alpha_i * 0.6)))
                painter.drawText(QPointF(px + 1.0, py + 1.0), "♪")
                col = _c("#D8A6FF", alpha_i) if is_hakimi else _c("#FFD685", alpha_i)
                painter.setPen(col)
                painter.drawText(QPointF(px, py), "♪")
                painter.restore()

            elif pt.kind == "anger":
                s = 7.2 * pt.size * (0.85 + 0.25 * math.sin(u * math.pi))
                self._draw_anger_mark(painter, px, py, s, alpha_i)

            elif pt.kind == "fish":
                s = 8.0 * pt.size * (0.85 + 0.22 * math.sin(u * math.pi))
                self._draw_fish_snack(painter, px, py, s, alpha_i, is_hakimi)

    def _draw_fish_snack(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        size: float,
        alpha_i: int,
        is_hakimi: bool,
    ) -> None:
        """Draw a cute floating dried fish / Token snack icon."""
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(-12.0)

        body = QPainterPath()
        body.moveTo(-size * 0.9, 0.0)
        body.quadTo(0.0, -size * 0.72, size * 0.85, 0.0)
        body.quadTo(0.0, size * 0.72, -size * 0.9, 0.0)
        body.closeSubpath()

        tail = QPolygonF(
            [
                QPointF(-size * 0.78, 0.0),
                QPointF(-size * 1.35, -size * 0.52),
                QPointF(-size * 1.35, size * 0.52),
            ]
        )

        if is_hakimi:
            grad = QLinearGradient(-size, -size * 0.5, size, size * 0.5)
            grad.setColorAt(0.0, _c("#A5E8FF", alpha_i))
            grad.setColorAt(0.55, _c("#C8B4FF", alpha_i))
            grad.setColorAt(1.0, _c("#FFD878", alpha_i))
            painter.setBrush(QBrush(grad))
        else:
            grad = QLinearGradient(-size, -size * 0.5, size, size * 0.5)
            grad.setColorAt(0.0, _c("#F5BE58", alpha_i))
            grad.setColorAt(1.0, _c("#FFE49C", alpha_i))
            painter.setBrush(QBrush(grad))

        outline = _c("#3F315A", int(alpha_i * 0.85))
        painter.setPen(_make_pen(outline, 1.4))
        painter.drawPolygon(tail)
        painter.drawPath(body)

        # Cute tiny eye dot on the fish
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(outline))
        painter.drawEllipse(QPointF(size * 0.42, -size * 0.12), 1.3, 1.3)
        painter.restore()

    def _draw_anger_mark(
        self, painter: QPainter, cx: float, cy: float, size: float, alpha_i: int
    ) -> None:
        """Draw a cute hand-drawn anime cross-vein anger mark (💢)."""
        painter.save()
        painter.translate(cx, cy)
        g = size * 0.28
        r = size * 0.85
        # Soft dark outline + bright coral-red fill curves
        for pen_col, pen_w in ((_c("#4A192A", int(alpha_i * 0.85)), 3.6), (_c("#FF526B", alpha_i), 2.0)):
            painter.setPen(_make_pen(pen_col, pen_w))
            painter.setBrush(Qt.NoBrush)
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = QPainterPath()
                p.moveTo(sx * r, sy * g)
                p.quadTo(sx * g, sy * g, sx * g, sy * r)
                painter.drawPath(p)
        painter.restore()

    def _draw_four_point_star(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        outer_r: float,
        inner_r: float,
        outline_col: QColor,
        holographic: bool = True,
    ) -> None:
        painter.save()
        painter.translate(cx, cy)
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

        if holographic:
            sgrad = QLinearGradient(-outer_r, -outer_r, outer_r, outer_r)
            sgrad.setColorAt(0.0, _c("#9CEBFF"))
            sgrad.setColorAt(0.45, _c("#C8B4FF"))
            sgrad.setColorAt(0.8, _c("#F8B4F2"))
            sgrad.setColorAt(1.0, _c("#FFF1B8"))
            painter.setBrush(QBrush(sgrad))
        else:
            painter.setBrush(QBrush(_c("#FFE68E")))

        painter.setPen(_make_pen(outline_col, 1.4))
        painter.drawPath(star)
        painter.restore()

    def _draw_heart(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        size: float,
        color: QColor,
        alpha_i: int,
    ) -> None:
        painter.save()
        painter.translate(cx, cy)
        path = QPainterPath()
        path.moveTo(0.0, size * 0.35)
        path.cubicTo(-size * 0.05, -size * 0.45, -size, -size * 0.35, -size, size * 0.18)
        path.cubicTo(-size, size * 0.72, -size * 0.25, size * 1.05, 0.0, size * 1.32)
        path.cubicTo(size * 0.25, size * 1.05, size, size * 0.72, size, size * 0.18)
        path.cubicTo(size, -size * 0.35, size * 0.05, -size * 0.45, 0.0, size * 0.35)
        painter.setBrush(QBrush(color))
        painter.setPen(_make_pen(_c("#4A2B4C", int(alpha_i * 0.75)), 1.3))
        painter.drawPath(path)
        painter.restore()

    # ------------------------------------------------------------------
    # Unobtrusive Hover Focus Pill
    # ------------------------------------------------------------------
    def _draw_focus_pill(
        self, painter: QPainter, text: str, is_hakimi: bool
    ) -> None:
        painter.save()
        painter.setFont(self._font_pill)
        fm = QFontMetricsF(self._font_pill)
        tw = fm.horizontalAdvance(text)
        th = fm.height()

        pw = tw + 18.0
        ph = th + 8.0
        px = CAT_CENTER_X - pw * 0.5
        py = 36.0 if is_hakimi else 52.0

        rect = QRectF(px, py, pw, ph)
        bg = _c("#2F2E5C", 225) if is_hakimi else _c("#24222D", 225)
        border = _c("#C8B8FF", 215) if is_hakimi else _c("#F2C464", 215)

        painter.setBrush(QBrush(bg))
        painter.setPen(_make_pen(border, 1.5))
        painter.drawRoundedRect(rect, ph * 0.5, ph * 0.5)

        painter.setPen(_c("#FFFDF9"))
        painter.drawText(rect, Qt.AlignCenter, text)
        painter.restore()

    # ------------------------------------------------------------------
    # Hand-Drawn Speech & Whisper Bubble
    # ------------------------------------------------------------------
    def _draw_bubble(
        self,
        painter: QPainter,
        text: str,
        alpha: float,
        is_hakimi: bool,
        whisper: bool = False,
    ) -> None:
        painter.save()
        painter.setOpacity(alpha)

        if whisper:
            painter.setFont(self._font_whisper)
            fm = QFontMetricsF(self._font_whisper)
            max_w = BASE_WIDTH - 48.0
            text_rect = fm.boundingRect(
                QRectF(0.0, 0.0, max_w - 16.0, 42.0),
                Qt.TextWordWrap | Qt.AlignCenter,
                text,
            )
            bw = min(max_w, max(46.0, text_rect.width() + 18.0))
            bh = max(21.0, text_rect.height() + 9.0)

            bx = max(12.0, min(BASE_WIDTH - bw - 12.0, CAT_CENTER_X - bw * 0.5))
            anchor_y = 50.0 if is_hakimi else 64.0
            by = max(4.0, anchor_y - bh)
            rect = QRectF(bx, by, bw, bh)

            bg = _c("#FFFDFC", 236)
            border = _c("#7D74B5", 210) if is_hakimi else _c("#4B445C", 210)
            painter.setBrush(QBrush(bg))
            painter.setPen(_make_pen(border, 1.35))
            painter.drawRoundedRect(rect, 10.5, 10.5)

            # Delicate thought-bubble dots instead of a heavy comic speech tail
            dot_x = max(bx + 12.0, min(bx + bw - 12.0, CAT_CENTER_X))
            painter.drawEllipse(QPointF(dot_x - 1.5, by + bh + 4.0), 2.3, 2.3)
            painter.drawEllipse(QPointF(dot_x - 4.5, by + bh + 8.5), 1.4, 1.4)

            painter.setPen(_c("#3A3352") if is_hakimi else _c("#332D42"))
            painter.drawText(
                rect.adjusted(7.0, 2.5, -7.0, -2.5),
                Qt.TextWordWrap | Qt.AlignCenter,
                text,
            )
            painter.restore()
            return

        painter.setFont(self._font_bubble)
        fm = QFontMetricsF(self._font_bubble)

        max_w = BASE_WIDTH - 16.0
        text_rect = fm.boundingRect(
            QRectF(0.0, 0.0, max_w - 20.0, 64.0),
            Qt.TextWordWrap | Qt.AlignCenter,
            text,
        )
        bw = min(max_w, max(72.0, text_rect.width() + 22.0))
        bh = max(26.0, text_rect.height() + 14.0)

        bx = max(6.0, min(BASE_WIDTH - bw - 6.0, CAT_CENTER_X - bw * 0.5))
        anchor_y = 54.0 if is_hakimi else 68.0
        by = max(4.0, anchor_y - bh)

        rect = QRectF(bx, by, bw, bh)

        tail_x = max(bx + 14.0, min(bx + bw - 14.0, CAT_CENTER_X))
        tail_poly = QPolygonF(
            [
                QPointF(tail_x - 5.0, by + bh - 1.5),
                QPointF(tail_x + 5.0, by + bh - 1.5),
                QPointF(tail_x - 1.0, by + bh + 6.5),
            ]
        )

        bg = _c("#FFFDFC", 244)
        border = _c("#675FA0") if is_hakimi else _c("#383244")

        painter.setBrush(QBrush(bg))
        painter.setPen(_make_pen(border, 1.8))
        painter.drawRoundedRect(rect, 11.0, 11.0)

        painter.setPen(Qt.NoPen)
        painter.drawPolygon(tail_poly)
        painter.setPen(_make_pen(border, 1.8))
        painter.drawLine(tail_poly[0], tail_poly[2])
        painter.drawLine(tail_poly[1], tail_poly[2])

        painter.setPen(_c("#332C4A"))
        painter.drawText(
            rect.adjusted(8.0, 4.0, -8.0, -4.0),
            Qt.TextWordWrap | Qt.AlignCenter,
            text,
        )
        painter.restore()
