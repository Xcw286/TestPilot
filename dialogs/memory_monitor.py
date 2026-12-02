import customtkinter as ctk
from tkinter import messagebox, filedialog
import threading
import re
from datetime import datetime
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, YELLOW, RED,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager
from lang import t

# MemFree 阈值（kB），低于此值显示警告
_MEM_WARN_KB = 300 * 1024   # 300MB
_MEM_DANGER_KB = 100 * 1024  # 100MB


def _parse_memfree_kb(output):
    """从 /proc/meminfo 输出中提取 MemFree 值（单位 kB）"""
    for line in (output or "").splitlines():
        m = re.match(r"^\s*MemFree:\s+(\d+)\s+kB", line)
        if m:
            return int(m.group(1))
    return None


class MemoryMonitorDialog(BaseDialog):
    """内存监控弹窗：循环查询设备 MemFree（/proc/meminfo），支持多设备"""

    def __init__(self, master):
        super().__init__(master, title=t("mem.title"), geometry="980x680")

        self._device_vars = {}          # serial -> BooleanVar
        self._device_models = {}        # serial -> build_name
        self._mem_cards = {}            # serial -> {frame, value_lbl, time_lbl, bar, status_lbl}
        self._monitoring = False
        self._stop_event = threading.Event()
        self._history = []              # (时间, serial, 内存文本) 记录

        # ── 顶部工具栏 ──
        toolbar = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=54)
        toolbar.pack(fill="x", padx=12, pady=(12, 6))

        ctk.CTkButton(toolbar, text=t("mem.refresh"), width=100, height=32,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12),
                      command=self._refresh_devices
                      ).pack(side="left", padx=12, pady=8)

        ctk.CTkButton(toolbar, text=t("mem.select_all"), width=80, height=32,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=11),
                      command=self._select_all_devices
                      ).pack(side="left", padx=4, pady=8)

        ctk.CTkLabel(toolbar, text=t("mem.interval"),
                     font=ctk.CTkFont(size=12), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(16, 4), pady=8)
        self._interval_menu = ctk.CTkOptionMenu(
            toolbar, values=[t("mem.interval_2"), t("mem.interval_5"), t("mem.interval_10"), t("mem.interval_30")],
            width=90, height=32, corner_radius=RADIUS_MD,
            font=ctk.CTkFont(size=12, family=FONT_UI),
            fg_color=ACCENT_LIGHT, text_color=ACCENT,
            button_color="#B0BFF9", button_hover_color="#818CF8",
            dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY,
            dropdown_hover_color=ACCENT_LIGHT,
            dropdown_font=ctk.CTkFont(size=12, family=FONT_UI)
        )
        self._interval_menu.set(t("mem.interval_5"))
        self._interval_menu.pack(side="left", padx=4, pady=8)

        self._btn_toggle = ctk.CTkButton(
            toolbar, text=t("mem.start"), width=120, height=32,
            fg_color=ACCENT, text_color="white", hover_color=ACCENT_END,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._toggle_monitor
        )
        self._btn_toggle.pack(side="left", padx=12, pady=8)

        self._status_label = ctk.CTkLabel(
            toolbar, text=t("mem.detecting"),
            font=ctk.CTkFont(size=12), text_color=TEXT_SECONDARY
        )
        self._status_label.pack(side="right", padx=16, pady=8)

        # ── 主体：左设备列表 + 右实时内存/历史记录 ──
        body = ctk.CTkFrame(self._content, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=12, pady=6)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)

        # 左栏：设备列表
        dev_panel = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        dev_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        ctk.CTkLabel(dev_panel, text=t("mem.monitor_dev"),
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(14, 8), anchor="w")
        self._dev_scroll = ctk.CTkScrollableFrame(dev_panel, fg_color="transparent")
        self._dev_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # 右栏：上半实时内存卡片，下半历史记录
        right_panel = ctk.CTkFrame(body, fg_color="transparent")
        right_panel.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        right_panel.grid_rowconfigure(0, weight=3)
        right_panel.grid_rowconfigure(1, weight=2)
        right_panel.grid_columnconfigure(0, weight=1)

        live_panel = ctk.CTkFrame(right_panel, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        live_panel.grid(row=0, column=0, sticky="nsew", pady=(0, 4))
        ctk.CTkLabel(live_panel, text=t("mem.live_mem"),
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(14, 8), anchor="w")
        self._live_scroll = ctk.CTkScrollableFrame(live_panel, fg_color="transparent")
        self._live_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._live_placeholder = ctk.CTkLabel(
            self._live_scroll,
            text=t("mem.placeholder"),
            font=ctk.CTkFont(size=12), text_color=TEXT_LIGHT, justify="center"
        )
        self._live_placeholder.pack(pady=40)

        hist_panel = ctk.CTkFrame(right_panel, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        hist_panel.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        hist_header = ctk.CTkFrame(hist_panel, fg_color="transparent")
        hist_header.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(hist_header, text=t("mem.history"),
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=TEXT_PRIMARY).pack(side="left")
        ctk.CTkButton(hist_header, text=t("mem.export"), width=60, height=26,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=11),
                      command=self._export_history).pack(side="right")
        ctk.CTkButton(hist_header, text=t("mem.clear"), width=60, height=26,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=11),
                      command=self._clear_history).pack(side="right", padx=6)
        self._hist_text = ctk.CTkTextbox(
            hist_panel, fg_color="#FAFBFC", text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(size=11, family="Consolas"),
            corner_radius=RADIUS_SM, wrap="none"
        )
        self._hist_text.pack(fill="both", expand=True, padx=12, pady=(4, 12))
        self._hist_text.configure(state="disabled")

        # 底部日志
        self._log_label = ctk.CTkLabel(
            self._content, text=t("mem.waiting"),
            font=ctk.CTkFont(size=11, family="Consolas"),
            text_color=TEXT_LIGHT, anchor="w"
        )
        self._log_label.pack(fill="x", padx=16, pady=(0, 8))

        self._refresh_devices()

    # ── 设备列表 ──

    def _refresh_devices(self):
        self._status_label.configure(text=t("mem.detecting"), text_color=YELLOW)
        for w in self._dev_scroll.winfo_children():
            w.destroy()
        self._device_vars.clear()
        self._device_models.clear()

        def _do():
            devices = ADBManager.list_devices()
            self.after(0, lambda: self._update_device_list(devices))
        threading.Thread(target=_do, daemon=True).start()

    def _update_device_list(self, devices):
        for w in self._dev_scroll.winfo_children():
            w.destroy()
        self._device_vars.clear()
        self._device_models.clear()

        if not devices:
            ctk.CTkLabel(
                self._dev_scroll,
                text=t("mem.no_device"),
                font=ctk.CTkFont(size=12), text_color=TEXT_LIGHT,
                justify="center"
            ).pack(pady=30)
            self._status_label.configure(text=t("mem.no_device_short"), text_color=RED)
            self._set_log("[MEM] " + t("mem.no_device_short"))
            return

        for dev in devices:
            serial, state, model = dev['serial'], dev['state'], dev['model']
            build_name = dev.get('build_name') or model
            is_online = (state == "device")
            var = ctk.BooleanVar(value=is_online)
            self._device_vars[serial] = var
            self._device_models[serial] = build_name

            card = ctk.CTkFrame(
                self._dev_scroll,
                fg_color=ACCENT_LIGHT if is_online else "#F5F5F5",
                corner_radius=RADIUS_MD, height=60
            )
            card.pack(fill="x", pady=3)
            card.pack_propagate(False)

            ctk.CTkCheckBox(
                card, text="", variable=var,
                fg_color=ACCENT, hover_color=ACCENT,
                checkbox_height=18, checkbox_width=18, width=18,
            ).pack(side="left", padx=(10, 4), pady=20)

            info_frame = ctk.CTkFrame(card, fg_color="transparent")
            info_frame.pack(side="left", fill="both", expand=True, pady=8)

            state_color = GREEN if is_online else RED
            state_text = t("mem.connected") if is_online else state
            ctk.CTkLabel(info_frame, text=build_name if build_name else serial,
                         font=ctk.CTkFont(size=12, weight="bold"),
                         text_color=TEXT_PRIMARY, anchor="w").pack(anchor="w")
            ctk.CTkLabel(info_frame, text=f"SN: {serial}  |  {state_text}",
                         font=ctk.CTkFont(size=10), text_color=state_color,
                         anchor="w").pack(anchor="w")

        count = sum(1 for dev in devices if dev['state'] == "device")
        self._status_label.configure(
            text=t("mem.available").format(n=len(devices), a=count),
            text_color=GREEN
        )
        self._set_log(
            "[MEM] " + t("mem.detected_log") + ", ".join(dev['serial'] for dev in devices)
        )

    def _select_all_devices(self):
        vals = list(self._device_vars.values())
        all_on = all(v.get() for v in vals) if vals else False
        for v in vals:
            v.set(not all_on)

    # ── 监控控制 ──

    def _toggle_monitor(self):
        if self._monitoring:
            self._stop_monitor()
        else:
            self._start_monitor()

    def _start_monitor(self):
        serials = [s for s, v in self._device_vars.items() if v.get()]
        if not serials:
            messagebox.showwarning(t("mem.warn_select"), t("mem.warn_select"), parent=self)
            return

        interval = int(self._interval_menu.get().split(" ")[0])
        self._monitoring = True
        self._stop_event.clear()
        self._btn_toggle.configure(text=t("mem.stop"), fg_color=RED,
                                   hover_color="#D63A3A")
        self._status_label.configure(
            text=t("mem.monitoring").format(n=len(serials), i=interval), text_color=GREEN)
        self._set_log(t("mem.start_log").format(d=', '.join(serials)))

        # 为选中设备重建实时内存卡片
        self._build_mem_cards(serials)

        threading.Thread(
            target=self._monitor_loop, args=(serials, interval), daemon=True
        ).start()

    def _stop_monitor(self):
        self._monitoring = False
        self._stop_event.set()
        self._btn_toggle.configure(text=t("mem.start"), fg_color=ACCENT,
                                   hover_color=ACCENT_END)
        self._status_label.configure(text=t("mem.stopped"), text_color=TEXT_SECONDARY)
        self._set_log(t("mem.stop_log"))

    def _monitor_loop(self, serials, interval):
        """后台线程：循环查询各设备 MemFree"""
        while not self._stop_event.is_set():
            ts = datetime.now().strftime("%H:%M:%S")
            for serial in serials:
                if self._stop_event.is_set():
                    return
                ok, output = ADBManager.run_command(serial, "cat /proc/meminfo")
                memfree_kb = _parse_memfree_kb(output) if ok else None
                self.after(0, lambda s=serial, kb=memfree_kb, k=ok, ts_=ts:
                           self._update_device_mem(s, kb, k, ts_))
            self._stop_event.wait(interval)

    # ── 实时内存展示 ──

    def _build_mem_cards(self, serials):
        for w in self._live_scroll.winfo_children():
            w.destroy()
        self._mem_cards.clear()

        # 隐藏占位
        if self._live_placeholder.winfo_exists():
            self._live_placeholder.pack_forget()

        for serial in serials:
            model = self._device_models.get(serial, "")
            card = ctk.CTkFrame(self._live_scroll, fg_color=ACCENT_LIGHT,
                                corner_radius=RADIUS_MD)
            card.pack(fill="x", pady=4, padx=4)

            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=12, pady=(10, 0))
            ctk.CTkLabel(top, text=f"{model + '  ' if model else ''}{serial}",
                         font=ctk.CTkFont(size=12, weight="bold"),
                         text_color=TEXT_PRIMARY).pack(side="left")
            time_lbl = ctk.CTkLabel(top, text=t("mem.wait_data"),
                                    font=ctk.CTkFont(size=10),
                                    text_color=TEXT_LIGHT)
            time_lbl.pack(side="right")

            # 内存数值（KB）
            value_lbl = ctk.CTkLabel(card, text="-- KB",
                                     font=ctk.CTkFont(size=28, weight="bold"),
                                     text_color=TEXT_SECONDARY)
            value_lbl.pack(padx=12, pady=(2, 0), anchor="w")

            # 进度条
            progress = ctk.CTkProgressBar(card, width=280, height=10,
                                          corner_radius=5, fg_color="#E0E0E0",
                                          progress_color=GREEN)
            progress.pack(padx=12, pady=(6, 2), anchor="w")
            progress.set(0.5)

            # 状态文字
            status_lbl = ctk.CTkLabel(card, text="",
                                      font=ctk.CTkFont(size=10),
                                      text_color=TEXT_LIGHT)
            status_lbl.pack(padx=12, pady=(0, 10), anchor="w")

            self._mem_cards[serial] = {
                "value": value_lbl, "time": time_lbl,
                "bar": progress, "status": status_lbl
            }

    def _update_device_mem(self, serial, memfree_kb, ok, ts):
        """主线程：刷新某台设备的内存卡片并追加历史记录"""
        card = self._mem_cards.get(serial)
        if not card:
            return

        if not ok or memfree_kb is None:
            card["value"].configure(text=t("mem.query_fail"), text_color=RED)
            card["time"].configure(text=ts)
            card["bar"].set(0)
            card["bar"].configure(progress_color=RED)
            card["status"].configure(text=t("mem.device_offline"), text_color=RED)
            self._append_history(ts, serial, t("mem.query_fail_hist"))
            return

        # 转换显示
        value = memfree_kb
        unit = "KB"

        # 颜色判定
        if value < _MEM_DANGER_KB:
            color = RED
            status = t("mem.critical").format(n=100)
        elif value < _MEM_WARN_KB:
            color = YELLOW
            status = t("mem.low").format(n=300)
        else:
            color = GREEN
            status = t("mem.sufficient")

        card["value"].configure(text=f"{value:,} {unit}", text_color=color)
        card["time"].configure(text=ts)
        card["bar"].configure(progress_color=color)
        # 进度条：假设总量约 4GB = 4194304 kB
        bar_value = min(value / (4 * 1024 * 1024), 1.0)
        card["bar"].set(bar_value)
        card["status"].configure(text=status, text_color=color)

        text = f"MemFree = {value:,} {unit}"
        self._append_history(ts, serial, text)

    # ── 历史记录 ──

    def _append_history(self, ts, serial, text):
        line = f"[{ts}] {serial:<16} {text}"
        self._history.append(line)
        self._hist_text.configure(state="normal")
        self._hist_text.insert("end", line + "\n")
        self._hist_text.see("end")
        self._hist_text.configure(state="disabled")

    def _clear_history(self):
        self._history.clear()
        self._hist_text.configure(state="normal")
        self._hist_text.delete("1.0", "end")
        self._hist_text.configure(state="disabled")

    def _export_history(self):
        if not self._history:
            messagebox.showinfo(t("mem.warn_select"), t("mem.no_record"), parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".txt",
            filetypes=[(t("mem.text_file"), "*.txt"), (t("mem.csv_file"), "*.csv")],
            title=t("mem.export_title"),
            initialfile=f"mem_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(self._history) + "\n")
            self._set_log(t("mem.export_log").format(p=path))
            messagebox.showinfo(t("mem.export_ok"), t("mem.export_ok_msg").format(p=path), parent=self)
        except Exception as e:
            messagebox.showerror(t("mem.export_fail"), str(e), parent=self)

    # ── 其他 ──

    def _set_log(self, text):
        self._log_label.configure(text=text)

    def _on_close(self):
        self._stop_event.set()
        self._monitoring = False
        super()._on_close()
