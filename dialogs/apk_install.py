import customtkinter as ctk
from tkinter import messagebox, filedialog, StringVar
import os
import threading
from config import (
    BG_COLOR, CARD_BG, TERMINAL_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, RED, YELLOW,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO, DIVIDER
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager
from lang import t


class APKInstallDialog(BaseDialog):
    def __init__(self, master):
        super().__init__(master, title=t("apk.title"), geometry="720x700")

        self._apk_path = ""
        self._installing = False

        # 顶部标题
        header = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=60)
        header.pack(fill="x", padx=20, pady=(16, 8))
        header.pack_propagate(False)
        ctk.CTkLabel(header, text="\U0001F4E6  " + t("apk.title"), font=ctk.CTkFont(size=18, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left", padx=20)

        # APK 文件选择
        file_frame = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        file_frame.pack(fill="x", padx=20, pady=8)
        ctk.CTkLabel(file_frame, text=t("apk.file_path"), font=ctk.CTkFont(size=14, family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(anchor="w", padx=16, pady=(12, 4))
        path_row = ctk.CTkFrame(file_frame, fg_color="transparent")
        path_row.pack(fill="x", padx=16, pady=(0, 12))
        self._path_entry = ctk.CTkEntry(path_row, height=36, corner_radius=RADIUS_SM,
                                        font=ctk.CTkFont(size=13, family=FONT_MONO),
                                        placeholder_text=t("apk.placeholder"))
        self._path_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(path_row, text=t("apk.browse"), width=80, height=36,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=13, family=FONT_UI),
                      command=self._browse_apk).pack(side="right")

        # 内置 APK 快捷安装（连点器）
        builtin_row = ctk.CTkFrame(file_frame, fg_color="transparent")
        builtin_row.pack(fill="x", padx=16, pady=(0, 12))
        ctk.CTkLabel(builtin_row, text=t("apk.builtin"), font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_LIGHT).pack(side="left", padx=(0, 8))
        ctk.CTkButton(builtin_row, text="\U0001F446  " + t("apk.install_clicker"), height=32,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                      command=self._install_autoclicker).pack(side="left")

        # 安装选项
        opt_frame = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        opt_frame.pack(fill="x", padx=20, pady=8)
        ctk.CTkLabel(opt_frame, text=t("apk.options"), font=ctk.CTkFont(size=14, family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(anchor="w", padx=16, pady=(12, 4))

        # 单项标志选择
        self._flag_r = ctk.BooleanVar(value=True)
        self._flag_g = ctk.BooleanVar(value=True)
        self._flag_d = ctk.BooleanVar(value=True)
        self._flag_t = ctk.BooleanVar(value=False)

        flags_frame = ctk.CTkFrame(opt_frame, fg_color="transparent")
        flags_frame.pack(fill="x", padx=16, pady=(0, 4))
        flag_items = [
            (self._flag_r, "-r", t("apk.flag_r")),
            (self._flag_g, "-g", t("apk.flag_g")),
            (self._flag_d, "-d", t("apk.flag_d")),
            (self._flag_t, "-t", t("apk.flag_t")),
        ]
        for var, flag, desc in flag_items:
            ctk.CTkCheckBox(flags_frame, text=f"{flag}  {desc}",
                            variable=var,
                            font=ctk.CTkFont(size=13, family=FONT_UI),
                            text_color=TEXT_SECONDARY, fg_color=ACCENT,
                            hover_color=ACCENT_END).pack(anchor="w", pady=1)

        # 快捷预设
        preset_frame = ctk.CTkFrame(opt_frame, fg_color="transparent")
        preset_frame.pack(fill="x", padx=16, pady=(6, 4))
        ctk.CTkLabel(preset_frame, text=t("apk.preset_label"), font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_LIGHT).pack(anchor="w")
        btn_row = ctk.CTkFrame(preset_frame, fg_color="transparent")
        btn_row.pack(fill="x", pady=(2, 0))
        presets = [
            (t("apk.preset_std"),       [True,  True,  True,  False]),
            (t("apk.preset_debug"),     [True,  False, True,  True]),
            (t("apk.preset_all"),       [True,  True,  True,  True]),
            (t("apk.preset_none"),       [False, False, False, False]),
        ]
        for label, vals in presets:
            ctk.CTkButton(btn_row, text=label, width=90, height=28,
                          corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT,
                          text_color=ACCENT, hover_color=ACCENT_HOVER,
                          font=ctk.CTkFont(size=11, family=FONT_UI),
                          command=lambda v=vals: self._apply_preset(v)
                          ).pack(side="left", padx=4)

        # 命令预览
        self._cmd_preview = ctk.CTkLabel(opt_frame, text="adb install -r -g -d <apk>",
                                         font=ctk.CTkFont(size=11, family=FONT_MONO),
                                         text_color=TEXT_LIGHT)
        self._cmd_preview.pack(anchor="w", padx=16, pady=(4, 12))

        # 绑定变量变化以更新预览
        for var in [self._flag_r, self._flag_g, self._flag_d, self._flag_t]:
            var.trace_add("write", lambda *_: self._update_cmd_preview())

        # ── 分割线 ──
        ctk.CTkFrame(opt_frame, fg_color="#ECEEF2", height=1).pack(
            fill="x", padx=16, pady=(0, 8))

        # 设备选择（合并到安装选项卡片内）
        ctk.CTkLabel(opt_frame, text=t("apk.target_dev"), font=ctk.CTkFont(size=14, family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(anchor="w", padx=16, pady=(0, 6))
        self._device_var = StringVar(value="")
        self._device_cards_frame = ctk.CTkFrame(opt_frame, fg_color="transparent")
        self._device_cards_frame.pack(fill="x", padx=12, pady=(0, 12))
        self._device_cards: list[tuple[str, ctk.CTkFrame]] = []  # (serial, card_widget)
        self._selected_card: ctk.CTkFrame | None = None

        # 安装按钮
        btn_frame = ctk.CTkFrame(self._content, fg_color="transparent")
        btn_frame.pack(fill="x", padx=20, pady=8)
        self._install_btn = ctk.CTkButton(btn_frame, text=t("apk.start_install"), height=44,
                                          corner_radius=RADIUS_MD,
                                          fg_color=ACCENT, hover_color=ACCENT_END,
                                          font=ctk.CTkFont(size=15, weight="bold", family=FONT_UI),
                                          command=self._do_install)
        self._install_btn.pack(fill="x")

        # 日志输出
        log_frame = ctk.CTkFrame(self._content, fg_color=TERMINAL_BG, corner_radius=RADIUS_LG, height=120)
        log_frame.pack(fill="both", expand=True, padx=20, pady=(8, 16))
        log_frame.pack_propagate(False)
        self._log_text = ctk.CTkTextbox(log_frame, fg_color="transparent",
                                        text_color="#C8D6E5",
                                        font=ctk.CTkFont(size=12, family=FONT_MONO))
        self._log_text.pack(fill="both", expand=True, padx=12, pady=8)

        # 异步检测设备，避免阻塞 UI
        self.after(200, self._refresh_devices_async)

    def _browse_apk(self):
        path = filedialog.askopenfilename(
            title=t("apk.select_file"),
            filetypes=[("APK files", "*.apk"), ("All files", "*.*")]
        )
        if path:
            self._apk_path = path
            self._path_entry.delete(0, "end")
            self._path_entry.insert(0, path)

    def _install_autoclicker(self):
        """一键填入连点器 APK 路径，等待用户选择设备后手动点击安装"""
        apk = ADBManager.get_autoclicker_apk()
        if not apk or not os.path.isfile(apk):
            messagebox.showwarning(t("dlg.warning"), t("apk.no_autoclicker"))
            return
        self._apk_path = apk
        self._path_entry.delete(0, "end")
        self._path_entry.insert(0, apk)
        # 刷新设备列表，让用户选择目标设备
        self._refresh_devices_async()
        devices = ADBManager.list_devices()
        online = [d for d in devices if d['state'] == 'device']
        if not online:
            self._log(t("apk.no_device_log"), YELLOW)
        elif len(online) == 1:
            self._log(t("apk.selected_dev").format(s=online[0]['serial']), GREEN)
        else:
            self._log(t("apk.multiple_dev").format(n=len(online)), GREEN)

    def _refresh_devices_async(self):
        """后台线程检测设备，完成后回主线程渲染卡片"""
        def task():
            devices = ADBManager.list_devices()
            self.after(0, lambda: self._refresh_devices(devices))
        threading.Thread(target=task, daemon=True).start()

    def _refresh_devices(self, devices=None):
        # 清空旧卡片
        for _, card in self._device_cards:
            card.destroy()
        self._device_cards.clear()
        self._selected_card = None

        if devices is None:
            devices = ADBManager.list_devices()
        online = [d for d in devices if d.get('state') == 'device']
        if not online:
            empty = ctk.CTkFrame(self._device_cards_frame, fg_color="#F7F8FA",
                                 corner_radius=RADIUS_SM, height=44)
            empty.pack(fill="x", pady=2)
            empty.pack_propagate(False)
            ctk.CTkLabel(empty, text="\U0001F50C  " + t("adb.no_device"),
                         font=ctk.CTkFont(size=13, family=FONT_UI),
                         text_color=TEXT_LIGHT).pack(expand=True)
            self._device_var.set("")
            return

        for dev in online:
            serial = dev['serial']
            name = dev.get('build_name') or dev.get('model', '')
            label = f"{serial} ({name})"
            self._add_device_card(serial, label)

        # 默认选中第一台
        if self._device_cards:
            self._select_device(self._device_cards[0][0])

    def _add_device_card(self, serial, label):
        """创建一个设备选择卡片"""
        card = ctk.CTkFrame(self._device_cards_frame, fg_color="#F7F8FA",
                            corner_radius=RADIUS_SM, height=44, cursor="hand2")
        card.pack(fill="x", pady=2)
        card.pack_propagate(False)

        # 左侧状态指示点
        indicator = ctk.CTkLabel(card, text="\u25CF", width=18,
                                font=ctk.CTkFont(size=10), text_color="#C0C4CC")
        indicator.pack(side="left", padx=(12, 4))

        # 设备图标
        icon_lbl = ctk.CTkLabel(card, text="\U0001F4F1", width=24,
                                font=ctk.CTkFont(size=14))
        icon_lbl.pack(side="left", padx=(0, 6))

        # 设备信息（名称 + 序列号）
        info_frame = ctk.CTkFrame(card, fg_color="transparent")
        info_frame.pack(side="left", fill="x", expand=True, padx=(0, 8))
        name = label.split(" (")[1].rstrip(")") if " (" in label else label
        ctk.CTkLabel(info_frame, text=name,
                     font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY, anchor="w").pack(anchor="w")
        ctk.CTkLabel(info_frame, text=serial,
                     font=ctk.CTkFont(size=10, family=FONT_UI),
                     text_color=TEXT_LIGHT, anchor="w").pack(anchor="w")

        # 绑定点击
        def _on_click(e=None, s=serial):
            self._select_device(s)
        for w in (card, indicator, icon_lbl, info_frame):
            w.bind("<Button-1>", _on_click)
            w.configure(cursor="hand2")
        for child in info_frame.winfo_children():
            child.bind("<Button-1>", _on_click)
            child.configure(cursor="hand2")

        self._device_cards.append((serial, card))

    def _select_device(self, serial):
        """选中指定设备卡片"""
        self._device_var.set(serial)
        for s, card in self._device_cards:
            if s == serial:
                card.configure(fg_color=ACCENT_LIGHT)
                for child in card.winfo_children():
                    if isinstance(child, ctk.CTkLabel) and child.cget("text") == "\u25CF":
                        child.configure(text_color=ACCENT)
                self._selected_card = card
            else:
                card.configure(fg_color="#F7F8FA")
                for child in card.winfo_children():
                    if isinstance(child, ctk.CTkLabel) and child.cget("text") == "\u25CF":
                        child.configure(text_color="#C0C4CC")

    def _log(self, msg, color="#C8D6E5"):
        self._log_text.configure(text_color=color)
        self._log_text.insert("end", f"{msg}\n")
        self._log_text.see("end")

    def _apply_preset(self, vals):
        """应用快捷预设 [r, g, d, t]"""
        self._flag_r.set(vals[0])
        self._flag_g.set(vals[1])
        self._flag_d.set(vals[2])
        self._flag_t.set(vals[3])

    def _get_flags(self):
        """获取当前选中的安装标志"""
        flags = []
        if self._flag_r.get():
            flags.append("-r")
        if self._flag_g.get():
            flags.append("-g")
        if self._flag_d.get():
            flags.append("-d")
        if self._flag_t.get():
            flags.append("-t")
        return flags

    def _update_cmd_preview(self):
        flags = self._get_flags()
        flag_str = " ".join(flags) if flags else ""
        cmd = f"adb install {flag_str} <apk>".replace("  ", " ")
        self._cmd_preview.configure(text=cmd)

    def _do_install(self):
        if self._installing:
            return
        apk = self._path_entry.get().strip()
        if not apk:
            messagebox.showwarning(t("dlg.warning"), t("apk.enter_path"), parent=self)
            return
        if not os.path.exists(apk):
            messagebox.showwarning(t("dlg.warning"), t("apk.file_not_exist").format(f=apk), parent=self)
            return
        if os.path.isdir(apk):
            messagebox.showwarning(t("dlg.warning"), t("apk.is_dir").format(f=apk), parent=self)
            return
        serial = self._device_var.get()
        if not serial:
            messagebox.showwarning(t("dlg.warning"), t("apk.select_dev"))
            return
        flags = self._get_flags()
        self._installing = True
        self._install_btn.configure(state="disabled", text=t("apk.installing"))
        self._log(f"[{serial}] {t('apk.log_install').format(f=os.path.basename(apk))}", GREEN)
        if flags:
            self._log(f"  {t('apk.log_flags').format(f=' '.join(flags))}", YELLOW)

        def task():
            ok, msg = ADBManager.install_apk(serial, apk, flags=flags)
            self.after(0, lambda: self._on_install_done(ok, msg, serial))

        threading.Thread(target=task, daemon=True).start()

    def _on_install_done(self, ok, msg, serial):
        self._installing = False
        self._install_btn.configure(state="normal", text=t("apk.start_install"))
        apk_name = os.path.basename(self._path_entry.get().strip())
        if ok:
            self._log(f"[{serial}] \u2705 {msg}", GREEN)
            messagebox.showinfo(t("apk.done_title"),
                                t("apk.done_msg").format(f=apk_name, s=serial),
                                parent=self)
        else:
            self._log(f"[{serial}] \u274c {msg}", RED)
            messagebox.showerror(t("apk.fail_title"),
                                 f"{apk_name}\n\n{msg}",
                                 parent=self)
