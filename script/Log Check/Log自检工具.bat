@echo off
chcp 65001 >nul 2>&1
title Log 自检工具

:: 检查 Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 未检测到 Python，请先安装 Python 并添加到环境变量
    pause
    exit /b 1
)

:: 启动 GUI
set "SCRIPT_DIR=%~dp0"
pythonw "%SCRIPT_DIR%log_checker_gui.py"
if %errorlevel% neq 0 (
    python "%SCRIPT_DIR%log_checker_gui.py"
)
