import ctypes
import ctypes.wintypes
import os
import re
import shutil
import subprocess
import tempfile
import threading
from adb_manager import ADBManager


# ─── Windows API: GetShortPathNameW ──────────────────────────────
_kernel32 = ctypes.windll.kernel32
_kernel32.GetShortPathNameW.argtypes = [
    ctypes.wintypes.LPCWSTR, ctypes.wintypes.LPWSTR, ctypes.wintypes.DWORD
]
_kernel32.GetShortPathNameW.restype = ctypes.wintypes.DWORD


def _get_short_path(path: str) -> str:
    """获取 Windows 短路径名 (8.3)，用于解决非 ASCII 字符/空格路径问题"""
    if not path:
        return path
    try:
        buf = ctypes.create_unicode_buffer(512)
        _kernel32.GetShortPathNameW(path, buf, 512)
        short = buf.value
        if short and short != path:
            return short
    except Exception:
        pass
    return path


def _get_safe_adb_path(original_adb: str) -> str:
    """
    获取安全的 adb.exe 路径，避免非 ASCII 字符/空格导致 scrcpy CreateProcessW 失败。
    如果路径包含非 ASCII 字符或空格，复制到临时目录。
    """
    # 检查路径是否包含非 ASCII 字符或空格
    has_non_ascii = any(ord(c) > 127 for c in original_adb)
    has_space = ' ' in original_adb
    
    if not has_non_ascii and not has_space:
        return original_adb
    
    # 复制到临时目录
    try:
        temp_dir = tempfile.mkdtemp(prefix="testpilot_adb_")
        temp_adb = os.path.join(temp_dir, "adb.exe")
        shutil.copy2(original_adb, temp_adb)
        return temp_adb
    except Exception:
        return original_adb

# ─── Windows API 常量 ─────────────────────────────────────────────
_HWND_TOP        = 0
_HWND_BOTTOM     = 1
_SWP_NOSIZE      = 0x0001
_SWP_NOMOVE      = 0x0002
_SWP_NOZORDER    = 0x0004
_SWP_NOACTIVATE  = 0x0010
_SWP_FRAMECHANGED = 0x0020
_SWP_SHOWWINDOW  = 0x0040
_SWP_HIDEWINDOW  = 0x0080

_GWL_STYLE  = -16
_GWL_EXSTYLE = -20

_WS_BORDER       = 0x00800000
_WS_DLGFRAME     = 0x00400000
_WS_CAPTION      = 0x00C00000   # WS_BORDER | WS_DLGFRAME
_WS_THICKFRAME   = 0x00040000
_WS_SYSMENU      = 0x00080000
_WS_MINIMIZEBOX  = 0x00020000
_WS_MAXIMIZEBOX  = 0x00010000
_WS_CLIPSIBLINGS = 0x04000000
_WS_CLIPCHILDREN = 0x02000000
_WS_CHILD        = 0x40000000
_WS_POPUP        = 0x80000000

_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_APPWINDOW  = 0x00040000
_WS_EX_NOACTIVATE = 0x08000000

_SW_HIDE = 0
_SW_SHOW = 5
_SW_RESTORE = 9

class _RECT(ctypes.Structure):
    _fields_ = [
        ("left",   ctypes.c_long),
        ("top",    ctypes.c_long),
        ("right",  ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _POINT(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_long),
        ("y", ctypes.c_long),
    ]


# ─── Win32 API 绑定 ───────────────────────────────────────────────
_user32 = ctypes.windll.user32

# SetParent(hWndChild, hWndNewParent) -> HWND
_user32.SetParent.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.HWND]
_user32.SetParent.restype  = ctypes.wintypes.HWND

# FindWindowW(lpClassName, lpWindowName) -> HWND
_user32.FindWindowW.argtypes = [ctypes.wintypes.LPCWSTR, ctypes.wintypes.LPCWSTR]
_user32.FindWindowW.restype  = ctypes.wintypes.HWND

# GetWindowLongW(hWnd, nIndex) -> LONG
_user32.GetWindowLongW.argtypes = [ctypes.wintypes.HWND, ctypes.c_int]
_user32.GetWindowLongW.restype  = ctypes.c_long

