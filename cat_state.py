"""State machine, animation interpolation, particle system, and focus timer."""

from __future__ import annotations

import math
import random
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from typing import Deque, List, Optional, Tuple


class CatState(Enum):
    AWAKE = auto()  # Default active companion (Hakimi: chin-prop idle, Black Cat: awake)
    DOZE = auto()  # Sleeping peacefully ONLY when no audio playing & no I/O input
    EAR_TWITCH = auto()
    STRETCH = auto()
    CURIOUS = auto()
    PURR = auto()
    HISS = auto()
    FOCUS = auto()
    BREAK_REMIND = auto()


@dataclass
class Particle:
    kind: str  # "zzz", "heart", "sparkle", "note"
    x: float
    y: float
    vx: float
    vy: float
    age: float = 0.0
    lifetime: float = 2.0
    size: float = 1.0
    color_variant: int = 0
    wobble_phase: float = 0.0


@dataclass
class AnimPose:
    """Smoothly interpolated animation parameters consumed by CatRenderer."""

    # Global time & breathing
    time: float = 0.0
    breath: float = 0.0  # -1..1 gentle breathing wave

    # Body & stretch
    stretch: float = 0.0  # 0..1 arching / elongating
    squash: float = 0.0  # >0 when petted (happy squish)
    purr_vib: float = 0.0  # 0..1 gentle vibration intensity

    # Head & gaze
    head_tilt: float = 0.0  # degrees (-10..10)
    head_nod: float = 0.0  # vertical offset px
    look_x: float = 0.0  # -1..1 eye gaze X
    look_y: float = 0.0  # -1..1 eye gaze Y

    # Eyes: 0=closed doze, 1=open normal/curious, -1=blissful squint (^ ^)
    eye_open: float = 0.0
    happy_squint: float = 0.0  # 0..1 curved ^ ^ eyes
    blink: float = 0.0  # 0..1 quick blink when eyes open

    # Ears
    left_ear_twitch: float = 0.0  # degrees
    right_ear_twitch: float = 0.0  # degrees
    ear_relax: float = 0.0  # 0..1 airplane-ear droop when purring

    # Tail & Hair spring physics
    tail_phase: float = 0.0
    tail_amp: float = 0.35
    tail_lift: float = 0.0  # 0..1 tail raises during stretch / break
    tail_angle: float = 0.0  # degrees (-14..14) for articulated tail wag
    hair_sway: float = 0.0  # -1.2..1.2 spring-damper horizontal sway inertia
    ahoge_angle: float = 0.0  # degrees (-16..16) bouncy spring ahoge

    # Blush & mouth
    blush: float = 0.25  # 0..1
    mouth_smile: float = 0.3  # 0..1

    # Accessories
    glasses_alpha: float = 0.0  # 0..1 fade-in for focus glasses
    glasses_y_offset: float = -10.0  # slides onto nose smoothly

    # Secondary interactive overlays (typing rhythm, music beat groove, hiss tremble, toy chase)
    typing_bounce: float = 0.0  # 0..1 rhythmic bounce while user types
    music_groove: float = 0.0  # 0..1 smooth music-playing intensity
    music_phase: float = 0.0  # continuous groove sway phase
    music_beat_kick: float = 0.0  # 0..1 decaying pulse on audio beat hits
    hiss_tremble: float = 0.0  # 0..1 bristling tremble while puffed up & hissing
    toy_pounce: float = 0.0  # 0..1 playful hop bounce when teasing with toy dot

    # Hover / speech bubble
    bubble_text: str = ""
    bubble_alpha: float = 0.0
    bubble_whisper: bool = False  # Compact soft thought-bubble style for short murmurs


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * min(1.0, max(0.0, t))


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


