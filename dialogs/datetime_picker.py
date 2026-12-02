"""
日期时间选择器弹窗 — 简洁版：日期导航 + 时间 Spinbox
用法:
    picker = DateTimePickerDialog(parent, initial=datetime.datetime.now())
    parent.wait_window(picker)
    if picker.result:  # datetime or None
        ...
"""
import customtkinter as ctk
import calendar
import datetime
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER,
    TEXT_PRIMARY, TEXT_SECONDARY, RED, RADIUS_MD, RADIUS_SM, FONT_UI
)


class DateTimePickerDialog(ctk.CTkToplevel):
    """弹出式日期时间选择器 — 返回用户选定的 datetime"""

    def __init__(self, master, initial=None):
        super().__init__(master)
        self.title("选择日期时间")
        self.configure(fg_color=BG_COLOR)
        self.resizable(False, False)
        self.result = None

        if initial is None:
            initial = datetime.datetime.now()

        self._year = initial.year
        self._month = initial.month
        self._day = initial.day
        self._hour = initial.hour
        self._minute = initial.minute
        self._second = initial.second

        self._build_ui()
        self._refresh_date_label()

        self.transient(master)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)
        self.after(100, self._grab_modal)
        self.after(50, self._center_on_parent)

    def _grab_modal(self):
        try:
            self.grab_set()
        except Exception:
            pass

    def _center_on_parent(self):
        pw = self.master.winfo_width()
        ph = self.master.winfo_height()
        px = self.master.winfo_rootx()
        py = self.master.winfo_rooty()
        w, h = 380, 340
        x = px + max(0, (pw - w) // 2)
        y = py + max(0, (ph - h) // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _build_ui(self):
        _font = lambda sz, bold=False: ctk.CTkFont(
            size=sz, weight="bold" if bold else "normal", family=FONT_UI)

        # ── 日期导航 ──
        date_card = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=RADIUS_MD,
                                  border_width=1, border_color="#E8ECF4")
        date_card.pack(fill="x", padx=20, pady=(18, 10))

        ctk.CTkLabel(date_card, text="日期",
                     font=_font(12, True), text_color=TEXT_PRIMARY
                     ).pack(padx=14, pady=(10, 6), anchor="w")

        nav = ctk.CTkFrame(date_card, fg_color="transparent")
        nav.pack(fill="x", padx=14, pady=(0, 10))

        # 年
        ctk.CTkButton(
            nav, text="◀◀", width=36, height=28,
            fg_color=ACCENT_LIGHT, text_color=ACCENT,
            hover_color=ACCENT_HOVER, font=_font(11),
            command=self._prev_year
        ).pack(side="left")
        ctk.CTkButton(
            nav, text="◀", width=36, height=28,
            fg_color=ACCENT_LIGHT, text_color=ACCENT,
            hover_color=ACCENT_HOVER, font=_font(11),
            command=self._prev_month
        ).pack(side="left", padx=(4, 0))

        self._date_label = ctk.CTkLabel(
            nav, text="", font=_font(16, True), text_color=TEXT_PRIMARY)
        self._date_label.pack(side="left", expand=True)

        ctk.CTkButton(
            nav, text="▶", width=36, height=28,
            fg_color=ACCENT_LIGHT, text_color=ACCENT,
            hover_color=ACCENT_HOVER, font=_font(11),
            command=self._next_month
        ).pack(side="right", padx=(0, 4))
        ctk.CTkButton(
            nav, text="▶▶", width=36, height=28,
            fg_color=ACCENT_LIGHT, text_color=ACCENT,
            hover_color=ACCENT_HOVER, font=_font(11),
            command=self._next_year
        ).pack(side="right")

        # ── 时间 Spinbox ──
        time_card = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=RADIUS_MD,
                                  border_width=1, border_color="#E8ECF4")
        time_card.pack(fill="x", padx=20, pady=(0, 10))

        ctk.CTkLabel(time_card, text="时间",
                     font=_font(12, True), text_color=TEXT_PRIMARY
                     ).pack(padx=14, pady=(10, 6), anchor="w")

        time_row = ctk.CTkFrame(time_card, fg_color="transparent")
        time_row.pack(padx=14, pady=(0, 12))

        _ent = dict(
            width=56, height=32,
            font=_font(14, True),
            fg_color="#FFFFFF",
            text_color=TEXT_PRIMARY,
            border_width=1, border_color="#D0D5DD",
            justify="center",
        )

        self._hour_entry = ctk.CTkEntry(time_row, **_ent)
        self._hour_entry.insert(0, f"{self._hour:02d}")
        self._hour_entry.pack(side="left")

        ctk.CTkLabel(time_row, text=":", font=_font(16, True),
                     text_color=TEXT_PRIMARY).pack(side="left", padx=6)

        self._min_entry = ctk.CTkEntry(time_row, **_ent)
        self._min_entry.insert(0, f"{self._minute:02d}")
        self._min_entry.pack(side="left")

        ctk.CTkLabel(time_row, text=":", font=_font(16, True),
                     text_color=TEXT_PRIMARY).pack(side="left", padx=6)

        self._sec_entry = ctk.CTkEntry(time_row, **_ent)
        self._sec_entry.insert(0, f"{self._second:02d}")
        self._sec_entry.pack(side="left")

        # 快捷按钮
        ctk.CTkButton(
            time_card, text="设置 5 分钟前", width=110, height=28,
            fg_color=ACCENT_LIGHT, text_color=ACCENT,
            hover_color=ACCENT_HOVER, font=_font(11),
            command=self._set_5min_ago
        ).pack(padx=14, pady=(0, 10), anchor="w")

        # ── 底部按钮 ──
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(fill="x", padx=20, pady=(6, 16))

        ctk.CTkButton(
            btn_frame, text="取消", width=70, height=32,
            fg_color="#F0F0F0", text_color=TEXT_SECONDARY,
            hover_color="#E0E0E0", font=_font(11),
            command=self._on_cancel
        ).pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            btn_frame, text="确定", width=70, height=32,
            fg_color=ACCENT, text_color="white",
            hover_color=ACCENT_HOVER, font=_font(11, True),
            command=self._on_ok
        ).pack(side="right")

    # ═══════════════════════════════════════════════
    #  逻辑
    # ═══════════════════════════════════════════════

    def _refresh_date_label(self):
        weekdays = ["一", "二", "三", "四", "五", "六", "日"]
        wd = weekdays[datetime.date(self._year, self._month, self._day).weekday()]
        self._date_label.configure(
            text=f"{self._year}年{self._month:02d}月{self._day:02d}日  周{wd}")

    def _prev_month(self):
        if self._month == 1:
            self._month = 12; self._year -= 1
        else:
            self._month -= 1
        self._clamp_day(); self._refresh_date_label()

    def _next_month(self):
        if self._month == 12:
            self._month = 1; self._year += 1
        else:
            self._month += 1
        self._clamp_day(); self._refresh_date_label()

    def _prev_year(self):
        self._year -= 1; self._clamp_day(); self._refresh_date_label()

    def _next_year(self):
        self._year += 1; self._clamp_day(); self._refresh_date_label()

    def _clamp_day(self):
        max_day = calendar.monthrange(self._year, self._month)[1]
        if self._day > max_day:
            self._day = max_day

    def _set_5min_ago(self):
        now = datetime.datetime.now() - datetime.timedelta(minutes=5)
        self._year, self._month, self._day = now.year, now.month, now.day
        self._hour, self._minute, self._second = now.hour, now.minute, now.second
        self._refresh_date_label()
        self._set_time_widgets(self._hour, self._minute, self._second)

    def _set_time_widgets(self, h, m, s):
        self._hour_entry.delete(0, "end")
        self._hour_entry.insert(0, f"{h:02d}")
        self._min_entry.delete(0, "end")
        self._min_entry.insert(0, f"{m:02d}")
        self._sec_entry.delete(0, "end")
        self._sec_entry.insert(0, f"{s:02d}")

    def _read_time(self):
        """读取时间输入，返回 (hour, minute, second) 或 None"""
        try:
            h = int(self._hour_entry.get().strip())
            m = int(self._min_entry.get().strip())
            s = int(self._sec_entry.get().strip())
            if not (0 <= h <= 23 and 0 <= m <= 59 and 0 <= s <= 59):
                return None
            return h, m, s
        except (ValueError, TypeError):
            return None

    def _on_ok(self):
        t = self._read_time()
        if t is None:
            return
        try:
            self.result = datetime.datetime(
                self._year, self._month, self._day, t[0], t[1], t[2])
        except ValueError:
            return
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()

    def _on_cancel(self):
        self.result = None
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()
