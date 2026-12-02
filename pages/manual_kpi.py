import customtkinter as ctk
from tkinter import ttk, messagebox, filedialog
from tkinter import Text as TkText
import threading
import os
import re
import time
import datetime
import subprocess
import sys
import signal
from config import (
    BG_COLOR, CARD_BG, TERMINAL_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, RED, YELLOW,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from adb_manager import ADBManager
import ui_thread
from lang import t
import jitter_bridge

# memory_kpi_reader.py 所在目录
if getattr(sys, 'frozen', False):
    _MEMORY_SCRIPT_DIR = os.path.join(sys._MEIPASS,
                                       "script", "Manual Memory", "memory_kpi_reader_shared")
else:
    _MEMORY_SCRIPT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                                      "script", "Manual Memory", "memory_kpi_reader_shared")


class PageManualKPI(ctk.CTkFrame):
    """手动 KPI / Memory 测试页面（多设备）"""

    def __init__(self, master):
        super().__init__(master, fg_color=BG_COLOR, corner_radius=0)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._device_vars = {}
        self._testing = False
        self._test_cancelled = False
        self._logcat_procs = {}
        self._stopped_devices = set()  # 已被单独停止的设备

        # 模式: "kpi" / "memory" / "jitter"
        self._mode = "kpi"
        self._mem_proc = None          # memory 子进程
        self._jitter_rec_proc = None   # (legacy, no longer used)

        # ── 顶部标题 + 工具栏 ──
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(16, 0))
        header.grid_columnconfigure(1, weight=1)

        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.grid(row=0, column=0, columnspan=2, sticky="ew")

        ctk.CTkLabel(title_row, text=t("mkpi.title"),
                     font=ctk.CTkFont(size=20, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left")
        ctk.CTkLabel(title_row, text=t("mkpi.subtitle"),
                     font=ctk.CTkFont(size=13, family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(side="left", padx=(12, 0))

        toolbar = ctk.CTkFrame(header, fg_color="transparent")
        toolbar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        ctk.CTkButton(toolbar, text=t("mkpi.refresh"), width=100, height=32,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12, family=FONT_UI),
                      command=self._refresh_devices
                      ).pack(side="left", padx=(0, 8))

        self._btn_start = ctk.CTkButton(
            toolbar, text=t("mkpi.start"), width=110, height=32,
            fg_color=GREEN, text_color="white",
            hover_color="#16A34A", font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
            command=self._start_test
        )
        self._btn_start.pack(side="left", padx=(0, 8))

        self._btn_stop = ctk.CTkButton(
            toolbar, text=t("mkpi.stop"), width=110, height=32,
            fg_color=RED, text_color="white",
            hover_color="#DC2626", font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
            command=self._stop_test, state="disabled"
        )
        self._btn_stop.pack(side="left", padx=(0, 8))

        ctk.CTkButton(toolbar, text=t("mkpi.clear_log"), width=90, height=32,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._clear_log
                      ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(toolbar, text=t("mkpi.select_all"), width=60, height=32,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._select_all_devices
                      ).pack(side="left")

        self._status_label = ctk.CTkLabel(
            toolbar, text=t("mkpi.detecting"),
            font=ctk.CTkFont(size=12, family=FONT_UI), text_color=TEXT_SECONDARY
        )
        self._status_label.pack(side="right")

        # ── 主体：左侧设备 + 右侧设置/日志 ──
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=24, pady=(8, 16))
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        # 左侧设备列表
        dev_panel = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG, width=260)
        dev_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        dev_panel.grid_propagate(False)

        ctk.CTkLabel(dev_panel, text=t("mkpi.connected_dev"),
                     font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY
                     ).pack(padx=14, pady=(14, 8), anchor="w")
        self._dev_scroll = ctk.CTkScrollableFrame(dev_panel, fg_color="transparent")
        self._dev_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # 右侧
        right_panel = ctk.CTkFrame(body, fg_color="transparent")
        right_panel.grid(row=0, column=1, sticky="nsew")
        right_panel.grid_columnconfigure(0, weight=1)
        right_panel.grid_rowconfigure(2, weight=1)

        # ── 设置卡片 ──
        settings_card = ctk.CTkFrame(right_panel, fg_color=CARD_BG, corner_radius=RADIUS_MD,
                                     border_width=1, border_color="#E8ECF4")
        settings_card.grid(row=0, column=0, sticky="ew", padx=0, pady=(0, 8))
        settings_card.grid_columnconfigure(0, weight=1)

        settings_header = ctk.CTkFrame(settings_card, fg_color="transparent")
        settings_header.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 4))
        ctk.CTkLabel(settings_header, text=t("mkpi.settings"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color="#E67700").pack(side="left")

        # ── 模式选择 (KPI / Memory / Video Jitter) ──
        mode_frame = ctk.CTkFrame(settings_card, fg_color="transparent")
        mode_frame.grid(row=1, column=0, sticky="ew", padx=14, pady=(2, 4))

        self._btn_mode_kpi = ctk.CTkButton(
            mode_frame, text="Camera KPI", width=110, height=28,
            corner_radius=RADIUS_SM, font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
            fg_color=ACCENT, text_color="white", hover_color=ACCENT_END,
            command=lambda: self._on_mode_changed("kpi"))
        self._btn_mode_kpi.pack(side="left", padx=(0, 6))

        self._btn_mode_mem = ctk.CTkButton(
            mode_frame, text="Memory KPI", width=110, height=28,
            corner_radius=RADIUS_SM, font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
            fg_color=ACCENT_LIGHT, text_color=ACCENT, hover_color=ACCENT_HOVER,
            command=lambda: self._on_mode_changed("memory"))
        self._btn_mode_mem.pack(side="left", padx=(0, 6))

        self._btn_mode_jitter = ctk.CTkButton(
            mode_frame, text="Video Jitter", width=110, height=28,
            corner_radius=RADIUS_SM, font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
            fg_color=ACCENT_LIGHT, text_color=ACCENT, hover_color=ACCENT_HOVER,
            command=lambda: self._on_mode_changed("jitter"))
        self._btn_mode_jitter.pack(side="left")

        # Video Jitter 提示文字
        self._jitter_hint_label = ctk.CTkLabel(
            mode_frame, 
            text=t("mkpi.jitter_hint"),
            font=ctk.CTkFont(size=11, family="Microsoft YaHei"),
            text_color="#8B6914", wraplength=400, justify="left")
        # 不打包，初始隐藏，只在 jitter 模式时显示

        # ── KPI 模式设置（拍照次数、间隔）──
        self._kpi_settings = ctk.CTkFrame(settings_card, fg_color="transparent")
        self._kpi_settings.grid(row=2, column=0, sticky="ew", padx=14, pady=(4, 6))

        ctk.CTkLabel(self._kpi_settings, text=t("mkpi.shot_count"),
                     font=ctk.CTkFont(size=12, family=FONT_UI), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(0, 4))
        self._shot_count_entry = ctk.CTkEntry(
            self._kpi_settings, width=50, height=28, font=ctk.CTkFont(size=12, family=FONT_UI),
            border_width=1, border_color="#D0D5DD"
        )
        self._shot_count_entry.insert(0, "10")
        self._shot_count_entry.pack(side="left", padx=(0, 2))
        ctk.CTkLabel(self._kpi_settings, text=t("mkpi.shots"),
                     font=ctk.CTkFont(size=12, family=FONT_UI), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(0, 20))

        ctk.CTkLabel(self._kpi_settings, text=t("mkpi.interval"),
                     font=ctk.CTkFont(size=12, family=FONT_UI), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(0, 4))
        self._interval_entry = ctk.CTkEntry(
            self._kpi_settings, width=50, height=28, font=ctk.CTkFont(size=12, family=FONT_UI),
            border_width=1, border_color="#D0D5DD"
        )
        self._interval_entry.insert(0, "5")
        self._interval_entry.pack(side="left", padx=(0, 2))
        ctk.CTkLabel(self._kpi_settings, text=t("mkpi.sec"),
                     font=ctk.CTkFont(size=12, family=FONT_UI), text_color=TEXT_SECONDARY
                     ).pack(side="left")

        # ── Memory 模式设置（默认隐藏）──
        self._mem_settings = ctk.CTkFrame(settings_card, fg_color="transparent")
        # 不 grid —— 切换到 memory 模式时再显示

        self._mem_slow_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(self._mem_settings, text=t("mkpi.slow"),
                        variable=self._mem_slow_var,
                        font=ctk.CTkFont(size=12, family=FONT_UI), text_color=TEXT_SECONDARY,
                        fg_color=ACCENT, hover_color=ACCENT
                        ).pack(side="left", padx=(0, 20))

        self._mem_free_ram_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(self._mem_settings, text=t("mkpi.free_mem"),
                        variable=self._mem_free_ram_var,
                        font=ctk.CTkFont(size=12, family=FONT_UI), text_color=TEXT_SECONDARY,
                        fg_color=ACCENT, hover_color=ACCENT
                        ).pack(side="left", padx=(0, 20))

        ctk.CTkLabel(self._mem_settings, text=t("mkpi.filter"),
                     font=ctk.CTkFont(size=12, family=FONT_UI), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(0, 4))
        self._mem_process_entry = ctk.CTkEntry(
            self._mem_settings, width=140, height=28, font=ctk.CTkFont(size=11, family=FONT_UI),
            border_width=1, border_color="#D0D5DD",
            placeholder_text=t("mkpi.filter_hint")
        )
        self._mem_process_entry.pack(side="left")

        # ── Video Jitter 模式设置（默认隐藏）──
        self._jitter_settings = ctk.CTkFrame(settings_card, fg_color="transparent")
        # 不 grid —— 切换到 jitter 模式时再显示

        # 录制设置行
        rec_label = ctk.CTkLabel(self._jitter_settings, text=t("mkpi.jitter_video_settings"),
                     font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                     text_color="#E67700")
        rec_label.pack(anchor="w", pady=(0, 4))

        rec_row = ctk.CTkFrame(self._jitter_settings, fg_color="transparent")
        rec_row.pack(fill="x")

        ctk.CTkLabel(rec_row, text=t("mkpi.jitter_resolution"),
                     font=ctk.CTkFont(size=11, family=FONT_UI), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(0, 2))
        self._jitter_resolution = ctk.CTkComboBox(
            rec_row, width=140, height=26,
            values=["FHD (1920x1080)", "2K (2560x1440)", "4K (3840x2160)", "8K (7680x4320)"],
            font=ctk.CTkFont(size=11, family=FONT_MONO),
            fg_color="white", button_color="#D0D5DD",
            button_hover_color="#B8BFC8",
            dropdown_fg_color="white",
            dropdown_hover_color="#F0F2F5",
            dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            border_color="#D0D5DD", border_width=1,
            corner_radius=RADIUS_SM,
            state="readonly")
        self._jitter_resolution.set("FHD (1920x1080)")
        self._jitter_resolution.pack(side="left")
        self._jitter_fps = self._make_param_entry(rec_row, t("mkpi.jitter_fps"), "30", 50)
        self._jitter_duration = self._make_param_entry(rec_row, t("mkpi.jitter_duration"), "60", 50)
        self._jitter_threshold = self._make_param_entry(rec_row, t("mkpi.jitter_threshold"), "3", 50)

        # ── 自定义视频分析区域 ──
        custom_label = ctk.CTkLabel(self._jitter_settings, text=t("mkpi.jitter_custom_title"),
                     font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                     text_color="#2196F3")
        custom_label.pack(anchor="w", pady=(12, 4))

        custom_hint = ctk.CTkLabel(self._jitter_settings, text=t("mkpi.jitter_custom_hint"),
                     font=ctk.CTkFont(size=10, family=FONT_UI), text_color=TEXT_LIGHT, anchor="w")
        custom_hint.pack(anchor="w", pady=(0, 4))

        # 文件选择行
        file_row = ctk.CTkFrame(self._jitter_settings, fg_color="transparent")
        file_row.pack(fill="x")

        ctk.CTkLabel(file_row, text=t("mkpi.jitter_custom_file"),
                     font=ctk.CTkFont(size=11, family=FONT_UI), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(0, 2))

        self._custom_video_path = ctk.StringVar(value="")
        self._custom_video_entry = ctk.CTkEntry(
            file_row, textvariable=self._custom_video_path, width=200, height=26,
            font=ctk.CTkFont(size=11, family=FONT_MONO),
            fg_color="white", text_color=TEXT_PRIMARY,
            border_color="#D0D5DD", border_width=1,
            corner_radius=RADIUS_SM,
            placeholder_text="...")
        self._custom_video_entry.pack(side="left", padx=(0, 4))

        ctk.CTkButton(
            file_row, text=t("mkpi.jitter_custom_browse"), width=60, height=26,
            corner_radius=RADIUS_SM, fg_color="#2196F3", text_color="white",
            hover_color="#1976D2", font=ctk.CTkFont(size=11, family=FONT_UI),
            command=self._browse_custom_video
        ).pack(side="left", padx=(0, 8))

        # 自定义帧率
        self._custom_fps = self._make_param_entry(file_row, t("mkpi.jitter_custom_fps"), "30", 50)

        # 分析按钮
        self._btn_custom_analyze = ctk.CTkButton(
            file_row, text=t("mkpi.jitter_custom_analyze"), width=80, height=26,
            corner_radius=RADIUS_SM, fg_color="#FF9800", text_color="white",
            hover_color="#F57C00", font=ctk.CTkFont(size=11, family=FONT_UI, weight="bold"),
            command=self._analyze_custom_video
        )
        self._btn_custom_analyze.pack(side="left")

        # 保存目录
        dir_card = ctk.CTkFrame(settings_card, fg_color="#FAFAFA", corner_radius=RADIUS_SM)
        dir_card.grid(row=3, column=0, sticky="ew", padx=10, pady=(4, 12))
        dir_card.grid_columnconfigure(0, weight=1)

        self._output_dir = os.path.join(os.path.expanduser("~"), "Pictures", "Video_Jitter")
        self._dir_label = ctk.CTkLabel(
            dir_card, text=self._output_dir,
            font=ctk.CTkFont(size=11, family=FONT_UI), text_color=TEXT_SECONDARY, anchor="w"
        )
        self._dir_label.grid(row=0, column=0, sticky="w", padx=10, pady=8)

        ctk.CTkButton(
            dir_card, text=t("mkpi.change_dir"), width=70, height=28,
            corner_radius=RADIUS_SM, fg_color=ACCENT, text_color="white",
            hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=11, family=FONT_UI),
            command=self._choose_output_dir
        ).grid(row=0, column=1, padx=10, pady=8)

        # ── 日志输出区域 ──
        log_header = ctk.CTkFrame(right_panel, fg_color="transparent")
        log_header.grid(row=1, column=0, sticky="ew", padx=2, pady=(4, 0))
        # 彩色指示条：Camera KPI 绿色，Memory KPI 蓝色
        self._log_indicator = ctk.CTkLabel(log_header, text="", width=6, height=20,
                     fg_color="#4CAF50", corner_radius=3)
        self._log_indicator.pack(side="left", padx=(0, 8))
        self._log_title_label = ctk.CTkLabel(log_header, text=t("mkpi.test_log"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY)
        self._log_title_label.pack(side="left")

        text_container = ctk.CTkFrame(right_panel, fg_color=TERMINAL_BG, corner_radius=RADIUS_MD)
        text_container.grid(row=2, column=0, sticky="nsew", padx=0, pady=(4, 0))
        text_container.grid_rowconfigure(0, weight=1)
        text_container.grid_columnconfigure(0, weight=1)

        self._log_text = TkText(
            text_container, wrap="word", font=(FONT_MONO, 10),
            bg=TERMINAL_BG, fg="#E0E0E0", insertbackground="white",
            selectbackground=ACCENT, relief="flat", padx=10, pady=10,
            borderwidth=0
        )
        self._log_text.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(text_container, orient="vertical",
                                  command=self._log_text.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self._log_text.configure(yscrollcommand=scrollbar.set)

        self._log_text.tag_configure("info",    foreground="#81C784")
        self._log_text.tag_configure("warn",    foreground="#FFD54F")
        self._log_text.tag_configure("error",   foreground="#EF5350")
        self._log_text.tag_configure("success", foreground="#4CAF50")
        self._log_text.tag_configure("device_tag", foreground="#CE93D8")
        self._log_text.tag_configure("mem", foreground="#64B5F6")
        self._log_text.tag_configure("mem_header", foreground="#4DD0E1")
        self._log_text.tag_configure("jitter", foreground="#FFB74D")

        self._refresh_devices()

    # ══════════════════════════════════════════════
    #  日志输出
    # ══════════════════════════════════════════════

    def _append_log(self, text, tag="info"):
        def _do():
            self._log_text.configure(state="normal")
            self._log_text.insert("end", text, tag)
            self._log_text.see("end")
        self.after(0, _do)

    def _clear_log(self):
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")

    # ══════════════════════════════════════════════
    #  设备列表
    # ══════════════════════════════════════════════

    def _refresh_devices(self):
        self._status_label.configure(text=t("mkpi.detecting"), text_color=YELLOW)
        for w in self._dev_scroll.winfo_children():
            w.destroy()
        self._device_vars.clear()

        def _do():
            devices = ADBManager.list_devices()
            ui_thread.post(self, lambda: self._update_device_list(devices))
        threading.Thread(target=_do, daemon=True).start()

    def _set_dev_scrollbar(self, visible):
        try:
            if visible:
                self._dev_scroll._scrollbar.grid()
            else:
                self._dev_scroll._scrollbar.grid_remove()
        except Exception:
            pass

    def _update_device_list(self, devices):
        for w in self._dev_scroll.winfo_children():
            w.destroy()
        self._device_vars.clear()
        self._set_dev_scrollbar(bool(devices))
        if not devices:
            ctk.CTkLabel(self._dev_scroll,
                         text=t("mkpi.no_device"),
                         font=ctk.CTkFont(size=12, family=FONT_UI), text_color=TEXT_LIGHT,
                         justify="center").pack(pady=30)
            self._status_label.configure(text=t("mkpi.no_device_s"), text_color=RED)
            return

        for dev in devices:
            serial, state, model = dev['serial'], dev['state'], dev['model']
            var = ctk.BooleanVar(value=False)
            self._device_vars[serial] = var
            is_online = (state == "device")
            card = ctk.CTkFrame(
                self._dev_scroll,
                fg_color=ACCENT_LIGHT if is_online else "#F5F5F5",
                corner_radius=RADIUS_MD, height=56
            )
            card.pack(fill="x", pady=3)
            card.pack_propagate(False)
            cb = ctk.CTkCheckBox(
                card, text="", variable=var,
                fg_color=ACCENT, hover_color=ACCENT,
                checkbox_height=18, checkbox_width=18, width=18,
                command=lambda: None,
            )
            cb.pack(side="left", padx=(8, 4), pady=18)
            info_frame = ctk.CTkFrame(card, fg_color="transparent")
            info_frame.pack(side="left", fill="both", expand=True, pady=6)
            name_text = dev.get('build_name') or model or serial
            ctk.CTkLabel(info_frame, text=name_text,
                         font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                         text_color=TEXT_PRIMARY, anchor="w"
                         ).pack(anchor="w")
            ctk.CTkLabel(
                info_frame,
                text=f"{serial} | {t('mkpi.connected') if is_online else state}",
                font=ctk.CTkFont(size=10, family=FONT_UI),
                text_color=GREEN if is_online else RED, anchor="w"
            ).pack(anchor="w")
            
            # 测试中：为已连接设备添加停止按钮
            if self._testing and is_online and serial not in self._stopped_devices:
                stop_btn = ctk.CTkButton(
                    card, text="\u25a0", width=28, height=28,
                    fg_color=RED, text_color="white",
                    hover_color="#B71C1C", font=ctk.CTkFont(size=14, family=FONT_UI),
                    corner_radius=RADIUS_SM,
                    command=lambda s=serial: self._stop_device(s))
                stop_btn.pack(side="right", padx=(0, 8), pady=14)

        count = sum(1 for dev in devices if dev['state'] == "device")
        self._status_label.configure(
            text=t("mkpi.n_dev").format(n=len(devices), m=count), text_color=GREEN)

    def _select_all_devices(self):
        vals = list(self._device_vars.values())
        all_on = all(v.get() for v in vals) if vals else False
        for v in vals:
            v.set(not all_on)

    def _stop_device(self, serial):
        """停止单台设备的测试"""
        self._stopped_devices.add(serial)
        self._append_log(f"[KPI] {t('mkpi.stop_dev').format(s=serial)}\n", "warn")
        # 如果该设备正在运行（有活跃的 logcat 进程），取消当前场景
        if serial in self._logcat_procs:
            self._test_cancelled = True
        self._refresh_devices()

    # ── 模式切换 ──

    def _make_coord_entry(self, parent, label_text, default):
        """创建坐标输入项: 标签 + X输入框"""
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(side="left", padx=(0, 10))
        ctk.CTkLabel(frame, text=label_text,
                     font=ctk.CTkFont(size=11, family=FONT_UI), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(0, 2))
        entry = ctk.CTkEntry(frame, width=55, height=26,
                             font=ctk.CTkFont(size=11, family=FONT_MONO),
                             border_width=1, border_color="#D0D5DD")
        entry.insert(0, default)
        entry.pack(side="left")
        return entry

    def _make_param_entry(self, parent, label_text, default, width=60):
        """创建参数输入项: 标签 + 输入框"""
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(side="left", padx=(0, 12))
        ctk.CTkLabel(frame, text=label_text,
                     font=ctk.CTkFont(size=11, family=FONT_UI), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(0, 2))
        entry = ctk.CTkEntry(frame, width=width, height=26,
                             font=ctk.CTkFont(size=11, family=FONT_MONO),
                             border_width=1, border_color="#D0D5DD")
        entry.insert(0, default)
        entry.pack(side="left")
        return entry

    def _on_mode_changed(self, mode):
        """切换 Camera KPI / Memory KPI / Video Jitter 模式"""
        if self._testing:
            return  # 测试中禁止切换
        self._mode = mode
        # 重置所有按钮样式
        self._btn_mode_kpi.configure(fg_color=ACCENT_LIGHT, text_color=ACCENT)
        self._btn_mode_mem.configure(fg_color=ACCENT_LIGHT, text_color=ACCENT)
        self._btn_mode_jitter.configure(fg_color=ACCENT_LIGHT, text_color=ACCENT)
        # 隐藏所有设置面板
        self._kpi_settings.grid_forget()
        self._mem_settings.grid_forget()
        self._jitter_settings.grid_forget()
        # 隐藏 Video Jitter 提示文字
        self._jitter_hint_label.pack_forget()
        if mode == "kpi":
            self._btn_mode_kpi.configure(fg_color=ACCENT, text_color="white")
            self._kpi_settings.grid(row=2, column=0, sticky="ew", padx=14, pady=(4, 6))
        elif mode == "memory":
            self._btn_mode_mem.configure(fg_color=ACCENT, text_color="white")
            self._mem_settings.grid(row=2, column=0, sticky="ew", padx=14, pady=(4, 6))
        else:  # jitter
            self._btn_mode_jitter.configure(fg_color=ACCENT, text_color="white")
            self._jitter_settings.grid(row=2, column=0, sticky="ew", padx=14, pady=(4, 6))
            # 显示 Video Jitter 提示文字
            self._jitter_hint_label.pack(side="left", padx=(16, 0))

    # ══════════════════════════════════════════════
    #  测试控制
    # ══════════════════════════════════════════════

    def _choose_output_dir(self):
        path = filedialog.askdirectory(parent=self, title=t("mkpi.dir_title"))
        if path:
            self._output_dir = path
            self._dir_label.configure(text=path)

    def _confirm_shot(self, current, total, scene):
        """弹窗提醒测试者调整环境后确认拍照，返回 True=确认 / False=跳过"""
        import tkinter as tk
        result = {"confirmed": False}
        dlg = tk.Toplevel(self)
        dlg.title(t("mkpi.confirm"))
        dlg.geometry("420x220")
        dlg.resizable(False, False)
        dlg.configure(bg="white")
        dlg.transient(self)
        dlg.grab_set()
        # 居中
        dlg.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() - 420) // 2
        y = self.winfo_y() + (self.winfo_height() - 220) // 2
        dlg.geometry(f"420x220+{x}+{y}")

        # 内容
        frame = tk.Frame(dlg, bg="white")
        frame.pack(fill="both", expand=True, padx=24, pady=16)

        tk.Label(frame, text=f"📸 {t('mkpi.confirm')}", font=("Times New Roman", 14, "bold"),
                 bg="white", fg="#333").pack(anchor="w")
        tk.Label(frame, text=t("mkpi.confirm_scene").format(scene=scene, n=current, total=total),
                 font=("Times New Roman", 11), bg="white", fg="#666").pack(anchor="w", pady=(8, 4))
        tk.Label(frame, text=t("mkpi.confirm_msg"),
                 font=("Times New Roman", 11), bg="white", fg="#333",
                 justify="left").pack(anchor="w", pady=(4, 12))

        btn_frame = tk.Frame(frame, bg="white")
        btn_frame.pack(fill="x")

        def on_confirm():
            result["confirmed"] = True
            dlg.destroy()
        def on_skip():
            dlg.destroy()

        tk.Button(btn_frame, text=t("mkpi.confirm_btn"), font=("Times New Roman", 11, "bold"),
                  bg="#4F6BFF", fg="white", activebackground="#3D55CC",
                  width=12, relief="flat", cursor="hand2",
                  command=on_confirm).pack(side="right", padx=(8, 0))
        tk.Button(btn_frame, text=t("mkpi.skip"), font=("Times New Roman", 11),
                  bg="#F0F0F0", fg="#666", activebackground="#E0E0E0",
                  width=8, relief="flat", cursor="hand2",
                  command=on_skip).pack(side="right")

        # 测试取消时自动关闭对话框
        def _poll_cancel():
            if self._test_cancelled or not self._testing:
                try:
                    dlg.destroy()
                except Exception:
                    pass
                return
            dlg.after(200, _poll_cancel)
        dlg.after(200, _poll_cancel)

        dlg.wait_window()
        return result["confirmed"]

    def _start_test(self):
        selected = [s for s, v in self._device_vars.items() if v.get()]
        if not selected:
            messagebox.showwarning(t("mkpi.warn"), t("mkpi.warn_dev"), parent=self)
            return

        self._testing = True
        self._test_cancelled = False
        self._stopped_devices.clear()
        self._btn_start.configure(state="disabled")
        self._btn_stop.configure(state="normal")
        self._status_label.configure(text=t("mkpi.testing"), text_color=GREEN)
        self._clear_log()
        # 根据模式设置指示条颜色：Camera KPI 绿色，Memory KPI 蓝色，Video Jitter 橙色
        if self._mode == "memory":
            self._log_indicator.configure(fg_color="#2196F3")
            self._log_title_label.configure(text=t("mkpi.log_mem"))
        elif self._mode == "jitter":
            self._log_indicator.configure(fg_color="#FF9800")
            self._log_title_label.configure(text=t("mkpi.log_jitter"))
        else:
            self._log_indicator.configure(fg_color="#4CAF50")
            self._log_title_label.configure(text=t("mkpi.log_kpi"))

        if self._mode == "memory":
            # ── Memory KPI 模式 ──
            script_path = os.path.join(_MEMORY_SCRIPT_DIR, "memory_kpi_reader.py")
            if not os.path.isfile(script_path):
                messagebox.showerror(t("mkpi.error"), t("mkpi.no_script").format(p=script_path), parent=self)
                self._testing = False
                self._btn_start.configure(state="normal")
                self._btn_stop.configure(state="disabled")
                return
            self._append_log(f"\n{'='*60}\n  {t('mkpi.log_mem_start')}\n{'='*60}\n", "mem_header")
            self._append_log(f"{t('mkpi.log_devices').format(n=selected[0])}\n", "mem")
            self._append_log(f"{t('mkpi.log_script').format(p=script_path)}\n", "mem")
            self._append_log(f"{t('mkpi.log_dir').format(d=self._output_dir)}\n\n", "mem")
            def task():
                self._run_all_memory_devices(selected, script_path)
            threading.Thread(target=task, daemon=True).start()
        elif self._mode == "jitter":
            # ── Video Jitter 模式 ──
            if not self._check_video_analyzer():
                messagebox.showerror(t("mkpi.error"),
                    t("mkpi.jitter_no_analyzer").format(p=jitter_bridge.script_path()),
                    parent=self)
                self._testing = False
                self._btn_start.configure(state="normal")
                self._btn_stop.configure(state="disabled")
                return
            try:
                fps = int(self._jitter_fps.get().strip())
                duration = int(self._jitter_duration.get().strip())
                threshold = float(self._jitter_threshold.get().strip())
                # 从下拉框提取分辨率 (如 "FHD (1920x1080)" → "1920x1080")
                res_text = self._jitter_resolution.get().strip()
                import re
                res_match = re.search(r'(\d+x\d+)', res_text)
                resolution = res_match.group(1) if res_match else res_text
            except (ValueError, AttributeError):
                messagebox.showwarning(t("mkpi.warn"), "Invalid parameter format", parent=self)
                self._testing = False
                self._btn_start.configure(state="normal")
                self._btn_stop.configure(state="disabled")
                return
            self._append_log(f"\n{'='*60}\n  {t('mkpi.log_jitter')}\n{'='*60}\n", "device_tag")
            self._append_log(f"{t('mkpi.log_devices').format(n=len(selected))}\n", "info")
            self._append_log(f"Resolution: {resolution} | FPS: {fps} | Duration: {duration}s\n", "info")
            self._append_log(f"Threshold: {threshold}%\n", "info")
            self._append_log(f"{t('mkpi.log_dir').format(d=self._output_dir)}\n\n", "info")
            jitter_params = {
                "resolution": resolution, "fps": fps,
                "duration": duration, "threshold": threshold,
            }
            def task():
                self._run_all_jitter_devices(selected, jitter_params)
            threading.Thread(target=task, daemon=True).start()
        else:
            # ── Camera KPI 模式 ──
            try:
                shot_count = int(self._shot_count_entry.get().strip())
                if shot_count <= 0:
                    shot_count = 10
            except (ValueError, AttributeError):
                shot_count = 10
            try:
                interval = float(self._interval_entry.get().strip())
                if interval <= 0:
                    interval = 5.0
            except (ValueError, AttributeError):
                interval = 5.0
            self._append_log(f"\n{'='*60}\n  {t('mkpi.log_start')}\n{'='*60}\n", "device_tag")
            self._append_log(f"{t('mkpi.log_devices').format(n=len(selected))}\n", "info")
            self._append_log(f"{t('mkpi.log_params').format(n=shot_count, i=interval)}\n", "info")
            self._append_log(f"{t('mkpi.log_dir').format(d=self._output_dir)}\n\n", "info")
            def task():
                self._run_all_devices(selected, shot_count, interval)
            threading.Thread(target=task, daemon=True).start()

    def _stop_test(self):
        if self._testing:
            self._test_cancelled = True
            self._testing = False
            self._stopped_devices.clear()
            self._btn_start.configure(state="normal")
            self._btn_stop.configure(state="disabled")
            self._status_label.configure(text=t("mkpi.stopped"), text_color=YELLOW)
            if self._mode == "memory":
                self._append_log(f"\n{t('mkpi.mem_ctrl')}\n", "mem")
                # 向 memory 子进程发送 SIGINT，让它保存结果后优雅退出
                if self._mem_proc and self._mem_proc.poll() is None:
                    try:
                        if sys.platform == "win32":
                            # Windows: 使用 CTRL_C_EVENT 发送 Ctrl+C 信号
                            import signal
                            self._mem_proc.send_signal(signal.CTRL_C_EVENT)
                        else:
                            import signal
                            self._mem_proc.send_signal(signal.SIGINT)
                    except Exception:
                        pass
            else:
                self._append_log("\n[KPI] \u6d4b\u8bd5\u5df2\u53d6\u6d88\n", "warn")
        elif self._mode == "jitter":
            self._append_log("\n[JITTER] \u6d4b\u8bd5\u5df2\u505c\u6b62\n", "warn")
            self._stop_jitter_proc()
    
    def _stop_jitter_proc(self):
        """\u7ec8\u6b62 screenrecord \u5b50\u8fdb\u7a0b"""
        if self._jitter_rec_proc and self._jitter_rec_proc.poll() is None:
            try:
                self._jitter_rec_proc.terminate()
                self._jitter_rec_proc.wait(timeout=5)
            except Exception:
                try:
                    self._jitter_rec_proc.kill()
                except Exception:
                    pass
            self._jitter_rec_proc = None

    def _kill_mem_proc(self):
        """强制终止 memory 子进程及所有子进程"""
        if not (self._mem_proc and self._mem_proc.poll() is None):
            return
        pid = self._mem_proc.pid
        if sys.platform == "win32":
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(pid)],
                    capture_output=True, timeout=5
                )
            except Exception:
                pass
            try:
                if self._mem_proc.poll() is None:
                    self._mem_proc.kill()
            except Exception:
                pass
        else:
            try:
                import os
                os.killpg(os.getpgid(pid), signal.SIGKILL)
            except Exception:
                try:
                    self._mem_proc.kill()
                except Exception:
                    pass

    # ══════════════════════════════════════════════
    #  测试执行
    # ══════════════════════════════════════════════

    def _run_all_devices(self, devices, shot_count, interval):
        total = len(devices)
        success = 0
        for idx, serial in enumerate(devices):
            # 全局停止："停止测试"按钮被点击
            if not self._testing:
                self._append_log(f"\n[KPI] {t('mkpi.global_stop')}\n", "warn")
                break
            # 跳过已被单独停止的设备
            if serial in self._stopped_devices:
                self._append_log(f"\n[KPI] {t('mkpi.dev_stopped').format(s=serial)}\n", "warn")
                continue
            # 重置取消标志，允许下一台设备继续测试
            self._test_cancelled = False
            self.after(0, lambda s=idx+1: self._status_label.configure(
                text=t("mkpi.testing_n").format(n=s, total=total), text_color=GREEN))
            try:
                self._run_single_device(serial, shot_count, interval)
                success += 1
            except Exception as e:
                self._append_log(f"\n[ERROR] {t('mkpi.dev_error').format(s=serial, e=e)}\n", "error")

        self.after(0, lambda: self._on_test_done(success, total))

    def _on_test_done(self, success, total):
        self._testing = False
        self._stopped_devices.clear()
        self._btn_start.configure(state="normal")
        self._btn_stop.configure(state="disabled")
        self._status_label.configure(text=t("mkpi.done"), text_color=GREEN)
        self._log_indicator.configure(fg_color="#4CAF50")
        self._log_title_label.configure(text=t("mkpi.test_log"))
        self._append_log(f"\n{'='*60}\n", "info")
        self._append_log(f"{t('mkpi.all_done').format(s=success, n=total)}\n", "success")
        self.after(100, self._refresh_devices)

    def _run_single_device(self, serial, shot_count, interval):
        """对单台设备执行 KPI 测试（单个场景）"""
        self._append_log(f"\n{'='*60}\n  {t('mkpi.model').format(m=serial)}\n{'='*60}\n", "device_tag")

        ok, model = ADBManager.run_command(serial, "getprop ro.product.model")
        model = model.strip() if ok and model else serial
        self._append_log(f"{t('mkpi.model').format(m=model)}\n", "info")

        ok, build = ADBManager.run_command(serial, "getprop ro.build.description")
        build_str = build.strip().replace(" ", "_").replace("/", "_").replace(":", "_") if ok and build else "unknown"

        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = os.path.join(self._output_dir, f"{build_str}_{serial}_{ts}")
        os.makedirs(out_dir, exist_ok=True)
        self._append_log(f"{t('mkpi.log_dir').format(d=out_dir)}\n\n", "info")

        scene = "Rear_HDR"
        self._append_log(f"\n{t('mkpi.scene').format(s=scene)}\n", "device_tag")

        try:
            result = self._run_scene(serial, scene, out_dir, shot_count, interval)
            if result:
                for kpi_name, vals in result.items():
                    if vals:
                        for j, v in enumerate(vals):
                            self._append_log(f"  {kpi_name} [{j+1}]: {v:.1f}ms\n", "info")
                        avg = sum(vals) / len(vals)
                        self._append_log(f"  {kpi_name} [avg]: {avg:.1f}ms\n", "info")
                    else:
                        self._append_log(f"  {kpi_name}: N/A\n", "warn")
        except Exception as e:
            self._append_log(f"  [ERROR] {t('mkpi.scene_fail').format(s=scene, e=e)}\n", "error")

        self._append_log(f"\n{t('mkpi.cleaning')}\n", "info")
        self._clear_background(serial)
        self._append_log(f"\n{t('mkpi.dev_done').format(s=serial)}\n", "success")
        self._append_log(f"{t('mkpi.result_dir').format(d=out_dir)}\n", "info")

    def _run_scene(self, serial, scene, out_dir, shot_count, interval):
        """执行单个场景测试"""
        if self._test_cancelled:
            return None
        log_file = os.path.join(out_dir, f"{scene}_logcat.txt")

        self._adb_cmd(serial, "shell rm -rf /sdcard/DCIM/Camera/*")
        time.sleep(0.5)

        self._append_log(f"{t('mkpi.clearing')}\n", "info")
        self._adb_cmd(serial, "shell logcat -c")

        logcat = self._start_logcat(serial, log_file)

        self._append_log(f"{t('mkpi.launching')}\n", "info")
        if "Front" in scene:
            self._kill_camera(serial)
            time.sleep(1)
        self._launch_camera(serial)
        time.sleep(5)

        if "Front" in scene:
            self._append_log(f"{t('mkpi.switch_front')}\n", "info")
            self._switch_camera(serial)
            time.sleep(2)

        if "Portrait" in scene:
            self._append_log(f"{t('mkpi.switch_portrait')}\n", "info")
            self._switch_to_portrait(serial)
            time.sleep(3)

        if "Flash" in scene:
            self._append_log(f"{t('mkpi.flash_on')}\n", "info")
            self._switch_flash_on(serial)
            time.sleep(1)

        self._append_log(f"{t('mkpi.shot_n').format(n=shot_count)}\n", "info")
        for i in range(shot_count):
            if self._test_cancelled:
                break
            # 仅第一次拍照前弹窗提醒测试者确认环境
            if i == 0:
                if self._test_cancelled:
                    break
                confirmed = self._confirm_shot(i + 1, shot_count, scene)
                if not confirmed:
                    self._append_log(f"  {t('mkpi.dev_skip')}\n", "warn")
                    break
            self._take_shot(serial)
            if i < shot_count - 1:
                time.sleep(interval)

        # 等待相机完成 KPI 日志输出
        self._append_log(f"{t('mkpi.wait_log')}\n", "info")
        time.sleep(5)

        self._stop_logcat(serial)
        self._kill_camera(serial)
        time.sleep(1)

        self._append_log(f"{t('mkpi.analyzing')}\n", "info")
        result = {}
        result["Shot-to-Shot_UI"] = self._analyze_log(log_file, "SHOT_TO_SHOT_UI_O")
        result["Total_Capture_Time"] = self._analyze_log(log_file, "TOTAL_CAPTURE_TIME_O")
        result["Shot-to-Shot_Log"] = self._analyze_log(log_file, "SHOT_TO_SHOT_O")

        self._save_scene_excel(result, scene, out_dir)

        return result

    # ══════════════════════════════════════════════
    #  Memory KPI 测试执行
    # ══════════════════════════════════════════════

    def _run_memory_test(self, serial, script_path):
        """运行 memory_kpi_reader.py，在独立 CMD 窗口中运行，用户在 CMD 中 Ctrl+C 停止。"""
        self._append_log(f"\n{'='*60}\n  设备: {serial}\n{'='*60}\n", "device_tag")

        # 同时启动 logcat
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        logcat_file = os.path.join(_MEMORY_SCRIPT_DIR, f"logcat_{serial}_{ts}.log")
        self._start_logcat(serial, logcat_file)
        self._append_log(t("mkpi.mem_logcat").format(f=logcat_file) + "\n", "mem")

        # 找到可用的 Python 解释器
        if getattr(sys, 'frozen', False):
            import shutil
            python_exe = shutil.which("python") or shutil.which("python3")
            if not python_exe:
                self._append_log(f"[ERROR] {t('mkpi.mem_no_python')}\n", "error")
                self._stop_logcat(serial)
                self.after(0, self._on_memory_test_done)
                return
        else:
            python_exe = sys.executable

        args = [python_exe, os.path.basename(script_path)]
        if self._mem_slow_var.get():
            args.append("-s")
        if self._mem_free_ram_var.get():
            args.append("-f")
        process_filter = self._mem_process_entry.get().strip()
        if process_filter:
            args.extend(["-c", process_filter])
        # 指定设备序列号，避免多设备时脚本等待用户输入
        args.extend(["-d", serial])

        cmd_display = " ".join(args)
        self._append_log(f">>> {cmd_display}\n\n", "mem")
        self._append_log(t("mkpi.mem_hint") + "\n", "mem")
        self._append_log(t("mkpi.mem_hint2") + "\n\n", "mem")

        try:
            import copy
            env = copy.copy(os.environ)
            env["PYTHONUNBUFFERED"] = "1"
            # 设置 PYTHONPATH 确保脚本能找到 androidperf 等本地模块
            script_dir = os.path.dirname(script_path)
            python_path = env.get('PYTHONPATH', '')
            if python_path:
                env['PYTHONPATH'] = script_dir + os.pathsep + python_path
            else:
                env['PYTHONPATH'] = script_dir
            # 注意：切勿把 sys._MEIPASS(_internal) 加入子进程 PYTHONPATH。
            # _internal 内是打包内嵌的 Python 3.14 标准库(python314.dll / _socket.pyd 等)，
            # 而打包版是用【系统 Python】(shutil.which) 运行本脚本；一旦 _internal 进入模块
            # 搜索路径，系统 Python 会误加载 3.14 编译的 _socket 等扩展 → ABI 冲突：
            #   ImportError: Module use of python314.dll conflicts with this version of Python.
            # 本脚本只依赖标准库 + 同目录 androidperf，上面的 script_dir 已足够。
            # 确保 adb 在 PATH 中
            adb_path = ADBManager.get_adb_path()
            if adb_path and os.path.isfile(adb_path):
                adb_dir = os.path.dirname(adb_path)
                path = env.get('PATH', '')
                env['PATH'] = adb_dir + os.pathsep + path

            # 用 cmd /k 运行，脚本结束后窗口保持打开等待用户确认
            # 传字符串而非 list，避免 list2cmdline 二次加引号
            script_name = os.path.basename(script_path)
            args_part = ""
            if self._mem_slow_var.get():
                args_part += " -s"
            if self._mem_free_ram_var.get():
                args_part += " -f"
            if process_filter:
                args_part += f" -c {process_filter}"
            args_part += f" -d {serial}"
            # 拼成完整命令字符串，直接传给 CreateProcessW
            full_cmd = f'cmd /k "{python_exe}" {script_name}{args_part}'
            self._mem_proc = subprocess.Popen(
                full_cmd,
                cwd=_MEMORY_SCRIPT_DIR,
                env=env,
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
        except Exception as e:
            self._append_log(f"[ERROR] {t('mkpi.mem_fail').format(e=e)}\n", "error")
            self._stop_logcat(serial)
            self.after(0, self._on_memory_test_done)
            return

        # 同步等待进程结束（用户在 CMD 中 Ctrl+C 后才会继续）
        def _wait_for_exit():
            try:
                self._mem_proc.wait()
            except Exception:
                pass
            rc = self._mem_proc.returncode
            self._mem_proc = None
            self._stop_logcat(serial)
            # 检查结果
            result_msg = ""
            if rc == 0 or rc == -2:  # 0=正常退出, -2=Ctrl+C (KeyboardInterrupt)
                csv_path = os.path.join(_MEMORY_SCRIPT_DIR, "shared_memory.csv")
                if os.path.isfile(csv_path):
                    result_msg = t('mkpi.mem_result').format(f=csv_path)
                    self.after(0, lambda: self._append_log(
                        f"\n{result_msg}\n", "success"))
                else:
                    result_msg = t('mkpi.mem_no_result')
                    self.after(0, lambda: self._append_log(
                        f"\n{result_msg}\n", "warn"))
            else:
                self.after(0, lambda: self._append_log(
                    f"\n{t('mkpi.mem_exit').format(r=rc)}\n", "warn"))
            # 设置事件通知主线程可以继续下一台设备
            self._mem_done_event.set()

        self._mem_done_event = threading.Event()
        threading.Thread(target=_wait_for_exit, daemon=True).start()
        # 同步等待：用户在 CMD 中 Ctrl+C 停止后才会继续
        while not self._mem_done_event.is_set():
            self._mem_done_event.wait(timeout=1)
            if not self._testing:
                # 用户点击了停止，强制终止子进程
                if self._mem_proc and self._mem_proc.poll() is None:
                    try:
                        self._mem_proc.terminate()
                    except Exception:
                        pass
                break

    def _run_all_memory_devices(self, devices, script_path):
        """逐台设备运行 Memory KPI 测试"""
        total = len(devices)
        success = 0
        for idx, serial in enumerate(devices):
            # 全局停止
            if not self._testing:
                self._append_log(f"\n[KPI] {t('mkpi.global_stop')}\n", "warn")
                break
            # 跳过已被单独停止的设备
            if serial in self._stopped_devices:
                self._append_log(f"\n[KPI] {t('mkpi.dev_stopped').format(s=serial)}\n", "warn")
                continue
            # 重置取消标志，允许下一台设备继续测试
            self._test_cancelled = False
            self.after(0, lambda s=idx+1: self._status_label.configure(
                text=t("mkpi.testing_n").format(n=s, total=total), text_color=GREEN))
            try:
                self._run_memory_test(serial, script_path)
                success += 1
            except Exception as e:
                self._append_log(f"\n[ERROR] {t('mkpi.dev_error').format(s=serial, e=e)}\n", "error")
        self.after(0, self._on_memory_test_done)

    def _on_memory_test_done(self):
        """Memory 测试结束回调"""
        self._testing = False
        self._stopped_devices.clear()
        self._btn_start.configure(state="normal")
        self._btn_stop.configure(state="disabled")
        self._status_label.configure(text=t("mkpi.done"), text_color=GREEN)
        self._log_indicator.configure(fg_color="#4CAF50")
        self._log_title_label.configure(text=t("mkpi.test_log"))
        self.after(100, self._refresh_devices)

    # ══════════════════════════════════════════════
    #  Video Jitter \u6d4b\u8bd5\u6267\u884c
    # ══════════════════════════════════════════════
    
    def _check_video_analyzer(self):
        """检查视频分析能力：内建 video_jitter_analyzer 脚本即可（MP4/MOV 零外部依赖）"""
        return jitter_bridge.is_available()

    def _run_all_jitter_devices(self, devices, params):
        """\u9010\u53f0\u8bbe\u5907\u8fd0\u884c Video Jitter \u6d4b\u8bd5"""
        total = len(devices)
        success = 0
        for idx, serial in enumerate(devices):
            if not self._testing:
                self._append_log(f"\n[JITTER] {t('mkpi.global_stop')}\n", "warn")
                break
            if serial in self._stopped_devices:
                self._append_log(f"\n[JITTER] {t('mkpi.dev_stopped').format(s=serial)}\n", "warn")
                continue
            self._test_cancelled = False
            self.after(0, lambda s=idx+1: self._status_label.configure(
                text=t("mkpi.testing_n").format(n=s, total=total), text_color=GREEN))
            try:
                self._run_single_jitter_device(serial, params)
                success += 1
            except Exception as e:
                self._append_log(f"\n[ERROR] {t('mkpi.dev_error').format(s=serial, e=e)}\n", "error")
        self.after(0, lambda: self._on_test_done(success, total))
    
    def _run_single_jitter_device(self, serial, params):
        """对单台设备执行 Video Jitter 测试"""
        fps = params["fps"]
        duration = params["duration"]
        threshold = params["threshold"]
        resolution = params["resolution"]
        
        self._append_log(f"\n{'='*60}\n  设备: {serial}\n{'='*60}\n", "device_tag")
        
        # 获取设备型号
        ok, model = ADBManager.run_command(serial, "getprop ro.product.model")
        model = model.strip() if ok and model else serial
        self._append_log(f"型号: {model}\n", "info")
        
        # 创建输出目录
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = os.path.join(self._output_dir, f"VideoJitter_{serial}_{ts}")
        os.makedirs(out_dir, exist_ok=True)
        self._append_log(f"保存目录: {out_dir}\n\n", "info")
        
        # Step 1: 强制停止相机
        self._append_log("[1/5] 强制停止相机...\n", "jitter")
        self._kill_camera(serial)
        time.sleep(1)
        
        # Step 2: 清除 DCIM 旧文件
        self._append_log("[2/5] 清除 DCIM 旧文件...\n", "jitter")
        self._adb_cmd(serial, "shell rm -rf /sdcard/DCIM/Camera/*")
        time.sleep(0.5)
        
        # Step 3: 打开相机
        self._append_log("[3/5] 打开相机...\n", "jitter")
        self._adb_cmd(serial, "shell am start -a android.media.action.STILL_IMAGE_CAMERA")
        time.sleep(3)
        
        # Step 4: 向左滑动切换到 Video 模式
        self._append_log("[4/5] 滑动切换 Video 模式...\n", "jitter")
        self._adb_cmd(serial, "shell input swipe 200 1200 800 1200 300")
        time.sleep(2)
        
        # 按音量上键开始录制
        self._append_log(f"  按音量上键开始录制...\n", "jitter")
        self._adb_cmd(serial, "shell input keyevent KEYCODE_VOLUME_UP")
        
        # 倒计时
        for elapsed in range(duration, 0, -1):
            if self._test_cancelled:
                break
            self._append_log(f"  录制倒计时: {elapsed}s\n", "jitter")
            time.sleep(1)
        
        if self._test_cancelled:
            self._append_log("\n[JITTER] 录制已取消\n", "warn")
            self._kill_camera(serial)
            return
        
        # 按音量上键停止录制
        self._append_log(f"\n  按音量上键停止录制...\n", "jitter")
        self._adb_cmd(serial, "shell input keyevent KEYCODE_VOLUME_UP")
        
        # 等待相机完成写入 (文件名从 .pending-xxx 变为最终文件名)
        self._append_log(f"  等待视频文件完成写入...\n", "jitter")
        finalized = False
        for wait in range(30):  # 最多等30秒
            time.sleep(2)
            ls_check = subprocess.run(
                f"adb -s {serial} shell ls /sdcard/DCIM/Camera/", shell=True,
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace")
            all_files = ls_check.stdout.strip().split('\n') if ls_check.stdout.strip() else []
            ready_files = [f.strip() for f in all_files 
                          if f.strip() and not f.strip().startswith('.pending') 
                          and (f.strip().endswith('.mp4') or f.strip().endswith('.mkv') or f.strip().endswith('.3gp'))]
            if ready_files:
                finalized = True
                self._append_log(f"  视频文件已完成写入 ({wait*2}s)\n", "info")
                break
            pending = [f.strip() for f in all_files if '.pending' in f]
            if pending:
                self._append_log(f"  等待中... 文件仍在写入 ({wait*2}s)", "info")
                self.after(0, lambda: self._log_text.edit("undo"))
        
        if not finalized:
            self._append_log(f"[ERROR] 视频文件写入超时\n", "error")
            self._kill_camera(serial)
            return
        
        # Step 5: 查找并拉取相机录制的视频
        self._append_log(f"[5/5] 查找相机录制的视频...\n", "jitter")
        ls_result = subprocess.run(
            f"adb -s {serial} shell ls -t /sdcard/DCIM/Camera/*.mp4", shell=True,
            capture_output=True, text=True, timeout=10,
            encoding="utf-8", errors="replace")
        if ls_result.returncode != 0 or not ls_result.stdout.strip():
            ls_result = subprocess.run(
                f"adb -s {serial} shell ls -t /sdcard/DCIM/Camera/*.mkv /sdcard/DCIM/Camera/*.3gp 2>/dev/null", shell=True,
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace")
        
        files = [f.strip() for f in ls_result.stdout.strip().split('\n') if f.strip()]
        if not files:
            self._append_log(f"[ERROR] 设备上未找到录制视频\n", "error")
            self._append_log(f"  ls 输出: {ls_result.stdout.strip()}\n", "error")
            self._kill_camera(serial)
            return
        
        video_remote = files[0]
        video_local = os.path.join(out_dir, os.path.basename(video_remote))
        self._append_log(f"  找到文件: {video_remote}\n", "info")
        
        pull_result = subprocess.run(
            f"adb -s {serial} pull {video_remote} {video_local}", shell=True,
            capture_output=True, text=True, timeout=120,
            encoding="utf-8", errors="replace")
        pull_msg = (pull_result.stdout + pull_result.stderr).strip()
        self._append_log(f"  adb pull: {pull_msg}\n", "info")
        if pull_result.returncode != 0 or not os.path.isfile(video_local):
            self._append_log(f"[ERROR] 视频拉取失败\n", "error")
            self._kill_camera(serial)
            return

        self._append_log(f"视频已保存: {video_local}\n", "info")

        # 视频分析：统一交给内建 video_jitter_analyzer（MME 标准）
        self._append_log(f"{t('mkpi.jitter_analyzing')}\n", "jitter")
        self._append_log(f"  {t('mkpi.jitter_engine')}\n", "info")

        report = self._analyze_video_report(
            video_local, fps, os.path.join(out_dir, "video_jitter_chart"))
        if report is None:
            self._kill_camera(serial)
            return

        self._log_video_report(report, fps, threshold)

        # \u6e05\u7406
        self._append_log(f"\u6e05\u7406\u540e\u53f0...\n", "info")
        self._kill_camera(serial)
        self._adb_cmd(serial, f"shell rm -f {video_remote}")
    
        self._append_log(f"\u8bbe\u5907 {serial} \u6d4b\u8bd5\u5b8c\u6210\n", "success")
    
    def _analyze_video_report(self, video_path, nominal_fps, out_base):
        """调用内建 video_jitter_analyzer 分析视频，返回脚本的 FrameDropReport

        掉帧判定、MME 评级与图表全部由脚本产生，页面不参与计算。
        """
        try:
            return jitter_bridge.analyze(video_path, fps=nominal_fps, out_base=out_base)
        except Exception as e:
            self._append_log(f"[ERROR] {t('mkpi.jitter_analyze_failed')}: {e}\n", "error")
            return None

    def _log_video_report(self, report, nominal_fps, threshold):
        """把 video_jitter_analyzer 的结果统一输出到日志（设备录制 / 自定义视频共用）"""
        rate_pct = report.rate * 100.0
        verdict = str(report.result).upper()
        vtag = ("success" if report.result == "pass"
                else "warn" if report.result == "warn" else "error")

        self._append_log(f"\n{'=' * 50}\n", "info")
        self._append_log(f"  {t('mkpi.jitter_summary')}\n", "info")
        self._append_log(f"{'=' * 50}\n", "info")
        self._append_log(t("mkpi.jitter_line1").format(
            dur=report.duration, fps=report.fps, nominal=nominal_fps) + "\n", "info")
        self._append_log(t("mkpi.jitter_line2").format(
            frames=report.frames, drops=report.drops,
            lost=report.total_lost_frames, rate=rate_pct) + "\n", "info")

        events = report.drop_events or []
        if events:
            self._append_log(t("mkpi.jitter_events").format(n=len(events)) + "\n", "warn")
            for i, ev in enumerate(events[:30], 1):
                self._append_log(t("mkpi.jitter_event_line").format(
                    i=i, frame=ev.frame_index, ts=ev.pts_time,
                    ms=ev.duration_ms, lost=ev.frames_lost) + "\n", "warn")
            if len(events) > 30:
                self._append_log(
                    t("mkpi.jitter_events_more").format(n=len(events) - 30) + "\n", "warn")
        else:
            self._append_log(t("mkpi.jitter_no_drop") + "\n", "success")

        self._append_log(t("mkpi.jitter_mme").format(r=verdict, rate=rate_pct) + "\n", vtag)
        passed = rate_pct <= threshold
        self._append_log(t("mkpi.jitter_threshold_line").format(
            rate=rate_pct, op="<=" if passed else ">", th=threshold,
            result=t("mkpi.jitter_pass") if passed else t("mkpi.jitter_fail")) + "\n",
            "success" if passed else "error")
        self._append_log(f"{'=' * 50}\n\n", vtag)

        graph = getattr(report, "graph", None)
        if graph and os.path.isfile(graph):
            self._append_log(t("mkpi.jitter_saved").format(f=graph) + "\n", "info")
        else:
            self._append_log(t("mkpi.jitter_no_graph") + "\n", "warn")

        return passed, rate_pct

    # ══════════════════════════════════════════════
    #  Custom Video Analysis
    # ══════════════════════════════════════════════
    
    def _browse_custom_video(self):
        """打开文件选择对话框选择视频文件"""
        from tkinter import filedialog
        filetypes = [
            ("Video Files", "*.mp4 *.avi *.mov *.mkv *.flv *.wmv *.webm"),
            ("All Files", "*.*")
        ]
        filepath = filedialog.askopenfilename(
            title=t("mkpi.jitter_custom_file"),
            filetypes=filetypes,
            parent=self
        )
        if filepath:
            self._custom_video_path.set(filepath)
    
    def _analyze_custom_video(self):
        """分析用户选择的自定义视频文件"""
        video_path = self._custom_video_path.get().strip()
        if not video_path or not os.path.isfile(video_path):
            messagebox.showwarning(t("mkpi.warn"), t("mkpi.jitter_custom_no_file"), parent=self)
            return
        
        # 获取目标帧率
        try:
            target_fps = int(self._custom_fps.get().strip())
        except (ValueError, AttributeError):
            target_fps = 30
        
        # 获取掉帧阈值
        try:
            threshold = float(self._jitter_threshold.get().strip())
        except (ValueError, AttributeError):
            threshold = 3.0
        
        self._btn_custom_analyze.configure(state="disabled")
        self._append_log(f"\n{'='*60}\n", "info")
        self._append_log(f"  {t('mkpi.jitter_custom_title')}\n", "info")
        self._append_log(f"{'='*60}\n", "info")
        self._append_log(f"  {t('mkpi.jitter_custom_file')} {video_path}\n", "info")
        self._append_log(f"  {t('mkpi.jitter_custom_fps')} {target_fps}\n", "info")
        self._append_log(f"  {t('mkpi.jitter_custom_analyzing')}\n\n", "info")
        
        def task():
            try:
                self._run_custom_video_analysis(video_path, target_fps, threshold)
            finally:
                self.after(0, lambda: self._btn_custom_analyze.configure(state="normal"))
        
        threading.Thread(target=task, daemon=True).start()
    
    def _run_custom_video_analysis(self, video_path, target_fps, threshold):
        """使用内建 video_jitter_analyzer 分析自定义视频（掉帧 / 卡顿）

        规则、掉帧判定与结果评级全部来自视频分析脚本：
          get_frame_drop_report(path, fps=...)
        脚本会按 MME 标准（±15ms 容差、1% WARN / 3% FAIL）评估并生成图表。
        """
        video_name = os.path.basename(video_path)

        # 创建输出目录
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = os.path.join(self._output_dir, f"CustomVideo_{ts}")
        os.makedirs(out_dir, exist_ok=True)
        self._append_log(f"  {t('mkpi.log_dir').format(d=out_dir)}\n\n", "info")
        self._append_log(f"  {t('mkpi.jitter_engine')}\n", "info")

        base = os.path.join(out_dir, f"{os.path.splitext(video_name)[0]}_{target_fps}fps")
        report = self._analyze_video_report(video_path, target_fps, base)
        if report is None:
            return

        self._log_video_report(report, target_fps, threshold)
        self._append_log(f"{t('mkpi.jitter_custom_done')}\n", "success")

    def _adb_cmd(self, serial, cmd):
        try:
            result = subprocess.run(
                f"adb -s {serial} {cmd}", shell=True,
                capture_output=True, text=True, timeout=30,
                encoding="utf-8", errors="replace"
            )
            return result.stdout.strip() if result.returncode == 0 else None
        except Exception:
            return None

    def _launch_camera(self, serial):
        self._adb_cmd(serial, "shell am start -a android.media.action.STILL_IMAGE_CAMERA")
        time.sleep(3)

    def _take_shot(self, serial):
        self._adb_cmd(serial, "shell input keyevent KEYCODE_VOLUME_UP")

    def _kill_camera(self, serial):
        self._adb_cmd(serial, "shell am force-stop com.motorola.camera5")

    def _clear_background(self, serial):
        self._kill_camera(serial)
        self._adb_cmd(serial, "shell input keyevent KEYCODE_APP_SWITCH")
        time.sleep(1)
        self._adb_cmd(serial, "shell input swipe 500 1200 500 200")
        time.sleep(1)
        self._adb_cmd(serial, "shell input keyevent KEYCODE_HOME")

    def _switch_camera(self, serial):
        res = self._adb_cmd(serial, "shell wm size")
        match = re.search(r'(\d+)x(\d+)', res or "")
        if match:
            w, h = int(match.group(1)), int(match.group(2))
        else:
            w, h = 1216, 2640
        x, y = int(w * 0.791), int(h * 0.909)
        self._adb_cmd(serial, f"shell input tap {x} {y}")

    def _switch_to_portrait(self, serial):
        res = self._adb_cmd(serial, "shell wm size")
        match = re.search(r'(\d+)x(\d+)', res or "")
        if match:
            w, h = int(match.group(1)), int(match.group(2))
        else:
            w, h = 1216, 2640
        mode_y = int(h * 0.773)
        photo_x = int(w * 0.674)
        portrait_x = int(w * 0.85)
        self._adb_cmd(serial, f"shell input tap {photo_x} {mode_y}")
        time.sleep(1.5)
        self._adb_cmd(serial, f"shell input tap {portrait_x} {mode_y}")
        time.sleep(2)

    def _switch_flash_on(self, serial):
        res = self._adb_cmd(serial, "shell wm size")
        match = re.search(r'(\d+)x(\d+)', res or "")
        if match:
            w, h = int(match.group(1)), int(match.group(2))
        else:
            w, h = 1216, 2640
        mx, my = int(w * 0.26), int(h * 0.095)
        ox, oy = int(w * 0.49), int(h * 0.095)
        self._adb_cmd(serial, f"shell input tap {mx} {my}")
        time.sleep(0.6)
        self._adb_cmd(serial, f"shell input tap {ox} {oy}")
        time.sleep(1)

    def _start_logcat(self, serial, log_file):
        log_dir = os.path.dirname(log_file)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        try:
            proc = subprocess.Popen(
                f"adb -s {serial} logcat -v time",
                shell=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace"
            )
            self._logcat_procs[serial] = proc
            def writer():
                try:
                    with open(log_file, "w", encoding="utf-8") as f:
                        for line in proc.stdout:
                            if not self._testing:
                                break
                            f.write(line)
                            f.flush()
                except Exception:
                    pass
            threading.Thread(target=writer, daemon=True).start()
            return proc
        except Exception:
            return None

    def _stop_logcat(self, serial):
        proc = self._logcat_procs.pop(serial, None)
        if proc:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _analyze_log(self, log_file, keyword):
        """从 logcat 日志中提取 keyword 对应的所有数值，返回列表（每次拍照一条）"""
        values = []
        try:
            if not os.path.exists(log_file):
                return values
            with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            matches = re.findall(rf'{keyword}[:\s=]*(\d+)', content)
            for m in matches:
                values.append(float(m))
        except Exception:
            pass
        return values

    def _save_scene_excel(self, result, scene, out_dir):
        try:
            import openpyxl
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = scene
            ws.append(["No", "Case", "Data"])
            idx = 1
            for kpi_name, vals in result.items():
                if vals:
                    for j, v in enumerate(vals):
                        ws.append([idx, f"{scene} / {kpi_name} [{j+1}]", round(v, 2)])
                        idx += 1
                    avg = sum(vals) / len(vals)
                    ws.append([idx, f"{scene} / {kpi_name} [avg]", round(avg, 2)])
                    idx += 1
            excel_file = os.path.join(out_dir, f"{scene}_results.xlsx")
            wb.save(excel_file)
            self._append_log(f"{t('mkpi.excel').format(f=excel_file)}\n", "info")
        except ImportError:
            self._append_log(f"  {t('mkpi.no_openpyxl')}\n", "warn")
        except Exception as e:
            self._append_log(f"  {t('mkpi.excel_fail').format(e=e)}\n", "error")

    # ══════════════════════════════════════════════
    #  关闭
    # ══════════════════════════════════════════════

    def cleanup(self):
        """\u9875\u9762\u5207\u6362/\u5173\u95ed\u65f6\u6e05\u7406\u8d44\u6e90"""
        self._testing = False
        self._test_cancelled = True
        self._stopped_devices.clear()
        for serial in list(self._logcat_procs.keys()):
            self._stop_logcat(serial)
        self._kill_mem_proc()
        self._stop_jitter_proc()
