@echo off
chcp 65001 >nul
title TestPilot - 打包 exe
cd /d "%~dp0"

echo ============================================================
echo   TestPilot  一键打包
echo ============================================================
echo.

echo [1/3] 检查并安装打包工具 PyInstaller ...
python -m pip show pyinstaller >nul 2>&1
if errorlevel 1 (
    echo     未检测到 PyInstaller，正在安装 ...
    python -m pip install pyinstaller
)

echo.
echo [2/3] 清理旧的构建产物 ...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo.
echo [3/3] 开始打包（首次较慢，请耐心等待）...
python -m PyInstaller TestPilot.spec --noconfirm

echo.
if exist "dist\TestPilot\TestPilot.exe" (
    echo ============================================================
    echo   打包成功！
    echo   可执行文件： dist\TestPilot\TestPilot.exe
    echo   直接双击即可运行，无需安装 Python。
    echo   注意：onedir 模式启动更快，分发时请压缩整个
    echo         dist\TestPilot 文件夹（不能只复制 exe）。
    echo ============================================================
) else (
    echo ============================================================
    echo   打包失败，请把上面的红色错误信息发给开发者排查。
    echo ============================================================
)
echo.
pause
