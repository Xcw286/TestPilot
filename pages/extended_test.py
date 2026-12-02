import customtkinter as ctk
from tkinter import filedialog, messagebox
import subprocess
import shutil
import threading
import os
import sys
import re
from datetime import datetime
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_END, ACCENT_LIGHT, ACCENT_HOVER,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, YELLOW, RED, DIVIDER,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from adb_manager import ADBManager
from dialogs import get_log_capture
from dialogs.temp_monitor import TempMonitorDialog
import ui_thread
from lang import t


def _find_python():
    """查找可用的 Python 解释器路径，兼容 PyInstaller 打包环境"""
    # 1) 开发模式下直接用 sys.executable
    if not getattr(sys, 'frozen', False):
        return sys.executable
    # 2) 尝试 PATH 中的 python
    for name in ("python", "python3", "py"):
        try:
            r = subprocess.run([name, "--version"], capture_output=True, timeout=5)
            if r.returncode == 0 and b"Python" in r.stdout:
                return name
        except Exception:
            pass
    # 3) 常见安装路径
    import glob as _glob
    candidates = []
    for base in (
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python"),
        r"C:\Python",
        r"C:\Program Files\Python",
        r"C:\Program Files (x86)\Python",
    ):
        candidates += sorted(_glob.glob(os.path.join(base, "Python*", "python.exe")), reverse=True)
    # 4) Windows Store / py launcher
    py_launcher = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WindowsApps", "python.exe")
    if os.path.isfile(py_launcher):
        candidates.append(py_launcher)
    for py in candidates:
        if os.path.isfile(py):
            return py
    return None  # 未找到 Python


def _check_python():
    """检查 Python 是否可用，不可用时弹窗提示用户"""
    if _refresh_python() is None:
        messagebox.showerror(
            "Python 未安装",
            "测试依赖 Python 运行环境，请先完成 Python 安装后再执行测试\n\n"
            "请安装 Python 后重试：\n"
            "https://www.python.org/downloads/\n\n"
            '安装时请勾选 "Add Python to PATH"'
        )
        return False
    return True


# 模块级缓存，避免重复查找
_PYTHON = _find_python()


def _python_ok(p):
    """判断缓存的 Python 路径是否仍然可用（兼容 PATH 形式的环境变量名）"""
    if not p:
        return False
    if os.path.sep in p or (os.path.altsep or "") in p:
        return os.path.isfile(p)
    return shutil.which(p) is not None


def _refresh_python():
    """返回可用的 Python 路径；启动时缓存为空或已失效则重新检测。
    解决“先开软件、后装环境”导致一直误报未安装的问题。"""
    global _PYTHON
    if not _python_ok(_PYTHON):
        _PYTHON = _find_python()
    return _PYTHON


def _looks_like_wsl_stub(path):
    """判断是否为 WSL / 微软商店的 bash 启动别名。
    这类 bash 是 Linux 版（$OSTYPE=linux-gnu），跑不了测试脚本，必须排除。"""
    if not path:
        return False
    try:
        low = os.path.normcase(os.path.abspath(path))
    except Exception:
        return False
    win = os.environ.get("SystemRoot") or os.environ.get("windir") or r"C:\Windows"
    try:
        if low.startswith(os.path.normcase(os.path.abspath(win)) + os.sep):
            return True
    except Exception:
        pass
    return "windowsapps" in low


# 已确认为 Git Bash 的路径，避免重复起子进程校验
_GIT_BASH_VERIFIED = set()


def _is_git_bash(path):
    """校验 bash.exe 确为 Git Bash（msys），而不是 WSL 的 linux-gnu bash。
    仅用于不可信的来源（PATH 兵底），常规安装路径不走这里，避免额外开销。"""
    if not os.path.isfile(path) or _looks_like_wsl_stub(path):
        return False
    try:
        key = os.path.normcase(os.path.abspath(path))
    except Exception:
        return False
    if key in _GIT_BASH_VERIFIED:
        return True
    try:
        r = subprocess.run([path, "-c", 'echo "OSTYPE=$OSTYPE"'],
                           capture_output=True, text=True, timeout=5)
        out = (r.stdout or "").lower()
        if any(k in out for k in ("msys", "mingw", "cygwin")):
            _GIT_BASH_VERIFIED.add(key)
            return True
        return False
    except Exception:
        # 探测超时/失败时不一票否决：看它是否住在 Git 安装目录布局里
        try:
            root = os.path.dirname(os.path.dirname(key))
        except Exception:
            return False
        return (os.path.isfile(os.path.join(root, "cmd", "git.exe"))
                or os.path.isfile(os.path.join(root, "bin", "git.exe")))


def _path_bash_candidates(name):
    """列出 PATH 上所有名为 name 的 bash，按优先级去重"""
    out = []
    try:
        r = subprocess.run(["where", name] if os.name == "nt" else ["which", name],
                           capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            for ln in (r.stdout or "").splitlines():
                p = ln.strip()
                if p and os.path.isfile(p) and p not in out:
                    out.append(p)
    except Exception:
        pass
    w = shutil.which(name)
    if w and os.path.isfile(w) and w not in out:
        out.append(w)
    return out


def _find_bash_from_registry():
    """从注册表读取 Git for Windows 安装路径，兼容自定义安装位置"""
    try:
        import winreg
        keys = (
            r"SOFTWARE\GitForWindows",
            r"SOFTWARE\WOW6432Node\GitForWindows",
        )
        for key in keys:
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, key) as k:
                        install_path, _ = winreg.QueryValueEx(k, "InstallPath")
                except OSError:
                    continue
                if not install_path:
                    continue
                for sub in ("bin", r"usr\bin", r"mingw64\bin"):
                    p = os.path.join(install_path, sub, "bash.exe")
                    if os.path.isfile(p) and not _looks_like_wsl_stub(p):
                        return p
    except Exception:
        pass
    return None


