"""One-click Windows standalone EXE builder for 桌角小猫 (Desk Cat)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC_PATH = ROOT / "desk_cat.spec"
OUT_EXE = ROOT / "dist" / "桌角小猫" / "桌角小猫.exe"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    print("============================================")
    print("  桌角小猫 (Desk Cat) 一键打包独立 EXE 工具")
    print("============================================\n")

    if "--check" in sys.argv:
        print(f"[自检] Python: {sys.executable}")
        print(f"[自检] Spec  : {SPEC_PATH} (exists={SPEC_PATH.exists()})")
        print(f"[自检] PyInstaller installed: {importlib.util.find_spec('PyInstaller') is not None}")
        return 0

    if not SPEC_PATH.exists():
        print(f"[错误] 找不到打包配置文件: {SPEC_PATH}")
        return 1

    if importlib.util.find_spec("PyInstaller") is None:
        print("[提示] 当前 Python 环境尚未安装 PyInstaller，正在自动安装（仅需一次）...\n")
        res = subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller"], cwd=str(ROOT))
        if res.returncode != 0:
            print("\n[错误] PyInstaller 安装失败，请检查网络或手动执行: pip install pyinstaller")
            return res.returncode

    print("\n[1/2] 正在打包精简免环境版 dist\\桌角小猫\\桌角小猫.exe ...\n")
    res = subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", str(SPEC_PATH)],
        cwd=str(ROOT),
    )
    if res.returncode != 0:
        print("\n[错误] 打包失败，请查看上方日志。")
        return res.returncode

    print("\n[2/2] 打包成功！")
    if OUT_EXE.exists():
        size_mb = OUT_EXE.stat().st_size / (1024 * 1024)
        print(f"主程序：{OUT_EXE} ({size_mb:.1f} MB)")
    print(f"输出目录：{ROOT / 'dist' / '桌角小猫'}")
    print('可直接把整个 "dist\\桌角小猫" 文件夹压缩发给朋友，双击 桌角小猫.exe 免 Python 运行！\n')
    return 0


if __name__ == "__main__":
    sys.exit(main())
