"""Antivirus Trust Guide Dialog - Help users add TestPilot to whitelist"""
import customtkinter as ctk
import os
import json
import datetime
from dialogs.base_dialog import BaseDialog
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_END, ACCENT_LIGHT, ACCENT_HOVER,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, DIVIDER,
    FONT_UI, RADIUS_SM, RADIUS_MD, RADIUS_LG
)
from lang import t


# 弹窗内独立翻译（不影响主程序）
_TR = {
    "zh": {
        "title": "添加信任指南",
        "subtitle": "如何将 TestPilot 添加到杀毒软件白名单",
        "why": "为什么会被拦截？",
        "why_desc": "TestPilot 使用 PyInstaller 打包，未签名的程序可能被杀毒软件误报。添加信任后即可正常使用。",
        "win_defender": "Windows Defender",
        "win_defender_steps": [
            "1. 打开 Windows 安全中心",
            "2. 点击「病毒和威胁防护」",
            "3. 点击「管理设置」",
            "4. 滚动到「排除项」，点击「添加或删除排除项」",
            "5. 点击「添加排除项」→ 选择「文件夹」",
            "6. 选择 TestPilot 所在的文件夹",
        ],
        "other_av": "其他杀毒软件（如 360、火绒等）",
        "other_av_steps": [
            "1. 打开杀毒软件主界面",
            "2. 选择「设置」或「选项」",
            "3. 找到「白名单」或「信任区」",
            "4. 添加 TestPilot.exe 或整个文件夹",
            "5. 保存设置并重启杀毒软件",
        ],
        "tips": "注意事项",
        "tips_desc": "• 添加信任后，杀毒软件不会再拦截 TestPilot\n• 建议添加整个文件夹，而非单独 exe 文件\n• 如仍有问题，请联系开发者获取帮助",
        "dont_show": "下次不再显示",
        "close": "我知道了",
        "lang_btn": "English",
    },
    "en": {
        "title": "How to Add Trust",
        "subtitle": "Add TestPilot to Antivirus Whitelist",
        "why": "Why is it blocked?",
        "why_desc": "TestPilot is packaged with PyInstaller. Unsigned executables may be flagged by antivirus software. Adding trust will resolve this.",
        "win_defender": "Windows Defender",
        "win_defender_steps": [
            "1. Open Windows Security",
            "2. Click 'Virus & threat protection'",
            "3. Click 'Manage settings'",
            "4. Scroll to 'Exclusions', click 'Add or remove exclusions'",
            "5. Click 'Add an exclusion' → Select 'Folder'",
            "6. Select the TestPilot folder",
        ],
        "other_av": "Other Antivirus (360, Huorong, etc.)",
        "other_av_steps": [
            "1. Open your antivirus software",
            "2. Go to 'Settings' or 'Options'",
            "3. Find 'Whitelist' or 'Trust Zone'",
            "4. Add TestPilot.exe or the entire folder",
            "5. Save settings and restart the antivirus",
        ],
        "tips": "Important Notes",
        "tips_desc": "• After adding trust, antivirus will no longer block TestPilot\n• It's recommended to add the entire folder, not just the exe\n• If issues persist, contact the developer for assistance",
        "dont_show": "Don't show again",
        "close": "Got it",
        "lang_btn": "中文",
    },
}


