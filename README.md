**English** | [简体中文](README_ZH.md)

# Desk Cat — Lightweight Hand-Drawn Desktop Companion Widget

A cozy, ultra-lightweight chibi desktop companion for Windows 10/11 that perches flush on your taskbar or active window edge.

Blending **hand-drawn chibi artwork** with **lightweight Live2D-style layered animation** (mouse-tracking watercolor eyes, descending upper eyelashes on blinks, independent articulated ears, wind-swept flowing hair, and spring-physics ahoge/tail), Desk Cat stays completely out of your way with transparent click-through regions and minimal CPU/RAM usage — the ideal desk buddy for coding, browsing, or focus sessions.

---

## ✨ Features

- **Two Hand-Drawn Skins (Switch Instantly)**
  - **✦ Prism Hakimi (Gemini-chan)**: Iridescent periwinkle-to-ice-blue-to-lilac curly hair, magenta & gold heterochromia, and four-pointed star hairpins. Props her chin on both hands while you're active, leans forward with hands flat when your cursor approaches, and curls up to nap when everything goes quiet.
  - **🐈 Napping Black Cat**: Soft watercolor charcoal kitty with warm amber eyes, red ribbon & golden bell, tiny white paw tips, and pink toe beans.
- **Live2D-Style Micro-Animations & Physics**
  - **Dynamic Eye Tracking & Natural Blinking**: Original hand-drawn irises/pupils track your cursor in real time (even through focus glasses), with natural periodic blinks, occasional double-blinks, and synchronized descending upper eyelashes.
  - **Independent Articulated Ears**: Playful single-ear twitches while dozing, relaxed airplane ears when purring, and excited radar-twitches when chasing a toy dot.
  - **Flowing Hair, Bouncy Ahoge & Wagging Tail**: 16-strip sine-wave wind deformation on Hakimi's back hair, 2nd-order spring-damper physics on her ahoge, and articulated tail wagging on Black Cat — all reacting naturally to dragging, head pats, and gaze shifts.
  - **Activity-Aware Sleep**: Stays awake while you're typing, moving the mouse, or playing system audio; gently drifts into sleep (`Zzz`) only when **both** audio is silent and there has been no keyboard/mouse input for 45 seconds.
- **Playful Reactions & Easter Eggs**
  - **Head Pats & Purring**: Single click gives a shy bounce and floating heart; rapid 2–3 clicks trigger blissful `^ ^` purring with airplane ears, blush, hearts, and notes.
  - **Rapid-Poke Hiss Easter Egg**: Poke her head 8+ times in a row and she puffs up with a dedicated grumpy/fangs sprite (`💢`) and hisses! Pause briefly and give one gentle pat — or bribe her with a dried fish snack — to soothe her right back into purring.
  - **Typing Rhythm & BGM Groove**: Subtly bounces her ahoge/ears to your typing cadence and sways/drops `♪` notes to Windows system audio beats.
  - **Glowing Star / Laser Dot Toy Mode**: Spawns a 100% click-through glowing four-pointed star (Hakimi) or red laser dot (Black Cat) beside your cursor; your cat locks onto it across the entire screen and pounces whenever you click.
- **Gentle Productivity & Companionship**
  - **25-Minute Focus Companion**: Puts on round glasses and sits quietly beside you (15 / 25 / 45 / 1 min presets). Zero distraction while working — hover to reveal a sleek translucent `MM:SS` countdown pill. Finishes with a synthesized in-memory music-box chime, wave animation, and bonus dried fish snacks.
  - **Token Dried Fish & Companion Ledger**: Earn snacks daily and by completing focus sessions; feed your cat anytime, track local stats in `config.json`, and level up affinity (`Lv.1`–`Lv.5`) to unlock affectionate lines.
  - **Hourly Greetings, Hydration & Laptop Battery Alerts**: Time-of-day greetings on the hour, optional 45-minute water reminders, and native Windows low-battery alerts (`≤ 20%` / `≤ 10%` & plugged-in celebration).
  - **Ambient Micro-Murmur Bank**: Soft, tiny frosted thought-bubbles (`• ◦`) with 2–7 character whispers that occasionally appear without distracting you — checking in when you stare at the screen thinking, humming along to music, sighing while daydreaming, or murmuring in her sleep.
- **Magnetic Snapping & Standalone `.exe` Packaging**
  - Automatically snaps flush to the Windows taskbar or any visible non-fullscreen window top edge, with an optional **"Follow Active Browser Edge"** mode.
  - Includes a pruned PyInstaller spec ([desk_cat.spec](desk_cat.spec)) and one-click [build_exe.bat](build_exe.bat) to package a self-contained portable folder for Windows machines without Python.

---

## 🔒 Privacy & Lightweight Design

- **Zero keystroke logging**: Typing rhythm counts anonymous key-press edges only — it never installs global keyboard hooks and never inspects or stores which keys you pressed.
- **Zero audio recording**: System audio groove reads only the scalar output peak level (`0.0`–`1.0`) via Windows Core Audio `IAudioMeterInformation`.
- **100% offline & local**: Zero network calls, zero telemetry; preferences and companion stats stay in a local `config.json`.
- **Minimal dependencies**: Pure Python 3 + `PyQt5` + standard library (`ctypes`, `wave`, `winsound`). Adaptive frame rate (~22 FPS idle, 30 FPS interactive).

---

## 🚀 Quick Start

### Requirements
- Windows 10 / 11
- Python 3 + `PyQt5`

```bash
pip install PyQt5
```

