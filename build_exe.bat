@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PY=D:\anaconda3\python.exe"
if not exist "%PY%" set "PY=python"

echo ============================================
echo   桌角小猫 (Desk Cat) 一键打包独立 EXE 工具
echo ============================================
echo.

"%PY%" -c "import PyInstaller" 2>nul
if errorlevel 1 (
    echo [提示] 当前 Python 环境尚未安装 PyInstaller。
    echo 正在自动安装 PyInstaller（仅需安装一次）...
    "%PY%" -m pip install pyinstaller
    if errorlevel 1 (
        echo [错误] PyInstaller 安装失败，请检查网络或手动执行: pip install pyinstaller
        pause
        exit /b 1
    )
)

echo.
echo [1/2] 正在打包精简免环境版 dist\桌角小猫\桌角小猫.exe ...
"%PY%" -m PyInstaller --clean --noconfirm desk_cat.spec
if errorlevel 1 (
    echo [错误] 打包失败，请查看上方日志。
    pause
    exit /b 1
)

echo.
echo [2/2] 打包成功！
echo 输出目录：%cd%\dist\桌角小猫\
echo 可直接把整个 "dist\桌角小猫" 文件夹压缩发给朋友，双击 桌角小猫.exe 免 Python 运行！
echo.
pause
