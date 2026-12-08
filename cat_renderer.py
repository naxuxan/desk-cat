"""Hand-drawn Q-version sprite renderer with smooth live tween animations.

Loads transparent high-DPI hand-drawn PNG sprites from `assets/<skin>/` and adds:
- Smooth pose cross-fading (zero abrupt jumps between states)
- Volume-preserving breathing squash & stretch anchored on the taskbar baseline
- Playful ear-twitch impulse & motion flick marks
- Subtle gaze lean/tilt toward the mouse cursor
- Juicy petting squish, purr micro-rumble, rising hearts, Zzz, sparkles, and bubbles
"""

from __future__ import annotations

import math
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

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

# Logical widget coordinate space (scaled by user_scale)
BASE_WIDTH = 240.0
BASE_HEIGHT = 228.0
PERCH_Y = 200.0  # Baseline where cat belly / sleeves rest on taskbar or window edge
CAT_CENTER_X = 120.0
HEAD_CENTER = (120.0, 128.0)

# High-DPI sprite source geometry (400x330 @2x -> 200x165 logical)
SPRITE_LOGICAL_W = 200.0
SPRITE_LOGICAL_H = 165.0
SPRITE_PERCH_LOCAL_Y = 143.0  # 286 * 0.5

POSE_KEYS = ("doze", "curious", "purr", "focus", "stretch", "break")


def _c(hex_str: str, alpha: int = 255) -> QColor:
    col = QColor(hex_str)
    col.setAlpha(alpha)
    return col


def _make_pen(color: QColor, width: float = 2.0) -> QPen:
    return QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