class AntivirusTrustDialog(BaseDialog):
    """Antivirus Trust Guide Dialog with independent language switch"""

    _SEL_BG = ACCENT_LIGHT
    _HOVER_BG = "#F0F2F5"

    def __init__(self, master):
        self._lang = "zh"  # 弹窗内独立语言，不影响主程序
        super().__init__(master, title=_TR["zh"]["title"], geometry="800x600")
        self.configure(fg_color=BG_COLOR)
        self._dont_show_var = ctk.BooleanVar(value=False)

        # 存储需要更新的控件引用
        self._widgets = {}

        self._build_ui()

    def _build_ui(self):
        """构建界面"""
        # 清除旧内容
        for widget in self._content.winfo_children():
            widget.destroy()

        tr = _TR[self._lang]

        # Main container
        main = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        main.pack(fill="both", expand=True, padx=24, pady=24)

        # Header
        header = ctk.CTkFrame(main, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(20, 10))

        self._widgets["subtitle"] = ctk.CTkLabel(header, text=tr["subtitle"],
                     font=ctk.CTkFont(size=14, family=FONT_UI),
                     text_color=TEXT_SECONDARY, anchor="w")
        self._widgets["subtitle"].pack(fill="x")

        # Divider
        ctk.CTkFrame(main, fg_color=DIVIDER, height=1).pack(fill="x", padx=20, pady=(10, 15))

        # Scrollable content
        scroll = ctk.CTkScrollableFrame(main, fg_color="transparent",
                                        scrollbar_button_color=DIVIDER,
                                        scrollbar_button_hover_color=TEXT_LIGHT)
        scroll.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        # Why section
        self._build_section(scroll, tr["why"], tr["why_desc"])

        # Windows Defender section
        self._build_steps_section(scroll, tr["win_defender"], tr["win_defender_steps"])

        # Other antivirus section
        self._build_steps_section(scroll, tr["other_av"], tr["other_av_steps"])

        # Tips section
        self._build_section(scroll, tr["tips"], tr["tips_desc"])

        # Footer
        footer = ctk.CTkFrame(main, fg_color="transparent")
        footer.pack(fill="x", padx=20, pady=(10, 20))

        # Language switch button (left side)
        self._widgets["lang_btn"] = ctk.CTkButton(footer, text=tr["lang_btn"], width=80, height=30,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12, family=FONT_UI),
                      command=self._toggle_lang)
        self._widgets["lang_btn"].pack(side="left", padx=(0, 10))

        # Don't show again checkbox
        self._widgets["dont_show"] = ctk.CTkCheckBox(footer, text=tr["dont_show"],
                        variable=self._dont_show_var,
                        font=ctk.CTkFont(size=12, family=FONT_UI),
                        text_color=TEXT_SECONDARY,
                        fg_color=ACCENT, hover_color=ACCENT_HOVER)
        self._widgets["dont_show"].pack(side="left")

        # Close button
        self._widgets["close_btn"] = ctk.CTkButton(footer, text=tr["close"], width=120, height=36,
                      corner_radius=RADIUS_SM, fg_color=ACCENT, hover_color=ACCENT_END,
                      font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                      command=self._on_close)
        self._widgets["close_btn"].pack(side="right")

    def _build_section(self, parent, title, content):
        """Build a section with title and content"""
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", padx=10, pady=(12, 5))

        ctk.CTkLabel(frame, text=title,
                     font=ctk.CTkFont(size=15, weight="bold", family=FONT_UI),
                     text_color=ACCENT, anchor="w").pack(fill="x", pady=(0, 6))

        ctk.CTkLabel(frame, text=content,
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_SECONDARY, anchor="w",
                     justify="left").pack(fill="x")

    def _build_steps_section(self, parent, title, steps):
        """Build a section with title and numbered steps"""
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", padx=10, pady=(12, 5))

        ctk.CTkLabel(frame, text=title,
                     font=ctk.CTkFont(size=15, weight="bold", family=FONT_UI),
                     text_color=ACCENT, anchor="w").pack(fill="x", pady=(0, 6))

        # Steps container with accent background
        steps_frame = ctk.CTkFrame(frame, fg_color=ACCENT_LIGHT, corner_radius=RADIUS_SM)
        steps_frame.pack(fill="x", pady=(0, 4))

        for step in steps:
            ctk.CTkLabel(steps_frame, text=step,
                         font=ctk.CTkFont(size=12, family=FONT_UI),
                         text_color=TEXT_PRIMARY, anchor="w",
                         justify="left").pack(fill="x", padx=12, pady=4)

    def _toggle_lang(self):
        """切换弹窗语言（不影响主程序）"""
        self._lang = "en" if self._lang == "zh" else "zh"
        # 重建界面
        self._build_ui()
        # 更新窗口标题
        self.title(_TR[self._lang]["title"])

    def _on_close(self):
        """Close dialog and save preference if checked"""
        if self._dont_show_var.get():
            config_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'user_config.json')
            cfg = {}
            try:
                if os.path.exists(config_path):
                    with open(config_path, 'r', encoding='utf-8') as f:
                        cfg = json.load(f)
            except Exception:
                pass
            cfg['hide_trust_guide'] = datetime.date.today().isoformat()
            try:
                with open(config_path, 'w', encoding='utf-8') as f:
                    json.dump(cfg, f, indent=2, ensure_ascii=False)
            except Exception:
                pass
        self.destroy()
