import customtkinter as ctk
from config import (
    SIDEBAR_BG, SIDEBAR_ACTIVE, TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT,
    ACCENT_LIGHT, ACCENT_HOVER, RADIUS_MD, RADIUS_SM, FONT_UI
)
from lang import t, get_lang, set_lang


# ── 流体云动画：颜色插值 + 缓动 ──
def _hex_to_rgb(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))


def _rgb_to_hex(r, g, b):
    return f"#{int(r):02x}{int(g):02x}{int(b):02x}"


def _lerp_color(c1, c2, t):
    """线性插值两个颜色，t ∈ [0, 1]。支持"transparent"作为透明色"""
    # 处理transparent为完全透明（使用白色作为base）
    if c1 == "transparent":
        r1, g1, b1 = 255, 255, 255  # transparent视为白色
    else:
        h = c1.lstrip("#")
        r1, g1, b1 = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    
    if c2 == "transparent":
        r2, g2, b2 = 255, 255, 255  # transparent视为白色
    else:
        h = c2.lstrip("#")
        r2, g2, b2 = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    
    return _rgb_to_hex(
        int(r1 + (r2 - r1) * t),
        int(g1 + (g2 - g1) * t),
        int(b1 + (b2 - b1) * t),
    )


def _ease_out_cubic(t):
    """缓出三次方：先快后慢，有弹性感"""
    return 1 - (1 - t) ** 3


# 动画参数 - 优化性能：减少帧数但保持流畅
_ANIM_FRAMES = 6        # 从8帧减少到6帧，提高性能
_ANIM_DELAY = 10        # 从16ms减少到10ms，更快响应
_PRESS_COLOR = "#D8DDFF"  # 按下时的颜色


# 页面内部 key → t() 翻译 key 映射
_PAGE_KEYS = [
    ("workspace",  "nav.workspace"),
    ("flash",      "nav.flash"),
    ("log",        "nav.log"),
    ("manual",     "nav.manual"),
    ("extended",   "nav.extended"),
]

_NAV_ICONS = {
    "workspace": "🏠",
    "flash":     "⚡",
    "log":       "📄",
    "manual":    "📸",
    "extended":  "🔧",
}


