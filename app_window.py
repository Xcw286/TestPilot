"""主窗口模块 - 由 main.py 在后台预热导入后加载"""
import customtkinter as ctk
import os
import sys
import json
import datetime
import time
from config import BG_COLOR, ACCENT, TEXT_SECONDARY, TEXT_PRIMARY, FONT_UI
from components import Sidebar
from pages import (PageWorkspace, PageFlashCenter, PageLogAnalysis,
                   PageManualKPI, PageExtendedTest)
from lang import t

# ── 圆角绘制后端 ──
# CustomTkinter 在 Windows 上默认用 "font_shapes"（字体字形拼抗锯齿圆角），
# 每个控件要创建几十个文本项，实测比 "polygon_shapes" 慢一倍左右：
#   单页构建 831ms → 415ms，页面重绘 453ms → 363ms。
# 视觉上几乎无差别，这里统一切到多边形后端，构建和切页都更快。
try:
    from customtkinter.windows.widgets.core_rendering.draw_engine import DrawEngine
    DrawEngine.preferred_drawing_method = "polygon_shapes"
except Exception:
    pass

# ── 启动预热开关 ──
# CustomTkinter 构建一个页面要 0.5~2s（几百个控件各自绘制圆角图片），
# 如果等到点击时才构建，第一次点开某页就会出现“整页加载”的卡顿感。
# True ：窗口出现后，在**后台静默**按顺序把其余页面建好，界面始终可点可用，
#        之后每次切页只剩 tkraise()，10~60ms，没有任何加载感；
# False：启动快，但第一次点开某个页面时要现场构建（几百 ms~2s）。
PREBUILD_ON_START = True

# 预热期间是否用全屏遮罩 + 进度条盖住界面。
# 关闭（默认）：窗口一出现就是可用状态，构建在后台做，用户看不到任何“加载中”；
# 打开：老行为，构建期间盖一层遮罩，适合需要隐藏前台卡顿的场合。
PREBUILD_OVERLAY = False


class TestPilotApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(t("app.title"))
        # 默认窗口尺寸按屏幕自适应：
        # 页面主体的最小请求宽度约 1370px，固定 1440x900 在 1366/125% 缩放的机器上
        # 会把右侧功能卡片挤出窗口（用户看到卡片被右边缘切掉）。这里取屏幕的 92%，
        # 上限 1600x1000，并给出 minsize，避免被拖到布局放不下的尺寸。
        _sw = self.winfo_screenwidth()
        _sh = self.winfo_screenheight()
        _w = min(1600, max(1200, int(_sw * 0.92)))
        _h = min(1000, max(760, int(_sh * 0.88)))
        self.geometry("%dx%d" % (_w, _h))
        self.minsize(1180, 740)
        self.configure(fg_color=BG_COLOR)

        # 设置应用图标（兼容开发环境与 PyInstaller 打包后的路径）
        _base_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        _mei = getattr(sys, '_MEIPASS', '')
        # 按优先级查找图标
        def _find(name):
            for d in (_base_dir, _mei):
                p = os.path.join(d, name)
                if os.path.isfile(p):
                    return p
            return None

        _icon_ico = _find("app.ico")
        _icon_png = _find("app_icon_preview.png") or _find("app.ico")

        # ── 统一图标设置（延迟到窗口完全就绪后执行）──
        def _apply_icon():
            # 方式 1: iconphoto —— 通过 PhotoImage 设置标题栏图标
            if _icon_png:
                try:
                    from PIL import Image, ImageTk
                    _pil_img = Image.open(_icon_png).convert("RGBA")
                    _pil_img.thumbnail((256, 256), Image.LANCZOS)
                    _tk_img = ImageTk.PhotoImage(_pil_img)
                    self.iconphoto(True, _tk_img)
                    self._icon_ref = _tk_img  # 防止 GC 回收
                except Exception:
                    pass

            # 方式 2: Win32 API —— 直接设置任务栏图标
            if _icon_ico:
                try:
                    import ctypes
                    import ctypes.wintypes
                    # winfo_id() 返回顶层窗口句柄
                    hwnd = self.winfo_id()
                    WM_SETICON = 0x0080
                    ICON_SMALL, ICON_BIG = 0, 1
                    LR_LOADFROMFILE = 0x0010
                    IMAGE_ICON = 1
                    # 设置大图标 (32x32)
                    hicon_big = ctypes.windll.user32.LoadImageW(
                        0, _icon_ico, IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
                    if hicon_big:
                        ctypes.windll.user32.SendMessageW(
                            hwnd, WM_SETICON, ICON_BIG, hicon_big)
                    # 设置小图标 (16x16)
                    hicon_small = ctypes.windll.user32.LoadImageW(
                        0, _icon_ico, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
                    if hicon_small:
                        ctypes.windll.user32.SendMessageW(
                            hwnd, WM_SETICON, ICON_SMALL, hicon_small)
                except Exception:
                    pass

            # 方式 3: tkinter iconbitmap 兜底
            if _icon_ico:
                try:
                    self.iconbitmap(_icon_ico)
                except Exception:
                    pass

        # 延迟 100ms 执行，确保窗口句柄有效
        self.after(100, _apply_icon)

        # 根布局
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        # 页面注册（page_id -> 页面实例）
        self._pages = {}
        self._current_page = None
        # ── 启动预热状态 ──
        self._resize_job = None          # 缩放结束后的恢复定时器
        self._last_geom = None           # 上一次窗口尺寸，用于识别缩放
        # 预热（构建全部页面）状态
        self._prebuilding = False
        self._prebuild_names = []
        self._prebuild_total = 0
        self._prebuild_done = 0
        self._prebuild_index = 0        # 下一次要走到的队标
        self._prebuild_job = None       # 当前排队的 after id
        self._prebuild_paused = False   # 用户点了页面 → 暂停预热先满足他
        self._overlay = None             # 预热期间盖住内容区的遮罩
        self._overlay_label = None
        self._overlay_bar = None
        self._pending_page = None        # 遮罩模式下预热期间用户点开的页面

        # ── 页面容器 ──
        self._container = ctk.CTkFrame(self, fg_color=BG_COLOR, corner_radius=0)
        self._container.grid(row=0, column=1, sticky="nsew")
        self._container.grid_rowconfigure(0, weight=1)
        self._container.grid_columnconfigure(0, weight=1)

        # 页面工厂：按需惰性构建
        self._page_factories = {
            "workspace": lambda: PageWorkspace(self._container),
            "flash":     lambda: PageFlashCenter(self._container),
            "log":       lambda: PageLogAnalysis(self._container),
            "manual":    lambda: PageManualKPI(self._container),
            "extended":  lambda: PageExtendedTest(self._container),
        }

        # ── 左侧边栏 ──
        self._sidebar = Sidebar(self, self._switch_page)
        self._sidebar.grid(row=0, column=0, sticky="nsw")

        # ── 应用关闭时清理资源 ──
        self.protocol("WM_DELETE_WINDOW", self._on_closing)

        # 默认显示综合工作台
        self._switch_page("workspace")

        self.bind("<Configure>", self._on_configure, add="+")

        # 临时调试钩子：设置 TP_DUMP 环境变量后把布局几何写入 %TEMP%\tp_layout.txt
        if os.environ.get("TP_DUMP"):
            self.after(14000, self._debug_dump_layout)

        # 首次启动的信任指南：等预热结束再弹，避免和遮罩抢屏幕
        self._trust_pending = True

        # 窗口一出现就把其余页面构建好：构建耗时全部放在后台，
        # 之后每次点侧边栏都只剩 tkraise()，不会有“加载感”。
        if PREBUILD_ON_START:
            # 必须等主窗口真正画到屏幕上再开始：预热每步都会 update_idletasks()，
            # 抢在窗口 map 之前跑会把“首屏显示”一直往后压（实测窗口晚 10s+ 才出来）。
            self.after(50, self._start_prebuild_when_visible)
        else:
            self.after(300, self._release_trust_guide)

    # 预热顺序（当前页会被跳过）
    _PRELOAD_ORDER = ("workspace", "flash", "log", "manual", "extended")

    def _start_prebuild_when_visible(self, tries=0):
        """等主窗口真正显示出来再开始预热，别和首屏抢绘制。"""
        try:
            if not self.winfo_exists():
                return
            mapped = bool(self.winfo_ismapped())
        except Exception:
            mapped = True
        if not mapped and tries < 120:      # 最多等 6s，避免异常情况下永不预热
            self.after(50, self._start_prebuild_when_visible, tries + 1)
            return
        self.after(80, self._start_prebuild)

    # ── 启动预热：构建全部页面，用遮罩盖住构建耗时 ──

    def _build_overlay(self):
        """在内容区上方盖一层遮罩，显示预热进度（观感与启动闪屏一致）。"""
        try:
            ov = ctk.CTkFrame(self._container, fg_color=BG_COLOR, corner_radius=0)
            ov.place(x=0, y=0, relwidth=1, relheight=1)
            inner = ctk.CTkFrame(ov, fg_color="transparent")
            inner.place(relx=0.5, rely=0.46, anchor="center")

            # Logo（找不到图片就跳过，不影响启动）
            self._overlay_logo = None
            try:
                from PIL import Image
                _base = os.path.dirname(os.path.abspath(sys.argv[0]))
                _mei = getattr(sys, '_MEIPASS', '')
                for d in (_base, _mei):
                    p = os.path.join(d, "app_icon_preview.png")
                    if os.path.isfile(p):
                        im = Image.open(p).convert("RGBA")
                        im.thumbnail((72, 72), Image.LANCZOS)
                        self._overlay_logo = ctk.CTkImage(
                            light_image=im, dark_image=im, size=im.size)
                        break
                if self._overlay_logo is not None:
                    ctk.CTkLabel(inner, text="", image=self._overlay_logo).pack(pady=(0, 14))
            except Exception:
                self._overlay_logo = None

            ctk.CTkLabel(
                inner, text=t("app.title"),
                font=ctk.CTkFont(size=18, weight="bold", family=FONT_UI),
                text_color=TEXT_PRIMARY).pack()

            lbl = ctk.CTkLabel(
                inner, text=t("app.preparing"),
                font=ctk.CTkFont(size=13, family=FONT_UI),
                text_color=TEXT_SECONDARY)
            lbl.pack(pady=(8, 0))

            bar = ctk.CTkProgressBar(inner, width=240, height=4,
                                     corner_radius=2, progress_color=ACCENT,
                                     fg_color="#E5E8EF")
            try:
                bar.configure(mode="determinate")
                bar.set(0)
            except Exception:
                pass
            bar.pack(pady=(14, 0))

            ov.lift()
            self._overlay = ov
            self._overlay_label = lbl
            self._overlay_bar = bar
        except Exception:
            self._overlay = None

    def _update_overlay(self):
        if self._overlay_bar is None:
            return
        try:
            total = max(1, self._prebuild_total)
            self._overlay_bar.set(min(1.0, self._prebuild_done / total))
            if self._overlay_label is not None and self._prebuild_total:
                self._overlay_label.configure(
                    text=f"{t('app.preparing')}  {self._prebuild_done}/{self._prebuild_total}")
        except Exception:
            pass

    def _start_prebuild(self):
        """后台静默构建所有还没入栈的页面。每页之间让出事件循环，保证窗口可响应。"""
        if self._prebuilding:
            return
        names = [n for n in self._PRELOAD_ORDER
                 if n != self._current_page and not self._is_stacked(n)]
        if not names:
            self._release_trust_guide()
            return
        self._prebuilding = True
        self._prebuild_paused = False
        self._prebuild_names = names
        self._prebuild_total = len(names)
        self._prebuild_done = 0
        self._prebuild_index = 0
        self._prebuild_t0 = time.monotonic()
        if PREBUILD_OVERLAY:
            self._build_overlay()
        self._prebuild_job = self.after(120, self._prebuild_step, 0)

    def _release_trust_guide(self):
        if getattr(self, "_trust_pending", False):
            self._trust_pending = False
            try:
                if not self.winfo_exists():
                    return
            except Exception:
                return
            self.after(400, self._check_first_launch_trust_guide)

    def _pause_prebuild(self):
        """用户要看某个还没建好的页面 → 先停下手上的预热，别和他抢主线程。"""
        if not self._prebuilding:
            return
        self._prebuild_paused = True
        if self._prebuild_job is not None:
            try:
                self.after_cancel(self._prebuild_job)
            except Exception:
                pass
            self._prebuild_job = None

    def _resume_prebuild(self):
        """用户那一页建完/显示完，隔一小会儿再接着预热。"""
        if not self._prebuilding or not self._prebuild_paused:
            return
        if not self.winfo_exists():
            return
        self._prebuild_paused = False
        if self._prebuild_index >= len(self._prebuild_names):
            self.after(60, self._finish_prebuild)
            return
        self._prebuild_job = self.after(160, self._prebuild_step, self._prebuild_index)

    def _prebuild_step(self, i):
        self._prebuild_job = None
        if not self.winfo_exists():
            return
        if self._prebuild_paused:
            return
        names = self._prebuild_names
        if i >= len(names):
            self.after(40, self._finish_prebuild)
            return
        name = names[i]
        # 用户可能已经提前点开了这一页
        if not self._is_stacked(name):
            try:
                page = self._get_or_create_page(name)
                if page is not None and not page.winfo_manager():
                    page.grid(row=0, column=0, sticky="nsew")
                    page.lower()
                    # 让 Tk 把这一页的几何与绘制一次性做完（这才是不再“现场重排”的关键）
                    self.update_idletasks()
            except Exception:
                pass
        self._prebuild_done = i + 1
        self._prebuild_index = i + 1
        self._update_overlay()
        self._prebuild_job = self.after(16, self._prebuild_step, i + 1)

    def _finish_prebuild(self):
        self._prebuilding = False
        self._prebuild_paused = False
        self._prebuild_names = []
        self._prebuild_job = None
        self._teardown_overlay()

    def _teardown_overlay(self):
        self._prebuilding = False
        self._prebuild_names = []
        ov, self._overlay = self._overlay, None
        self._overlay_label = None
        self._overlay_bar = None
        if ov is not None:
            try:
                ov.destroy()
            except Exception:
                pass
        # 保证当前页在最上层，并立刻把它画出来：
        # 否则这次重绘会落到用户的下一次点击上（开头第一下切页会多出 200ms+）。
        try:
            page = self._pages.get(self._current_page)
            if page is not None and page.winfo_manager():
                page.tkraise()
            self.update_idletasks()
        except Exception:
            pass
        # 预热期间用户点过的页面，现在才切过去（此时它已经构建好了，切换是零等待的）
        pending = getattr(self, "_pending_page", None)
        if pending:
            self._pending_page = None
            self._switch_page(pending)
        self._release_trust_guide()

    def _overlay_on_top(self):
        """切页时把遮罩重新提到最上层（预热还没结束时）。"""
        if self._overlay is not None:
            try:
                self._overlay.lift()
            except Exception:
                pass

    def _is_stacked(self, name):
        """页面是否已加入堆叠（已构建且已 grid 到容器中）"""
        page = self._pages.get(name)
        try:
            return page is not None and bool(page.winfo_manager())
        except Exception:
            return False

    # ── 窗口缩放：避免所有页面一起重排 ──

    def _on_configure(self, event):
        if getattr(event, "widget", None) is not self:
            return
        if self._prebuilding:
            # 预热期间尺寸变化会让遮罩和页面反复重排，直接忽略，预热结束后统一处理
            self._last_geom = (event.width, event.height)
            return
        size = (event.width, event.height)
        if size == self._last_geom:
            return
        if self._last_geom is None:      # 首次布局，不做处理
            self._last_geom = size
            return
        self._last_geom = size
        # 缩放过程中把非当前页移出容器，只让可见页参与重排
        self._unmap_hidden()
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        self._resize_job = self.after(600, self._after_resize)

    def _unmap_hidden(self):
        for name, page in self._pages.items():
            if name == self._current_page:
                continue
            try:
                if page.winfo_manager():
                    page.grid_remove()
            except Exception:
                pass

    def _after_resize(self):
        """缩放结束后立刻把所有页面放回容器并重排。

        之前是延后到“空闲”再逐页恢复，结果用户一直有鼠标动作时永远恢复不了，
        下一次切页又要现场重排（几百 ms，正是“加载感”的来源）。
        这里改成一次做完：缩放本身不频繁，宁可缩放后卡一下，也不让切页变慢。
        """
        self._resize_job = None
        restored = False
        for name in self._PRELOAD_ORDER:
            if name == self._current_page:
                continue
            page = self._pages.get(name)
            if page is None:
                continue
            try:
                if not page.winfo_manager():
                    page.grid(row=0, column=0, sticky="nsew")
                    page.lower()
                    restored = True
            except Exception:
                pass
        if restored:
            try:
                self.update_idletasks()
                page = self._pages.get(self._current_page)
                if page is not None:
                    page.tkraise()
            except Exception:
                pass

    def _check_first_launch_trust_guide(self):
        """首次启动时显示信任指南（每天提醒一次）"""
        # 用户可能在预热期间就把窗口关了，别在已销毁的根窗口上建对话框
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'user_config.json')
        show_trust = True
        try:
            if os.path.exists(config_path):
                with open(config_path, 'r', encoding='utf-8') as f:
                    cfg = json.load(f)
                hide_date = cfg.get('hide_trust_guide', None)
                if hide_date:
                    # 检查是否是今天的日期
                    today = datetime.date.today().isoformat()
                    show_trust = (hide_date != today)
        except Exception:
            pass
        if show_trust:
            try:
                from dialogs.antivirus_trust import AntivirusTrustDialog
                AntivirusTrustDialog(self)
            except Exception:
                pass

    def _on_closing(self):
        for page in self._pages.values():
            if hasattr(page, 'cleanup'):
                page.cleanup()
        self.destroy()

    def _get_or_create_page(self, name):
        page = self._pages.get(name)
        if page is None:
            factory = self._page_factories.get(name)
            if factory is None:
                return None
            page = factory()
            self._pages[name] = page
        return page

    def _switch_page(self, name, force=False):
        if self._current_page == name and not force:
            return
        if not hasattr(self, '_container') or not hasattr(self, '_page_factories'):
            self._current_page = name
            return

        # 启动预热还没结束
        if self._prebuilding and not force:
            if PREBUILD_OVERLAY:
                # 遮罩模式下界面被盖住，先记下来，预热完再切
                self._pending_page = name
                return
            # 静默模式：暂停后台预热，优先把用户点的这页建出来（之后恢复预热）
            self._pause_prebuild()
        # 语言切换时 force=True：销毁全部页面（含当前页），按新语言重建
        if force:
            # 先把正在跑的预热停干净，否则旧队列会在新语言下继续建页面，索引也会错位
            self._prebuilding = False
            self._prebuild_paused = False
            if self._prebuild_job is not None:
                try:
                    self.after_cancel(self._prebuild_job)
                except Exception:
                    pass
                self._prebuild_job = None
            self._prebuild_names = []
            for pid in list(self._pages):
                self._destroy_page(pid)
            page = self._get_or_create_page(name)
            if page is None:
                return
            page.grid(row=0, column=0, sticky="nsew")
            page.tkraise()
            self._current_page = name
            if hasattr(page, "on_show"):
                self.after(1, lambda p=page: self._safe_on_show(p))
            # 其余页面按新语言在后台重建，用户不点就看不到
            self.after(250, self._start_prebuild)
            return

        page = self._get_or_create_page(name)
        if page is None:
            return
        # 页面栈：所有已创建页面始终 grid 在同一格里，切换只做 tkraise（毫秒级），
        # 不再 grid_forget + grid，避免每次切换都整页重新布局（数百毫秒到 1s+）。
        if not page.winfo_manager():
            page.grid(row=0, column=0, sticky="nsew")
        page.tkraise()
        self._current_page = name
        # 启动预热还没结束时，别让页面盖住进度遮罩
        self._overlay_on_top()
        # 页面显示后再刷新设备等数据，避免抢占切换这一帧
        if hasattr(page, "on_show"):
            self.after(1, lambda p=page: self._safe_on_show(p))
        # 静默预热被这次点击打断了，等这一页画完再接着预热其余的
        if self._prebuilding and self._prebuild_paused:
            self.after(200, self._resume_prebuild)

    def _debug_dump_layout(self):
        """临时：把工作台页面的几何写文件，用于排查布局被裁切"""
        import tempfile
        lines = []

        def w(s):
            lines.append(s)

        try:
            w("window %dx%d" % (self.winfo_width(), self.winfo_height()))
            w("container %dx%d" % (self._container.winfo_width(), self._container.winfo_height()))
            page = self._pages.get("workspace")
            w("page %dx%d req=%dx%d" % (page.winfo_width(), page.winfo_height(),
                                        page.winfo_reqwidth(), page.winfo_reqheight()))
            body = None
            for c in page.winfo_children():
                gi = c.grid_info()
                if gi and gi.get("row") == 1:
                    body = c
                    break
            w("body %dx%d req=%dx%d" % (body.winfo_width(), body.winfo_height(),
                                        body.winfo_reqwidth(), body.winfo_reqheight()))
            for i in (0, 1):
                w("  col%d bbox=%s" % (i, body.grid_bbox(i, 0)))

            def walk(wd, depth=0):
                if depth > 6:
                    return
                if hasattr(wd, "_parent_canvas"):
                    cv = wd._parent_canvas
                    w("scroll parent=%dx%d canvas=%dx%d inner=%dx%d kids=%d" % (
                        wd._parent_frame.winfo_width(), wd._parent_frame.winfo_height(),
                        cv.winfo_width(), cv.winfo_height(),
                        wd.winfo_width(), wd.winfo_height(),
                        len(wd.winfo_children())))
                    for k in wd.winfo_children()[:3]:
                        w("   card %dx%d col=%s" % (k.winfo_width(), k.winfo_height(),
                                                    k.grid_info().get("column")))
                for k in wd.winfo_children():
                    walk(k, depth + 1)

            walk(page)
        except Exception as e:
            w("ERR %r" % (e,))

        path = os.path.join(tempfile.gettempdir(), "tp_layout.txt")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
        except Exception:
            pass

    def _safe_on_show(self, page):
        try:
            if page.winfo_exists():
                page.on_show()
        except Exception:
            pass

    def _destroy_page(self, name):
        page = self._pages.pop(name, None)
        if page is None:
            return
        try:
            if hasattr(page, 'cleanup'):
                page.cleanup()
        except Exception:
            pass
        try:
            page.grid_remove()
        except Exception:
            pass
        try:
            page.destroy()
        except Exception:
            pass
