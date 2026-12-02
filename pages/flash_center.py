import customtkinter as ctk
from tkinter import filedialog, messagebox
import os
import threading
from config import (
    BG_COLOR, CARD_BG, TERMINAL_BG, ACCENT, ACCENT_END, ACCENT_LIGHT, ACCENT_HOVER,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, ORANGE, RED,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from adb_manager import ADBManager
import ui_thread
from lang import t


# 刷机流程步骤（对应实际命令）
FLASH_STEPS = [
    "重启到 Bootloader",
    "等待 Fastboot 识别",
    "fastboot -w (清除数据)",
    "fastboot erase frp",
    "flashall.bat 刷入固件",
]


class PageFlashCenter(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master, fg_color=BG_COLOR, corner_radius=0)
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._device_vars = {}
        self._device_names = {}
        self._flashing = False
        self._stop_requested = False
        self._active_procs = {}
        self._flash_results = {}  # {serial: (ok, error_msg)}
        self._flashed_serials = set()  # 已完成刷机的设备序列号

        # ── 顶部警告横幅 ──
        warn = ctk.CTkFrame(self, fg_color=ORANGE, corner_radius=RADIUS_MD, height=44)
        warn.grid(row=0, column=0, sticky="ew", padx=24, pady=(16, 8))
        warn.grid_propagate(False)
        ctk.CTkLabel(
            warn,
            text=t("flash.warning"),
            font=ctk.CTkFont(size=14, family=FONT_UI),
            text_color="white",
        ).pack(side="left", padx=16)

        # ── 状态横幅 ──
        self._status_banner = ctk.CTkFrame(self, fg_color=BG_COLOR, corner_radius=RADIUS_MD, height=0)
        self._status_banner.grid_propagate(False)
        self._status_label = ctk.CTkLabel(self._status_banner, text="",
                                          font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI))
        self._status_label.pack(side="left", padx=16, pady=6)

        # ── 主体 ──
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=24, pady=(8, 16))
        body.grid_columnconfigure(0, weight=2)
        body.grid_columnconfigure(1, weight=3)
        body.grid_rowconfigure(0, weight=1)

        # ════ 左侧 ════
        left = ctk.CTkFrame(body, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.grid_columnconfigure(0, weight=1)

        # 固件目录选择
        fw_frame = ctk.CTkFrame(left, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        fw_frame.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        fw_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(fw_frame, text=t("flash.firmware_dir"),
                     font=ctk.CTkFont(size=15, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).grid(row=0, column=0, columnspan=3,
                                                   sticky="w", padx=20, pady=(14, 6))
        self._fw_entry = ctk.CTkEntry(fw_frame, height=36, corner_radius=RADIUS_SM,
                                      font=ctk.CTkFont(size=13, family=FONT_UI),
                                      placeholder_text=t("flash.placeholder"))
        self._fw_entry.grid(row=1, column=0, columnspan=2, sticky="ew", padx=(20, 8), pady=(0, 6))
        ctk.CTkButton(fw_frame, text=t("flash.browse"), width=76, height=36,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=13, family=FONT_UI),
                      command=self._browse_dir).grid(row=1, column=2, padx=(0, 20), pady=(0, 6))
        self._fw_status = ctk.CTkLabel(fw_frame, text="",
                                       font=ctk.CTkFont(size=12, family=FONT_UI),
                                       text_color=TEXT_SECONDARY)
        self._fw_status.grid(row=2, column=0, columnspan=3, sticky="w", padx=20, pady=(0, 12))

        # 设备列表（多选）
        dev_frame = ctk.CTkFrame(left, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        dev_frame.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        # 让内部设备列表撑满卡片宽度；否则 CTkScrollableFrame 会停在默认 200px，
        # 滚动条悬在卡片中间，右侧留一大片空白
        dev_frame.grid_columnconfigure(0, weight=1)

        dev_top = ctk.CTkFrame(dev_frame, fg_color="transparent")
        dev_top.grid(row=0, column=0, sticky="ew", padx=20, pady=(14, 6))
        ctk.CTkLabel(dev_top, text=t("flash.select_dev"),
                     font=ctk.CTkFont(size=15, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left")
        ctk.CTkButton(dev_top, text=t("flash.refresh"), width=64, height=28,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12, family=FONT_UI),
                      command=self._refresh_devices).pack(side="right")

        self._dev_list = ctk.CTkScrollableFrame(dev_frame, fg_color="transparent", height=80)
        self._dev_list.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 10))

        # 刷机选项
        opt_frame = ctk.CTkFrame(left, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        opt_frame.grid(row=2, column=0, sticky="ew")
        ctk.CTkLabel(opt_frame, text=t("flash.options"),
                     font=ctk.CTkFont(size=15, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(anchor="w", padx=20, pady=(14, 6))

        self._opt_wipe = ctk.CTkCheckBox(opt_frame, text=t("flash.opt_wipe"),
                                         font=ctk.CTkFont(size=13, family=FONT_UI),
                                         text_color=TEXT_PRIMARY,
                                         fg_color=ACCENT, hover_color=ACCENT,
                                         checkbox_height=16, checkbox_width=16)
        self._opt_wipe.pack(anchor="w", padx=20, pady=4)
        self._opt_wipe.select()

        self._opt_frp = ctk.CTkCheckBox(opt_frame, text=t("flash.opt_frp"),
                                        font=ctk.CTkFont(size=13, family=FONT_UI),
                                        text_color=TEXT_PRIMARY,
                                        fg_color=ACCENT, hover_color=ACCENT,
                                        checkbox_height=16, checkbox_width=16)
        self._opt_frp.pack(anchor="w", padx=20, pady=4)
        self._opt_frp.select()

        self._opt_erase_cache = ctk.CTkCheckBox(opt_frame, text=t("flash.opt_cache"),
                                                font=ctk.CTkFont(size=13, family=FONT_UI),
                                                text_color=TEXT_PRIMARY,
                                                fg_color=ACCENT, hover_color=ACCENT,
                                                checkbox_height=16, checkbox_width=16)
        self._opt_erase_cache.pack(anchor="w", padx=20, pady=4)

        self._opt_eu = ctk.CTkCheckBox(opt_frame, text=t("flash.opt_eu"),
                                       font=ctk.CTkFont(size=13, family=FONT_UI),
                                       text_color=TEXT_PRIMARY,
                                       fg_color=ACCENT, hover_color=ACCENT,
                                       checkbox_height=16, checkbox_width=16)
        self._opt_eu.pack(anchor="w", padx=20, pady=(4, 14))
        self._opt_eu.select()

        self._browse_btn_ref = fw_frame.winfo_children()[-2]
        self._dev_refresh_btn_ref = dev_top.winfo_children()[-1]
        self._opt_checkboxes = [self._opt_wipe, self._opt_frp, self._opt_erase_cache, self._opt_eu]

        # ════ 右侧：刷机日志 ════
        right = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        right.grid(row=0, column=1, sticky="nsew", padx=(10, 0))

        log_top = ctk.CTkFrame(right, fg_color="transparent")
        log_top.pack(fill="x", padx=16, pady=(14, 8))
        ctk.CTkLabel(log_top, text=t("flash.log_title"),
                     font=ctk.CTkFont(size=15, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left")
        self._start_btn = ctk.CTkButton(log_top, text=t("flash.start"), width=110, height=36,
                                        corner_radius=RADIUS_MD,
                                        fg_color=ACCENT, hover_color=ACCENT_END,
                                        font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                                        command=self._start_flash)
        self._start_btn.pack(side="right")
        self._stop_btn = ctk.CTkButton(log_top, text=t("flash.stop"), width=110, height=36,
                                       corner_radius=RADIUS_MD,
                                       fg_color="#D32F2F", hover_color="#B71C1C",
                                       font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                                       command=self._force_stop)
        self._done_btn = ctk.CTkButton(log_top, text=t("flash.done"), width=110, height=36,
                                        corner_radius=RADIUS_MD,
                                        fg_color=GREEN, hover_color="#2E7D32",
                                        font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                                        command=self._on_done_clicked)
        self._retry_btn = ctk.CTkButton(log_top, text=t("flash.retry"), width=130, height=36,
                                         corner_radius=RADIUS_MD,
                                         fg_color=ORANGE, hover_color="#E65100",
                                         font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                                         command=self._retry_failed)

        self._tab_bar = ctk.CTkFrame(right, fg_color="transparent", height=32)
        self._tab_bar.pack_propagate(False)
        self._tab_buttons = {}
        self._tab_active = None

        self._log_container = ctk.CTkFrame(right, fg_color="transparent")
        self._log_terminal = ctk.CTkFrame(self._log_container, fg_color=TERMINAL_BG, corner_radius=RADIUS_SM)
        self._log_terminal.pack(fill="both", expand=True)
        self._log_terminal.grid_rowconfigure(0, weight=1)
        self._log_terminal.grid_columnconfigure(0, weight=1)
        self._log_container.pack_forget()
        self._log_texts = {}
        self._refresh_devices()

    # ────────────── 设备列表 ──────────────
    def _refresh_devices(self):
        for w in self._dev_list.winfo_children():
            w.destroy()
        self._device_vars.clear()
        ctk.CTkLabel(self._dev_list, text=t("flash.detecting"),
                     font=ctk.CTkFont(size=13, family=FONT_UI),
                     text_color=TEXT_LIGHT).pack(pady=20)

        def task():
            # 检测 adb 设备
            adb_devices = ADBManager.list_devices()

            # 检测 fastboot 设备
            fastboot_devices = []
            try:
                import subprocess as sp
                result = sp.run("fastboot devices", shell=True, capture_output=True,
                                text=True, timeout=10)
                for line in (result.stdout or "").strip().splitlines():
                    line = line.strip()
                    if line and "\t" in line:
                        serial = line.split("\t")[0]
                        fastboot_devices.append({
                            "serial": serial,
                            "model": "[fastboot]",
                            "state": "fastboot",
                            "build_name": "Fastboot Device"
                        })
            except Exception:
                pass

            # 合并设备列表
            devices = adb_devices + fastboot_devices
            ui_thread.post(self, lambda: self._render_devices(devices))
        threading.Thread(target=task, daemon=True).start()

    def _set_dev_scrollbar(self, visible):
        """没有设备时隐藏空列表的滚动条（否则卡片里竖着一条无意义的深色条）"""
        try:
            if visible:
                self._dev_list._scrollbar.grid()
            else:
                self._dev_list._scrollbar.grid_remove()
        except Exception:
            pass

    def _render_devices(self, devices):
        for w in self._dev_list.winfo_children():
            w.destroy()
        self._device_vars.clear()
        self._set_dev_scrollbar(bool(devices))
        if not devices:
            ctk.CTkLabel(self._dev_list, text=t("flash.no_device"),
                         font=ctk.CTkFont(size=13, family=FONT_UI),
                         text_color=TEXT_LIGHT).pack(pady=20)
            return
        for d in devices:
            serial = d["serial"]
            row = ctk.CTkFrame(self._dev_list, fg_color="transparent")
            row.pack(fill="x", pady=3, padx=4)
            # 刷过的设备默认不勾选
            var = ctk.BooleanVar(value=(serial not in self._flashed_serials))
            cb = ctk.CTkCheckBox(row, text=f"{serial}   {d.get('build_name') or d.get('model', '')}   [{d.get('state', '')}]",
                                 variable=var,
                                 font=ctk.CTkFont(size=13, family=FONT_UI),
                                 text_color=TEXT_PRIMARY,
                                 fg_color=ACCENT, hover_color=ACCENT,
                                 checkbox_height=16, checkbox_width=16)
            cb.pack(side="left")
            self._device_vars[serial] = var
            self._device_names[serial] = d.get('build_name') or d.get('model', '') or serial
            # 刷机期间勾选设备时自动启用开始按钮
            var.trace_add("write", lambda *_a, s=serial: self._on_device_check_changed())

    def _on_device_check_changed(self):
        """设备勾选变化时：刷机期间如有新设备被勾选，启用开始按钮"""
        if not self._flashing:
            return
        # 检查是否有未刷过的设备被勾选
        new_devices = [s for s, v in self._device_vars.items()
                       if v.get() and s not in self._flashed_serials]
        if new_devices:
            try:
                self._start_btn.configure(
                    state="normal",
                    text=t("flash.start") + f" ({len(new_devices)})")
            except Exception:
                pass

    def _browse_dir(self):
        d = filedialog.askdirectory(title=t("flash.browse_title"))
        if not d:
            return
        self._fw_entry.delete(0, "end")
        self._fw_entry.insert(0, d)
        if os.path.isfile(os.path.join(d, "flashall.bat")):
            # 检查固件目录中是否有常见镜像文件
            fw_exts = ('.img', '.zip')
            fw_files = [f for f in os.listdir(d)
                        if os.path.isfile(os.path.join(d, f))
                        and os.path.splitext(f)[1].lower() in fw_exts]
            if fw_files:
                self._fw_status.configure(
                    text=t("flash.found_files").format(n=len(fw_files)),
                    text_color=GREEN)
            else:
                self._fw_status.configure(
                    text=t("flash.found_partial"), text_color=ORANGE)
        else:
            self._fw_status.configure(text=t("flash.not_found"), text_color=RED)

    # ────────────── 日志标签页 ──────────────
    def _create_log_tab(self, serial, display_name):
        btn = ctk.CTkButton(self._tab_bar, text=display_name, height=28, width=0,
                            corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                            hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12, family=FONT_UI),
                            command=lambda s=serial: self._switch_tab(s))
        btn.pack(side="left", padx=(0, 4))
        self._tab_buttons[serial] = btn

        log = ctk.CTkTextbox(self._log_terminal, fg_color=TERMINAL_BG, text_color="#C8D6E5",
                             font=ctk.CTkFont(size=12, family=FONT_MONO))
        log.grid(row=0, column=0, sticky="nsew", padx=2, pady=2)
        self._log_texts[serial] = log

    def _switch_tab(self, serial):
        for s, log in self._log_texts.items():
            log.grid_forget()
        for s, btn in self._tab_buttons.items():
            btn.configure(fg_color=ACCENT_LIGHT, text_color=ACCENT)
        if serial in self._log_texts:
            self._log_texts[serial].grid(row=0, column=0, sticky="nsew", padx=2, pady=2)
        if serial in self._tab_buttons:
            self._tab_buttons[serial].configure(fg_color=ACCENT, text_color="white")
        self._tab_active = serial

    def _clear_log_tabs(self):
        for btn in self._tab_buttons.values():
            btn.destroy()
        self._tab_buttons.clear()
        for log in self._log_texts.values():
            log.destroy()
        self._log_texts.clear()
        self._tab_active = None

    # ────────────── 日志输出 ──────────────
    def _append(self, text):
        for log in self._log_texts.values():
            try:
                log.insert("end", text + "\n")
                log.see("end")
            except Exception:
                pass

    def _log_line(self, serial, text):
        def _write():
            log = self._log_texts.get(serial)
            if log:
                log.insert("end", text + "\n")
                log.see("end")
        self.after(0, _write)

    # ────────────── 状态横幅 ──────────────
    def _show_status(self, text, bg_color, text_color="white"):
        self._status_banner.configure(fg_color=bg_color, height=40)
        self._status_banner.grid_propagate(False)
        self._status_label.configure(text=text, text_color=text_color)
        self._status_banner.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 8))

    def _hide_status(self):
        self._status_banner.configure(height=0)
        self._status_banner.grid_forget()

    def _set_ui_state(self, enabled):
        """刷机期间仅禁用刷机选项，保留浏览/刷新可用"""
        state = "normal" if enabled else "disabled"
        for cb in self._opt_checkboxes:
            try:
                cb.configure(state=state)
            except Exception:
                pass

    # ────────────── 强制停止 ──────────────
    def _force_stop(self):
        if not self._flashing:
            return
        if not messagebox.askyesno(t("flash.confirm_stop"), t("flash.confirm_stop_msg")):
            return
        self._stop_requested = True
        self.after(0, lambda: self._append(f"\n{t('flash.log_abort')}"))
        for serial, proc in list(self._active_procs.items()):
            try:
                if proc.poll() is None:
                    import subprocess
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                        capture_output=True, timeout=10
                    )
                    self.after(0, lambda s=serial: self._log_line(s, t("flash.log_kill")))
            except Exception as e:
                self.after(0, lambda s=serial, err=e: self._log_line(s, t("flash.log_kill_fail").format(e=err)))
        self._active_procs.clear()

    # ────────────── 刷机流程 ──────────────
    def _start_flash(self):
        firmware_dir = self._fw_entry.get().strip()
        if not firmware_dir or not os.path.isdir(firmware_dir):
            messagebox.showwarning(t("flash.warn_title"), t("flash.warn_no_dir"))
            return
        if not os.path.isfile(os.path.join(firmware_dir, "flashall.bat")):
            messagebox.showwarning(t("flash.warn_title"), t("flash.warn_no_flashall"))
            return
        # 过滤：只选未在刷/已刷过的设备
        serials = [s for s, v in self._device_vars.items()
                   if v.get() and s not in self._flashed_serials]
        if not serials:
            messagebox.showwarning(t("flash.warn_title"), t("flash.warn_no_dev"))
            return

        if self._opt_eu.get():
            extra_args = ["/eu", "/bd"]
        else:
            extra_args = ["/bd"]
        do_wipe = bool(self._opt_wipe.get())
        do_frp = bool(self._opt_frp.get())
        do_erase_cache = bool(self._opt_erase_cache.get())

        adding_more = self._flashing  # 是否在刷机追加新设备
        if not adding_more:
            if not messagebox.askyesno(t("flash.confirm_start"),
                                       t("flash.confirm_start_msg").format(n=len(serials)) +
                                       "\n\n" + "\n".join(serials)):
                return

        self._flashing = True
        self._stop_requested = False
        self._active_procs.clear()
        if not adding_more:
            self._flash_results.clear()
        self._start_btn.configure(state="disabled", text=t("flash.flashing"))
        self._stop_btn.pack(side="right", padx=(0, 8))
        self._done_btn.pack_forget()
        self._retry_btn.pack_forget()
        self._set_ui_state(False)
        self._show_status(t("flash.status_flashing"), "#1565C0")

        if not adding_more:
            self._clear_log_tabs()
            self._tab_bar.pack(fill="x", padx=16, pady=(8, 4))
            self._log_container.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        for serial in serials:
            if serial not in self._log_texts:
                display_name = self._device_names.get(serial, serial)
                self._create_log_tab(serial, display_name)
        if serials:
            self._switch_tab(serials[0])
        if adding_more:
            self._append(f"\n{'='*40}")
        self._append(t("flash.log_start").format(n=len(serials)))

        threads = []
        for serial in serials:
            t_thread = threading.Thread(target=self._flash_one,
                                 args=(serial, firmware_dir, extra_args, do_wipe, do_frp, do_erase_cache),
                                 daemon=True)
            t_thread.start()
            threads.append(t_thread)

        threading.Thread(target=self._wait_all, args=(threads,), daemon=True).start()

    def _flash_one(self, serial, firmware_dir, extra_args, do_wipe, do_frp, do_erase_cache=False):
        try:
            if self._stop_requested:
                self._log_line(serial, t("flash.log_cancel"))
                return
            self._log_line(serial, "→ adb reboot bootloader")
            ADBManager.reboot_bootloader(serial)

            if self._stop_requested:
                self._log_line(serial, t("flash.log_cancel"))
                return
            self._log_line(serial, f"→ {t('flash.log_fastboot_wait')}")
            if not ADBManager.wait_for_fastboot(serial, timeout=120):
                self._log_line(serial, t("flash.log_fastboot_timeout"))
                self._flash_results[serial] = (False, t("flash.log_fastboot_timeout"))
                return
            self._log_line(serial, t("flash.log_fastboot_ok"))

            if self._stop_requested:
                self._log_line(serial, t("flash.log_cancel"))
                return
            if do_wipe:
                self._log_line(serial, "→ fastboot -w")
                ok, out = ADBManager.fastboot_command(serial, ["-w"],
                    on_process=lambda p: self._active_procs.update({serial: p}))
                self._log_line(serial, out or (t("flash.log_fw_done") if ok else t("flash.log_fw_fail").format(m="error")))
                if not ok:
                    self._flash_results[serial] = (False, out or "fastboot -w failed")
                    return

            if self._stop_requested:
                self._log_line(serial, t("flash.log_cancel"))
                return
            if do_frp:
                self._log_line(serial, "→ fastboot erase frp")
                ok, out = ADBManager.fastboot_command(serial, ["erase", "frp"],
                    on_process=lambda p: self._active_procs.update({serial: p}))
                self._log_line(serial, out or (t("flash.log_fw_done") if ok else t("flash.log_fw_fail").format(m="error")))
                if not ok:
                    self._flash_results[serial] = (False, out or "fastboot erase frp failed")
                    return

            if self._stop_requested:
                self._log_line(serial, t("flash.log_cancel"))
                return
            if do_erase_cache:
                self._log_line(serial, "→ fastboot erase cache")
                ok, out = ADBManager.fastboot_command(serial, ["erase", "cache"],
                    on_process=lambda p: self._active_procs.update({serial: p}))
                self._log_line(serial, out or (t("flash.log_fw_done") if ok else t("flash.log_fw_fail").format(m="error")))
                if not ok:
                    self._flash_results[serial] = (False, out or "fastboot erase cache failed")
                    return

            if self._stop_requested:
                self._log_line(serial, t("flash.log_cancel"))
                return
            self._log_line(serial, f"→ flashall.bat {' '.join(extra_args)}")
            ok, out = ADBManager.run_flashall(
                serial, firmware_dir, extra_args,
                on_line=lambda line, s=serial: self._log_line(s, line),
                on_process=lambda p: self._active_procs.update({serial: p})
            )
            self._active_procs.pop(serial, None)
            if self._stop_requested:
                self._log_line(serial, t("flash.log_cancel"))
            elif ok:
                self._log_line(serial, t("flash.log_fw_done"))
                self._flash_results[serial] = (True, None)
            else:
                self._log_line(serial, t("flash.log_fw_fail").format(m=out))
                self._flash_results[serial] = (False, out)
        except Exception as e:
            self._active_procs.pop(serial, None)
            self._log_line(serial, f"✗ 异常: {e}")
            self._flash_results[serial] = (False, str(e))
        finally:
            # 标记此设备已完成刷机
            self._flashed_serials.add(serial)
            # 所有勾选设备都刷完了 → 收尾
            self.after(50, self._try_finish)

    def _try_finish(self):
        """检查是否所有勾选的设备都已刷完，是则触发收尾流程"""
        if not self._flashing:
            return
        # 还有未刷完的勾选设备 → 不收尾
        pending = [s for s, v in self._device_vars.items()
                   if v.get() and s not in self._flashed_serials]
        if pending:
            return
        self._flash_done()

    def _wait_all(self, threads):
        try:
            for t_thread in threads:
                t_thread.join()
        except Exception:
            pass
        # 由 _flash_one → _try_finish 统一判断是否全部完成
        self.after(100, self._try_finish)

    def _flash_done(self):
        was_stopped = self._stop_requested
        self._flashing = False
        self._stop_requested = False
        self._active_procs.clear()
        if not was_stopped:
            self._flashed_serials.clear()
        try:
            self._stop_btn.pack_forget()
        except Exception:
            pass

        if was_stopped:
            self._show_status(t("flash.status_stopped"), RED)
            self._append(t("flash.log_abort2"))
            self._start_btn.configure(state="normal", text=t("flash.start"))
            self._set_ui_state(True)
            self._hide_status()
            self._tab_bar.pack_forget()
            self._log_container.pack_forget()
        else:
            # 统计结果
            total = len(self._flash_results)
            ok_count = sum(1 for ok, _ in self._flash_results.values() if ok)
            fail_count = total - ok_count
            failed_devs = [s for s, (ok, _) in self._flash_results.items() if not ok]

            if fail_count == 0:
                self._show_status(t("flash.status_done"), GREEN)
                self._append(t("flash.log_end"))
                self.after(100, lambda: messagebox.showinfo(
                    t("flash.complete_title"),
                    t("flash.complete_msg_ok").format(n=total),
                    parent=self))
            else:
                self._show_status(t("flash.status_done"), ORANGE)
                self._append(t("flash.log_end"))
                detail = t("flash.complete_detail").format(
                    devices="\n".join(f"✗ {s}" for s in failed_devs))
                self.after(100, lambda: messagebox.showinfo(
                    t("flash.complete_title_partial"),
                    t("flash.complete_msg").format(
                        total=total, ok=ok_count, fail=fail_count) + detail,
                    parent=self))

            # 显示重试按钮（如果有失败设备）
            try:
                self._done_btn.pack(side="right", padx=(0, 8))
            except Exception:
                pass
            if failed_devs:
                self._retry_btn.configure(
                    state="normal",
                    text=t("flash.retry") + f" ({fail_count})")
                self._retry_btn.pack(side="right", padx=(0, 8))

    def _retry_failed(self):
        """重试失败的设备"""
        failed_devs = [s for s, (ok, _) in self._flash_results.items() if not ok]
        if not failed_devs:
            return
        if not messagebox.askyesno(
                t("flash.retry_title"),
                t("flash.retry_msg").format(s="\n".join(failed_devs))):
            return
        # 准备重试参数（复用上次设置）
        firmware_dir = self._fw_entry.get().strip()
        if self._opt_eu.get():
            extra_args = ["/eu", "/bd"]
        else:
            extra_args = ["/bd"]
        do_wipe = bool(self._opt_wipe.get())
        do_frp = bool(self._opt_frp.get())
        do_erase_cache = bool(self._opt_erase_cache.get())

        self._flashing = True
        self._stop_requested = False
        self._active_procs.clear()
        self._retry_btn.pack_forget()
        self._start_btn.configure(state="disabled", text=t("flash.flashing"))
        self._stop_btn.pack(side="right", padx=(0, 8))
        self._done_btn.pack_forget()
        self._set_ui_state(False)
        self._show_status(t("flash.status_retry"), "#1565C0")

        self._append(t("flash.log_retry").format(n=len(failed_devs)))

        threads = []
        for serial in failed_devs:
            t_thread = threading.Thread(target=self._flash_one,
                args=(serial, firmware_dir, extra_args, do_wipe, do_frp, do_erase_cache),
                daemon=True)
            t_thread.start()
            threads.append(t_thread)

        threading.Thread(target=self._wait_all, args=(threads,), daemon=True).start()

    def _on_done_clicked(self):
        self._flashed_serials.clear()
        try:
            self._done_btn.pack_forget()
        except Exception:
            pass
        try:
            self._retry_btn.pack_forget()
        except Exception:
            pass
        try:
            self._start_btn.configure(state="normal", text=t("flash.start"))
        except Exception:
            pass
        self._set_ui_state(True)
        self._hide_status()
        self._tab_bar.pack_forget()
        self._log_container.pack_forget()
