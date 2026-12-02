import customtkinter as ctk
from config import TERMINAL_BG, GREEN, WHITE, FONT_MONO


class LogBar(ctk.CTkFrame):
    def __init__(self, master, lines=None):
        super().__init__(master, height=120, fg_color=TERMINAL_BG, corner_radius=0)
        # 注意：不在这里调用 pack/grid，由父容器管理
        self.pack_propagate(False)
        self._lines = lines or [
            ("[LOG] System initialized", GREEN),
            ("[INFO] Device connected: Pixel 8", "#8BE9FD"),
            ("[ADB] adb devices → 1 device online", WHITE),
        ]
        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=16, pady=12)
        for i, (txt, color) in enumerate(self._lines):
            ctk.CTkLabel(inner, text=txt, font=ctk.CTkFont(size=13, family=FONT_MONO),
                         text_color=color, anchor="w").pack(anchor="w", pady=2)