# SetWindowLongW(hWnd, nIndex, dwNewLong) -> LONG
_user32.SetWindowLongW.argtypes = [ctypes.wintypes.HWND, ctypes.c_int, ctypes.c_long]
_user32.SetWindowLongW.restype  = ctypes.c_long

# SetWindowPos(hWnd, hWndInsertAfter, X, Y, cx, cy, uFlags) -> BOOL
_user32.SetWindowPos.argtypes = [
    ctypes.wintypes.HWND, ctypes.wintypes.HWND,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ctypes.c_uint,
]
_user32.SetWindowPos.restype = ctypes.c_bool

# GetWindowRect(hWnd, lpRect) -> BOOL
_user32.GetWindowRect.argtypes = [ctypes.wintypes.HWND, ctypes.POINTER(_RECT)]
_user32.GetWindowRect.restype  = ctypes.c_bool

# GetClientRect(hWnd, lpRect) -> BOOL
_user32.GetClientRect.argtypes = [ctypes.wintypes.HWND, ctypes.POINTER(_RECT)]
_user32.GetClientRect.restype  = ctypes.c_bool

# ShowWindow(hWnd, nCmdShow) -> BOOL
_user32.ShowWindow.argtypes = [ctypes.wintypes.HWND, ctypes.c_int]
_user32.ShowWindow.restype  = ctypes.c_bool

# IsWindow(hWnd) -> BOOL
_user32.IsWindow.argtypes = [ctypes.wintypes.HWND]
_user32.IsWindow.restype  = ctypes.c_bool

# IsWindowVisible(hWnd) -> BOOL
_user32.IsWindowVisible.argtypes = [ctypes.wintypes.HWND]
_user32.IsWindowVisible.restype  = ctypes.c_bool

# UpdateWindow(hWnd) -> BOOL — 强制处理挂起的 WM_SIZE，确保 GetClientRect 立即准确
_user32.UpdateWindow.argtypes = [ctypes.wintypes.HWND]
_user32.UpdateWindow.restype  = ctypes.c_bool

# GetParent(hWnd) -> HWND
_user32.GetParent.argtypes = [ctypes.wintypes.HWND]
_user32.GetParent.restype  = ctypes.wintypes.HWND

# GetWindowThreadProcessId(hWnd, lpdwProcessId) -> DWORD
_user32.GetWindowThreadProcessId.argtypes = [
    ctypes.wintypes.HWND, ctypes.POINTER(ctypes.wintypes.DWORD)
]
_user32.GetWindowThreadProcessId.restype = ctypes.wintypes.DWORD

# EnumWindows(lpEnumFunc, lParam) -> BOOL
_ENUM_WINDOWS_PROC = ctypes.WINFUNCTYPE(
    ctypes.wintypes.BOOL, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM
)
_user32.EnumWindows.argtypes = [_ENUM_WINDOWS_PROC, ctypes.wintypes.LPARAM]
_user32.EnumWindows.restype  = ctypes.wintypes.BOOL

# ScreenToClient(hWnd, lpPoint) -> BOOL
_user32.ScreenToClient.argtypes = [ctypes.wintypes.HWND, ctypes.POINTER(_POINT)]
_user32.ScreenToClient.restype  = ctypes.c_bool


# ─── 工具函数 ─────────────────────────────────────────────────────

def _to_long32(value: int) -> int:
    """将 Python int 截断为有符号 32 位（SetWindowLongW 参数为 LONG）"""
    return ctypes.c_long(value & 0xFFFFFFFF).value


def _find_window(title: str) -> int:
    """根据窗口标题查找窗口 HWND，未找到返回 0"""
    return int(_user32.FindWindowW(None, title) or 0)