def _find_bash():
    """查找 Git Bash 的 bash.exe 路径（只接受 msys 版，不会误抓 WSL 的 bash）"""
    # 1) 环境变量显式指定
    git_dir = os.environ.get("GIT_INSTALL", "")
    if git_dir:
        bash_candidate = os.path.join(git_dir, "bin", "bash.exe")
        if os.path.isfile(bash_candidate) and not _looks_like_wsl_stub(bash_candidate):
            return bash_candidate
    else:
        # 2) 常见安装路径：命中即返回，不起子进程、行为与原来一致
        for p in (
            r"D:\git\Git\bin\bash.exe",
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files (x86)\Git\bin\bash.exe",
        ):
            if os.path.isfile(p):
                return p

    # 3) 注册表：自定义安装位置最可靠的做法
    p = _find_bash_from_registry()
    if p:
        return p

    # 4) 由 git --exec-path 反推安装根目录
    #    exec-path 形如 <根>/mingw64/libexec/git-core，
    #    而 bash.exe 在 <根>/bin 与 <根>/usr/bin（mingw64/bin 里没有），故需向上 3 级
    try:
        r = subprocess.run(["git", "--exec-path"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            exec_path = r.stdout.strip()
            for rel in (
                ("..", "..", "..", "bin", "bash.exe"),
                ("..", "..", "..", "usr", "bin", "bash.exe"),
                ("..", "..", "bin", "bash.exe"),
                ("..", "..", "usr", "bin", "bash.exe"),
            ):
                c = os.path.normpath(os.path.join(exec_path, *rel))
                if os.path.isfile(c) and not _looks_like_wsl_stub(c):
                    return c
    except Exception:
        pass

    # 5) 常见目录内搜索
    import glob as _glob
    for base in (r"D:\git", r"C:\Program Files\Git", r"C:\Program Files (x86)\Git",
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Git")):
        candidates = _glob.glob(os.path.join(base, "*", "bin", "bash.exe"))
        candidates += _glob.glob(os.path.join(base, "bin", "bash.exe"))
        for c in candidates:
            if os.path.isfile(c) and not _looks_like_wsl_stub(c):
                return c

    # 6) PATH 兵底：这个来源不可信（本机 WSL 别名会排在前面），逐个校验只要 msys 版
    for name in ("bash", "bash.exe"):
        for p in _path_bash_candidates(name):
            if _is_git_bash(p):
                return p
    return None


# 模块级缓存
_BASH = _find_bash()


def _refresh_bash():
    """返回可用的 Git Bash 路径；启动时缓存为空、已失效或指向 WSL 则重新检测。
    解决“先开软件、后装 Git”导致一直误报未安装的问题。"""
    global _BASH
    if _BASH is None or not os.path.isfile(_BASH) or _looks_like_wsl_stub(_BASH):
        _BASH = _find_bash()
    return _BASH


def _check_bash():
    """检查 Git Bash 是否可用，不可用时弹窗提示用户"""
    if _refresh_bash() is None:
        messagebox.showerror(
            "Git Bash 未安装",
            "Shell 测试脚本需要 Git Bash (bash.exe) 才能运行，\n"
            "但未在您的系统中检测到 Git Bash。\n\n"
            "请安装 Git for Windows 后重试：\n"
            "https://git-scm.com/download/win"
        )
        return False
    return True


# ═══ 测试分类配置 ═══
_TEST_CATEGORIES = [
    {
        "id": "reboot",
        "name": "Reboot",
        "icon": "🔄",
        "tests": [
            {
                "id": "reboot",
                "title": "ext.reboot_title",
                "subtitle": "ext.reboot_subtitle",
                "script": "Reboot/Camera_Reboot.py",
                "description": "ext.reboot_desc",
                "auto_lost": True,
                "params": [
                    {"name": "TOTAL_ROUNDS", "label": "ext.param_rounds", "default": "2000", "type": "int"},
                    {"name": "REBOOT_WAIT", "label": "ext.param_reboot_wait", "default": "30", "type": "int"},
                    {"name": "PRE_SHOT_WAIT", "label": "ext.param_shot_wait", "default": "5", "type": "int"},
                    {"name": "BOOT_TIMEOUT", "label": "ext.param_boot_timeout", "default": "120", "type": "int"},
                ],
            },
            {
                "id": "reboot_bgs",
                "title": "ext.reboot_bgs_title",
                "subtitle": "ext.reboot_bgs_subtitle",
                "script": "Reboot/Reboot/Camera_RebootBGS3.0.py",
                "description": "ext.reboot_bgs_desc",
                "auto_lost": True,
                "params": [
                    {"name": "TOTAL_ROUNDS", "label": "ext.param_rounds", "default": "2000", "type": "int"},
                    {"name": "REBOOT_WAIT", "label": "ext.param_reboot_wait", "default": "30", "type": "int"},
                    {"name": "PRE_SHOT_WAIT", "label": "ext.param_shot_wait", "default": "5", "type": "int"},
                    {"name": "BOOT_TIMEOUT", "label": "ext.param_boot_timeout", "default": "120", "type": "int"},
                ],
            },
        ],
    },
    {
        "id": "overload",
        "name_key": "ext.tab_overload",
        "icon": "🔥",
        "tests": [
            {
                "id": "free_memory",
                "title": "ext.free_memory_title",
                "subtitle": "ext.free_memory_subtitle",
                "script": "Overload Test/free_memory.py",
                "description": "ext.free_memory_desc",
                "auto_lost": True,
                "pre_check": "free_memory",
                "params": [],
            },
            {
                "id": "noneload_test",
                "title": "ext.noneload_title",
                "subtitle": "ext.noneload_subtitle",
                "script": "Overload Test/bgs3.0/Noneload_bgs3.0_keyevent 25.sh",
                "description": "ext.noneload_desc",
                "auto_lost": True,
                "apk_remind": "noneload",
                "shell_script": True,
                "bgs_version": "3.0",
                "bgs_version_selectable": True,
                "params": [
                    {"name": "BGS_VERSION", "label": "ext.param_bgs_version", "default": "3.0", "type": "combo", "options": ["2.0", "3.0"]},
                    {"name": "TOTAL_ROUNDS", "label": "ext.param_rounds", "default": "21", "type": "int"},
                    {"name": "CAMERA_ICON_X", "label": "ext.param_camera_x", "default": "0", "type": "int"},
                    {"name": "CAMERA_ICON_Y", "label": "ext.param_camera_y", "default": "0", "type": "int"},
                    {"name": "CLEAR_ALL_X", "label": "ext.param_clear_x", "default": "0", "type": "int"},
                    {"name": "CLEAR_ALL_Y", "label": "ext.param_clear_y", "default": "0", "type": "int"},
                ],
            },
            {
                "id": "overload_test",
                "title": "ext.overload_title",
                "subtitle": "ext.overload_subtitle",
                "script": "Overload Test/bgs3.0/Overload_bgs3.0_keyevent 25.sh",
                "description": "ext.overload_desc",
                "auto_lost": True,
                "pre_check": "overload",
                "apk_remind": "overload",
                "wifi_remind": "overload",
                "shell_script": True,
                "bgs_version": "3.0",
                "bgs_version_selectable": True,
                "params": [
                    {"name": "BGS_VERSION", "label": "ext.param_bgs_version", "default": "3.0", "type": "combo", "options": ["2.0", "3.0"]},
                    {"name": "TOTAL_ROUNDS", "label": "ext.param_rounds", "default": "21", "type": "int"},
                    {"name": "CAMERA_ICON_X", "label": "ext.param_camera_x", "default": "0", "type": "int"},
                    {"name": "CAMERA_ICON_Y", "label": "ext.param_camera_y", "default": "0", "type": "int"},
                    {"name": "CLEAR_ALL_X", "label": "ext.param_clear_x", "default": "0", "type": "int"},
                    {"name": "CLEAR_ALL_Y", "label": "ext.param_clear_y", "default": "0", "type": "int"},
                ],
            },
        ],
    },
    {
        "id": "auto_lost",
        "name_key": "ext.tab_auto_lost",
        "icon": "📸",
        "tests": [
            {
                "id": "auto_lost_2",
                "title": "ext.auto_lost_2_title",
                "subtitle": "ext.auto_lost_2_subtitle",
                "script": "Auto Lost Capture/2.0/software_performance.py",
                "description": "ext.auto_lost_desc",
                "auto_lost": True,
                "pre_check": "auto_lost",
                "params": [],
            },
            {
                "id": "auto_lost_3",
                "title": "ext.auto_lost_3_title",
                "subtitle": "ext.auto_lost_3_subtitle",
                "script": "Auto Lost Capture/3.0/software_performance.py",
                "description": "ext.auto_lost_desc",
                "auto_lost": True,
                "pre_check": "auto_lost",
                "params": [],
            },
        ],
    },
    {
        "id": "lost_photo",
        "name_key": "ext.tab_lost_photo",
        "icon": "🖼",
        "tests": [
            {
                "id": "lost_photo",
                "title": "ext.lost_photo_title",
                "subtitle": "ext.lost_photo_subtitle",
                "script": "Lost Photo/lost_photo.py",
                "description": "ext.lost_photo_desc",
                "auto_lost": True,
                "pre_check": "lost_photo",
                "apk_remind": "lost_photo",
                "test_case_url": "https://idart.mot.com/issues/?jql=key%20in%20linkedIssues(MMEMMEDIA-1616149)%20AND%20(issuetype%20%3D%20%22Test%20Case%20Execution%22%20OR%20issuetype%20%3D%20%22CR%20Test%20Case%20Execution%22)",
                "bgs_support_url": "https://docs.google.com/spreadsheets/d/1-NjOgssMm5QXIXn_3LdIJcnsXVQJzZ40GDMnQn2Fu88/edit?pli=1&gid=424634514#gid=424634514",
                "params": [
                    {"name": "BGS_VERSION", "label": "ext.param_bgs_version", "default": "3.0", "type": "combo", "options": ["2.0", "3.0"]},
                    {"name": "PHOTO_COUNT", "label": "ext.param_photo_count", "default": "10", "type": "int"},
                    {"name": "SHOT_DELAY", "label": "ext.param_shot_delay", "default": "3", "type": "int"}
                ],
            }
        ],
    },
    {
        "id": "future",
        "name_key": "ext.tab_more",
        "icon": "📦",
        "tests": [],
        "coming_soon": True,
    },
]


class PageExtendedTest(ctk.CTkFrame):
    """拓展测试页面"""

    def __init__(self, master):
        super().__init__(master, fg_color=BG_COLOR, corner_radius=0)

        # 脚本目录（兼容 PyInstaller 打包）
        if getattr(sys, 'frozen', False):
            _meipass = getattr(sys, '_MEIPASS', '')
            self._script_dir = os.path.join(_meipass, "script")
        else:
            self._script_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "script")

        # 默认日志目录
        if getattr(sys, 'frozen', False):
            self._log_dir = os.path.join(os.path.dirname(sys.executable), "logs")
            # 临时脚本目录（避免写入 _MEIPASS）
            self._temp_dir = os.path.join(os.path.dirname(sys.executable), "_temp_scripts")
        else:
            self._log_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
            self._temp_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "_temp_scripts")
        os.makedirs(self._temp_dir, exist_ok=True)

        # 设备列表和选中状态
        self._devices = []
        self._selected_devices = set()
        self._device_checkboxes = {}
        self._device_key = None          # 上次渲染的设备指纹，用于避免重复重建控件
        self._device_refreshing = False  # 防止连续切页时重复发起 adb 查询

        # 测试状态跟踪
        self._test_states = {}

        # 当前选中的分类
        self._current_category = "reboot"

        # 整体布局：row0=顶部(标题/标签/设备设置)固定不滚动；row1=内容区占满剩余并独立滚动。
        # 切换分类只 lift 对应分类的常驻滚动容器（不增删控件、不触发重排），因此零卡顿；
        # 每个分类拥有独立滚动条，切回时滚动位置保留。
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # ═══ 顶部容器（标题栏 + 分类标签 + 设备设置，固定显示） ═══
        self._top_frame = ctk.CTkFrame(self, fg_color="transparent")
        self._top_frame.grid(row=0, column=0, sticky="ew")

        # ═══ 内容区容器（占满剩余空间，各分类常驻滚动容器叠加于此，切换仅 lift） ═══
        self._content_area = ctk.CTkFrame(self, fg_color="transparent")
        self._content_area.grid(row=1, column=0, sticky="nsew")
        self._content_area.grid_rowconfigure(0, weight=1)
        self._content_area.grid_columnconfigure(0, weight=1)

        # ═══ 顶部标题栏 ═══
        header = ctk.CTkFrame(self._top_frame, fg_color="transparent")
        header.pack(fill="x", padx=24, pady=(16, 12))

        ctk.CTkLabel(header, text="▎", font=ctk.CTkFont(size=22, weight="bold", family=FONT_UI),
                     text_color=ACCENT).pack(side="left")
        ctk.CTkLabel(header, text=t("nav.extended"),
                     font=ctk.CTkFont(size=18, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left")
        ctk.CTkLabel(header, text=t("ext.subtitle"),
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_LIGHT).pack(side="left", padx=(10, 0), pady=(4, 0))

        # ═══ 分类标签栏 ═══
        tab_container = ctk.CTkFrame(self._top_frame, fg_color="transparent")
        tab_container.pack(fill="x", padx=24, pady=(0, 12))

        self._tab_buttons = {}
        for cat in _TEST_CATEGORIES:
            is_active = cat["id"] == self._current_category
            cat_name = cat.get("name") or t(cat.get("name_key", ""))

            # 使用 CTkButton + command 实现分类标签。
            # 之前用 CTkFrame + bind("<Button-1>") 的方式，点击事件会被 CTkFrame 内部 canvas
            # 拦截，导致 on_click 回调不触发（表现为标签"点不动"）。CTkButton 的 command 可靠。
            tab_btn = ctk.CTkButton(
                tab_container,
                text=f"{cat['icon']}  {cat_name}",
                width=180,   # 固定宽度：bold 加粗不改变宽度，避免标签换行触发 _top_frame 重排 → 内容区级联重布局
                height=38,
                corner_radius=20,
                fg_color=ACCENT if is_active else "#E8EAF0",
                hover_color=ACCENT_END if is_active else "#D5D8E0",
                text_color="white" if is_active else TEXT_SECONDARY,
                font=ctk.CTkFont(size=13, weight="bold" if is_active else "normal", family=FONT_UI),
                anchor="center",
                command=lambda c=cat["id"]: self._switch_category(c),
            )
            tab_btn.pack(side="left", padx=(0, 8))

            self._tab_buttons[cat["id"]] = tab_btn

        self._tab_container = tab_container

        # ═══ 设置区域容器（设备选择 + 日志目录） ═══
        self._settings_frame = ctk.CTkFrame(self._top_frame, fg_color="transparent")
        self._settings_frame.pack(fill="x", padx=24, pady=(0, 8))

        # 设备选择栏
        self._device_bar = ctk.CTkFrame(self._settings_frame, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        self._device_bar.pack(fill="x", pady=(0, 8))

        device_inner = ctk.CTkFrame(self._device_bar, fg_color="transparent")
        device_inner.pack(fill="x", padx=12)

        ctk.CTkLabel(device_inner, text=t("ext.target_device"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left", padx=(4, 12))

        self._device_list_frame = ctk.CTkFrame(device_inner, fg_color="transparent")
        self._device_list_frame.pack(side="left", fill="x", expand=True)

        self._device_hint = ctk.CTkLabel(self._device_list_frame, text=t("ext.detecting"),
                                         font=ctk.CTkFont(size=12, family=FONT_UI),
                                         text_color=TEXT_LIGHT)
        self._device_hint.pack(side="left")

        ctk.CTkButton(device_inner, text=t("ext.select_all"), width=50, height=28,
                      fg_color="#E8EAF0", text_color=TEXT_SECONDARY, hover_color="#D5D8E0",
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._select_all_devices).pack(side="right", padx=(8, 0))

        ctk.CTkButton(device_inner, text=t("ext.refresh"), width=50, height=28,
                      fg_color="#E8EAF0", text_color=TEXT_SECONDARY, hover_color="#D5D8E0",
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._refresh_devices).pack(side="right")

        # ═══ 内容区域（每个分类一个常驻 CTkScrollableFrame，叠加在内容区，切换仅 lift）═══
        self._category_scrolls = {}   # category_id -> 该分类常驻滚动容器（已 grid 叠加）
        self._build_gen = 0           # 构建代序号

        self._build_content()
        # 优化：立即刷新设备列表，不使用延迟
        self._refresh_devices()
        # 后台预热其余分类，使首次点击标签即时显示
        self.after(300, self._warm_other_categories)
        # 锁定顶部高度：防止 coming_soon 分类隐藏 settings 时 _content_area 尺寸变化
        # 触发所有分类滚动容器级联重布局（切换卡顿）。
        self.after(100, self._lock_top_height)

    # ═══ 日志目录 ═══

    def _get_log_dir(self):
        """获取日志目录 - 保存在脚本所在的文件夹"""
        return self._script_dir

    def _choose_save_dir(self, test_id):
        """弹出目录选择器,设置测试结果的保存路径"""
        state = self._test_states.get(test_id)
        if not state or "save_dir_entry" not in state:
            return
        d = filedialog.askdirectory(parent=self)
        if d:
            entry = state["save_dir_entry"]
            entry.delete(0, "end")
            entry.insert(0, os.path.normpath(d))

    def _resolve_save_base(self, test_id, default_base):
        """返回本次运行的输出基目录: 用户已选且有则用自定义,否则回退默认"""
        custom = self._test_states.get(test_id, {}).get("custom_save_dir", "")
        if custom and os.path.isdir(custom):
            return custom
        return default_base

    # ═══ 设备管理 ═══

    def _select_all_devices(self):
        if len(self._selected_devices) == len(self._devices):
            self._selected_devices.clear()
        else:
            self._selected_devices = {d['serial'] for d in self._devices}
        self._update_device_checkboxes()

    def _update_device_checkboxes(self):
        for serial, checkbox in self._device_checkboxes.items():
            checkbox.select() if serial in self._selected_devices else checkbox.deselect()

    def _refresh_devices(self):
        if self._device_refreshing:
            return
        self._device_refreshing = True

        def task():
            devices = []
            try:
                devices = ADBManager.list_devices()
            except Exception:
                pass
            if not ui_thread.post(self, lambda d=devices: self._update_device_list(d)):
                self._device_refreshing = False
        threading.Thread(target=task, daemon=True).start()

    def on_show(self):
        """页面切换到前台时自动刷新设备列表 (避免预加载时设备未就绪导致一直显示无设备)"""
        try:
            self._refresh_devices()
        except Exception:
            pass

    def _update_device_list(self, devices):
        self._device_refreshing = False
        # 设备集合没变化时只同步勾选状态，不重建控件：
        # 重建 CTkCheckBox 每个约 15~30ms，每次切页都重建会明显拖慢切换。
        key = tuple((d.get('serial'), d.get('state')) for d in devices)
        if key == self._device_key and self._device_checkboxes:
            self._devices = devices
            self._update_device_checkboxes()
            return
        self._device_key = key

        for w in self._device_list_frame.winfo_children():
            w.destroy()
        self._devices = devices
        self._device_checkboxes = {}

        if not devices:
            self._device_hint = ctk.CTkLabel(self._device_list_frame, text=t("ext.no_device"),
                                             font=ctk.CTkFont(size=12, family=FONT_UI),
                                             text_color=TEXT_LIGHT)
            self._device_hint.pack(side="left")
            return

        for dev in devices:
            serial = dev['serial']
            name = dev.get('build_name') or dev.get('model', '')
            label = f"{serial} ({name})"

            var = ctk.StringVar(value="on" if serial in self._selected_devices else "off")

            cb = ctk.CTkCheckBox(
                self._device_list_frame, text=label, variable=var,
                onvalue="on", offvalue="off",
                font=ctk.CTkFont(size=12, family=FONT_UI),
                text_color=TEXT_PRIMARY,
                fg_color=ACCENT, hover_color=ACCENT_END,
                command=lambda s=serial: self._on_device_toggle(s)
            )
            cb.pack(side="left", padx=(0, 16))
            self._device_checkboxes[serial] = cb

            if serial not in self._selected_devices:
                self._selected_devices.add(serial)
                cb.select()

    def _on_device_toggle(self, serial):
        if serial in self._selected_devices:
            self._selected_devices.discard(serial)
        else:
            self._selected_devices.add(serial)

    # ═══ 投屏控制 (测试期间自动关闭/恢复) ═══

    def _get_workspace_page(self):
        """获取工作台页面的投屏控制器"""
        try:
            root = self.winfo_toplevel()
            if hasattr(root, '_pages'):
                return root._pages.get("workspace")
        except Exception:
            pass
        return None

    def _stop_mirror_for_test(self, serial):
        """测试开始前停止指定设备的投屏"""
        workspace = self._get_workspace_page()
        if not workspace or not hasattr(workspace, '_scrcpy_controller'):
            return
        ctrl = workspace._scrcpy_controller
        if ctrl.is_active and ctrl._serial == serial:
            ctrl.stop()
            # 标记防止刷新时自动恢复投屏
            workspace._prevent_auto_mirror = True
            # 更新工作台页面的投屏按钮状态
            if hasattr(workspace, '_btn_start_mirror'):
                workspace._btn_start_mirror.configure(
                    state="normal",
                    text=t("ws.mirror.start"),
                    fg_color=ACCENT,
                    hover_color=ACCENT_END,
                )
            if hasattr(workspace, '_mirror_status'):
                workspace._mirror_status.configure(
                    text="[TestPilot] 投屏已暂停 (测试中)",
                    text_color=YELLOW)
            return True
        return False

    def _restore_mirror_after_test(self, serial):
        """测试结束后恢复指定设备的投屏"""
        workspace = self._get_workspace_page()
        if not workspace or not hasattr(workspace, '_scrcpy_controller'):
            return
        ctrl = workspace._scrcpy_controller
        # 清除防止自动恢复的标记
        workspace._prevent_auto_mirror = False
        if not ctrl.is_active and hasattr(workspace, '_start_mirror'):
            # 延迟恢复投屏，确保测试完全结束
            workspace.after(1000, workspace._start_mirror)

    # ═══ 分类切换 ═══

    def _switch_category(self, category_id):
        if self._current_category == category_id:
            return

        # 更新按钮状态：只重绘"旧选中 + 新选中"两个标签，避免每次切换重绘全部标签
        old_cat = self._current_category
        for cat_id in (old_cat, category_id):
            tab_btn = self._tab_buttons.get(cat_id)
            if tab_btn is None:
                continue
            is_active = (cat_id == category_id)
            tab_btn.configure(
                fg_color=ACCENT if is_active else "#E8EAF0",
                hover_color=ACCENT_END if is_active else "#D5D8E0",
                text_color="white" if is_active else TEXT_SECONDARY,
                font=ctk.CTkFont(size=13, weight="bold" if is_active else "normal", family=FONT_UI),
            )
        self._current_category = category_id

        # 切换设置区域显示：仅当 coming_soon 状态真正变化时才 pack/pack_forget，
        # 避免每次切换都触发 _top_frame 重排（进而级联触发所有分类滚动容器重新布局）。
        category = next((c for c in _TEST_CATEGORIES if c["id"] == category_id), None)
        target_visible = not (category and category.get("coming_soon"))
        if getattr(self, "_settings_visible", True) != target_visible:
            if target_visible:
                self._settings_frame.pack(fill="x", padx=24, pady=(0, 8), after=self._tab_container)
            else:
                self._settings_frame.pack_forget()
            self._settings_visible = target_visible

        self._build_content()

    # ═══ 内容构建 ═══

    def _build_content(self):
        cat_id = self._current_category
        category = next((c for c in _TEST_CATEGORIES if c["id"] == cat_id), None)
        if not category:
            return
        self._build_gen += 1

        # 确保该分类的常驻滚动容器已构建（首次才构建；此后直接复用）
        scroll = self._category_scrolls.get(cat_id)
        if scroll is None:
            scroll = self._make_category_frame(category)
            self._category_scrolls[cat_id] = scroll
        # 提升到最前：仅改 z-order，不增删控件、不触发滚动容器重排、不触发 CTkTextbox 重映射
        try:
            scroll.lift()
        except Exception:
            pass

    def _make_category_frame(self, category):
        """为该分类创建一个常驻 CTkScrollableFrame 并构建其内容，返回该滚动容器。
        所有分类滚动容器 grid 叠加在 _content_area 同一格 (0,0)，切换仅靠 lift 置顶。"""
        scroll = ctk.CTkScrollableFrame(self._content_area, fg_color="transparent",
                                        scrollbar_button_color="#D1D5DB",
                                        scrollbar_button_hover_color="#9CA3AF")
        frame = ctk.CTkFrame(scroll, fg_color="transparent")
        if category.get("coming_soon"):
            self._build_coming_soon(frame)
        else:
            self._build_test_list(frame, category["tests"])
        frame.pack(fill="both", expand=True, padx=24)
        # 常驻叠加：所有分类滚动容器同占 (0,0)，当前显示的靠 lift 置顶
        scroll.grid(row=0, column=0, sticky="nsew")
        return scroll

    def _warm_other_categories(self):
        """后台逐个构建其余分类的常驻滚动容器（叠加），使首次点击标签即时显示。
        常驻容器会自动参与布局绘制，无需额外预热；任一步异常都被吞掉，不影响功能。"""
        pending = [c for c in _TEST_CATEGORIES if c["id"] not in self._category_scrolls]
        if not pending:
            return
        cat = pending[0]
        try:
            if self.winfo_exists() and self._content_area.winfo_exists():
                scroll = self._make_category_frame(cat)
                self._category_scrolls[cat["id"]] = scroll
                # 预热构建可能把新容器叠到最前，确保当前分类保持置顶
                current = self._category_scrolls.get(self._current_category)
                if current is not None:
                    current.lift()
        except Exception:
            pass
        if len(pending) > 1:
            self.after(200, self._warm_other_categories)

    def _lock_top_height(self):
        """锁定顶部区域最小高度为初始（settings 显示）高度。
        使 coming_soon 分类隐藏 settings 时 _top_frame 高度不变，
        从而 _content_area 尺寸稳定，避免所有分类滚动容器级联重布局。"""
        try:
            if self.winfo_exists() and self._top_frame.winfo_exists():
                h = self._top_frame.winfo_reqheight()
                if h > 0:
                    self.grid_rowconfigure(0, minsize=h)
        except Exception:
            pass

    def _build_coming_soon(self, parent):
        frame = ctk.CTkFrame(parent, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        frame.pack(fill="x")

        center = ctk.CTkFrame(frame, fg_color="transparent")
        center.pack(expand=True, pady=60)

        ctk.CTkLabel(center, text="🔜", font=ctk.CTkFont(size=48, family=FONT_UI)).pack()
        ctk.CTkLabel(center, text=t("ext.coming_soon"),
                     font=ctk.CTkFont(size=20, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(pady=(12, 6))
        ctk.CTkLabel(center, text=t("ext.coming_msg"),
                     font=ctk.CTkFont(size=13, family=FONT_UI),
                     text_color=TEXT_LIGHT).pack()

    def _build_test_list(self, parent, tests):
        for i, test_config in enumerate(tests):
            self._build_test_card(parent, test_config, row=i)

    def _build_test_card(self, parent, config, row):
        test_id = config["id"]

        if test_id not in self._test_states:
            self._test_states[test_id] = {}
        state = self._test_states[test_id]
        state.setdefault("running_devices", set())
        state.setdefault("cancelled", False)
        state.setdefault("logcat_procs", {})
        state.setdefault("processes", {})

        card = ctk.CTkFrame(parent, fg_color=CARD_BG, corner_radius=RADIUS_LG,
                            border_width=1, border_color="#E5E7EB")
        card.pack(fill="x", pady=(0, 14))

        # 标题
        title_frame = ctk.CTkFrame(card, fg_color="transparent")
        title_frame.pack(fill="x", padx=20, pady=(16, 6))

        ctk.CTkLabel(title_frame, text="📷", font=ctk.CTkFont(size=18, family="Times New Roman")).pack(side="left", padx=(0, 8))
        ctk.CTkLabel(title_frame, text=t(config["title"]),
                     font=ctk.CTkFont(size=15, weight="bold", family="Times New Roman"),
                     text_color=TEXT_PRIMARY).pack(side="left")

        subtitle_tag = ctk.CTkFrame(title_frame, fg_color="#EEF2FF", corner_radius=12)
        subtitle_tag.pack(side="left", padx=(12, 0))
        ctk.CTkLabel(subtitle_tag, text=t(config["subtitle"]),
                     font=ctk.CTkFont(size=11, family="Times New Roman"),
                     text_color=ACCENT).pack(padx=12, pady=4)

        # 自动化测试标记
        if config.get("auto_lost"):
            auto_tag = ctk.CTkFrame(title_frame, fg_color="#DCFCE7", corner_radius=12)
            auto_tag.pack(side="left", padx=(8, 0))
            ctk.CTkLabel(auto_tag, text=t("ext.auto_test_tag"),
                         font=ctk.CTkFont(size=12, family="Times New Roman"),
                         text_color="#16A34A").pack(padx=12, pady=4)

        # 测试用例链接
        if config.get("test_case_url"):
            import webbrowser
            test_case_tag = ctk.CTkFrame(title_frame, fg_color="#FEF3C7", corner_radius=12, cursor="hand2")
            test_case_tag.pack(side="left", padx=(8, 0))
            test_case_label = ctk.CTkLabel(test_case_tag, text=t("ext.test_case_link"),
                         font=ctk.CTkFont(size=12, family="Times New Roman"),
                         text_color="#D97706", cursor="hand2")
            test_case_label.pack(padx=12, pady=4)
            def _open_test_case(url=config["test_case_url"]):
                webbrowser.open(url)
            test_case_tag.bind("<Button-1>", lambda e: _open_test_case())
            test_case_label.bind("<Button-1>", lambda e: _open_test_case())

        # BGS 版本支持链接
        if config.get("bgs_support_url"):
            import webbrowser
            bgs_tag = ctk.CTkFrame(title_frame, fg_color="#E0E7FF", corner_radius=12, cursor="hand2")
            bgs_tag.pack(side="left", padx=(8, 0))
            bgs_label = ctk.CTkLabel(bgs_tag, text=t("ext.bgs_support_link"),
                         font=ctk.CTkFont(size=12, family="Times New Roman"),
                         text_color="#4338CA", cursor="hand2")
            bgs_label.pack(padx=12, pady=4)
            def _open_bgs_support(url=config["bgs_support_url"]):
                webbrowser.open(url)
            bgs_tag.bind("<Button-1>", lambda e: _open_bgs_support())
            bgs_label.bind("<Button-1>", lambda e: _open_bgs_support())

        # 可点击提示
        if config.get("test_case_url") or config.get("bgs_support_url"):
            click_hint = ctk.CTkLabel(title_frame, text=t("ext.clickable_hint"),
                         font=ctk.CTkFont(size=12, weight="bold", family="Times New Roman"),
                         text_color="#6B7280")
            click_hint.pack(side="left", padx=(8, 0))

        # 分隔线
        ctk.CTkFrame(card, height=1, fg_color="#F3F4F6").pack(fill="x", padx=20, pady=(8, 0))

        # 说明
        ctk.CTkLabel(card, text=t(config["description"]),
                     font=ctk.CTkFont(size=11, family="Times New Roman"),
                     text_color=TEXT_SECONDARY, justify="left", anchor="w"
                     ).pack(fill="x", padx=20, pady=(10, 0))

        # 脚本信息
        script_frame = ctk.CTkFrame(card, fg_color="#F9FAFB", corner_radius=8)
        script_frame.pack(fill="x", padx=20, pady=(10, 0))
        script_inner = ctk.CTkFrame(script_frame, fg_color="transparent")
        script_inner.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(script_inner, text="📁", font=ctk.CTkFont(size=12, family="Times New Roman")).pack(side="left")
        script_label = ctk.CTkLabel(script_inner, text=f"  {config['script']}",
                     font=ctk.CTkFont(size=11, family="Times New Roman"),
                     text_color=TEXT_SECONDARY)
        script_label.pack(side="left")
        state["script_label"] = script_label

        # 保存路径选择 (仅 空闲内存/轻载/重载 测试)
        if config["script"].startswith("Overload Test/"):
            save_frame = ctk.CTkFrame(card, fg_color="#F9FAFB", corner_radius=8)
            save_frame.pack(fill="x", padx=20, pady=(8, 0))
            save_inner = ctk.CTkFrame(save_frame, fg_color="transparent")
            save_inner.pack(fill="x", padx=12, pady=6)
            ctk.CTkLabel(save_inner, text="💾", font=ctk.CTkFont(size=12, family="Times New Roman")).pack(side="left")
            ctk.CTkLabel(save_inner, text=t("ext.save_path_label"),
                         font=ctk.CTkFont(size=11, family=FONT_UI),
                         text_color=TEXT_SECONDARY).pack(side="left", padx=(4, 8))
            btn_browse = ctk.CTkButton(save_inner, text=t("ext.save_path_browse"), width=72, height=28,
                         fg_color="#E8EAF0", text_color=TEXT_SECONDARY, hover_color="#D5D8E0",
                         font=ctk.CTkFont(size=11, family=FONT_UI),
                         command=lambda: self._choose_save_dir(test_id))
            btn_browse.pack(side="right")
            save_entry = ctk.CTkEntry(save_inner, height=30,
                         font=ctk.CTkFont(size=11, family=FONT_MONO),
                         fg_color="white", text_color=TEXT_PRIMARY,
                         border_color="#D1D5DB", border_width=1, corner_radius=8,
                         placeholder_text=t("ext.save_path_placeholder"))
            save_entry.pack(side="right", fill="x", expand=True, padx=(0, 8))
            state["save_dir_entry"] = save_entry

        # 参数设置
        if config.get("params"):
            params_outer = ctk.CTkFrame(card, fg_color="#FAFBFF", corner_radius=RADIUS_MD,
                                        border_width=1, border_color="#E8ECFF")
            params_outer.pack(fill="x", padx=20, pady=(12, 0))

            ctk.CTkLabel(params_outer, text=t("ext.param_title"),
                         font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                         text_color=ACCENT).pack(padx=16, pady=(10, 6), anchor="w")

            inputs_frame = ctk.CTkFrame(params_outer, fg_color="transparent")
            inputs_frame.pack(fill="x", padx=16, pady=(0, 12))

            param_entries = {}
            num_params = len(config["params"])
            cols = min(3, num_params)

            for idx, param in enumerate(config["params"]):
                row_idx = idx // cols
                col_idx = idx % cols
                param_item = ctk.CTkFrame(inputs_frame, fg_color="transparent")
                param_item.grid(row=row_idx, column=col_idx, padx=8, pady=4, sticky="n")
                inputs_frame.grid_columnconfigure(col_idx, weight=1)
                ctk.CTkLabel(param_item, text=t(param["label"]),
                             font=ctk.CTkFont(size=11, family=FONT_UI),
                             text_color=TEXT_SECONDARY).pack(anchor="center", pady=(0, 4))
                if param.get("type") == "combo":
                    # 为 BGS 版本选择器添加脚本路径更新回调
                    def _on_combo_change(value, _test_id=test_id, _param_name=param["name"], _config=config):
                        if _param_name == "BGS_VERSION" and "script_label" in self._test_states.get(_test_id, {}):
                            import re
                            new_script = re.sub(r'bgs\d+\.\d+', f'bgs{value}', _config["script"])
                            self._test_states[_test_id]["script_label"].configure(text=f"  {new_script}")
                    
                    combo = ctk.CTkComboBox(
                        param_item, width=110, height=32,
                        values=param.get("options", []),
                        command=_on_combo_change,
                        font=ctk.CTkFont(size=12, family=FONT_MONO),
                        fg_color="white", button_color="#B0B5C0",
                        button_hover_color="#8890A0",
                        dropdown_fg_color="white",
                        dropdown_hover_color="#EEF0F5",
                        dropdown_text_color=TEXT_PRIMARY,
                        text_color=TEXT_PRIMARY,
                        border_color="#D1D5DB", border_width=1,
                        corner_radius=8,
                        state="readonly")
                    combo.set(param["default"])
                    combo.pack(anchor="center")
                    param_entries[param["name"]] = combo
                else:
                    entry = ctk.CTkEntry(param_item, width=90, height=30,
                                         font=ctk.CTkFont(size=12, family=FONT_MONO),
                                         fg_color="white", text_color=TEXT_PRIMARY,
                                         border_color="#D1D5DB", border_width=1, corner_radius=8)
                    entry.insert(0, param["default"])
                    entry.pack(anchor="center")
                    param_entries[param["name"]] = entry

            state["param_entries"] = param_entries

        # 终端输出
        terminal_outer = ctk.CTkFrame(card, fg_color="#1E1E1E", corner_radius=RADIUS_MD)
        terminal_outer.pack(fill="x", padx=20, pady=(12, 0))

        terminal_header = ctk.CTkFrame(terminal_outer, fg_color="#2D2D2D", corner_radius=RADIUS_MD)
        terminal_header.pack(fill="x", padx=1, pady=(1, 0))
        ctk.CTkLabel(terminal_header, text=t("ext.log_title"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color="#9CA3AF").pack(padx=12, pady=5, anchor="w")

        terminal = ctk.CTkTextbox(terminal_outer, fg_color="#1E1E1E", text_color="#D4D4D4",
                                  font=ctk.CTkFont(size=11, family=FONT_MONO),
                                  height=200, wrap="word", corner_radius=0)
        terminal.pack(fill="x", padx=4, pady=(0, 4))
        terminal.insert("0.0", t("ext.wait_test") + "\n")
        terminal.configure(state="disabled")
        state["terminal"] = terminal

        # 控制区域
        ctrl_frame = ctk.CTkFrame(card, fg_color="transparent")
        ctrl_frame.pack(fill="x", padx=20, pady=(12, 16))

        status_label = ctk.CTkLabel(ctrl_frame, text=t("ext.ready"),
                                    font=ctk.CTkFont(size=12, family=FONT_UI),
                                    text_color=TEXT_SECONDARY)
        status_label.pack(side="left")
        state["status_label"] = status_label

        btn_frame = ctk.CTkFrame(ctrl_frame, fg_color="transparent")
        btn_frame.pack(side="right")

        # 禁用.bat 按钮 (仅空闲内存测试显示)
        if test_id == "free_memory":
            btn_disable = ctk.CTkButton(
                btn_frame, text=t("ext.run_disable_bat"), width=110, height=36,
                fg_color="#E8EAF0", text_color=TEXT_SECONDARY, hover_color="#D5D8E0",
                font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                corner_radius=10,
                command=lambda: self._run_disable_bat(test_id)
            )
            btn_disable.pack(side="right", padx=(0, 8))
            state["btn_disable"] = btn_disable

        btn_stop = ctk.CTkButton(
            btn_frame, text=t("ext.stop_test"), width=90, height=36,
            fg_color="#FEE2E2", text_color=RED, hover_color="#FECACA",
            font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
            corner_radius=10,
            command=lambda: self._stop_test(test_id)
        )
        btn_stop.pack(side="right", padx=(0, 8))
        state["btn_stop"] = btn_stop

        btn_start = ctk.CTkButton(
            btn_frame, text=t("ext.start_test"), width=120, height=36,
            fg_color=ACCENT, hover_color=ACCENT_END,
            font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
            corner_radius=10,
            command=lambda: self._start_test(test_id)
        )
        btn_start.pack(side="right")
        state["btn_start"] = btn_start

    # ═══ 执行禁用.bat ═══

    def _run_disable_bat(self, test_id):
        """执行禁用.bat文件 (在后台线程中运行，避免阻塞UI)
        
        多设备时通过 Python 逐个执行 adb -s <serial> 命令，
        避免禁用.bat 无法指定设备导致 "more than one device/emulator" 错误。
        """
        state = self._test_states.get(test_id)
        if not state:
            return

        # 禁用按钮防止重复点击
        btn = state.get("btn_disable")
        if btn:
            btn.configure(state="disabled", text=t("ext.running_bat"))

        # 获取 adb 路径
        adb_path = os.path.join(self._script_dir, "..", "Tools",
                                "scrcpy-win64-v2.6.1 1", "scrcpy-win64-v2.6.1", "adb.exe")
        if not os.path.exists(adb_path):
            adb_path = "adb"

        # 需要禁用的包名列表 (与 free_memory.py 保持一致)
        disable_packages = [
            "com.motorola.android.settings.modemdebug",
            "com.qualcomm.qti.modemtestmode",
            "com.motorola.dfpoints.android",
            "com.motorola.nfwlocationattribution",
            "com.motorola.imsconfigtest",
            "com.motorola.bug2go",
            "com.motorola.tools.batterytracer",
            "com.motorola.survey",
            "com.motorola.moto.demo",
            "com.motorola.iqdataupload",
            "com.motorola.iplog",
            "com.motorola.dfconnect.android",
            "com.motorola.emporium",
        ]
        force_stop_packages = [
            "com.motorola.imsconfigtest",
            "com.motorola.bug2go",
            "com.motorola.tools.batterytracer",
            "com.motorola.survey",
            "com.motorola.moto.demo",
            "com.motorola.iqdataupload",
            "com.motorola.iplog",
            "com.motorola.dfconnect.android",
            "com.motorola.emporium",
            "com.motorola.dfpoints.android",
            "com.qualcomm.qti.modemtestmode",
            "com.motorola.android.settings.modemdebug",
        ]

        selected = list(self._selected_devices)
        self._append_log(test_id, f"[INFO] Running disable commands for {len(selected)} device(s): {', '.join(selected)}")
        self._append_log(test_id, "")

        import threading
        import time

        def _adb_step(serial, args, desc, timeout=30):
            """执行一条 adb 命令并记录结果 (用于禁用前置步骤)"""
            self.after(0, lambda s=serial, d=desc: self._append_log(test_id, f"  [{s}] {d} ..."))
            try:
                result = subprocess.run(
                    [adb_path, "-s", serial] + args,
                    capture_output=True, text=True, timeout=timeout,
                    encoding="utf-8", errors="replace"
                )
                output = (result.stdout or "").strip()
                status = "OK" if result.returncode == 0 else f"code={result.returncode}"
                self.after(0, lambda s=serial, d=desc, tstat=status, o=output:
                            self._append_log(test_id, f"  [{s}] {d} -> {tstat}" + (f" ({o})" if o else "")))
            except Exception as e:
                self.after(0, lambda s=serial, d=desc, e=e:
                            self._append_log(test_id, f"  [{s}] {d} -> ERROR: {e}"))

        def _worker():
            try:
                for serial in selected:
                    # ── 禁用前置: root -> 关闭相机后台进程属性 -> 重启 -> 等待上线 -> root ──
                    self.after(0, lambda s=serial: self._append_log(test_id, f"--- [{s}] pre-steps (setprop + reboot) ---"))
                    _adb_step(serial, ["root"], "adb root")
                    _adb_step(serial, ["shell", "setprop", "persist.sys.cam_bgs_process_enabled", "false"],
                              "setprop persist.sys.cam_bgs_process_enabled false")
                    _adb_step(serial, ["reboot"], "adb reboot")
                    # 重启后设备会短暂离线,稍等再等待上线
                    time.sleep(8)
                    self.after(0, lambda s=serial: self._append_log(test_id, f"  [{s}] wait-for-device ..."))
                    try:
                        subprocess.run([adb_path, "-s", serial, "wait-for-device"], timeout=300)
                        self.after(0, lambda s=serial: self._append_log(test_id, f"  [{s}] wait-for-device -> OK"))
                    except Exception as e:
                        self.after(0, lambda s=serial, e=e: self._append_log(test_id, f"  [{s}] wait-for-device -> ERROR: {e}"))
                    # 重启后 adbd 恢复默认权限,重新获取 root
                    _adb_step(serial, ["root"], "adb root")
                    time.sleep(2)
                    self.after(0, lambda s=serial: self._append_log(test_id, f"--- [{s}] pm disable ---"))
                    for pkg in disable_packages:
                        try:
                            result = subprocess.run(
                                [adb_path, "-s", serial, "shell", "pm", "disable", pkg],
                                capture_output=True, text=True, timeout=15,
                                encoding="utf-8", errors="replace"
                            )
                            output = (result.stdout or "").strip()
                            status = "OK" if result.returncode == 0 else f"code={result.returncode}"
                            detail = f" ({output})" if output else ""
                            self.after(0, lambda s=serial, p=pkg, st=status, d=detail:
                                        self._append_log(test_id, f"  [{s}] pm disable {p} -> {st}{d}"))
                        except Exception as e:
                            self.after(0, lambda s=serial, p=pkg, e=e:
                                        self._append_log(test_id, f"  [{s}] pm disable {p} -> ERROR: {e}"))
                    self.after(0, lambda s=serial: self._append_log(test_id, f"--- [{s}] am force-stop ---"))
                    for pkg in force_stop_packages:
                        try:
                            result = subprocess.run(
                                [adb_path, "-s", serial, "shell", "am", "force-stop", pkg],
                                capture_output=True, text=True, timeout=15,
                                encoding="utf-8", errors="replace"
                            )
                            output = (result.stdout or "").strip()
                            status = "OK" if result.returncode == 0 else f"code={result.returncode}"
                            detail = f" ({output})" if output else ""
                            self.after(0, lambda s=serial, p=pkg, st=status, d=detail:
                                        self._append_log(test_id, f"  [{s}] am force-stop {p} -> {st}{d}"))
                        except Exception as e:
                            self.after(0, lambda s=serial, p=pkg, e=e:
                                        self._append_log(test_id, f"  [{s}] am force-stop {p} -> ERROR: {e}"))
                    self.after(0, lambda s=serial: self._append_log(test_id, f"[{s}] All done.\n"))
                self.after(0, lambda: self._append_log(test_id, "[OK] All devices disable completed."))
            except Exception as e:
                self.after(0, lambda: self._append_log(test_id, f"[ERROR] Failed to run disable: {e}"))
            finally:
                if btn:
                    self.after(0, lambda: btn.configure(state="normal", text=t("ext.done_bat")))

        threading.Thread(target=_worker, daemon=True).start()

    # ═══ 终端日志 ═══

    def _append_log(self, test_id, text):
        state = self._test_states.get(test_id)
        if not state or "terminal" not in state:
            return
        terminal = state["terminal"]
        terminal.configure(state="normal")
        terminal.insert("end", text + "\n")
        terminal.see("end")
        terminal.configure(state="disabled")

    def _clear_log(self, test_id):
        state = self._test_states.get(test_id)
        if not state or "terminal" not in state:
            return
        terminal = state["terminal"]
        terminal.configure(state="normal")
        terminal.delete("0.0", "end")
        terminal.configure(state="disabled")

    # ═══ 测试执行 ═══

    def _start_test(self, test_id):
        if not self._selected_devices:
            self._test_states[test_id]["status_label"].configure(
                text=t("ext.select_device"), text_color=RED)
            return

        state = self._test_states[test_id]

        config = None
        for cat in _TEST_CATEGORIES:
            for tc in cat.get("tests", []):
                if tc["id"] == test_id:
                    config = tc
                    break
            if config:
                break

        if not config:
            return

        # Shell 脚本需要 Git Bash，Python 脚本需要 Python
        if config.get("shell_script"):
            if not _check_bash():
                return
        elif not _check_python():
            return

        # 动态解析脚本路径 (根据选择的 BGS 版本)
        script_rel = config["script"]
        if config.get("bgs_version_selectable") and "param_entries" in state:
            bgs_ver_entry = state["param_entries"].get("BGS_VERSION")
            if bgs_ver_entry:
                selected_ver = bgs_ver_entry.get() if hasattr(bgs_ver_entry, 'get') else str(bgs_ver_entry)
                # 替换脚本路径中的 bgs 版本: bgs3.0 -> bgs{selected_ver}
                import re
                script_rel = re.sub(r'bgs\d+\.\d+', f'bgs{selected_ver}', script_rel)
        
        script_path = os.path.join(self._script_dir, script_rel)
        if not os.path.exists(script_path):
            state["status_label"].configure(text=t("ext.script_missing"), text_color=RED)
            return

        running_devices = state.get("running_devices", set())
        new_devices = [s for s in self._selected_devices if s not in running_devices]

        if not new_devices:
            state["status_label"].configure(text=t("ext.device_running"), text_color=YELLOW)
            return

        # ── 重载测试前置检查: 验证 APK 是否安装 ──
        if config.get("pre_check") == "overload":
            self._append_log(test_id, t("ext.overload_check_start"))
            for serial in new_devices:
                try:
                    ok, installed_raw = ADBManager.run_command(serial, "pm list packages")
                    installed = set(
                        line.replace("package:", "").strip()
                        for line in (installed_raw or "").splitlines() if line.strip()
                    ) if ok else set()
                    # 所有重载应用包名
                    required = {
                        "com.ss.android.article.lite", "com.youku.phone", "com.ss.android.ugc.aweme",
                        "com.kugou.android", "com.hunantv.imgo.activity", "tv.danmaku.bili",
                        "air.tv.douyu.android", "com.sina.weibo", "com.netease.cloudmusic",
                        "com.autonavi.minimap", "com.tencent.qqlive", "com.duowan.kiwi",
                        "com.dragon.read", "com.tencent.android.qqdownloader", "com.UCMobile",
                        "com.Qunar", "com.mt.mtxx.mtxx", "com.eastmoney.android.berlin",
                        "com.sdu.didi.psnger", "ctrip.android.view", "com.dianping.v1",
                        "cn.damai", "com.youdao.dict", "com.baidu.BaiduMap",
                        "com.tencent.mtt", "com.taobao.taobao", "com.jingdong.app.mall",
                    }
                    missing = sorted(required - installed)
                    if missing:
                        self._append_log(test_id, t("ext.overload_missing_apps").format(s=serial))
                        for p in missing:
                            self._append_log(test_id, f"  - {p}")
                        self._append_log(test_id, t("ext.overload_warn_continue"))
                    else:
                        self._append_log(test_id, t("ext.overload_all_installed").format(s=serial))
                except Exception as e:
                    self._append_log(test_id, t("ext.overload_check_fail").format(e=e))
            self._append_log(test_id, "")

        # ── 重载/轻载测试前置提醒: 关闭投屏弹窗 ──
        if test_id in ("overload_test", "noneload_test"):
            mirror_warn_msg = (
                "⚠️ 测试前准备提示\n\n"
                "在测试前请手动关闭主界面的投屏功能，\n"
                "若不关闭投屏会影响测试结果。\n\n"
                "测试开始前，请检查程序与设备的连接状态，\n"
                "确认无卡顿现象；若连接出现卡顿，\n"
                "需重新建立连接后再执行测试。\n\n"
                "📌 本测试需要 Git Bash 环境支持：\n"
                "   请确认已安装 Git for Windows，\n"
                "   下载地址：https://git-scm.com/download/win\n\n"
                "请确认以上事项后，点击确定继续。"
            )
            confirmed = messagebox.askyesno(
                "投屏提醒",
                mirror_warn_msg,
                parent=self
            )
            if not confirmed:
                state["status_label"].configure(text=t("ext.ready"), text_color=TEXT_SECONDARY)
                return
            self._append_log(test_id, "[INFO] \u6295\u5c4f\u5df2\u5173\u95ed\uff0c\u5f00\u59cb\u6d4b\u8bd5")
            self._append_log(test_id, "")

        # ── 空闲内存获取前置提醒: 弹窗提示准备步骤 ──
        if config.get("pre_check") == "free_memory":
            remind_msg = (
                f"{t('ext.free_memory_remind_header')}\n\n"
                f"{t('ext.free_memory_step1')}\n"
                f"{t('ext.free_memory_step2')}\n\n"
                f"{t('ext.free_memory_step3')}\n"
                f"{t('ext.free_memory_step4')}\n"
                f"{t('ext.free_memory_step5')}\n\n"
                "测试开始前，请检查程序与设备的连接状态，\n"
                "确认无卡顿现象；若连接出现卡顿，\n"
                "需重新建立连接后再执行测试。\n\n"
                "📌 测试依赖 Python 运行环境，请先完成 Python 安装后再执行测试。\n\n"
                "请确认以上步骤已完成，\n"
                "点击确定后脚本将自动禁用多余进程并获取空闲内存。"
            )
            confirmed = messagebox.askyesno(
                t("ext.free_memory_title"),
                remind_msg,
                parent=self
            )
            if not confirmed:
                state["status_label"].configure(text=t("ext.ready"), text_color=TEXT_SECONDARY)
                return
            self._append_log(test_id, t("ext.free_memory_remind_header"))
            self._append_log(test_id, t("ext.free_memory_step1"))
            self._append_log(test_id, t("ext.free_memory_step2"))
            self._append_log(test_id, t("ext.free_memory_step3"))
            self._append_log(test_id, t("ext.free_memory_step4"))
            self._append_log(test_id, t("ext.free_memory_step5"))
            self._append_log(test_id, "")

        # ── Auto Lost Capture 前置提醒: 弹窗提示准备步骤 ──
        if config.get("pre_check") == "auto_lost":
            confirmed = messagebox.askyesno(
                t("ext.auto_lost_remind_title"),
                t("ext.auto_lost_remind_msg"),
                parent=self
            )
            if not confirmed:
                state["status_label"].configure(text=t("ext.ready"), text_color=TEXT_SECONDARY)
                return
            self._append_log(test_id, t("ext.auto_lost_remind_msg"))
            self._append_log(test_id, "")

        # ── Lost Photo 前置提醒: 弹窗提示准备步骤 ──
        if config.get("pre_check") == "lost_photo":
            confirmed = messagebox.askyesno(
                t("ext.lost_photo_title"),
                t("ext.lost_photo_remind"),
                parent=self
            )
            if not confirmed:
                state["status_label"].configure(text=t("ext.ready"), text_color=TEXT_SECONDARY)
                return
            self._append_log(test_id, t("ext.lost_photo_remind"))
            self._append_log(test_id, "")

            # ── Lost Photo 温度监控弹窗 ──
            temp_info_lines = []
            has_high_temp = False
            for serial in new_devices:
                try:
                    ok, output = ADBManager.run_command(serial, "dumpsys thermalservice")
                    if ok and output:
                        # 解析当前温度（区分 current 和 peak 段）
                        current_temps = []
                        section = None
                        import re as _re
                        temp_re = _re.compile(
                            r'Temperature\{mValue=([\d.\-]+),\s*mType=\d+,\s*mName=([^,]+)'
                        )
                        for line in output.splitlines():
                            stripped = line.strip()
                            low = stripped.lower()
                            if low.startswith("cached temperatures"):
                                section = "peak"
                                continue
                            if low.startswith("current temperatures"):
                                section = "current"
                                continue
                            if stripped.endswith(":") and "temperature" not in low:
                                section = None
                                continue
                            m = temp_re.search(stripped)
                            if not m:
                                continue
                            value, name = m.group(1), m.group(2).strip()
                            if "SKIN" not in name.upper():
                                continue
                            try:
                                temp_val = float(value)
                            except ValueError:
                                continue
                            if section == "current":
                                current_temps = [t for t in current_temps if t[0] != name]
                                current_temps.append((name, temp_val))

                        if current_temps:
                            skin_temp = current_temps[0][1]
                            if skin_temp >= 38.0:
                                temp_info_lines.append(f"⚠ {serial}: {skin_temp:.1f}℃ (温度偏高!)")
                                has_high_temp = True
                            else:
                                temp_info_lines.append(f"{serial}: {skin_temp:.1f}℃")
                        else:
                            temp_info_lines.append(f"{serial}: 未检测到 SKIN 温度")
                    else:
                        temp_info_lines.append(f"{serial}: 查询失败")
                except Exception as e:
                    temp_info_lines.append(f"{serial}: 查询异常 ({e})")

            temp_msg = t("ext.lost_photo_temp_check") + "\n\n" + "\n".join(temp_info_lines)
            if has_high_temp:
                temp_msg += "\n\n" + t("ext.lost_photo_temp_warning")
            confirmed = messagebox.askyesno(
                t("ext.lost_photo_title"),
                temp_msg,
                parent=self
            )
            if not confirmed:
                state["status_label"].configure(text=t("ext.ready"), text_color=TEXT_SECONDARY)
                return
            self._append_log(test_id, temp_msg)
            self._append_log(test_id, "")

        # ── Lost Photo APK 安装提醒弹窗 (ROW 版本) ──
        if config.get("apk_remind") == "lost_photo":
            confirmed = messagebox.askyesno(
                t("ext.lost_photo_title"),
                t("ext.apk_remind_lost_photo"),
                parent=self
            )
            if not confirmed:
                state["status_label"].configure(text=t("ext.ready"), text_color=TEXT_SECONDARY)
                return
            self._append_log(test_id, t("ext.apk_remind_lost_photo"))
            self._append_log(test_id, "")

        # ── APK 安装提醒弹窗 (重载/轻载) ──
        apk_remind = config.get("apk_remind")
        if apk_remind == "overload":
            confirmed = messagebox.askyesno(
                t("ext.overload_title"),
                t("ext.apk_remind_overload"),
                parent=self
            )
            if not confirmed:
                state["status_label"].configure(text=t("ext.ready"), text_color=TEXT_SECONDARY)
                return
            self._append_log(test_id, t("ext.apk_remind_overload"))
            self._append_log(test_id, "")
        elif apk_remind == "noneload":
            confirmed = messagebox.askyesno(
                t("ext.noneload_title"),
                t("ext.apk_remind_noneload"),
                parent=self
            )
            if not confirmed:
                state["status_label"].configure(text=t("ext.ready"), text_color=TEXT_SECONDARY)
                return
            self._append_log(test_id, t("ext.apk_remind_noneload"))
            self._append_log(test_id, "")

        # ── WiFi 连接提醒弹窗 (重载测试) ──
        wifi_remind = config.get("wifi_remind")
        if wifi_remind == "overload":
            confirmed = messagebox.askyesno(
                t("ext.overload_title"),
                t("ext.wifi_remind_overload"),
                parent=self
            )
            if not confirmed:
                state["status_label"].configure(text=t("ext.ready"), text_color=TEXT_SECONDARY)
                return
            self._append_log(test_id, t("ext.wifi_remind_overload"))
            self._append_log(test_id, "")

        if not running_devices:
            self._clear_log(test_id)
            self._append_log(test_id, t("ext.info_log_dir").format(d=self._get_log_dir()))

        self._append_log(test_id, t("ext.info_devices").format(n=len(new_devices), d=', '.join(new_devices)))
        self._append_log(test_id, t("ext.info_script").format(s=config['script']))
        self._append_log(test_id, "")

        # ── Lost Photo: 打开温度监控 ──
        if test_id == "lost_photo":
            try:
                temp_dialog = TempMonitorDialog(self.winfo_toplevel())
                state["temp_dialog"] = temp_dialog
                # 自动选择设备并开始监控
                self.after(500, lambda: self._auto_start_temp_monitor(temp_dialog, new_devices))
                self._append_log(test_id, "[INFO] 温度监控已打开")
            except Exception as e:
                self._append_log(test_id, f"[WARN] 温度监控打开失败: {e}")

        state["cancelled"] = False

        total_running = len(running_devices) + len(new_devices)
        state["btn_start"].configure(state="normal")
        state["btn_stop"].configure(state="normal")
        state["status_label"].configure(text=t("ext.running").format(n=total_running), text_color=ACCENT)

        # 在主线程读取自定义保存路径,避免工作线程访问控件
        if config["script"].startswith("Overload Test/") and "save_dir_entry" in state:
            state["custom_save_dir"] = state["save_dir_entry"].get().strip()

        for serial in new_devices:
            state["running_devices"].add(serial)
            threading.Thread(target=self._run_device_test, args=(test_id, config, serial), daemon=True).start()

    def _auto_start_temp_monitor(self, dialog, devices):
        """自动选择设备并开始温度监控"""
        try:
            # 选中所有在线设备
            for serial, var in dialog._device_vars.items():
                if serial in devices:
                    var.set(True)
            # 点击开始监控按钮
            if dialog._btn_toggle.cget("text") == t("temp.start"):
                dialog._toggle_monitor()
        except Exception:
            pass

    def _run_device_test(self, test_id, config, serial):
        state = self._test_states[test_id]

        def log(text):
            self.after(0, lambda: self._append_log(test_id, f"[{serial}] {text}"))

        log(t("ext.device_start"))

        # 重载/轻载/空闲内存测试前自动关闭投屏
        if test_id in ("overload_test", "noneload_test", "free_memory"):
            self.after(0, lambda: self._stop_mirror_for_test(serial))
            log("[INFO] 已关闭投屏 (避免影响测试结果)")

        # 重载/轻载/空闲内存/Auto Lost测试前暂停追溯日志
        if test_id in ("overload_test", "noneload_test", "free_memory", "auto_lost"):
            retro = get_log_capture()
            if retro:
                self.after(0, lambda s=serial: retro.pause_retro_for_device(s))
                log("[INFO] 已暂停追溯日志录制 (避免影响测试)")

        # 获取 adb 路径
        adb_path = os.path.join(self._script_dir, "..", "Tools",
                                "scrcpy-win64-v2.6.1 1", "scrcpy-win64-v2.6.1", "adb.exe")
        if not os.path.exists(adb_path):
            adb_path = "adb"

        try:
            with open(os.path.join(self._script_dir, config["script"]), "r", encoding="utf-8") as f:
                original_code = f.read()

            # ═══ Shell 脚本处理 ═══
            if config.get("shell_script"):
                modified_code = original_code
                # 注入设备序列号
                modified_code = re.sub(
                    r'DEVICE_SN\s*=\s*"[^"]*"',
                    f'DEVICE_SN="{serial}"',
                    modified_code
                )
                # 注入用户参数
                if state.get("param_entries"):
                    for param_name, entry in state["param_entries"].items():
                        value = entry.get().strip()
                        if value:
                            modified_code = re.sub(
                                rf'{param_name}\s*=\s*-?[\d]+',
                                f'{param_name}={value}',
                                modified_code
                            )
                # Shell 脚本工作目录 (默认在脚本所在目录,可选自定义保存路径)
                script_dir = os.path.dirname(os.path.join(self._script_dir, config["script"]))
                base_dir = self._resolve_save_base(test_id, script_dir)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                run_dir = os.path.join(base_dir, f"{test_id}_{serial}_{timestamp}")
                os.makedirs(run_dir, exist_ok=True)
                log(f"[INFO] 日志目录: {run_dir}")
                log(f"[INFO] 脚本: {config['script']}")
                temp_script = os.path.join(run_dir, f"_temp_{test_id}_{serial}.sh")
                with open(temp_script, "w", encoding="utf-8") as f:
                    f.write(modified_code)
                # 通过 bash 执行
                bash_path = _refresh_bash()
                env = os.environ.copy()
                env["PATH"] = os.path.dirname(bash_path) + ";" + env.get("PATH", "")
                env["ADB"] = adb_path
                process = subprocess.Popen(
                    [bash_path, temp_script], cwd=run_dir,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace",
                    bufsize=1, env=env
                )
                state["processes"][serial] = process

                while True:
                    line = process.stdout.readline()
                    if not line and process.poll() is not None:
                        break
                    if line:
                        log(line.strip())
                    if state.get("cancelled"):
                        # 终止整个进程树
                        if os.name == "nt":
                            subprocess.run(
                                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                                capture_output=True, timeout=5
                            )
                        else:
                            process.terminate()
                        log(t("ext.device_stop"))
                        return

                process.wait()

                # 清理临时脚本
                try:
                    os.remove(temp_script)
                except Exception:
                    pass

                if state["logcat_procs"].get(serial):
                    try:
                        state["logcat_procs"][serial].terminate()
                        state["logcat_procs"][serial].wait(timeout=3)
                    except Exception:
                        pass
                    state["logcat_procs"].pop(serial, None)

                if process.returncode == 0:
                    log(t("ext.device_done"))
                else:
                    log(t("ext.device_error").format(c=process.returncode))
                return

            # ═══ Python 脚本处理 (原有逻辑) ═══
            modified_code = re.sub(
                r'DEVICE_SERIALS\s*=\s*\[\s*["\'][^"\']*["\']\s*\]',
                f'DEVICE_SERIALS = ["{serial}"]',
                original_code
            )
            # 如果上面没匹配到（比如默认空列表），在文件头部注入赋值
            if modified_code == original_code:
                modified_code = f'DEVICE_SERIALS = ["{serial}"]\n' + modified_code

            # 注入 MODE 参数 (重载/轻载)
            if test_id == "overload_test":
                modified_code = re.sub(r'MODE\s*=\s*"[^"]*"', 'MODE = "overload"', modified_code)
            elif test_id == "noneload_test":
                modified_code = re.sub(r'MODE\s*=\s*"[^"]*"', 'MODE = "noneload"', modified_code)

            if state.get("param_entries"):
                for param_name, entry in state["param_entries"].items():
                    value = entry.get().strip()
                    if value:
                        # 匹配数字(含负数)或字符串赋值
                        modified_code = re.sub(
                            rf'{param_name}\s*=\s*-?[\d]+|{param_name}\s*=\s*"[^"]*"',
                            f'{param_name} = "{value}"' if not (value.lstrip('-').isdigit()) else f'{param_name} = {value}',
                            modified_code)

            # 注入 OUTPUT_DIR: 重载/轻载测试结果放在专属文件夹
            if config["script"].startswith("Overload Test/"):
                overload_base = self._resolve_save_base(
                    test_id, os.path.join(self._script_dir, "Overload Test"))
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                run_dir = os.path.join(overload_base, f"{test_id}_{serial}_{timestamp}")
                os.makedirs(run_dir, exist_ok=True)
                modified_code = re.sub(
                    r'OUTPUT_DIR\s*=\s*"[^"]*"',
                    f'OUTPUT_DIR = "{run_dir.replace(os.sep, "/")}"',
                    modified_code)
            elif config.get("auto_lost"):
                # 注入 auto_lost 脚本: serial, camera_package, log_path, output_path
                modified_code = re.sub(
                    r'serial\s*=\s*check_connected_devices\(\)',
                    f'serial = "{serial}"',
                    modified_code
                )
                modified_code = re.sub(
                    r'camera_package\s*=\s*check_camera_package\(\)',
                    'camera_package = "com.motorola.camera5"',
                    modified_code
                )
                modified_code = re.sub(
                    r'default_camera_package\s*=\s*"com\.motorola\.camera[45]"',
                    'default_camera_package = "com.motorola.camera5"',
                    modified_code
                )
            
                # 根据脚本路径确定输出目录基础路径
                script_path = config["script"]
                if script_path.startswith("Reboot/"):
                    base_dir = os.path.join(self._script_dir, "Reboot")
                elif script_path.startswith("Lost Photo/"):
                    base_dir = os.path.join(self._script_dir, "Lost Photo")
                else:
                    base_dir = os.path.join(self._script_dir, "Auto Lost Capture")
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                run_dir = os.path.join(base_dir, f"{test_id}_{serial}_{timestamp}")
                os.makedirs(run_dir, exist_ok=True)

                modified_code = re.sub(
                    r'log_path\s*=\s*""',
                    f'log_path = "{run_dir.replace(os.sep, "/")}"',
                    modified_code
                )
                modified_code = re.sub(
                    r'output_path\s*=\s*""',
                    f'output_path = "{run_dir.replace(os.sep, "/")}"',
                    modified_code
                )

                # 注入 run_test 参数 (小写形式在函数调用中)
                if state.get("param_entries"):
                    for param_name, entry in state["param_entries"].items():
                        value = entry.get().strip()
                        if value:
                            lower_name = param_name.lower()
                            modified_code = re.sub(
                                rf'{lower_name}\s*=\s*\d+',
                                f'{lower_name}={value}',
                                modified_code
                            )

                log(f"[INFO] 结果目录: {run_dir}")
            else:
                run_dir = None

            temp_script = os.path.join(self._temp_dir, f"_temp_{test_id}_{serial}.py")
            # 注入原始脚本路径，确保脚本通过 __file__ 找到依赖
            original_script_full = os.path.join(self._script_dir, config["script"])
            injected_line = f"import os as _os; __file__ = _os.path.normpath(_os.path.join(r'{os.path.dirname(original_script_full)}', _os.path.basename(r'{original_script_full}')))\n"
            modified_code = injected_line + modified_code
            with open(temp_script, "w", encoding="utf-8") as f:
                f.write(modified_code)

        except Exception as e:
            log(t("ext.device_fail").format(e=e))
            self._on_device_done(test_id, serial)
            return

        # 清除 logcat
        try:
            subprocess.run([adb_path, "-s", serial, "logcat", "-c"], capture_output=True, timeout=5)
            log("[INFO] logcat cleared")
        except Exception:
            pass

        # 重载/轻载测试日志保存在专属文件夹
        if run_dir:
            log_dir = run_dir
        else:
            log_dir = self._get_log_dir()
        os.makedirs(log_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_file = os.path.join(log_dir, f"{test_id}_{serial}_{timestamp}.log")

        try:
            logcat_proc = subprocess.Popen(
                [adb_path, "-s", serial, "logcat"],
                stdout=open(log_file, "w", encoding="utf-8", errors="replace"),
                stderr=subprocess.DEVNULL
            )
            state["logcat_procs"][serial] = logcat_proc
            log(t("ext.device_logcat").format(f=log_file))
        except Exception:
            log_file = None

        try:
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUTF8"] = "1"
            env["PYTHONUNBUFFERED"] = "1"
            process = subprocess.Popen(
                [_refresh_python(), "-u", "-X", "utf8", temp_script], cwd=self._script_dir,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace",
                bufsize=1, env=env
            )
            state["processes"][serial] = process

            while True:
                line = process.stdout.readline()
                if not line and process.poll() is not None:
                    break
                if line:
                    log(line.strip())
                if state.get("cancelled"):
                        # 终止整个进程树
                        if os.name == "nt":
                            subprocess.run(
                                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                                capture_output=True, timeout=5
                            )
                        else:
                            process.terminate()
                        log(t("ext.device_stop"))
                        return

            process.wait()

            if state["logcat_procs"].get(serial):
                try:
                    state["logcat_procs"][serial].terminate()
                    state["logcat_procs"][serial].wait(timeout=3)
                except Exception:
                    pass
                state["logcat_procs"].pop(serial, None)

            try:
                os.remove(temp_script)
            except Exception:
                pass

            if process.returncode == 0:
                log(t("ext.device_done"))
            else:
                log(t("ext.device_error").format(c=process.returncode))

        except Exception as e:
            log(t("ext.device_err").format(e=e))

        finally:
            # 重载/轻载/空闲内存测试后自动恢复投屏
            if test_id in ("overload_test", "noneload_test", "free_memory"):
                self.after(0, lambda: self._restore_mirror_after_test(serial))

            # 重载/轻载/空闲内存/Auto Lost测试后恢复追溯日志
            if test_id in ("overload_test", "noneload_test", "free_memory", "auto_lost"):
                retro = get_log_capture()
                if retro:
                    self.after(0, lambda s=serial: retro.resume_retro_for_device(s))
                    self.after(0, lambda: self._append_log(
                        test_id, f"[INFO] {serial} 已恢复追溯日志录制 (测试结束)"))

            self._on_device_done(test_id, serial)

    def _on_device_done(self, test_id, serial):
        state = self._test_states[test_id]
        state["running_devices"].discard(serial)
        state["processes"].pop(serial, None)

        remaining = len(state["running_devices"])
        if remaining > 0:
            self.after(0, lambda: state["status_label"].configure(
                text=t("ext.running").format(n=remaining), text_color=ACCENT))
        else:
            self.after(0, lambda: state["status_label"].configure(
                text=t("ext.done"), text_color=GREEN))

            # ── Lost Photo: 关闭温度监控 ──
            if test_id == "lost_photo" and "temp_dialog" in state:
                try:
                    temp_dialog = state.pop("temp_dialog")
                    if temp_dialog._monitoring:
                        temp_dialog._toggle_monitor()
                    self.after(1000, temp_dialog.destroy)
                    self._append_log(test_id, "[INFO] 温度监控已关闭")
                except Exception:
                    pass

    def _stop_test(self, test_id):
        state = self._test_states[test_id]
        state["cancelled"] = True

        # 终止整个进程树（包括子进程 adb 等）
        for serial, proc in state.get("processes", {}).items():
            try:
                if os.name == "nt":
                    # Windows: 使用 taskkill 终止进程树
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                        capture_output=True, timeout=5
                    )
                else:
                    # Linux/Mac: 终止进程组
                    import signal
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass

        for serial, proc in state.get("logcat_procs", {}).items():
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                        capture_output=True, timeout=5
                    )
                else:
                    proc.terminate()
            except Exception:
                pass

        state["processes"].clear()
        state["logcat_procs"].clear()
        state["running_devices"].clear()

        self.after(0, lambda: state["status_label"].configure(text=t("ext.stopped"), text_color=YELLOW))
        self.after(0, lambda: state["btn_stop"].configure(state="disabled"))