### Run from Source
- **Silent launch (no console window, recommended)**: Double-click **`启动小猫.vbs`**.
- **Terminal / debug launch**: Double-click **`run.bat`**, or run:
  ```bash
  python main.py
  ```

### Build a Standalone Portable `.exe`
Double-click **`build_exe.bat`** (or run `python build_exe.py`). If PyInstaller isn't installed yet, the script installs it automatically and builds a pruned portable folder at:

```text
dist/桌角小猫/桌角小猫.exe
```

Zip and share the entire `dist/桌角小猫/` folder — it runs directly on Windows without installing Python, and stores `config.json` right next to the `.exe`.

### Optional: Launch on Windows Startup
1. Right-click **`启动小猫.vbs`** (or `桌角小猫.exe`) → **Create shortcut**.
2. Press `Win + R`, enter `shell:startup`, and press Enter.
3. Drag the shortcut into the Startup folder.

---

## 🎮 Interactions

| Action | Cat Reaction |
| :--- | :--- |
| **Active PC / Audio Playing** | Hakimi stays awake propping her chin on both hands (gentle gaze, natural blinks, flowing hair, typing & music groove); Black Cat sits alertly beside you |
| **Silent & No Input (> 45s)** | Gently lies down to sleep (`Zzz`), with occasional ear twitches and stretches; wakes right back up on any mouse/keyboard input or audio |
| **Hover Near Head** | Hakimi leans forward with both hands flat on the window edge, curiously tracking your cursor |
| **Left-Click Head** | Shy bounce + heart particle; 2–3 quick clicks trigger full blissful purring (`^ ^` eyes, airplane ears, blush, hearts & notes) |
| **Rapid-Poke 8+ Times** | Triggers puffed-up **Hiss** easter egg (`💢`); pause ~0.7s and give one gentle pat (or feed a fish snack) to forgive & purr |
| **Drag & Drop** | Pick up your cat and place anywhere; release near the taskbar or any visible window's top edge to magnetically snap flush |
| **Hover During Focus** | Displays a compact translucent `专注中 MM:SS` countdown pill (hidden automatically when cursor leaves) |
| **Click System Tray Icon** | Restores a hidden cat immediately, or raises her to the front with a gentle head pat |

---

## ⚙️ Right-Click / System Tray Menu

Right-click the cat or her system tray icon to access all controls:

- **Focus Companion**: Start a `25 min` session (or `15 min` / `45 min` / `1 min` test under More Durations).
- **Stretch Now**: Trigger an on-demand stretch animation.
- **Toy Mode**: Toggle the click-through glowing star / red laser dot cursor toy.
- **Feed Token Dried Fish**: Feed a snack to boost mood, soothe hissing, and raise affinity.
- **Companion Ledger**: View affinity tier (`Lv.1`–`Lv.5`), snack count, today/total focus time, and total head pats.
- **Switch Skin & Size**: Switch between Hakimi and Black Cat; scale between `0.85x`, `1.0x`, and `1.25x`.
- **Docking & Snapping**: Return to taskbar corner or toggle **Follow Active Browser Edge** (automatically retreats to taskbar when the browser is maximized/fullscreen so tabs are never blocked).
- **Rhythm & Gentle Reminders**: Toggle typing rhythm, music groove, hourly greetings, 45-min hydration reminders, laptop low-battery alerts (`≤ 20%`), ambient micro-murmurs, sound chimes, and Always on Top — with built-in preview triggers.

---

## 📁 Project Structure

```text
desk-cat/
├── main.py             # Entry point: frameless translucent widget, interactions, tray & chimes
├── cat_state.py        # State machine, ambient murmur bank, spring physics, petting & focus timer
├── cat_renderer.py     # Layered Live2D sprite renderer, flowing hair deformer, particles & bubbles
├── window_snap.py      # Zero-dep Win32 taskbar & active browser window-edge magnetic snapping
├── sensors.py          # Zero-dep ctypes sensors: I/O idle, anonymous typing, Core Audio peak & battery
├── win_tray.py         # Native Win32 Shell_NotifyIconW fallback tray helper
├── desk_cat.spec       # Pruned PyInstaller standalone build spec
├── build_exe.py        # One-click standalone EXE builder with NTFS integrity check
├── build_exe.bat       # Pure-ASCII Windows batch launcher for build_exe.py
├── assets/
│   ├── app_icon.ico        # Multi-size Hakimi app & tray icon
│   ├── black_cat_icon.ico  # Multi-size Black Cat tray icon
│   ├── hakimi/             # 8 high-DPI sprites + rig/ layered eye, ear, ahoge & flowing hair parts
│   └── black_cat/          # 7 high-DPI sprites + rig/ layered eye, ear & tail parts
├── 启动小猫.vbs        # Silent Windows launcher (pythonw)
├── run.bat             # Debug console launcher
├── README.md           # English documentation (this file)
└── README_ZH.md        # Chinese user manual
```

---

## ❓ FAQ

1. **Where is the system tray icon on Windows 11?**  
   Windows 11 places newly launched executables inside the bottom-right **`^` (Show hidden icons)** overflow flyout by default — open `^` and drag the cat icon onto the taskbar to keep it pinned.
2. **Tray icon missing when running `.exe` inside a sandboxed folder?**  
   If the parent directory carries an inherited NTFS `Low Mandatory Level` label, Windows launches the `.exe` in Low Integrity mode and UIPI blocks tray registration. **Copy** (do not same-drive move) the `dist/桌角小猫` folder to your Desktop or another normal directory and launch it there.
3. **How do I reset position & preferences?**  
   Exit Desk Cat from the right-click menu, delete `config.json`, and relaunch.