def _find_window_by_pid(pid: int) -> int:
    """
    根据进程 PID 查找其可见顶层窗口 HWND，未找到返回 0。
    兜底方案：标题匹配失败时（如 scrcpy 修改了标题格式）仍能定位窗口。
    """
    result = {"hwnd": 0}

    def _enum_proc(hwnd, _lparam):
        proc_id = ctypes.wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc_id))
        if proc_id.value == pid and _user32.IsWindowVisible(hwnd):
            result["hwnd"] = int(hwnd)
            return False  # 找到，停止枚举
        return True

    _user32.EnumWindows(_ENUM_WINDOWS_PROC(_enum_proc), 0)
    return result["hwnd"]


def _get_widget_hwnd(tk_widget) -> int:
    """获取 Tkinter 控件的 Windows 窗口句柄"""
    return int(tk_widget.winfo_id())


def _get_container_client_rect(container_frame) -> tuple[int, int]:
    """
    获取容器客户区尺寸
    返回: (width, height)
    坐标是容器内相对坐标，无需屏幕坐标转换。
    优先使用 Tk winfo_width/height（在 update_idletasks() 后立即准确），
    避免 Win32 GetClientRect 在容器动态 resize 后因 WM_SIZE 未处理而返回旧尺寸。
    """
    try:
        tk_w = container_frame.winfo_width()
        tk_h = container_frame.winfo_height()
        if tk_w > 10 and tk_h > 10:
            return tk_w, tk_h
    except Exception:
        pass
    # 兜底：winfo 尚未就绪时回退到 Win32
    hwnd = _get_widget_hwnd(container_frame)
    rect = _RECT()
    _user32.GetClientRect(hwnd, ctypes.byref(rect))
    return rect.right, rect.bottom


def _get_scrcpy_aspect_ratio(hwnd: int) -> float:
    """获取 scrcpy 窗口的宽高比（兜底方案，设备分辨率查询失败时使用）"""
    rect = _RECT()
    _user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w = rect.right - rect.left
    h = rect.bottom - rect.top
    if w > 0 and h > 0:
        return w / h
    return 9 / 16  # 默认竖屏手机比例


def _query_device_ratio(serial: str) -> float | None:
    """
    通过 adb shell wm size 查询设备真实分辨率，返回宽高比。
    比窗口尺寸反推可靠：窗口尺寸一旦被外部修改，比例就被污染。
    优先使用 Override size（用户改过分辨率时生效），否则用 Physical size。
    """
    ok, output = ADBManager.run_command(serial, "wm size")
    if not ok or not output:
        return None
    physical = override = None
    for line in output.splitlines():
        line = line.strip()
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        val = val.strip().lower()
        if "x" not in val:
            continue
        try:
            w_s, h_s = val.split("x", 1)
            size = (int(w_s), int(h_s))
        except ValueError:
            continue
        if "override" in key.lower():
            override = size
        elif "physical" in key.lower():
            physical = size
    size = override or physical
    if size and size[0] > 0 and size[1] > 0:
        return size[0] / size[1]
    return None


def _query_device_resolution(serial: str) -> tuple[int, int] | None:
    """
    通过 adb shell wm size 查询设备真实分辨率，返回 (width, height)。
    优先使用 Override size，否则用 Physical size。
    """
    ok, output = ADBManager.run_command(serial, "wm size")
    if not ok or not output:
        return None
    physical = override = None
    for line in output.splitlines():
        line = line.strip()
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        val = val.strip().lower()
        if "x" not in val:
            continue
        try:
            w_s, h_s = val.split("x", 1)
            size = (int(w_s), int(h_s))
        except ValueError:
            continue
        if "override" in key.lower():
            override = size
        elif "physical" in key.lower():
            physical = size
    size = override or physical
    if size and size[0] > 0 and size[1] > 0:
        return size
    return None


def _fit_geometry(cw: int, ch: int, ratio: float) -> tuple[int, int, int, int]:
    """
    在容器 (cw x ch) 内按宽高比 ratio 计算等比适配、居中的几何。
    返回 (x, y, w, h)，坐标相对容器客户区原点。
    结果严格钳制在可用区域内，任何设备比例都不会超出容器。
    """
    margin = 4
    avail_w = max(cw - margin * 2, 100)
    avail_h = max(ch - margin * 2, 100)

    if avail_w / avail_h > ratio:
        # 容器更宽——以高度为准
        d_h = avail_h
        d_w = int(avail_h * ratio)
    else:
        # 容器更高——以宽度为准
        d_w = avail_w
        d_h = int(avail_w / ratio)

    # 钳制：无论比例来源是否精确，都不允许超出可用区域
    d_w = min(d_w, avail_w)
    d_h = min(d_h, avail_h)

    x = (cw - d_w) // 2
    y = (ch - d_h) // 2
    return x, y, d_w, d_h


