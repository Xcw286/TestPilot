import customtkinter as ctk
import ctypes
import ctypes.wintypes
import re
import threading
import datetime
from tkinter import messagebox
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_END, ACCENT_LIGHT, ACCENT_HOVER,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, YELLOW, BLUE, RED, DIVIDER,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from adb_manager import ADBManager
from dialogs import (
    ADBQueryDialog, LogCaptureDialog, Bug2goReportDialog, APKInstallDialog,
    ScreenshotDialog, FileManagerDialog, MonkeyTestDialog, TempMonitorDialog,
    PackageListDialog, MemoryMonitorDialog, RecordScriptDialog,
    SeverityTableDialog, PushSODialog, SKUFlashDialog,
    register_log_capture, ask_yes_no,
)
from components.scrcpy_embed import ScrcpyEmbedController
import ui_thread
from lang import t


# 卡片 ID → 翻译 key 映射（id 用于点击路由，key 用于显示）
_CARDS = [
    ("device_info",   "ws.func.device_info"),
    ("skip_wizard",   "ws.func.skip_wizard"),
    ("log_capture",   "ws.func.log_capture"),
    ("bug2go",        "ws.func.bug2go"),
    ("install_apk",   "ws.func.install_apk"),
    ("file_mgr",      "ws.func.file_mgr"),
    ("monkey",        "ws.func.monkey"),
    ("push_so",       "ws.func.push_so"),
    ("flash_sku",     "ws.func.flash_sku"),
    ("temp",          "ws.func.temp"),
    ("memory",        "ws.func.memory"),
    ("root",          "ws.func.root"),
    ("accessibility", "ws.func.accessibility"),
    ("record",        "ws.func.record"),
    ("severity",      "ws.func.severity"),
]

_CARD_ICONS = [
    "📊", "🚀", "📝", "🐞", "📥", "📁", "🐵", "📦", "🔧", "🔥", "📈", "🔓", "🧹", "🎬", "📋",
]
_ICON_TINTS = [
    "#EEF0FF", "#E8F5E9", "#E8F9F0", "#FFF1E8",
    "#EAF2FF", "#E6FBF7", "#FEF6E6", "#FFECEC", "#F3E8FF",
    "#E8F9F0", "#FFF0F3", "#F0F4FF", "#FFF3E8", "#FFF8E1", "#F0F4FF",
]
# 需要「执行」按钮的卡片 ID
_EXECUTE_CARD_IDS = {"root", "accessibility", "skip_wizard"}

# 快捷操作列表 (translation_key, adb_command_or_special)
_OPS = [
    ("ws.ops.home",       "input keyevent 3"),
    ("ws.ops.back",       "input keyevent 4"),
    ("ws.ops.recent",     "input keyevent 187"),
    ("ws.ops.power",      "input keyevent 26"),
    ("ws.ops.vol_up",     "input keyevent 24"),
    ("ws.ops.vol_down",   "input keyevent 25"),
    ("ws.ops.screenshot", "@screenshot"),
    ("ws.ops.reboot",     "reboot"),
    ("ws.ops.packages",   "@packages"),
    ("ws.ops.screenrecord", "@screenrecord"),
]


