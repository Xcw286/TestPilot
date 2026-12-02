import customtkinter as ctk
import webbrowser
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, RED,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, DIVIDER
)
from lang import t

# ── Website data: (name_key, url, desc_key) ──
_WEBSITES = [
    ("web.site.task",           "https://docs.google.com/spreadsheets/d/1QN32hRIatnZeN9C5g5Qy_tuOF0OjNmwH8FX_N-dtthw/edit?gid=25726868#gid=25726868", "web.site.task_desc"),
    ("web.site.website_list",   "https://docs.google.com/spreadsheets/d/1e-Fc0yUVLW_OHYh2nBzcUs3A-am0pRWUCRMviv73hj4/edit?gid=0#gid=0", "web.site.website_desc"),
    ("web.site.phone_list",     "https://docs.google.com/spreadsheets/d/17uQ4BTXpm2vQI39b2X4FNUWZXRNHuGeoV1mpr7rApY4/edit?gid=740557825#gid=740557825", "web.site.phone_desc"),
    ("web.site.attendance",     "https://docs.google.com/spreadsheets/d/1dfK9YfLzzSIOfITDaIpJ4z7ETmo-BTDNQAxIpD8MITc/edit?gid=0#gid=0", "web.site.attendance_desc"),
    ("---", None, "web.group_auto"),
    ("web.site.auto_output",    "https://drive.google.com/drive/folders/1WBgqtFSvBVl2qysuaCeOBAojiUFkBEbc", "web.site.auto_output_desc"),
    ("web.site.auto_doc",       "https://drive.google.com/drive/folders/1TBs-rMyLmDj09MBiY2XG_9Ze7MEZNNuw", "web.site.auto_doc_desc"),
]


class PageWebsites(ctk.CTkFrame):
    """常用网站页面 — Excel 风格表格展示"""

    _COLUMNS = [
        ("web.col_no",     60),
        ("web.col_name",   150),
        ("web.col_desc",   0),
        ("web.col_action", 80),
    ]
    _ROW_H = 48

    def __init__(self, master):
        super().__init__(master, fg_color=BG_COLOR, corner_radius=0)

        # ── 页面标题 ──
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=24, pady=(20, 12))

        ctk.CTkLabel(header, text=t("web.title"),
                     font=ctk.CTkFont(size=20, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left")
        ctk.CTkLabel(header, text=f"  {t('web.subtitle')}",
                     font=ctk.CTkFont(size=13, family=FONT_UI),
                     text_color=TEXT_LIGHT).pack(side="left", padx=(8, 0))

        # ── 表格容器（卡片风格） ──
        table_card = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        table_card.pack(fill="both", expand=True, padx=24, pady=(0, 20))
        table_card.grid_columnconfigure(0, weight=1)
        table_card.grid_rowconfigure(1, weight=1)

        # ── 表头 ──
        self._header_frame = ctk.CTkFrame(table_card, fg_color="#F2F3F5",
                                          corner_radius=RADIUS_MD, height=44)
        self._header_frame.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 0))
        self._header_frame.grid_propagate(False)

        for col_idx, (title_key, w) in enumerate(self._COLUMNS):
            self._header_frame.grid_columnconfigure(col_idx, weight=1 if w == 0 else 0, minsize=w if w > 0 else 0)
            lbl = ctk.CTkLabel(self._header_frame, text=t(title_key),
                               font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                               text_color=TEXT_SECONDARY)
            lbl.grid(row=0, column=col_idx, sticky="w", padx=12)

        # ── 表体（可滚动） ──
        self._body_scroll = ctk.CTkScrollableFrame(
            table_card, fg_color="transparent",
            corner_radius=0, scrollbar_fg_color=CARD_BG,
            scrollbar_button_color="#D0D0D0", scrollbar_button_hover_color="#B0B0B0")
        self._body_scroll.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 8))

        for col_idx, (_, w) in enumerate(self._COLUMNS):
            self._body_scroll.grid_columnconfigure(col_idx, weight=1 if w == 0 else 0, minsize=w if w > 0 else 0)

        self._row_colors = ["#FFFFFF", "#F7F8FA"]
        self._render_rows()

    def _render_rows(self):
        num = 0
        for name_key, url, desc_key in _WEBSITES:
            if name_key == "---":
                self._add_divider(t(desc_key))
                num = 0
            else:
                num += 1
                self._add_row(num, t(name_key), url, t(desc_key))

    def _add_divider(self, label):
        row = ctk.CTkFrame(self._body_scroll, fg_color="#E8ECF4",
                           corner_radius=0, height=36)
        row.pack(fill="x", padx=4, pady=(4, 0))
        row.pack_propagate(False)
        ctk.CTkLabel(row, text=label,
                     font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(side="left", padx=16)

    def _add_row(self, idx, name, url, desc):
        row_bg = self._row_colors[idx % 2]
        row = ctk.CTkFrame(self._body_scroll, fg_color=row_bg,
                           corner_radius=0, height=self._ROW_H, cursor="hand2")
        row.pack(fill="x", padx=4, pady=0)
        row.pack_propagate(False)
        row.grid_columnconfigure(2, weight=1)
        for ci, (_, w) in enumerate(self._COLUMNS):
            if w > 0:
                row.grid_columnconfigure(ci, minsize=w)

        num_lbl = ctk.CTkLabel(row, text=str(idx), width=60,
                               font=ctk.CTkFont(size=12, family=FONT_UI),
                               text_color=TEXT_LIGHT)
        num_lbl.grid(row=0, column=0, padx=12)

        name_lbl = ctk.CTkLabel(row, text=name, width=150,
                                font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                                text_color=TEXT_PRIMARY, anchor="w")
        name_lbl.grid(row=0, column=1, sticky="w", padx=12)

        desc_lbl = ctk.CTkLabel(row, text=desc, width=220,
                                font=ctk.CTkFont(size=12, family=FONT_UI),
                                text_color=TEXT_SECONDARY, anchor="w")
        desc_lbl.grid(row=0, column=2, sticky="ew", padx=12)

        open_btn = ctk.CTkButton(row, text=t("web.open"), width=64, height=30,
                                 corner_radius=RADIUS_SM,
                                 fg_color=ACCENT, hover_color=ACCENT_END,
                                 font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                                 command=lambda u=url: self._open_url(u))
        open_btn.grid(row=0, column=3, padx=12)

        def _enter(e):
            row.configure(fg_color=ACCENT_LIGHT)
            name_lbl.configure(text_color=ACCENT)

        def _leave(e, i=idx, nb=name_lbl):
            row.configure(fg_color=self._row_colors[i % 2])
            nb.configure(text_color=TEXT_PRIMARY)

        for w in (row, num_lbl, name_lbl, desc_lbl):
            w.bind("<Enter>", _enter)
            w.bind("<Leave>", _leave)
            w.bind("<Button-1>", lambda e, u=url: self._open_url(u))

    def _open_url(self, url):
        webbrowser.open(url)