def _get_child_rect_in_parent(hwnd: int, parent_hwnd: int) -> tuple[int, int, int, int]:
    """
    获取子窗口相对父窗口客户区的 (x, y, w, h)。
    用于守护循环校验窗口位置是否偏离期望值。
    """
    rect = _RECT()
    _user32.GetWindowRect(hwnd, ctypes.byref(rect))
    pt = _POINT(rect.left, rect.top)
    _user32.ScreenToClient(parent_hwnd, ctypes.byref(pt))
    return pt.x, pt.y, rect.right - rect.left, rect.bottom - rect.top


def _get_actual_window_size(hwnd: int) -> tuple[int, int]:
    """获取 scrcpy 窗口的实际像素尺寸（宽, 高）"""
    rect = _RECT()
    _user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w = rect.right - rect.left
    h = rect.bottom - rect.top
    return max(w, 1), max(h, 1)


def _embed_via_setparent(hwnd: int, container_frame,
                         ratio: float | None = None) -> tuple[bool, str]:
    """
    嵌入 scrcpy 窗口到容器中。
    关键策略：读取 scrcpy 窗口的实际尺寸，仅定位居中，不主动缩放。
    scrcpy 自身通过 --window-height / --max-size 控制渲染尺寸，
    外部 SetWindowPos 缩放会导致 SDL2 direct3d 渲染器裁剪底部内容。
    """
    try:
        container_frame.update_idletasks()
    except Exception:
        pass

    container_hwnd = _get_widget_hwnd(container_frame)

    # 强制处理挂起的 WM_SIZE，确保 winfo/GetClientRect 值一致
    try:
        _user32.UpdateWindow(container_hwnd)
    except Exception:
        pass

    # 获取容器客户区尺寸
    cw, ch = _get_container_client_rect(container_frame)
    if cw < 50 or ch < 50:
        return False, f"容器尺寸异常 ({cw}x{ch})，等待布局就绪..."

    # 读取 scrcpy 窗口的实际尺寸（SetParent 前，仍是顶层窗口）
    win_w, win_h = _get_actual_window_size(hwnd)

    # 若窗口超出容器，按容器等比缩放（保持 scrcpy 自身宽高比）
    scale = min(1.0, cw / win_w, ch / win_h)
    d_w = max(int(win_w * scale), 50)
    d_h = max(int(win_h * scale), 50)

    x = (cw - d_w) // 2
    y = (ch - d_h) // 2

    # ── 关键操作 1：修改窗口样式为子窗口 ──
    style = _user32.GetWindowLongW(hwnd, _GWL_STYLE)
    style &= ~(_WS_CAPTION | _WS_THICKFRAME | _WS_BORDER | _WS_DLGFRAME |
               _WS_SYSMENU | _WS_MINIMIZEBOX | _WS_MAXIMIZEBOX | _WS_POPUP)
    style |= _WS_CHILD | _WS_CLIPSIBLINGS
    _user32.SetWindowLongW(hwnd, _GWL_STYLE, _to_long32(style))

    # ── 扩展样式：不在任务栏显示，不夺取焦点 ──
    ex_style = _user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
    ex_style &= ~_WS_EX_APPWINDOW
    ex_style |= _WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE
    _user32.SetWindowLongW(hwnd, _GWL_EXSTYLE, _to_long32(ex_style))

    # ── 关键操作 2：SetParent ──
    _user32.SetParent(hwnd, container_hwnd)

    # 通知窗口样式已更改
    _user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0,
                         _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOZORDER |
                         _SWP_NOACTIVATE | _SWP_FRAMECHANGED)

    # ── 关键操作 3：定位到容器内居中 ──
    _user32.SetWindowPos(hwnd, _HWND_TOP, x, y, d_w, d_h,
                         _SWP_NOACTIVATE | _SWP_SHOWWINDOW)

    return True, "投屏嵌入成功"


