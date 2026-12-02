import customtkinter as ctk
import threading
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_LIGHT, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY, DIVIDER,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager
from lang import t


class SystemInfoDialog(BaseDialog):
    def __init__(self, master):
        super().__init__(master, title=t("sys.title"), geometry="800x650")

        self._devices = ADBManager.list_devices()

        # 顶部
        top = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=60)
        top.pack(fill="x", padx=20, pady=(16, 8))
        top.pack_propagate(False)
        ctk.CTkLabel(top, text="\U0001F4CA  " + t("sys.title"), font=ctk.CTkFont(size=18, weight="bold", family=FONT_UI),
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
        self._device_menu.pack(side="left", padx=16)
        if dev_vals:
            self._device_menu.set(dev_vals[0])

        ctk.CTkButton(top, text=t("sys.refresh"), width=100, height=36,
                      corner_radius=RADIUS_SM, fg_color=ACCENT, hover_color=ACCENT_END,
                      font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                      command=self._load_info).pack(side="left", padx=16)

        # 信息展示区
        self._scroll = ctk.CTkScrollableFrame(self._content, fg_color="transparent")
        self._scroll.pack(fill="both", expand=True, padx=20, pady=(8, 16))

        self._load_info()

    def _load_info(self):
        for w in self._scroll.winfo_children():
            w.destroy()
        serial = self._device_menu.get().split(" (")[0]
        if serial == t("dlg.no_device"):
            return

        ctk.CTkLabel(self._scroll, text=t("sys.reading"),
                     font=ctk.CTkFont(size=14, family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(pady=40)

        def task():
            sections = ADBManager.get_system_info(serial)
            self.after(0, lambda: self._show_info(sections))

        threading.Thread(target=task, daemon=True).start()

    def _show_info(self, sections):
        for w in self._scroll.winfo_children():
            w.destroy()

        for section_key, items in sections:
            card = ctk.CTkFrame(self._scroll, fg_color=CARD_BG, corner_radius=RADIUS_LG)
            card.pack(fill="x", pady=6)

            ctk.CTkLabel(card, text=f"  {t(section_key)}",
                         font=ctk.CTkFont(size=15, weight="bold", family=FONT_UI),
                         text_color=ACCENT).pack(anchor="w", padx=16, pady=(12, 4))

            for field_key, val in items:
                row = ctk.CTkFrame(card, fg_color="transparent")
                row.pack(fill="x", padx=16, pady=2)
                ctk.CTkLabel(row, text=t(field_key), width=120, anchor="w",
                             font=ctk.CTkFont(size=13, family=FONT_UI),
                             text_color=TEXT_SECONDARY).pack(side="left")
                # 多行值只显示第一行，避免布局错位
                display_val = str(val).splitlines()[0] if val else ""
                ctk.CTkLabel(row, text=display_val, anchor="w",
                             font=ctk.CTkFont(size=13, family=FONT_MONO),
                             text_color=TEXT_PRIMARY, wraplength=400,
                             justify="left").pack(side="left", fill="x", expand=True)
                ctk.CTkButton(row, text="复制", width=44, height=22,
                              corner_radius=RADIUS_SM, fg_color="transparent",
                              text_color=ACCENT, hover_color=ACCENT_LIGHT,
                              font=ctk.CTkFont(size=10),
                              command=lambda v=val: self._copy_text(v)
                              ).pack(side="right", padx=(2, 8))

            ctk.CTkFrame(card, fg_color=DIVIDER, height=1).pack(fill="x", padx=16, pady=(8, 12))

    def _copy_text(self, text):
        """Copy a single value to clipboard."""
        self.clipboard_clear()
        self.clipboard_append(str(text))
