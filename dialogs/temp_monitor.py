import customtkinter as ctk
from tkinter import messagebox, filedialog
import threading
import re
import time
from datetime import datetime
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, YELLOW, RED,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager
from lang import t

# 温度分档颜色（皮肤温度经验阈值）
_TEMP_WARN = 40.0    # 超过显示黄色
_TEMP_DANGER = 45.0  # 超过显示红色
_TEMP_ALERT = 38.0   # 超过弹窗提醒（默认阈值）
_ALERT_COOLDOWN = 60  # 同一设备提醒冷却时间（秒）

# 解析 dumpsys thermalservice 输出中的温度行，例：
# Temperature{mValue=32.522, mType=3, mName=SKIN, mStatus=0}
_TEMP_LINE_RE = re.compile(
    r"Temperature\{mValue=([\d.\-]+),\s*mType=(\d+),\s*mName=([^,]+),\s*mStatus=(\d+)\}"
)


class TempMonitorDialog(BaseDialog):
    """温度监控弹窗：多设备循环查询 SKIN 温度（dumpsys thermalservice）"""

    def __init__(self, master):
        super().__init__(master, title=t("temp.title"), geometry="980x680")

        self._device_vars = {}          # serial -> BooleanVar
        self._device_models = {}        # serial -> model
        self._temp_cards = {}           # serial -> {frame, value_lbl, time_lbl}
        self._monitoring = False
        self._stop_event = threading.Event()
        self._history = []              # (时间, serial, 温度文本) 记录，用于导出
        self._alert_enabled = True      # 温度超标提醒开关（默认开启）
        self._alert_last_time = {}      # serial -> 上次提醒时间戳（冷却）

        # ── 顶部工具栏 ──
        toolbar = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=54)
        toolbar.pack(fill="x", padx=12, pady=(12, 6))

        ctk.CTkButton(toolbar, text=t("temp.refresh"), width=100, height=32,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12),
                      command=self._refresh_devices
                      ).pack(side="left", padx=12, pady=8)

        ctk.CTkButton(toolbar, text=t("temp.select_all"), width=80, height=32,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=11),
                      command=self._select_all_devices
                      ).pack(side="left", padx=4, pady=8)

        ctk.CTkLabel(toolbar, text=t("temp.interval"),
                     font=ctk.CTkFont(size=12), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(16, 4), pady=8)
        self._interval_menu = ctk.CTkOptionMenu(
            toolbar, values=[t("temp.interval_5"), t("temp.interval_10"), t("temp.interval_30"), t("temp.interval_60")],
            width=90, height=32, corner_radius=RADIUS_MD,
            font=ctk.CTkFont(size=12, family=FONT_UI),
            fg_color=ACCENT_LIGHT, text_color=ACCENT,
            button_color="#B0BFF9", button_hover_color="#818CF8",
            dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY,
            dropdown_hover_color=ACCENT_LIGHT,
            dropdown_font=ctk.CTkFont(size=12, family=FONT_UI)
        )
        self._interval_menu.set(t("temp.interval_10"))
        self._interval_menu.pack(side="left", padx=4, pady=8)

        # 温度超标提醒开关
        ctk.CTkLabel(toolbar, text=t("temp.alert_label"),
                     font=ctk.CTkFont(size=12), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(16, 4), pady=8)
        self._alert_switch = ctk.CTkSwitch(
            toolbar, text=t("temp.alert_text").format(n=f"{_TEMP_ALERT:.0f}"), onvalue=True, offvalue=False,
            font=ctk.CTkFont(size=11), text_color=TEXT_SECONDARY,
            button_color=ACCENT, button_hover_color=ACCENT_END,
            progress_color=ACCENT,
            command=self._on_alert_toggled
        )
        self._alert_switch.select()  # 默认开启
        self._alert_switch.pack(side="left", padx=4, pady=8)

        self._btn_toggle = ctk.CTkButton(
            toolbar, text=t("temp.start"), width=120, height=32,
            fg_color=ACCENT, text_color="white", hover_color=ACCENT_END,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._toggle_monitor
        )
        self._btn_toggle.pack(side="left", padx=12, pady=8)

        self._status_label = ctk.CTkLabel(
            toolbar, text=t("temp.detecting"),
            font=ctk.CTkFont(size=12), text_color=TEXT_SECONDARY
        )
        self._status_label.pack(side="right", padx=16, pady=8)

        # ── 主体：左设备列表 + 右实时温度/历史记录 ──
        body = ctk.CTkFrame(self._content, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=12, pady=6)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)

        # 左栏：设备列表
        dev_panel = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        dev_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        ctk.CTkLabel(dev_panel, text=t("temp.monitor_dev"),
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(14, 8), anchor="w")
        self._dev_scroll = ctk.CTkScrollableFrame(dev_panel, fg_color="transparent")
        self._dev_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # 右栏：上半实时温度卡片，下半历史记录
        right_panel = ctk.CTkFrame(body, fg_color="transparent")
        right_panel.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        right_panel.grid_rowconfigure(0, weight=3)
        right_panel.grid_rowconfigure(1, weight=2)
        right_panel.grid_columnconfigure(0, weight=1)

        live_panel = ctk.CTkFrame(right_panel, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        live_panel.grid(row=0, column=0, sticky="nsew", pady=(0, 4))
        ctk.CTkLabel(live_panel, text=t("temp.live_temp"),
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(14, 8), anchor="w")
        self._live_scroll = ctk.CTkScrollableFrame(live_panel, fg_color="transparent")
        self._live_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._live_placeholder = ctk.CTkLabel(
            self._live_scroll,
            text=t("temp.placeholder"),
            font=ctk.CTkFont(size=12), text_color=TEXT_LIGHT, justify="center"
        )
        self._live_placeholder.pack(pady=40)

        hist_panel = ctk.CTkFrame(right_panel, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        hist_panel.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        hist_header = ctk.CTkFrame(hist_panel, fg_color="transparent")
        hist_header.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(hist_header, text=t("temp.history"),
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=TEXT_PRIMARY).pack(side="left")
        ctk.CTkButton(hist_header, text=t("temp.export"), width=60, height=26,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=11),
                      command=self._export_history).pack(side="right")
        ctk.CTkButton(hist_header, text=t("temp.clear"), width=60, height=26,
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
            self._content, text=t("temp.waiting"),
            font=ctk.CTkFont(size=11, family="Consolas"),
            text_color=TEXT_LIGHT, anchor="w"
        )
        self._log_label.pack(fill="x", padx=16, pady=(0, 8))

        self._refresh_devices()

    # ── 设备列表 ──

    def _refresh_devices(self):
        self._status_label.configure(text=t("temp.detecting"), text_color=YELLOW)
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
                text=t("temp.no_device"),
                font=ctk.CTkFont(size=12), text_color=TEXT_LIGHT,
                justify="center"
            ).pack(pady=30)
            self._status_label.configure(text=t("temp.no_device_short"), text_color=RED)
            self._set_log("[TEMP] " + t("temp.no_device_short"))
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
            state_text = t("temp.connected") if is_online else state
            ctk.CTkLabel(info_frame, text=build_name if build_name else serial,
                         font=ctk.CTkFont(size=12, weight="bold"),
                         text_color=TEXT_PRIMARY, anchor="w").pack(anchor="w")
            ctk.CTkLabel(info_frame, text=f"SN: {serial}  |  {state_text}",
                         font=ctk.CTkFont(size=10), text_color=state_color,
                         anchor="w").pack(anchor="w")

        count = sum(1 for dev in devices if dev['state'] == "device")
        self._status_label.configure(
            text=t("temp.available").format(n=len(devices), a=count),
            text_color=GREEN
        )
        self._set_log(
            "[TEMP] " + t("temp.detected_log") + ", ".join(dev['serial'] for dev in devices)
        )

    def _select_all_devices(self):
        vals = list(self._device_vars.values())
        all_on = all(v.get() for v in vals) if vals else False
        for v in vals:
            v.set(not all_on)

    def _on_alert_toggled(self):
        self._alert_enabled = self._alert_switch.get()
        status = t("temp.alert_on") if self._alert_enabled else t("temp.alert_off")
        self._set_log(t("temp.alert_toggle_log").format(s=status, t=f"{_TEMP_ALERT:.0f}"))

    # ── 监控控制 ──

    def _toggle_monitor(self):
        if self._monitoring:
            self._stop_monitor()
        else:
            self._start_monitor()

    def _start_monitor(self):
        serials = [s for s, v in self._device_vars.items() if v.get()]
        if not serials:
            messagebox.showwarning(t("temp.alert_title"), t("temp.warn_select"), parent=self)
            return

        interval = int(self._interval_menu.get().split(" ")[0])
        self._monitoring = True
        self._stop_event.clear()
        self._btn_toggle.configure(text=t("temp.stop"), fg_color=RED,
                                   hover_color="#D63A3A")
        self._status_label.configure(
            text=t("temp.monitoring").format(n=len(serials), i=interval), text_color=GREEN)
        self._set_log(t("temp.start_log").format(d=', '.join(serials)))

        # 为选中设备重建实时温度卡片
        self._build_temp_cards(serials)

        threading.Thread(
            target=self._monitor_loop, args=(serials, interval), daemon=True
        ).start()

    def _stop_monitor(self):
        self._monitoring = False
        self._stop_event.set()
        self._btn_toggle.configure(text=t("temp.start"), fg_color=ACCENT,
                                   hover_color=ACCENT_END)
        self._status_label.configure(text=t("temp.stopped"), text_color=TEXT_SECONDARY)
        self._set_log(t("temp.stop_log"))

    def _monitor_loop(self, serials, interval):
        """后台线程：循环查询各设备 SKIN 温度（等价 bat 中的 :loop）"""
        while not self._stop_event.is_set():
            ts = datetime.now().strftime("%H:%M:%S")
            for serial in serials:
                if self._stop_event.is_set():
                    return
                ok, output = ADBManager.run_command(serial, "dumpsys thermalservice")
                current, peak = self._parse_skin_temps(output) if ok else ([], [])
                self.after(0, lambda s=serial, c=list(current), p=list(peak),
                           k=ok, ts_=ts:
                           self._update_device_temp(s, c, p, k, ts_))
            # 可中断的等待，停止时立即退出
            self._stop_event.wait(interval)

    @staticmethod
    def _parse_skin_temps(output):
        """
        从 dumpsys thermalservice 输出提取 SKIN 温度。
        输出分两个小节：Cached temperatures（缓存/峰值）在前，
        Current temperatures from HAL（实时值）在后，需按小节区分。
        返回 (实时列表, 峰值列表)，元素为 (name, value)。
        """
        current, peak = [], []
        section = None
        for line in (output or "").splitlines():
            stripped = line.strip()
            low = stripped.lower()
            # 小节标题行（如 "Cached temperatures:" / "Current temperatures from HAL:"）
            if low.startswith("cached temperatures"):
                section = "peak"
                continue
            if low.startswith("current temperatures"):
                section = "current"
                continue
            if stripped.endswith(":") and "temperature" not in low:
                section = None
                continue

            m = _TEMP_LINE_RE.search(stripped)
            if not m:
                continue
            value, name = m.group(1), m.group(3).strip()
            if "SKIN" not in name.upper():
                continue
            try:
                item = (name, float(value))
            except ValueError:
                continue
            if section == "peak":
                peak.append(item)
            else:
                # current 小节；无小节信息时同名后出现的值覆盖先出现的（后者为实时）
                current = [it for it in current if it[0] != name]
                current.append(item)
        return current, peak

    # ── 实时温度展示 ──

    def _build_temp_cards(self, serials):
        for w in self._live_scroll.winfo_children():
            w.destroy()
        self._temp_cards.clear()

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
            time_lbl = ctk.CTkLabel(top, text=t("temp.wait_data"),
                                    font=ctk.CTkFont(size=10),
                                    text_color=TEXT_LIGHT)
            time_lbl.pack(side="right")

            value_lbl = ctk.CTkLabel(card, text="-- ℃",
                                     font=ctk.CTkFont(size=28, weight="bold"),
                                     text_color=TEXT_SECONDARY)
            value_lbl.pack(padx=12, pady=(2, 0), anchor="w")

            peak_lbl = ctk.CTkLabel(card, text=t("temp.peak") + "--",
                                    font=ctk.CTkFont(size=11),
                                    text_color=TEXT_LIGHT)
            peak_lbl.pack(padx=12, pady=(0, 10), anchor="w")

            self._temp_cards[serial] = {"value": value_lbl, "time": time_lbl,
                                        "peak": peak_lbl}

    def _update_device_temp(self, serial, current, peak, ok, ts):
        """主线程：刷新某台设备的温度卡片并追加历史记录"""
        card = self._temp_cards.get(serial)
        if not card:
            return

        if not ok:
            card["value"].configure(text=t("temp.query_fail"), text_color=RED)
            card["time"].configure(text=ts)
            self._append_history(ts, serial, t("temp.query_fail_hist"))
            return
        if not current:
            card["value"].configure(text=t("temp.no_skin"), text_color=TEXT_LIGHT)
            card["time"].configure(text=ts)
            self._append_history(ts, serial, t("temp.no_skin_hist"))
            return

        # 主显示取第一个 SKIN 传感器的实时值，多个则在历史中全部记录
        name, value = current[0]
        if value >= _TEMP_DANGER:
            color = RED
        elif value >= _TEMP_WARN:
            color = YELLOW
        else:
            color = GREEN
        card["value"].configure(text=f"{value:.1f} ℃", text_color=color)
        card["time"].configure(text=f"{name}  {ts}")
        if peak:
            card["peak"].configure(
                text=t("temp.peak") + "  ".join(f"{v:.1f}℃" for _, v in peak))
        else:
            card["peak"].configure(text=t("temp.peak") + "--")

        text = t("temp.realtime") + "  ".join(f"{n}={v:.1f}℃" for n, v in current)
        if peak:
            text += t("temp.peak_sep") + "  ".join(f"{v:.1f}℃" for _, v in peak)
        self._append_history(ts, serial, text)

        # ── 温度超标提醒 ──
        if self._alert_enabled and value >= _TEMP_ALERT:
            now = time.time()
            last = self._alert_last_time.get(serial, 0)
            if now - last >= _ALERT_COOLDOWN:
                self._alert_last_time[serial] = now
                model = self._device_models.get(serial, serial)
                self.after(0, lambda s=serial, m=model, v=value:
                           self._show_temp_alert(s, m, v))

    def _show_temp_alert(self, serial, model, value):
        """在主线程弹出温度超标提醒（非阻塞）"""
        name = f"{model} ({serial})" if model else serial
        messagebox.showwarning(
            t("temp.alert_title"),
            t("temp.alert_msg").format(n=name, v=f"{value:.1f}", t=f"{_TEMP_ALERT:.0f}"),
            parent=self
        )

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
            messagebox.showinfo(t("temp.alert_title"), t("temp.no_record"), parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".txt",
            filetypes=[(t("temp.text_file"), "*.txt"), (t("temp.csv_file"), "*.csv")],
            title=t("temp.export_title"),
            initialfile=f"temp_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(self._history) + "\n")
            self._set_log(t("temp.export_log").format(p=path))
            messagebox.showinfo(t("temp.export_ok"), t("temp.export_ok_msg").format(p=path), parent=self)
        except Exception as e:
            messagebox.showerror(t("temp.export_fail"), str(e), parent=self)

    # ── 其他 ──

    def _set_log(self, text):
        self._log_label.configure(text=text)

    def _on_close(self):
        self._stop_event.set()
        self._monitoring = False
        super()._on_close()
