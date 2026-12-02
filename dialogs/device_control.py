import customtkinter as ctk
import threading
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, RED,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager


class DeviceControlDialog(BaseDialog):
    def __init__(self, master):
        super().__init__(master, title="设备控制", geometry="600x480")

        self._devices = ADBManager.list_devices()

        # 顶部
        top = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=60)
        top.pack(fill="x", padx=20, pady=(16, 8))
        top.pack_propagate(False)
        ctk.CTkLabel(top, text="\U0001F3AE  设备控制", font=ctk.CTkFont(size=18, weight="bold", family=FONT_UI),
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

        # 投屏控制
        screen_card = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        screen_card.pack(fill="x", padx=20, pady=8)
        ctk.CTkLabel(screen_card, text="屏幕镜像 (scrcpy)",
                     font=ctk.CTkFont(size=15, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(anchor="w", padx=16, pady=(12, 4))
        ctk.CTkLabel(screen_card, text="启动 scrcpy 进行屏幕投屏和实时控制",
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_LIGHT).pack(anchor="w", padx=16, pady=(0, 8))
        ctk.CTkButton(screen_card, text="\U0001F5A5  启动投屏", height=40,
                      corner_radius=RADIUS_SM, fg_color=ACCENT, hover_color=ACCENT_END,
                      font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                      command=self._start_mirror).pack(padx=16, pady=(0, 12), fill="x")

        # 快捷操作
        ops_card = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        ops_card.pack(fill="x", padx=20, pady=8)
        ctk.CTkLabel(ops_card, text="快捷操作",
                     font=ctk.CTkFont(size=15, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(anchor="w", padx=16, pady=(12, 8))

        ops = [
            ("返回主页", "input keyevent 3"),
            ("返回上级", "input keyevent 4"),
            ("打开最近任务", "input keyevent 187"),
            ("电源键", "input keyevent 26"),
            ("音量+", "input keyevent 24"),
            ("音量-", "input keyevent 25"),
            ("重启设备", "reboot"),
        ]
        grid = ctk.CTkFrame(ops_card, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=(0, 12))
        for i, (label, cmd) in enumerate(ops):
            r, c = divmod(i, 3)
            ctk.CTkButton(grid, text=label, width=150, height=36,
                          corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                          hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=13, family=FONT_UI),
                          command=lambda s=cmd: self._run_op(s)
                          ).grid(row=r, column=c, padx=6, pady=6, sticky="ew")
        grid.grid_columnconfigure((0, 1, 2), weight=1)

        # 状态栏
        self._status = ctk.CTkLabel(self._content, text="", font=ctk.CTkFont(size=12, family=FONT_UI),
                                    text_color=TEXT_LIGHT)
        self._status.pack(pady=8)

    def _get_serial(self):
        dev = self._device_menu.get()
        return dev.split(" (")[0] if dev != "无设备" else None

    def _start_mirror(self):
        serial = self._get_serial()
        if not serial:
            return
        ok, msg = ADBManager.start_scrcpy(serial)
        self._status.configure(text=msg, text_color=GREEN if ok else RED)

    def _run_op(self, cmd):
        serial = self._get_serial()
        if not serial:
            return
        def task():
            ok, msg = ADBManager.run_command(serial, cmd)
            self.after(0, lambda: self._status.configure(
                text=f"{'\u2705' if ok else '\u274c'} {cmd}",
                text_color=GREEN if ok else RED))
        threading.Thread(target=task, daemon=True).start()
