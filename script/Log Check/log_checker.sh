#!/bin/bash
# Log 自检工具 - Linux启动脚本

cd "$(dirname "$0")"

# 解决X11字体渲染问题
export XLIB_SKIP_ARGB_VISUALS=1
export GDK_BACKEND=x11
export MESA_GL_VERSION_OVERRIDE=3.3

# 设置默认字体
export FONTCONFIG_PATH=/etc/fonts

python3 log_checker_gui.py