def _reposition_embedded(hwnd: int, container_frame,
                         ratio: float | None = None) -> tuple[int, int, int, int] | None:
    """
    重新定位已嵌入的 scrcpy 窗口（容器尺寸变化时调用）。
    读取窗口实际尺寸，居中定位，避免缩放导致渲染裁剪。
    返回应用的 (x, y, 宽, 高)，失败返回 None。
    """
    try:
        container_frame.update_idletasks()
    except Exception:
        pass

    # 强制处理挂起的 WM_SIZE
    try:
        _user32.UpdateWindow(_get_widget_hwnd(container_frame))
    except Exception:
        pass

    # 获取容器尺寸
    cw, ch = _get_container_client_rect(container_frame)
    if cw < 50 or ch < 50:
        return None

    # 读取 scrcpy 窗口的实际尺寸
    win_w, win_h = _get_actual_window_size(hwnd)

    # 若窗口超出容器，按容器等比缩放
    scale = min(1.0, cw / win_w, ch / win_h)
    d_w = max(int(win_w * scale), 50)
    d_h = max(int(win_h * scale), 50)

    x = (cw - d_w) // 2
    y = (ch - d_h) // 2

    _user32.SetWindowPos(hwnd, _HWND_TOP, x, y, d_w, d_h,
                         _SWP_NOACTIVATE | _SWP_SHOWWINDOW)
    return x, y, d_w, d_h


# ─── 控制器类 ─────────────────────────────────────────────────────

