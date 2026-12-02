import customtkinter as ctk
from tkinter import messagebox, filedialog
import threading
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, YELLOW, RED, DIVIDER,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager, ADB_PROP_PRESETS
from lang import t


class ADBQueryDialog(BaseDialog):
    """设备信息弹窗：ADB 属性查询（多设备） + 系统信息 双页签"""

    def __init__(self, master):
        super().__init__(master, title=t("adb.title"), geometry="960x700")

        self._device_vars = {}
        self._prop_vars = {}
        self._results = {}

        # ── 自定义双页签：顶部切换栏 + 内容区 ──
        tab_bar = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=52)
        tab_bar.pack(fill="x", padx=12, pady=(12, 0))
        tab_bar.pack_propagate(False)

        content = ctk.CTkFrame(self._content, fg_color="transparent")
        content.pack(fill="both", expand=True)

        tab_query = ctk.CTkFrame(content, fg_color="transparent")
        tab_sys = ctk.CTkFrame(content, fg_color="transparent")
        self._tab_frames = {"query": tab_query, "sys": tab_sys}

        self._tab_btns = {}
        for key, label_key in [("query", "adb.tab_query"), ("sys", "adb.tab_sys")]:
            btn = ctk.CTkButton(
                tab_bar, text=t(label_key), width=150, height=34,
                corner_radius=RADIUS_SM,
                font=ctk.CTkFont(size=13, weight="bold", family="Microsoft YaHei"),
                command=lambda k=key: self._show_tab(k)
            )
            btn.pack(side="left", padx=(12, 0), pady=9)
            self._tab_btns[key] = btn

        # ════════ 页签 1：ADB 属性查询（多设备） ════════
        tab_query.grid_rowconfigure(1, weight=1)
        tab_query.grid_columnconfigure(0, weight=1)

        # 顶部工具栏
        toolbar = ctk.CTkFrame(tab_query, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=54)
        toolbar.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 6))
        toolbar.grid_propagate(False)

        ctk.CTkButton(toolbar, text=t("adb.refresh_dev"), width=110, height=32,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=13, family="Microsoft YaHei"),
                      command=self._refresh_devices
                      ).pack(side="left", padx=12, pady=8)

        ctk.CTkButton(toolbar, text=t("adb.run_query"), width=110, height=32,
                      fg_color=ACCENT, text_color="white",
                      hover_color="#6040DF", font=ctk.CTkFont(size=13, weight="bold", family="Microsoft YaHei"),
                      command=self._run_query
                      ).pack(side="left", padx=6, pady=8)

        ctk.CTkButton(toolbar, text=t("adb.select_all_dev"), width=80, height=32,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=13, family="Microsoft YaHei"),
                      command=self._select_all_devices
                      ).pack(side="left", padx=6, pady=8)

        ctk.CTkButton(toolbar, text=t("adb.select_all_prop"), width=80, height=32,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=13, family="Microsoft YaHei"),
                      command=self._select_all_props
                      ).pack(side="left", padx=6, pady=8)

        self._status_label = ctk.CTkLabel(
            toolbar, text=t("adb.detecting"),
            font=ctk.CTkFont(size=13, family="Microsoft YaHei"), text_color=TEXT_SECONDARY
        )
        self._status_label.pack(side="right", padx=16, pady=8)

        # 主体三栏布局
        body = ctk.CTkFrame(tab_query, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=12, pady=6)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)
        body.grid_columnconfigure(2, weight=2)
        body.grid_rowconfigure(0, weight=1)

        # 左栏：设备列表
        dev_panel = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        dev_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        ctk.CTkLabel(dev_panel, text=t("adb.connected_dev"),
                     font=ctk.CTkFont(size=14, weight="bold", family="Microsoft YaHei"),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(14, 8), anchor="w")
        self._dev_scroll = ctk.CTkScrollableFrame(dev_panel, fg_color="transparent")
        self._dev_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # 中栏：属性列表
        prop_panel = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        prop_panel.grid(row=0, column=1, sticky="nsew", padx=4)
        ctk.CTkLabel(prop_panel, text=t("adb.query_props"),
                     font=ctk.CTkFont(size=14, weight="bold", family="Microsoft YaHei"),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(14, 8), anchor="w")
        prop_scroll = ctk.CTkScrollableFrame(prop_panel, fg_color="transparent")
        prop_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        for i, (label, cmd) in enumerate(ADB_PROP_PRESETS):
            var = ctk.BooleanVar(value=(i < 8))
            self._prop_vars[i] = var
            cb = ctk.CTkCheckBox(
                prop_scroll, text=t(label),
                font=ctk.CTkFont(size=13, family="Microsoft YaHei"), text_color=TEXT_PRIMARY,
                fg_color=ACCENT, hover_color=ACCENT,
                variable=var, checkbox_height=18, checkbox_width=18,
            )
            cb.pack(anchor="w", padx=6, pady=3)
            ctk.CTkLabel(prop_scroll, text=cmd,
                         font=ctk.CTkFont(size=10, family="Consolas"),
                         text_color=TEXT_LIGHT, anchor="w"
                         ).pack(anchor="w", padx=28, pady=(0, 4))

        # 右栏：结果展示
        result_panel = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        result_panel.grid(row=0, column=2, sticky="nsew", padx=(4, 0))
        res_header = ctk.CTkFrame(result_panel, fg_color="transparent")
        res_header.pack(fill="x", padx=14, pady=(14, 6))
        ctk.CTkLabel(res_header, text=t("adb.query_result"),
                     font=ctk.CTkFont(size=14, weight="bold", family="Microsoft YaHei"),
                     text_color=TEXT_PRIMARY).pack(side="left")
        ctk.CTkButton(res_header, text=t("adb.export_btn"), width=60, height=26,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12, family="Microsoft YaHei"),
                      command=self._export_results
                      ).pack(side="right")
        self._result_scroll = ctk.CTkScrollableFrame(result_panel, fg_color="transparent")
        self._result_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._result_placeholder = ctk.CTkLabel(
            self._result_scroll,
            text=t("adb.placeholder"),
            font=ctk.CTkFont(size=13, family="Microsoft YaHei"), text_color=TEXT_LIGHT, justify="center"
        )
        self._result_placeholder.pack(pady=40)

        # 底部日志
        self._log_label = ctk.CTkLabel(
            content, text=t("adb.waiting"),
            font=ctk.CTkFont(size=11, family="Consolas"),
            text_color=TEXT_LIGHT, anchor="w"
        )
        self._log_label.pack(fill="x", padx=16, pady=(0, 8))

        # ════════ 页签 2：系统信息 ════════
        sys_top = ctk.CTkFrame(tab_sys, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=60)
        sys_top.pack(fill="x", padx=12, pady=(10, 6))
        sys_top.pack_propagate(False)
        ctk.CTkLabel(sys_top, text=t("adb.sys_info"),
                     font=ctk.CTkFont(size=16, weight="bold", family="Microsoft YaHei"),
                     text_color=TEXT_PRIMARY).pack(side="left", padx=16)

        self._sys_device_menu = ctk.CTkOptionMenu(
            sys_top, values=[t("adb.detecting")], height=36, width=240,
            corner_radius=RADIUS_MD,
            font=ctk.CTkFont(size=13, family="Microsoft YaHei"),
            fg_color=ACCENT_LIGHT, text_color=ACCENT,
            button_color="#B0BFF9", button_hover_color="#818CF8",
            dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY,
            dropdown_hover_color=ACCENT_LIGHT,
            dropdown_font=ctk.CTkFont(size=13, family="Microsoft YaHei")
        )
        self._sys_device_menu.pack(side="left", padx=16)
        self._sys_device_menu.set(t("adb.detecting"))

        ctk.CTkButton(sys_top, text=t("adb.refresh_info"), width=100, height=36,
                      corner_radius=RADIUS_SM, fg_color=ACCENT, hover_color=ACCENT_END,
                      font=ctk.CTkFont(size=14, weight="bold", family="Microsoft YaHei"),
                      command=self._sys_load_info).pack(side="left", padx=8)

        self._sys_scroll = ctk.CTkScrollableFrame(tab_sys, fg_color="transparent")
        self._sys_scroll.pack(fill="both", expand=True, padx=12, pady=(4, 10))
        self._sys_loaded = False

        self._show_tab("query")
        self._refresh_devices()

    def _show_tab(self, key):
        """切换页签：高亮对应按钮并显示内容框"""
        for k, frame in self._tab_frames.items():
            frame.pack_forget()
        self._tab_frames[key].pack(fill="both", expand=True)
        for k, btn in self._tab_btns.items():
            if k == key:
                btn.configure(fg_color=ACCENT, text_color="white",
                              hover_color=ACCENT_END)
            else:
                btn.configure(fg_color="transparent", text_color=TEXT_SECONDARY,
                              hover_color=ACCENT_LIGHT)

    def _refresh_devices(self):
        self._status_label.configure(text=t("adb.detecting"), text_color=YELLOW)
        self._set_log(f"[ADB] {t('adb.detecting')}")
        for w in self._dev_scroll.winfo_children():
            w.destroy()
        self._device_vars.clear()

        def _do():
            devices = ADBManager.list_devices()
            self.after(0, lambda: self._update_device_list(devices))
        threading.Thread(target=_do, daemon=True).start()

    def _update_device_list(self, devices):
        for w in self._dev_scroll.winfo_children():
            w.destroy()
        self._device_vars.clear()

        # 同步更新「系统信息」页签的设备下拉框
        self._sys_update_devices(devices)

        if not devices:
            ctk.CTkLabel(
                self._dev_scroll,
                text=t("adb.no_device"),
                font=ctk.CTkFont(size=13, family="Microsoft YaHei"), text_color=TEXT_LIGHT,
                justify="center"
            ).pack(pady=30)
            self._status_label.configure(text=t("adb.no_device_short"), text_color=RED)
            self._set_log(f"[ADB] {t('adb.no_device_short')}")
            return

        for dev in devices:
            serial, state, model = dev['serial'], dev['state'], dev['model']
            var = ctk.BooleanVar(value=(state == "device"))
            self._device_vars[serial] = var

            is_online = (state == "device")
            card = ctk.CTkFrame(
                self._dev_scroll,
                fg_color=ACCENT_LIGHT if is_online else "#F5F5F5",
                corner_radius=RADIUS_MD, height=60
            )
            card.pack(fill="x", pady=3)
            card.pack_propagate(False)

            cb = ctk.CTkCheckBox(
                card, text="", variable=var,
                fg_color=ACCENT, hover_color=ACCENT,
                checkbox_height=18, checkbox_width=18, width=18,
                command=lambda: None,
            )
            cb.pack(side="left", padx=(10, 4), pady=20)

            info_frame = ctk.CTkFrame(card, fg_color="transparent")
            info_frame.pack(side="left", fill="both", expand=True, pady=8)

            state_color = GREEN if is_online else RED
            state_text = t("adb.connected") if is_online else state
            name_text = dev.get('build_name') or model or serial

            ctk.CTkLabel(info_frame, text=name_text,
                         font=ctk.CTkFont(size=13, weight="bold", family="Microsoft YaHei"),
                         text_color=TEXT_PRIMARY, anchor="w"
                         ).pack(anchor="w")
            ctk.CTkLabel(info_frame, text=f"SN: {serial}  |  {state_text}",
                         font=ctk.CTkFont(size=11, family="Microsoft YaHei"), text_color=state_color,
                         anchor="w"
                         ).pack(anchor="w")

        count = sum(1 for dev in devices if dev['state'] == "device")
        self._status_label.configure(
            text=t("adb.detected").format(n=len(devices), a=count),
            text_color=GREEN
        )
        self._set_log(
            f"[ADB] {t('adb.detected').format(n=len(devices), a=count)}: "
            + ", ".join(dev['serial'] for dev in devices)
        )

    def _run_query(self):
        selected_devices = [s for s, v in self._device_vars.items() if v.get()]
        if not selected_devices:
            messagebox.showwarning(t("dlg.warning"), t("adb.warn_select_dev"), parent=self)
            return

        selected_props = []
        for i, (label, cmd) in enumerate(ADB_PROP_PRESETS):
            if i in self._prop_vars and self._prop_vars[i].get():
                selected_props.append((label, cmd))
        if not selected_props:
            messagebox.showwarning(t("dlg.warning"), t("adb.warn_select_prop"), parent=self)
            return

        self._status_label.configure(text=t("adb.querying"), text_color=YELLOW)
        self._set_log(
            f"[ADB] {t('adb.querying')} {len(selected_devices)} x {len(selected_props)}..."
        )

        for w in self._result_scroll.winfo_children():
            w.destroy()
        ctk.CTkLabel(
            self._result_scroll, text=t("adb.querying"),
            font=ctk.CTkFont(size=13, family="Microsoft YaHei"), text_color=ACCENT
        ).pack(pady=40)

        def _do():
            results = {}
            for serial in selected_devices:
                results[serial] = {}
                for label, cmd in selected_props:
                    ok, val = ADBManager.run_command(serial, cmd)
                    results[serial][label] = val if ok and val else "--"
            self.after(0, lambda: self._show_results(results, selected_props))
        threading.Thread(target=_do, daemon=True).start()

    def _show_results(self, results, props):
        for w in self._result_scroll.winfo_children():
            w.destroy()
        self._results = results

        for serial, data in results.items():
            dev_card = ctk.CTkFrame(self._result_scroll, fg_color=ACCENT_LIGHT,
                                    corner_radius=RADIUS_MD)
            dev_card.pack(fill="x", pady=(8, 4), padx=4)
            dev_card_copy = ctk.CTkButton(
                dev_card, text=t("adb.copy_all"), width=70, height=24,
                corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12, family="Microsoft YaHei"),
                command=lambda d=data, s=serial: self._copy_device_info(d, s)
            )
            dev_card_copy.pack(side="right", padx=10, pady=6)
            ctk.CTkLabel(dev_card, text=serial,
                         font=ctk.CTkFont(size=13, weight="bold", family="Microsoft YaHei"),
                         text_color=ACCENT
                         ).pack(padx=12, pady=10, anchor="w")

            for label, _ in props:
                row = ctk.CTkFrame(self._result_scroll, fg_color=CARD_BG,
                                   corner_radius=RADIUS_SM)
                row.pack(fill="x", padx=(16, 4), pady=1)
                ctk.CTkLabel(row, text=label, width=100,
                             font=ctk.CTkFont(size=12, family="Microsoft YaHei"),
                             text_color=TEXT_SECONDARY, anchor="w"
                             ).pack(side="left", padx=(8, 4), pady=6)
                val = data.get(label, "--")
                val_label = ctk.CTkLabel(row, text=val,
                             font=ctk.CTkFont(size=12, family="Consolas"),
                             text_color=TEXT_PRIMARY, anchor="w",
                             wraplength=350, justify="left"
                             )
                val_label.pack(side="left", fill="x", expand=True, padx=4, pady=6)
                # Copy button per row
                ctk.CTkButton(row, text=t("dlg.copy"), width=50, height=26,
                              corner_radius=RADIUS_SM, fg_color="transparent",
                              text_color=ACCENT, hover_color=ACCENT_LIGHT,
                              font=ctk.CTkFont(size=12, family="Microsoft YaHei"),
                              command=lambda v=val: self._copy_text(v)
                              ).pack(side="right", padx=(2, 8), pady=6)

            sep = ctk.CTkFrame(self._result_scroll, fg_color="#E0E0E0", height=1)
            sep.pack(fill="x", padx=8, pady=6)

        self._status_label.configure(text=t("adb.query_done"), text_color=GREEN)
        self._set_log(
            f"[ADB] {t('adb.query_done')}: {len(results)} x {len(props)}"
        )

    def _select_all_devices(self):
        vals = list(self._device_vars.values())
        all_on = all(v.get() for v in vals) if vals else False
        for v in vals:
            v.set(not all_on)

    def _select_all_props(self):
        vals = list(self._prop_vars.values())
        all_on = all(v.get() for v in vals) if vals else False
        for v in vals:
            v.set(not all_on)

    def _export_results(self):
        if not self._results:
            messagebox.showinfo(t("dlg.warning"), t("adb.no_result"), parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".txt",
            filetypes=[(t("adb.text_file"), "*.txt"), (t("adb.csv_file"), "*.csv")],
            title=t("adb.export_title")
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                for serial, data in self._results.items():
                    f.write(f"===== Device: {serial} =====\n")
                    for label, val in data.items():
                        f.write(f"  {label}: {val}\n")
                    f.write("\n")
            self._set_log(f"[EXPORT] {t('adb.export_ok')}: {path}")
            messagebox.showinfo(t("adb.export_ok"), t("adb.export_ok_msg").format(p=path), parent=self)
        except Exception as e:
            messagebox.showerror(t("adb.export_fail"), str(e), parent=self)

    def _copy_text(self, text):
        """Copy a single value to clipboard."""
        self.clipboard_clear()
        self.clipboard_append(str(text))
        self._set_log(f"[COPY] {t('dlg.copied')}: {str(text)[:50]}{'...' if len(str(text)) > 50 else ''}")

    def _copy_device_info(self, data, serial):
        """Copy all device info to clipboard."""
        lines = [f"Device: {serial}"]
        for label, val in data.items():
            lines.append(f"{label}: {val}")
        text = "\n".join(lines)
        self.clipboard_clear()
        self.clipboard_append(text)
        self._set_log(f"[COPY] {serial} ({len(data)} items)")

    def _set_log(self, text):
        self._log_label.configure(text=text)

    # ── 系统信息页签 ──

    def _sys_update_devices(self, devices):
        """用检测到的设备列表更新系统信息页签的下拉框，并首次自动加载"""
        if devices:
            dev_vals = [f"{d['serial']} ({d.get('build_name') or d.get('model', '')})" for d in devices]
            self._sys_device_menu.configure(values=dev_vals)
            self._sys_device_menu.set(dev_vals[0])
            if not self._sys_loaded:
                self._sys_loaded = True
                self._sys_load_info()
        else:
            self._sys_device_menu.configure(values=[t("ws.mirror.no_dev")])
            self._sys_device_menu.set(t("ws.mirror.no_dev"))

    def _sys_load_info(self):
        for w in self._sys_scroll.winfo_children():
            w.destroy()
        dev = self._sys_device_menu.get()
        serial = dev.split(" (")[0] if dev else ""
        if not serial or serial in (t("ws.mirror.no_dev"), t("adb.detecting")):
            ctk.CTkLabel(self._sys_scroll, text=t("adb.no_device_short"),
                         font=ctk.CTkFont(size=14, family="Microsoft YaHei"),
                         text_color=TEXT_LIGHT).pack(pady=40)
            return

        ctk.CTkLabel(self._sys_scroll, text=t("adb.reading_info"),
                     font=ctk.CTkFont(size=14, family="Microsoft YaHei"),
                     text_color=TEXT_SECONDARY).pack(pady=40)

        def task():
            sections = ADBManager.get_system_info(serial)
            self.after(0, lambda: self._sys_show_info(sections))

        threading.Thread(target=task, daemon=True).start()

    def _sys_show_info(self, sections):
        for w in self._sys_scroll.winfo_children():
            w.destroy()

        for section_key, items in sections:
            card = ctk.CTkFrame(self._sys_scroll, fg_color=CARD_BG, corner_radius=RADIUS_LG)
            card.pack(fill="x", pady=6)

            ctk.CTkLabel(card, text=f"  {t(section_key)}",
                         font=ctk.CTkFont(size=15, weight="bold", family="Microsoft YaHei"),
                         text_color=ACCENT).pack(anchor="w", padx=16, pady=(12, 4))

            for field_key, val in items:
                row = ctk.CTkFrame(card, fg_color="transparent")
                row.pack(fill="x", padx=16, pady=2)
                ctk.CTkLabel(row, text=t(field_key), width=120, anchor="w",
                             font=ctk.CTkFont(size=13, family="Microsoft YaHei"),
                             text_color=TEXT_SECONDARY).pack(side="left")
                ctk.CTkLabel(row, text=str(val), anchor="w",
                             font=ctk.CTkFont(size=13, family="Consolas"),
                             text_color=TEXT_PRIMARY, wraplength=400,
                             justify="left").pack(side="left", fill="x", expand=True)
                ctk.CTkButton(row, text=t("dlg.copy"), width=50, height=26,
                              corner_radius=RADIUS_SM, fg_color="transparent",
                              text_color=ACCENT, hover_color=ACCENT_LIGHT,
                              font=ctk.CTkFont(size=12, family="Microsoft YaHei"),
                              command=lambda v=val: self._copy_text(v)
                              ).pack(side="right", padx=(2, 8))

            ctk.CTkFrame(card, fg_color=DIVIDER, height=1).pack(fill="x", padx=16, pady=(8, 12))
