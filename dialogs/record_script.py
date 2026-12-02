import customtkinter as ctk
from tkinter import ttk, messagebox, filedialog
from tkinter import Text as TkText
import threading
import time
import os
import re
import json
import datetime
import subprocess
import sys
from config import (
    BG_COLOR, CARD_BG, TERMINAL_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, RED, YELLOW, DIVIDER,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from adb_manager import ADBManager
from components.scrcpy_embed import ScrcpyEmbedController
from lang import t

# ═══════════ Windows 休眠阻止 ═══════════
# 防止系统在回放过程中进入睡眠状态
if sys.platform == 'win32':
    try:
        import ctypes
        from ctypes import wintypes

        # Windows API 常量
        ES_CONTINUOUS = 0x80000000
        ES_SYSTEM_REQUIRED = 0x00000001
        ES_DISPLAY_REQUIRED = 0x00000002

        def _prevent_sleep():
            """阻止系统休眠和关闭显示器"""
            try:
                ctypes.windll.kernel32.SetThreadExecutionState(
                    ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
                )
            except Exception:
                pass

        def _allow_sleep():
            """恢复系统默认休眠策略"""
            try:
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
            except Exception:
                pass
    except ImportError:
        def _prevent_sleep(): pass
        def _allow_sleep(): pass
else:
    def _prevent_sleep(): pass
    def _allow_sleep(): pass


class RecordScriptDialog(ctk.CTkToplevel):
    """录制设备操作脚本并回放（含投屏）"""

    def __init__(self, master):
        super().__init__(master)
        self.title(t("rec.title"))
        self.configure(fg_color=BG_COLOR)
        self.geometry("1200x760")
        self.minsize(800, 500)
        # Associate with parent window for proper Windows behavior
        self.transient(master)
        self._recording = False
        self._getevent_proc = None
        self._recorded_events = []
        self._playback_running = False
        self._playback_cancelled = False
        self._script_path = None
        self._scrcpy_controller = ScrcpyEmbedController()
        self._scrcpy_controller.set_on_stop_callback(self._on_mirror_stopped)
        self._mirror_starting = False  # 标记是否正在启动投屏
        # ── 脚本队列（按设备分开） ──
        self._device_queues = {}        # {serial: [{name, path, events}, ...]}
        self._current_queue_serial = None  # 当前显示队列对应的设备序列号
        self._batch_states = {}  # {serial: {running, cancelled, btn}}
        # ── logcat 抓取 ──
        self._logcat_proc = None
        self._logcat_file = None
        self._is_maximized = False
        self._saved_geometry = None
        self._exec_start_time = None  # 执行开始时间，用于拉取新文件
        # ── 投屏与执行分离 ──
        self._mirror_serial = None      # 当前投屏显示的设备
        self._executing_serial = None    # 当前正在执行脚本的设备
        # ── 多屏支持 ──
        self._display_ids = []            # 检测到的 display ID 列表
        self._device_display_map = {}     # input device path -> display ID
        self._display_menu = None         # UI 下拉框引用（延迟创建）
        self._display_resolutions = {}  # display_id -> (width, height)
        self._display_unique_ids = {}    # display_id -> uniqueId 字符串

        self._build_ui()
        # 全局双击窗口切换最大化/还原
        self.bind("<Double-Button-1>", self._on_global_double_click)
        self.after(200, self._center_on_screen)
        self.after(500, self._refresh_devices)

    def _center_on_screen(self):
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        w, h = 1200, 760
        self.geometry(f"{w}x{h}+{(sw-w)//2}+{(sh-h)//2}")
        # Ensure dialog is in front (topmost trick for Windows)
        try:
            self.attributes("-topmost", True)
            self.lift()
            self.focus_force()
            self.after(150, lambda: self.attributes("-topmost", False))
        except Exception:
            pass

    def _build_ui(self):
        # ═══ 顶部工具栏 ═══
        toolbar = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=54)
        toolbar.pack(fill="x", padx=12, pady=(10, 6))
        toolbar.pack_propagate(False)

        ctk.CTkButton(toolbar, text=t("rec.refresh_dev"), width=90, height=32,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=12, family=FONT_UI),
                      command=self._refresh_devices).pack(side="left", padx=10, pady=10)

        self._btn_mirror = ctk.CTkButton(
            toolbar, text=t("rec.start_mirror"), width=100, height=32,
            fg_color=ACCENT, hover_color=ACCENT_END,
            font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
            command=self._toggle_mirror)
        self._btn_mirror.pack(side="left", padx=6, pady=10)

        ctk.CTkFrame(toolbar, width=1, height=28, fg_color=DIVIDER).pack(side="left", padx=4, pady=10)

        self._btn_record = ctk.CTkButton(
            toolbar, text=t("rec.start_record"), width=110, height=32,
            fg_color=RED, text_color="white", hover_color="#DC2626",
            font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
            command=self._toggle_record)
        self._btn_record.pack(side="left", padx=6, pady=10)

        self._btn_play = ctk.CTkButton(
            toolbar, text=t("rec.playback"), width=100, height=32,
            fg_color=GREEN, text_color="white", hover_color="#16A34A",
            font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
            command=self._start_playback, state="disabled")
        self._btn_play.pack(side="left", padx=6, pady=10)

        self._btn_stop = ctk.CTkButton(
            toolbar, text=t("rec.stop_playback"), width=90, height=32,
            fg_color=YELLOW, text_color="white", hover_color="#D97706",
            font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
            command=self._stop_playback, state="disabled")
        self._btn_stop.pack(side="left", padx=6, pady=10)

        ctk.CTkFrame(toolbar, width=1, height=28, fg_color=DIVIDER).pack(side="left", padx=4, pady=10)

        ctk.CTkButton(toolbar, text=t("rec.save_script"), width=90, height=32,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._save_script).pack(side="left", padx=4, pady=10)

        ctk.CTkButton(toolbar, text=t("rec.load_script"), width=90, height=32,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._load_script).pack(side="left", padx=4, pady=10)

        ctk.CTkButton(toolbar, text=t("rec.add_queue"), width=90, height=32,
                      fg_color="#DBEAFE", text_color="#2563EB", hover_color="#BFDBFE",
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._add_to_queue).pack(side="left", padx=4, pady=10)

        # 批量执行帮助提示
        self._batch_help_btn = ctk.CTkButton(
            toolbar, text="?", width=22, height=22,
            fg_color="#E5E7EB", text_color="#6B7280", hover_color="#D1D5DB",
            font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
            corner_radius=11, command=self._show_batch_help)
        self._batch_help_btn.pack(side="left", padx=(0, 6), pady=10)
        self._batch_help_btn.bind("<Enter>", lambda e: self._show_batch_tooltip())
        self._batch_help_btn.bind("<Leave>", lambda e: self._hide_batch_tooltip())
        self._batch_tooltip = None

        ctk.CTkButton(toolbar, text=t("rec.clear_script"), width=90, height=32,
                      fg_color="#FEE2E2", text_color=RED, hover_color="#FECACA",
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._clear_script).pack(side="left", padx=4, pady=10)

        self._status_label = ctk.CTkLabel(toolbar, text=t("rec.status_ready"),
                                           font=ctk.CTkFont(size=12, family=FONT_UI),
                                           text_color=TEXT_SECONDARY,
                                           anchor="e")
        self._status_label.pack(side="right", padx=14, pady=10)

        # ═══ 主体区域 ═══
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        body.grid_columnconfigure(0, weight=0, minsize=230)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        # ── 左侧面板 ──
        left = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        ctk.CTkLabel(left, text=t("rec.params"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(14, 6), anchor="w")

        param_box = ctk.CTkFrame(left, fg_color=ACCENT_LIGHT, corner_radius=RADIUS_MD)
        param_box.pack(fill="x", padx=10, pady=(0, 10))

        for label, default, attr in [(t("rec.repeat"), "1", "_repeat_entry"),
                                      (t("rec.interval"), "0", "_delay_entry"),
                                      (t("rec.speed"), "1.0", "_speed_entry")]:
            row = ctk.CTkFrame(param_box, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=(8, 0))
            ctk.CTkLabel(row, text=label, width=80, anchor="w",
                         font=ctk.CTkFont(size=11, family=FONT_UI),
                         text_color=ACCENT).pack(side="left")
            entry = ctk.CTkEntry(row, height=28, width=50,
                                 font=ctk.CTkFont(size=12, family=FONT_MONO),
                                 fg_color="white", text_color=TEXT_PRIMARY)
            entry.insert(0, default)
            entry.pack(side="left")
            setattr(self, attr, entry)

        # 保存路径设置
        path_row = ctk.CTkFrame(param_box, fg_color="transparent")
        path_row.pack(fill="x", padx=10, pady=(8, 8))
        ctk.CTkLabel(path_row, text=t("rec.save_path"), width=80, anchor="w",
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=ACCENT).pack(side="left")
        default_save_path = os.path.join(os.path.expanduser("~"), "Pictures", "logcat")
        self._save_path_entry = ctk.CTkEntry(path_row, height=28,
                                             font=ctk.CTkFont(size=11, family=FONT_MONO),
                                             fg_color="white", text_color=TEXT_PRIMARY)
        self._save_path_entry.insert(0, default_save_path)
        self._save_path_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(path_row, text=t("rec.browse"), width=50, height=28,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._browse_save_path).pack(side="right")

        # 目标屏幕选择（多屏设备时显示）
        self._display_menu_frame = ctk.CTkFrame(param_box, fg_color="transparent")
        self._display_menu_frame.pack(fill="x", padx=10, pady=(8, 8))
        ctk.CTkLabel(self._display_menu_frame, text=t("rec.display_target"), width=80, anchor="w",
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=ACCENT).pack(side="left")
        self._display_menu = ctk.CTkOptionMenu(
            self._display_menu_frame, values=[t("rec.display_auto")],
            width=140, height=28, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            fg_color="white", text_color=TEXT_PRIMARY,
            dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY)
        self._display_menu.pack(side="left")
        self._display_menu.set(t("rec.display_auto"))
        # 默认隐藏，检测到多屏时显示
        self._display_menu_frame.pack_forget()

        # 使用说明
        guide_box = ctk.CTkFrame(left, fg_color="#FFF9E6", corner_radius=RADIUS_MD)
        guide_box.pack(fill="x", padx=10, pady=(6, 10))
        guide_text = t("rec.guide")
        ctk.CTkLabel(guide_box, text=guide_text,
                     font=ctk.CTkFont(size=13, weight="bold", family="Times New Roman"),
                     text_color="#8B6914", justify="left",
                     anchor="w").pack(padx=8, pady=6, anchor="w")

        # 设备列表
        ctk.CTkLabel(left, text=t("rec.target_dev"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(10, 4), anchor="w")

        self._dev_scroll = ctk.CTkScrollableFrame(left, fg_color="transparent")
        self._dev_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # 脚本信息（当前脚本）
        info_box = ctk.CTkFrame(left, fg_color=BG_COLOR, corner_radius=RADIUS_SM)
        info_box.pack(fill="x", padx=10, pady=(0, 6))
        self._info_label = ctk.CTkLabel(info_box, text=t("rec.no_script"),
                                        font=ctk.CTkFont(size=11, family=FONT_UI),
                                        text_color=TEXT_LIGHT, justify="left", wraplength=200)
        self._info_label.pack(padx=8, pady=6, anchor="w")

        # ── 脚本队列 ──
        queue_header = ctk.CTkFrame(left, fg_color="transparent")
        queue_header.pack(fill="x", padx=14, pady=(6, 2))
        ctk.CTkLabel(queue_header, text=t("rec.queue"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left")
        self._queue_count_label = ctk.CTkLabel(queue_header, text="(0)",
                                               font=ctk.CTkFont(size=11, family=FONT_UI),
                                               text_color=TEXT_SECONDARY)
        self._queue_count_label.pack(side="left", padx=4)
        ctk.CTkButton(queue_header, text=t("rec.clear_queue"), width=36, height=22,
                      fg_color="#FEE2E2", text_color=RED, hover_color="#FECACA",
                      font=ctk.CTkFont(size=10, family=FONT_UI),
                      command=self._clear_queue).pack(side="right")

        self._queue_scroll = ctk.CTkScrollableFrame(left, fg_color="transparent", height=120)
        self._queue_scroll.pack(fill="x", padx=6, pady=(0, 8))
        ctk.CTkLabel(self._queue_scroll, text=t("rec.empty_queue"),
                     font=ctk.CTkFont(size=10, family=FONT_UI),
                     text_color=TEXT_LIGHT).pack(pady=10)

        # ── 右侧面板 ──
        right = ctk.CTkFrame(body, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(0, weight=1)  # 投屏区域
        right.grid_rowconfigure(1, weight=0)  # 日志区域（固定高度）
        right.grid_columnconfigure(0, weight=1)

        # 投屏区
        mirror_frame = ctk.CTkFrame(right, fg_color=CARD_BG, corner_radius=RADIUS_LG,
                                    border_width=1, border_color=DIVIDER)
        mirror_frame.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        mirror_frame.grid_propagate(False)  # 使用固定尺寸
        mirror_frame.configure(width=500, height=450)  # 设置初始尺寸
        mirror_frame.grid_rowconfigure(0, weight=0)  # header
        mirror_frame.grid_rowconfigure(1, weight=1)  # container
        mirror_frame.grid_columnconfigure(0, weight=1)

        mirror_header = ctk.CTkFrame(mirror_frame, fg_color="transparent")
        mirror_header.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 4))
        ctk.CTkLabel(mirror_header, text=t("rec.mirror_area"),
                     font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left")
        self._mirror_status = ctk.CTkLabel(mirror_header, text=t("rec.mirror_hint"),
                                           font=ctk.CTkFont(size=11, family=FONT_UI),
                                           text_color=TEXT_LIGHT)
        self._mirror_status.pack(side="right")
        self._mirror_exec_label = ctk.CTkLabel(mirror_header, text="",
                                               font=ctk.CTkFont(size=10, family=FONT_UI),
                                               text_color="#D97706")
        self._mirror_exec_label.pack(side="right", padx=(0, 8))

        self._mirror_container = ctk.CTkFrame(mirror_frame, fg_color=BG_COLOR,
                                               corner_radius=RADIUS_MD)
        self._mirror_container.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self._mirror_placeholder = ctk.CTkLabel(
            self._mirror_container,
            text=t("rec.mirror_placeholder"),
            font=ctk.CTkFont(size=13, family=FONT_UI),
            text_color=TEXT_LIGHT, justify="center")
        self._mirror_placeholder.place(relx=0.5, rely=0.5, anchor="center")
        # 投屏提示：息屏再投屏效果最佳（覆盖在投屏区左上角空白处）
        self._mirror_tip = ctk.CTkLabel(
            self._mirror_container,
            text="💡 最佳投屏效果需要息屏后，再点击投屏",
            font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
            text_color="#D97706")
        self._mirror_tip.place(relx=0, rely=0, anchor="nw", x=8, y=8)

        # 日志区
        log_panel = ctk.CTkFrame(right, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        log_panel.grid(row=1, column=0, sticky="ew")  # 只用ew不扩展
        log_panel.configure(height=180)  # 固定高度
        log_panel.grid_propagate(False)  # 防止被内容撑开
        log_panel.grid_rowconfigure(1, weight=1)  # text_container行可扩展
        log_panel.grid_columnconfigure(0, weight=1)

        log_header = ctk.CTkFrame(log_panel, fg_color="transparent")
        log_header.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
        self._log_title = ctk.CTkLabel(log_header, text=t("rec.op_log"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY)
        self._log_title.pack(side="left")
        self._event_count_label = ctk.CTkLabel(log_header, text=t("rec.events"),
                                              font=ctk.CTkFont(size=11, family=FONT_UI),
                                              text_color=TEXT_SECONDARY)
        self._event_count_label.pack(side="right")

        text_container = ctk.CTkFrame(log_panel, fg_color=TERMINAL_BG, corner_radius=RADIUS_MD)
        text_container.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

        self._log_text = TkText(
            text_container, wrap="word", font=(FONT_MONO, 10),
            bg=TERMINAL_BG, fg="#E0E0E0", insertbackground="white",
            selectbackground=ACCENT, relief="flat", padx=8, pady=8)
        self._log_text.pack(fill="both", expand=True)
        self._log_text.tag_configure("info", foreground="#81C784")
        self._log_text.tag_configure("record", foreground="#EF5350")
        self._log_text.tag_configure("play", foreground="#4DD0E1")
        self._log_text.tag_configure("warn", foreground="#FFD54F")
        self._log_text.tag_configure("error", foreground="#FF1744")
        self._log_text.tag_configure("event", foreground="#CE93D8")

        scrollbar = ttk.Scrollbar(text_container, orient="vertical",
                                  command=self._log_text.yview)
        scrollbar.pack(side="right", fill="y")
        self._log_text.configure(yscrollcommand=scrollbar.set)

        # 底部状态栏
        self._bottom_label = ctk.CTkLabel(self, text="[SCRIPT] 等待操作...",
                                          font=ctk.CTkFont(size=11, family=FONT_MONO),
                                          text_color=TEXT_LIGHT, anchor="w")
        self._bottom_label.pack(fill="x", padx=16, pady=(0, 8))

    # ═══════════ 投屏 ═══════════
    def _toggle_mirror(self):
        if self._scrcpy_controller.is_active:
            self._stop_mirror()
        else:
            self._start_mirror()

    def _start_mirror(self):
        if not self._serial:
            messagebox.showwarning(t("rec.warn_title"), t("rec.warn_select_dev"), parent=self)
            return
        self._btn_mirror.configure(state="disabled", text=t("rec.detecting"))
        self._mirror_status.configure(text=t("rec.detecting"), text_color=ACCENT)
        self._mirror_placeholder.place_forget()
        threading.Thread(target=self._do_start_mirror, daemon=True).start()

    def _do_start_mirror(self):
        """后台线程：查询设备信息 + 等待旧进程清理，然后调度到主线程启动投屏"""
        from components.scrcpy_embed import _query_device_ratio
        ratio = _query_device_ratio(self._serial) or (9 / 16)
        # 等待上一个 scrcpy 完全释放（进程终止 + 窗口销毁）
        time.sleep(0.5)
        # 所有 tkinter 操作（容器调整 + scrcpy 启动）必须在主线程执行
        self.after(0, lambda: self._prepare_and_start_mirror(ratio))

    def _prepare_and_start_mirror(self, ratio):
        """主线程：调整容器尺寸后启动 scrcpy 投屏"""
        try:
            # 顶层容器也需要刷新，确保 mirror_frame 尺寸正确
            self.update_idletasks()
            parent = self._mirror_container.master
            parent.update_idletasks()
        except Exception:
            pass

        # 快照当前 serial，防止 200ms 等待期间用户切换设备导致 ratio/serial 不匹配
        self._pending_mirror_serial = self._serial
        # 标记正在启动，防止 _on_mirror_stopped 在 200ms 等待期间误触发
        self._mirror_starting = True
        # 关键：容器 resize 后需要等待布局完全稳定，
        # 否则 _get_container_client_rect 可能返回过时的尺寸，
        # 导致 scrcpy 窗口大小与容器不匹配（第二次投屏空白）
        self.after(200, self._do_start_mirror_inner)

    def _do_start_mirror_inner(self):
        """布局稳定后正式启动 scrcpy"""
        # 使用快照的 serial，确保与 _prepare_and_start_mirror 时的 ratio 一致
        serial = getattr(self, '_pending_mirror_serial', None) or self._serial
        if not serial:
            self._mirror_starting = False
            return
        try:
            self._mirror_container.update_idletasks()
        except Exception:
            pass

        # 验证容器尺寸是否合理
        try:
            cw = self._mirror_container.winfo_width()
            ch = self._mirror_container.winfo_height()
            if cw < 50 or ch < 50:
                # 尺寸异常，尝试强制刷新布局后继续
                self.update_idletasks()
                self._mirror_container.update_idletasks()
                cw = self._mirror_container.winfo_width()
                ch = self._mirror_container.winfo_height()
                if cw < 50 or ch < 50:
                    # 仍然太小，使用默认尺寸
                    cw, ch = 320, 400
        except Exception:
            cw, ch = 320, 400

        self._mirror_starting = True
        ok, msg = self._scrcpy_controller.start(serial, self._mirror_container)
        self._mirror_starting = False
        if ok:
            self._btn_mirror.configure(
                state="normal", text=t("rec.stop_mirror"),
                fg_color="#F53F3F", hover_color="#D9363E")
            self._mirror_status.configure(text=t("rec.embedded"), text_color=ACCENT)
            self.after(1000, self._check_mirror_embedded)
        else:
            self._btn_mirror.configure(
                state="normal", text=t("rec.start_mirror"),
                fg_color=ACCENT, hover_color=ACCENT_END)
            self._mirror_status.configure(text=f"失败: {msg}", text_color=RED)
            self._mirror_placeholder.place(relx=0.5, rely=0.5, anchor="center")

    def _check_mirror_embedded(self):
        """定期检查投屏嵌入是否完成"""
        if self._scrcpy_controller.is_started:
            self._mirror_status.configure(text="Mirror started", text_color=GREEN)
        elif self._scrcpy_controller.is_active:
            self.after(1000, self._check_mirror_embedded)
        else:
            # 投屏进程已退出但未成功嵌入
            err = self._scrcpy_controller.last_error or t("rec.mirror_error")
            self._on_mirror_failed(err)

    def _stop_mirror(self):
        self._mirror_starting = False
        self._scrcpy_controller.stop()
        self._btn_mirror.configure(state="normal", text=t("rec.start_mirror"),
                                   fg_color=ACCENT, hover_color=ACCENT_END)
        self._mirror_status.configure(text="Stopped", text_color=TEXT_SECONDARY)
        self._mirror_placeholder.place(relx=0.5, rely=0.5, anchor="center")

    def _on_mirror_stopped(self):
        """投屏进程意外退出时更新 UI（由 ScrcpyEmbedController 回调）"""
        if self._mirror_starting:
            # 还在启动过程中，_do_start_mirror 会处理
            return
        if not self._scrcpy_controller.is_active:
            err = self._scrcpy_controller.last_error or t("rec.mirror_disconnected")
            self.after(0, lambda m=err: self._on_mirror_failed(m))

    def _on_mirror_failed(self, error_msg):
        """在主线程上更新投屏失败的 UI"""
        self._btn_mirror.configure(state="normal", text=t("rec.start_mirror"),
                                   fg_color=ACCENT, hover_color=ACCENT_END)
        self._mirror_status.configure(text=t("rec.mirror_failed").format(e=error_msg), text_color=RED)
        self._mirror_placeholder.place(relx=0.5, rely=0.5, anchor="center")
        self._append_log(f"[ERROR] {error_msg}\n", "error")

    # ═══════════ 保存路径 ═══════
    def _browse_save_path(self):
        path = filedialog.askdirectory(parent=self, title="选择保存路径")
        if path:
            self._save_path_entry.delete(0, "end")
            self._save_path_entry.insert(0, path)

    def _get_save_path(self):
        """获取用户设置的保存路径"""
        path = self._save_path_entry.get().strip()
        if not path:
            path = os.path.join(os.path.expanduser("~"), "Pictures", "logcat")
        os.makedirs(path, exist_ok=True)
        return path

    # ═══════════ 设备列表 ═══════════
    def _refresh_devices(self):
        self._status_label.configure(text=t("rec.detecting"), text_color=YELLOW)
        for w in self._dev_scroll.winfo_children():
            w.destroy()

        def _do():
            devices = ADBManager.list_devices()
            self.after(0, lambda: self._update_device_list(devices))
        threading.Thread(target=_do, daemon=True).start()

    def _update_device_list(self, devices):
        for w in self._dev_scroll.winfo_children():
            w.destroy()
        self._serial = None

        if not devices:
            ctk.CTkLabel(self._dev_scroll, text=t("rec.no_device"),
                         font=ctk.CTkFont(size=12, family=FONT_UI),
                         text_color=TEXT_LIGHT, justify="center").pack(pady=30)
            self._status_label.configure(text=t("rec.no_device_short"), text_color=RED)
            return

        online = [d for d in devices if d['state'] == 'device']
        if not online:
            ctk.CTkLabel(self._dev_scroll, text=t("rec.unauthorized"),
                         font=ctk.CTkFont(size=12, family=FONT_UI),
                         text_color=TEXT_LIGHT).pack(pady=30)
            self._status_label.configure(text=t("rec.unauthorized"), text_color=YELLOW)
            return

        for dev in online:
            serial = dev['serial']
            name = dev.get('build_name') or dev.get('model') or serial
            card = ctk.CTkFrame(self._dev_scroll, fg_color="#F7F8FA",
                                corner_radius=RADIUS_SM, height=48, cursor="hand2")
            card.pack(fill="x", pady=2)
            card.pack_propagate(False)
            card.bind("<Button-1>", lambda e, s=serial: self._select_device(s))

            # 左侧指示点
            indicator = ctk.CTkLabel(card, text="\u25CF", width=16,
                                    font=ctk.CTkFont(size=10), text_color="#C0C4CC")
            indicator.pack(side="left", padx=(10, 4))
            indicator.bind("<Button-1>", lambda e, s=serial: self._select_device(s))
            indicator.configure(cursor="hand2")

            info = ctk.CTkFrame(card, fg_color="transparent")
            info.pack(side="left", fill="both", expand=True, padx=(0, 8), pady=4)
            name_lbl = ctk.CTkLabel(info, text=name,
                                    font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                                    text_color=TEXT_PRIMARY, anchor="w")
            name_lbl.pack(anchor="w")
            name_lbl.bind("<Button-1>", lambda e, s=serial: self._select_device(s))
            name_lbl.configure(cursor="hand2")
            ser_lbl = ctk.CTkLabel(info, text=serial,
                                   font=ctk.CTkFont(size=10, family=FONT_UI),
                                   text_color=TEXT_LIGHT, anchor="w")
            ser_lbl.pack(anchor="w")
            ser_lbl.bind("<Button-1>", lambda e, s=serial: self._select_device(s))
            ser_lbl.configure(cursor="hand2")

            # 每个设备的批量执行按钮（默认禁用，有脚本时启用）
            batch_btn = ctk.CTkButton(
                card, text=t("rec.batch"), width=60, height=26,
                fg_color=ACCENT, hover_color=ACCENT_END,
                font=ctk.CTkFont(size=10, family=FONT_UI),
                corner_radius=6, state="disabled",
                command=lambda s=serial: self._start_device_batch(s)
            )
            batch_btn.pack(side="right", padx=(0, 8))
            # 初始化设备的批量执行状态
            self._batch_states[serial] = {"running": False, "cancelled": False, "btn": batch_btn}

        self._select_device(online[0]['serial'])
        self._status_label.configure(text=t("rec.n_devices").format(n=len(online)), text_color=GREEN)

    def _detect_displays(self, serial):
        """检测设备上的显示屏数量和 input device -> display 映射"""
        adb = ADBManager.get_adb_path()
        self._display_ids = []
        self._device_display_map = {}

        # 1. 通过 dumpsys display 获取 display ID 列表
        try:
            result = subprocess.run(
                [adb, "-s", serial, "shell", "dumpsys", "display"],
                capture_output=True, text=True, timeout=8,
                encoding="utf-8", errors="replace"
            )
            if result.returncode == 0 and result.stdout:
                for line in result.stdout.split('\n'):
                    m = re.search(r'mDisplayId=(\d+)', line)
                    if m:
                        did = int(m.group(1))
                        if did not in self._display_ids:
                            self._display_ids.append(did)
                # 解析每个 display 的逻辑分辨率和 uniqueId
                # mViewports 行包含所有 DisplayViewport 块在同一行
                full_text = result.stdout
                for m in re.finditer(
                    r'DisplayViewport\{[^}]*displayId=(\d+)[^}]*'
                    r"uniqueId='([^']+)'", full_text):
                    did = int(m.group(1))
                    self._display_unique_ids[did] = m.group(2).strip()
                for m in re.finditer(
                    r'DisplayViewport\{[^}]*displayId=(\d+)[^}]*'
                    r'logicalFrame=Rect\(\d+,\s*\d+\s*-\s*(\d+),\s*(\d+)\)', full_text):
                    did = int(m.group(1))
                    self._display_resolutions[did] = (int(m.group(2)), int(m.group(3)))

                self._display_ids.sort()
                # 只保留有物理分辨率的屏幕（排除虚拟屏幕）
                self._display_ids = [
                    d for d in self._display_ids
                    if d in self._display_resolutions
                ]
        except Exception:
            pass

        # 2. 如果只有一个 display（或没检测到），默认 [0]
        if not self._display_ids:
            self._display_ids = [0]

        self.after(0, lambda n=len(self._display_ids), ids=list(self._display_ids), res=dict(self._display_resolutions): self._append_log(
            f"[DISPLAY] {t('rec.display_detected').format(n=n)}: {ids} {res}\n", "info"))

        # 3. 通过 dumpsys input 建立 input device path -> display 映射
        #    设备的 displayId 可能是数字(0,1)、uniqueId 字符串或空字符串，
        #    因此需要支持多种匹配方式。
        try:
            # 3a. 构建 uniqueId -> display_id 映射（来自步骤1的 dumpsys display）
            uid_to_did = {}
            for did, uid in display_unique_ids.items():
                uid_to_did[uid] = did

            result = subprocess.run(
                [adb, "-s", serial, "shell", "dumpsys", "input"],
                capture_output=True, text=True, timeout=8,
                encoding="utf-8", errors="replace"
            )
            if result.returncode == 0 and result.stdout:
                # 状态跟踪
                cur_eh_path = None       # 当前 EventHub entry 的 event path
                cur_eh_idx = None        # 当前 EventHub entry 的 index
                eh_idx_to_path = {}      # EventHub index -> event path
                cur_dev_name = None      # 当前 Device 段的设备名
                cur_dev_eh_idx = None    # 当前 Device 的 EventHub index
                cur_dev_assoc_uid = None # 当前 Device 的 AssociatedDisplay uniqueId
                cur_dev_display_id = None  # 当前 Device 的 displayId 值

                for line in result.stdout.split('\n'):
                    # ── EventHub 段 ──
                    # 匹配 "    N: device_name"（EventHub 设备条目）
                    m_eh = re.match(r'\s{2,}(\d+):\s+(.+)', line)
                    if m_eh:
                        cur_eh_idx = int(m_eh.group(1))
                        cur_eh_path = None
                        continue
                    # EventHub 条目下的 "Path: /dev/input/eventN"
                    m_ehp = re.match(r'\s+Path:\s+(/dev/input/event\d+)', line)
                    if m_ehp and cur_eh_idx is not None:
                        cur_eh_path = m_ehp.group(1)
                        eh_idx_to_path[cur_eh_idx] = cur_eh_path
                        cur_eh_idx = None
                        continue

                    # ── Device 段（Input Reader）──
                    # 匹配 "  Device N: device_name"
                    m_dev = re.match(r'\s{1,}Device\s+\d+:\s+(.+)', line)
                    if m_dev:
                        # 先保存上一个 Device 的映射（此时 cur_dev_name 还是上一个设备）
                        self._apply_device_display(
                            cur_dev_name, cur_dev_eh_idx, eh_idx_to_path,
                            cur_dev_assoc_uid, cur_dev_display_id, uid_to_did)
                        # 再重置为当前新设备
                        cur_dev_name = m_dev.group(1).strip()
                        cur_dev_eh_idx = None
                        cur_dev_assoc_uid = None
                        cur_dev_display_id = None
                        continue
                    if not cur_dev_name:
                        continue
                    # "EventHub Devices: [ N ]"
                    m_ehd = re.search(r'EventHub Devices:\s*\[\s*(\d+)\s*\]', line)
                    if m_ehd:
                        cur_dev_eh_idx = int(m_ehd.group(1))
                        continue
                    # "AssociatedDisplay: hasAssociatedDisplay=true, ...displayId='...'"
                    m_assoc = re.search(
                        r'AssociatedDisplay:.*displayId=[\']([^\']*)[\']', line)
                    if m_assoc:
                        cur_dev_display_id = m_assoc.group(1)
                        continue
                    # Viewport 行也含 displayId，用于获取 uniqueId
                    m_vp = re.search(
                        r'Viewport\s+\w+:\s+displayId=(\d+),\s+uniqueId=([^,]+)', line)
                    if m_vp and cur_dev_assoc_uid is None:
                        cur_dev_assoc_uid = m_vp.group(2).strip()

                # 保存最后一个 Device 的映射
                self._apply_device_display(
                    cur_dev_name, cur_dev_eh_idx, eh_idx_to_path,
                    cur_dev_assoc_uid, cur_dev_display_id, uid_to_did)
        except Exception:
            pass

        if self._device_display_map:
            self.after(0, lambda m=dict(self._device_display_map): self._append_log(
                f"[DISPLAY] 设备映射: {m}\n", "info"))

        self.after(0, lambda: self._update_display_menu())

    def _apply_device_display(self, dev_name, eh_idx, eh_idx_to_path,
                              assoc_uid, assoc_did_str, uid_to_did):
        """将一个 Device 的 EventHub event path 映射到 display_id。
        支持三种 displayId 格式：数字字符串、uniqueId 字符串、空字符串。"""
        if dev_name is None or eh_idx is None:
            return
        event_path = eh_idx_to_path.get(eh_idx)
        if not event_path:
            return
        # 优先用 AssociatedDisplay 的 uniqueId 匹配
        if assoc_uid and assoc_uid in uid_to_did:
            self._device_display_map[event_path] = uid_to_did[assoc_uid]
            return
        # 其次用 displayId 字符串（可能是数字）
        if assoc_did_str:
            try:
                self._device_display_map[event_path] = int(assoc_did_str)
                return
            except ValueError:
                pass
            # displayId 是 uniqueId 格式（如 local:xxx）
            if assoc_did_str in uid_to_did:
                self._device_display_map[event_path] = uid_to_did[assoc_did_str]
                return
        # displayId 为空：默认分配 display 0
        if assoc_did_str is not None and assoc_did_str == '':
            self._device_display_map[event_path] = 0

    def _update_display_menu(self):
        """根据检测到的屏幕数量更新 UI 下拉框"""
        if self._display_menu is None:
            return
        if len(self._display_ids) <= 1:
            # 单屏：隐藏选择器
            try:
                self._display_menu_frame.pack_forget()
            except Exception:
                pass
            return
        # 多屏：显示选择器并更新选项
        options = [t("rec.display_auto")]
        for did in self._display_ids:
            if did == 0:
                options.append(f"Display {did} ({t('rec.display_main')})")
            else:
                res = self._display_resolutions.get(did)
                if res:
                    options.append(f"Display {did} ({res[0]}x{res[1]})")
                else:
                    options.append(f"Display {did}")
        try:
            self._display_menu.configure(values=options)
            self._display_menu.set(options[0])
            self._display_menu_frame.pack(fill="x", padx=10, pady=(8, 8))
        except Exception:
            pass

    def _get_selected_display_id(self):
        """获取用户选择的 display ID，返回 None 表示自动"""
        if self._display_menu is None or len(self._display_ids) <= 1:
            return None
        try:
            sel = self._display_menu.get()
            if sel == t("rec.display_auto"):
                return None
            # 解析 "Display N" 或 "Display N (WxH)"
            m = re.match(r'Display\s+(\d+)', sel)
            if m:
                return int(m.group(1))
        except Exception:
            pass
        return None

    def _select_device(self, serial):
        # 判断是否正在执行脚本
        any_batch_running = any(s.get("running") for s in self._batch_states.values())
        is_executing = self._playback_running or any_batch_running
        if is_executing and self._executing_serial:
            # 执行中：仅切换投屏和队列显示，不改变执行目标
            if serial == self._executing_serial:
                # 点击的是正在执行的设备
                self._highlight_device_card(serial)
                # 刷新队列显示为执行中的设备
                self._current_queue_serial = serial
                self._render_queue()
                self._mirror_exec_label.configure(text="")
                return
            # 点击的是其他设备：切换投屏 + 刷新队列显示
            self._mirror_serial = serial
            if self._scrcpy_controller.is_active:
                self._stop_mirror()
                self.after(300, lambda s=serial: self._switch_mirror_to(s))
            else:
                self._switch_mirror_to(serial)
            self._highlight_device_card(serial)
            # 刷新队列显示为当前选中的设备
            self._current_queue_serial = serial
            self._render_queue()
            self._append_log(f"[INFO] 投屏已切换到设备: {serial} (脚本仍在 {self._executing_serial} 上执行)\n", "info")
            self._mirror_exec_label.configure(
                text=f"\u25cf 投屏: {serial} | \u25b2 执行: {self._executing_serial}",
                text_color="#D97706")
            return
        # 正常切换（未执行时）：同时改变执行目标和投屏
        self._serial = serial
        self._current_queue_serial = serial
        self._mirror_serial = serial
        # 检测显示屏信息
        threading.Thread(target=lambda s=serial: self._detect_displays(s), daemon=True).start()
        # 确保该设备有队列
        if serial not in self._device_queues:
            self._device_queues[serial] = []
        # 高亮选中的设备卡片
        self._highlight_device_card(serial)
        # 刷新队列显示
        self._render_queue()
        # 如果投屏正在运行，切换投屏到新设备
        if self._scrcpy_controller.is_active:
            self._stop_mirror()
            self.after(300, lambda s=serial: self._switch_mirror_to(s))
            self._append_log(f"[INFO] 投屏已切换到设备: {serial}\n", "info")
        else:
            self._append_log(f"[INFO] 已选择设备: {serial} (队列 {len(self._get_queue())} 个脚本)\n", "info")

    def _highlight_device_card(self, serial):
        """高亮指定设备的卡片"""
        for w in self._dev_scroll.winfo_children():
            cards_serial = None
            for child in w.winfo_children():
                if isinstance(child, ctk.CTkFrame):
                    for sub in child.winfo_children():
                        if isinstance(sub, ctk.CTkLabel) and sub.cget("text_color") == TEXT_LIGHT:
                            cards_serial = sub.cget("text")
            if cards_serial == serial:
                w.configure(fg_color=ACCENT_LIGHT)
                for child in w.winfo_children():
                    if isinstance(child, ctk.CTkLabel) and child.cget("text") == "\u25cf":
                        child.configure(text_color=ACCENT)
            else:
                w.configure(fg_color="#F7F8FA")
                for child in w.winfo_children():
                    if isinstance(child, ctk.CTkLabel) and child.cget("text") == "\u25cf":
                        child.configure(text_color="#C0C4CC")

    def _switch_mirror_to(self, serial):
        """切换投屏到指定设备（不影响执行）"""
        self._mirror_serial = serial
        self._btn_mirror.configure(state="disabled", text=t("rec.detecting"))
        self._mirror_status.configure(text=t("rec.detecting"), text_color=ACCENT)
        self._mirror_placeholder.place_forget()
        threading.Thread(target=lambda: self._do_start_mirror_for(serial), daemon=True).start()

    def _do_start_mirror_for(self, serial):
        """后台线程：为指定设备启动投屏"""
        from components.scrcpy_embed import _query_device_ratio
        ratio = _query_device_ratio(serial) or (9 / 16)
        time.sleep(0.5)
        self.after(0, lambda: self._prepare_and_start_mirror_for(serial, ratio))

    def _prepare_and_start_mirror_for(self, serial, ratio):
        """主线程：为指定设备调整容器尺寸后启动投屏"""
        try:
            self.update_idletasks()
            parent = self._mirror_container.master
            parent.update_idletasks()
        except Exception:
            pass
        self._pending_mirror_serial = serial
        self._mirror_starting = True
        self.after(200, self._do_start_mirror_inner)

    # ═══════════ 录制 ═══════════
    def _toggle_record(self):
        if self._recording:
            self._stop_record()
        else:
            self._start_record()

    def _start_record(self):
        if not self._serial:
            messagebox.showwarning(t("rec.warn_title"), t("rec.warn_select_dev"), parent=self)
            return
        self._recording = True
        self._recorded_events = []
        self._btn_record.configure(text=t("rec.stop_record"), fg_color="#999999")
        self._btn_play.configure(state="disabled")
        self._btn_mirror.configure(state="disabled")
        self._status_label.configure(text=t("rec.recording"), text_color=RED)
        self._log_title.configure(text=t("rec.recording_log"))
        self._append_log(t("rec.record_started"), "record")
        threading.Thread(target=self._do_start_record, daemon=True).start()

    def _do_start_record(self):
        try:
            adb = ADBManager.get_adb_path()
            # 录制前刷新 device -> display 映射
            try:
                result = subprocess.run(
                    [adb, "-s", self._serial, "shell", "getevent", "-lp"],
                    capture_output=True, text=True, timeout=5,
                    encoding="utf-8", errors="replace"
                )
                if result.returncode == 0 and result.stdout:
                    current_dev = None
                    for line in result.stdout.split('\n'):
                        m_dev = re.match(r'add device \d+: (.+)', line)
                        if m_dev:
                            current_dev = m_dev.group(1).strip()
                        if current_dev and 'ABS_MT_POSITION_X' in line:
                            # 该设备有触摸能力，检查是否已有 display 映射
                            if current_dev not in self._device_display_map:
                                self._device_display_map[current_dev] = 0  # 默认 display 0
                            current_dev = None
            except Exception:
                pass

            cmd = [adb, "-s", self._serial, "shell", "getevent", "-lt"]
            self._getevent_proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, bufsize=1, encoding="utf-8", errors="replace"
            )
            for line in iter(self._getevent_proc.stdout.readline, ""):
                if not self._recording:
                    break
                line = line.strip()
                if line:
                    self._parse_getevent_line(line)
        except Exception as e:
            self.after(0, lambda: self._append_log(t("rec.record_failed").format(e=e), "error"))
        finally:
            self.after(0, self._on_record_stopped)

    def _parse_getevent_line(self, line):
        try:
            m = re.match(r'\[\s*([\d.]+)\]\s+(\S+):\s+(\S+)\s+(\S+)\s+(\S+)', line)
            if m:
                evt = {'timestamp': float(m.group(1)), 'device': m.group(2),
                       'type': m.group(3), 'code': m.group(4), 'value': m.group(5)}
                # 附加 display_id（用于多屏回放）
                device_path = evt.get('device', '')
                if device_path in self._device_display_map:
                    evt['display_id'] = self._device_display_map[device_path]
                self._recorded_events.append(evt)
                if 'ABS_MT' in evt['code'] or 'KEY' in evt['code']:
                    d = f"{evt['type']} {evt['code']} {evt['value']}"
                    self.after(0, lambda x=d: self._append_log(f"  {x}\n", "event"))
                self.after(0, self._update_event_count)
        except Exception:
            pass

    def _update_event_count(self):
        self._event_count_label.configure(text=f"{len(self._recorded_events)} 事件")

    def _stop_record(self):
        self._recording = False
        if self._getevent_proc:
            try: self._getevent_proc.kill()
            except: pass
            self._getevent_proc = None

    def _on_record_stopped(self):
        self._recording = False
        self._btn_record.configure(text=t("rec.start_record"), fg_color=RED)
        self._btn_stop.configure(state="disabled")
        self._btn_mirror.configure(state="normal")
        self._log_title.configure(text=t("rec.op_log"))
        count = len(self._recorded_events)
        if count > 0:
            self._btn_play.configure(state="normal")
            self._status_label.configure(text=t("rec.saved").format(n=count), text_color=GREEN)
            self._append_log(f"\n[RECORD] 录制结束，共 {count} 个事件\n", "record")
        else:
            self._status_label.configure(text=t("rec.no_events"), text_color=YELLOW)
            self._append_log("[RECORD] 未捕获到事件\n", "warn")

    # ═══════════ 回放 ═══════════
    # sendevent 需要数字而非名称，建立映射表
    _TYPE_MAP = {
        'EV_SYN': 0, 'EV_KEY': 1, 'EV_REL': 2, 'EV_ABS': 3,
        'EV_MSC': 4, 'EV_SW': 5, 'EV_LED': 17, 'EV_SND': 18,
    }
    _CODE_MAP = {
        # SYN
        'SYN_REPORT': 0, 'SYN_MT_REPORT': 2,
        # ABS - Multi-touch
        'ABS_MT_SLOT': 47, 'ABS_MT_TOUCH_MAJOR': 48,
        'ABS_MT_TOUCH_MINOR': 49, 'ABS_MT_WIDTH_MAJOR': 50,
        'ABS_MT_WIDTH_MINOR': 51, 'ABS_MT_ORIENTATION': 52,
        'ABS_MT_POSITION_X': 53, 'ABS_MT_POSITION_Y': 54,
        'ABS_MT_TOOL_TYPE': 55, 'ABS_MT_BLOB_ID': 56,
        'ABS_MT_TRACKING_ID': 57, 'ABS_MT_PRESSURE': 58,
        'ABS_MT_DISTANCE': 59, 'ABS_MT_TOOL_X': 60,
        'ABS_MT_TOOL_Y': 61, 'ABS_MT_WIDTH': 62, 'ABS_MT_HEIGHT': 63,
        # ABS - Others
        'ABS_X': 0, 'ABS_Y': 1, 'ABS_Z': 2,
        'ABS_RX': 3, 'ABS_RY': 4, 'ABS_RZ': 5,
        'ABS_HAT0X': 16, 'ABS_HAT0Y': 17,
        'ABS_PRESSURE': 24, 'ABS_DISTANCE': 25,
        'ABS_TILT_X': 26, 'ABS_TILT_Y': 27,
        # KEY
        'KEY_POWER': 116, 'KEY_VOLUMEUP': 115, 'KEY_VOLUMEDOWN': 114,
        'KEY_HOME': 102, 'KEY_BACK': 158, 'KEY_MENU': 139,
        'KEY_SEARCH': 217, 'KEY_CAMERA': 212, 'KEY_FOCUS': 216,
        'KEY_APP_SWITCH': 158, 'KEYCODE_HOME': 102, 'KEYCODE_BACK': 158,
        'BTN_TOUCH': 330, 'BTN_TOOL_FINGER': 325,
        'BTN_MOUSE': 272, 'BTN_LEFT': 272, 'BTN_RIGHT': 273,
        # MSC
        'MSC_SCAN': 4,
        # REL
        'REL_X': 0, 'REL_Y': 1, 'REL_WHEEL': 8,
    }

    def _check_root(self):
        """检查设备是否有 root 权限，如果没有尝试 adb root"""
        adb = ADBManager.get_adb_path()
        serial = self._serial
        try:
            # 检查是否已经是 root
            result = subprocess.run(
                [adb, "-s", serial, "shell", "id"],
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace"
            )
            if "uid=0" in result.stdout:
                return True, "设备已有 root 权限"

            # 尝试 adb root
            self.after(0, lambda: self._append_log(
                "[INFO] 设备未 root，尝试 adb root...\n", "info"))
            result = subprocess.run(
                [adb, "-s", serial, "root"],
                capture_output=True, text=True, timeout=20,
                encoding="utf-8", errors="replace"
            )
            out = (result.stdout + result.stderr).strip()
            if "cannot run as root" in out or "adbd cannot" in out:
                return False, "设备不支持 root（生产版本）"

            # 等待设备重新上线
            time.sleep(3)
            subprocess.run(
                [adb, "-s", serial, "wait-for-device"],
                timeout=10
            )
            return True, "adb root 成功"
        except Exception as e:
            return False, str(e)

    def _convert_to_input_commands(self, events, speed):
        """将原始触摸事件转换为 input tap/swipe 命令（无需 root）"""
        if not speed or speed <= 0:
            speed = 1.0
        adb = ADBManager.get_adb_path()
        serial = self._executing_serial or self._serial

        # ── 多屏支持：确定 display_id ──
        user_display = self._get_selected_display_id()  # 用户手动选择的 display
        has_multi_display = len(self._display_ids) > 1  # 是否多屏设备

        # 获取屏幕逻辑分辨率（input tap 命令使用 wm size 的逻辑分辨率）
        logical_w, logical_h = 1080, 1920  # 默认值
        # 优先使用触摸设备所属 display 的分辨率；回退到 wm size
        target_display = self._get_selected_display_id()
        if target_display is not None and target_display in self._display_resolutions:
            logical_w, logical_h = self._display_resolutions[target_display]
        elif self._device_display_map:
            # 自动模式：尝试从第一个触摸事件的设备找对应 display
            for evt in events:
                dev = evt.get('device', '')
                if dev in self._device_display_map:
                    did = self._device_display_map[dev]
                    if did in self._display_resolutions:
                        logical_w, logical_h = self._display_resolutions[did]
                        target_display = did
                    break
        # 兜底：wm size（主屏分辨率）
        if logical_w == 0 or logical_h == 0:
            try:
                result = subprocess.run(
                    [adb, "-s", serial, "shell", "wm", "size"],
                    capture_output=True, text=True, timeout=5,
                    encoding="utf-8", errors="replace"
                )
                m = re.search(r'(\d+)x(\d+)', result.stdout)
                if m:
                    logical_w, logical_h = int(m.group(1)), int(m.group(2))
            except Exception:
                pass

        self.after(0, lambda w=logical_w, h=logical_h, td=target_display: self._append_log(
            f"[DEBUG] 屏幕逻辑分辨率: {w}x{h} (display={td})\n", "info"))

        # 获取触摸设备：优先取上报 ABS_MT_POSITION_X 的设备（触摸设备），
        # 避免录制时混入的其他输入节点（按键/传感器等）被当成触摸设备
        touch_events = [e for e in events if e.get('code') == 'ABS_MT_POSITION_X']
        if touch_events:
            device_path = touch_events[0]['device']
            # 状态机只处理该触摸设备的事件，防止其他节点的同名事件污染槽位
            events = [e for e in events if e.get('device') == device_path]
        else:
            device_path = next((e.get('device') for e in events if e.get('device')), None)
        if not device_path:
            self.after(0, lambda: self._append_log(
                "[DEBUG] 未找到触摸设备\n", "warn"))
            return []

        self.after(0, lambda d=device_path: self._append_log(
            f"[DEBUG] 触摸设备: {d}\n", "info"))

        input_w = input_h = 0
        off_x = off_y = 0
        span_x = span_y = 0
        def _parse_axis_ranges(text):
            """从 getevent -lp 输出解析 ABS_MT_POSITION_X/Y（回退 ABS_X/Y）的 min/max"""
            rng = {}
            section = None
            num_pat = r'((?:0[xX])?[0-9a-fA-F]+(?:\s*\(\s*-?[0-9]+\s*\))?)'
            axis_re = re.compile(r'ABS_MT_POSITION_([XY])|(?<!MT_)ABS_([XY])(?!_)')
            for line in text.split('\n'):
                sm = axis_re.search(line)
                if sm:
                    key = sm.group(1) or sm.group(2)
                    section = key
                    rng.setdefault(key, {})
                    tail = line[sm.end():]
                    mmin = re.search(r'min\s+' + num_pat, tail)
                    mmax = re.search(r'max\s+' + num_pat, tail)
                    if mmin:
                        rng[key]['min'] = self._parse_range_value(mmin.group(1)) or 0
                    if mmax:
                        v = self._parse_range_value(mmax.group(1))
                        if v or 'max' not in rng[key]:
                            rng[key]['max'] = v
                    continue
                if section:
                    mmin = re.search(r'\smin\s+' + num_pat, line)
                    mmax = re.search(r'\smax\s+' + num_pat, line)
                    if mmin or mmax:
                        if mmin:
                            rng[section].setdefault('min', self._parse_range_value(mmin.group(1)) or 0)
                        if mmax:
                            rng[section].setdefault('max', self._parse_range_value(mmax.group(1)))
                    elif re.match(r'\s+value\b', line):
                        pass  # 分行格式中 min/max 在 value 行的下一行
                    elif line.strip():
                        section = None
            return rng

        def _extract_device_text(full_text, path):
            """从全量 getevent -lp 输出中切出目标设备段落"""
            parts = re.split(r'(?m)^add device \d+:\s*', full_text)
            for part in parts[1:]:
                head = part.split('\n', 1)[0].strip().rstrip(':').rstrip()
                if head == path or head.endswith(path.split('/')[-1]):
                    return part
            return ''

        # 事件流中实际出现的原始坐标极值（用于校验/兜底量程）
        obs_max_x = obs_max_y = 0
        for evt in events:
            if evt.get('code') in ('ABS_MT_POSITION_X', 'ABS_X'):
                v = self._parse_event_value(evt.get('value', '0'))
                if v is not None:
                    obs_max_x = max(obs_max_x, v)
            elif evt.get('code') in ('ABS_MT_POSITION_Y', 'ABS_Y'):
                v = self._parse_event_value(evt.get('value', '0'))
                if v is not None:
                    obs_max_y = max(obs_max_y, v)

        try:
            result = subprocess.run(
                [adb, "-s", serial, "shell", "getevent", "-lp", device_path],
                capture_output=True, text=True, timeout=5,
                encoding="utf-8", errors="replace"
            )
            self.after(0, lambda: self._append_log(
                f"[DEBUG] getevent 输出行数: {len(result.stdout.split(chr(10)))}\n", "info"))
            rng = _parse_axis_ranges(result.stdout or '')
            if not (rng.get('X', {}).get('max') and rng.get('Y', {}).get('max')):
                # 部分设备指定路径时不输出轴范围，改为全量 dump 后取该设备段
                result2 = subprocess.run(
                    [adb, "-s", serial, "shell", "getevent", "-lp"],
                    capture_output=True, text=True, timeout=8,
                    encoding="utf-8", errors="replace"
                )
                dev_text = _extract_device_text(result2.stdout or '', device_path)
                rng2 = _parse_axis_ranges(dev_text)
                if rng2.get('X', {}).get('max') and rng2.get('Y', {}).get('max'):
                    rng = rng2
                    self.after(0, lambda: self._append_log(
                        "[DEBUG] 坐标范围来自全量 getevent -lp\n", "info"))
            # 自检：解析出的量程必须覆盖事件流中实际出现的最大原始坐标，
            # 否则视为解析错误（如十进制被按十六进制误读），丢弃并走推断兜底
            if rng.get('X', {}).get('max') and rng.get('Y', {}).get('max'):
                if (obs_max_x and rng['X']['max'] < obs_max_x) or \
                   (obs_max_y and rng['Y']['max'] < obs_max_y):
                    self.after(0, lambda mx=obs_max_x, my=obs_max_y,
                               px=rng['X']['max'], py=rng['Y']['max']: self._append_log(
                        f"[DEBUG] 量程解析异常 (max={px}x{py} < 观测 {mx}x{my})，改用事件推断\n", "warn"))
                    rng = {}
            if rng.get('X', {}).get('max') and rng.get('Y', {}).get('max'):
                off_x = rng['X'].get('min', 0) or 0
                off_y = rng['Y'].get('min', 0) or 0
                span_x = rng['X']['max'] - off_x + 1
                span_y = rng['Y']['max'] - off_y + 1
                input_w, input_h = rng['X']['max'], rng['Y']['max']
            # 如果解析失败，从原始事件值推断输入范围
            if input_w == 0 or input_h == 0:
                raw_max_x, raw_max_y = obs_max_x, obs_max_y
                if raw_max_x > 0 and raw_max_y > 0:
                    # 真 min 未知，按 min=0 处理（观测 min 不等于面板 min）
                    input_w = raw_max_x
                    input_h = raw_max_y
                    off_x = off_y = 0
                    span_x = raw_max_x + 1
                    span_y = raw_max_y + 1
                    self.after(0, lambda w=input_w, h=input_h: self._append_log(
                        f"[DEBUG] 量程由事件观测值推断: {w}x{h}（若未触及边缘可能有偏差）\n", "warn"))
                else:
                    # 无法确定输入范围，使用逻辑分辨率（假设1:1映射）
                    input_w = logical_w
                    input_h = logical_h
                    off_x = off_y = 0
                    span_x = logical_w
                    span_y = logical_h
            self.after(0, lambda w=input_w, h=input_h: self._append_log(
                f"[DEBUG] 输入坐标范围 (input_w x input_h): {w}x{h}\n", "info"))
        except Exception as e:
            input_w, input_h = logical_w, logical_h
            off_x = off_y = 0
            span_x, span_y = logical_w, logical_h
            self.after(0, lambda m=str(e): self._append_log(
                f"[DEBUG] getevent 错误: {m}\n", "warn"))

        self.after(0, lambda lw=logical_w, lh=logical_h, iw=input_w, ih=input_h,
                   ox=off_x, oy=off_y, sx=span_x, sy=span_y: self._append_log(
            f"[DEBUG] 转换参数: logical={lw}x{lh}, input_max={iw}x{ih}, "
            f"offset={ox},{oy}, span={sx},{sy}\n", "info"))

        # 解析触摸事件，转换为 tap/swipe（带时间戳）
        commands = []  # list of (timestamp, command_string)
        last_event_time = 0
        # 多触摸槽支持
        slot_x = {}       # slot_id -> last_x (raw input coords)
        slot_y = {}       # slot_id -> last_y (raw input coords)
        slot_start_x = {} # slot_id -> first_x at touch-down
        slot_start_y = {} # slot_id -> first_y at touch-down
        slot_down_time = {}  # slot_id -> touch_down timestamp
        slot_display = {}    # slot_id -> display_id (多屏支持)
        active_slot = 0
        event_count = 0
        tracking_count = 0
        pos_count = 0
        skipped_count = 0
        swipe_count = 0
        tap_count = 0

        for evt in events:
            type_name = evt.get('type', '')
            code_name = evt.get('code', '')
            raw_value = evt.get('value', '0')
            ts = evt.get('timestamp', 0)
            value = self._parse_event_value(raw_value)

            if value is None:
                continue

            event_count += 1

            if code_name == 'ABS_MT_SLOT':
                active_slot = max(0, value)

            elif code_name == 'ABS_MT_TRACKING_ID':
                tracking_count += 1
                if value >= 0:  # 触摸开始
                    slot_down_time[active_slot] = ts
                    slot_x[active_slot] = None
                    slot_y[active_slot] = None
                    slot_start_x[active_slot] = None
                    slot_start_y[active_slot] = None
                    # 记录该触摸的 display_id
                    slot_display[active_slot] = evt.get('display_id')
                else:  # 触摸结束 (value < 0, e.g. ffffffff -> -1)
                    sx = slot_x.get(active_slot)
                    sy = slot_y.get(active_slot)
                    stx = slot_start_x.get(active_slot)
                    sty = slot_start_y.get(active_slot)
                    down_t = slot_down_time.get(active_slot, ts)

                    if sx is not None and sy is not None and stx is not None and sty is not None:
                        # 转换为屏幕坐标（raw 先减去 min 偏移，再按量程映射到逻辑分辨率）
                        end_scr_x = max(0, min(int((sx - off_x) * logical_w / span_x), logical_w - 1))
                        end_scr_y = max(0, min(int((sy - off_y) * logical_h / span_y), logical_h - 1))
                        start_scr_x = max(0, min(int((stx - off_x) * logical_w / span_x), logical_w - 1))
                        start_scr_y = max(0, min(int((sty - off_y) * logical_h / span_y), logical_h - 1))
                        raw_duration = max(int((ts - down_t) * 1000), 50) if down_t else 100
                        duration = max(min(int(raw_duration / speed), 60000), 100)

                        # 判断是 tap 还是 swipe
                        dx = abs(end_scr_x - start_scr_x)
                        dy = abs(end_scr_y - start_scr_y)

                        # 调试日志: 显示原始坐标和转换后的坐标
                        self.after(0, lambda sx2=sx, sy2=sy, ex=end_scr_x, ey=end_scr_y: self._append_log(
                            f"[DEBUG] 坐标转换: raw=({sx2},{sy2}) -> tap=({ex},{ey})\n", "info"))

                        if dx > 30 or dy > 30:  # 滑动
                            swipe_count += 1
                            # 确定该事件的 display_id
                            evt_did = user_display
                            if evt_did is None and has_multi_display:
                                evt_did = slot_display.get(active_slot)
                            d_prefix = f"-d {evt_did} " if evt_did is not None else ""
                            cmd_str = f"input {d_prefix}swipe {start_scr_x} {start_scr_y} {end_scr_x} {end_scr_y} {duration}"
                        else:  # 点击
                            tap_count += 1
                            # 确定该事件的 display_id
                            evt_did = user_display
                            if evt_did is None and has_multi_display:
                                evt_did = slot_display.get(active_slot)
                            d_prefix = f"-d {evt_did} " if evt_did is not None else ""
                            cmd_str = f"input {d_prefix}tap {end_scr_x} {end_scr_y}"

                        commands.append((ts, cmd_str))
                    else:
                        skipped_count += 1

                    # 清理该槽位
                    slot_x.pop(active_slot, None)
                    slot_y.pop(active_slot, None)
                    slot_start_x.pop(active_slot, None)
                    slot_start_y.pop(active_slot, None)
                    slot_down_time.pop(active_slot, None)
                    slot_display.pop(active_slot, None)

            elif code_name == 'ABS_MT_POSITION_X':
                pos_count += 1
                slot_x[active_slot] = value
                if slot_start_x.get(active_slot) is None:
                    slot_start_x[active_slot] = value

            elif code_name == 'ABS_MT_POSITION_Y':
                pos_count += 1
                slot_y[active_slot] = value
                if slot_start_y.get(active_slot) is None:
                    slot_start_y[active_slot] = value

            elif code_name == 'SYN_REPORT':
                last_event_time = ts

            elif code_name == 'BTN_TOUCH':
                pass

        self.after(0, lambda ec=event_count, tc=tracking_count, pc=pos_count, cc=len(commands), sc=skipped_count, tc2=tap_count, sc2=swipe_count: self._append_log(
            f"[DEBUG] 解析事件: {ec} 个, TRACKING_ID: {tc} 个, POSITION: {pc} 个, 生成命令: {cc} 条 (点击:{tc2} 滑动:{sc2}), 跳过: {sc}\n", "info"))

        return commands

    def _start_playback(self):
        if not self._serial or not self._recorded_events:
            messagebox.showwarning(t("rec.warn_title"), t("rec.warn_select_record"), parent=self)
            return
        try:
            repeat = int(self._repeat_entry.get().strip() or "1")
            delay_ms = int(self._delay_entry.get().strip() or "0")
            speed = float(self._speed_entry.get().strip() or "1.0")
        except ValueError:
            messagebox.showwarning(t("rec.warn_title"), t("rec.warn_params"), parent=self)
            return

        self._playback_running = True
        self._playback_cancelled = False
        self._executing_serial = self._serial  # 记录正在执行的设备
        self._exec_start_time = datetime.datetime.now()  # 记录执行开始时间
        self._btn_play.configure(state="disabled")
        self._btn_stop.configure(state="normal")
        self._btn_record.configure(state="disabled")
        # 不禁用投屏按钮，允许用户切换投屏查看其他设备
        self._btn_mirror.configure(state="normal")
        self._status_label.configure(text="回放中...", text_color=GREEN)
        self._append_log(f"\n{'='*50}\n[PLAYBACK] 次数={repeat} 间隔={delay_ms}ms 速度={speed}x\n", "play")
        # 阻止系统休眠
        _prevent_sleep()
        # 清除设备相册旧文件
        threading.Thread(target=self._clear_device_media, daemon=True).start()
        time.sleep(1)
        # 开始抓取 logcat
        threading.Thread(target=self._start_logcat, daemon=True).start()
        threading.Thread(target=self._do_playback, args=(repeat, delay_ms, speed), daemon=True).start()

    @staticmethod
    def _parse_range_value(raw):
        """解析 getevent -lp 中 min/max 的数值。
        内联格式是无前缀十进制（'max 20352'），不能按十六进制解读；
        带括号形式取括号内十进制；0x 前缀按十六进制；
        8 位以上纯 0 开头的数字视为补零十六进制。"""
        t = raw.strip().rstrip(',')
        m = re.search(r'\(\s*(-?[0-9]+)\s*\)', t)
        if m:
            return int(m.group(1))
        if t[:2] in ('0x', '0X'):
            try:
                return int(t, 16)
            except ValueError:
                return None
        if re.fullmatch(r'[0-9]+', t):
            if len(t) >= 8 and t[0] == '0':
                return int(t, 16)
            return int(t)
        try:
            return int(t, 16)
        except ValueError:
            return None

    @staticmethod
    def _parse_event_value(raw_value):
        """解析 getevent 输出中的数值，返回 int（32位有符号）
        支持 '000009ff'、'2559'、'9ff (2559)' 等形式"""
        v = raw_value.strip()
        m = re.match(r'([0-9a-fA-F]+)\s*\(\s*(-?[0-9]+)\s*\)', v)
        if m:
            return int(m.group(2))
        try:
            n = int(v, 16)
        except ValueError:
            try:
                n = int(v)
            except ValueError:
                return None
        # 转换为 32 位有符号整数（ffffffff -> -1）
        if n >= 0x80000000:
            n -= 0x100000000
        return n

    def _build_playback_script(self, speed):
        """将录制事件转换为 shell 脚本内容，每条命令一行"""
        lines = []
        base_ts = self._recorded_events[0]['timestamp'] if self._recorded_events else 0
        prev_ts = base_ts
        skipped = 0
        MIN_DELAY = 0.008  # 8ms minimum delay between events for Android

        for evt in self._recorded_events:
            type_name = evt.get('type', '')
            code_name = evt.get('code', '')
            device = evt.get('device', '')
            raw_value = evt.get('value', '0')
            ts = evt.get('timestamp', 0)

            tn = self._TYPE_MAP.get(type_name)
            cn = self._CODE_MAP.get(code_name)
            vn = self._parse_event_value(raw_value)

            delay = (ts - prev_ts) / speed if speed > 0 else 0
            prev_ts = ts

            if tn is not None and cn is not None and vn is not None and device:
                # Use minimum delay to ensure Android processes each event
                actual_delay = max(delay, MIN_DELAY)
                if actual_delay > 0.001:
                    sec = actual_delay
                    if sec >= 1.0:
                        lines.append(f"sleep {int(sec)}")
                    else:
                        ms = int(sec * 1000)
                        lines.append(f"sleep 0.{ms:03d}")
                lines.append(f"sendevent {device} {tn} {cn} {vn}")
            else:
                skipped += 1

        return "\n".join(lines), skipped

    def _do_playback(self, repeat, delay_ms, speed):
        """回放：优先使用 input 命令（无需 root），失败则回退到 sendevent"""
        adb = ADBManager.get_adb_path()
        serial = self._serial

        # 先尝试 input 命令方式（无需 root）
        input_commands = self._convert_to_input_commands(self._recorded_events, speed)
        if input_commands:
            self.after(0, lambda c=len(input_commands): self._append_log(
                f"[PLAYBACK] 使用 input 命令模式 ({c} 条命令)\n", "play"))
            self._execute_input_commands(input_commands, repeat, delay_ms, speed)
        else:
            # 回退到 sendevent 方式
            self.after(0, lambda: self._append_log(
                "[PLAYBACK] 无法转换为 input 命令，尝试 sendevent 模式\n", "warn"))
            self._execute_sendevent_commands(repeat, delay_ms, speed)

    def _execute_input_commands(self, commands, repeat, delay_ms, speed=1.0):
        """执行 input 命令（input tap/swipe），保留原始时间间隔（按速度倍率缩放）"""
        adb = ADBManager.get_adb_path()
        serial = self._executing_serial or self._serial

        # commands 格式: [(timestamp, cmd_string), ...]
        # 计算相邻命令之间的时间间隔
        if not speed or speed <= 0:
            speed = 1.0
        gaps = [0.0]
        for i in range(1, len(commands)):
            gap = commands[i][0] - commands[i - 1][0]
            gaps.append(max(gap / speed, 0.02))  # 缩放后最小 20ms 间隔

        for rep in range(repeat):
            if self._playback_cancelled:
                break
            rep_num = rep + 1
            self.after(0, lambda r=rep_num: self._append_log(
                f"\n[PLAYBACK] 第 {r}/{repeat} 次 ({len(commands)} 条命令)\n", "play"))

            try:
                for idx, (ts, cmd) in enumerate(commands):
                    if self._playback_cancelled:
                        break

                    # 在执行前等待（保留原始时间间隔）
                    if idx > 0 and gaps[idx] > 0:
                        time.sleep(gaps[idx])

                    # 执行命令
                    self.after(0, lambda c=cmd: self._append_log(
                        f"  > {c}\n", "info"))
                    proc = subprocess.Popen(
                        [adb, "-s", serial, "shell", cmd],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True, encoding="utf-8", errors="replace"
                    )
                    proc.wait(timeout=5)

                    # 每个 tap/swipe 后额外等待 100ms 让系统处理
                    if cmd.startswith("input "):
                        time.sleep(0.1)

                    if proc.returncode != 0 and proc.stderr:
                        self.after(0, lambda m=proc.stderr.strip()[:200]: self._append_log(
                            f"[WARN] {m}\n", "warn"))

                if self._playback_cancelled:
                    break

            except subprocess.TimeoutExpired:
                try: proc.kill()
                except: pass
            except Exception as e:
                self.after(0, lambda m=str(e): self._append_log(
                    f"[ERROR] 回放异常: {m}\n", "error"))
                break

            # 回放间隔
            if rep < repeat - 1 and not self._playback_cancelled and delay_ms > 0:
                self.after(0, lambda d=delay_ms: self._append_log(
                    f"[PLAYBACK] 等待 {d}ms...\n", "play"))
                time.sleep(delay_ms / 1000.0)

        self.after(0, self._on_playback_done)

    def _execute_sendevent_commands(self, repeat, delay_ms, speed):
        """执行 sendevent 命令（需要 root 权限）"""
        adb = ADBManager.get_adb_path()
        serial = self._serial

        # 先测试 sendevent 是否可用
        try:
            test_result = subprocess.run(
                [adb, "-s", serial, "shell", "sendevent", "/dev/input/event13", "0", "0", "0"],
                capture_output=True, text=True, timeout=5,
                encoding="utf-8", errors="replace"
            )
            if test_result.returncode != 0 and "Permission denied" in (test_result.stderr or ''):
                self.after(0, lambda: self._append_log(
                    "[ERROR] sendevent 权限不足，尝试 adb root...\n", "error"))
                # 尝试获取 root 权限
                root_ok, root_msg = self._check_root()
                if not root_ok:
                    self.after(0, lambda m=root_msg: self._append_log(
                        f"[ERROR] 无法获取 root 权限: {m}\n", "error"))
                    self.after(0, self._on_playback_done)
                    return
        except Exception:
            pass

        # 构建命令列表
        cmd_list = []
        base_ts = self._recorded_events[0]['timestamp'] if self._recorded_events else 0
        prev_ts = base_ts
        skipped = 0
        MIN_DELAY = 0.008

        for evt in self._recorded_events:
            type_name = evt.get('type', '')
            code_name = evt.get('code', '')
            device = evt.get('device', '')
            raw_value = evt.get('value', '0')
            ts = evt.get('timestamp', 0)

            tn = self._TYPE_MAP.get(type_name)
            cn = self._CODE_MAP.get(code_name)
            vn = self._parse_event_value(raw_value)

            delay = (ts - prev_ts) / speed if speed > 0 else 0
            prev_ts = ts

            if tn is not None and cn is not None and vn is not None and device:
                actual_delay = max(delay, MIN_DELAY)
                if actual_delay > 0.001:
                    cmd_list.append(("sleep", actual_delay))
                cmd_list.append(("sendevent", f"{device} {tn} {cn} {vn}"))
            else:
                skipped += 1

        if skipped > 0:
            self.after(0, lambda s=skipped: self._append_log(
                f"[PLAYBACK] 跳过 {s} 个未知事件\n", "warn"))

        if not cmd_list:
            self.after(0, lambda: self._append_log(
                f"[ERROR] 无可执行命令\n", "error"))
            self.after(0, self._on_playback_done)
            return

        self.after(0, lambda c=len(cmd_list): self._append_log(
            f"[PLAYBACK] 生成 {c} 条 sendevent 命令\n", "play"))

        for rep in range(repeat):
            if self._playback_cancelled:
                break
            rep_num = rep + 1
            self.after(0, lambda r=rep_num: self._append_log(
                f"\n[PLAYBACK] 第 {r}/{repeat} 次 ({len(cmd_list)} 条命令)\n", "play"))

            try:
                shell_lines = []
                for cmd_type, cmd_val in cmd_list:
                    if self._playback_cancelled:
                        break
                    if cmd_type == "sleep":
                        ms = int(cmd_val * 1000)
                        if ms >= 1000:
                            shell_lines.append(f"sleep {ms // 1000}")
                        else:
                            shell_lines.append(f"sleep 0.{ms:03d}")
                    else:
                        shell_lines.append(f"sendevent {cmd_val}")

                input_script = "\n".join(shell_lines)

                proc = subprocess.Popen(
                    [adb, "-s", serial, "shell"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True, encoding="utf-8", errors="replace"
                )
                stdout, stderr = proc.communicate(
                    input=input_script, timeout=300)

                if self._playback_cancelled:
                    break

                if proc.returncode != 0 and stderr and stderr.strip():
                    self.after(0, lambda m=stderr.strip()[:200]: self._append_log(
                        f"[WARN] {m}\n", "warn"))

            except subprocess.TimeoutExpired:
                try: proc.kill()
                except: pass
                self.after(0, lambda: self._append_log(
                    f"[ERROR] 回放超时\n", "error"))
                break
            except Exception as e:
                self.after(0, lambda m=str(e): self._append_log(
                    f"[ERROR] 回放异常: {m}\n", "error"))
                break

            if rep < repeat - 1 and not self._playback_cancelled and delay_ms > 0:
                self.after(0, lambda d=delay_ms: self._append_log(
                    f"[PLAYBACK] 等待 {d}ms...\n", "play"))
                time.sleep(delay_ms / 1000.0)

        self.after(0, self._on_playback_done)

    def _stop_playback(self):
        self._playback_cancelled = True
        self._playback_running = False
        # 恢复系统休眠策略
        _allow_sleep()
        # 停止 logcat 抓取
        threading.Thread(target=self._stop_logcat, daemon=True).start()
        # 如果正在批量执行，也停止批量
        any_batch_running = any(s.get("running") for s in self._batch_states.values())
        if any_batch_running:
            for st in self._batch_states.values():
                if st.get("running"):
                    st["cancelled"] = True

    def _on_playback_done(self):
        self._playback_running = False
        self._executing_serial = None  # 清除执行设备标记
        self._mirror_exec_label.configure(text="")  # 清除执行状态指示
        # 恢复系统休眠策略
        _allow_sleep()
        # 批量执行中不重置按钮状态（由 _do_device_batch 控制）
        any_batch_running = any(s.get("running") for s in self._batch_states.values())
        if any_batch_running:
            return
        # 单次回放完成，停止 logcat
        threading.Thread(target=self._stop_logcat, daemon=True).start()
        self._btn_play.configure(state="normal")
        self._btn_stop.configure(state="disabled")
        self._btn_record.configure(state="normal")
        self._btn_mirror.configure(state="normal")
        if self._playback_cancelled:
            self._status_label.configure(text=t("rec.playback_stop"), text_color=YELLOW)
            self._append_log("[PLAYBACK] 已停止\n", "warn")
        else:
            self._status_label.configure(text=t("rec.playback_done"), text_color=GREEN)
            self._append_log("[PLAYBACK] 回放完成\n", "info")
            # 拉取执行结果（照片/视频）
            threading.Thread(target=self._pull_execution_results, daemon=True).start()

    # ═══════════ 脚本保存/加载 ═══════════
    def _save_script(self):
        if not self._recorded_events:
            messagebox.showwarning(t("rec.warn_title"), t("rec.no_save"), parent=self)
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".json",
            filetypes=[("JSON", "*.json")], title="保存脚本",
            initialdir=os.path.join(os.path.expanduser("~"), "Pictures"))
        if not path: return
        script = {'version':'1.0', 'device':self._serial,
                  'created':datetime.datetime.now().isoformat(),
                  'events':self._recorded_events}
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(script, f, ensure_ascii=False, indent=2)
        self._info_label.configure(text=f"Script: {os.path.basename(path)}\nEvents: {len(self._recorded_events)}")
        self._append_log(f"[SAVE] {path}\n", "info")

    def _load_script(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[("JSON", "*.json")],
            title="加载脚本", initialdir=os.path.join(os.path.expanduser("~"), "Pictures"))
        if not path: return
        with open(path, 'r', encoding='utf-8') as f:
            script = json.load(f)
        events = script.get('events', [])
        if not events:
            messagebox.showwarning(t("rec.warn_title"), t("rec.script_empty"), parent=self)
            return
        self._recorded_events = events
        self._btn_play.configure(state="normal")
        self._event_count_label.configure(text=f"{len(events)} events")
        self._info_label.configure(text=f"Script: {os.path.basename(path)}\nEvents: {len(events)}")
        self._append_log(f"[LOAD] {path} ({len(events)} 事件)\n", "info")
        self._status_label.configure(text=t("rec.loaded").format(n=len(events)), text_color=GREEN)
        # 自动添加到队列
        if self._serial:
            name = os.path.basename(path)
            script_device = script.get('device', '')
            queue = self._get_queue()
            queue.append({'name': name, 'path': path, 'events': events, 'device': script_device})
            self._render_queue()
            self._update_device_batch_btn(self._serial)
            self._append_log(f"[QUEUE] 已添加: {name} ({len(events)} 事件) -> 设备 {self._serial}\n", "info")
            self._status_label.configure(text=t("rec.queue_n").format(n=len(queue)), text_color=GREEN)

    def _clear_script(self):
        """清除已录制/加载的脚本"""
        if self._recording:
            messagebox.showwarning(t("rec.warn_title"), t("rec.stop_record_first"), parent=self)
            return
        if self._playback_running:
            messagebox.showwarning(t("rec.warn_title"), t("rec.stop_playback_first"), parent=self)
            return
        if not self._recorded_events:
            self._append_log("[INFO] 当前没有脚本需要清除\n", "info")
            return
        count = len(self._recorded_events)
        self._recorded_events = []
        self._btn_play.configure(state="disabled")
        self._event_count_label.configure(text=t("rec.events"))
        self._info_label.configure(text=t("rec.no_script"))
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")
        self._log_text.configure(state="disabled")
        self._status_label.configure(text=t("rec.script_cleared"), text_color=YELLOW)
        self._append_log(f"[CLEAR] 已清除 {count} 个事件\n", "info")

    # ═══════════ 脚本队列 ═══════════
    def _get_queue(self):
        """获取当前设备的脚本队列"""
        serial = self._current_queue_serial or self._serial
        if not serial:
            return []
        if serial not in self._device_queues:
            self._device_queues[serial] = []
        return self._device_queues[serial]

    def _get_script_device(self, path):
        """从JSON文件中读取录制设备的序列号"""
        if not path or not os.path.isfile(path):
            return ''
        try:
            with open(path, 'r', encoding='utf-8') as f:
                script = json.load(f)
            return script.get('device', '')
        except Exception:
            return ''
    
    def _add_to_queue(self):
        """加载脚本文件并添加到当前设备的队列"""
        if not self._serial:
            messagebox.showwarning(t("rec.warn_title"), t("rec.warn_select_dev"), parent=self)
            return
        path = filedialog.askopenfilename(parent=self, filetypes=[("JSON", "*.json")],
            title="添加脚本到队列", initialdir=os.path.join(os.path.expanduser("~"), "Pictures"))
        if not path:
            return
        try:
            with open(path, 'r', encoding='utf-8') as f:
                script = json.load(f)
            events = script.get('events', [])
        except Exception as e:
            messagebox.showerror(t("rec.warn_title"), f"加载失败: {e}", parent=self)
            return
        if not events:
            messagebox.showwarning(t("rec.warn_title"), t("rec.script_empty"), parent=self)
            return
        # 检查脚本是否在当前设备上录制
        script_device = script.get('device', '')
        if script_device and script_device != self._serial:
            # 脚本录制设备与当前设备不匹配，提示用户
            result = messagebox.askyesno(
                "设备不匹配",
                f"此脚本录制于设备: {script_device}\n"
                f"当前选择设备: {self._serial}\n\n"
                f"不同设备的屏幕分辨率和触摸坐标可能不同，\n"
                f"回放时可能无法正常工作。\n\n"
                f"是否仍然添加到队列？",
                parent=self)
            if not result:
                return
        name = os.path.basename(path)
        queue = self._get_queue()
        queue.append({'name': name, 'path': path, 'events': events, 'device': script_device})
        self._render_queue()
        self._update_device_batch_btn(self._serial)
        self._append_log(f"[QUEUE] 已添加: {name} ({len(events)} 事件) -> 设备 {self._serial}\n", "info")
        if script_device and script_device != self._serial:
            self._append_log(f"[QUEUE] \u26a0 警告: 此脚本录制于 {script_device}，当前设备为 {self._serial}\n", "warn")
        self._status_label.configure(text=t("rec.queue_n").format(n=len(queue)), text_color=GREEN)
    
    def _remove_from_queue(self, idx):
        """从当前设备队列中移除指定脚本"""
        queue = self._get_queue()
        if 0 <= idx < len(queue):
            removed = queue.pop(idx)
            self._render_queue()
            self._update_device_batch_btn(self._serial)
            self._append_log(f"[QUEUE] 已移除: {removed['name']}\n", "info")
    
    def _clear_queue(self):
        """清空当前设备的脚本队列"""
        any_batch_running = any(s.get("running") for s in self._batch_states.values())
        if any_batch_running:
            messagebox.showwarning(t("rec.warn_title"), t("rec.batch_stop_first"), parent=self)
            return
        queue = self._get_queue()
        if not queue:
            return
        count = len(queue)
        queue.clear()
        self._render_queue()
        self._update_device_batch_btn(self._serial)
        self._append_log(f"[QUEUE] 已清空 {count} 个脚本 (设备 {self._serial})\n", "info")
        self._status_label.configure(text="队列已清空", text_color=YELLOW)
    
    def _render_queue(self):
        """重新渲染当前设备的脚本队列列表"""
        for w in self._queue_scroll.winfo_children():
            w.destroy()
        queue = self._get_queue()
        self._queue_count_label.configure(text=f"({len(queue)})")
        if not queue:
            ctk.CTkLabel(self._queue_scroll, text=t("rec.empty_queue"),
                         font=ctk.CTkFont(size=10, family=FONT_UI),
                         text_color=TEXT_LIGHT).pack(pady=10)
            return
        for i, item in enumerate(queue):
            row = ctk.CTkFrame(self._queue_scroll, fg_color=BG_COLOR, corner_radius=RADIUS_SM)
            row.pack(fill="x", padx=2, pady=2)
            # 检查脚本设备是否匹配
            script_device = item.get('device', '') if 'device' in item else self._get_script_device(item.get('path', ''))
            device_mismatch = script_device and script_device != self._serial
            # 序号 + 脚本名
            label_text = f"{i+1}. {item['name']}"
            label_color = RED if device_mismatch else TEXT_PRIMARY
            ctk.CTkLabel(row, text=label_text,
                         font=ctk.CTkFont(size=10, family=FONT_UI),
                         text_color=label_color, anchor="w").pack(side="left", padx=6, pady=4)
            # 事件数
            event_text = f"{len(item['events'])}事件"
            if device_mismatch:
                event_text += f" \u26a0"
            ctk.CTkLabel(row, text=event_text,
                         font=ctk.CTkFont(size=9, family=FONT_UI),
                         text_color=RED if device_mismatch else TEXT_SECONDARY).pack(side="left", padx=2, pady=4)
            # 次数输入框
            count_frame = ctk.CTkFrame(row, fg_color="transparent")
            count_frame.pack(side="left", padx=(8, 0), pady=2)
            ctk.CTkLabel(count_frame, text="次数:",
                         font=ctk.CTkFont(size=9, family=FONT_UI),
                         text_color=TEXT_SECONDARY).pack(side="left")
            count_entry = ctk.CTkEntry(count_frame, width=40, height=20,
                                       font=ctk.CTkFont(size=10, family=FONT_MONO),
                                       fg_color="white", text_color=TEXT_PRIMARY,
                                       border_color=DIVIDER, border_width=1)
            count_entry.insert(0, str(item.get('count', 1)))
            count_entry.pack(side="left", padx=2)
            # 绑定输入变化事件
            count_entry.bind("<FocusOut>", lambda e, idx=i, entry=count_entry: self._update_queue_count(idx, entry.get()))
            count_entry.bind("<Return>", lambda e, idx=i, entry=count_entry: self._update_queue_count(idx, entry.get()))
            # 移除按钮
            ctk.CTkButton(row, text="\u2715", width=22, height=20,
                          fg_color="transparent", text_color=RED, hover_color="#FEE2E2",
                          font=ctk.CTkFont(size=11, family=FONT_UI),
                          command=lambda idx=i: self._remove_from_queue(idx)).pack(side="right", padx=4, pady=2)
            # 上移按钮
            if i > 0:
                ctk.CTkButton(row, text="\u25b2", width=18, height=18,
                              fg_color="transparent", text_color="#6B7280", hover_color="#E5E7EB",
                              font=ctk.CTkFont(size=9, family=FONT_UI),
                              command=lambda idx=i: self._move_queue_item(idx, -1)).pack(side="right", padx=0, pady=2)
            else:
                ctk.CTkLabel(row, text="\u25b2", width=18, text_color="#D1D5DB",
                             font=ctk.CTkFont(size=9, family=FONT_UI)).pack(side="right", padx=0, pady=2)
            # 下移按钮
            if i < len(queue) - 1:
                ctk.CTkButton(row, text="\u25bc", width=18, height=18,
                              fg_color="transparent", text_color="#6B7280", hover_color="#E5E7EB",
                              font=ctk.CTkFont(size=9, family=FONT_UI),
                              command=lambda idx=i: self._move_queue_item(idx, 1)).pack(side="right", padx=0, pady=2)
            else:
                ctk.CTkLabel(row, text="\u25bc", width=18, text_color="#D1D5DB",
                             font=ctk.CTkFont(size=9, family=FONT_UI)).pack(side="right", padx=0, pady=2)
        
    def _move_queue_item(self, idx, direction):
        """调整队列中脚本的顺序"""
        queue = self._get_queue()
        new_idx = idx + direction
        if new_idx < 0 or new_idx >= len(queue):
            return
        # 交换
        queue[idx], queue[new_idx] = queue[new_idx], queue[idx]
        self._render_queue()

    def _update_queue_count(self, idx, value):
        """更新队列中脚本的执行次数"""
        queue = self._get_queue()
        if 0 <= idx < len(queue):
            try:
                count = max(1, int(value))
            except ValueError:
                count = 1
            queue[idx]['count'] = count
    
    # ── 批量帮助 ──
    def _show_batch_help(self):
        """点击 i 图标时弹出帮助对话框"""
        messagebox.showinfo(t("rec.batch_help"),
            t("rec.batch_help_msg"),
            parent=self)
    
    def _open_settings(self):
        """打开设置对话框"""
        from dialogs.settings_dialog import SettingsDialog
        SettingsDialog(self)
    
    def _show_batch_tooltip(self):
        """鼠标悬停时显示浮动提示"""
        if self._batch_tooltip and self._batch_tooltip.winfo_exists():
            return
        try:
            x = self._batch_help_btn.winfo_rootx()
            y = self._batch_help_btn.winfo_rooty() + 30
            self._batch_tooltip = ctk.CTkToplevel(self)
            self._batch_tooltip.wm_overrideredirect(True)
            self._batch_tooltip.wm_geometry(f"+{x-60}+{y}")
            self._batch_tooltip.configure(fg_color="#1F2937")
            ctk.CTkLabel(self._batch_tooltip,
                text=t("rec.batch_help"),
                font=ctk.CTkFont(size=10, family=FONT_UI),
                text_color="white").pack(padx=8, pady=4)
        except Exception:
            pass
    
    def _hide_batch_tooltip(self):
        """鼠标离开时隐藏浮动提示"""
        try:
            if self._batch_tooltip and self._batch_tooltip.winfo_exists():
                self._batch_tooltip.destroy()
            self._batch_tooltip = None
        except Exception:
            pass

    # ── 批量执行 ──
    def _update_device_batch_btn(self, serial):
        """根据设备队列内容更新批量执行按钮状态"""
        state = self._batch_states.get(serial)
        if not state:
            return
        queue = self._device_queues.get(serial, [])
        btn = state["btn"]
        if state.get("running"):
            btn.configure(state="disabled", text=t("rec.batch"))
        elif queue:
            btn.configure(state="normal", text=t("rec.batch"))
        else:
            btn.configure(state="disabled", text=t("rec.batch"))

    def _start_device_batch(self, serial):
        """启动指定设备的批量执行"""
        # 获取该设备的队列
        queue = self._device_queues.get(serial, [])
        if not queue:
            messagebox.showwarning(t("rec.warn_title"),
                t("rec.no_queue").format(d=serial), parent=self)
            return

        # 检查该设备是否已在执行
        state = self._batch_states.get(serial, {})
        if state.get("running"):
            return

        # 检查是否有其他设备正在执行（可选：允许多设备并行）
        for s, st in self._batch_states.items():
            if st.get("running") and s != serial:
                if not messagebox.askyesno(t("rec.warn_title"),
                    f"设备 {s} 正在执行批量任务，\n是否允许 {serial} 同时执行？", parent=self):
                    return
                break

        try:
            repeat = int(self._repeat_entry.get().strip() or "1")
            delay_ms = int(self._delay_entry.get().strip() or "0")
            speed = float(self._speed_entry.get().strip() or "1.0")
        except ValueError:
            messagebox.showwarning(t("rec.warn_title"), t("rec.warn_params"), parent=self)
            return

        # 更新状态
        state["running"] = True
        state["cancelled"] = False
        state["current_index"] = 0
        self._update_device_batch_btn(serial)
        self._executing_serial = serial
        self._exec_start_time = datetime.datetime.now()
        self._playback_running = True

        # 启用停止按钮，禁用其他操作按钮
        self.after(0, lambda: self._btn_stop.configure(state="normal"))
        self.after(0, lambda: self._btn_play.configure(state="disabled"))
        self.after(0, lambda: self._btn_record.configure(state="disabled"))
        self.after(0, lambda: self._btn_mirror.configure(state="disabled"))
        self.after(0, lambda: self._status_label.configure(text=t("rec.running_device").format(d=serial), text_color=GREEN))

        self._append_log(f"\n{'='*50}\n[BATCH] 设备 {serial} 开始批量执行 {len(queue)} 个脚本\n", "play")
        _prevent_sleep()
        threading.Thread(target=self._clear_device_media, daemon=True).start()
        time.sleep(1)
        threading.Thread(target=self._do_device_batch, args=(serial, repeat, delay_ms, speed), daemon=True).start()

    def _do_device_batch(self, serial, repeat, delay_ms, speed):
        """执行指定设备的批量脚本"""
        queue = self._device_queues.get(serial, [])
        state = self._batch_states.get(serial, {})
        total = len(queue)
        adb = ADBManager.get_adb_path()

        for batch_idx in range(total):
            if state.get("cancelled"):
                break
            item = queue[batch_idx]
            state["current_index"] = batch_idx
            item_repeat = item.get('count', 1)
            events = item.get('events', [])
            self.after(0, lambda bi=batch_idx, it=item, t=total, rep=item_repeat, s=serial: self._append_log(
                f"\n[BATCH] ({bi+1}/{t}) 设备 {s} 执行: {it['name']} ({len(events)} 事件, {rep} 次)\n", "play"))

            # 转换为 input 命令
            input_commands = self._convert_to_input_commands(events, speed)
            if not input_commands:
                self.after(0, lambda s=serial, bi=batch_idx: self._append_log(
                    f"[BATCH] 设备 {s} 脚本 {bi+1} 无法转换为 input 命令\n", "error"))
                continue

            # 计算命令间隔（按速度倍率缩放）
            gaps = [0.0]
            for i in range(1, len(input_commands)):
                gap = input_commands[i][0] - input_commands[i - 1][0]
                gaps.append(max(gap / (speed if speed and speed > 0 else 1.0), 0.02))

            # 执行脚本
            try:
                for rep in range(item_repeat):
                    if state.get("cancelled"):
                        break
                    self.after(0, lambda r=rep+1, ri=item_repeat, s=serial: self._append_log(
                        f"[BATCH] 设备 {s} 第 {r}/{ri} 次\n", "play"))

                    for idx, (ts, cmd) in enumerate(input_commands):
                        if state.get("cancelled"):
                            break
                        if idx > 0 and gaps[idx] > 0:
                            time.sleep(gaps[idx])
                        self.after(0, lambda c=cmd: self._append_log(f"  > {c}\n", "info"))
                        try:
                            proc = subprocess.Popen(
                                [adb, "-s", serial, "shell", cmd],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace"
                            )
                            proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            try: proc.kill()
                            except: pass
                        except Exception as e:
                            self.after(0, lambda m=str(e): self._append_log(
                                f"[BATCH] 命令执行异常: {m}\n", "error"))
                        if cmd.startswith("input "):
                            time.sleep(0.1)

                    # 重复间隔
                    if rep < item_repeat - 1 and not state.get("cancelled") and delay_ms > 0:
                        time.sleep(delay_ms / 1000.0)

            except Exception as e:
                self.after(0, lambda s=serial, e=e: self._append_log(
                    f"[BATCH] 设备 {s} 脚本执行异常: {e}\n", "error"))

            # 脚本间等待
            if batch_idx < total - 1 and not state.get("cancelled") and delay_ms > 0:
                d = delay_ms / 1000.0
                self.after(0, lambda dl=d, s=serial: self._append_log(
                    f"[BATCH] 设备 {s} 脚本间等待 {dl}s...\n", "play"))
                time.sleep(d)

        self.after(0, lambda s=serial: self._on_device_batch_done(s))

    def _on_device_batch_done(self, serial):
        """设备批量执行完成回调"""
        state = self._batch_states.get(serial, {})
        state["running"] = False
        state["current_index"] = 0
        self._update_device_batch_btn(serial)

        if state.get("cancelled"):
            self._append_log(f"[BATCH] 设备 {serial} 批量执行已停止\n", "warn")
        else:
            queue = self._device_queues.get(serial, [])
            done = len(queue)
            self._append_log(f"[BATCH] 设备 {serial} 全部完成 ({done} 个脚本)\n", "info")

        state["cancelled"] = False
        if self._executing_serial == serial:
            self._executing_serial = None

        # 检查是否所有设备都已完成
        any_batch_running = any(s.get("running") for s in self._batch_states.values())
        if not any_batch_running:
            self._playback_running = False
            self._playback_cancelled = False
            # 恢复工具栏按钮
            self._btn_stop.configure(state="disabled")
            self._btn_play.configure(state="normal")
            self._btn_record.configure(state="normal")
            self._btn_mirror.configure(state="normal")
            self._status_label.configure(text=t("rec.playback_done"), text_color=GREEN)
            _allow_sleep()
            threading.Thread(target=self._stop_logcat, daemon=True).start()

    def _stop_batch_playback(self):
        """停止所有设备的批量执行"""
        # 停止所有正在执行的设备
        for serial, state in self._batch_states.items():
            if state.get("running"):
                state["cancelled"] = True
                state["running"] = False
                self._update_device_batch_btn(serial)
        self._playback_cancelled = True
        self._playback_running = False
        self._executing_serial = None
        # 恢复工具栏按钮
        self._btn_stop.configure(state="disabled")
        self._btn_play.configure(state="normal")
        self._btn_record.configure(state="normal")
        self._btn_mirror.configure(state="normal")
        self._status_label.configure(text=t("rec.playback_stop"), text_color=YELLOW)
        # 恢复系统休眠策略
        _allow_sleep()
        # 停止 logcat 抓取
        threading.Thread(target=self._stop_logcat, daemon=True).start()

    # ═══════════ 设备媒体管理 ═══════════
    def _clear_device_media(self):
        """测试前清除设备 DCIM/Camera 目录"""
        if not self._serial:
            return
        adb = ADBManager.get_adb_path()
        serial = self._serial
        try:
            # 先列出要删除的文件数量
            list_result = subprocess.run(
                [adb, "-s", serial, "shell",
                 "ls /sdcard/DCIM/Camera/ 2>/dev/null"],
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace"
            )
            before_count = len([f for f in list_result.stdout.strip().split('\n') if f.strip()])
            # 使用 find + exec 删除（Android shell 不支持 * 通配符展开）
            subprocess.run(
                [adb, "-s", serial, "shell",
                 "find /sdcard/DCIM/Camera -maxdepth 1 -type f -exec rm {} +"],
                capture_output=True, text=True, timeout=15,
                encoding="utf-8", errors="replace"
            )
            # 也清除 .pending 文件
            subprocess.run(
                [adb, "-s", serial, "shell",
                 "find /sdcard/DCIM/Camera -maxdepth 1 -name '.*' -exec rm {} +"],
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace"
            )
            # 触发媒体扫描更新
            subprocess.run(
                [adb, "-s", serial, "shell",
                 "am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file:///sdcard/DCIM/Camera/"],
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace"
            )
            self.after(0, lambda c=before_count: self._append_log(
                f"[MEDIA] 已清除设备 DCIM/Camera 目录 (删除 {c} 个文件)\n", "info"))
            # 验证清除结果
            verify_result = subprocess.run(
                [adb, "-s", serial, "shell",
                 "ls /sdcard/DCIM/Camera/ 2>/dev/null | wc -l"],
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace"
            )
            remaining = verify_result.stdout.strip()
            if remaining and remaining != '0':
                self.after(0, lambda r=remaining: self._append_log(
                    f"[MEDIA] 警告: 仍有 {r} 个文件未清除\n", "warn"))
        except Exception as e:
            self.after(0, lambda m=str(e): self._append_log(
                f"[MEDIA] 清除失败: {m}\n", "warn"))

    def _pull_execution_results(self):
        """测试后拉取设备 DCIM/Camera 中的所有照片/视频到 logcat 目录"""
        if not self._serial:
            return
        serial = self._serial
        adb = ADBManager.get_adb_path()
        
        # 步骤1: 先退出相机应用
        self.after(0, lambda: self._append_log(
            "[INFO] 正在退出相机应用...\n", "info"))
        try:
            # 强制停止相机应用
            subprocess.run(
                [adb, "-s", serial, "shell",
                 "am force-stop com.android.camera"],
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace"
            )
            # 也尝试其他常见的相机包名
            subprocess.run(
                [adb, "-s", serial, "shell",
                 "am force-stop com.android.camera2"],
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace"
            )
            # 按HOME键确保回到主屏幕
            subprocess.run(
                [adb, "-s", serial, "shell",
                 "input keyevent KEYCODE_HOME"],
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace"
            )
            self.after(0, lambda: self._append_log(
                "[INFO] 相机已退出，等待2秒确保完全关闭...\n", "info"))
            time.sleep(2)  # 等待相机完全退出
        except Exception as e:
            self.after(0, lambda m=str(e): self._append_log(
                f"[WARN] 退出相机时出错: {m}\n", "warn"))
        
        # 弹窗提醒（非阻塞，不等用户点击）
        self.after(0, lambda: messagebox.showinfo(
            "拉取结果",
            "相机已退出，正在等待2分钟让设备完成处理...\n\n"
            "等待完成后将自动拉取照片和视频。\n\n"
            "期间请不要断开设备连接。",
            parent=self))
        # 自动等待2分钟让设备完成处理
        self.after(0, lambda: self._append_log(
            "[INFO] 相机已退出，等待2分钟让设备完成照片/视频处理...\n", "info"))
        for remaining in range(120, 0, -1):
            mins, secs = divmod(remaining, 60)
            self.after(0, lambda m=mins, s=secs: self._append_log(
                f"\r[INFO] 倒计时 {m:02d}:{s:02d}", "info"))
            time.sleep(1)
        self.after(0, lambda: self._append_log(
            "\n[INFO] 等待完成，开始拉取文件...\n", "info"))
        save_dir = self._get_save_path()
        dcim_path = "/sdcard/DCIM/Camera"
        pulled_files = []
        try:
            # 用 find 列出所有媒体文件（比 ls 更可靠）
            result = subprocess.run(
                [adb, "-s", serial, "shell",
                 f"find {dcim_path} -maxdepth 1 -type f 2>/dev/null"],
                capture_output=True, text=True, timeout=15,
                encoding="utf-8", errors="replace"
            )
            # 调试: 显示原始输出
            self.after(0, lambda raw=result.stdout[:800]: self._append_log(
                f"[DEBUG] find 原始输出:\n{raw}\n", "info"))
            if result.returncode != 0 or not result.stdout.strip():
                self.after(0, lambda: self._append_log(
                    "[RESULT] 设备相册中无文件\n", "info"))
                self.after(0, lambda: messagebox.showinfo(
                    "拉取完成", "设备相册中没有找到照片或视频。", parent=self))
                return
            media_exts = ('.jpg', '.jpeg', '.png', '.mp4', '.mkv', '.3gp', '.heic', '.dng')
            # find 返回完整路径
            all_files = [line.strip() for line in result.stdout.strip().split('\n') if line.strip()]
            media_files = []
            for f in all_files:
                if f.lower().endswith(media_exts):
                    media_files.append(f)  # 保留完整路径
            self.after(0, lambda c=len(media_files), all_f=all_files[:20]: self._append_log(
                f"[RESULT] 设备上发现 {c} 个媒体文件 (共 {len(all_files)} 个文件)，开始拉取...\n"
                f"[DEBUG] 文件列表: {all_f}\n", "info"))
            # 逐个拉取文件
            for remote_path in media_files:
                filename = os.path.basename(remote_path)
                local = os.path.join(save_dir, filename)
                # 避免重名覆盖，加时间戳
                if os.path.isfile(local):
                    base, ext = os.path.splitext(filename)
                    ts = datetime.datetime.now().strftime("%H%M%S")
                    filename = f"{base}_{ts}{ext}"
                    local = os.path.join(save_dir, filename)
                pull_result = subprocess.run(
                    [adb, "-s", serial, "pull", remote_path, local],
                    capture_output=True, text=True, timeout=120,
                    encoding="utf-8", errors="replace"
                )
                if pull_result.returncode == 0 and os.path.isfile(local):
                    size = os.path.getsize(local)
                    pulled_files.append((filename, size))
                    self.after(0, lambda n=filename: self._append_log(
                        f"  \u2713 已拉取: {n}\n", "info"))
                else:
                    self.after(0, lambda n=filename: self._append_log(
                        f"  \u2717 拉取失败: {n}\n", "warn"))
        except Exception as e:
            self.after(0, lambda m=str(e): self._append_log(
                f"[RESULT] 拉取失败: {m}\n", "warn"))
        # 日志输出
        if pulled_files:
            self.after(0, lambda: self._append_log(
                f"\n[RESULT] 共拉取 {len(pulled_files)} 个文件:\n", "info"))
            for fname, fsize in pulled_files:
                if fsize > 1024 * 1024:
                    size_str = f"{fsize / (1024*1024):.1f}MB"
                else:
                    size_str = f"{fsize / 1024:.1f}KB"
                self.after(0, lambda n=fname, s=size_str: self._append_log(
                    f"  \u2192 {n} ({s})\n", "info"))
            self.after(0, lambda: self._append_log(
                f"[RESULT] 保存目录: {save_dir}\n", "info"))
            # 拉取完成提醒
            count = len(pulled_files)
            self.after(0, lambda c=count, d=save_dir: messagebox.showinfo(
                "拉取完成",
                f"已成功拉取 {c} 个文件\n\n"
                f"保存目录:\n{d}",
                parent=self))
        else:
            self.after(0, lambda: self._append_log(
                "[RESULT] 未发现照片或视频\n", "info"))
            self.after(0, lambda: messagebox.showinfo(
                "拉取完成", "未找到照片或视频文件。", parent=self))

    # ═══════════ 日志 ═══════════
    def _append_log(self, text, tag="info"):
        def _do():
            self._log_text.configure(state="normal")
            self._log_text.insert("end", text, tag)
            self._log_text.see("end")
        self.after(0, _do)

    def _set_log(self, text):
        self._bottom_label.configure(text=text)

    # ═══════════ 窗口控制 ═══════════
    def _minimize_window(self):
        """最小化窗口"""
        self.iconify()

    def _toggle_maximize(self):
        """切换最大化/还原"""
        if self._is_maximized:
            # 还原
            if self._saved_geometry:
                self.geometry(self._saved_geometry)
            self._is_maximized = False
        else:
            # 最大化
            self._saved_geometry = self.geometry()
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            self.geometry(f"{sw}x{sh-40}+0+0")
            self._is_maximized = True

    def _on_global_double_click(self, event):
        """全局双击切换最大化/还原，忽略交互控件"""
        # 忽略按钮、输入框、下拉框等交互控件上的双击
        widget = event.widget
        ignore_types = ('CTkButton', 'CTkEntry', 'CTkComboBox', 'CTkTextbox',
                        'CTkCheckBox', 'CTkRadioButton', 'CTkSwitch',
                        'CTkSlider', 'CTkProgressBar')
        w = widget
        while w:
            wtype = w.__class__.__name__
            if wtype in ignore_types:
                return
            # 忽略 scrcpy 投屏控件的双击
            if 'scrcpy' in wtype.lower():
                return
            w = w.master
        self._toggle_maximize()

    def _on_close(self):
        """关闭窗口"""
        # 测试执行中，弹窗确认是否关闭
        any_batch_running = any(s.get("running") for s in self._batch_states.values())
        if self._playback_running or any_batch_running or self._recording:
            if not messagebox.askyesno(
                "确认关闭",
                "当前有测试正在执行，关闭将中断测试。\n\n确定要关闭吗？",
                parent=self):
                return
        self._recording = False
        self._playback_cancelled = True
        # 停止所有批量执行
        for st in self._batch_states.values():
            st["cancelled"] = True
        self._hide_batch_tooltip()
        self._stop_logcat()
        self._scrcpy_controller.stop()
        if self._getevent_proc:
            try: self._getevent_proc.kill()
            except: pass
        self.destroy()

    # ═══════════ Logcat 抓取 ═══════════
    def _start_logcat(self, script_name=None):
        """清空并开始抓取 logcat, 可指定脚本名用于批量模式"""
        if not self._serial:
            return
        # 如果已有 logcat 在运行，先停止（防止重复抓取）
        if self._logcat_proc:
            try:
                self._logcat_proc.terminate()
                self._logcat_proc.wait(timeout=3)
            except Exception:
                try: self._logcat_proc.kill()
                except: pass
            self._logcat_proc = None
        adb = ADBManager.get_adb_path()
        serial = self._serial
        # 先清空 logcat
        try:
            subprocess.run([adb, "-s", serial, "logcat", "-c"],
                           capture_output=True, timeout=5)
        except Exception:
            pass
        # 创建 logcat 保存目录
        logcat_dir = self._get_save_path()
        self._logcat_dir = logcat_dir
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        # 批量模式下用脚本名命名，否则用默认名
        if script_name:
            # 去掉扩展名
            base = os.path.splitext(os.path.basename(script_name))[0]
            self._logcat_file = os.path.join(logcat_dir, f"{base}_{ts}.log")
        else:
            self._logcat_file = os.path.join(logcat_dir, f"logcat_{serial}_{ts}.log")
        # 启动 logcat 抓取
        try:
            logcat_out = open(self._logcat_file, 'w', encoding='utf-8', errors='replace')
            self._logcat_proc = subprocess.Popen(
                [adb, "-s", serial, "logcat", "-v", "threadtime"],
                stdout=logcat_out, stderr=subprocess.DEVNULL)
            self.after(0, lambda: self._append_log(
                f"[LOGCAT] 已清空并开始抓取 logcat\n"
                f"[LOGCAT] 保存路径: {self._logcat_file}\n", "info"))
        except Exception as e:
            self.after(0, lambda e=str(e): self._append_log(
                f"[LOGCAT] 启动失败: {e}\n", "warn"))

    def _stop_logcat(self):
        """停止 logcat 抓取并保存文件"""
        if self._logcat_proc:
            try:
                self._logcat_proc.terminate()
                self._logcat_proc.wait(timeout=3)
            except Exception:
                try: self._logcat_proc.kill()
                except: pass
            self._logcat_proc = None
        if self._logcat_file and os.path.isfile(self._logcat_file):
            size = os.path.getsize(self._logcat_file)
            size_kb = size / 1024
            if size_kb > 1024:
                size_str = f"{size_kb/1024:.1f}MB"
            else:
                size_str = f"{size_kb:.1f}KB"
            self.after(0, lambda s=size_str: self._append_log(
                f"[LOGCAT] 已保存: {self._logcat_file} ({s})\n", "info"))
            self._logcat_file = None

    def _stop_logcat(self):
        """停止 logcat 抓取并保存文件"""
        if self._logcat_proc:
            try:
                self._logcat_proc.terminate()
                self._logcat_proc.wait(timeout=3)
            except Exception:
                try: self._logcat_proc.kill()
                except: pass
            self._logcat_proc = None
        if self._logcat_file and os.path.isfile(self._logcat_file):
            size = os.path.getsize(self._logcat_file)
            size_kb = size / 1024
            if size_kb > 1024:
                size_str = f"{size_kb/1024:.1f}MB"
            else:
                size_str = f"{size_kb:.1f}KB"
            self.after(0, lambda s=size_str: self._append_log(
                f"[LOGCAT] 已保存: {self._logcat_file} ({s})\n", "info"))
            self._logcat_file = None