class PageWorkspace(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master, fg_color=BG_COLOR, corner_radius=0)

        # scrcpy 嵌入控制器
        self._scrcpy_controller = ScrcpyEmbedController()

        # 记录当前投屏设备序列号（用于切换设备时自动重启投屏）
        self._prev_mirror_serial = None

        # 屏幕录制状态
        self._recording_proc = None      # screenrecord subprocess
        self._recording_remote = None    # 设备端临时文件路径
        self._recording_btn = None       # 录制按钮引用（动态切换文字）

        # 整体布局：顶部状态栏 + 下方左右分栏（左投屏 / 右功能）
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # ── 顶部设备状态栏（横跨全宽）──
        self._status_bar = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=RADIUS_LG,
                                        height=56, border_width=1, border_color=DIVIDER)
        self._status_bar.grid(row=0, column=0, sticky="ew", padx=24, pady=(16, 8))
        self._status_bar.grid_propagate(False)
        self._status_labels = {}
        self._status_timer = None
        self._status_render_key = None
        # 优化：立即显示占位文本，后台异步刷新数据
        self._init_status_bar_placeholder()
        # 使用更短的延迟快速刷新
        self.after(50, self._refresh_device_status)  # 从100ms减少到50ms

        # 启动时钟更新 - 立即显示初始时间
        self._clock_started = False
        self._init_clock_display()  # 立即显示初始时间
        self.after(100, self._start_clock)  # 从200ms减少到100ms

        # ── 主体区域：左侧投屏控制 + 右侧设备功能 ──
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=24, pady=(0, 16))
        body.grid_columnconfigure(0, weight=3, minsize=440)
        body.grid_columnconfigure(1, weight=2, minsize=400)
        body.grid_rowconfigure(0, weight=1)

        # ════════════════════════════════════════
        #  左侧：投屏 / 设备控制面板
        # ════════════════════════════════════════
        left_panel = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG,
                                  border_width=1, border_color=DIVIDER)
        left_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left_panel.grid_columnconfigure(0, weight=0, minsize=240)
        left_panel.grid_columnconfigure(1, weight=1)
        left_panel.grid_rowconfigure(0, weight=1)

        # ── 控制列 ──
        ctrl_col = ctk.CTkFrame(left_panel, fg_color="transparent")
        ctrl_col.grid(row=0, column=0, sticky="nsew", padx=(0, 0))

        # 投屏标题
        left_header = ctk.CTkFrame(ctrl_col, fg_color="transparent")
        left_header.pack(fill="x", padx=18, pady=(16, 8))
        ctk.CTkLabel(left_header, text="▎", font=ctk.CTkFont(size=20, weight="bold", family=FONT_UI),
                     text_color=ACCENT).pack(side="left")
        ctk.CTkLabel(left_header, text=t("ws.mirror.title"),
                     font=ctk.CTkFont(size=17, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left")
        ctk.CTkLabel(left_header, text=t("ws.mirror.subtitle"),
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_LIGHT).pack(side="left", padx=(8, 0), pady=(3, 0))

        # 设备选择行
        dev_sel = ctk.CTkFrame(ctrl_col, fg_color="transparent")
        dev_sel.pack(fill="x", padx=16, pady=(0, 10))

        dev_sel_top = ctk.CTkFrame(dev_sel, fg_color="transparent")
        dev_sel_top.pack(fill="x")
        ctk.CTkLabel(dev_sel_top, text=t("ws.mirror.target"),
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(side="left")
        self._btn_refresh_dev = ctk.CTkButton(
            dev_sel_top, text=t("ws.mirror.refresh"), width=52, height=26,
            corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
            hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=11, family=FONT_UI),
            command=self._refresh_mirror_devices
        )
        self._btn_refresh_dev.pack(side="right")

        self._mirror_device_menu = ctk.CTkOptionMenu(
            dev_sel, values=[t("ws.mirror.detecting")], height=36,
            corner_radius=RADIUS_MD, width=220,
            font=ctk.CTkFont(size=13, family=FONT_UI),
            fg_color=ACCENT_LIGHT, text_color=ACCENT,
            button_color="#B0BFF9", button_hover_color="#818CF8",
            dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY,
            dropdown_hover_color=ACCENT_LIGHT,
            dropdown_font=ctk.CTkFont(size=13, family=FONT_UI),
            command=lambda _: self._on_mirror_dev_changed()
        )
        self._mirror_device_menu.pack(anchor="w", pady=(4, 0))
        self._mirror_device_menu.set(t("ws.mirror.detecting"))
        # 优化：立即启动设备检测，不使用延迟
        self._refresh_mirror_devices()

        # 启动投屏大按钮
        self._btn_start_mirror = ctk.CTkButton(
            ctrl_col, text=t("ws.mirror.start"), height=48,
            corner_radius=RADIUS_MD, fg_color=ACCENT, hover_color=ACCENT_END,
            font=ctk.CTkFont(size=16, weight="bold", family=FONT_UI),
            command=self._start_mirror
        )
        self._btn_start_mirror.pack(fill="x", padx=16, pady=(4, 12))

        # 投屏状态提示
        self._mirror_status = ctk.CTkLabel(
            ctrl_col, text=t("ws.mirror.hint"),
            font=ctk.CTkFont(size=12, family="Microsoft YaHei"), text_color=TEXT_LIGHT,
            wraplength=220, justify="left"
        )
        self._mirror_status.pack(fill="x", padx=16, pady=(0, 4))

        # 投屏提示：息屏再投屏效果最佳
        self._mirror_tip = ctk.CTkLabel(
            ctrl_col, text=t("ws.mirror.tip"),
            font=ctk.CTkFont(size=13, weight="bold", family="Microsoft YaHei"), text_color="#D97706"
        )
        self._mirror_tip.pack(fill="x", padx=16, pady=(0, 4))

        # 设备屏幕尺寸
        self._mirror_resolution = ctk.CTkLabel(
            ctrl_col, text="",
            font=ctk.CTkFont(size=11, family="Microsoft YaHei"), text_color=TEXT_SECONDARY
        )
        self._mirror_resolution.pack(padx=16, pady=(0, 4))

        # 坐标信息（控制面板内显示，始终可见）
        self._mirror_coord_label = ctk.CTkLabel(
            ctrl_col, text="",
            font=ctk.CTkFont(size=11, family=FONT_MONO), text_color=ACCENT,
            anchor="w"
        )
        self._mirror_coord_label.pack(padx=16, pady=(0, 10), fill="x")

        # 设备系统显示开关
        dev_display_row = ctk.CTkFrame(ctrl_col, fg_color="transparent")
        dev_display_row.pack(fill="x", padx=16, pady=(0, 10))
        self._btn_pointer_loc = ctk.CTkButton(
            dev_display_row, text=t("ws.mirror.pointer_loc"), height=34, width=100,
            corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
            hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12, weight="bold", family="Times New Roman"),
            command=self._toggle_pointer_location
        )
        self._btn_pointer_loc.pack(side="left", padx=(0, 4), expand=True, fill="x")
        self._btn_show_touches = ctk.CTkButton(
            dev_display_row, text=t("ws.mirror.show_touches"), height=34, width=100,
            corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
            hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12, weight="bold", family="Times New Roman"),
            command=self._toggle_show_touches
        )
        self._btn_show_touches.pack(side="left", expand=True, fill="x")

        # 坐标追踪
        self._coord_overlay = None     # 镜像上方坐标信息条
        self._hook_active = False       # Win32 鼠标钩子是否激活
        self._hook_id = 0               # 钩子句柄
        self._hookCallback = None       # 保持回调引用防止被回收
        self._pending_touch = None      # 待更新的触摸数据
        self._touch_prev_x = None       # 上次触摸 X（计算速度用）
        self._touch_prev_y = None       # 上次触摸 Y
        self._touch_prev_time = 0       # 上次触摸时间戳
        self._pending_touch_is_device = False  # _pending_touch 中是否已是设备坐标
        self._getevent_process = None   # ADB getevent 子进程
        self._getevent_thread = None    # getevent 读取线程
        self._getevent_data = {}        # getevent 事件累积缓冲

        # 分隔线
        sep = ctk.CTkFrame(ctrl_col, height=1, fg_color=DIVIDER)
        sep.pack(fill="x", padx=16, pady=(0, 12))

        # ── 快捷操作 ──
        quick_col = ctk.CTkFrame(ctrl_col, fg_color="transparent")
        quick_col.pack(fill="both", expand=True, padx=16, pady=(0, 16))

        ops_header = ctk.CTkLabel(quick_col, text=t("ws.ops.title"),
                                  font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                                  text_color=TEXT_PRIMARY)
        ops_header.pack(anchor="w", pady=(0, 10))

        ops_grid = ctk.CTkFrame(quick_col, fg_color="transparent")
        ops_grid.pack(fill="x")
        cols = 2
        for i, (label_key, cmd) in enumerate(_OPS):
            r, c_idx = divmod(i, cols)
            if cmd == "@screenshot":
                action = self._quick_screenshot
            elif cmd == "@packages":
                action = self._quick_packages
            elif cmd == "@screenrecord":
                action = self._toggle_screenrecord
                self._recording_btn = None  # will set after btn creation
            else:
                action = lambda s=cmd: self._run_op(s)
            btn = ctk.CTkButton(
                ops_grid, text=t(label_key), height=36,
                corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12, family=FONT_UI),
                command=action
            )
            btn.grid(row=r, column=c_idx, padx=4, pady=4, sticky="ew")
            if cmd == "@screenrecord":
                self._recording_btn = btn
        for ci in range(cols):
            ops_grid.grid_columnconfigure(ci, weight=1)

        # ── 右侧通栏：嵌入式投屏容器 ──
        mirror_col = ctk.CTkFrame(left_panel, fg_color=CARD_BG,
                                  corner_radius=RADIUS_MD,
                                  border_width=1, border_color=DIVIDER)
        mirror_col.grid(row=0, column=1, sticky="nsew", padx=(0, 16), pady=16)
        mirror_col.grid_propagate(False)
        mirror_col.configure(width=320, height=400)
        self._mirror_placeholder = ctk.CTkLabel(
            mirror_col, text=t("ws.mirror.placeholder"),
            font=ctk.CTkFont(size=14, family=FONT_UI),
            text_color=TEXT_LIGHT, justify="center"
        )
        self._mirror_placeholder.place(relx=0.5, rely=0.5, anchor="center")
        self._mirror_embed_frame = mirror_col

        # ════════════════════════════════════════
        #  右侧：设备功能卡片
        # ════════════════════════════════════════
        right_panel = ctk.CTkFrame(body, fg_color="transparent")
        right_panel.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        right_panel.grid_rowconfigure(1, weight=1)
        right_panel.grid_columnconfigure(0, weight=1)

        cards_header = ctk.CTkFrame(right_panel, fg_color="transparent")
        cards_header.grid(row=0, column=0, sticky="ew", pady=(0, 2))
        ctk.CTkLabel(cards_header, text="▎", font=ctk.CTkFont(size=20, weight="bold", family=FONT_UI),
                     text_color=ACCENT).pack(side="left")
        ctk.CTkLabel(cards_header, text=t("ws.func.title"),
                     font=ctk.CTkFont(size=17, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left")
        ctk.CTkLabel(cards_header, text=t("ws.func.subtitle"),
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_LIGHT).pack(side="left", padx=(8, 0), pady=(3, 0))

        # ── 功能卡片网格（3列，可滚动）──
        cards_frame = ctk.CTkScrollableFrame(right_panel, fg_color="transparent")
        cards_frame.grid(row=1, column=0, sticky="nsew")
        cards_frame.grid_columnconfigure((0, 1, 2), weight=1, uniform="card")

        self._card_labels = []  # (title_lbl, btn, card_id)
        for i, (card_id, label_key) in enumerate(_CARDS):
            r, c = divmod(i, 3)
            card = ctk.CTkFrame(cards_frame, fg_color=CARD_BG, corner_radius=RADIUS_LG,
                                height=116, border_width=1, border_color=DIVIDER)
            card.grid(row=r, column=c, sticky="nsew", padx=8, pady=8)
            card.grid_propagate(False)

            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(expand=True)

            badge = ctk.CTkFrame(inner, width=48, height=48, corner_radius=24,
                                 fg_color=_ICON_TINTS[i % len(_ICON_TINTS)])
            badge.pack(pady=(0, 5))
            badge.pack_propagate(False)
            icon_lbl = ctk.CTkLabel(badge, text=_CARD_ICONS[i],
                                    font=ctk.CTkFont(size=20),
                                    anchor="center")
            icon_lbl.place(relx=0.5, rely=0.5, anchor="center")

            title_lbl = ctk.CTkLabel(inner, text=t(label_key),
                                     font=ctk.CTkFont(size=12, weight="bold", family="Times New Roman"),
                                     text_color=TEXT_PRIMARY)
            title_lbl.pack(pady=(0, 7))

            btn_text = t("ws.func.execute") if card_id in _EXECUTE_CARD_IDS else t("ws.func.open")
            btn = ctk.CTkButton(
                inner, text=btn_text,
                width=64, height=30,
                font=ctk.CTkFont(size=12, family=FONT_UI), fg_color=ACCENT,
                text_color="white", hover_color=ACCENT_END,
                corner_radius=RADIUS_SM,
                command=lambda cid=card_id: self._on_card_click(cid)
            )
            btn.pack()
            self._card_labels.append((title_lbl, btn, card_id))
            self._bind_card_hover(card, [inner, badge, icon_lbl, title_lbl], card_id)

    # ── 投屏相关方法 ──

    def _get_mirror_serial(self):
        dev = self._mirror_device_menu.get()
        return dev.split(" (")[0] if dev and dev != t("ws.mirror.no_dev") else None

    def _on_mirror_dev_changed(self):
        # 测试期间禁止切换设备投屏
        if getattr(self, '_prevent_auto_mirror', False):
            self._mirror_status.configure(text="[TestPilot] 投屏已暂停 (测试中)", text_color=YELLOW)
            return
        cur_serial = self._get_mirror_serial()
        if cur_serial and cur_serial != self._prev_mirror_serial:
            # 用户切换到了不同设备
            self._prev_mirror_serial = cur_serial
            if self._scrcpy_controller.is_active:
                self._stop_mirror()
                # 增加延迟确保旧 scrcpy 进程完全退出、窗口完全释放
                self.after(500, self._start_mirror)
            else:
                self._mirror_status.configure(text=t("ws.mirror.ready"), text_color=TEXT_SECONDARY)
        elif not self._scrcpy_controller.is_active:
            self._mirror_status.configure(text=t("ws.mirror.ready"), text_color=TEXT_SECONDARY)

    def on_show(self):
        """页面切换到前台时刷新投屏目标设备。

        已有设备时采用“静默后台刷新”：不把目标行重置为“检测中”，
        避免每次切回工作台都重跑检测/自动投屏链而产成的闪烁与加载观感。
        """
        try:
            self._refresh_mirror_devices(silent=self._mirror_has_real_devices())
        except Exception:
            pass

    def _mirror_has_real_devices(self):
        """当前下拉列表中是否已有真实设备（非“检测中/未检测到”占位）"""
        try:
            values = self._mirror_device_menu.cget("values") or []
            placeholders = {t("ws.mirror.detecting"), t("ws.mirror.no_dev")}
            return any(v and v not in placeholders for v in values)
        except Exception:
            return False

    def _refresh_mirror_devices(self, silent=False):
        if not hasattr(self, '_mirror_device_menu') or not self._mirror_device_menu.winfo_exists():
            return
        # 连续切页时不重复发起 adb 查询（每次 adb devices 约 100~700ms）
        if getattr(self, '_mirror_dev_refreshing', False):
            return
        self._mirror_dev_refreshing = True
        if not silent:
            self._btn_refresh_dev.configure(state="disabled", text=t("ws.mirror.detecting"))
            self._mirror_device_menu.set(t("ws.mirror.detecting"))

        def task():
            devices = []
            try:
                devices = ADBManager.list_devices()
            except Exception:
                pass
            # 始终回调更新 UI（即使失败也要恢复按钮状态）。
            # 用 ui_thread.post 而不是裸 after：页面在主线程进入 mainloop 之前
            # 就开始刷新时，裸 after 会抛 RuntimeError，回调丢掉后
            # “检测中…” 与禁用的刷新按钮会永久卡住。
            if not ui_thread.post(
                    self, lambda d=devices: self._update_mirror_device_list(d, silent=silent)):
                self._mirror_dev_refreshing = False
        threading.Thread(target=task, daemon=True).start()

    def _update_mirror_device_list(self, devices, silent=False):
        self._mirror_dev_refreshing = False
        try:
            if not self._mirror_device_menu.winfo_exists():
                return
        except Exception:
            return
        if not silent:
            self._btn_refresh_dev.configure(state="normal", text=t("ws.mirror.refresh"))
        if not devices:
            self._mirror_device_menu.configure(values=[t("ws.mirror.no_dev")])
            self._mirror_device_menu.set(t("ws.mirror.no_dev"))
            self._mirror_status.configure(text=t("ws.mirror.no_device"), text_color=RED)
            return
        dev_vals = [f"{d['serial']} ({d.get('build_name') or d.get('model', '')})" for d in devices]
        self._mirror_device_menu.configure(values=dev_vals)
        # 静默刷新时尽量保留用户当前选择，避免选中项被重置
        cur = self._mirror_device_menu.get()
        if not (silent and cur in dev_vals):
            self._mirror_device_menu.set(dev_vals[0])
        self._mirror_status.configure(
            text=t("ws.mirror.detected").format(n=len(devices)), text_color=GREEN)

        # 仅首次检测到设备且投屏未激活时自动启动一次；之后切回工作台不再重复自动投屏
        if (not self._scrcpy_controller.is_active
                and not getattr(self, '_prevent_auto_mirror', False)
                and not getattr(self, '_mirror_auto_started', False)):
            self._mirror_auto_started = True
            self._prev_mirror_serial = self._get_mirror_serial()
            self.after(300, self._start_mirror)

    def _start_mirror(self):
        # 测试期间禁止启动投屏
        if getattr(self, '_prevent_auto_mirror', False):
            self._mirror_status.configure(text="[TestPilot] 投屏已暂停 (测试中)", text_color=YELLOW)
            return
        serial = self._get_mirror_serial()
        if not serial:
            self._mirror_status.configure(text=t("ws.mirror.no_device"), text_color=RED)
            return

        if self._scrcpy_controller.is_active:
            self._stop_mirror()
            return

        self._btn_start_mirror.configure(state="disabled", text=t("ws.mirror.starting"))
        self._mirror_status.configure(text=t("ws.mirror.starting_msg"), text_color=ACCENT)

        # 直接延迟执行，无需创建新线程
        self.after(200, self._do_start_embed)

    def _do_start_embed(self):
        serial = self._get_mirror_serial()
        if not serial:
            self._on_mirror_done(False, t("ws.mirror.no_device"))
            return

        if hasattr(self, '_mirror_embed_frame') and self._mirror_embed_frame:
            try:
                self._mirror_embed_frame.update_idletasks()
            except Exception:
                pass

        if hasattr(self, '_mirror_placeholder') and self._mirror_placeholder:
            try:
                self._mirror_placeholder.place_forget()
            except Exception:
                pass

        # 确保容器尺寸已稳定（设备切换后容器可能需要重新布局）
        self.after(200, lambda: self._do_start_embed_inner(serial))

    def _do_start_embed_inner(self, serial):
        if hasattr(self, '_mirror_embed_frame') and self._mirror_embed_frame:
            try:
                self._mirror_embed_frame.update_idletasks()
            except Exception:
                pass

        ok, msg = self._scrcpy_controller.start(
            serial, self._mirror_embed_frame
        )
        self._on_mirror_done(ok, msg)

    def _on_mirror_done(self, ok, msg):
        if ok:
            self._btn_start_mirror.configure(
                state="normal",
                text=t("ws.mirror.stop"),
                fg_color="#F53F3F",
                hover_color="#D9363E",
            )
            self._mirror_status.configure(text=t("ws.mirror.embedded"), text_color=GREEN)
            # 创建坐标信息条并启动鼠标钩子
            self.after(300, self._init_coord_tracking)
        else:
            self._btn_start_mirror.configure(
                state="normal",
                text=t("ws.mirror.start"),
                fg_color=ACCENT,
                hover_color=ACCENT_END,
            )
            self._mirror_status.configure(text=f"❌ {msg}", text_color=RED)

    def _stop_mirror(self):
        self._remove_coord_overlay()
        self._scrcpy_controller.stop()
        self._btn_start_mirror.configure(
            state="normal",
            text=t("ws.mirror.start"),
            fg_color=ACCENT,
            hover_color=ACCENT_END,
        )
        self._mirror_status.configure(text=t("ws.mirror.stopped"), text_color=TEXT_SECONDARY)
        self._mirror_resolution.configure(text="")
        if hasattr(self, '_mirror_coord_label'):
            try:
                self._mirror_coord_label.configure(text="")
            except Exception:
                pass
        if hasattr(self, '_mirror_placeholder') and self._mirror_embed_frame:
            try:
                self._mirror_placeholder.place(relx=0.5, rely=0.5, anchor="center")
            except Exception:
                pass

    def cleanup(self):
        self._remove_coord_overlay()
        self._scrcpy_controller.stop()

    # ── 坐标追踪（镜像覆盖信息条 + Win32 鼠标钩子）──

    def _init_coord_tracking(self):
        """初始化坐标追踪：创建覆盖信息条并启动 ADB getevent 流"""
        if not self._scrcpy_controller.is_started:
            self._coord_retry_count = getattr(self, '_coord_retry_count', 0) + 1
            if self._coord_retry_count < 30:
                self.after(500, self._init_coord_tracking)
            return
        self._coord_retry_count = 0
        self._update_resolution_display()
        self._create_coord_overlay()
        self._start_getevent_stream()

    def _update_resolution_display(self):
        """更新设备屏幕尺寸标签"""
        res = self._scrcpy_controller.device_resolution
        if res:
            self._mirror_resolution.configure(
                text=t("ws.mirror.resolution").format(w=res[0], h=res[1]))
        else:
            self._mirror_resolution.configure(text=t("ws.mirror.no_resolution"))

    def _create_coord_overlay(self):
        """在 scrcpy 镜像上方创建浮动坐标信息条（Toplevel 悬浮窗口，鼠标穿透）"""
        if self._coord_overlay is not None:
            return
        if not self._scrcpy_controller.is_started:
            return
        geo = self._scrcpy_controller.expected_geometry
        container = self._mirror_embed_frame
        if not geo or not container or not container.winfo_exists():
            self.after(300, self._create_coord_overlay)
            return
        ox, oy, rw, _rh = geo
        if rw < 50:
            self.after(300, self._create_coord_overlay)
            return

        # 使用 tkinter 坐标计算屏幕位置（避免 DPI 缩放问题）
        container.update_idletasks()
        sx = container.winfo_rootx() + ox
        sy = container.winfo_rooty() + oy

        # 创建浮动窗口：先隐藏，定位好后再显示（避免闪现到 0,0）
        overlay = ctk.CTkToplevel(self)
        overlay.withdraw()
        overlay.overrideredirect(True)
        overlay.attributes('-topmost', True)
        overlay.configure(fg_color='#1A1A1A')  # 修复：移除alpha通道，Tkinter不支持8位颜色
        overlay.geometry(f'{rw}x28+{sx}+{sy}')
        overlay.update_idletasks()

        # 鼠标穿透（WS_EX_TRANSPARENT | WS_EX_LAYERED）
        user32 = ctypes.windll.user32
        ov_hwnd = overlay.winfo_id()
        _GWL_EX = -20
        ex = user32.GetWindowLongW(ov_hwnd, _GWL_EX)
        user32.SetWindowLongW(ov_hwnd, _GWL_EX, ex | 0x20 | 0x80000)

        # 信息文字
        self._coord_info_var = ctk.StringVar(
            value="X: --  Y: --  Xv: 0.0  Yv: 0.0  Pts: 0  Size: 0.00")
        ctk.CTkLabel(overlay, textvariable=self._coord_info_var,
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color="white", anchor="w",
                     fg_color="transparent").pack(side="left", padx=8,
                                                  fill="x", expand=True)
        self._coord_overlay = overlay
        overlay.deiconify()  # 定位完成后再显示

    def _update_overlay_position(self):
        """更新浮动信息条位置，对齐 scrcpy 窗口"""
        if self._coord_overlay is None or not self._scrcpy_controller.is_started:
            return
        geo = self._scrcpy_controller.expected_geometry
        container = self._mirror_embed_frame
        if not geo or not container:
            return
        ox, oy, rw, _rh = geo
        if rw < 50:
            return
        try:
            container.update_idletasks()
            sx = container.winfo_rootx() + ox
            sy = container.winfo_rooty() + oy
            self._coord_overlay.geometry(f'{rw}x28+{sx}+{sy}')
        except Exception:
            pass

    def _remove_coord_overlay(self):
        """移除坐标信息条"""
        self._stop_getevent_stream()
        self._touch_prev_x = None
        self._touch_prev_y = None
        self._touch_prev_time = 0
        self._pending_touch_is_device = False
        if self._coord_overlay is not None:
            try:
                self._coord_overlay.destroy()
            except Exception:
                pass
            self._coord_overlay = None

    def _start_getevent_stream(self):
        """启动 ADB getevent 流，从设备输入子系统直接捕获触摸坐标"""
        if self._getevent_process is not None:
            return
        serial = self._get_mirror_serial()
        if not serial:
            return

        import subprocess as _sp
        import re as _re

        adb = ADBManager.get_adb_path()
        cmd = [adb, "-s", serial, "shell", "getevent", "-lt"]
        try:
            self._getevent_process = _sp.Popen(
                cmd, stdout=_sp.PIPE, stderr=_sp.DEVNULL,
                text=True, encoding="utf-8", errors="replace",
                bufsize=1
            )
        except Exception:
            self._getevent_process = None
            return

        self._getevent_data = {}
        self._hook_active = True
        proc = self._getevent_process

        def _reader():
            try:
                for line in proc.stdout:
                    if not self._hook_active:
                        break
                    line = line.strip()
                    if not line:
                        continue
                    # 解析 ABS_MT_POSITION_X
                    m = _re.search(r'ABS_MT_POSITION_X\s+([0-9a-f]+)', line)
                    if m:
                        self._getevent_data['x'] = int(m.group(1), 16)
                        continue
                    # 解析 ABS_MT_POSITION_Y
                    m = _re.search(r'ABS_MT_POSITION_Y\s+([0-9a-f]+)', line)
                    if m:
                        self._getevent_data['y'] = int(m.group(1), 16)
                        continue
                    # 解析 ABS_MT_TOUCH_MAJOR
                    m = _re.search(r'ABS_MT_TOUCH_MAJOR\s+([0-9a-f]+)', line)
                    if m:
                        self._getevent_data['major'] = int(m.group(1), 16)
                        continue
                    # 解析 ABS_MT_PRESSURE
                    m = _re.search(r'ABS_MT_PRESSURE\s+([0-9a-f]+)', line)
                    if m:
                        self._getevent_data['pressure'] = int(m.group(1), 16)
                        continue
                    # 解析 BTN_TOUCH
                    if 'BTN_TOUCH' in line:
                        self._getevent_data['touching'] = 'DOWN' in line
                        continue
                    # SYN_REPORT → 一帧数据完整，刷新显示
                    if 'SYN_REPORT' in line:
                        d = self._getevent_data
                        if d.get('touching') and 'x' in d and 'y' in d:
                            self._pending_touch = (d['x'], d['y'])
                            self._pending_touch_is_device = True
                            try:
                                self.winfo_toplevel().after(0, self._flush_touch)
                            except Exception:
                                pass
            except Exception:
                pass
            self._hook_active = False

        self._getevent_thread = threading.Thread(target=_reader, daemon=True)
        self._getevent_thread.start()
        self._schedule_coord_flush()

    def _stop_getevent_stream(self):
        """停止 ADB getevent 流"""
        self._hook_active = False
        if self._getevent_process:
            try:
                self._getevent_process.kill()
                self._getevent_process.wait(timeout=2)
            except Exception:
                pass
            self._getevent_process = None
        self._getevent_thread = None
        self._pending_touch = None

    def _schedule_coord_flush(self):
        """定期刷新坐标显示"""
        if not self._hook_active:
            return
        self._flush_touch()
        self._update_overlay_position()
        self.after(50, self._schedule_coord_flush)

    def _flush_touch(self):
        """将挂起的触摸数据更新到覆盖信息条"""
        if self._pending_touch is None:
            return
        raw_x, raw_y = self._pending_touch
        is_device = self._pending_touch_is_device
        self._pending_touch = None
        self._pending_touch_is_device = False

        import time as _t
        now = _t.time()

        if is_device:
            # getevent 提供的设备原生坐标（已是设备屏幕像素）
            dx, dy = int(raw_x), int(raw_y)
            # 计算速度（设备坐标系，像素/秒）
            vx, vy = 0.0, 0.0
            if self._touch_prev_x is not None and self._touch_prev_time > 0:
                dt = now - self._touch_prev_time
                if dt > 0:
                    vx = (dx - self._touch_prev_x) / dt
                    vy = (dy - self._touch_prev_y) / dt
            self._touch_prev_x = dx
            self._touch_prev_y = dy
            self._touch_prev_time = now
            # 触摸大小（基于 getevent 的 major / pressure）
            ge_data = getattr(self, '_getevent_data', {})
            major = ge_data.get('major', 0)
            pressure = ge_data.get('pressure', 0)
            if major > 0:
                touch_size = min(1.0, major / 50.0)
            elif pressure > 0:
                touch_size = min(1.0, pressure / 100.0)
            else:
                touch_size = 1.0
            info = (f"X: {dx}  Y: {dy}  "
                    f"Xv: {vx:.1f}  Yv: {vy:.1f}  "
                    f"Pts: 1  Size: {touch_size:.2f}")
        else:
            # 屏幕坐标（鼠标钩子回退路径）
            screen_x, screen_y = raw_x, raw_y
            vx, vy = 0.0, 0.0
            if self._touch_prev_x is not None and self._touch_prev_time > 0:
                dt = now - self._touch_prev_time
                if dt > 0:
                    vx = (screen_x - self._touch_prev_x) / dt
                    vy = (screen_y - self._touch_prev_y) / dt
            self._touch_prev_x = screen_x
            self._touch_prev_y = screen_y
            self._touch_prev_time = now
            device_coords = self._screen_to_device(screen_x, screen_y)
            if device_coords:
                dx, dy = device_coords
                geo = self._scrcpy_controller.expected_geometry
                if geo:
                    _, _, rw, rh = geo
                    cx, cy = rw / 2, rh / 2
                    dist = ((screen_x - geo[0] - cx) ** 2 +
                            (screen_y - geo[1] - cy) ** 2) ** 0.5
                    max_dist = (cx ** 2 + cy ** 2) ** 0.5 or 1
                    touch_size = max(0.1, 1.0 - 0.8 * dist / max_dist)
                else:
                    touch_size = 1.0
                info = (f"X: {dx:.1f}  Y: {dy:.1f}  "
                        f"Xv: {vx:.1f}  Yv: {vy:.1f}  "
                        f"Pts: 1  Size: {touch_size:.2f}")
            else:
                info = (f"X: --  Y: --  "
                        f"Xv: {vx:.1f}  Yv: {vy:.1f}  "
                        f"Pts: 0  Size: 0.00")

        try:
            self._coord_info_var.set(info)
        except Exception:
            pass
        try:
            if hasattr(self, '_mirror_coord_label') and self._mirror_coord_label.winfo_exists():
                self._mirror_coord_label.configure(text=info)
        except Exception:
            pass

    def _screen_to_device(self, screen_x: int, screen_y: int) -> tuple[int, int] | None:
        """将屏幕绝对坐标映射为设备屏幕坐标"""
        geo = self._scrcpy_controller.expected_geometry
        res = self._scrcpy_controller.device_resolution
        if not geo or not res:
            return None
        hwnd = self._scrcpy_controller._scrcpy_hwnd
        if not hwnd:
            return None

        ox, oy, rw, rh = geo
        if rw <= 0 or rh <= 0 or res[0] <= 0 or res[1] <= 0:
            return None

        user32 = ctypes.windll.user32
        pt = ctypes.wintypes.POINT(int(screen_x), int(screen_y))
        container_hwnd = int(user32.GetParent(hwnd) or 0)
        if container_hwnd:
            user32.ScreenToClient(container_hwnd, ctypes.byref(pt))
        else:
            user32.ScreenToClient(hwnd, ctypes.byref(pt))

        local_x = pt.x - ox
        local_y = pt.y - oy
        if local_x < 0 or local_x >= rw or local_y < 0 or local_y >= rh:
            return None

        dx = int(local_x * res[0] / rw)
        dy = int(local_y * res[1] / rh)
        dx = max(0, min(dx, res[0] - 1))
        dy = max(0, min(dy, res[1] - 1))
        return dx, dy

    def _toggle_pointer_location(self):
        """切换设备「指针位置」叠加层（Android 开发者选项）"""
        serial = self._get_mirror_serial()
        if not serial:
            return
        def _task():
            _, val = ADBManager.run_command(
                serial, "settings get system pointer_location")
            current = (val or "").strip()
            new_val = "0" if current == "1" else "1"
            ADBManager.run_command(
                serial, f"settings put system pointer_location {new_val}")
            status_key = "ws.mirror.pointer_loc_on" if new_val == "1" else "ws.mirror.pointer_loc_off"
            self.after(0, lambda: self._mirror_status.configure(
                text=t(status_key), text_color=GREEN))
        threading.Thread(target=_task, daemon=True).start()

    def _toggle_show_touches(self):
        """切换设备「显示触摸操作」指示器"""
        serial = self._get_mirror_serial()
        if not serial:
            return
        def _task():
            _, val = ADBManager.run_command(
                serial, "settings get system show_touches")
            current = (val or "").strip()
            new_val = "0" if current == "1" else "1"
            ADBManager.run_command(
                serial, f"settings put system show_touches {new_val}")
            status_key = "ws.mirror.touches_on" if new_val == "1" else "ws.mirror.touches_off"
            self.after(0, lambda: self._mirror_status.configure(
                text=t(status_key), text_color=GREEN))
        threading.Thread(target=_task, daemon=True).start()

    def _run_op(self, cmd):
        serial = self._get_mirror_serial()
        if not serial:
            self._mirror_status.configure(text=t("ws.mirror.no_device"), text_color=RED)
            return
        self._mirror_status.configure(text=t("ws.mirror.running").format(cmd=cmd), text_color=ACCENT)

        def task():
            ok, out = ADBManager.run_command(serial, cmd)
            icon = "\u2705" if ok else "\u274c"
            self.after(0, lambda: self._mirror_status.configure(
                text=f"{icon} {cmd}", text_color=GREEN if ok else RED))
        threading.Thread(target=task, daemon=True).start()

    def _quick_screenshot(self):
        serial = self._get_mirror_serial()
        if not serial:
            self._mirror_status.configure(text=t("ws.mirror.no_device"), text_color=RED)
            return
        self._mirror_status.configure(text=t("ws.mirror.saving"), text_color=ACCENT)

        import datetime
        import os
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        save_dir = os.path.join(os.path.expanduser("~"), "Pictures", "Screenshots")
        os.makedirs(save_dir, exist_ok=True)
        save_path = os.path.join(save_dir, f"screenshot_{ts}.png")

        def task():
            ok, msg = ADBManager.screenshot(serial, save_path)
            if ok:
                self.after(0, lambda: self._mirror_status.configure(
                    text=t("ws.mirror.screenshot").format(p=save_path), text_color=GREEN))
            else:
                self.after(0, lambda: self._mirror_status.configure(
                    text=t("ws.mirror.screenshot_err").format(m=msg), text_color=RED))
        threading.Thread(target=task, daemon=True).start()

    def _quick_packages(self):
        root = self.winfo_toplevel()
        dialog = PackageListDialog(root)
        dialog.lift()
        dialog.focus_force()

    def _toggle_screenrecord(self):
        """切换屏幕录制的 开始/停止 状态"""
        if self._recording_proc is not None:
            self._stop_screenrecord()
        else:
            self._start_screenrecord()

    def _start_screenrecord(self):
        serial = self._get_mirror_serial()
        if not serial:
            self._mirror_status.configure(text=t("ws.mirror.no_device"), text_color=RED)
            return

        import datetime
        import os
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        save_dir = os.path.join(os.path.expanduser("~"), "Videos", "ScreenRecords")
        os.makedirs(save_dir, exist_ok=True)
        self._recording_save_path = os.path.join(save_dir, f"record_{ts}.mp4")

        self._mirror_status.configure(text=t("ws.record.starting"), text_color=ACCENT)
        if self._recording_btn:
            self._recording_btn.configure(text=t("ws.ops.screenrecord_stop"),
                                          fg_color="#FFECEC", text_color="#E81123",
                                          hover_color="#FDD")

        def task():
            ok, proc_or_msg, remote = ADBManager.start_screenrecord(serial)
            if ok:
                self._recording_proc = proc_or_msg
                self._recording_remote = remote
                self.after(0, lambda: self._mirror_status.configure(
                    text=t("ws.record.recording"), text_color="#E81123"))
            else:
                self.after(0, lambda: self._mirror_status.configure(
                    text=t("ws.record.fail").format(m=proc_or_msg), text_color=RED))
                self.after(0, self._reset_record_btn)
        threading.Thread(target=task, daemon=True).start()

    def _stop_screenrecord(self):
        serial = self._get_mirror_serial()
        proc = self._recording_proc
        remote = self._recording_remote
        save_path = self._recording_save_path
        if not serial or not proc:
            return

        self._recording_proc = None
        self._recording_remote = None
        self._mirror_status.configure(text=t("ws.record.stopping"), text_color=YELLOW)
        if self._recording_btn:
            self._recording_btn.configure(state="disabled")

        def task():
            ok, result = ADBManager.stop_screenrecord(serial, proc, remote, save_path)
            if ok:
                self.after(0, lambda: self._mirror_status.configure(
                    text=t("ws.record.saved").format(p=result), text_color=GREEN))
            else:
                self.after(0, lambda: self._mirror_status.configure(
                    text=t("ws.record.stop_err").format(m=result), text_color=RED))
            self.after(0, self._reset_record_btn)
        threading.Thread(target=task, daemon=True).start()

    def _reset_record_btn(self):
        """重置录制按钮为默认状态"""
        if self._recording_btn:
            self._recording_btn.configure(
                text=t("ws.ops.screenrecord"), state="normal",
                fg_color=ACCENT_LIGHT, text_color=ACCENT, hover_color=ACCENT_HOVER)

    def _grant_root(self):
        serial = self._get_mirror_serial()
        if not serial:
            self._mirror_status.configure(text=t("ws.mirror.no_device"), text_color=RED)
            return
        self._mirror_status.configure(text=t("ws.root.executing"), text_color=ACCENT)

        def task():
            ok, msg = ADBManager.grant_root(serial)

            def _show_result():
                if ok:
                    self._mirror_status.configure(text=f"✅ {msg}", text_color=GREEN)
                    messagebox.showinfo(t("ws.root.title_ok"),
                                        t("ws.root.msg_ok").format(m=msg),
                                        parent=self.winfo_toplevel())
                else:
                    self._mirror_status.configure(text=f"❌ {msg}", text_color=RED)
                    messagebox.showerror(t("ws.root.title_fail"),
                                         t("ws.root.msg_fail").format(m=msg),
                                         parent=self.winfo_toplevel())
            self.after(0, _show_result)
        threading.Thread(target=task, daemon=True).start()

    def _clear_accessibility(self):
        serial = self._get_mirror_serial()
        if not serial:
            self._mirror_status.configure(text=t("ws.mirror.no_device"), text_color=RED)
            return
        self._mirror_status.configure(text=t("ws.a11y.clearing"), text_color=ACCENT)

        def task():
            steps = [
                (t("ws.a11y.step1"),
                 "settings put secure enabled_accessibility_services null"),
                (t("ws.a11y.step2"),
                 "settings put secure accessibility_enabled 0"),
            ]
            for desc, cmd in steps:
                ok, _ = ADBManager.run_command(serial, cmd)
                if not ok:
                    self.after(0, lambda d=desc: self._mirror_status.configure(
                        text=t("ws.a11y.fail").format(d=d), text_color=RED))
                    return
            ok1, sv1 = ADBManager.run_command(
                serial, "settings get secure enabled_accessibility_services")
            ok2, sv2 = ADBManager.run_command(
                serial, "settings get secure accessibility_enabled")
            sv1 = (sv1 or "").strip()
            sv2 = (sv2 or "").strip()
            if (not sv1 or sv1 == "null") and sv2 == "0":
                def _show_success():
                    self._mirror_status.configure(
                        text=t("ws.a11y.done"), text_color=GREEN)
                    messagebox.showinfo(t("ws.a11y.title_done"),
                                        t("ws.a11y.msg_done"),
                                        parent=self.winfo_toplevel())
                self.after(0, _show_success)
            else:
                def _show_warning():
                    self._mirror_status.configure(
                        text=t("ws.a11y.warning").format(s1=sv1, s2=sv2),
                        text_color=YELLOW)
                    messagebox.showwarning(t("ws.a11y.title_warn"),
                                           t("ws.a11y.msg_warn").format(s1=sv1, s2=sv2),
                                           parent=self.winfo_toplevel())
                self.after(0, _show_warning)
        threading.Thread(target=task, daemon=True).start()

    def _skip_setup_wizard(self):
        """跳过开机向导"""
        serial = self._get_mirror_serial()
        if not serial:
            self._mirror_status.configure(text=t("ws.mirror.no_device"), text_color=RED)
            return
        
        # 确认弹窗（使用自定义对话框支持双语）
        confirmed = ask_yes_no(
            self.winfo_toplevel(),
            t("ws.wizard.confirm_title"),
            t("ws.wizard.confirm_msg"),
            yes_text=t("common.yes"),
            no_text=t("common.no")
        )
        if not confirmed:
            return
        
        self._mirror_status.configure(text=t("ws.wizard.running"), text_color=ACCENT)

        def task():
            import time as _time
            
            # 执行跳过开机向导命令
            steps = [
                ("Set language to English (US)", "settings put system system_locales en-US"),
                ("Set device_provisioned", "settings put global device_provisioned 1"),
                ("Set user_setup_complete", "settings put secure user_setup_complete 1"),
                ("Set setup_wizard_has_run", "settings put global setup_wizard_has_run 1"),
                ("Set setup_wizard_completed (Android12+)", "settings put global setup_wizard_completed 1"),
                ("Stop setup wizard", "am force-stop com.google.android.setupwizard"),
            ]
            for desc, cmd in steps:
                ok, msg = ADBManager.run_command(serial, cmd)
                if not ok:
                    def _show_fail(d=desc, m=msg):
                        self._mirror_status.configure(text=f"❌ {d} failed: {m}", text_color=RED)
                    self.after(0, _show_fail)
                    return
                _time.sleep(0.5)
            
            # 重启设备
            self.after(0, lambda: self._mirror_status.configure(text=t("ws.wizard.rebooting"), text_color=ACCENT))
            ADBManager.run_command(serial, "reboot")
            _time.sleep(2)
            
            def _show_success():
                self._mirror_status.configure(text=t("ws.wizard.done"), text_color=GREEN)
                messagebox.showinfo(t("ws.wizard.success_title"),
                                    t("ws.wizard.success_msg"),
                                    parent=self.winfo_toplevel())
            self.after(0, _show_success)
        threading.Thread(target=task, daemon=True).start()

    # ── 卡片交互方法 ──

    def _bind_card_hover(self, card, labels, card_id):
        def on_enter(_=None):
            card.configure(border_color=ACCENT)
        def on_leave(_=None):
            try:
                w = card.winfo_containing(*card.winfo_pointerxy())
            except Exception:
                w = None
            while w is not None:
                if w == card:
                    return
                w = getattr(w, "master", None)
            card.configure(border_color=DIVIDER)
        for w in [card] + labels:
            w.configure(cursor="hand2")
            w.bind("<Enter>", on_enter)
            w.bind("<Leave>", on_leave)
            w.bind("<Button-1>", lambda e, cid=card_id: self._on_card_click(cid))

    def _on_card_click(self, card_id):
        root = self.winfo_toplevel()
        if card_id == "root":
            self._grant_root()
            return
        if card_id == "accessibility":
            self._clear_accessibility()
            return
        if card_id == "skip_wizard":
            self._skip_setup_wizard()
            return
        _dlg_map = {
            "device_info": ADBQueryDialog,
            "log_capture": LogCaptureDialog,
            "bug2go":      Bug2goReportDialog,
            "install_apk": APKInstallDialog,
            "file_mgr":    FileManagerDialog,
            "monkey":      MonkeyTestDialog,
            "push_so":     PushSODialog,
            "flash_sku":   SKUFlashDialog,
            "temp":        TempMonitorDialog,
            "memory":      MemoryMonitorDialog,
            "record":      RecordScriptDialog,
            "severity":    SeverityTableDialog,
        }
        cls = _dlg_map.get(card_id)
        if cls:
            dialog = cls(root)
            # Register LogCaptureDialog instance for external access
            if cls == LogCaptureDialog:
                register_log_capture(dialog)
            dialog.lift()
            dialog.focus_force()

    # ── 状态栏方法 ──

    # ── 状态栏和时钟的立即初始化方法 ──

    def _init_status_bar_placeholder(self):
        """立即显示状态栏占位符，避免空白"""
        # 创建所有必要的标签（避免后续KeyError）
        if 'status' not in self._status_labels:
            # 设备状态
            placeholder = ctk.CTkLabel(
                self._status_bar,
                text="● " + t("ws.status.detecting"),
                font=ctk.CTkFont(size=13, family=FONT_UI),
                text_color=TEXT_LIGHT
            )
            placeholder.pack(side="left", padx=(20, 0))
            self._status_labels['status'] = placeholder
            
            # 预留其他标签位置（初始为空）
            for key in ['device', 'android', 'battery', 'usb', 'more']:
                lbl = ctk.CTkLabel(self._status_bar, text="", font=ctk.CTkFont(size=14, family=FONT_UI))
                self._status_labels[key] = lbl
            
            # 刷新按钮
            refresh_btn = ctk.CTkButton(
                self._status_bar, text=t("ws.status.refresh"),
                width=90, height=32, corner_radius=RADIUS_SM, fg_color=ACCENT,
                text_color="white", hover_color=ACCENT_END,
                font=ctk.CTkFont(size=13, family=FONT_UI),
                command=self._refresh_device_status
            )
            refresh_btn.pack(side="right", padx=(0, 20))
            self._status_labels['refresh'] = refresh_btn

    def _init_clock_display(self):
        """立即显示初始时间，避免空白"""
        import datetime
        now = datetime.datetime.now()
        
        weekdays_zh = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        weekdays_en = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        weekday_zh = weekdays_zh[now.weekday()]
        weekday_en = weekdays_en[now.weekday()]
        
        from lang import get_lang
        lang = get_lang()
        
        if lang == 'en':
            clock_text = now.strftime(f"%Y-%m-%d {weekday_en} %H:%M:%S")
        else:
            clock_text = now.strftime(f"%Y-%m-%d {weekday_zh} %H:%M:%S")
        
        if 'clock' not in self._status_labels:
            clock_label = ctk.CTkLabel(
                self._status_bar,
                text=clock_text,
                font=ctk.CTkFont(size=13, weight="bold", family=FONT_MONO),
                text_color=TEXT_SECONDARY
            )
            clock_label.pack(side="right", padx=(0, 20))
            self._status_labels['clock'] = clock_label
        else:
            self._status_labels['clock'].configure(text=clock_text)

    # ── 设备状态刷新 ──

    def _refresh_device_status(self):
        if self._status_timer is not None:
            try:
                self.after_cancel(self._status_timer)
            except Exception:
                pass
            self._status_timer = None

        def task():
            devices = ADBManager.list_devices()
            extra = {}
            if devices:
                dev = devices[0]
                serial = dev.get('serial', '')
                if dev.get('build_name'):
                    extra['build_name'] = dev['build_name']
                if dev.get('state') == 'device':
                    ok, android_ver = ADBManager.run_command(serial, "getprop ro.build.version.release")
                    if ok and android_ver:
                        extra['android'] = android_ver.strip()
                    ok, batt_out = ADBManager.run_command(serial, "dumpsys battery | grep level")
                    if ok and batt_out:
                        m = re.search(r'level:\s*(\d+)', batt_out)
                        if m:
                            extra['battery'] = m.group(1)
            ui_thread.post(self, lambda: self._render_device_status(devices, extra))
        threading.Thread(target=task, daemon=True).start()
        self._status_timer = self.after(10000, self._refresh_device_status)

    def _render_device_status(self, devices, extra):
        if not self._status_bar.winfo_exists():
            return
        render_key = (
            tuple((d.get('serial'), d.get('state'), d.get('model')) for d in devices),
            extra.get('android'), extra.get('battery'),
        )
        if render_key == self._status_render_key:
            return
        self._status_render_key = render_key

        # 首次：创建所有子控件并缓存引用
        if not self._status_labels:
            self._status_labels = {
                'status': ctk.CTkLabel(self._status_bar, text="",
                    font=ctk.CTkFont(size=14, family=FONT_UI), text_color=TEXT_LIGHT),
                'device': ctk.CTkLabel(self._status_bar, text="",
                    font=ctk.CTkFont(size=14, family=FONT_UI), text_color=TEXT_PRIMARY),
                'android': ctk.CTkLabel(self._status_bar, text="",
                    font=ctk.CTkFont(size=14, family=FONT_UI), text_color=TEXT_PRIMARY),
                'battery': ctk.CTkLabel(self._status_bar, text="",
                    font=ctk.CTkFont(size=14, family=FONT_UI), text_color=TEXT_PRIMARY),
                'usb': ctk.CTkLabel(self._status_bar, text="",
                    font=ctk.CTkFont(size=14, family=FONT_UI), text_color=BLUE),
                'more': ctk.CTkLabel(self._status_bar, text="",
                    font=ctk.CTkFont(size=13, family=FONT_UI), text_color=ACCENT),
                'refresh': ctk.CTkButton(self._status_bar, text=t("ws.status.refresh"),
                    width=90, height=32, corner_radius=RADIUS_SM, fg_color=ACCENT,
                    text_color="white", hover_color=ACCENT_END,
                    font=ctk.CTkFont(size=13, family=FONT_UI),
                    command=self._refresh_device_status),
                'clock': ctk.CTkLabel(self._status_bar, text="",
                    font=ctk.CTkFont(size=13, weight="bold", family="Microsoft YaHei"), text_color=TEXT_SECONDARY),
            }
            self._status_labels['refresh'].pack(side="right", padx=16)
            self._status_labels['clock'].pack(side="right", padx=16)

        # 确保所有子控件都已 pack（placeholder 只 pack 了部分）
        sl = self._status_labels
        for key in ['status', 'device', 'android', 'battery', 'usb', 'more']:
            if key in sl and not sl[key].winfo_ismapped():
                sl[key].pack(side="left", padx=(16, 0))
        if 'refresh' in sl and not sl['refresh'].winfo_ismapped():
            sl['refresh'].pack(side="right", padx=16)
        if 'clock' in sl and not sl['clock'].winfo_ismapped():
            sl['clock'].pack(side="right", padx=16)

        sl = self._status_labels
        if not devices:
            sl['status'].configure(text=t("ws.status.no_device"), text_color=TEXT_LIGHT)
            sl['device'].configure(text="")
            sl['android'].configure(text="")
            sl['battery'].configure(text="")
            sl['usb'].configure(text="")
            sl['more'].configure(text="")
        else:
            dev = devices[0]
            connected = dev.get('state') == 'device'
            status_color = GREEN if connected else YELLOW
            status_str = t("ws.status.connected") if connected else t("ws.status.unauthorized")
            icon = "\U0001F7E2" if connected else "\U0001F7E1"
            sl['status'].configure(text=f"{icon}  {status_str}", text_color=status_color)
            build_name = extra.get('build_name', dev.get('model', 'Unknown'))
            sl['device'].configure(text=f"\U0001F4F1  {build_name}")
            sl['android'].configure(text=f"\U0001F916  Android {extra['android']}" if extra.get('android') else "")
            sl['battery'].configure(text=f"\U0001F50B  {extra['battery']}%" if extra.get('battery') else "")
            sl['usb'].configure(text=t("ws.status.usb_debug"))
            sl['more'].configure(text=t("ws.status.devices_more").format(n=len(devices)-1) if len(devices) > 1 else "")

    def _start_clock(self):
        """Start clock update only once."""
        if not self._clock_started:
            self._clock_started = True
            # Import get_lang once
            from lang import get_lang
            self._get_lang = get_lang
            self._update_clock()

    def _update_clock(self):
        """Update clock display with current date, time, and day of week."""
        now = datetime.datetime.now()
        # Day of week - use translations
        weekdays_zh = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        weekdays_en = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        weekday_zh = weekdays_zh[now.weekday()]
        weekday_en = weekdays_en[now.weekday()]
        # Format: 2026-08-19 周三 14:30:25 or 2026-08-19 Wed 14:30:25
        clock_text_zh = now.strftime(f"%Y-%m-%d {weekday_zh} %H:%M:%S")
        clock_text_en = now.strftime(f"%Y-%m-%d {weekday_en} %H:%M:%S")
        if 'clock' in self._status_labels:
            # Check current language
            if self._get_lang() == 'en':
                self._status_labels['clock'].configure(text=clock_text_en)
            else:
                self._status_labels['clock'].configure(text=clock_text_zh)
        # Update clock every second
        self.after(1000, self._update_clock)
