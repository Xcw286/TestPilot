import customtkinter as ctk

# ─── 全局主题配置 ──────────────────────────────────────────────
ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

# 优化：减少UI更新频率以提高性能
try:
    # 设置Tkinter更新间隔
    import tkinter
    # 禁用不必要的重绘
except Exception:
    pass

# 色彩规范
BG_COLOR       = "#F7F8FA"   # 页面背景
SIDEBAR_BG     = "#FAFBFF"   # 侧边栏背景
CARD_BG        = "#FFFFFF"   # 卡片/面板背景
ACCENT         = "#4F6BFF"   # 主色(渐变起始)
ACCENT_END     = "#9D6BFF"   # 主色(渐变终止)
ACCENT_LIGHT   = "#EEF0FF"   # 主色浅底
ACCENT_HOVER   = "#DCE2FF"   # 浅底按钮悬停色(蓝字仍可读)
SIDEBAR_ACTIVE = "#4F6BFF"   # 侧边栏选中背景
TEXT_PRIMARY   = "#1D2129"   # 一级文字
TEXT_SECONDARY = "#4E5969"   # 二级文字
TEXT_LIGHT     = "#86909C"   # 辅助文字
DIVIDER        = "#E5E6EB"   # 分割线
TERMINAL_BG    = "#1A1D21"   # 终端背景
RED            = "#F53F3F"   # 错误色
GREEN          = "#2ECC71"   # 成功色
BLUE           = "#3B82F6"   # 信息色
YELLOW         = "#F59E0B"   # 辅助警告
ORANGE         = "#FF7D00"   # 警告色

LOGO_COLORS    = ("#FF7D00", "#2ECC71")  # 双色 Logo 点

# 圆角体系
RADIUS_SM = 4    # 小控件(按钮、输入框)
RADIUS_MD = 8    # 卡片、下拉框
RADIUS_LG = 12   # 面板、弹窗、终端
RADIUS_XL = 16   # 页面大容器

# 字体体系
FONT_UI   = "Times New Roman"  # UI 字体
FONT_MONO = "Times New Roman"  # 终端等宽字体

_font_cache = {}

_orig_CTkFont = ctk.CTkFont

class _CachedFont(_orig_CTkFont):
    def __init__(self, *args, **kwargs):
        if "family" not in kwargs:
            kwargs["family"] = "Times New Roman"
        key = (kwargs.get("size", 13), kwargs.get("weight", "normal"),
               kwargs.get("family", "Times New Roman"),
               kwargs.get("slant", "roman"))
        cached = _font_cache.get(key)
        if cached is not None:
            self.__dict__.update(cached.__dict__)
            return
        super().__init__(*args, **kwargs)
        _font_cache[key] = self

ctk.CTkFont = _CachedFont

# 日志栏白色
WHITE = "#E0E0E0"