class CatBrain:
    """Drives cat states, random micro-behaviors, petting combos, and focus mode."""

    def __init__(self, skin: str = "hakimi") -> None:
        self.skin: str = skin
        self.state: CatState = CatState.AWAKE
        self.pose: AnimPose = AnimPose()
        self.particles: List[Particle] = []

        self._t: float = 0.0
        self._state_timer: float = 0.0

        # Activity-aware sleep tracking (sleep ONLY when no audio AND no I/O for >= sleep_idle_sec)
        self.sleep_idle_sec: float = 45.0
        self._io_idle_sec: float = 0.0
        self._audio_active_any: bool = False

        # Idle micro-action schedulers
        self._next_twitch_in: float = random.uniform(4.0, 9.0)
        self._next_stretch_in: float = random.uniform(35.0, 65.0)
        self._next_zzz_in: float = random.uniform(1.8, 3.2)
        self._next_blink_in: float = random.uniform(2.2, 5.0)
        self._blink_progress: float = 0.0
        self._twitch_side: int = 1  # -1 left, 1 right
        self._ambient_ear_timer: float = random.uniform(3.5, 7.5)
        self._ambient_ear_active: float = 0.0
        self._ambient_ear_side: int = 1

        # Mouse proximity tracking
        self._mouse_near: bool = False
        self._mouse_dx: float = 0.0
        self._mouse_dy: float = 0.0
        self._mouse_leave_timer: float = 0.0

        # Petting & rapid-poke hiss tracking
        self._pet_times: List[float] = []
        self._rapid_poke_times: List[float] = []
        self._last_poke_time: float = 0.0
        self._hiss_timer: float = 0.0
        self._hiss_entered_at: float = 0.0
        self._purr_duration: float = 0.0
        self._purr_heart_timer: float = 0.0
        self._pet_squish_impulse: float = 0.0

        # Typing rhythm companion tracking (anonymous frequency only)
        self._typing_times: List[float] = []
        self._typing_bounce_imp: float = 0.0
        self._typing_streak_sec: float = 0.0
        self._typing_praise_cd: float = 0.0

        # Music beat groove tracking
        self._music_level: float = 0.0
        self._music_playing: bool = False
        self._music_beat_imp: float = 0.0
        self._music_note_cd: float = 0.0

        # Toy laser / glowing star chase mode
        self.toy_mode: bool = False
        self._toy_pounce_imp: float = 0.0

        # Companion affinity level (1..5, updated from persistent stats)
        self.affinity_level: int = 1
        self.focus_last_completed_minutes: float = 0.0

        # Focus companion timer
        self.focus_active: bool = False
        self.focus_total_sec: float = 25 * 60
        self.focus_remaining_sec: float = 0.0
        self._break_timer: float = 0.0
        self._focus_finished_flag: bool = False

        # Transient bubble message & ambient micro-murmur scheduler
        self._bubble_timer: float = 0.0
        self._bubble_max_time: float = 0.0
        self.ambient_murmur_enabled: bool = True
        self._next_murmur_in: float = random.uniform(28.0, 52.0)
        self._recent_murmurs: Deque[str] = deque(maxlen=8)

        # Dragging & spring-damper secondary motion physics
        self.is_dragging: bool = False
        self._hair_vel: float = 0.0
        self._ahoge_vel: float = 0.0
        self._prev_look_x: float = 0.0

    # ------------------------------------------------------------------
    # Public Controls
    # ------------------------------------------------------------------
    def set_skin(self, skin: str) -> None:
        self.skin = skin
        if skin == "hakimi":
            self.show_bubble("炫彩哈基米报道喵✦", 2.8)
        else:
            self.show_bubble("小黑猫来陪你打盹啦～", 2.8)
        self._spawn_sparkles(5)

    def start_focus(self, minutes: float = 25.0) -> None:
        self.toy_mode = False
        self.focus_active = True
        self.focus_total_sec = max(10.0, minutes * 60.0)
        self.focus_remaining_sec = self.focus_total_sec
        self._focus_finished_flag = False
        self.state = CatState.FOCUS
        self._state_timer = 0.0
        mins_str = f"{int(minutes)} 分钟" if minutes >= 1 else f"{int(minutes * 60)} 秒"
        if self.skin == "hakimi":
            self.show_bubble(f"戴上眼镜！{mins_str}极其专注陪写喵～", 3.5)
        else:
            self.show_bubble(f"戴好眼镜啦，陪你专注 {mins_str}～", 3.5)
        self._spawn_sparkles(4)

    def stop_focus(self, silent: bool = False) -> None:
        was_active = self.focus_active or self.state == CatState.BREAK_REMIND
        self.focus_active = False
        self.focus_remaining_sec = 0.0
        self._break_timer = 0.0
        if self.state in (CatState.FOCUS, CatState.BREAK_REMIND):
            self.state = CatState.DOZE if self._should_sleep() else CatState.AWAKE
            self._state_timer = 0.0
        if was_active and not silent:
            self.show_bubble("好呀，先收起小眼镜继续陪你～", 2.6)

    def consume_focus_finished_event(self) -> bool:
        """Returns True once when a focus timer finishes (used to trigger chime)."""
        if self._focus_finished_flag:
            self._focus_finished_flag = False
            return True
        return False

    def format_focus_remaining(self) -> str:
        rem = max(0, int(math.ceil(self.focus_remaining_sec)))
        m, s = divmod(rem, 60)
        return f"{m:02d}:{s:02d}"

    def show_bubble(self, text: str, duration: float = 3.5, whisper: bool = False) -> None:
        self.pose.bubble_text = text
        self.pose.bubble_whisper = whisper
        self._bubble_timer = duration
        self._bubble_max_time = duration

    def trigger_random_murmur(self) -> None:
        """Manually preview one short context-aware ambient murmur right away."""
        self._fire_ambient_murmur(force=True)

    def _pick_ambient_murmur(self, category: Optional[str] = None) -> Tuple[str, str]:
        """Select a short (2..7 char) context-aware murmur line without immediate repeats."""
        is_h = self.skin == "hakimi"
        hour = datetime.now().hour

        if category is None:
            if self.state == CatState.FOCUS:
                category = "focus"
            elif self.state == CatState.DOZE:
                category = "doze"
            elif self.state == CatState.STRETCH:
                category = "stretch"
            elif self._music_playing:
                category = "music"
            elif (
                not self._mouse_near
                and 14.0 <= self._io_idle_sec < max(20.0, self.sleep_idle_sec - 2.0)
            ):
                category = "staring"
            else:
                category = "idle"

        if category == "staring":
            pool = (
                [
                    "还在想呀？",
                    "卡住啦？",
                    "想通了吗？",
                    "盯——喵",
                    "嗯哼…？",
                    "陪你想喵",
                    "在看啥呢",
                    "放空中…",
                ]
                if is_h
                else [
                    "还在想呀？",
                    "嗯…？",
                    "盯——",
                    "在看啥呀",
                    "发呆中…",
                    "卡住啦？",
                ]
            )
        elif category == "music":
            pool = (
                ["好听喵～", "摇起来w", "嗯哼～♪", "踩到拍啦", "旋律好棒"]
                if is_h
                else ["好听～♪", "晃晃脑袋", "惬意～", "哼歌中♪"]
            )
        elif category == "doze":
            pool = (
                ["唔…鱼干…", "呼…喵…", "软软的…", "别抢token", "zzZ…"]
                if is_h
                else ["唔…小鱼…", "呼噜…", "暖烘烘…", "zzZ…"]
            )
        elif category == "stretch":
            pool = (
                ["唔——舒坦", "拉长长喵", "哈欠——"]
                if is_h
                else ["唔——", "伸个懒腰", "哈欠～"]
            )
        elif category == "focus":
            pool = (
                ["在陪你呢", "稳稳的喵", "慢慢来w"]
                if is_h
                else ["乖乖陪你", "嗯，加油", "静静看着"]
            )
        else:
            pool = (
                [
                    "咕噜…喝口水",
                    "呼——舒服",
                    "发呆中喵",
                    "甩甩尾巴",
                    "蹭蹭桌角",
                    "眨眨眼w",
                    "偷偷看你",
                    "暖呼呼的",
                    "有点嘴馋",
                    "想吃鱼干",
                    "伸下爪爪",
                    "今天也乖",
                ]
                if is_h
                else [
                    "呼——",
                    "咕噜一口水",
                    "舔舔爪子",
                    "发呆中…",
                    "伸下脚趾",
                    "暖暖的～",
                    "甩甩尾巴",
                    "悄悄看你",
                    "蹭蹭桌角",
                    "安静陪你",
                ]
            )
            if 6 <= hour <= 10:
                pool.extend(["早安风～", "清醒了吗"] if is_h else ["早安～", "刚睡醒"])
            elif 13 <= hour <= 17:
                pool.extend(["下午茶？", "晒太阳喵", "犯困了w"] if is_h else ["晒太阳～", "有点困…"])
            elif hour >= 22 or hour <= 5:
                pool.extend(["夜好静喵", "还没睡呀", "眯一会吧"] if is_h else ["夜深啦…", "揉揉眼"])

        fresh = [line for line in pool if line not in self._recent_murmurs]
        chosen = random.choice(fresh or pool)
        self._recent_murmurs.append(chosen)
        return chosen, category

    def _fire_ambient_murmur(
        self, category: Optional[str] = None, force: bool = False
    ) -> None:
        if not force:
            if not self.ambient_murmur_enabled:
                return
            if self._bubble_timer > 0.0 or self.is_dragging or self.toy_mode:
                return
            if self.state in (CatState.HISS, CatState.BREAK_REMIND, CatState.PURR):
                return

        line, used_cat = self._pick_ambient_murmur(category=category)
        dur = 2.4 if used_cat in ("focus", "doze", "stretch") else random.uniform(2.6, 3.1)
        self.show_bubble(line, duration=dur, whisper=True)

        # Subtle paired micro-motion so the murmur feels alive without distracting
        if "♪" in line:
            self._spawn_note(random.uniform(-16.0, 16.0), -18.0)
        elif any(k in line for k in ("呼——", "喝口水", "一口水", "舒坦")):
            self._pet_squish_impulse = max(self._pet_squish_impulse, 0.28)
            self._ahoge_vel += random.choice([-1.0, 1.0]) * 26.0
        elif any(k in line for k in ("眨眨眼", "揉揉眼", "发呆", "犯困")):
            if self._blink_progress <= 0.0:
                self._blink_progress = 0.01
        else:
            self._ambient_ear_side = random.choice([-1, 1])
            self._ambient_ear_active = max(self._ambient_ear_active, 0.72)
            self._ahoge_vel += random.choice([-1.0, 1.0]) * 28.0

        # Schedule next natural interval
        if self.state == CatState.FOCUS:
            self._next_murmur_in = random.uniform(240.0, 420.0)
        elif self.state == CatState.DOZE:
            self._next_murmur_in = random.uniform(150.0, 260.0)
        else:
            self._next_murmur_in = random.uniform(75.0, 155.0)

    def on_feed_fish(self, has_fish: bool, remaining_fish: int) -> None:
        """React adorably when the user feeds a Token dried fish snack."""
        if not has_fish:
            msg = (
                "小鱼干罐头空啦～陪我专注一会儿就能赚新 Token 小鱼干喵w"
                if self.skin == "hakimi"
                else "小鱼干吃光光啦～开一次专注陪写就能补货哦！"
            )
            self.show_bubble(msg, 3.4)
            return

        # Calms hiss immediately if bribed with a snack!
        self._rapid_poke_times.clear()
        if not self.focus_active:
            self.state = CatState.PURR
            self._purr_duration = 3.6
            self._state_timer = 0.0

        self._pet_squish_impulse = 1.0
        self._ahoge_vel += random.choice([-1.0, 1.0]) * 110.0
        self._spawn_fish(random.uniform(-16.0, 16.0), -18.0)
        self._spawn_fish(random.uniform(-22.0, 22.0), -10.0)
        self._spawn_heart(random.uniform(-14.0, 14.0), -20.0)
        self._spawn_sparkles(4)

        if self.skin == "hakimi":
            lines = [
                f"啊呜啊呜！这口 Token 小鱼干极其极其香喵w（剩 {remaining_fish} 条）",
                f"吃饱啦！算力直接拉满，极其爱你喵✦（剩 {remaining_fish} 条）",
            ]
            if self.affinity_level >= 3:
                lines.append(f"最喜欢主人亲手喂的顶级 Token 小鱼干了，贴贴喵～（剩 {remaining_fish} 条）")
        else:
            lines = [
                f"嚼嚼嚼～好香的小鱼干，呼噜呼噜～（剩 {remaining_fish} 条）",
                f"贴贴～小黑猫最喜欢吃小鱼干啦！（剩 {remaining_fish} 条）",
            ]
            if self.affinity_level >= 3:
                lines.append(f"被你喂得圆滚滚的，今天也只粘着你一个喵～（剩 {remaining_fish} 条）")
        self.show_bubble(random.choice(lines), 3.6)

    def on_hourly_chime(self, hour: int) -> None:
        """Gentle time-of-day greeting at the top of the hour."""
        if self.state == CatState.HISS:
            return

        is_h = self.skin == "hakimi"
        if 6 <= hour <= 8:
            msg = f"早上 {hour} 点啦！早安喵，今天也要极其极其元气✦" if is_h else f"早安～已经 {hour} 点啦，伸个懒腰开启元气一天～"
        elif 9 <= hour <= 11:
            msg = f"上午 {hour} 点整啦！喝口温水润润嗓子喵～" if is_h else f"上午 {hour} 点啦，保持好节奏，别忘了喝口水哦～"
        elif hour == 12:
            msg = "12 点干饭时间到啦！快去给自己投喂香喷喷午饭喵～" if is_h else "12 点啦～先放下手头的事去好好吃顿午饭吧！"
        elif 13 <= hour <= 14:
            msg = f"下午 {hour} 点啦，犯困的话眯 5 分钟也极其不错喵～" if is_h else f"下午 {hour} 点啦，小黑猫陪你午后打个小盹～"
        elif 15 <= hour <= 17:
            msg = f"下午 {hour} 点整啦！起来活动下肩膀喝口水喵～" if is_h else f"下午 {hour} 点啦，起来伸个懒腰眺望一下远处吧～"
        elif 18 <= hour <= 19:
            msg = f"傍晚 {hour} 点啦！辛苦一天咯，记得按时吃晚饭喵～" if is_h else f"傍晚 {hour} 点啦，记得按时吃饭好好犒劳自己哦～"
        elif 20 <= hour <= 21:
            msg = f"晚上 {hour} 点整啦，放松一下享受晚间时光吧喵～" if is_h else f"晚上 {hour} 点啦，舒舒服服放松一下吧～"
        elif hour == 22:
            msg = "已经 22 点啦！慢慢准备收工洗漱吧喵～" if is_h else "晚上 10 点咯，慢慢收尾准备早点休息吧～"
        else:
            msg = f"已经 {hour} 点咯！熬夜会掉毛的，本极其猫催你快去睡喵！" if is_h else f"都 {hour} 点啦…再不睡小黑猫要困成煤球咯，快休息吧～"

        self.show_bubble(msg, 5.2)
        self._spawn_sparkles(3)
        self._ahoge_vel += random.choice([-1.0, 1.0]) * 65.0
        if self.state == CatState.DOZE:
            self._twitch_side = random.choice([-1, 1])
            self.state = CatState.EAR_TWITCH
            self._state_timer = 0.0

    def on_water_reminder(self) -> None:
        """Gentle 45-minute hydration & eye-rest nudge."""
        if self.state == CatState.HISS:
            return
        msg = (
            "45 分钟过去啦！记得喝口水、眨眨眼放松一下喵💧"
            if self.skin == "hakimi"
            else "已经坐了 45 分钟啦，喝口水活动下脖子吧💧"
        )
        self.show_bubble(msg, 4.8)
        self._spawn_sparkles(3)
        self._ahoge_vel += random.choice([-1.0, 1.0]) * 55.0

    def set_toy_mode(self, enabled: bool) -> None:
        """Toggle laser-dot / glowing-star toy chase mode."""
        self.toy_mode = bool(enabled)
        if self.toy_mode:
            if not self.focus_active:
                self.state = CatState.CURIOUS
                self._state_timer = 0.0
            self._ahoge_vel += random.choice([-1.0, 1.0]) * 110.0
            self._spawn_sparkles(4)
            msg = (
                "哇！会发光的四芒星光点✦！本极其猫要抓到它喵！！"
                if self.skin == "hakimi"
                else "红点点！猎猫模式启动，别想跑掉喵🔴"
            )
            self.show_bubble(msg, 3.0)
        else:
            if self.state == CatState.CURIOUS and not self._mouse_near:
                self.state = CatState.DOZE if self._should_sleep() else CatState.AWAKE
                self._state_timer = 0.0
            self.show_bubble("呼～收起逗猫光点啦，歇一会儿喵～", 2.4)

    def on_toy_click(self) -> None:
        """Playful pounce-hop reaction when user clicks while teasing in Toy Mode."""
        if not self.toy_mode or self.focus_active:
            return
        self._toy_pounce_imp = 1.0
        side = -1.0 if self._mouse_dx >= 0 else 1.0
        self._ahoge_vel += side * random.uniform(95.0, 140.0)
        self._hair_vel += side * random.uniform(2.5, 4.0)
        self._spawn_sparkles(3)

    def on_low_battery(self, percent: int, critical: bool = False) -> None:
        """Urgent cute reaction when laptop battery is low and unplugged."""
        if self.state == CatState.HISS:
            return
        self._ahoge_vel += random.choice([-1.0, 1.0]) * 140.0
        self.pose.left_ear_twitch = -12.0
        self.pose.right_ear_twitch = 12.0
        if not self.focus_active and self.state == CatState.DOZE:
            self.state = CatState.AWAKE
            self._state_timer = 0.0
        if self.skin == "hakimi":
            msg = (
                f"⚡ 极其极其紧急！电量只剩 {percent}% 啦！再不插电本猫要晕倒了喵！！"
                if critical
                else f"⚡ 电量只剩 {percent}% 啦！快插充电器，不然本极其猫也要没 Token 掉线啦喵！"
            )
        else:
            msg = (
                f"⚡ 电量只剩 {percent}% 啦！快插电救救小黑猫！！"
                if critical
                else f"⚡ 电量只剩 {percent}% 咯！快给电脑插电续命，不然小黑猫要关机啦！"
            )
        self.show_bubble(msg, 6.0)

    def on_battery_plugged_in(self) -> None:
        """Relieved happy reaction when charger is plugged in after low-battery alert."""
        self._spawn_sparkles(5)
        self._spawn_heart(0.0, -18.0)
        if not self.focus_active:
            self.state = CatState.PURR
            self._purr_duration = 2.6
            self._state_timer = 0.0
        msg = (
            "充上电啦！Token 能量瞬间回满，极其安心喵✦"
            if self.skin == "hakimi"
            else "插上电啦～满血复活呼噜呼噜⚡"
        )
        self.show_bubble(msg, 3.4)

    def trigger_stretch(self) -> None:
        if self.focus_active:
            return
        self.state = CatState.STRETCH
        self._state_timer = 0.0

    def on_activity_status(self, io_idle_sec: float, audio_playing: bool) -> None:
        """Feed global mouse/keyboard idle time & audio playback state for smart sleep."""
        self._io_idle_sec = max(0.0, io_idle_sec)
        self._audio_active_any = bool(audio_playing)

    def _should_sleep(self) -> bool:
        """True ONLY when there is NO audio playing AND NO keyboard/mouse I/O recently."""
        return (not self._audio_active_any) and (self._io_idle_sec >= self.sleep_idle_sec)

    def _has_fresh_activity(self) -> bool:
        """True when audio starts playing or user touches keyboard/mouse."""
        return self._audio_active_any or (self._io_idle_sec < 2.0)

    def on_mouse_relative(self, dx: float, dy: float, is_near: bool) -> None:
        """Update cursor vector relative to cat's head center (normalized -1..1)."""
        self._mouse_near = is_near
        self._mouse_dx = _clamp(dx, -1.0, 1.0)
        self._mouse_dy = _clamp(dy, -1.0, 1.0)

    def on_drag_motion(self, dx_px: float, dy_px: float) -> None:
        """Feed window drag velocity into hair, ahoge, and tail spring inertia."""
        # Hair & ahoge trail in the opposite direction of movement!
        imp = _clamp(-dx_px * 0.14, -4.5, 4.5)
        self._hair_vel += imp * 2.2
        self._ahoge_vel += imp * 18.0 + _clamp(dy_px * 0.6, -12.0, 12.0)

    def on_typing_beat(self, press_count: int) -> None:
        """React playfully to anonymous typing rhythm (never receives key contents)."""
        if press_count <= 0 or self.state == CatState.HISS:
            return
        now = time.monotonic()
        for _ in range(min(press_count, 5)):
            self._typing_times.append(now)
        self._typing_times = [t for t in self._typing_times if now - t <= 3.0]

        # Subtle rhythmic head/ahoge/ear bounce on each keystroke
        self._typing_bounce_imp = min(1.0, self._typing_bounce_imp + 0.34 * min(press_count, 3))
        kick = random.choice([-1.0, 1.0])
        self._ahoge_vel += kick * random.uniform(22.0, 40.0)
        self._hair_vel += kick * random.uniform(0.45, 0.85)
        if random.random() < 0.25:
            if kick < 0:
                self.pose.left_ear_twitch = max(-10.0, self.pose.left_ear_twitch - 5.0)
            else:
                self.pose.right_ear_twitch = min(10.0, self.pose.right_ear_twitch + 5.0)

    def on_audio_sample(self, level: float, is_playing: bool, beat_hit: bool) -> None:
        """Drive gentle BGM groove & beat-locked bounce from Windows audio peak meter."""
        self._music_level = max(0.0, min(1.0, level))
        self._music_playing = is_playing
        if (
            beat_hit
            and is_playing
            and not self.is_dragging
            and self.state not in (CatState.HISS, CatState.STRETCH)
        ):
            self._music_beat_imp = min(1.0, max(self._music_beat_imp, 0.50 + level * 0.65))
            side = 1.0 if math.sin(self.pose.music_phase) >= 0 else -1.0
            self._ahoge_vel += side * (26.0 + level * 34.0)
            self._hair_vel += side * (0.7 + level * 0.9)
            if self._music_note_cd <= 0.0 and random.random() < 0.45:
                self._spawn_note(random.uniform(-24.0, 24.0), random.uniform(-26.0, -14.0))
                self._music_note_cd = random.uniform(1.3, 2.4)

    def on_pet_head(self, local_x: float, local_y: float) -> None:
        """Called when user clicks the cat's head/body."""
        now = time.monotonic()
        since_last = now - self._last_poke_time
        self._last_poke_time = now

        self._pet_times = [t for t in self._pet_times if now - t < 1.6]
        self._pet_times.append(now)
        self._rapid_poke_times = [t for t in self._rapid_poke_times if now - t < 3.2]
        self._rapid_poke_times.append(now)

        self._pet_squish_impulse = 1.0
        # Playful "duang duang" bounce on ahoge & soft hair swoosh on head pat!
        kick_dir = -1.0 if local_x >= 0 else 1.0
        self._ahoge_vel += kick_dir * random.uniform(75.0, 115.0)
        self._hair_vel += kick_dir * random.uniform(2.2, 3.6)

        # Already hissing: a calm gentle pat (>0.65s pause) soothes her right back into sweet PURR!
        if self.state == CatState.HISS:
            if since_last >= 0.65 and (now - self._hiss_entered_at) >= 0.75:
                self._rapid_poke_times.clear()
                self.state = CatState.PURR
                self._purr_duration = 3.2
                self._state_timer = 0.0
                self._spawn_heart(local_x, local_y)
                self._spawn_heart(local_x + 12.0, local_y - 6.0)
                msg = (
                    "哼…看在你这么乖巧哄本猫的份上，极其勉强原谅你喵w"
                    if self.skin == "hakimi"
                    else "哼…好吧，摸轻一点就原谅你呼噜～"
                )
                self.show_bubble(msg, 3.2)
            else:
                # Still rapidly poking while hissing -> extend grumpy timer & pop anger mark!
                self._hiss_timer = max(self._hiss_timer, 4.5)
                self._spawn_anger(random.uniform(-22.0, 22.0), random.uniform(-28.0, -14.0))
                msg = (
                    "嘶——！还敢戳！本极其猫真的要咬人啦喵！"
                    if self.skin == "hakimi"
                    else "嘶——！不许再戳啦，本喵真的生气咯！"
                )
                self.show_bubble(msg, 2.8)
            return

        # Dismiss break reminder politely on click
        if self.state == CatState.BREAK_REMIND:
            self.state = CatState.PURR
            self._purr_duration = 2.4
            self._state_timer = 0.0
            self._spawn_heart(local_x, local_y)
            self._spawn_heart(local_x + 12, local_y - 6)
            self.show_bubble("记得喝口水活动下肩膀喵～", 3.2)
            return

        # During Focus mode: gentle quiet appreciation without interrupting timer
        if self.focus_active:
            self._spawn_heart(local_x, local_y)
            if len(self._pet_times) >= 3:
                self._spawn_heart(local_x - 10, local_y - 4)
                msg = (
                    "呜喵…正在极其认真陪写呢，摸完继续加油w"
                    if self.skin == "hakimi"
                    else "呼噜…摸一下充充电，继续加油哦～"
                )
                self.show_bubble(msg, 2.8)
            return

        # Over-poking Easter Egg: 8+ rapid clicks within 3.2s -> PUFF UP & HISS!
        if len(self._rapid_poke_times) >= 8:
            self.state = CatState.HISS
            self._hiss_timer = 5.6
            self._hiss_entered_at = now
            self._state_timer = 0.0
            self._spawn_anger(22.0, -24.0)
            self._spawn_anger(-22.0, -18.0)
            self._ahoge_vel += random.choice([-1.0, 1.0]) * 180.0
            msg = (
                random.choice(
                    [
                        "嘶——！！哈气警告！再戳本极其猫要吃光你的 Token 啦！",
                        "嘶——！耳朵都要被戳歪了喵！停一下哄哄我才原谅你！",
                    ]
                )
                if self.skin == "hakimi"
                else random.choice(
                    [
                        "嘶——！！炸毛警告！不许狂戳猫猫头啦！",
                        "嘶——！亮出小虎牙咯，停一下轻摸才原谅你！",
                    ]
                )
            )
            self.show_bubble(msg, 4.2)
            return

        # Normal mode: 1st click gives a sweet twitch + mini heart; 2+ clicks = full PURR!
        self._spawn_heart(local_x, local_y)
        if len(self._pet_times) >= 2:
            self.state = CatState.PURR
            self._purr_duration = min(4.8, 2.6 + 0.55 * len(self._pet_times))
            self._state_timer = 0.0
            self._spawn_heart(local_x + random.uniform(-14, 14), local_y - 8)
            if len(self._pet_times) == 3:
                if self.skin == "hakimi":
                    pool = ["呼噜呼噜～极其极其舒服喵w"]
                    if self.affinity_level >= 2:
                        pool.append("呜喵…只有主人的手摸起来才这么极其舒服～")
                    if self.affinity_level >= 4:
                        pool.append("呼噜～今天也要和本极其猫永远贴贴喵✦")
                else:
                    pool = ["呼噜呼噜～好舒服～"]
                    if self.affinity_level >= 2:
                        pool.append("蹭蹭你的手心～最喜欢被你摸头啦～")
                    if self.affinity_level >= 4:
                        pool.append("呼噜呼噜～小黑猫已经被你完全收服啦♥")
                self.show_bubble(random.choice(pool), 2.6)
        else:
            # Immediate gentle acknowledgement even on first tap
            if self.state == CatState.DOZE:
                self._twitch_side = random.choice([-1, 1])
                self.state = CatState.EAR_TWITCH
                self._state_timer = 0.0

    # ------------------------------------------------------------------
    # Simulation Step
    # ------------------------------------------------------------------
    def update(self, dt: float) -> None:
        dt = min(dt, 0.1)
        self._t += dt
        self._state_timer += dt
        self.pose.time = self._t

        # Update focus countdown
        if self.focus_active:
            self.focus_remaining_sec -= dt
            if self.focus_remaining_sec <= 0.0:
                self.focus_active = False
                self.focus_remaining_sec = 0.0
                self.focus_last_completed_minutes = round(self.focus_total_sec / 60.0, 1)
                self.state = CatState.BREAK_REMIND
                self._state_timer = 0.0
                self._break_timer = 24.0
                self._focus_finished_flag = True
                reward = max(1, int(round(self.focus_last_completed_minutes / 12.0)))
                self._spawn_fish(0.0, -18.0)
                msg = (
                    f"专注达成！奖励 +{reward} 条 Token 小鱼干，快起来伸个懒腰喵～"
                    if self.skin == "hakimi"
                    else f"专注完成啦！奖励 +{reward} 条小鱼干，起来休息一下吧～"
                )
                self.show_bubble(msg, 12.0)
                self._spawn_sparkles(7)

        # State transitions
        self._update_state_machine(dt)

        # Compute target pose values for current state and interpolate smoothly
        self._update_pose(dt)

        # Update particles
        self._update_particles(dt)

        # Update speech bubble timer
        if self._bubble_timer > 0.0:
            self._bubble_timer = max(0.0, self._bubble_timer - dt)
            if self.pose.bubble_whisper:
                fade_in = min(1.0, (self._bubble_max_time - self._bubble_timer) / 0.30)
                fade_out = min(1.0, self._bubble_timer / 0.65)
                self.pose.bubble_alpha = min(fade_in, fade_out) * 0.94
            else:
                fade_in = min(1.0, (self._bubble_max_time - self._bubble_timer) / 0.22)
                fade_out = min(1.0, self._bubble_timer / 0.45)
                self.pose.bubble_alpha = min(fade_in, fade_out)
        else:
            self.pose.bubble_alpha = _lerp(self.pose.bubble_alpha, 0.0, dt * 8.0)

        # Occasional quiet ambient micro-murmurs (short daydream / thinking-pause whispers)
        if (
            self.ambient_murmur_enabled
            and self._bubble_timer <= 0.0
            and not self.is_dragging
            and not self.toy_mode
            and self.state in (CatState.AWAKE, CatState.DOZE, CatState.FOCUS)
        ):
            rate = 1.0
            if (
                self.state == CatState.AWAKE
                and not self._mouse_near
                and not self._music_playing
                and 14.0 <= self._io_idle_sec < max(20.0, self.sleep_idle_sec - 2.0)
            ):
                # User is staring at the screen thinking -> slightly more likely to softly check in
                rate = 1.45
            self._next_murmur_in -= dt * rate
            if self._next_murmur_in <= 0.0:
                self._fire_ambient_murmur()

    def _update_state_machine(self, dt: float) -> None:
        if self.is_dragging:
            # While carried, stay curious / alert
            return

        if self.state == CatState.HISS:
            self._hiss_timer -= dt
            if random.random() < dt * 0.9:
                self._spawn_anger(random.uniform(-24.0, 24.0), random.uniform(-28.0, -14.0))
            if self._hiss_timer <= 0.0:
                self._rapid_poke_times.clear()
                self.state = CatState.CURIOUS if self._mouse_near else (CatState.DOZE if self._should_sleep() else CatState.AWAKE)
                self._state_timer = 0.0
            return

        if self.state == CatState.BREAK_REMIND:
            self._break_timer -= dt
            if random.random() < dt * 1.4:
                self._spawn_sparkles(1)
            if self._break_timer <= 0.0:
                self.state = CatState.DOZE if self._should_sleep() else CatState.AWAKE
                self._state_timer = 0.0
            return

        if self.state == CatState.FOCUS:
            # Occasional quiet ear twitch even while focusing
            self._next_twitch_in -= dt
            if self._next_twitch_in <= 0.0:
                self._next_twitch_in = random.uniform(9.0, 18.0)
                self._twitch_side = random.choice([-1, 1])
                self.pose.left_ear_twitch = -14.0 if self._twitch_side < 0 else 0.0
                self.pose.right_ear_twitch = 14.0 if self._twitch_side > 0 else 0.0
            return

        if self.state == CatState.PURR:
            self._purr_heart_timer -= dt
            if self._purr_heart_timer <= 0.0:
                self._purr_heart_timer = random.uniform(0.38, 0.65)
                self._spawn_heart(
                    random.uniform(-22, 22),
                    random.uniform(-26, -12),
                )
                if random.random() < 0.35:
                    self._spawn_note(random.uniform(-20, 20), -20)
            if self._state_timer >= self._purr_duration:
                self.state = CatState.CURIOUS if self._mouse_near else (CatState.DOZE if self._should_sleep() else CatState.AWAKE)
                self._state_timer = 0.0
            return

        if self.state == CatState.STRETCH:
            if self._state_timer >= 2.7:
                self.state = CatState.DOZE if self._should_sleep() else CatState.AWAKE
                self._state_timer = 0.0
                self._next_stretch_in = random.uniform(42.0, 82.0)
            return

        if self.state == CatState.EAR_TWITCH:
            if self._mouse_near:
                self.state = CatState.CURIOUS
                self._state_timer = 0.0
            elif self._has_fresh_activity():
                self.state = CatState.AWAKE
                self._state_timer = 0.0
            elif self._state_timer >= 0.65:
                self.state = CatState.DOZE
                self._state_timer = 0.0
            return

        if self.state == CatState.CURIOUS:
            if self._mouse_near or self.toy_mode:
                self._mouse_leave_timer = 0.0
            else:
                self._mouse_leave_timer += dt
                if self._mouse_leave_timer >= 1.4:
                    self.state = CatState.DOZE if self._should_sleep() else CatState.AWAKE
                    self._state_timer = 0.0
            return

        if self.state == CatState.AWAKE:
            if self._mouse_near or self.toy_mode:
                self.state = CatState.CURIOUS
                self._state_timer = 0.0
                self._mouse_leave_timer = 0.0
                return
            # Only fall asleep when BOTH no audio playing AND no I/O input for sleep_idle_sec!
            if self._should_sleep():
                self.state = CatState.DOZE
                self._state_timer = 0.0
                return
            return

        # CatState.DOZE (quiet + no I/O sleep mode)
        if self._mouse_near or self.toy_mode:
            self.state = CatState.CURIOUS
            self._state_timer = 0.0
            self._mouse_leave_timer = 0.0
            return
        if self._has_fresh_activity():
            self.state = CatState.AWAKE
            self._state_timer = 0.0
            return

        # Floating Zzz particles
        self._next_zzz_in -= dt
        if self._next_zzz_in <= 0.0:
            self._next_zzz_in = random.uniform(2.0, 3.4)
            self._spawn_zzz()

        # Random ear twitch
        self._next_twitch_in -= dt
        if self._next_twitch_in <= 0.0:
            self._next_twitch_in = random.uniform(7.5, 16.0)
            self._twitch_side = random.choice([-1, 1])
            self.state = CatState.EAR_TWITCH
            self._state_timer = 0.0
            return

        # Random stretch
        self._next_stretch_in -= dt
        if self._next_stretch_in <= 0.0:
            self.state = CatState.STRETCH
            self._state_timer = 0.0
            if self.ambient_murmur_enabled and self._bubble_timer <= 0.0 and random.random() < 0.45:
                self._fire_ambient_murmur(category="stretch")

    def _update_pose(self, dt: float) -> None:
        p = self.pose

        # Decay pet squish, typing bounce, toy pounce, and music beat kick
        self._pet_squish_impulse = max(0.0, self._pet_squish_impulse - dt * 3.4)
        self._typing_bounce_imp = max(0.0, self._typing_bounce_imp - dt * 5.2)
        self._toy_pounce_imp = max(0.0, self._toy_pounce_imp - dt * 3.6)
        self._music_beat_imp = max(0.0, self._music_beat_imp - dt * 4.8)
        self._music_note_cd = max(0.0, self._music_note_cd - dt)
        self._typing_praise_cd = max(0.0, self._typing_praise_cd - dt)

        # Evaluate sustained fast-typing burst for occasional warm encouragement (3-min cooldown!)
        now_m = time.monotonic()
        self._typing_times = [t for t in self._typing_times if now_m - t <= 3.0]
        if len(self._typing_times) >= 12 and self.state not in (CatState.HISS, CatState.STRETCH):
            self._typing_streak_sec += dt
            if self._typing_streak_sec >= 6.5 and self._typing_praise_cd <= 0.0 and self._bubble_timer <= 0.0:
                self._typing_praise_cd = 180.0
                self._typing_streak_sec = 0.0
                self._spawn_sparkles(4)
                msg = (
                    random.choice(
                        [
                            "手速极其极其快喵w！灵感爆棚啦✦",
                            "哒哒哒～键盘都要敲冒烟了，极其厉害喵！",
                            "本极其猫在桌角给你打节拍加油w～",
                        ]
                    )
                    if self.skin == "hakimi"
                    else random.choice(
                        [
                            "哒哒哒～敲得好认真，陪你一起肝～",
                            "哇，手速好快！小黑猫给你打节拍～",
                        ]
                    )
                )
                self.show_bubble(msg, 3.2)
        else:
            self._typing_streak_sec = max(0.0, self._typing_streak_sec - dt * 0.6)

        # Breathing cycle (slower when dozing/focusing)
        breath_speed = 1.65 if self.state in (CatState.DOZE, CatState.FOCUS) else 2.2
        p.breath = math.sin(self._t * breath_speed)

        # Natural blinking (with occasional cute cat double-blink!)
        self._next_blink_in -= dt
        if self._next_blink_in <= 0.0:
            self._blink_progress = 1.0
            # 18% chance of an adorable quick double-blink
            self._next_blink_in = 0.24 if random.random() < 0.18 else random.uniform(2.4, 5.4)
        if self._blink_progress > 0.0:
            self._blink_progress = max(0.0, self._blink_progress - dt * 5.8)
            p.blink = math.sin(self._blink_progress * math.pi)
        else:
            p.blink = 0.0

        # Ambient ear micro-wiggle across awake / focus states
        self._ambient_ear_timer -= dt
        if self._ambient_ear_timer <= 0.0 and self.state != CatState.EAR_TWITCH:
            self._ambient_ear_active = 0.55
            self._ambient_ear_side = random.choice([-1, 1])
            self._ambient_ear_timer = random.uniform(4.2, 9.5)
        if self._ambient_ear_active > 0.0:
            self._ambient_ear_active = max(0.0, self._ambient_ear_active - dt)

        # Target parameters per state
        target_eye_open = 0.0
        target_happy_squint = 0.0
        target_stretch = 0.0
        target_head_tilt = 0.0
        target_head_nod = p.breath * 1.1
        target_look_x = 0.0
        target_look_y = 0.0
        target_ear_relax = 0.0
        target_tail_speed = 1.3
        target_tail_amp = 0.30
        target_tail_lift = 0.0
        target_blush = 0.25
        target_smile = 0.35
        target_purr_vib = 0.0
        target_glasses_alpha = 0.0
        target_glasses_y = -12.0

        if self.is_dragging:
            target_eye_open = 1.0
            target_head_tilt = math.sin(self._t * 6.0) * 5.0
            target_tail_speed = 4.5
            target_tail_amp = 0.75
            target_blush = 0.45
        elif self.state == CatState.AWAKE:
            target_eye_open = 1.0
            # Soft ambient eye gaze toward where user is working on screen!
            target_look_x = self._mouse_dx * 0.62
            target_look_y = self._mouse_dy * 0.45
            target_head_tilt = self._mouse_dx * 2.2
            target_head_nod = p.breath * 0.8
            target_tail_speed = 1.7
            target_tail_amp = 0.38
            target_blush = 0.35
            target_smile = 0.55
        elif self.state == CatState.DOZE:
            target_eye_open = 0.0
            target_tail_speed = 1.05
            target_tail_amp = 0.24
            target_ear_relax = 0.12
            target_blush = 0.28
        elif self.state == CatState.EAR_TWITCH:
            target_eye_open = 0.15
            target_tail_speed = 1.3
            target_tail_amp = 0.28
            # Crisp double-flick wave on one ear
            flick = math.sin(self._state_timer * math.pi * 4.5) * math.exp(-self._state_timer * 3.8)
            if self._twitch_side < 0:
                p.left_ear_twitch = -18.0 * flick
            else:
                p.right_ear_twitch = 18.0 * flick
        elif self.state == CatState.STRETCH:
            # Smooth bell curve 0 -> 1 -> 0 over 2.7s
            u = _clamp(self._state_timer / 2.7, 0.0, 1.0)
            if u < 0.30:
                target_stretch = math.sin((u / 0.30) * math.pi * 0.5)
            elif u < 0.72:
                target_stretch = 1.0 + 0.04 * math.sin(self._t * 14.0)
            else:
                target_stretch = math.cos(((u - 0.72) / 0.28) * math.pi * 0.5)
            target_happy_squint = target_stretch * 0.9
            target_tail_lift = target_stretch
            target_tail_speed = 2.6
            target_tail_amp = 0.55
            target_head_nod = 2.8 * target_stretch
            target_smile = 0.85
            target_blush = 0.45
        elif self.state == CatState.CURIOUS:
            target_eye_open = 1.0
            target_look_x = self._mouse_dx
            target_look_y = self._mouse_dy
            target_head_tilt = self._mouse_dx * (9.5 if self.toy_mode else 7.5)
            target_head_nod = -1.6 + self._mouse_dy * 1.5
            target_tail_speed = 6.2 if self.toy_mode else 2.4
            target_tail_amp = 0.98 if self.toy_mode else 0.52
            target_blush = 0.48 if self.toy_mode else 0.38
            target_smile = 0.70 if self.toy_mode else 0.55
        elif self.state == CatState.PURR:
            target_eye_open = 0.0
            target_happy_squint = 1.0
            target_ear_relax = 0.65
            target_head_tilt = math.sin(self._t * 3.2) * 5.0
            target_head_nod = 1.8
            target_tail_speed = 3.2
            target_tail_amp = 0.65
            target_blush = 0.88
            target_smile = 1.0
            target_purr_vib = 1.0
        elif self.state == CatState.HISS:
            target_eye_open = 1.0
            target_ear_relax = 0.85
            target_head_tilt = math.sin(self._t * 14.0) * 2.2
            target_tail_speed = 8.5
            target_tail_amp = 1.15
            target_blush = 0.75
            target_smile = 0.0
        elif self.state == CatState.FOCUS:
            target_eye_open = 0.85
            target_look_x = self._mouse_dx * 0.38 if self._mouse_near else 0.0
            target_look_y = 0.18 + (self._mouse_dy * 0.22 if self._mouse_near else 0.0)
            target_head_tilt = self._mouse_dx * 2.5 if self._mouse_near else 0.0
            target_head_nod = 1.0 + p.breath * 0.6
            target_tail_speed = 1.25
            target_tail_amp = 0.22
            target_blush = 0.30
            target_smile = 0.45
            target_glasses_alpha = 1.0
            target_glasses_y = 0.0
        elif self.state == CatState.BREAK_REMIND:
            target_eye_open = 1.0
            target_head_tilt = math.sin(self._t * 3.5) * 6.5
            target_head_nod = -1.5 + math.sin(self._t * 5.0) * 1.2
            target_tail_speed = 5.4
            target_tail_amp = 0.95
            target_tail_lift = 0.65
            target_blush = 0.62
            target_smile = 0.95
            target_glasses_alpha = 0.35
            target_glasses_y = -4.0

        # Smooth interpolation
        s_fast = dt * 10.0
        s_med = dt * 6.5
        s_slow = dt * 4.5

        p.eye_open = _lerp(p.eye_open, target_eye_open, s_fast)
        p.happy_squint = _lerp(p.happy_squint, target_happy_squint, s_fast)
        p.stretch = _lerp(p.stretch, target_stretch, s_med)
        p.squash = _lerp(p.squash, self._pet_squish_impulse * 0.14 + (0.04 if self.state == CatState.PURR else 0.0), s_fast)
        p.purr_vib = _lerp(p.purr_vib, target_purr_vib, s_med)

        p.head_tilt = _lerp(p.head_tilt, target_head_tilt, s_med)
        p.head_nod = _lerp(p.head_nod, target_head_nod, s_med)
        p.look_x = _lerp(p.look_x, target_look_x, s_fast)
        p.look_y = _lerp(p.look_y, target_look_y, s_fast)

        p.ear_relax = _lerp(p.ear_relax, target_ear_relax, s_med)
        if self.state != CatState.EAR_TWITCH:
            # Subtle ambient ear breathing + occasional crisp flick + mouse-alert perk
            amb_l = math.sin(self._t * 1.4) * 1.4
            amb_r = -math.sin(self._t * 1.4 + 0.6) * 1.4
            if self._ambient_ear_active > 0.0:
                u = 0.55 - self._ambient_ear_active
                flick = math.sin(u * math.pi * 5.0) * math.exp(-u * 4.5) * 12.5
                if self._ambient_ear_side < 0:
                    amb_l -= flick
                else:
                    amb_r += flick
            if self.state == CatState.PURR:
                amb_l -= 8.5 + math.sin(self._t * 6.0) * 2.0
                amb_r += 8.5 + math.sin(self._t * 6.0) * 2.0
            elif self.state == CatState.CURIOUS:
                if self.toy_mode:
                    # Excited hunter-cat radar ears!
                    radar = math.sin(self._t * 10.5) * 6.5
                    amb_l += self._mouse_dx * 4.5 + radar
                    amb_r += self._mouse_dx * 4.5 - radar
                else:
                    amb_l += self._mouse_dx * 2.8
                    amb_r += self._mouse_dx * 2.8
            elif self.state == CatState.BREAK_REMIND:
                bounce = math.sin(self._t * 5.2) * 5.5
                amb_l -= abs(bounce)
                amb_r += abs(bounce)
            elif self.state == CatState.HISS:
                # Sharp defensive angry ear flutter!
                amb_l -= 7.5 + math.sin(self._t * 22.0) * 3.5
                amb_r += 7.5 + math.cos(self._t * 22.0) * 3.5
            elif p.music_groove > 0.15:
                # Cute alternating ear bob to the BGM beat!
                g = math.sin(p.music_phase) * 6.5 * p.music_groove
                amb_l += g
                amb_r += g

            p.left_ear_twitch = _lerp(p.left_ear_twitch, amb_l, s_fast)
            p.right_ear_twitch = _lerp(p.right_ear_twitch, amb_r, s_fast)

        # Smoothly update typing bounce, music groove, and hiss tremble
        p.typing_bounce = _lerp(p.typing_bounce, self._typing_bounce_imp, dt * 16.0)
        target_groove = (
            min(1.0, 0.35 + self._music_level * 1.1)
            if (self._music_playing and not self.is_dragging and self.state not in (CatState.HISS, CatState.STRETCH))
            else 0.0
        )
        p.music_groove = _lerp(p.music_groove, target_groove, dt * 4.5)
        p.music_phase += dt * (2.6 + p.music_groove * 2.8)
        p.music_beat_kick = _lerp(p.music_beat_kick, self._music_beat_imp, dt * 18.0)
        p.hiss_tremble = _lerp(p.hiss_tremble, 1.0 if self.state == CatState.HISS else 0.0, s_fast)
        p.toy_pounce = _lerp(p.toy_pounce, self._toy_pounce_imp, dt * 18.0)

        # Speed up tail slightly when grooving to music
        if self.state in (CatState.DOZE, CatState.FOCUS, CatState.AWAKE) and p.music_groove > 0.15:
            target_tail_speed = max(target_tail_speed, 2.8 + p.music_groove * 1.8)
            target_tail_amp = max(target_tail_amp, 0.45 + p.music_groove * 0.35)

        p.tail_phase += dt * target_tail_speed
        p.tail_amp = _lerp(p.tail_amp, target_tail_amp, s_slow)
        p.tail_lift = _lerp(p.tail_lift, target_tail_lift, s_med)

        # --- Secondary Motion Spring-Damper Physics (Hair, Ahoge, Tail) ---
        # Gentle ambient breeze + head-turn inertia + music groove + state sway
        breeze = math.sin(self._t * 1.15) * 0.22 + math.sin(self._t * 2.35 + 0.8) * 0.10
        gaze_delta = (p.look_x - self._prev_look_x) / max(0.016, dt)
        self._prev_look_x = p.look_x

        hair_target = breeze - p.look_x * 0.18 + math.sin(p.music_phase) * 0.34 * p.music_groove
        if self.state == CatState.PURR:
            hair_target += math.sin(self._t * 3.6) * 0.28
        elif self.state == CatState.BREAK_REMIND:
            hair_target += math.sin(self._t * 5.2) * 0.35
        elif self.state == CatState.HISS:
            hair_target += math.sin(self._t * 18.0) * 0.45

        # 2nd-order damped spring for flowing hair sway
        self._hair_vel += (-gaze_delta * 0.12) * dt
        hair_acc = (hair_target - p.hair_sway) * 26.0 - self._hair_vel * 5.2
        self._hair_vel += hair_acc * dt
        p.hair_sway = _clamp(p.hair_sway + self._hair_vel * dt, -1.25, 1.25)

        # Livelier spring for curly ahoge ("duang duang" bounce!)
        ahoge_target = breeze * 14.0 - p.head_tilt * 0.55 + math.sin(p.music_phase) * 8.5 * p.music_groove
        if self.state == CatState.PURR:
            ahoge_target += math.sin(self._t * 5.4) * 5.0
        elif self.state == CatState.BREAK_REMIND:
            ahoge_target += math.sin(self._t * 5.2) * 7.5
        elif self.state == CatState.HISS:
            ahoge_target += math.sin(self._t * 24.0) * 9.0
        self._ahoge_vel += (-gaze_delta * 1.6) * dt
        ahoge_acc = (ahoge_target - p.ahoge_angle) * 42.0 - self._ahoge_vel * 4.4
        self._ahoge_vel += ahoge_acc * dt
        p.ahoge_angle = _clamp(p.ahoge_angle + self._ahoge_vel * dt, -16.0, 16.0)

        # Articulated tail wag + drag trail
        raw_tail = math.sin(p.tail_phase) * 12.5 * p.tail_amp + p.hair_sway * 4.8
        p.tail_angle = _clamp(raw_tail, -14.0, 14.0)

        p.blush = _lerp(p.blush, target_blush, s_med)
        p.mouth_smile = _lerp(p.mouth_smile, target_smile, s_med)
        p.glasses_alpha = _lerp(p.glasses_alpha, target_glasses_alpha, s_med)
        p.glasses_y_offset = _lerp(p.glasses_y_offset, target_glasses_y, s_med)

    def _update_particles(self, dt: float) -> None:
        alive: List[Particle] = []
        for pt in self.particles:
            pt.age += dt
            if pt.age < pt.lifetime:
                pt.x += pt.vx * dt
                pt.y += pt.vy * dt
                alive.append(pt)
        self.particles = alive

    # ------------------------------------------------------------------
    # Particle Spawners (coordinates relative to cat head center)
    # ------------------------------------------------------------------
    def _spawn_zzz(self) -> None:
        self.particles.append(
            Particle(
                kind="zzz",
                x=random.uniform(16.0, 26.0),
                y=random.uniform(-22.0, -14.0),
                vx=random.uniform(4.0, 8.0),
                vy=random.uniform(-16.0, -12.0),
                lifetime=random.uniform(2.2, 2.9),
                size=random.uniform(0.8, 1.15),
                wobble_phase=random.uniform(0, math.tau),
            )
        )

    def _spawn_heart(self, x: float, y: float) -> None:
        self.particles.append(
            Particle(
                kind="heart",
                x=x,
                y=y,
                vx=random.uniform(-9.0, 9.0),
                vy=random.uniform(-26.0, -18.0),
                lifetime=random.uniform(1.2, 1.75),
                size=random.uniform(0.8, 1.25),
                color_variant=random.randint(0, 2),
                wobble_phase=random.uniform(0, math.tau),
            )
        )

    def _spawn_note(self, x: float, y: float) -> None:
        self.particles.append(
            Particle(
                kind="note",
                x=x,
                y=y,
                vx=random.uniform(-6.0, 10.0),
                vy=random.uniform(-22.0, -15.0),
                lifetime=random.uniform(1.3, 1.8),
                size=random.uniform(0.85, 1.1),
                wobble_phase=random.uniform(0, math.tau),
            )
        )

    def _spawn_anger(self, x: float, y: float) -> None:
        self.particles.append(
            Particle(
                kind="anger",
                x=x,
                y=y,
                vx=random.uniform(-5.0, 5.0),
                vy=random.uniform(-14.0, -8.0),
                lifetime=random.uniform(0.95, 1.35),
                size=random.uniform(0.9, 1.2),
                wobble_phase=random.uniform(0, math.tau),
            )
        )

    def _spawn_fish(self, x: float, y: float) -> None:
        self.particles.append(
            Particle(
                kind="fish",
                x=x,
                y=y,
                vx=random.uniform(-10.0, 10.0),
                vy=random.uniform(-24.0, -16.0),
                lifetime=random.uniform(1.3, 1.85),
                size=random.uniform(0.95, 1.2),
                wobble_phase=random.uniform(0, math.tau),
            )
        )

    def _spawn_sparkles(self, count: int) -> None:
        for _ in range(count):
            self.particles.append(
                Particle(
                    kind="sparkle",
                    x=random.uniform(-34.0, 34.0),
                    y=random.uniform(-34.0, 4.0),
                    vx=random.uniform(-10.0, 10.0),
                    vy=random.uniform(-18.0, -6.0),
                    lifetime=random.uniform(0.9, 1.5),
                    size=random.uniform(0.75, 1.25),
                    color_variant=random.randint(0, 2),
                    wobble_phase=random.uniform(0, math.tau),
                )
            )

    def recommended_fps(self) -> int:
        """Adaptive frame rate: ultra-lightweight while dozing, silky when interacting."""
        if (
            self.is_dragging
            or self.toy_mode
            or self.particles
            or self.pose.bubble_alpha > 0.02
            or self._blink_progress > 0.0
            or self._ambient_ear_active > 0.0
            or abs(self._hair_vel) > 0.08
            or abs(self._ahoge_vel) > 1.5
            or self.pose.music_groove > 0.10
            or self.pose.typing_bounce > 0.05
            or self.state
            in (
                CatState.CURIOUS,
                CatState.PURR,
                CatState.HISS,
                CatState.STRETCH,
                CatState.EAR_TWITCH,
                CatState.BREAK_REMIND,
            )
        ):
            return 30
        return 22