class ScrcpyEmbedController:
    """
    scrcpy 嵌入控制器：管理 scrcpy 进程的完整生命周期
    使用 SetParent 方案将 scrcpy 窗口嵌入到容器中。
    """

    WINDOW_TITLE_PREFIX = "WH_Camera_Scrcpy"
    POLL_INTERVAL = 0.15       # 轮询 scrcpy 窗口间隔（秒）
    MAX_WAIT_TIME = 10.0       # 等待窗口出现的最大时间（秒）
    GUARD_INTERVAL = 600       # 几何守护检查间隔（毫秒，原 400ms）

    def __init__(self):
        self._process: subprocess.Popen | None = None
        self._serial: str | None = None
        self._parent_frame = None
        self._window_title: str | None = None
        self._scrcpy_hwnd: int = 0
        self._resize_bind_id = None
        self._running = False
        self._started = False
        self._poll_attempts = 0
        self._expected_geometry: tuple[int, int, int, int] | None = None
        self._device_ratio: float | None = None
        self._device_resolution: tuple[int, int] | None = None  # (width, height)
        self._texture_ready = False   # _read_output 是否已解析到 Texture 尺寸
        self._configure_after_id = None  # debounce timer for Configure events
        self._embed_retries = 0       # _do_embed 等待纹理就绪的重试计数
        self._on_stop_callback = None # 投屏意外停止时的回调
        self._last_error = None       # 最后一次错误信息

    @property
    def last_error(self) -> str | None:
        """最近一次错误信息"""
        return self._last_error

    def set_on_stop_callback(self, callback):
        """设置投屏意外停止时的回调（无参数）"""
        self._on_stop_callback = callback

    def _notify_stop(self):
        """通知投屏意外停止"""
        if self._on_stop_callback:
            try:
                self._on_stop_callback()
            except Exception:
                pass

    @property
    def is_active(self) -> bool:
        return self._running and self._process is not None

    @property
    def is_started(self) -> bool:
        return self._started

    @property
    def device_resolution(self) -> tuple[int, int] | None:
        """设备屏幕分辨率 (width, height)"""
        return self._device_resolution

    @property
    def expected_geometry(self) -> tuple[int, int, int, int] | None:
        """当前投屏窗口在容器内的 (x, y, width, height)"""
        return self._expected_geometry

    def start(self, serial: str, parent_frame,
              max_size: int = 0) -> tuple[bool, str]:
        """启动 scrcpy 投屏。
        max_size=0 表示根据容器大小和设备分辨率自动计算最佳尺寸。"""
        if self.is_active:
            return False, "投屏已在运行中"

        self._serial = serial
        self._parent_frame = parent_frame
        self._window_title = f"{self.WINDOW_TITLE_PREFIX}_{serial}"
        self._scrcpy_hwnd = 0

        self._texture_ready = False
        self._embed_retries = 0

        # 唤醒设备屏幕（息屏状态会导致投屏内容不完整）
        ADBManager.wake_screen(serial)
        import time as _time
        _time.sleep(0.3)  # 等待屏幕完全亮起

        scrcpy = ADBManager.get_scrcpy_path()

        # 查询设备真实分辨率（用于显示和坐标映射）
        self._device_ratio = _query_device_ratio(serial)
        self._device_resolution = _query_device_resolution(serial)

        # ── 计算最优 max_size 和窗口尺寸 ──
        # 关键：max_size 必须基于容器实际尺寸计算，
        # 这样 scrcpy 创建的窗口才能精确嵌入容器，不会被裁剪。
        fit_h = 0
        try:
            parent_frame.update_idletasks()
            _parent_hwnd = _get_widget_hwnd(parent_frame)
            try:
                _user32.UpdateWindow(_parent_hwnd)
            except Exception:
                pass
            _cw, _ch = _get_container_client_rect(parent_frame)
            if _ch >= 100:
                fit_h = _ch - 8  # 与嵌入时 margin=4 对应
        except Exception:
            fit_h = 0

        ratio = self._device_ratio or (9 / 16)
        if max_size <= 0 and fit_h > 0:
            # 以容器高度为基准，按设备比例计算理想宽度
            ideal_w = int(fit_h * ratio)
            max_size = max(ideal_w, fit_h)  # 取长边
            # 保证清晰度下限（不低于 1080），上限防溢出
            max_size = max(max_size, 1080)
            max_size = min(max_size, 1920)
        elif max_size <= 0:
            max_size = 1080

        cmd = [
            scrcpy, "-s", serial,
            "--window-title", self._window_title,
            "--window-borderless",
            "--max-size", str(max_size),
            "--video-bit-rate", "16M",
            "--no-audio",
            "--render-driver", "direct3d",
        ]
        # 传入窗口高度，让 scrcpy 创建的窗口与容器精确匹配，
        # 避免嵌入后 SetWindowPos 裁剪渲染内容
        if fit_h > 0:
            cmd += ["--window-height", str(fit_h)]

        cwd = None
        env = os.environ.copy()
        env["SDL_WINDOWS_DPI_AWARENESS"] = "permonitorv2"
        if os.path.isfile(scrcpy):
            cwd = os.path.dirname(scrcpy)
            # 使用安全路径解决非 ASCII 字符/空格路径问题
            safe_cwd = _get_safe_adb_path(cwd) if (' ' in cwd or any(ord(c) > 127 for c in cwd)) else cwd
            env["PATH"] = safe_cwd + os.pathsep + env.get("PATH", "")
            bundled_adb = os.path.join(cwd, "adb.exe")
            if os.path.isfile(bundled_adb):
                env["ADB"] = _get_safe_adb_path(bundled_adb)

        try:
            self._process = subprocess.Popen(
                cmd, cwd=cwd, env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace"
            )
        except FileNotFoundError:
            return False, "未找到 scrcpy，请确认 Tools 目录中包含 scrcpy.exe"
        except Exception as e:
            self._process = None
            return False, f"启动 scrcpy 失败: {e}"

        # 后台线程读取 scrcpy 输出：解析真实视频纹理尺寸修正比例。
        # wm size 查到的是屏幕分辨率，经 --max-size 缩放后 scrcpy 会按
        # 8 像素对齐，不同分辨率设备的实际视频比例与屏幕比例有偏差，
        # 以 "Texture: WxH" 为准才能保证任何设备都精确适配、不被裁剪。
        threading.Thread(
            target=self._read_output, args=(self._process,), daemon=True
        ).start()

        self._running = True
        self._started = False
        self._poll_attempts = 0

        # 在 Tk 主线程轮询等待 scrcpy 窗口出现（after 只能在主线程安全使用）
        parent_frame.after(int(self.POLL_INTERVAL * 1000), self._poll_window)
        return True, "投屏启动中，正在嵌入..."

    def _read_output(self, process):
        """后台线程：读取 scrcpy 输出，解析视频纹理尺寸得到精确比例"""
        try:
            for line in process.stdout:
                # 捕获错误/警告信息
                stripped = line.strip()
                if stripped:
                    lower = stripped.lower()
                    if any(kw in lower for kw in ('error', 'fail', 'cannot', 'denied', 'exception')):
                        self._last_error = stripped
                m = re.search(r"Texture:\s*(\d+)x(\d+)", line)
                if m:
                    w, h = int(m.group(1)), int(m.group(2))
                    if w > 0 and h > 0:
                        self._device_ratio = w / h
                        self._texture_ready = True
                        self._expected_geometry = None  # 触发守护循环重新适配
        except Exception:
            pass

    def _poll_window(self):
        """主线程轮询：等待 scrcpy 窗口出现后执行嵌入"""
        if not self._running:
            return
        parent = self._parent_frame
        if not parent or not parent.winfo_exists():
            self.stop()
            return

        # scrcpy 进程已退出（设备断开/启动失败）
        if self._process and self._process.poll() is not None:
            self._running = False
            self._process = None
            self._notify_stop()
            return

        # 优先按标题查找，找不到则按 PID 兜底
        hwnd = _find_window(self._window_title)
        if not hwnd and self._process:
            hwnd = _find_window_by_pid(self._process.pid)

        if hwnd:
            self._scrcpy_hwnd = hwnd
            # 给 scrcpy/SDL2 一点时间完成窗口初始化和第一帧渲染
            parent.after(500, self._do_embed)
            return

        self._poll_attempts += 1
        if self._poll_attempts * self.POLL_INTERVAL >= self.MAX_WAIT_TIME:
            # 超时：清理进程，避免留下游离的 scrcpy 窗口
            self._running = False
            self._last_error = f"等待 scrcpy 窗口超时 ({self.MAX_WAIT_TIME}s)"
            self._notify_stop()
            self.stop()
            return
        parent.after(int(self.POLL_INTERVAL * 1000), self._poll_window)

    def _do_embed(self):
        """在主线程执行 SetParent 嵌入操作"""
        if not self._running:
            return
        if not self._parent_frame or not self._parent_frame.winfo_exists():
            return
        if not self._scrcpy_hwnd or not _user32.IsWindow(self._scrcpy_hwnd):
            return

        # 确保布局已刷新，容器尺寸已确定
        try:
            self._parent_frame.update_idletasks()
        except Exception:
            pass

        # ── 等待 _read_output 解析到真实纹理比例后再嵌入 ──
        # scrcpy 启动后会输出 "Texture: WxH"，其中包含了 --max-size
        # 缩放 + 8px 对齐后的精确尺寸，以此为基准才能保证嵌入不裁剪。
        if not self._texture_ready and self._embed_retries < 6:
            self._embed_retries += 1
            self._parent_frame.after(200, self._do_embed)
            return

        success, msg = _embed_via_setparent(
            self._scrcpy_hwnd, self._parent_frame, self._device_ratio
        )

        # 校验父子关系是否真正建立
        if success:
            container_hwnd = _get_widget_hwnd(self._parent_frame)
            actual_parent = int(_user32.GetParent(self._scrcpy_hwnd) or 0)
            if actual_parent != container_hwnd:
                success = False

        if success:
            self._started = True
            # 绑定父框架 Configure 事件（容器大小变化时重新居中）
            try:
                self._resize_bind_id = self._parent_frame.bind(
                    "<Configure>", self._on_parent_configure, add="+"
                )
            except Exception:
                pass
            # 记录当前期望几何，并启动几何守护循环：
            # scrcpy 收到首帧/旋转后会自行调整窗口尺寸，需检测并拉回容器适配尺寸
            geo = _reposition_embedded(self._scrcpy_hwnd, self._parent_frame,
                                       self._device_ratio)
            self._expected_geometry = geo
            self._parent_frame.after(self.GUARD_INTERVAL, self._geometry_guard)
        else:
            # 容器尚未就绪，隐藏 scrcpy 窗口并延迟重试
            try:
                _user32.ShowWindow(self._scrcpy_hwnd, _SW_HIDE)
            except Exception:
                pass
            parent = self._parent_frame
            if parent and parent.winfo_exists():
                parent.after(500, self._do_embed)

    def _on_parent_configure(self, event=None):
        """父框架大小变化时重新定位 scrcpy 窗口（带 100ms 防抖，避免拖拽时密集触发）"""
        if not self._scrcpy_hwnd or not self._parent_frame:
            return
        # 取消上一次待执行的重定位
        if self._configure_after_id is not None:
            try:
                self._parent_frame.after_cancel(self._configure_after_id)
            except Exception:
                pass
        self._configure_after_id = self._parent_frame.after(100, self._do_configure_reposition)

    def _do_configure_reposition(self):
        """防抖后执行实际的重定位"""
        self._configure_after_id = None
        if not self._scrcpy_hwnd or not self._parent_frame:
            return
        try:
            if self._parent_frame.winfo_exists():
                if _user32.IsWindow(self._scrcpy_hwnd):
                    geo = _reposition_embedded(self._scrcpy_hwnd,
                                               self._parent_frame,
                                               self._device_ratio)
                    if geo:
                        self._expected_geometry = geo
        except Exception:
            pass

    def _geometry_guard(self):

        if not self._running or not self._started:
            return
        parent = self._parent_frame
        if not parent or not parent.winfo_exists():
            return
        if not self._scrcpy_hwnd or not _user32.IsWindow(self._scrcpy_hwnd):
            return

        # scrcpy 进程退出则停止守护
        if self._process and self._process.poll() is not None:
            return

        try:
            container_hwnd = _get_widget_hwnd(parent)
            actual = _get_child_rect_in_parent(self._scrcpy_hwnd, container_hwnd)
            # 位置或尺寸任一偏离期望值（scrcpy 自行改动/比例修正）都立即拉回
            if self._expected_geometry is None or actual != self._expected_geometry:
                geo = _reposition_embedded(self._scrcpy_hwnd, parent,
                                           self._device_ratio)
                if geo:
                    self._expected_geometry = geo
        except Exception:
            pass

        parent.after(self.GUARD_INTERVAL, self._geometry_guard)

    def stop(self):
        """停止 scrcpy 进程并清理"""
        self._running = False
        self._last_error = None

        # 取消事件绑定
        if self._resize_bind_id and self._parent_frame:
            try:
                if self._parent_frame.winfo_exists():
                    self._parent_frame.unbind("<Configure>", self._resize_bind_id)
            except Exception:
                pass
        self._resize_bind_id = None

        # 取消 Configure 防抖定时器
        if self._configure_after_id and self._parent_frame:
            try:
                if self._parent_frame.winfo_exists():
                    self._parent_frame.after_cancel(self._configure_after_id)
            except Exception:
                pass
        self._configure_after_id = None

        # 隐藏 scrcpy 窗口
        if self._scrcpy_hwnd:
            try:
                _user32.ShowWindow(self._scrcpy_hwnd, _SW_HIDE)
            except Exception:
                pass
            self._scrcpy_hwnd = 0

        # 终止 scrcpy 进程
        if self._process:
            try:
                self._process.terminate()
                self._process.wait(timeout=3)
            except Exception:
                try:
                    self._process.kill()
                    self._process.wait(timeout=2)
                except Exception:
                    pass
            self._process = None

        self._parent_frame = None
        self._serial = None
        self._window_title = None
        self._started = False
        self._expected_geometry = None
        self._device_ratio = None
        self._device_resolution = None
        self._texture_ready = False
        self._embed_retries = 0

    def __del__(self):
        self.stop()