class Sidebar(ctk.CTkFrame):
    def __init__(self, master, switch_page_callback):
        super().__init__(master, width=240, fg_color=SIDEBAR_BG, corner_radius=0)
        self.grid_propagate(False)
        self._switch = switch_page_callback
        self._active = None
        self._buttons = []
        self._anim_tasks = {}    # page_id → after_id，防止动画冲突

        # ── 导航项 ──
        for i, (page_id, label_key) in enumerate(_PAGE_KEYS):
            icon = _NAV_ICONS[page_id]
            label = t(label_key)
            row = ctk.CTkFrame(self, fg_color="transparent",
                               corner_radius=RADIUS_MD, height=48, cursor="hand2")
            row.pack(fill="x", padx=12, pady=(16, 4) if i == 0 else 4)
            row.pack_propagate(False)

            # 图标和文字在同一行，使用固定宽度确保对齐
            icon_lbl = ctk.CTkLabel(row, text=icon, width=32,
                                    font=ctk.CTkFont(size=20, family="Times New Roman"),
                                    anchor="w")
            icon_lbl.pack(side="left", padx=(16, 8), pady=0)
            text_lbl = ctk.CTkLabel(row, text=label,
                                    font=ctk.CTkFont(size=16, weight="bold", family="Times New Roman"),
                                    text_color=TEXT_SECONDARY, anchor="w",
                                    width=140)
            text_lbl.pack(side="left", padx=0, pady=0)

            # 点击与悬停
            for w in (row, icon_lbl, text_lbl):
                w.bind("<Button-1>", lambda e, p=page_id: self._on_click(p))
                w.bind("<ButtonRelease-1>", lambda e, p=page_id: self._on_release(p))
            row.bind("<Enter>", lambda e, r=row, t_lbl=text_lbl, p=page_id: self._on_hover(r, t_lbl, p, True))
            row.bind("<Leave>", lambda e, r=row, t_lbl=text_lbl, p=page_id: self._on_hover(r, t_lbl, p, False))

            self._buttons.append((row, text_lbl, icon_lbl, page_id, label_key))

        # ── 语言切换按钮 ──
        self._lang_btn = ctk.CTkButton(
            self, text=t("sidebar.lang"), width=100, height=30,
            corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=TEXT_SECONDARY,
            hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=12, family=FONT_UI),
            command=self._toggle_lang
        )
        self._lang_btn.pack(side="bottom", padx=16, pady=(0, 8))

        # ── 设置按钮 ──
        self._settings_btn = ctk.CTkButton(
            self, text=t("sidebar.settings"), width=100, height=30,
            corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=TEXT_SECONDARY,
            hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12, family=FONT_UI),
            command=self._open_settings
        )
        self._settings_btn.pack(side="bottom", padx=16, pady=(0, 8))

        self.pack_propagate(False)

        # 默认激活第一个
        self._set_active_visual("workspace")

    # ────────── 流体云动画 ──────────

    def _cancel_anim(self, page_id):
        """取消该按钮正在进行的动画"""
        if page_id in self._anim_tasks:
            try:
                self.after_cancel(self._anim_tasks[page_id])
            except Exception:
                pass
            del self._anim_tasks[page_id]

    def _animate_color(self, row, text_lbl, start_color, end_color, page_id, callback=None):
        """流体云动画：从 start_color 平滑过渡到 end_color"""
        self._cancel_anim(page_id)
        self._anim_count = getattr(self, "_anim_count", 0) + 1

        def _step(frame):
            progress = frame / _ANIM_FRAMES
            eased = _ease_out_cubic(progress)
            color = _lerp_color(start_color, end_color, eased)
            try:
                row.configure(fg_color=color)
            except Exception:
                return
            if frame < _ANIM_FRAMES:
                self._anim_tasks[page_id] = self.after(
                    _ANIM_DELAY, lambda: _step(frame + 1))
            else:
                self._anim_tasks.pop(page_id, None)
                if callback:
                    callback()

        _step(0)

    # ────────── 事件处理 ──────────

    def _on_click(self, page_id):
        """按下：立即变色 + 触发切换"""
        for row, text_lbl, icon_lbl, pid, _ in self._buttons:
            if pid == page_id:
                # 按下瞬间：流体云按下色
                self._animate_color(row, text_lbl, _PRESS_COLOR, _PRESS_COLOR, page_id)
                break
        self._set_active_visual(page_id)
        self._switch(page_id)

    def _on_release(self, page_id):
        """释放：动画恢复"""
        if self._active == page_id:
            # 当前激活项：释放后动画到iOS选中色
            for row, text_lbl, icon_lbl, pid, _ in self._buttons:
                if pid == page_id:
                    self._animate_color(row, text_lbl, _PRESS_COLOR, "#E8EEFF", page_id)
                    break
        else:
            # 非激活项：释放后动画到透明
            for row, text_lbl, icon_lbl, pid, _ in self._buttons:
                if pid == page_id:
                    self._animate_color(row, text_lbl, _PRESS_COLOR, "transparent", page_id)
                    break

    def _on_hover(self, row, text_lbl, page_id, entering):
        """悬停：非激活项有柔和高亮"""
        if page_id == self._active:
            return  # 激活项不动
        self._cancel_anim(page_id)
        if entering:
            self._animate_color(row, text_lbl, "transparent", ACCENT_HOVER, page_id)
        else:
            self._animate_color(row, text_lbl, ACCENT_HOVER, "transparent", page_id)

    def _set_active_visual(self, page_id):
        """设置激活态视觉 - iOS风格：浅色背景 + 深色文字"""
        self._active = page_id
        for row, text_lbl, icon_lbl, pid, _ in self._buttons:
            self._cancel_anim(pid)
            if pid == page_id:
                # iOS风格选中效果：浅蓝背景 + 深色文字
                row.configure(fg_color="#E8EEFF", corner_radius=RADIUS_MD)
                text_lbl.configure(text_color="#1D2129")
                icon_lbl.configure(text_color="#4F6BFF")
            else:
                row.configure(fg_color="transparent", corner_radius=RADIUS_MD)
                text_lbl.configure(text_color=TEXT_SECONDARY)
                icon_lbl.configure(text_color=TEXT_SECONDARY)

    # ────────── 语言切换 ──────────

    def _toggle_lang(self):
        new_lang = "en" if get_lang() == "zh" else "zh"
        set_lang(new_lang)
        for row, text_lbl, icon_lbl, page_id, label_key in self._buttons:
            text_lbl.configure(text=t(label_key))
        self._lang_btn.configure(text=t("sidebar.lang"))
        self._settings_btn.configure(text=t("sidebar.settings"))
        if hasattr(self, '_switch') and self._switch:
            self._switch(self._active, force=True)

    # ────────── 设置 ──────────

    def _open_settings(self):
        from dialogs.settings_dialog import SettingsDialog
        SettingsDialog(self.winfo_toplevel())

    # ────────── 信任帮助 ──────────

    def open_trust_guide(self):
        """公开方法：供外部调用打开信任指南"""
        from dialogs.antivirus_trust import AntivirusTrustDialog
        AntivirusTrustDialog(self.winfo_toplevel())
