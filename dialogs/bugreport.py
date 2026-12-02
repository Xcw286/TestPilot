import customtkinter as ctk
from tkinter import filedialog, messagebox
import os
import threading
from config import (
    BG_COLOR, CARD_BG, TERMINAL_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager
from lang import t


BASE_REMOTE_DIR = "/data/vendor/bug2go/"


class Bug2goReportDialog(BaseDialog):
    def __init__(self, master):
        super().__init__(master, title=t("bug.title"), geometry="720x560")

        self._devices = ADBManager.list_devices()
        self._running = False
        self._file_checks = []

        # ── 顶部标题 + 设备选择 ──
        top = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=60)
        top.pack(fill="x", padx=20, pady=(16, 8))
        top.pack_propagate(False)
        ctk.CTkLabel(top, text="\U0001F41E  " + t("bug.title"),
                     font=ctk.CTkFont(size=18, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left", padx=20)

        dev_vals = [f"{d['serial']} ({d.get('build_name') or d.get('model', '')})" for d in self._devices] if self._devices else [t("dlg.no_device")]
        self._device_menu = ctk.CTkOptionMenu(top, values=dev_vals, height=36,
                                              corner_radius=RADIUS_MD,
                                              font=ctk.CTkFont(size=13, family=FONT_UI),
                                              fg_color=ACCENT_LIGHT, text_color=ACCENT,
                                              button_color="#B0BFF9", button_hover_color="#818CF8",
                                              dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY,
                                              dropdown_hover_color=ACCENT_LIGHT,
                                              dropdown_font=ctk.CTkFont(size=13, family=FONT_UI))
        self._device_menu.pack(side="left", padx=8)
        if dev_vals:
            self._device_menu.set(dev_vals[0])

        ctk.CTkButton(top, text=t("bug.refresh"), width=120, height=36,
                      corner_radius=RADIUS_SM, fg_color=ACCENT,
                      hover_color=ACCENT_END, text_color="white",
                      font=ctk.CTkFont(size=13, family=FONT_UI),
                      command=self._load_files).pack(side="left", padx=8)

        # ── 说明 ──
        info = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        info.pack(fill="x", padx=20, pady=8)
        ctk.CTkLabel(info,
                     text=t("bug.info").format(d=BASE_REMOTE_DIR),
                     font=ctk.CTkFont(size=13, family=FONT_UI),
                     text_color=TEXT_SECONDARY, justify="left").pack(padx=16, pady=(12, 12), anchor="w")

        # ── 文件列表 ──
        list_frame = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        list_frame.pack(fill="both", expand=True, padx=20, pady=8)
        list_frame.grid_rowconfigure(1, weight=1)
        list_frame.grid_columnconfigure(0, weight=1)

        self._count_lbl = ctk.CTkLabel(list_frame, text=t("bug.file_list_0"),
                                       font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                                       text_color=TEXT_PRIMARY)
        self._count_lbl.grid(row=0, column=0, sticky="w", padx=16, pady=(12, 8))

        self._scroll = ctk.CTkScrollableFrame(list_frame, fg_color="transparent")
        self._scroll.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))

        self._empty_lbl = ctk.CTkLabel(self._scroll, text=t("bug.empty_hint"),
                                       font=ctk.CTkFont(size=13, family=FONT_UI),
                                       text_color=TEXT_SECONDARY)
        self._empty_lbl.pack(pady=20)

        # ── 操作按钮 ──
        btn_bar = ctk.CTkFrame(self._content, fg_color="transparent")
        btn_bar.pack(fill="x", padx=20, pady=8)
        ctk.CTkButton(btn_bar, text=t("dlg.select_all"), width=80, height=34,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT,
                      text_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=13, family=FONT_UI),
                      command=self._select_all).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btn_bar, text=t("bug.deselect_all"), width=80, height=34,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT,
                      text_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=13, family=FONT_UI),
                      command=self._deselect_all).pack(side="left", padx=(0, 8))
        self._export_btn = ctk.CTkButton(btn_bar, text=t("bug.export_sel"), width=120, height=34,
                                         corner_radius=RADIUS_SM, fg_color=ACCENT,
                                         hover_color=ACCENT_END, text_color="white",
                                         font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                                         command=self._do_export)
        self._export_btn.pack(side="right")

        # ── 日志输出 ──
        self._log_text = ctk.CTkTextbox(self._content, fg_color=TERMINAL_BG, corner_radius=RADIUS_LG,
                                        text_color="#C8D6E5", height=120,
                                        font=ctk.CTkFont(size=12, family=FONT_MONO))
        self._log_text.pack(fill="x", padx=20, pady=(8, 16))

    def _append_log(self, msg):
        """向日志框追加消息并自动滚动到底部"""
        self._log_text.insert("end", msg)
        self._log_text.see("end")

    def _load_files(self):
        serial = self._device_menu.get().split(" (")[0]
        if serial == t("dlg.no_device"):
            messagebox.showwarning(t("dlg.no_device"), t("bug.no_device_msg"))
            return

        self._append_log(f"[{serial}] {t('bug.scan_dir').format(d=BASE_REMOTE_DIR)}\n")
        self._export_btn.configure(state="disabled", text=t("bug.scanning"))

        def task():
            # 先尝试 ls 获取直接文件列表（快速，不需要递归）
            ok, output = ADBManager.run_command(serial, f"ls -1 {BASE_REMOTE_DIR}", timeout=10)
            files = []
            if ok and output:
                for line in output.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    # ls 输出的可能是文件名或带空格的列表，按行拆分
                    if "\t" in line:
                        # ls -1 可能输出多列，用 \t 分割
                        for part in line.split("\t"):
                            part = part.strip()
                            if part:
                                files.append(BASE_REMOTE_DIR + part)
                    else:
                        files.append(BASE_REMOTE_DIR + line)
            
            # 如果 ls 失败或为空，回退到 find
            if not files:
                ok, output = ADBManager.run_command(serial, f"find {BASE_REMOTE_DIR} -type f", timeout=30)
                if ok and output:
                    for line in output.splitlines():
                        line = line.strip()
                        if line and (line.startswith(BASE_REMOTE_DIR) or line.startswith(BASE_REMOTE_DIR.rstrip("/"))):
                            files.append(line)
            
            files.sort()
            self.after(0, lambda: self._on_files_loaded(serial, files, ok))

        threading.Thread(target=task, daemon=True).start()

    def _on_files_loaded(self, serial, files, ok):
        self._export_btn.configure(state="normal", text=t("bug.export_sel"))

        # 清空旧列表
        for w in self._scroll.winfo_children():
            w.destroy()
        self._file_checks.clear()

        if not ok:
            ctk.CTkLabel(self._scroll, text=t("bug.no_root"),
                         font=ctk.CTkFont(size=13, family=FONT_UI),
                         text_color="red").pack(pady=20)
            self._count_lbl.configure(text=t("bug.read_fail_label"))
            self._append_log(f"[{serial}] {t('bug.read_fail_log')}\n")
            return

        if not files:
            ctk.CTkLabel(self._scroll, text=t("bug.dir_empty"),
                         font=ctk.CTkFont(size=13, family=FONT_UI),
                         text_color=TEXT_SECONDARY).pack(pady=20)
            self._count_lbl.configure(text=t("bug.file_list_0"))
            self._append_log(f"[{serial}] {t('bug.no_files')}\n")
            return

        self._count_lbl.configure(text=t("bug.file_list_n").format(n=len(files)))
        self._append_log(f"[{serial}] {t('bug.found').format(n=len(files))}\n")

        for path in files:
            rel = path[len(BASE_REMOTE_DIR):] if path.startswith(BASE_REMOTE_DIR) else os.path.basename(path)
            cb = ctk.CTkCheckBox(self._scroll, text=rel,
                                 font=ctk.CTkFont(size=13, family=FONT_UI),
                                 text_color=TEXT_PRIMARY,
                                 fg_color=ACCENT, hover_color=ACCENT,
                                 checkbox_height=18, checkbox_width=18)
            cb.pack(fill="x", pady=3, anchor="w")
            cb.select()
            self._file_checks.append((path, cb))

    def _select_all(self):
        for _, cb in self._file_checks:
            cb.select()

    def _deselect_all(self):
        for _, cb in self._file_checks:
            cb.deselect()

    def _do_export(self):
        if self._running:
            return
        serial = self._device_menu.get().split(" (")[0]
        if serial == t("dlg.no_device"):
            messagebox.showwarning(t("dlg.no_device"), t("bug.no_device_msg"))
            return

        selected = [path for path, cb in self._file_checks if cb.get() == 1]
        if not selected:
            messagebox.showinfo(t("bug.no_select"), t("bug.no_select_msg"))
            return

        save_dir = filedialog.askdirectory(title=t("bug.save_dir"))
        if not save_dir:
            return

        self._running = True
        self._export_btn.configure(state="disabled", text=t("bug.exporting"))
        self._append_log(f"[{serial}] {t('bug.export_start').format(n=len(selected))}\n")

        def task():
            success = 0
            failed = 0
            for remote in selected:
                rel = remote[len(BASE_REMOTE_DIR):] if remote.startswith(BASE_REMOTE_DIR) else os.path.basename(remote)
                local = os.path.normpath(os.path.join(save_dir, rel))
                try:
                    os.makedirs(os.path.dirname(local), exist_ok=True)
                except Exception as e:
                    self.after(0, lambda r=remote, e=e: self._append_log(
                        f"[{serial}] \u274c {r} -> {t('bug.mkdir_fail')}: {e}\n"))
                    failed += 1
                    continue

                ok, msg = ADBManager.pull_file(serial, remote, local)
                if ok:
                    success += 1
                    self.after(0, lambda r=remote, l=local: self._append_log(
                        f"[{serial}] \u2705 {r} -> {l}\n"))
                else:
                    failed += 1
                    self.after(0, lambda r=remote, m=msg: self._append_log(
                        f"[{serial}] \u274c {r} -> {m}\n"))

            self.after(0, lambda: self._on_export_done(serial, success, failed))

        threading.Thread(target=task, daemon=True).start()

    def _on_export_done(self, serial, success, failed):
        self._running = False
        self._export_btn.configure(state="normal", text=t("bug.export_sel"))
        self._append_log(f"[{serial}] {t('bug.export_done').format(s=success, f=failed)}\n")
        # 弹窗提示导出结果
        if failed == 0 and success > 0:
            messagebox.showinfo(t("bug.export_done_title"),
                                t("bug.export_done_msg").format(n=success))
        elif success > 0:
            messagebox.showwarning(t("bug.export_done_title"),
                                   t("bug.export_partial_msg").format(s=success, f=failed))
        else:
            messagebox.showerror(t("bug.export_done_title"),
                                 t("bug.export_fail_msg"))