class CatRenderer:
    """Renders high-DPI hand-drawn cat sprites with smooth procedural tweening."""

    def __init__(self) -> None:
        self._font_bubble = QFont("Microsoft YaHei UI", 9)
        self._font_bubble.setWeight(QFont.Medium)
        self._font_pill = QFont("Microsoft YaHei UI", 8)
        self._font_pill.setWeight(QFont.DemiBold)
        self._font_zzz = QFont("Comic Sans MS", 11, QFont.Bold)
        self._font_note = QFont("Segoe UI Symbol", 11, QFont.Bold)

        self._sprites: Dict[str, Dict[str, QPixmap]] = {}
        self._load_all_sprites()

        # Cross-fade state per renderer instance
        self._current_key: str = "doze"
        self._prev_key: str = "doze"
        self._fade_progress: float = 1.0
        self._last_pose_time: float = 0.0

    def _load_all_sprites(self) -> None:
        for skin in ("hakimi", "black_cat"):
            skin_dir = ASSETS_DIR / skin
            loaded: Dict[str, QPixmap] = {}
            for key in POSE_KEYS:
                path = skin_dir / f"{key}.png"
                if path.exists():
                    pm = QPixmap(str(path))
                    if not pm.isNull():
                        loaded[key] = pm
            self._sprites[skin] = loaded

    def get_tray_pixmap(self, skin: str) -> Optional[QPixmap]:
        """Return a crisp avatar pixmap for the Windows system tray icon."""
        skin_map = self._sprites.get(skin) or {}
        return skin_map.get("curious") or skin_map.get("doze")

    @staticmethod
    def _state_to_pose_key(state: CatState, is_dragging: bool = False) -> str:
        if is_dragging:
            return "curious"
        if state == CatState.DOZE:
            return "doze"
        if state == CatState.EAR_TWITCH:
            return "doze"
        if state == CatState.CURIOUS:
            return "curious"
        if state == CatState.PURR:
            return "purr"
        if state == CatState.FOCUS:
            return "focus"
        if state == CatState.STRETCH:
            return "stretch"
        if state == CatState.BREAK_REMIND:
            return "break"
        return "doze"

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
        skin_map = self._sprites.get(skin) or {}

        # Update cross-fade between poses
        dt = max(0.0, min(0.1, pose.time - self._last_pose_time))
        self._last_pose_time = pose.time
        target_key = self._state_to_pose_key(state, is_dragging)
        if target_key != self._current_key:
            self._prev_key = self._current_key
            self._current_key = target_key
            self._fade_progress = 0.0
        elif self._fade_progress < 1.0:
            self._fade_progress = min(1.0, self._fade_progress + dt * 7.5)

        # 1. Soft grounding shadow along the perch baseline
        self._draw_shadow(painter, pose, is_hakimi)

        # 2. Compute live tween transform anchored at bottom-center (CAT_CENTER_X, PERCH_Y)
        breath_amp = 0.018 if state in (CatState.DOZE, CatState.FOCUS) else 0.024
        sx = 1.0 - pose.breath * (breath_amp * 0.45) + pose.squash * 0.14
        sy = 1.0 + pose.breath * breath_amp - pose.squash * 0.12

        rot_deg = 0.0
        dx = 0.0
        dy = 0.0

        if is_dragging:
            rot_deg = math.sin(pose.time * 7.5) * 4.5
        elif state == CatState.CURIOUS:
            rot_deg = pose.look_x * 3.6
            dx = pose.look_x * 2.4
            dy = pose.look_y * 1.2
        elif state == CatState.FOCUS:
            rot_deg = pose.look_x * 1.8
            dx = pose.look_x * 1.2
        elif state == CatState.PURR:
            rot_deg = math.sin(pose.time * 3.6) * 2.4
            dx = math.sin(pose.time * 42.0) * 0.8 * pose.purr_vib
            dy = math.cos(pose.time * 37.0) * 0.5 * pose.purr_vib
        elif state == CatState.EAR_TWITCH:
            twitch_imp = (pose.left_ear_twitch + pose.right_ear_twitch) / 18.0
            rot_deg = twitch_imp * 3.2
            sy += abs(twitch_imp) * 0.028
        elif state == CatState.STRETCH:
            sx += pose.stretch * 0.045
            sy += pose.stretch * 0.032
        elif state == CatState.BREAK_REMIND:
            rot_deg = math.sin(pose.time * 5.2) * 3.6
            dy = -abs(math.sin(pose.time * 5.2)) * 2.4

        # Draw sprite(s) anchored cleanly on PERCH_Y
        painter.save()
        painter.translate(CAT_CENTER_X + dx, PERCH_Y + dy)
        painter.rotate(rot_deg)
        painter.scale(sx, sy)

        dst_rect = QRectF(
            -SPRITE_LOGICAL_W * 0.5,
            -SPRITE_PERCH_LOCAL_Y,
            SPRITE_LOGICAL_W,
            SPRITE_LOGICAL_H,
        )

        cur_pm = skin_map.get(self._current_key)
        prev_pm = skin_map.get(self._prev_key)

        if self._fade_progress < 0.99 and prev_pm is not None and cur_pm is not None:
            # Smooth ease-out cross-fade
            u = self._fade_progress
            eased = u * u * (3.0 - 2.0 * u)
            painter.setOpacity(1.0 - eased)
            painter.drawPixmap(dst_rect, prev_pm, QRectF(prev_pm.rect()))
            painter.setOpacity(eased)
            painter.drawPixmap(dst_rect, cur_pm, QRectF(cur_pm.rect()))
            painter.setOpacity(1.0)
        elif cur_pm is not None:
            painter.drawPixmap(dst_rect, cur_pm, QRectF(cur_pm.rect()))

        # Playful little anime twitch-lines near ear during EAR_TWITCH!
        if state == CatState.EAR_TWITCH:
            self._draw_ear_twitch_marks(painter, pose, is_hakimi)

        painter.restore()

        # 3. Floating particles (Zzz, hearts, 4-point sparkles, notes)
        self._draw_particles(painter, particles, is_hakimi)

        # 4. Focus countdown pill (shown cleanly on hover)
        if focus_pill_text and pose.bubble_alpha < 0.25:
            self._draw_focus_pill(painter, focus_pill_text, is_hakimi)

        # 5. Hand-drawn speech bubble
        if pose.bubble_alpha > 0.02 and pose.bubble_text:
            self._draw_bubble(painter, pose.bubble_text, pose.bubble_alpha, is_hakimi)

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
        alpha = int(min(1.0, mag * 1.4) * 210)
        if alpha < 15:
            return
        ex = side * (46.0 if is_hakimi else 40.0)
        ey = -112.0 if is_hakimi else -92.0
        col = _c("#B2A4FF", alpha) if is_hakimi else _c("#F5CB69", alpha)
        painter.setPen(_make_pen(col, 2.2))
        painter.drawLine(QPointF(ex, ey), QPointF(ex + side * 8.0, ey - 7.0))
        painter.drawLine(QPointF(ex + side * 4.0, ey + 6.0), QPointF(ex + side * 12.0, ey + 2.0))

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
    # Hand-Drawn Speech Bubble
    # ------------------------------------------------------------------
    def _draw_bubble(
        self, painter: QPainter, text: str, alpha: float, is_hakimi: bool
    ) -> None:
        painter.save()
        painter.setOpacity(alpha)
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
