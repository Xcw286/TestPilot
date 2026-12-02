import customtkinter as ctk
from tkinter import ttk, messagebox, filedialog
from tkinter import Text as TkText
import threading
import time
import os
import datetime
from config import (
    BG_COLOR, CARD_BG, TERMINAL_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, RED, YELLOW,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager
from lang import t


class MonkeyTestDialog(BaseDialog):
    """多设备 Monkey 压力测试弹窗，运行 monkey 的同时抓取 logcat"""

    def __init__(self, master):
        super().__init__(master, title=t("monkey.title"), geometry="1400x800")

        self._device_vars = {}
        self._dev_models = {}       # {serial: model}
        self._monkey_procs = {}
        self._logcat_procs = {}
        self._threads = []
        self._running = False
        self._line_count = 0
        self._stats = {}          # {serial: {'crash': n, 'anr': n, 'finished': bool}}
        self._selected_count = 0  # 本次启动的设备总数
        self._monitor_rows = {}   # {serial: {'status': lbl, 'stat': lbl}}
        self._device_buffers = {}  # {serial: [line, ...]} 按设备存储日志行
        self._monkey_buffers = {}  # {serial: [line, ...]} monkey执行种子日志
        self._logcat_buffers = {}  # {serial: [line, ...]} logcat日志
        self._monkey_save_dir = os.path.join(os.path.expanduser("~"), "Pictures", "MonkeyLog")
        self._logcat_pending = []  # 待批量写入UI的logcat行
        self._logcat_flush_id = None  # 批量刷新定时器ID

        # ── 顶部工具栏 ──
        toolbar = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=54)
        toolbar.pack(fill="x", padx=12, pady=(10, 6))

        ctk.CTkButton(toolbar, text=t("monkey.refresh"), width=90, height=32,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=12, family=FONT_UI),
                      command=self._refresh_devices).pack(side="left", padx=10, pady=10)

        self._btn_start = ctk.CTkButton(
            toolbar, text=t("monkey.start"), width=110, height=32,
            fg_color=GREEN, text_color="white", hover_color="#16A34A",
            font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
            command=self._start)
        self._btn_start.pack(side="left", padx=6, pady=10)

        self._btn_stop = ctk.CTkButton(
            toolbar, text=t("monkey.stop"), width=110, height=32,
            fg_color=RED, text_color="white", hover_color="#DC2626",
            font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
            command=self._stop, state="disabled")
        self._btn_stop.pack(side="left", padx=6, pady=10)

        ctk.CTkButton(toolbar, text=t("monkey.clear"), width=70, height=32,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._clear_log).pack(side="left", padx=6, pady=10)

        ctk.CTkButton(toolbar, text=t("monkey.export_log"), width=90, height=32,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._export_log).pack(side="left", padx=6, pady=10)

        self._status_label = ctk.CTkLabel(toolbar, text=t("monkey.status_detecting"),
                                           font=ctk.CTkFont(size=12, family=FONT_UI),
                                           text_color=TEXT_SECONDARY)
        self._status_label.pack(side="right", padx=14, pady=10)

        # ── 主体左右布局（使用 pack 实现可拖拽分隔条）──
        body = ctk.CTkFrame(self._content, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=12, pady=6)

        # 左侧参数 + 设备列表
        self._left_width = 650
        left = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        left.pack(side="left", fill="y", padx=(0, 0))
        left.pack_propagate(False)
        left.configure(width=self._left_width)
        self._left_panel = left

        left_scroll = ctk.CTkScrollableFrame(left, fg_color="transparent")
        left_scroll.pack(fill="both", expand=True, padx=2, pady=2)

        ctk.CTkLabel(left_scroll, text=t("monkey.params"), font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(14, 6), anchor="w")

        param_box = ctk.CTkFrame(left_scroll, fg_color=ACCENT_LIGHT, corner_radius=RADIUS_MD)
        param_box.pack(fill="x", padx=10, pady=(0, 10))
        self._pkg_entry = self._add_param(param_box, t("monkey.pkg"), "com.motorola.camera5")
        self._throttle_entry = self._add_param(param_box, t("monkey.throttle"), "200")
        self._seed_entry = self._add_param(param_box, t("monkey.seed"), "100000")
        self._count_entry = self._add_param(param_box, t("monkey.count"), "40000")

        self._catch_log = ctk.CTkCheckBox(
            param_box, text=t("monkey.catch_log"),
            font=ctk.CTkFont(size=12, family=FONT_UI),
            fg_color=ACCENT, hover_color=ACCENT,
            checkbox_height=16, checkbox_width=16)
        self._catch_log.select()
        self._catch_log.pack(anchor="w", padx=10, pady=(2, 8))

        # 保存路径
        save_path_row = ctk.CTkFrame(param_box, fg_color="transparent")
        save_path_row.pack(fill="x", padx=8, pady=(0, 4))
        ctk.CTkLabel(save_path_row, text=t("monkey.save_path"), width=90, anchor="w",
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=ACCENT).pack(side="left")
        self._save_path_entry = ctk.CTkEntry(
            save_path_row, height=28, font=ctk.CTkFont(size=11, family=FONT_MONO),
            fg_color="white", text_color=TEXT_PRIMARY)
        self._save_path_entry.insert(0, self._monkey_save_dir)
        self._save_path_entry.pack(side="left", fill="x", expand=True, padx=(0, 4))
        ctk.CTkButton(save_path_row, text=t("monkey.browse"), width=70, height=28,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._browse_save_path).pack(side="right")

        # 保存运行日志
        self._save_runtime_log = ctk.CTkCheckBox(
            param_box, text=t("monkey.save_runtime_log"),
            font=ctk.CTkFont(size=12, family=FONT_UI),
            fg_color=ACCENT, hover_color=ACCENT,
            checkbox_height=16, checkbox_width=16)
        self._save_runtime_log.select()
        self._save_runtime_log.pack(anchor="w", padx=10, pady=(0, 12))

        dev_header = ctk.CTkFrame(left_scroll, fg_color="transparent")
        dev_header.pack(fill="x", padx=14, pady=(0, 4))
        ctk.CTkLabel(dev_header, text=t("monkey.connected_dev"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left")
        ctk.CTkButton(dev_header, text=t("dlg.select_all"), width=50, height=24,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._select_all_devices).pack(side="right")

        self._dev_scroll = ctk.CTkScrollableFrame(left_scroll, fg_color="transparent")
        self._dev_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # ── 可拖拽分隔条 ──
        splitter = ctk.CTkFrame(body, fg_color="#C0C5CE", width=10, cursor="sb_h_double_arrow")
        splitter.pack(side="left", fill="y", padx=0)
        self._splitter = splitter
        self._body = body
        # 在分隔条内添加一个小竖线作为视觉提示
        ctk.CTkLabel(splitter, text="", width=2, height=40, fg_color="#A0A8B4", corner_radius=1).pack(expand=True)
        splitter.bind("<ButtonPress-1>", self._splitter_start)
        splitter.bind("<B1-Motion>", self._splitter_drag)
        splitter.bind("<ButtonRelease-1>", self._splitter_end)

        # 右侧日志显示
        log_panel = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        log_panel.pack(side="left", fill="both", expand=True, padx=(6, 0))
        log_panel.grid_rowconfigure(2, weight=1)
        log_panel.grid_columnconfigure(0, weight=1)

        log_header = ctk.CTkFrame(log_panel, fg_color="transparent")
        log_header.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 6))
        ctk.CTkLabel(log_header, text=t("monkey.log_output"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left")
        self._line_count_label = ctk.CTkLabel(log_header, text=t("monkey.lines"),
                                              font=ctk.CTkFont(size=11, family=FONT_UI),
                                              text_color=TEXT_SECONDARY)
        self._line_count_label.pack(side="right")

        # ── 每设备实时监控（多设备并行时一目了然）──
        self._monitor = ctk.CTkScrollableFrame(log_panel, fg_color=BG_COLOR,
                                               corner_radius=RADIUS_MD, height=84)
        self._monitor.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 6))

        text_container = ctk.CTkFrame(log_panel, fg_color=TERMINAL_BG, corner_radius=RADIUS_MD)
        text_container.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 8))
        text_container.grid_rowconfigure(0, weight=1)
        text_container.grid_columnconfigure(0, weight=1)

        self._log_text = TkText(
            text_container, wrap="word", font=(FONT_MONO, 10),
            bg=TERMINAL_BG, fg="#E0E0E0", insertbackground="white",
            selectbackground=ACCENT, relief="flat", padx=8, pady=8)
        self._log_text.grid(row=0, column=0, sticky="nsew")
        self._log_text.tag_configure("monkey", foreground="#4DD0E1")
        self._log_text.tag_configure("device_tag", foreground="#CE93D8")
        self._log_text.tag_configure("info", foreground="#81C784")
        self._log_text.tag_configure("warn", foreground="#FFD54F")
        self._log_text.tag_configure("error", foreground="#EF5350")
        self._log_text.tag_configure("crash", foreground="#FF1744")

        scrollbar = ttk.Scrollbar(text_container, orient="vertical",
                                  command=self._log_text.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self._log_text.configure(yscrollcommand=scrollbar.set)

        self._bottom_label = ctk.CTkLabel(self._content, text=t("monkey.waiting"),
                                          font=ctk.CTkFont(size=11, family=FONT_MONO),
                                          text_color=TEXT_LIGHT, anchor="w")
        self._bottom_label.pack(fill="x", padx=16, pady=(0, 8))

        self._refresh_devices()

    # ────────────── 保存路径浏览 ──────────────
    def _browse_save_path(self):
        path = filedialog.askdirectory(parent=self, title=t("monkey.export_dir"))
        if path:
            self._save_path_entry.delete(0, "end")
            self._save_path_entry.insert(0, path)

    # ────────────── 参数控件 ──────────────
    def _add_param(self, parent, label, default):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=8, pady=(6, 0))
        ctk.CTkLabel(row, text=label, width=90, anchor="w",
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=ACCENT).pack(side="left")
        entry = ctk.CTkEntry(row, height=28, font=ctk.CTkFont(size=12, family=FONT_MONO),
                             fg_color="white", text_color=TEXT_PRIMARY)
        entry.insert(0, default)
        entry.pack(side="left", fill="x", expand=True)
        return entry

    # ────────────── 设备列表 ──────────────
    def _refresh_devices(self):
        self._status_label.configure(text=t("monkey.status_detecting"), text_color=YELLOW)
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
        if not devices:
            ctk.CTkLabel(self._dev_scroll, text=t("adb.no_device"),
                         font=ctk.CTkFont(size=12, family=FONT_UI), text_color=TEXT_LIGHT,
                         justify="center").pack(pady=30)
            self._status_label.configure(text=t("adb.no_device"), text_color=RED)
            return

        for dev in devices:
            serial, state, model = dev['serial'], dev['state'], dev['model']
            var = ctk.BooleanVar(value=(state == "device"))
            self._device_vars[serial] = var
            self._dev_models[serial] = dev.get('build_name') or model
            is_online = (state == "device")
            card = ctk.CTkFrame(self._dev_scroll,
                                fg_color=ACCENT_LIGHT if is_online else "#F5F5F5",
                                corner_radius=RADIUS_MD, height=56)
            card.pack(fill="x", pady=3)
            card.pack_propagate(False)
            cb = ctk.CTkCheckBox(card, text="", variable=var,
                                 fg_color=ACCENT, hover_color=ACCENT,
                                 checkbox_height=18, checkbox_width=18, width=18)
            cb.pack(side="left", padx=(8, 4), pady=18)
            info = ctk.CTkFrame(card, fg_color="transparent")
            info.pack(side="left", fill="both", expand=True, pady=6)
            ctk.CTkLabel(info, text=dev.get('build_name') or model or serial,
                         font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                         text_color=TEXT_PRIMARY, anchor="w").pack(anchor="w")
            ctk.CTkLabel(info, text=f"{serial} | {t('monkey.connected') if is_online else state}",
                         font=ctk.CTkFont(size=10, family=FONT_UI),
                         text_color=GREEN if is_online else RED, anchor="w").pack(anchor="w")

        count = sum(1 for dev in devices if dev['state'] == "device")
        self._status_label.configure(text=t("monkey.available").format(n=len(devices), a=count),
                                     text_color=GREEN)

    def _select_all_devices(self):
        vals = list(self._device_vars.values())
        all_on = all(v.get() for v in vals) if vals else False
        for v in vals:
            v.set(not all_on)

    # ────────────── 分隔条拖拽 ──────────────
    def _splitter_start(self, event):
        self._splitter._start_x = event.x_root
        self._splitter._start_width = self._left_width

    def _splitter_drag(self, event):
        dx = event.x_root - self._splitter._start_x
        new_width = max(350, min(self._splitter._start_width + dx, 1000))
        self._left_width = new_width
        self._left_panel.configure(width=new_width)

    def _splitter_end(self, event):
        pass  # 拖拽结束

    # ────────────── 测试控制 ──────────────
    def _start(self):
        selected = [s for s, v in self._device_vars.items() if v.get()]
        if not selected:
            messagebox.showwarning(t("dlg.warning"), t("monkey.warn_device"), parent=self)
            return

        package = self._pkg_entry.get().strip()
        if not package:
            messagebox.showwarning(t("dlg.warning"), t("monkey.warn_pkg"), parent=self)
            return
        try:
            throttle = int(self._throttle_entry.get().strip() or "200")
            seed = int(self._seed_entry.get().strip() or "100000")
            count = int(self._count_entry.get().strip() or "40000")
        except ValueError:
            messagebox.showwarning(t("dlg.warning"), t("monkey.warn_params"), parent=self)
            return

        catch_log = bool(self._catch_log.get())
        save_runtime_log = bool(self._save_runtime_log.get())
        custom_save_path = self._save_path_entry.get().strip() or self._monkey_save_dir
        self._monkey_save_dir = custom_save_path

        # 过滤掉已在运行的设备
        new_devices = [s for s in selected if s not in self._monkey_procs]
        if not new_devices:
            messagebox.showinfo(t("dlg.info"), "所选设备已在运行中", parent=self)
            return

        # 如果是首次启动，初始化所有状态
        if not self._running:
            self._running = True
            self._stats = {s: {"crash": 0, "anr": 0, "finished": False} for s in new_devices}
            self._device_buffers = {s: [] for s in new_devices}
            self._monkey_buffers = {s: [] for s in new_devices}
            self._logcat_buffers = {s: [] for s in new_devices}
            self._selected_count = len(new_devices)
            self._summarized = False
            self._btn_stop.configure(state="normal")
            self._status_label.configure(text=t("monkey.status_testing"), text_color=GREEN)
            self._build_monitor(new_devices)
        else:
            # 追加新设备的状态和缓冲区
            for s in new_devices:
                self._stats[s] = {"crash": 0, "anr": 0, "finished": False}
                self._device_buffers[s] = []
                self._monkey_buffers[s] = []
                self._logcat_buffers[s] = []
            self._selected_count += len(new_devices)
            self._add_monitor_rows(new_devices)

        self._set_log(f"{t('monkey.log_start').format(n=len(new_devices))} | "
                      f"pkg={package} count={count} interval={throttle}ms")

        # 启动过程含阻塞的 clear_logcat / start_logcat，放后台线程避免多设备时卡顿
        threading.Thread(target=self._launch_devices,
                         args=(new_devices, package, throttle, seed, count, catch_log),
                         daemon=True).start()

    def _launch_devices(self, selected, package, throttle, seed, count, catch_log):
        try:
            self._do_launch(selected, package, throttle, seed, count, catch_log)
        except Exception as e:
            import traceback
            self._append_log(f"[ERROR] Launch failed: {e}", "error")
            self._append_log(traceback.format_exc(), "error")

    def _do_launch(self, selected, package, throttle, seed, count, catch_log):
        for serial in selected:
            if not self._running:
                break
            self._append_log(f"\n{'='*60}\n  {t('monkey.device_header').format(s=serial)}\n{'='*60}\n", "device_tag")

            # 每台设备操作之间 yield 一下，避免卡住主线程
            if catch_log:
                self._append_log(f"[{serial}] {t('monkey.clear_logcat')}", "info")
                ADBManager.clear_logcat(serial)
                time.sleep(0.3)  # yield to main thread
                if not self._running:
                    break
                lc = ADBManager.start_logcat(serial)
                if lc:
                    self._logcat_procs[serial] = lc
                    logcat_thread = threading.Thread(target=self._read_logcat,
                                         args=(serial, lc), daemon=True)
                    logcat_thread.start()
                    self._threads.append(logcat_thread)
                time.sleep(0.2)  # yield to main thread

            if not self._running:
                break
            self._append_log(f"[{serial}] {t('monkey.start_monkey')}", "info")
            proc = ADBManager.start_monkey(serial, package, throttle, seed, count)
            if proc:
                self._monkey_procs[serial] = proc
                self._append_log(f"[{serial}] Process started, PID: {proc.pid}", "info")
                monkey_thread = threading.Thread(target=self._read_monkey,
                                     args=(serial, proc), daemon=True)
                monkey_thread.start()
                self._threads.append(monkey_thread)
            else:
                self._append_log(f"[ERROR] {t('monkey.start_fail').format(s=serial)}\n", "error")
            time.sleep(0.3)  # yield to main thread between devices

    def _read_monkey(self, serial, proc):
        buf_device = self._device_buffers.get(serial)
        buf_monkey = self._monkey_buffers.get(serial)
        try:
            # 等待进程启动并产生输出
            time.sleep(0.5)
            self._append_log(f"[{serial}] Reading monkey output...", "info")
            # 使用显式循环读取输出，避免 iter 模式的问题
            while True:
                if not self._running:
                    break
                line = proc.stdout.readline()
                if not line and proc.poll() is not None:
                    break
                if not line:
                    time.sleep(0.1)
                    continue
                if buf_device is not None:
                    buf_device.append(line)
                if buf_monkey is not None:
                    buf_monkey.append(line)
                low = line.lower()
                tag = "monkey"
                st = self._stats.get(serial)
                changed = False
                # 统计 crash / ANR（monkey 输出特征）
                if "crash" in low:
                    tag = "crash"
                    if st:
                        st["crash"] += 1
                        changed = True
                elif "anr" in low or "not responding" in low:
                    tag = "crash"
                    if st:
                        st["anr"] += 1
                        changed = True
                if st and ("monkey finished" in low or "events injected" in low):
                    st["finished"] = True
                self._append_log(f"[{serial}] {line}", tag)
                if changed:
                    self.after(0, lambda s=serial: self._update_monitor(s))
        except Exception as e:
            self._append_log(f"[{serial}] Error reading output: {e}", "error")
        finally:
            if self._running:
                self._append_log(f"\n[MONKEY] {t('monkey.device_done').format(s=serial)}\n", "monkey")
            self._monkey_procs.pop(serial, None)
            # 确保本地进程已终止
            try:
                if proc.poll() is None:
                    proc.kill()
            except Exception:
                pass
            try:
                proc.stdout.close()
            except Exception:
                pass
            self.after(0, lambda s=serial: self._update_monitor(s, finished=True))
            self.after(0, self._check_all_done)

    def _read_logcat(self, serial, proc):
        buf_device = self._device_buffers.get(serial)
        buf_logcat = self._logcat_buffers.get(serial)
        try:
            # 等待进程启动并产生输出
            time.sleep(0.5)
            # 使用显式循环读取输出，避免 iter 模式的问题
            while True:
                if not self._running:
                    break
                line = proc.stdout.readline()
                if not line and proc.poll() is not None:
                    break
                if not line:
                    time.sleep(0.1)
                    continue
                if buf_device is not None:
                    buf_device.append(line)
                if buf_logcat is not None:
                    buf_logcat.append(line)
                tag = self._level_tag(line)
                # 批量缓冲，定期刷新UI
                self._logcat_pending.append((f"[{serial}] {line}", tag))
                if self._logcat_flush_id is None or len(self._logcat_pending) >= 50:
                    if self._logcat_flush_id is not None:
                        self.after_cancel(self._logcat_flush_id)
                    self._logcat_flush_id = self.after(100, self._flush_logcat_batch)
        except Exception as e:
            self._append_log(f"[{serial}] Logcat error: {e}", "error")
        finally:
            try:
                proc.terminate()
            except Exception:
                pass
            try:
                proc.stdout.close()
            except Exception:
                pass

    def _level_tag(self, line):
        parts = line.split()
        if len(parts) >= 4:
            lv = parts[4] if len(parts) > 4 else parts[3]
            if lv.startswith("W"): return "warn"
            if lv.startswith("E") or lv.startswith("F"): return "error"
        return "info"

    def _flush_logcat_batch(self):
        """批量将logcat内容写入UI"""
        if not self._logcat_pending:
            self._logcat_flush_id = None
            return
        batch = self._logcat_pending[:]
        self._logcat_pending.clear()
        self._log_text.configure(state="normal")
        for text, tag in batch:
            self._log_text.insert("end", text, tag)
            self._line_count += 1
        self._log_text.see("end")
        self._line_count_label.configure(text=t("monkey.lines_label").format(n=self._line_count))
        self._logcat_flush_id = None

    def _build_monitor(self, selected):
        """为本次参测的每台设备创建一行实时状态（状态 / Crash / ANR）"""
        for w in self._monitor.winfo_children():
            w.destroy()
        self._monitor_rows.clear()
        for serial in selected:
            self._add_single_monitor_row(serial)

    def _add_monitor_rows(self, new_devices):
        """为新设备追加监控行"""
        for serial in new_devices:
            if serial not in self._monitor_rows:
                self._add_single_monitor_row(serial)

    def _add_single_monitor_row(self, serial):
        """创建单个设备的监控行"""
        row = ctk.CTkFrame(self._monitor, fg_color=CARD_BG, corner_radius=RADIUS_SM)
        row.pack(fill="x", pady=2)
        name = self._dev_models.get(serial) or serial
        ctk.CTkLabel(row, text=name, width=150, anchor="w",
                     font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left", padx=(8, 4), pady=4)
        status_lbl = ctk.CTkLabel(row, text="● 运行中", width=64,
                                  font=ctk.CTkFont(size=11, family=FONT_UI),
                                  text_color=GREEN)
        status_lbl.pack(side="left", padx=4)
        stat_lbl = ctk.CTkLabel(row, text="Crash 0 | ANR 0",
                                font=ctk.CTkFont(size=11, family=FONT_MONO),
                                text_color=TEXT_SECONDARY)
        stat_lbl.pack(side="left", padx=4)
        self._monitor_rows[serial] = {"status": status_lbl, "stat": stat_lbl}

    def _update_monitor(self, serial, finished=False):
        """实时刷新单台设备的监控行"""
        row = self._monitor_rows.get(serial)
        if not row:
            return
        st = self._stats.get(serial, {})
        crash, anr = st.get("crash", 0), st.get("anr", 0)
        try:
            row["stat"].configure(text=f"Crash {crash} | ANR {anr}",
                                  text_color=RED if (crash or anr) else TEXT_SECONDARY)
            if finished:
                done = st.get("finished")
                row["status"].configure(text=t("monkey.device_complete") if done else t("monkey.device_interrupted"),
                                        text_color=GREEN if done else YELLOW)
        except Exception:
            pass

    def _check_all_done(self):
        if self._running and not self._monkey_procs:
            self._set_log("[MONKEY] " + t("monkey.all_done"))
            self._stop()

    def _render_summary(self):
        """测试结束后输出各设备 crash / ANR 统计汇总（正常完成与手动停止均仅输出一次）"""
        if not self._stats or getattr(self, "_summarized", False):
            return
        self._summarized = True
        total_crash = sum(v["crash"] for v in self._stats.values())
        total_anr = sum(v["anr"] for v in self._stats.values())
        self._append_log(f"\n{'='*60}\n  {t('monkey.result_header')}\n{'='*60}\n", "device_tag")
        for serial, st in self._stats.items():
            result = t("monkey.result_complete") if st["finished"] else t("monkey.result_interrupted")
            tag = "error" if (st["crash"] or st["anr"]) else "info"
            self._append_log(
                f"[{serial}] {result} | Crash: {st['crash']} | ANR: {st['anr']}\n", tag)
        summary_tag = "error" if (total_crash or total_anr) else "monkey"
        self._append_log(
            f"{t('monkey.result_total').format(n=self._selected_count, c=total_crash, a=total_anr)}\n",
            summary_tag)
        self._set_log(t("monkey.summary").format(c=total_crash, a=total_anr))

    def _append_log(self, text, tag="monkey"):
        def _do():
            self._log_text.configure(state="normal")
            self._log_text.insert("end", text, tag)
            self._line_count += 1
            self._line_count_label.configure(text=t("monkey.lines_label").format(n=self._line_count))
            self._log_text.see("end")
        self.after(0, _do)

    def _stop(self):
        self._render_summary()
        self._running = False
        self._status_label.configure(text=t("monkey.status_stopping"), text_color=YELLOW)

        # 刷新剩余的logcat缓冲
        if self._logcat_flush_id is not None:
            self.after_cancel(self._logcat_flush_id)
            self._logcat_flush_id = None
        self._flush_logcat_batch()

        # 捕获设备缓冲区快照（防止线程竞争）
        device_buffers_snap = {k: list(v) for k, v in self._device_buffers.items()}
        monkey_buffers_snap = {k: list(v) for k, v in self._monkey_buffers.items()}
        logcat_buffers_snap = {k: list(v) for k, v in self._logcat_buffers.items()}

        # 在设备端强制终止 monkey（后台执行，不阻塞 UI）
        def _kill_device_monkey():
            for serial in list(self._monkey_procs.keys()):
                try:
                    ADBManager.stop_monkey(serial)
                except Exception:
                    pass
        threading.Thread(target=_kill_device_monkey, daemon=True).start()

        # 立即强制终止所有本地进程并关闭管道唤醒读取线程
        import sys as _sys
        for serial, proc in list(self._monkey_procs.items()):
            try:
                proc.stdout.close()
            except Exception:
                pass
            try:
                if proc.poll() is None:
                    if _sys.platform == "win32":
                        import subprocess as _sp
                        _sp.Popen(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                                  creationflags=0x08000000)  # CREATE_NO_WINDOW
                    else:
                        proc.kill()
            except Exception:
                pass
        for serial, proc in list(self._logcat_procs.items()):
            try:
                proc.stdout.close()
            except Exception:
                pass
            try:
                if proc.poll() is None:
                    if _sys.platform == "win32":
                        import subprocess as _sp
                        _sp.Popen(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                                  creationflags=0x08000000)
                    else:
                        proc.kill()
            except Exception:
                pass
        self._monkey_procs.clear()
        self._logcat_procs.clear()
        self._btn_start.configure(state="normal")
        self._btn_stop.configure(state="disabled")
        self._status_label.configure(text=t("monkey.status_stopped"), text_color=TEXT_SECONDARY)
        self._line_count_label.configure(text=t("monkey.lines_label").format(n=self._line_count))
        self._log_text.see("end")

        # 自动保存日志放到后台线程
        threading.Thread(
            target=self._auto_save_monkey_log,
            args=(device_buffers_snap, monkey_buffers_snap, logcat_buffers_snap),
            daemon=True
        ).start()

    def _auto_save_monkey_log(self, device_buffers=None, monkey_buffers=None, logcat_buffers=None):
        """停止测试后按设备分别保存日志（可在后台线程调用）
        - monkey_seed_*.log: monkey执行种子日志（受"保存运行日志"复选框控制）
        - logcat_*.log: logcat日志（始终保存）
        """
        monkey_bufs = monkey_buffers or {}
        logcat_bufs = logcat_buffers or {}
        if not monkey_bufs and not logcat_bufs:
            return
        try:
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            save_dir = self._monkey_save_dir
            os.makedirs(save_dir, exist_ok=True)

            saved_files = []

            # 保存monkey执行种子日志（受复选框控制）
            if self._save_runtime_log.get():
                for serial, lines in monkey_bufs.items():
                    if not lines:
                        continue
                    content = "".join(lines)
                    filename = f"monkey_seed_{serial}_{ts}.log"
                    filepath = os.path.join(save_dir, filename)
                    with open(filepath, "w", encoding="utf-8") as f:
                        f.write(content)
                    saved_files.append(filepath)

            # 保存logcat日志（始终保存）
            for serial, lines in logcat_bufs.items():
                if not lines:
                    continue
                content = "".join(lines)
                filename = f"logcat_{serial}_{ts}.log"
                filepath = os.path.join(save_dir, filename)
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(content)
                saved_files.append(filepath)

            if saved_files:
                msg = f"\n[ AUTO-SAVE ] {t('monkey.auto_save').format(n=len(saved_files))}:\n"
                for fp in saved_files:
                    msg += f"  -> {fp}\n"
                self._append_log(msg, "info")
            else:
                self._append_log("\n[ AUTO-SAVE ] " + t("monkey.no_save") + "\n", "warn")
        except Exception as e:
            self._append_log(f"\n[ AUTO-SAVE ] {t('monkey.save_fail').format(e=e)}\n", "error")

    def _clear_log(self):
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")
        self._line_count = 0
        self._line_count_label.configure(text=t("monkey.lines"))
        self._device_buffers.clear()
        self._monkey_buffers.clear()
        self._logcat_buffers.clear()

    def _export_log(self):
        """按设备分别导出日志到用户选择的目录"""
        has_any = any(self._device_buffers.values()) or any(self._monkey_buffers.values()) or any(self._logcat_buffers.values())
        if not has_any:
            # 回退：如果缓冲区为空，尝试从文本框导出全部内容
            content = self._log_text.get("1.0", "end").strip()
            if not content:
                messagebox.showinfo(t("dlg.info"), t("monkey.no_log"), parent=self)
                return
            path = filedialog.asksaveasfilename(
                parent=self, defaultextension=".txt",
                filetypes=[(t("monkey.text_file"), "*.txt"), (t("monkey.log_file"), "*.log")],
                title=t("monkey.export_title"))
            if not path:
                return
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
                self._set_log(f"[EXPORT] {t('monkey.export_ok_msg').format(p=path)}")
                messagebox.showinfo(t("monkey.export_ok"), t("monkey.export_ok_msg").format(p=path), parent=self)
            except Exception as e:
                messagebox.showerror(t("monkey.export_fail"), str(e), parent=self)
            return

        # 有设备缓冲区：按设备分别保存
        export_dir = filedialog.askdirectory(
            parent=self, title=t("monkey.export_dir"))
        if not export_dir:
            return
        try:
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            saved_files = []

            # 导出monkey种子日志
            for serial, lines in self._monkey_buffers.items():
                if not lines:
                    continue
                content = "".join(lines)
                filename = f"monkey_seed_{serial}_{ts}.log"
                filepath = os.path.join(export_dir, filename)
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(content)
                saved_files.append(filepath)

            # 导出logcat日志
            for serial, lines in self._logcat_buffers.items():
                if not lines:
                    continue
                content = "".join(lines)
                filename = f"logcat_{serial}_{ts}.log"
                filepath = os.path.join(export_dir, filename)
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(content)
                saved_files.append(filepath)

            if saved_files:
                msg = f"已导出 {len(saved_files)} 个日志文件:\n"
                for fp in saved_files:
                    msg += f"  {fp}\n"
                self._set_log(f"[EXPORT] {t('monkey.export_ok_msg').format(p=export_dir)}")
                messagebox.showinfo(t("monkey.export_ok"), msg, parent=self)
            else:
                messagebox.showinfo(t("dlg.info"), t("monkey.no_log"), parent=self)
        except Exception as e:
            messagebox.showerror(t("monkey.export_fail"), str(e), parent=self)

    def _set_log(self, text):
        self._bottom_label.configure(text=text)

    def _on_close(self):
        self._running = False
        # 强制终止所有本地进程
        for serial, proc in list(self._monkey_procs.items()):
            try:
                if proc.poll() is None:
                    proc.kill()
            except Exception:
                pass
            try:
                ADBManager.stop_monkey(serial)
            except Exception:
                pass
        for proc in self._logcat_procs.values():
            try:
                if proc.poll() is None:
                    proc.kill()
            except Exception:
                pass
        self._monkey_procs.clear()
        self._logcat_procs.clear()
        super()._on_close()
