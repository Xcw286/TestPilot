import customtkinter as ctk
from tkinter import messagebox, filedialog
import os
import posixpath
import threading
from config import (
    BG_COLOR, CARD_BG, TERMINAL_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY, RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager
from lang import t


# 允许直接预览的文本类型
TEXT_EXTS = {
    ".txt", ".log", ".xml", ".json", ".prop", ".rc", ".conf", ".cfg",
    ".csv", ".md", ".sh", ".py", ".ini", ".yaml", ".yml", ".list",
    ".script", ".config", ".trace", ".info",
}
PREVIEW_LIMIT = 200 * 1024  # 200 KB


class FileManagerDialog(BaseDialog):
    def __init__(self, master):
        super().__init__(master, title=t("fm.title"), geometry="1100x680")

        self._devices = ADBManager.list_devices()
        self._current_path = "/data"
        self._history = ["/data"]
        self._rows = []
        self._selected_row = None

        # ── 顶部标题 + 设备选择 ──
        top = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=60)
        top.pack(fill="x", padx=20, pady=(16, 8))
        top.pack_propagate(False)
        ctk.CTkLabel(top, text="\U0001F4C1  " + t("fm.title"),
                     font=ctk.CTkFont(size=18, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left", padx=20)

        dev_vals = [f"{d['serial']} ({d.get('build_name') or d.get('model', '')})" for d in self._devices] if self._devices else [t("adb.no_device")]
        self._device_menu = ctk.CTkOptionMenu(top, values=dev_vals, height=36,
                                              corner_radius=RADIUS_MD,
                                              font=ctk.CTkFont(size=13, family=FONT_UI),
                                              fg_color=ACCENT_LIGHT, text_color=ACCENT,
                                              button_color="#B0BFF9", button_hover_color="#818CF8",
                                              dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY,
                                              dropdown_hover_color=ACCENT_LIGHT,
                                              dropdown_font=ctk.CTkFont(size=13, family=FONT_UI),
                                              command=lambda _: self._load_dir(self._current_path))
        self._device_menu.pack(side="left", padx=16)
        if dev_vals:
            self._device_menu.set(dev_vals[0])

        # ── 路径导航 + 常用目录快捷按钮 ──
        nav = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=48)
        nav.pack(fill="x", padx=20, pady=4)
        nav.pack_propagate(False)

        self._back_btn = ctk.CTkButton(nav, text="\u2b05 " + t("fm.back"), width=80, height=32,
                                       corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT,
                                       text_color=ACCENT, hover_color=ACCENT_HOVER,
                                       font=ctk.CTkFont(size=13, family=FONT_UI),
                                       command=self._go_back)
        self._back_btn.pack(side="left", padx=12, pady=8)

        self._path_label = ctk.CTkLabel(nav, text=self._current_path,
                                        font=ctk.CTkFont(size=13, family=FONT_MONO),
                                        text_color=TEXT_PRIMARY)
        self._path_label.pack(side="left", padx=8)

        quick_frame = ctk.CTkFrame(nav, fg_color="transparent")
        quick_frame.pack(side="left", padx=8)
        for path, label in [('/sdcard/DCIM/Camera', '\U0001F4F7 ' + t('fm.camera')),
                             ('/sdcard/Pictures/Screenshots', '\U0001F4F8 ' + t('fm.screenshots'))]:
            ctk.CTkButton(quick_frame, text=label, width=56, height=28,
                          corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT,
                          text_color=ACCENT, hover_color=ACCENT_HOVER,
                          font=ctk.CTkFont(size=11, family=FONT_UI),
                          command=lambda p=path: self._jump_to(p)).pack(side='left', padx=3)

        ctk.CTkButton(nav, text="\u2b06 " + t("fm.upload"), width=90, height=32,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12, family=FONT_UI),
                      command=self._upload_file).pack(side="right", padx=12, pady=8)

        # ── 主体：左侧文件列表 + 右侧内容预览 ──
        body = ctk.CTkFrame(self._content, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=20, pady=(4, 8))

        # 左侧文件列表
        left = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))
        left.grid_rowconfigure(1, weight=0)
        left.grid_rowconfigure(2, weight=1)
        left.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(left, text=t("fm.file_list"),
                     font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).grid(row=0, column=0, sticky="w", padx=16, pady=(10, 4))

        # 表头
        header = ctk.CTkFrame(left, fg_color="transparent", height=30)
        header.grid(row=1, column=0, sticky="new", padx=12, pady=(0, 2))
        header.grid_columnconfigure(0, weight=1)
        header.grid_columnconfigure(1, weight=0)
        header.grid_columnconfigure(2, weight=0)
        header.grid_propagate(False)
        ctk.CTkLabel(header, text=t("fm.filename"), font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                     text_color=TEXT_SECONDARY).grid(row=0, column=0, sticky="w", padx=(36, 8))
        ctk.CTkLabel(header, text=t("fm.size"), font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                     text_color=TEXT_SECONDARY).grid(row=0, column=1, sticky="e", padx=8)
        ctk.CTkLabel(header, text=t("fm.date"), font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                     text_color=TEXT_SECONDARY).grid(row=0, column=2, sticky="w", padx=(8, 16))

        # 可滚动文件列表
        self._list_frame = ctk.CTkScrollableFrame(left, fg_color="transparent")
        self._list_frame.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 12))

        # 右侧内容预览
        right = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG, width=420)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)

        ctk.CTkLabel(right, text="\U0001F4C4  " + t("fm.preview"),
                     font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(anchor="w", padx=16, pady=(14, 6))

        self._preview_info = ctk.CTkLabel(right, text=t("fm.preview_hint"),
                                          font=ctk.CTkFont(size=12, family=FONT_UI),
                                          text_color=TEXT_SECONDARY)
        self._preview_info.pack(anchor="w", padx=16, pady=(0, 8))

        self._preview_text = ctk.CTkTextbox(right, fg_color=TERMINAL_BG,
                                            text_color="#C8D6E5",
                                            font=ctk.CTkFont(size=12, family=FONT_MONO))
        self._preview_text.pack(fill="both", expand=True, padx=16, pady=(0, 16))

        # ── 底部操作栏 ──
        bottom = ctk.CTkFrame(self._content, fg_color="transparent")
        bottom.pack(fill="x", padx=20, pady=(0, 16))
        ctk.CTkButton(bottom, text=t("fm.download"), width=130, height=36,
                      corner_radius=RADIUS_SM, fg_color=ACCENT, hover_color=ACCENT_END,
                      font=ctk.CTkFont(size=13, family=FONT_UI),
                      command=self._download_file).pack(side="left", padx=(0, 8))
        ctk.CTkButton(bottom, text=t("fm.refresh_dir"), width=100, height=36,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=13, family=FONT_UI),
                      command=lambda: self._load_dir(self._current_path)).pack(side="left")

        # 首次打开自动 adb root + remount，完成后加载目录
        self._auto_grant_root()

    def _auto_grant_root(self):
        """自动执行 adb root + remount，为新设备授予 root 权限，完成后加载目录"""
        serial = self._get_serial()
        if not serial:
            self._load_dir(self._current_path)
            return

        def task():
            # adb root 会重启 adbd，需要等待设备重新上线
            ok, msg = ADBManager.grant_root(serial)
            if ok:
                import time
                time.sleep(3)  # 等待 adbd 以 root 模式重启并重新上线
            # root 完成（或失败）后再加载目录
            self.after(0, lambda: self._load_dir(self._current_path))
        threading.Thread(target=task, daemon=True).start()

    def _get_serial(self):
        dev = self._device_menu.get()
        return dev.split(" (")[0] if dev != t("adb.no_device") else None

    def _jump_to(self, path):
        self._history = [path]
        self._load_dir(path)

    def _load_dir(self, path):
        self._current_path = path
        self._path_label.configure(text=path)
        serial = self._get_serial()
        if not serial:
            return
        self._clear_rows()

        def task():
            ok, data = ADBManager.list_files(serial, path)
            actual_path = path
            if ok and not data and path == "/sdcard":
                ok2, data2 = ADBManager.list_files(serial, "/storage/emulated/0")
                if ok2 and data2:
                    data = data2
                    actual_path = "/storage/emulated/0"
            self.after(0, lambda: self._on_files_loaded(ok, data, actual_path))

        threading.Thread(target=task, daemon=True).start()

    def _clear_rows(self):
        self._selected_row = None
        for row in self._rows:
            row["frame"].destroy()
        self._rows.clear()

    def _on_files_loaded(self, ok, data, actual_path=None):
        if not ok:
            messagebox.showerror(t("dlg.error"), str(data))
            return
        if actual_path and actual_path != self._current_path:
            self._current_path = actual_path
            self._history = [actual_path]
        self._path_label.configure(text=self._current_path)
        if not data:
            return

        dirs = sorted([f for f in data if f[1]], key=lambda x: x[0].lower())
        files = sorted([f for f in data if not f[1]], key=lambda x: x[0].lower())
        for name, is_dir, size, date in dirs:
            self._add_row(name, True, size, date)
        for name, is_dir, size, date in files:
            self._add_row(name, False, size, date)

    def _add_row(self, name, is_dir, size, date):
        icon = "\U0001F4C1" if is_dir else "\U0001F4C4"
        row = ctk.CTkFrame(self._list_frame, fg_color="transparent",
                           corner_radius=RADIUS_SM, height=38)
        row.pack(fill="x", pady=1)
        row.pack_propagate(False)
        row.grid_columnconfigure(0, weight=1)
        row.grid_columnconfigure(1, weight=0)
        row.grid_columnconfigure(2, weight=0)

        ctk.CTkLabel(row, text=icon, font=ctk.CTkFont(size=16), width=28).grid(row=0, column=0, sticky="w", padx=(8, 0))
        ctk.CTkLabel(row, text=name, font=ctk.CTkFont(size=13, family=FONT_UI),
                     text_color=TEXT_PRIMARY, anchor="w").grid(row=0, column=0, sticky="w", padx=(36, 8))
        ctk.CTkLabel(row, text=size, font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_SECONDARY).grid(row=0, column=1, sticky="e", padx=8)
        ctk.CTkLabel(row, text=date, font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_SECONDARY).grid(row=0, column=2, sticky="w", padx=(8, 16))

        info = {"frame": row, "name": name, "is_dir": is_dir}
        self._rows.append(info)

        for w in row.winfo_children():
            w.bind("<Button-1>", lambda e, r=info: self._select_row(r))
            w.bind("<Double-1>", lambda e, r=info: self._activate_row(r))
        row.bind("<Button-1>", lambda e, r=info: self._select_row(r))
        row.bind("<Double-1>", lambda e, r=info: self._activate_row(r))

    def _select_row(self, info):
        if self._selected_row:
            self._selected_row["frame"].configure(fg_color="transparent")
            for w in self._selected_row["frame"].winfo_children():
                if isinstance(w, ctk.CTkLabel):
                    w.configure(text_color=TEXT_PRIMARY if w.cget("text") not in ("\U0001F4C1", "\U0001F4C4") else TEXT_PRIMARY)
        self._selected_row = info
        info["frame"].configure(fg_color=ACCENT_LIGHT)
        if not info["is_dir"]:
            self._preview_file(info["name"])

    def _activate_row(self, info):
        if info["is_dir"]:
            new_path = posixpath.join(self._current_path, info["name"])
            self._history.append(new_path)
            self._load_dir(new_path)
        else:
            self._preview_file(info["name"])

    def _go_back(self):
        if len(self._history) > 1:
            self._history.pop()
            self._load_dir(self._history[-1])

    def _preview_file(self, name):
        ext = os.path.splitext(name)[1].lower()
        if ext not in TEXT_EXTS:
            self._preview_info.configure(text=f"{name}  ({t('fm.unsupported_format')})")
            self._preview_text.delete("0.0", "end")
            return

        serial = self._get_serial()
        if not serial:
            return
        remote = posixpath.join(self._current_path, name)
        self._preview_info.configure(text=t("fm.loading").format(n=name))

        def task():
            ok, content = ADBManager.run_command(serial, f"cat '{remote}'")
            if not ok:
                self.after(0, lambda: self._preview_info.configure(
                    text=t("fm.read_fail").format(m=str(content)[:60])))
                return
            truncated = len(content) > PREVIEW_LIMIT
            if truncated:
                content = content[:PREVIEW_LIMIT]
            self.after(0, lambda c=content, n=name, t=truncated:
                       self._show_preview(n, c, t))

        threading.Thread(target=task, daemon=True).start()

    def _show_preview(self, name, content, truncated):
        info = f"{name}  ({len(content)} {t('fm.chars')})"
        if truncated:
            info += f"  [{t('fm.preview_limit')}]"
        self._preview_info.configure(text=info)
        self._preview_text.delete("0.0", "end")
        self._preview_text.insert("0.0", content)

    def _download_file(self):
        if not self._selected_row:
            messagebox.showinfo(t("dlg.info"), t("fm.select_file_first"))
            return
        serial = self._get_serial()
        if not serial:
            return
        name = self._selected_row["name"]
        remote = posixpath.join(self._current_path, name)
        local = filedialog.asksaveasfilename(initialfile=name)
        if local:
            def task():
                ok, msg = ADBManager.pull_file(serial, remote, local)
                self.after(0, lambda: messagebox.showinfo("Result", msg if ok else t("fm.download_fail").format(m=msg)))
            threading.Thread(target=task, daemon=True).start()

    def _upload_file(self):
        serial = self._get_serial()
        if not serial:
            return
        local = filedialog.askopenfilename(title=t("fm.select_upload"))
        if local:
            remote = posixpath.join(self._current_path, os.path.basename(local))
            def task():
                ok, msg = ADBManager.push_file(serial, local, remote)
                self.after(0, lambda: (messagebox.showinfo("Result", t("fm.upload_ok") if ok else t("fm.upload_fail").format(m=msg)),
                                        self._load_dir(self._current_path)))
            threading.Thread(target=task, daemon=True).start()
