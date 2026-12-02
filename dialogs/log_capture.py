"""
Log Capture Dialog — Multi-device logcat / APLog / Trace
All ADB operations run in background threads; UI never freezes.
"""
import customtkinter as ctk
from tkinter import ttk, messagebox, filedialog
from tkinter import Text as TkText
import threading
import queue
import os
import time
import datetime
import subprocess as sp
from config import (
    BG_COLOR, CARD_BG, TERMINAL_BG, ACCENT, ACCENT_END, ACCENT_LIGHT, ACCENT_HOVER,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, RED, YELLOW,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager
from lang import t


class LogCaptureDialog(BaseDialog):
    """Multi-device log capture dialog (Logcat + APLog + Trace tabs)."""

    def __init__(self, master):
        super().__init__(master, title=t("lc.title"), geometry="1100x760")

        self._device_vars = {}      # {serial: BooleanVar}
        self._processes = {}        # {serial: Popen}
        self._reader_threads = {}   # {serial: Thread}
        self._capturing = False
        self._aplog_running = False
        self._aplog_devices = set()    # {serial} devices in APLog capture
        self._trace_running = False
        self._trace_devices = set()    # {serial} devices in Trace capture
        self._device_buffers = {}   # {serial: [line, ...]}
        self._stop_event = None     # threading.Event for clean stop
        self._append_queue = queue.Queue()  # thread-safe append buffer
        self._line_counts = {}       # {widget_id: int} incremental line count
        self._device_serials = []    # last known device serials for smart refresh
        self._device_buttons = {}    # {serial: CTkButton} per-device play/stop buttons

        default_logcat_dir = os.path.join(os.path.expanduser("~"), "Pictures", "Logcat")
        self._logcat_save_dir = default_logcat_dir
        default_aplog_dir = os.path.join(os.path.expanduser("~"), "Pictures", "APLog")
        self._aplog_save_dir = default_aplog_dir
        default_trace_dir = os.path.join(os.path.expanduser("~"), "Pictures", "CSITrace")
        self._trace_save_dir = default_trace_dir

        # Retrospective Log instance variables
        self._retro_recording = False
        self._retro_processes = {}   # {serial: Popen}
        self._retro_threads = {}     # {serial: Thread}
        self._retro_start_time = None
        self._retro_mark_times = []
        self._retro_auto_start = True
        self._retro_retention_days = 7
        self._retro_max_size_mb = 200
        default_retro_dir = os.path.join(os.path.expanduser("~"), "Pictures", "RetrospectiveLog")
        self._retro_save_dir = default_retro_dir
        self._retro_auto_recorded = set()  # {serial} devices already auto-recording

        self._build_toolbar()
        self._build_body()
        self._build_bottom_status()
        self._refresh_devices()

    # ──────────────────────────────────────────────
    #  Toolbar
    # ──────────────────────────────────────────────

    def _build_toolbar(self):
        toolbar = ctk.CTkFrame(self._content, fg_color=CARD_BG,
                               corner_radius=RADIUS_LG, height=54)
        toolbar.pack(fill="x", padx=12, pady=(10, 6))

        btn_style = dict(width=100, height=32,
                         font=ctk.CTkFont(size=13, weight="bold", family="Microsoft YaHei"))

        ctk.CTkButton(toolbar, text=t("lc.refresh_dev"),
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER,
                      command=self._refresh_devices,
                      **btn_style).pack(side="left", padx=10, pady=10)

        ctk.CTkButton(toolbar, text=t("lc.clear_log"), width=90,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT,
                      font=ctk.CTkFont(size=13, family="Microsoft YaHei"),
                      command=self._clear_display).pack(side="left", padx=6, pady=10)

        ctk.CTkButton(toolbar, text=t("lc.export_log"), width=90,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=13, family="Microsoft YaHei"),
                      command=self._export_log).pack(side="left", padx=6, pady=10)

        ctk.CTkButton(toolbar, text=t("lc.select_all"), width=60,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT,
                      font=ctk.CTkFont(size=13, family="Microsoft YaHei"),
                      command=self._toggle_select_all).pack(side="left", padx=6, pady=10)

        self._status_label = ctk.CTkLabel(
            toolbar, text=t("lc.detecting"),
            font=ctk.CTkFont(size=13, family="Microsoft YaHei"),
            text_color=TEXT_SECONDARY)
        self._status_label.pack(side="right", padx=14, pady=10)

    # ──────────────────────────────────────────────
    #  Body  (left device list + right tabs)
    # ──────────────────────────────────────────────

    def _build_body(self):
        body = ctk.CTkFrame(self._content, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=12, pady=6)
        body.grid_columnconfigure(0, weight=0)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        self._build_device_panel(body)
        self._build_tabs(body)

    # ── device list ──

    def _build_device_panel(self, parent):
        dev_panel = ctk.CTkFrame(parent, fg_color=CARD_BG,
                                 corner_radius=RADIUS_LG, width=240)
        dev_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        dev_panel.grid_propagate(False)

        ctk.CTkLabel(dev_panel, text=t("lc.connected_dev"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(14, 8), anchor="w")

        self._dev_scroll = ctk.CTkScrollableFrame(dev_panel, fg_color="transparent")
        self._dev_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    # ── tab view ──

    def _build_tabs(self, parent):
        self._tabview = ctk.CTkTabview(
            parent, fg_color=CARD_BG, corner_radius=RADIUS_LG,
            segmented_button_fg_color="#E8ECF4",
            segmented_button_selected_color=ACCENT,
            segmented_button_selected_hover_color=ACCENT_HOVER,
            segmented_button_unselected_hover_color="#D8DCE8",
            text_color="white")
        self._tabview.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        self._tab_logcat = self._tabview.add("Logcat")
        self._tab_aplog = self._tabview.add("APLog")
        self._tab_trace = self._tabview.add("Trace")
        self._tab_retro = self._tabview.add(t("lc.retrospective"))
        self._tabview.configure(command=self._on_tab_changed)

        self._build_logcat_tab()
        self._build_aplog_tab()
        self._build_trace_tab()
        self._build_retro_tab()

    def _on_tab_changed(self):
        # Each tab manages its own start/stop button states independently.
        pass

    # ── Logcat tab ──

    def _build_logcat_tab(self):
        tab = self._tab_logcat
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(3, weight=1)

        # save dir
        dir_card = ctk.CTkFrame(tab, fg_color=CARD_BG, corner_radius=RADIUS_MD,
                                border_width=1, border_color="#E8ECF4")
        dir_card.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 6))

        hdr = ctk.CTkFrame(dir_card, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(hdr, text=t("lc.logcat_dir"),
                     font=ctk.CTkFont(size=14, weight="bold", family="Microsoft YaHei"),
                     text_color="#E67700").pack(side="left")
        ctk.CTkLabel(hdr, text=t("lc.logcat_dir_desc"),
                     font=ctk.CTkFont(size=11, family="Microsoft YaHei"),
                     text_color=TEXT_SECONDARY).pack(side="left", padx=(10, 0))

        dir_row = ctk.CTkFrame(dir_card, fg_color="#FAFAFA", corner_radius=RADIUS_SM)
        dir_row.pack(fill="x", padx=10, pady=(4, 12))
        self._logcat_dir_label = ctk.CTkLabel(
            dir_row, text=self._logcat_save_dir,
            font=ctk.CTkFont(size=12, family="Microsoft YaHei"),
            text_color=TEXT_SECONDARY, anchor="w")
        self._logcat_dir_label.pack(side="left", fill="x", expand=True, padx=10, pady=8)
        ctk.CTkButton(dir_row, text=t("lc.change"), width=70, height=28,
                      corner_radius=RADIUS_SM, fg_color=ACCENT, text_color="white",
                      hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=12, weight="bold", family="Microsoft YaHei"),
                      command=self._choose_logcat_dir).pack(side="right", padx=10, pady=8)

        # filter
        ff = ctk.CTkFrame(tab, fg_color=ACCENT_LIGHT, corner_radius=RADIUS_MD)
        ff.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 6))
        ctk.CTkLabel(ff, text=t("lc.filter"),
                     font=ctk.CTkFont(size=13, weight="bold", family="Microsoft YaHei"),
                     text_color=ACCENT).pack(padx=10, pady=(8, 2), anchor="w")
        fr = ctk.CTkFrame(ff, fg_color="transparent")
        fr.pack(fill="x", padx=10, pady=(2, 10))
        self._filter_level = ctk.CTkComboBox(
            fr, values=[t("lc.filter_all"), "Verbose", "Debug", "Info", "Warn", "Error", "Fatal"],
            width=120, height=30, font=ctk.CTkFont(size=12, family="Microsoft YaHei"),
            fg_color=CARD_BG, button_color=ACCENT, button_hover_color=ACCENT_END,
            dropdown_fg_color=CARD_BG, dropdown_hover_color=ACCENT_LIGHT,
            dropdown_text_color=TEXT_PRIMARY, text_color=TEXT_PRIMARY,
            border_width=1, border_color=ACCENT_LIGHT)
        self._filter_level.set(t("lc.filter_all"))
        self._filter_level.pack(side="left", padx=(0, 10))
        self._filter_tag_entry = ctk.CTkEntry(
            fr, width=180, height=30,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            placeholder_text=t("lc.filter_tag"),
            border_width=1, border_color="#D0D5DD")
        self._filter_tag_entry.pack(side="left")

        # ── Logcat start/stop buttons ──
        btn_frame = ctk.CTkFrame(ff, fg_color="transparent")
        btn_frame.pack(side="right", padx=(10, 0))
        self._btn_logcat_start = ctk.CTkButton(
            btn_frame, text=t("lc.start"), width=90, height=28,
            fg_color=GREEN, text_color="white", hover_color="#16A34A",
            font=ctk.CTkFont(size=12, weight="bold", family="Microsoft YaHei"),
            command=self._on_logcat_start)
        self._btn_logcat_start.pack(side="left", padx=(0, 4))
        self._btn_logcat_stop = ctk.CTkButton(
            btn_frame, text=t("lc.stop"), width=90, height=28,
            fg_color=RED, text_color="white", hover_color="#DC2626",
            font=ctk.CTkFont(size=12, weight="bold", family="Microsoft YaHei"),
            command=self._on_logcat_stop, state="disabled")
        self._btn_logcat_stop.pack(side="left")

        # line count
        cf = ctk.CTkFrame(tab, fg_color="transparent")
        cf.grid(row=2, column=0, sticky="ew", padx=12, pady=(4, 2))
        self._line_count_label = ctk.CTkLabel(
            cf, text=t("lc.lines"),
            font=ctk.CTkFont(size=12, family="Microsoft YaHei"),
            text_color=TEXT_SECONDARY)
        self._line_count_label.pack(side="right")

        # log output
        self._log_text_logcat = self._build_log_area(tab, row=3)

    # ── APLog tab ──

    def _build_aplog_tab(self):
        tab = self._tab_aplog
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(2, weight=1)

        dir_card = ctk.CTkFrame(tab, fg_color=CARD_BG, corner_radius=RADIUS_MD,
                                border_width=1, border_color="#E8ECF4")
        dir_card.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 6))

        hdr = ctk.CTkFrame(dir_card, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(hdr, text=t("lc.aplog_dir"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color="#E67700").pack(side="left")
        ctk.CTkLabel(hdr, text=t("lc.aplog_desc"),
                     font=ctk.CTkFont(size=10, family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(side="left", padx=(10, 0))

        dir_row = ctk.CTkFrame(dir_card, fg_color="#FAFAFA", corner_radius=RADIUS_SM)
        dir_row.pack(fill="x", padx=10, pady=(4, 12))
        self._aplog_dir_label = ctk.CTkLabel(
            dir_row, text=self._aplog_save_dir,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            text_color=TEXT_SECONDARY, anchor="w")
        self._aplog_dir_label.pack(side="left", fill="x", expand=True, padx=10, pady=8)
        ctk.CTkButton(dir_row, text=t("lc.change"), width=70, height=28,
                      corner_radius=RADIUS_SM, fg_color=ACCENT, text_color="white",
                      hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._choose_aplog_dir).pack(side="right", padx=10, pady=8)

        info = ctk.CTkFrame(tab, fg_color=ACCENT_LIGHT, corner_radius=RADIUS_MD)
        info.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 6))
        info_row = ctk.CTkFrame(info, fg_color="transparent")
        info_row.pack(fill="x", padx=14, pady=10)
        ctk.CTkLabel(info_row, text=t("lc.aplog_info"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY, wraplength=500,
                     justify="left").pack(side="left")
        self._btn_aplog_stop = ctk.CTkButton(
            info_row, text=t("lc.stop"), width=80, height=28,
            fg_color=RED, text_color="white", hover_color="#DC2626",
            font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
            command=self._on_aplog_stop, state="disabled")
        self._btn_aplog_stop.pack(side="right", padx=(4, 0))
        self._btn_aplog_start = ctk.CTkButton(
            info_row, text=t("lc.start"), width=80, height=28,
            fg_color=GREEN, text_color="white", hover_color="#16A34A",
            font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
            command=self._on_aplog_start)
        self._btn_aplog_start.pack(side="right", padx=(8, 0))

        self._log_text_aplog = self._build_log_area(tab, row=2)

    # ── Trace tab ──

    def _build_trace_tab(self):
        tab = self._tab_trace
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(2, weight=1)

        # settings
        sc = ctk.CTkFrame(tab, fg_color=CARD_BG, corner_radius=RADIUS_MD,
                          border_width=1, border_color="#E8ECF4")
        sc.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 6))
        ctk.CTkLabel(sc, text=t("lc.trace_settings"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color="#E67700").pack(padx=14, pady=(12, 4), anchor="w")
        sr = ctk.CTkFrame(sc, fg_color="transparent")
        sr.pack(fill="x", padx=14, pady=(4, 12))

        ctk.CTkLabel(sr, text=t("lc.duration"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(side="left", padx=(0, 4))
        self._trace_duration = ctk.CTkEntry(
            sr, width=50, height=28,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            border_width=1, border_color="#D0D5DD")
        self._trace_duration.insert(0, "32")
        self._trace_duration.pack(side="left", padx=(0, 2))
        ctk.CTkLabel(sr, text=t("lc.seconds"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(side="left", padx=(0, 16))

        ctk.CTkLabel(sr, text=t("lc.buffer"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(side="left", padx=(0, 4))
        self._trace_buffer = ctk.CTkEntry(
            sr, width=70, height=28,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            border_width=1, border_color="#D0D5DD")
        self._trace_buffer.insert(0, "20480")
        self._trace_buffer.pack(side="left", padx=(0, 2))
        ctk.CTkLabel(sr, text="KB",
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(side="left")

        # save dir
        dir_card = ctk.CTkFrame(tab, fg_color=CARD_BG, corner_radius=RADIUS_MD,
                                border_width=1, border_color="#E8ECF4")
        dir_card.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 6))
        hdr = ctk.CTkFrame(dir_card, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(hdr, text=t("lc.save_dir"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color="#E67700").pack(side="left")
        dir_row = ctk.CTkFrame(dir_card, fg_color="#FAFAFA", corner_radius=RADIUS_SM)
        dir_row.pack(fill="x", padx=10, pady=(4, 12))
        self._trace_dir_label = ctk.CTkLabel(
            dir_row, text=self._trace_save_dir,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            text_color=TEXT_SECONDARY, anchor="w")
        self._trace_dir_label.pack(side="left", fill="x", expand=True, padx=10, pady=8)
        ctk.CTkButton(dir_row, text=t("lc.change"), width=70, height=28,
                      corner_radius=RADIUS_SM, fg_color=ACCENT, text_color="white",
                      hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._choose_trace_dir).pack(side="right", padx=10, pady=8)

        info = ctk.CTkFrame(tab, fg_color=ACCENT_LIGHT, corner_radius=RADIUS_MD)
        info.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 6))
        info_row = ctk.CTkFrame(info, fg_color="transparent")
        info_row.pack(fill="x", padx=14, pady=10)
        ctk.CTkLabel(info_row, text=t("lc.trace_info"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY, wraplength=500,
                     justify="left").pack(side="left")
        self._btn_trace_stop = ctk.CTkButton(
            info_row, text=t("lc.stop"), width=80, height=28,
            fg_color=RED, text_color="white", hover_color="#DC2626",
            font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
            command=self._on_trace_stop, state="disabled")
        self._btn_trace_stop.pack(side="right", padx=(4, 0))
        self._btn_trace_start = ctk.CTkButton(
            info_row, text=t("lc.start"), width=80, height=28,
            fg_color=GREEN, text_color="white", hover_color="#16A34A",
            font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
            command=self._on_trace_start)
        self._btn_trace_start.pack(side="right", padx=(8, 0))

        self._log_text_trace = self._build_log_area(tab, row=3)

    # ── shared log output area ──

    def _build_log_area(self, parent, row):
        container = ctk.CTkFrame(parent, fg_color=TERMINAL_BG, corner_radius=RADIUS_MD)
        container.grid(row=row, column=0, sticky="nsew", padx=10, pady=(0, 10))
        container.grid_rowconfigure(0, weight=1)
        container.grid_columnconfigure(0, weight=1)

        log_text = TkText(
            container, wrap="word", font=(FONT_MONO, 10),
            bg=TERMINAL_BG, fg="#E0E0E0", insertbackground="white",
            selectbackground=ACCENT, relief="flat", padx=10, pady=10,
            borderwidth=0, state="disabled")
        log_text.grid(row=0, column=0, sticky="nsew")
        for lvl, clr in [("verbose", "#9E9E9E"), ("debug", "#64B5F6"),
                          ("info", "#81C784"), ("warn", "#FFD54F"),
                          ("error", "#EF5350"), ("fatal", "#FF1744"),
                          ("device_tag", "#CE93D8"), ("success", "#4CAF50")]:
            log_text.tag_configure(lvl, foreground=clr)

        sb = ttk.Scrollbar(container, orient="vertical", command=log_text.yview)
        sb.grid(row=0, column=1, sticky="ns")
        log_text.configure(yscrollcommand=sb.set)
        return log_text

    # ── Retrospective Log tab ──

    def _build_retro_tab(self):
        tab = self._tab_retro
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(5, weight=1)
        tab.grid_rowconfigure(6, weight=0)

        # 说明区域
        info_card = ctk.CTkFrame(tab, fg_color=ACCENT_LIGHT, corner_radius=RADIUS_MD)
        info_card.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 6))
        info_row = ctk.CTkFrame(info_card, fg_color="transparent")
        info_row.pack(fill="x", padx=14, pady=10)
        ctk.CTkLabel(info_row, text=t("lc.retrospective_desc"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY, wraplength=500,
                     justify="left").pack(side="left")

        # 保存目录
        dir_card = ctk.CTkFrame(tab, fg_color=CARD_BG, corner_radius=RADIUS_MD,
                                border_width=1, border_color="#E8ECF4")
        dir_card.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 6))
        hdr = ctk.CTkFrame(dir_card, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(hdr, text=t("lc.retrospective_save_dir"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color="#E67700").pack(side="left")
        dir_row = ctk.CTkFrame(dir_card, fg_color="#FAFAFA", corner_radius=RADIUS_SM)
        dir_row.pack(fill="x", padx=10, pady=(4, 12))
        self._retro_dir_label = ctk.CTkLabel(
            dir_row, text=self._retro_save_dir,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            text_color=TEXT_SECONDARY, anchor="w")
        self._retro_dir_label.pack(side="left", fill="x", expand=True, padx=10, pady=8)
        ctk.CTkButton(dir_row, text=t("lc.change"), width=70, height=28,
                      corner_radius=RADIUS_SM, fg_color=ACCENT, text_color="white",
                      hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._choose_retro_dir).pack(side="right", padx=10, pady=8)

        # 设置选项
        settings_frame = ctk.CTkFrame(tab, fg_color="transparent")
        settings_frame.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 6))
        settings_frame.grid_columnconfigure(0, weight=1)
        settings_frame.grid_columnconfigure(1, weight=1)
        settings_frame.grid_columnconfigure(2, weight=1)
        settings_frame.grid_columnconfigure(3, weight=1)

        # 自动开始选项
        self._retro_auto_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(settings_frame, text=t("lc.retrospective_auto_start"),
                        variable=self._retro_auto_var,
                        font=ctk.CTkFont(size=11, family=FONT_UI),
                        text_color=TEXT_PRIMARY,
                        fg_color=ACCENT, hover_color=ACCENT).grid(row=0, column=0, padx=10, pady=5, sticky="w")

        # 保留天数
        ctk.CTkLabel(settings_frame, text=t("lc.retrospective_retention"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY).grid(row=0, column=1, padx=10, pady=5, sticky="e")
        self._retro_retention_entry = ctk.CTkEntry(
            settings_frame, width=60, height=28,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            border_width=1, border_color="#D0D5DD")
        self._retro_retention_entry.insert(0, "7")
        self._retro_retention_entry.grid(row=0, column=2, padx=10, pady=5, sticky="w")

        # 单文件最大大小
        ctk.CTkLabel(settings_frame, text=t("lc.retrospective_max_size"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY).grid(row=0, column=3, padx=10, pady=5, sticky="e")
        self._retro_maxsize_entry = ctk.CTkEntry(
            settings_frame, width=60, height=28,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            border_width=1, border_color="#D0D5DD")
        self._retro_maxsize_entry.insert(0, "200")
        self._retro_maxsize_entry.grid(row=0, column=4, padx=10, pady=5, sticky="w")

        # 控制按钮和状态
        btn_frame = ctk.CTkFrame(tab, fg_color="transparent")
        btn_frame.grid(row=3, column=0, sticky="ew", padx=10, pady=(0, 6))

        self._btn_retro_start = ctk.CTkButton(
            btn_frame, text=t("lc.retrospective_start"), width=120, height=32,
            fg_color=GREEN, text_color="white", hover_color="#16A34A",
            font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
            command=self._on_retro_start)
        self._btn_retro_start.pack(side="left", padx=(0, 8))

        self._btn_retro_stop = ctk.CTkButton(
            btn_frame, text=t("lc.retrospective_stop"), width=120, height=32,
            fg_color=RED, text_color="white", hover_color="#DC2626",
            font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
            command=self._on_retro_stop, state="disabled")
        self._btn_retro_stop.pack(side="left", padx=(0, 8))

        self._btn_retro_cleanup = ctk.CTkButton(
            btn_frame, text=t("lc.retrospective_cleanup"), width=100, height=32,
            fg_color="transparent", text_color=TEXT_SECONDARY,
            hover_color=ACCENT_LIGHT,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            command=self._on_retro_cleanup)
        self._btn_retro_cleanup.pack(side="left", padx=(0, 8))

        # 状态信息
        self._retro_status_label = ctk.CTkLabel(
            btn_frame, text=t("lc.retrospective_stopped"),
            font=ctk.CTkFont(size=11, family=FONT_UI),
            text_color=TEXT_SECONDARY)
        self._retro_status_label.pack(side="right", padx=10)

        # 日志预览区域
        ctk.CTkLabel(tab, text=t("lc.retrospective_log_preview"),
                     font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).grid(row=4, column=0, sticky="w", padx=14, pady=(10, 4))
        self._log_text_retro = self._build_log_area(tab, row=5)

        # Time range selection for log extraction
        time_card = ctk.CTkFrame(tab, fg_color=CARD_BG, corner_radius=RADIUS_MD,
                                border_width=1, border_color="#E8ECF4")
        time_card.grid(row=6, column=0, sticky="ew", padx=10, pady=(10, 6))
        time_hdr = ctk.CTkFrame(time_card, fg_color="transparent")
        time_hdr.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(time_hdr, text=t("lc.retrospective_time_range"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color="#E67700").pack(side="left")

        # Time input row
        time_row = ctk.CTkFrame(time_card, fg_color="transparent")
        time_row.pack(fill="x", padx=14, pady=(4, 12))

        # Start time
        ctk.CTkLabel(time_row, text=t("lc.retrospective_start_time"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(side="left", padx=(0, 4))
        self._retro_start_time_entry = ctk.CTkEntry(
            time_row, width=140, height=28,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            border_width=1, border_color="#D0D5DD")
        self._retro_start_time_entry.insert(0, datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        self._retro_start_time_entry.pack(side="left", padx=(0, 8))

        # End time
        ctk.CTkLabel(time_row, text=t("lc.retrospective_end_time"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(side="left", padx=(0, 4))
        self._retro_end_time_entry = ctk.CTkEntry(
            time_row, width=140, height=28,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            border_width=1, border_color="#D0D5DD")
        self._retro_end_time_entry.insert(0, datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        self._retro_end_time_entry.pack(side="left", padx=(0, 8))

        # Quick time buttons
        ctk.CTkButton(time_row, text=t("lc.retrospective_quick_5"), width=70, height=28,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=lambda: self._set_quick_time(5)).pack(side="left", padx=(0, 4))
        ctk.CTkButton(time_row, text=t("lc.retrospective_quick_10"), width=70, height=28,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=lambda: self._set_quick_time(10)).pack(side="left", padx=(0, 4))
        ctk.CTkButton(time_row, text=t("lc.retrospective_quick_30"), width=70, height=28,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=lambda: self._set_quick_time(30)).pack(side="left", padx=(0, 4))

        # Fetch button
        ctk.CTkButton(time_row, text=t("lc.retrospective_fetch"), width=100, height=28,
                      corner_radius=RADIUS_SM, fg_color=ACCENT, text_color="white",
                      hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
                      command=self._on_retro_fetch).pack(side="left", padx=(8, 0))

    def _choose_retro_dir(self):
        """选择追溯日志保存目录"""
        d = filedialog.askdirectory(parent=self, initialdir=self._retro_save_dir)
        if d:
            self._retro_save_dir = d
            self._retro_dir_label.configure(text=d)

    def _on_retro_start(self):
        """开始追溯日志录制"""
        selected = self._get_selected()
        if not selected:
            messagebox.showwarning("提示", t("lc.warn_select"), parent=self)
            return

        # 更新设置
        try:
            self._retro_retention_days = int(self._retro_retention_entry.get())
        except ValueError:
            self._retro_retention_days = 7
        try:
            self._retro_max_size_mb = int(self._retro_maxsize_entry.get())
        except ValueError:
            self._retro_max_size_mb = 50

        self._retro_recording = True
        self._retro_start_time = time.time()

        # 更新 UI
        self._btn_retro_start.configure(state="disabled")
        self._btn_retro_stop.configure(state="normal")
        self._retro_status_label.configure(text=t("lc.retrospective_recording"), text_color=GREEN)

        # 创建保存目录
        today = datetime.datetime.now().strftime("%Y-%m-%d")
        retro_dir = os.path.join(self._retro_save_dir, today)
        os.makedirs(retro_dir, exist_ok=True)

        # 为每个设备启动 logcat 录制
        for serial in selected:
            log_file = os.path.join(retro_dir, f"{serial}_logcat.log")
            self._start_retro_device(serial, log_file)

        self._log_retro(f"[OK] 开始录制 {len(selected)} 台设备的追溯日志")
        self._log_retro(f"[INFO] 保存目录: {retro_dir}")

        # 启动状态更新线程
        threading.Thread(target=self._retro_status_updater, daemon=True).start()

    def _start_retro_device(self, serial, log_file):
        """为单个设备启动追溯日志录制"""
        try:
            proc = sp.Popen(
                ["adb", "-s", serial, "logcat", "-v", "threadtime"],
                stdout=open(log_file, "w", encoding="utf-8", errors="replace"),
                stderr=sp.DEVNULL)
            self._retro_processes[serial] = proc
            self._log_retro(f"[OK] {serial} 开始录制 -> {os.path.basename(log_file)}")
        except Exception as e:
            self._log_retro(f"[ERROR] {serial} 启动失败: {e}")

    def pause_retro_for_device(self, serial):
        """暂停指定设备的追溯日志录制"""
        if serial in self._retro_processes:
            proc = self._retro_processes[serial]
            if proc.poll() is None:  # Process is still running
                proc.terminate()
                del self._retro_processes[serial]
                self.after(0, lambda: self._log_retro(
                    f"[INFO] {serial} 暂停追溯日志录制 (测试开始)"))
                return True
        return False

    def resume_retro_for_device(self, serial):
        """恢复指定设备的追溯日志录制"""
        if self._retro_recording and serial not in self._retro_processes:
            today = datetime.datetime.now().strftime("%Y-%m-%d")
            retro_dir = os.path.join(self._retro_save_dir, today)
            os.makedirs(retro_dir, exist_ok=True)
            log_file = os.path.join(retro_dir, f"{serial}_logcat.log")
            self._start_retro_device(serial, log_file)
            self.after(0, lambda: self._log_retro(
                f"[INFO] {serial} 恢复追溯日志录制 (测试结束)"))
            return True
        return False

    def _retro_status_updater(self):
        """定期更新录制状态"""
        warned_1gb = False  # Track if we've already warned about 1GB
        while self._retro_recording:
            time.sleep(1)
            if self._retro_start_time:
                elapsed = time.time() - self._retro_start_time
                mins, secs = divmod(int(elapsed), 60)
                hours, mins = divmod(mins, 60)
                duration = f"{hours:02d}:{mins:02d}:{secs:02d}"
                
                # Calculate total log size for all devices
                total_size = 0
                today = datetime.datetime.now().strftime("%Y-%m-%d")
                retro_dir = os.path.join(self._retro_save_dir, today)
                if os.path.exists(retro_dir):
                    for f in os.listdir(retro_dir):
                        if f.endswith("_logcat.log"):
                            total_size += os.path.getsize(os.path.join(retro_dir, f))
                
                size_str = self._format_size(total_size)
                
                status_text = f"{t('lc.retrospective_recording')} | {t('lc.retrospective_duration', duration=duration)} | {t('lc.retrospective_size', size=size_str)}"
                self.after(0, lambda: self._retro_status_label.configure(text=status_text))

                # Check if total size exceeds 1GB (1073741824 bytes)
                if total_size > 1073741824 and not warned_1gb:
                    warned_1gb = True
                    self.after(0, lambda: self._show_1gb_warning(retro_dir))
                elif total_size < 1073741824:
                    warned_1gb = False  # Reset warning if size drops below 1GB

    def _show_1gb_warning(self, retro_dir):
        """Show warning when log size exceeds 1GB"""
        from tkinter import messagebox
        import subprocess as sp
        result = messagebox.askyesno(
            t("lc.retrospective_1gb_title"),
            t("lc.retrospective_1gb_warning", dir=retro_dir),
            parent=self)
        if result:
            # Open the folder in Explorer
            try:
                sp.Popen(["explorer", retro_dir])
            except Exception as e:
                self._log_retro(f"[ERROR] 无法打开文件夹: {e}")

    def _format_size(self, size_bytes):
        """格式化文件大小"""
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size_bytes < 1024.0:
                return f"{size_bytes:.1f} {unit}"
            size_bytes /= 1024.0
        return f"{size_bytes:.1f} TB"

    def _set_quick_time(self, minutes):
        """Set quick time - minutes ago for start time, now for end time"""
        now = datetime.datetime.now()
        start_time = now - datetime.timedelta(minutes=minutes)
        self._retro_start_time_entry.delete(0, "end")
        self._retro_start_time_entry.insert(0, start_time.strftime("%Y-%m-%d %H:%M:%S"))
        self._retro_end_time_entry.delete(0, "end")
        self._retro_end_time_entry.insert(0, now.strftime("%Y-%m-%d %H:%M:%S"))

    def _on_retro_fetch(self):
        """Fetch logcat for the selected time range"""
        # Parse time range
        try:
            start_str = self._retro_start_time_entry.get().strip()
            end_str = self._retro_end_time_entry.get().strip()
            start_time = datetime.datetime.strptime(start_str, "%Y-%m-%d %H:%M:%S")
            end_time = datetime.datetime.strptime(end_str, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            messagebox.showerror(t("lc.retrospective_fetch_error"),
                               t("lc.retrospective_invalid_time"), parent=self)
            return

        if start_time >= end_time:
            messagebox.showerror(t("lc.retrospective_fetch_error"),
                               t("lc.retrospective_time_range_invalid"), parent=self)
            return

        # Find log files
        today = datetime.datetime.now().strftime("%Y-%m-%d")
        retro_dir = os.path.join(self._retro_save_dir, today)
        if not os.path.exists(retro_dir):
            messagebox.showwarning(t("lc.retrospective_fetch_error"),
                                 t("lc.retrospective_no_logs"), parent=self)
            return

        # Collect all log files
        log_files = []
        for f in os.listdir(retro_dir):
            if f.endswith("_logcat.log"):
                log_files.append(os.path.join(retro_dir, f))

        if not log_files:
            messagebox.showwarning(t("lc.retrospective_fetch_error"),
                                 t("lc.retrospective_no_logs"), parent=self)
            return

        # Fetch in background thread
        self._log_retro(f"[INFO] 正在提取 {start_str} 到 {end_str} 的日志...")
        threading.Thread(target=self._do_retro_fetch, args=(log_files, start_time, end_time), daemon=True).start()

    def _do_retro_fetch(self, log_files, start_time, end_time):
        """Background thread to fetch logcat for time range"""
        import re
        total_lines = 0
        filtered_content = []

        # Logcat timestamp format: MM-DD HH:MM:SS.mmm
        timestamp_pattern = re.compile(r'^(\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})')

        for log_file in log_files:
            try:
                with open(log_file, 'r', encoding='utf-8', errors='replace') as f:
                    for line in f:
                        total_lines += 1
                        match = timestamp_pattern.match(line)
                        if match:
                            # Parse timestamp (add current year)
                            ts_str = match.group(1)
                            try:
                                ts = datetime.datetime.strptime(f"{start_time.year}-{ts_str}", "%Y-%m-%d %H:%M:%S")
                                if start_time <= ts <= end_time:
                                    filtered_content.append(line)
                            except ValueError:
                                pass
            except Exception as e:
                self.after(0, lambda: self._log_retro(f"[ERROR] 读取文件失败 {os.path.basename(log_file)}: {e}"))

        # Save filtered content
        if filtered_content:
            # Create output file
            ts_str = start_time.strftime("%H%M%S") + "_" + end_time.strftime("%H%M%S")
            output_file = os.path.join(self._retro_save_dir, f"filtered_{ts_str}.log")
            try:
                with open(output_file, 'w', encoding='utf-8') as f:
                    f.writelines(filtered_content)
                self.after(0, lambda: self._log_retro(f"[OK] 已提取 {len(filtered_content)} 行日志"))
                self.after(0, lambda: self._log_retro(f"[INFO] 保存路径: {output_file}"))
                # Open the file
                sp.Popen(["explorer", output_file])
            except Exception as e:
                self.after(0, lambda: self._log_retro(f"[ERROR] 保存文件失败: {e}"))
        else:
            self.after(0, lambda: self._log_retro("[INFO] 未找到指定时间范围内的日志"))

    def _on_retro_stop(self):
        """停止追溯日志录制"""
        self._retro_recording = False

        # 停止所有录制进程
        for serial, proc in self._retro_processes.items():
            try:
                proc.terminate()
                proc.wait(timeout=5)
                self._log_retro(f"[OK] {serial} 停止录制")
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        self._retro_processes.clear()

        # 更新 UI
        self._btn_retro_start.configure(state="normal")
        self._btn_retro_stop.configure(state="disabled")
        self._retro_status_label.configure(text=t("lc.retrospective_stopped"), text_color=TEXT_SECONDARY)

        self._log_retro("[OK] 追溯日志录制已停止")

    def _on_retro_cleanup(self):
        """清理旧日志"""
        if not os.path.exists(self._retro_save_dir):
            return

        count = 0
        cutoff_date = datetime.datetime.now() - datetime.timedelta(days=self._retro_retention_days)

        for item in os.listdir(self._retro_save_dir):
            item_path = os.path.join(self._retro_save_dir, item)
            try:
                item_date = datetime.datetime.strptime(item, "%Y-%m-%d")
                if item_date < cutoff_date:
                    import shutil
                    shutil.rmtree(item_path)
                    count += 1
            except (ValueError, OSError):
                pass

        if count > 0:
            self._log_retro(f"[OK] {t('lc.retrospective_cleanup_done', count=count)}")
        else:
            self._log_retro("[INFO] 没有需要清理的旧日志")

    def _log_retro(self, msg):
        """向追溯日志区域输出日志"""
        def _do():
            self._log_text_retro.configure(state="normal")
            self._log_text_retro.insert("end", msg + "\n")
            self._log_text_retro.see("end")
            self._log_text_retro.configure(state="disabled")
        self.after(0, _do)

    # ──────────────────────────────────────────────
    #  Bottom status
    # ──────────────────────────────────────────────

    def _build_bottom_status(self):
        self._bottom_label = ctk.CTkLabel(
            self._content, text="[LOGCAT] 等待操作...",
            font=ctk.CTkFont(size=11, family=FONT_UI),
            text_color=TEXT_LIGHT, anchor="w")
        self._bottom_label.pack(fill="x", padx=16, pady=(0, 8))

    # ──────────────────────────────────────────────
    #  Helpers
    # ──────────────────────────────────────────────

    def _get_mode(self):
        try:
            return self._tabview.get().lower()
        except Exception:
            return "logcat"

    def _set_status(self, text):
        self._bottom_label.configure(text=text)

    _MAX_LINES = 10000          # text widget line cap
    _FLUSH_INTERVAL = 0.3       # seconds between UI updates
    _UI_FLUSH_MS = 150           # ms between UI batch flushes

    def _append(self, text, tag="info", log_text=None):
        """Thread-safe append: queues text, periodic timer drains to UI."""
        if log_text is None:
            log_text = self._log_text_logcat
        self._append_queue.put((log_text, text, tag))
        # ensure flush timer is running
        if not getattr(self, "_flush_scheduled", False):
            self._flush_scheduled = True
            self.after(self._UI_FLUSH_MS, self._flush_append_queue)

    def _flush_append_queue(self):
        """Drain all queued appends into their respective text widgets."""
        self._flush_scheduled = False
        # collect per-widget batches
        batches = {}  # {widget: [(text, tag), ...]}
        while not self._append_queue.empty():
            try:
                widget, text, tag = self._append_queue.get_nowait()
            except queue.Empty:
                break
            batches.setdefault(widget, []).append((text, tag))
        if not batches:
            return
        for widget, items in batches.items():
            was_disabled = str(widget.cget("state")) == "disabled"
            if was_disabled:
                widget.configure(state="normal")
            combined_text = ""
            combined_tag = "info"
            for txt, tg in items:
                combined_text += txt
                combined_tag = tg  # use last tag for level coloring
            widget.insert("end", combined_text, combined_tag)
            # incremental line count
            w_id = id(widget)
            added_lines = combined_text.count("\n")
            self._line_counts[w_id] = self._line_counts.get(w_id, 0) + added_lines
            # auto-trim
            total = self._line_counts[w_id]
            if total > self._MAX_LINES:
                excess = total - self._MAX_LINES
                widget.delete("1.0", f"{excess}.0")
                self._line_counts[w_id] = self._MAX_LINES
            # auto-scroll only when at bottom
            try:
                at_bottom = widget.yview()[1] >= 0.95
            except Exception:
                at_bottom = True
            if at_bottom:
                widget.see("end")
            # update line count label for logcat tab
            if widget is self._log_text_logcat:
                self._line_count_label.configure(text=f"{self._line_counts[w_id]} 行")
            if was_disabled:
                widget.configure(state="disabled")
        # schedule another flush if queue might still have data
        if not self._append_queue.empty():
            self._flush_scheduled = True
            self.after(self._UI_FLUSH_MS, self._flush_append_queue)

    def _get_selected(self):
        return [s for s, v in self._device_vars.items() if v.get()]

    @staticmethod
    def _level_tag(line):
        parts = line.split()
        if len(parts) >= 4:
            ch = parts[3][0]
            return {"V": "verbose", "D": "debug", "I": "info",
                    "W": "warn", "E": "error", "F": "fatal"}.get(ch, "info")
        return "info"

    # ──────────────────────────────────────────────
    #  Device list
    # ──────────────────────────────────────────────

    def _refresh_devices(self):
        """Full refresh: re-query ADB and rebuild device list."""
        self._status_label.configure(text=t("lc.detecting"), text_color=YELLOW)
        for w in self._dev_scroll.winfo_children():
            w.destroy()
        self._device_vars.clear()
        self._device_buttons.clear()

        def _bg():
            devs = ADBManager.list_devices()
            self.after(0, lambda: self._render_devices(devs))
        threading.Thread(target=_bg, daemon=True).start()

    def _update_device_buttons(self):
        """Fast update: only toggle play/stop buttons without ADB call."""
        for serial, btn in self._device_buttons.items():
            is_capturing = serial in self._processes
            is_aplog_cap = serial in self._aplog_devices
            is_trace_cap = serial in self._trace_devices
            any_capturing = is_capturing or is_aplog_cap or is_trace_cap
            is_on = self._device_vars.get(serial) is not None and self._device_vars[serial].get()
            if not any_capturing and not is_on:
                # offline device with no button — nothing to update
                continue
            if not btn:
                # device needs a button but has none — full refresh needed
                self._refresh_devices()
                return
            # destroy old button
            btn.destroy()
            if any_capturing:
                new_btn = ctk.CTkButton(
                    btn.master, text="\u25a0", width=28, height=28, corner_radius=RADIUS_SM,
                    fg_color=RED, text_color="white", hover_color="#DC2626",
                    font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
                    command=lambda s=serial: self._stop_single(s))
            else:
                new_btn = ctk.CTkButton(
                    btn.master, text="\u25b6", width=28, height=28, corner_radius=RADIUS_SM,
                    fg_color=GREEN, text_color="white", hover_color="#16A34A",
                    font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
                    command=lambda s=serial: self._start_single(s))
            new_btn.pack(side="right", padx=(0, 8), pady=14)
            self._device_buttons[serial] = new_btn

    def _render_devices(self, devices):
        for w in self._dev_scroll.winfo_children():
            w.destroy()
        self._device_vars.clear()

        # Clear auto-recorded set for disconnected devices
        connected_serials = {d["serial"] for d in devices if d["state"] == "device"}
        disconnected = self._retro_auto_recorded - connected_serials
        self._retro_auto_recorded -= disconnected

        # Clean up processes for disconnected devices
        for serial in list(self._retro_processes.keys()):
            if serial not in connected_serials:
                try:
                    proc = self._retro_processes.pop(serial)
                    proc.terminate()
                except Exception:
                    pass

        if not devices:
            ctk.CTkLabel(self._dev_scroll, text=t("lc.no_device"),
                         font=ctk.CTkFont(size=12, family=FONT_UI),
                         text_color=TEXT_LIGHT, justify="center").pack(pady=30)
            self._status_label.configure(text=t("lc.no_device_short"), text_color=RED)
            return
        for dev in devices:
            serial, state, model = dev["serial"], dev["state"], dev["model"]
            is_on = state == "device"
            var = ctk.BooleanVar(value=is_on)
            self._device_vars[serial] = var

            card = ctk.CTkFrame(self._dev_scroll,
                                fg_color=ACCENT_LIGHT if is_on else "#F5F5F5",
                                corner_radius=RADIUS_MD, height=56)
            card.pack(fill="x", pady=3)
            card.pack_propagate(False)

            ctk.CTkCheckBox(card, text="", variable=var, fg_color=ACCENT,
                            hover_color=ACCENT, checkbox_height=18, checkbox_width=18,
                            width=18).pack(side="left", padx=(8, 4), pady=18)
            info = ctk.CTkFrame(card, fg_color="transparent")
            info.pack(side="left", fill="both", expand=True, pady=6)
            ctk.CTkLabel(info, text=dev.get("build_name") or model or serial,
                         font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                         text_color=TEXT_PRIMARY, anchor="w").pack(anchor="w")
            ctk.CTkLabel(info,
                         text=f"{serial} | {t('lc.connected') if is_on else state}",
                         font=ctk.CTkFont(size=10, family=FONT_UI),
                         text_color=GREEN if is_on else RED, anchor="w").pack(anchor="w")

            is_capturing = serial in self._processes
            is_aplog_cap = serial in self._aplog_devices
            is_trace_cap = serial in self._trace_devices
            any_capturing = is_capturing or is_aplog_cap or is_trace_cap

            if any_capturing:
                dbtn = ctk.CTkButton(
                    card, text="\u25a0", width=28, height=28, corner_radius=RADIUS_SM,
                    fg_color=RED, text_color="white", hover_color="#DC2626",
                    font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
                    command=lambda s=serial: self._stop_single(s)
                )
                dbtn.pack(side="right", padx=(0, 8), pady=14)
            elif is_on:
                dbtn = ctk.CTkButton(
                    card, text="\u25b6", width=28, height=28, corner_radius=RADIUS_SM,
                    fg_color=GREEN, text_color="white", hover_color="#16A34A",
                    font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
                    command=lambda s=serial: self._start_single(s)
                )
                dbtn.pack(side="right", padx=(0, 8), pady=14)
            else:
                dbtn = None
            self._device_buttons[serial] = dbtn

        cnt = sum(1 for d in devices if d["state"] == "device")
        self._status_label.configure(
            text=t("lc.n_devices").format(n=len(devices), a=cnt), text_color=GREEN)

        # Auto-start retrospective log recording for new devices
        if self._retro_auto_var.get():
            for dev in devices:
                serial = dev["serial"]
                if dev["state"] == "device" and serial not in self._retro_auto_recorded:
                    self._retro_auto_recorded.add(serial)
                    # Auto-select device
                    if serial in self._device_vars:
                        self._device_vars[serial].set(True)
                    # Start recording if not already recording
                    if serial not in self._retro_processes:
                        self.after(100, lambda s=serial: self._auto_start_retro_device(s))

    def _auto_start_retro_device(self, serial):
        """Auto-start retrospective log recording for a device."""
        if not self._retro_auto_var.get():
            return
        if serial in self._retro_processes:
            return

        # Create save directory
        today = datetime.datetime.now().strftime("%Y-%m-%d")
        retro_dir = os.path.join(self._retro_save_dir, today)
        os.makedirs(retro_dir, exist_ok=True)

        log_file = os.path.join(retro_dir, f"{serial}_logcat.log")
        self._start_retro_device(serial, log_file)

        # Update UI state
        if not self._retro_recording:
            self._retro_recording = True
            self._retro_start_time = time.time()
            self._btn_retro_start.configure(state="disabled")
            self._btn_retro_stop.configure(state="normal")
            self._retro_status_label.configure(text=t("lc.retrospective_recording"), text_color=GREEN)
            threading.Thread(target=self._retro_status_updater, daemon=True).start()

    def _toggle_select_all(self):
        vals = list(self._device_vars.values())
        all_on = all(v.get() for v in vals) if vals else False
        for v in vals:
            v.set(not all_on)

    # ──────────────────────────────────────────────
    #  Per-tab START / STOP handlers
    # ──────────────────────────────────────────────

    # ── Logcat ──

    def _on_logcat_start(self):
        try:
            selected = self._get_selected()
            if not selected:
                messagebox.showwarning(t("dlg.warning"), t("lc.warn_select"), parent=self)
                return
            # filter out devices already being captured
            new = [s for s in selected if s not in self._processes]
            if not new:
                self._set_status("[LOGCAT] 所选设备已在抓取中")
                return
            self._btn_logcat_start.configure(state="disabled", text="处理中...")
            self._set_status(f"[LOGCAT] 启动中... (+{len(new)} 台)")
            self._start_logcat(new)
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            self._btn_logcat_start.configure(state="normal", text=t("lc.start"))
            self._set_status(f"[ERROR] {e}")
            self.after(0, lambda: messagebox.showerror("启动失败", f"{e}\n{tb}", parent=self))

    def _on_logcat_stop(self):
        self._stop_logcat()

    # ── APLog ──

    def _on_aplog_start(self):
        try:
            selected = self._get_selected()
            if not selected:
                messagebox.showwarning(t("dlg.warning"), t("lc.warn_select"), parent=self)
                return
            self._btn_aplog_start.configure(state="disabled", text="处理中...")
            self._set_status("[APLOG] 启动中...")
            self._start_aplog(selected)
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            self._btn_aplog_start.configure(state="normal", text=t("lc.start"))
            self._set_status(f"[ERROR] {e}")
            self.after(0, lambda: messagebox.showerror("启动失败", f"{e}\n{tb}", parent=self))

    def _on_aplog_stop(self):
        self._stop_aplog()

    # ── Trace ──

    def _on_trace_start(self):
        try:
            selected = self._get_selected()
            if not selected:
                messagebox.showwarning(t("dlg.warning"), t("lc.warn_select"), parent=self)
                return
            self._btn_trace_start.configure(state="disabled", text="处理中...")
            self._set_status("[TRACE] 启动中...")
            self._start_trace(selected)
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            self._btn_trace_start.configure(state="normal", text=t("lc.start"))
            self._set_status(f"[ERROR] {e}")
            self.after(0, lambda: messagebox.showerror("启动失败", f"{e}\n{tb}", parent=self))

    def _on_trace_stop(self):
        self._stop_trace()

    # ──────────────────────────────────────────────
    #  Logcat capture
    # ──────────────────────────────────────────────

    def _start_logcat(self, selected):
        self._set_status("[LOGCAT] 正在清空 logcat 缓冲区 (logcat -c)...")
        self._stop_event = threading.Event()

        def _bg():
            try:
                errors = []
                for s in selected:
                    if self._stop_event.is_set():
                        return
                    if not ADBManager.clear_logcat(s):
                        errors.append(s)
                self.after(0, lambda: self._after_clear(selected, errors))
            except Exception as e:
                self.after(0, lambda: messagebox.showerror("Error", str(e), parent=self))

        threading.Thread(target=_bg, daemon=True).start()

    def _after_clear(self, selected, errors):
        if errors:
            if not messagebox.askyesno(
                "清空失败",
                f"以下设备清空 logcat 失败:\n\n"
                + "\n".join(errors)
                + "\n\n是否继续抓取？",
                parent=self,
            ):
                self._btn_logcat_start.configure(state="normal", text=t("lc.start"))
                self._set_status("[LOGCAT] 已取消")
                return

        self._append(f"[LOGCAT] 已清空 {len(selected)} 台设备 logcat 缓冲区\n",
                     log_text=self._log_text_logcat)
        self._set_status(f"[LOGCAT] 开始抓取 {len(selected)} 台设备日志...")

        self._capturing = True
        self._device_buffers.update({s: [] for s in selected})
        self._btn_logcat_start.configure(state="normal", text=t("lc.start"))
        self._btn_logcat_stop.configure(state="normal")
        self._status_label.configure(text=t("lc.capturing"), text_color=GREEN)

        failed = []
        for serial in selected:
            proc = ADBManager.start_logcat(
                serial,
                self._filter_tag_entry.get().strip(),
                {"Verbose": "V", "Debug": "D", "Info": "I",
                 "Warn": "W", "Error": "E", "Fatal": "F"}.get(
                    self._filter_level.get(), ""),
            )
            if proc:
                self._processes[serial] = proc
                reader_thread = threading.Thread(target=self._reader, args=(serial, proc), daemon=True)
                reader_thread.start()
                self._reader_threads[serial] = reader_thread
                self._append(
                    f"\n{'='*60}\n  设备: {serial}\n{'='*60}\n", "device_tag",
                    log_text=self._log_text_logcat)
            else:
                failed.append(serial)

        if not self._processes:
            self._capturing = False
            self._btn_logcat_start.configure(state="normal", text=t("lc.start"))
            self._btn_logcat_stop.configure(state="disabled")
            self._set_status("[LOGCAT] 启动失败")
            self.after(0, lambda: messagebox.showerror(
                "抓取失败", f"所有设备 logcat 启动失败:\n\n" + "\n".join(failed),
                parent=self))
        elif failed:
            self.after(0, lambda: messagebox.showwarning(
                "部分失败",
                f"以下设备 logcat 启动失败:\n\n" + "\n".join(failed),
                parent=self))

        self._update_device_buttons()

    def _reader(self, serial, proc):
        """Read logcat stdout in batches; flush to UI periodically."""
        batch = []
        last_flush = time.time()
        dev_buf = self._device_buffers.get(serial, [])
        try:
            for line in iter(proc.stdout.readline, ""):
                if not self._capturing:
                    break
                dev_buf.append(line)
                batch.append(line)
                now = time.time()
                if now - last_flush >= self._FLUSH_INTERVAL and batch:
                    self._append("".join(batch), self._level_tag(batch[-1]),
                                 log_text=self._log_text_logcat)
                    batch.clear()
                    last_flush = now
        except Exception:
            pass
        finally:
            if batch:
                self._append("".join(batch), self._level_tag(batch[-1]),
                             log_text=self._log_text_logcat)
            try:
                proc.kill()
            except Exception:
                pass

    def _stop_logcat(self):
        bufs = {k: list(v) for k, v in self._device_buffers.items()}
        self._capturing = False
        self._btn_logcat_start.configure(state="normal", text=t("lc.start"))
        self._btn_logcat_stop.configure(state="disabled")
        for p in list(self._processes.values()):
            try:
                p.kill()
            except Exception:
                pass
        self._processes.clear()
        self._reader_threads.clear()
        try:
            lc = int(self._log_text_logcat.index("end-1c").split(".")[0])
        except Exception:
            lc = 0
        self._set_status(f"[LOGCAT] 已停止, {lc} 行")
        threading.Thread(target=self._auto_save, args=(bufs,), daemon=True).start()

    def _stop_single(self, serial):
        """Stop capture for a single device based on current tab mode."""
        mode = self._get_mode()
        if mode == "aplog":
            self._aplog_devices.discard(serial)
            self._append(f"[APLOG] 设备 {serial} 已停止\n",
                         log_text=self._log_text_aplog)
        elif mode == "trace":
            self._trace_devices.discard(serial)
            self._append(f"[TRACE] 设备 {serial} 已停止\n",
                         log_text=self._log_text_trace)
        else:
            proc = self._processes.pop(serial, None)
            if proc:
                try:
                    proc.kill()
                except Exception:
                    pass
            buf = list(self._device_buffers.get(serial, []))
            if buf:
                threading.Thread(target=self._save_one, args=(serial, buf), daemon=True).start()
            self._reader_threads.pop(serial, None)
            self._append(f"[LOGCAT] 设备 {serial} 已停止\n",
                         log_text=self._log_text_logcat)
            if not self._processes:
                self._capturing = False
                self._btn_logcat_start.configure(state="normal", text=t("lc.start"))
                self._btn_logcat_stop.configure(state="disabled")
        self._update_device_buttons()

    def _start_single(self, serial):
        """Start capture for a single device based on current tab mode."""
        mode = self._get_mode()
        if mode == "aplog":
            if serial in self._aplog_devices:
                return
            self._start_aplog([serial])
        elif mode == "trace":
            if serial in self._trace_devices:
                return
            self._start_trace([serial])
        else:
            if serial in self._processes:
                return
            self._set_status(f"[LOGCAT] 正在清空 {serial} logcat...")

            def _bg():
                ADBManager.clear_logcat(serial)
                self.after(0, lambda: self._after_clear_single(serial))

            threading.Thread(target=_bg, daemon=True).start()

    def _after_clear_single(self, serial):
        proc = ADBManager.start_logcat(
            serial,
            self._filter_tag_entry.get().strip(),
            {"Verbose": "V", "Debug": "D", "Info": "I",
             "Warn": "W", "Error": "E", "Fatal": "F"}.get(
                self._filter_level.get(), ""),
        )
        if proc:
            self._capturing = True
            self._processes[serial] = proc
            self._device_buffers[serial] = []
            reader_thread = threading.Thread(target=self._reader, args=(serial, proc), daemon=True)
            reader_thread.start()
            self._reader_threads[serial] = reader_thread
            self._append(
                f"\n{'='*60}\n  设备: {serial}\n{'='*60}\n", "device_tag",
                log_text=self._log_text_logcat)
            self._btn_logcat_stop.configure(state="normal")
            self._set_status(f"[LOGCAT] {serial} 已开始抓取")
        else:
            self._set_status(f"[LOGCAT] {serial} 启动失败")
        self._update_device_buttons()

    # ──────────────────────────────────────────────
    #  APLog capture
    # ──────────────────────────────────────────────

    def _start_aplog(self, selected):
        self._aplog_running = True
        self._aplog_devices.update(selected)
        self._btn_aplog_start.configure(state="disabled")
        self._btn_aplog_stop.configure(state="normal")
        self._set_status(f"[APLOG] 开始拉取 {len(selected)} 台设备...")

        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        base = os.path.join(self._aplog_save_dir, f"aplog_{ts}")

        def _bg():
            ok, fail = 0, 0
            for serial in selected:
                if not self._aplog_running:
                    break
                self._append(f"\n--- 设备: {serial} ---\n", "device_tag",
                             log_text=self._log_text_aplog)
                d = os.path.join(base, serial)
                success, msg = ADBManager.pull_aplog(serial, d)
                self._append(msg + "\n", "success" if success else "error",
                             log_text=self._log_text_aplog)
                ok += success
                fail += not success
            self.after(0, lambda: self._aplog_done(base, ok, fail))

        threading.Thread(target=_bg, daemon=True).start()
        self._update_device_buttons()

    def _aplog_done(self, base, ok, fail):
        self._aplog_running = False
        self._aplog_devices.clear()
        self._btn_aplog_start.configure(state="normal", text=t("lc.start"))
        self._btn_aplog_stop.configure(state="disabled")
        self._append(f"\n{'='*60}\n完成: {ok} 成功", "success",
                     log_text=self._log_text_aplog)
        if fail:
            self._append(f", {fail} 失败", "error",
                         log_text=self._log_text_aplog)
        self._append(f"\n保存路径: {base}\n", log_text=self._log_text_aplog)
        self._set_status(f"[APLOG] 完成 -> {base}")

    def _stop_aplog(self):
        self._aplog_running = False
        self._aplog_devices.clear()
        self._btn_aplog_start.configure(state="normal", text=t("lc.start"))
        self._btn_aplog_stop.configure(state="disabled")
        self._update_device_buttons()

    # ──────────────────────────────────────────────
    #  Trace capture
    # ──────────────────────────────────────────────

    def _start_trace(self, selected):
        try:
            dur = max(int(self._trace_duration.get().strip()), 1)
        except ValueError:
            dur = 32
        try:
            buf_kb = max(int(self._trace_buffer.get().strip()), 1024)
        except ValueError:
            buf_kb = 20480

        self._trace_running = True
        self._trace_devices.update(selected)
        self._btn_trace_start.configure(state="disabled")
        self._btn_trace_stop.configure(state="normal")
        self._set_status(f"[TRACE] 开始抓取 {len(selected)} 台设备 ({dur}s)...")

        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        base = os.path.join(self._trace_save_dir, f"trace_{ts}")

        def _bg():
            ok, fail = 0, 0
            for serial in selected:
                if not self._trace_running:
                    break
                self._append(f"\n--- 设备: {serial} ---\n", "device_tag",
                             log_text=self._log_text_trace)
                success, msg = ADBManager.capture_csi_kpi_trace(
                    serial, base, duration=dur, buffer_kb=buf_kb)
                self._append(msg + "\n", "success" if success else "error",
                             log_text=self._log_text_trace)
                ok += success
                fail += not success
            self.after(0, lambda: self._trace_done(base, ok, fail))

        threading.Thread(target=_bg, daemon=True).start()
        self._update_device_buttons()

    def _trace_done(self, base, ok, fail):
        self._trace_running = False
        self._trace_devices.clear()
        self._btn_trace_start.configure(state="normal", text=t("lc.start"))
        self._btn_trace_stop.configure(state="disabled")
        self._append(f"\n{'='*60}\n完成: {ok} 成功", "success",
                     log_text=self._log_text_trace)
        if fail:
            self._append(f", {fail} 失败", "error",
                         log_text=self._log_text_trace)
        self._append(f"\n保存路径: {base}\n", log_text=self._log_text_trace)
        self._set_status(f"[TRACE] 完成 -> {base}")

    def _stop_trace(self):
        self._trace_running = False
        self._trace_devices.clear()
        self._btn_trace_start.configure(state="normal", text=t("lc.start"))
        self._btn_trace_stop.configure(state="disabled")
        self._update_device_buttons()

    # ──────────────────────────────────────────────
    #  Auto-save helpers
    # ──────────────────────────────────────────────

    def _auto_save(self, buffers):
        if not buffers:
            return
        try:
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            os.makedirs(self._logcat_save_dir, exist_ok=True)
            saved = []
            for serial, lines in buffers.items():
                if not lines:
                    continue
                fp = os.path.join(self._logcat_save_dir, f"logcat_{serial}_{ts}.log")
                with open(fp, "w", encoding="utf-8") as f:
                    f.write("".join(lines))
                saved.append(fp)
            if saved:
                self._append(f"\n[AUTO-SAVE] 已保存 {len(saved)} 个设备日志:\n")
                for fp in saved:
                    self._append(f"  -> {fp}\n")
            else:
                self._append("\n[AUTO-SAVE] 无日志可保存\n", "warn")
        except Exception as e:
            self._append(f"\n[AUTO-SAVE] 保存失败: {e}\n", "error")

    def _save_one(self, serial, lines):
        try:
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            os.makedirs(self._logcat_save_dir, exist_ok=True)
            fp = os.path.join(self._logcat_save_dir, f"logcat_{serial}_{ts}.log")
            with open(fp, "w", encoding="utf-8") as f:
                f.write("".join(lines))
            self._append(f"[AUTO-SAVE] {serial} -> {fp}\n")
        except Exception as e:
            self._append(f"[AUTO-SAVE] {serial} 保存失败: {e}\n", "error")

    # ──────────────────────────────────────────────
    #  Directory chooser
    # ──────────────────────────────────────────────

    def _choose_logcat_dir(self):
        p = filedialog.askdirectory(parent=self, title=t("lc.logcat_dir"))
        if p:
            self._logcat_save_dir = p
            self._logcat_dir_label.configure(text=p)

    def _choose_aplog_dir(self):
        p = filedialog.askdirectory(parent=self, title=t("lc.aplog_dir"))
        if p:
            self._aplog_save_dir = p
            self._aplog_dir_label.configure(text=p)

    def _choose_trace_dir(self):
        p = filedialog.askdirectory(parent=self, title=t("lc.export_dir_title"))
        if p:
            self._trace_save_dir = p
            self._trace_dir_label.configure(text=p)

    # ──────────────────────────────────────────────
    #  Clear display / Export
    # ──────────────────────────────────────────────

    def _clear_display(self):
        # drain any pending appends first
        while not self._append_queue.empty():
            try:
                self._append_queue.get_nowait()
            except queue.Empty:
                break
        self._flush_scheduled = False
        for w in (self._log_text_logcat, self._log_text_aplog, self._log_text_trace):
            w.configure(state="normal")
            w.delete("1.0", "end")
            w.configure(state="disabled")
            self._line_counts[id(w)] = 0
        self._line_count_label.configure(text=t("lc.lines"))
        self._device_buffers.clear()

    def _export_log(self):
        mode = self._get_mode()
        w = {"aplog": self._log_text_aplog, "trace": self._log_text_trace
             }.get(mode, self._log_text_logcat)
        content = w.get("1.0", "end").strip()
        if not content and not self._device_buffers:
            messagebox.showinfo(t("dlg.warning"), t("lc.no_log"), parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".log",
            initialdir=self._logcat_save_dir,
            filetypes=[(t("lc.log_file"), "*.log"), (t("lc.text_file"), "*.txt")],
            title=t("lc.export_title"))
        if not path:
            return
        try:
            if self._device_buffers:
                os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    for serial, lines in self._device_buffers.items():
                        if lines:
                            f.write(f"{'='*40}  {serial}  {'='*40}\n")
                            f.write("".join(lines))
                            f.write("\n")
            else:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
            self._set_status(f"[EXPORT] 已导出: {path}")
            messagebox.showinfo(t("lc.export_ok"),
                                t("lc.export_ok_msg").format(p=path), parent=self)
        except Exception as e:
            messagebox.showerror(t("lc.export_fail"), str(e), parent=self)

    # ──────────────────────────────────────────────
    #  Close
    # ──────────────────────────────────────────────

    def _on_close(self):
        self._capturing = False
        self._aplog_running = False
        self._trace_running = False
        self._flush_scheduled = False
        # drain append queue to prevent pending UI callbacks
        while not self._append_queue.empty():
            try:
                self._append_queue.get_nowait()
            except queue.Empty:
                break
        if self._stop_event:
            self._stop_event.set()
        for p in self._processes.values():
            try:
                p.kill()
            except Exception:
                pass
        self._processes.clear()
        self._reader_threads.clear()
        super()._on_close()
