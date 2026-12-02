import customtkinter as ctk
from tkinter import messagebox, filedialog
import os
import datetime
import threading
import shutil
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, ACCENT_END,
    TEXT_PRIMARY, RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager


class ScreenshotDialog(BaseDialog):
    def __init__(self, master):
        super().__init__(master, title="屏幕截图", geometry="800x600")

        self._devices = ADBManager.list_devices()
        self._photo_ref = None
        self._save_path = None

        # 设备选择
        top = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=60)
        top.pack(fill="x", padx=20, pady=(16, 8))
        top.pack_propagate(False)
        ctk.CTkLabel(top, text="\U0001F4F8  屏幕截图", font=ctk.CTkFont(size=18, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left", padx=20)

        dev_vals = [f"{d['serial']} ({d.get('build_name') or d.get('model', '')})" for d in self._devices] if self._devices else ["无设备"]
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

        ctk.CTkButton(top, text="截取屏幕", width=100, height=36,
                      corner_radius=RADIUS_SM, fg_color=ACCENT, hover_color=ACCENT_END,
                      font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                      command=self._take_screenshot).pack(side="left", padx=16)

        ctk.CTkButton(top, text="保存图片", width=100, height=36,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=13, family=FONT_UI),
                      command=self._save_image).pack(side="left", padx=8)

        # 图片显示区
        self._preview = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        self._preview.pack(fill="both", expand=True, padx=20, pady=(8, 16))
        self._preview_label = ctk.CTkLabel(self._preview, text="点击“截取屏幕”开始",
                                           font=ctk.CTkFont(size=16, family=FONT_UI),
                                           text_color=TEXT_PRIMARY)
        self._preview_label.pack(expand=True)

    def _take_screenshot(self):
        dev = self._device_menu.get()
        if dev == "无设备":
            return
        serial = dev.split(" (")[0]
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        save_path = os.path.join(os.path.expanduser("~"), f"screenshot_{serial}_{ts}.png")

        def task():
            ok, msg = ADBManager.screenshot(serial, save_path)
            self.after(0, lambda: self._on_screenshot_done(ok, msg, save_path))

        threading.Thread(target=task, daemon=True).start()
        self._preview_label.configure(text="截图中...")

    def _on_screenshot_done(self, ok, msg, save_path):
        if ok:
            try:
                from PIL import Image, ImageTk
                img = Image.open(save_path)
                pw = self._preview.winfo_width() - 20
                ph = self._preview.winfo_height() - 20
                ratio = min(pw / img.width, ph / img.height, 1.0)
                nw, nh = int(img.width * ratio), int(img.height * ratio)
                img = img.resize((nw, nh), Image.Resampling.LANCZOS)
                self._photo_ref = ImageTk.PhotoImage(img)
                self._preview_label.configure(image=self._photo_ref, text="")
                self._save_path = save_path
            except ImportError:
                self._preview_label.configure(text=f"截图已保存:\n{save_path}")
                self._save_path = save_path
            except Exception as e:
                self._preview_label.configure(text=f"显示失败: {e}\n已保存: {save_path}")
                self._save_path = save_path
        else:
            self._preview_label.configure(text=f"截图失败: {msg}")

    def _save_image(self):
        if not self._save_path:
            messagebox.showinfo("提示", "请先截图")
            return
        path = filedialog.asksaveasfilename(
            title="保存截图", defaultextension=".png",
            filetypes=[("PNG files", "*.png"), ("All files", "*.*")]
        )
        if path:
            shutil.copy2(self._save_path, path)
            messagebox.showinfo("提示", f"已保存到: {path}")
