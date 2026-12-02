"""问题定级表 — 可交互打分，自定义标题栏支持最大化 / 最小化。"""

import os
import customtkinter as ctk
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, RED, ORANGE, YELLOW,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, DIVIDER,
)
from lang import t

# ── 分值颜色 ──────────────────────────────────────────────
_SCORE_COLORS = {
    "5": ("#FDECEC", "#D32F2F"),
    "4": ("#FFF3E0", "#E65100"),
    "3": ("#FFF8E1", "#E8A317"),
    "2": ("#E8F5E9", "#2E7D32"),
    "1": ("#E3F2FD", "#1565C0"),
}

# ── 等级定义 ──────────────────────────────────────────────
_LEVELS_RAW = [
    ("Blocker", "sv.range_blocker", "sv.lv_blocker",
     "#F3E5F5", "#7B1FA2"),
    ("Critical", "sv.range_critical", "sv.lv_critical",
     "#FDECEC", "#D32F2F"),
    ("Major", "sv.range_major", "sv.lv_major",
     "#FFF3E0", "#E65100"),
    ("Minor", "sv.range_minor", "sv.lv_minor",
     "#FFF8E1", "#E8A317"),
    ("Trivial", "sv.range_trivial", "sv.lv_trivial",
     "#E8F5E9", "#2E7D32"),
]


def _get_levels():
    return [(lv, t(rng), t(desc), bg, fg) for lv, rng, desc, bg, fg in _LEVELS_RAW]

_ROW_BG = ("#FFFFFF", "#F7F8FA")
_ROW_SELECT_BG = ACCENT_LIGHT
_ROW_HOVER_BG = "#EEF1FF"


class SeverityTableDialog(ctk.CTkToplevel):
    """问题定级表 — 自定义标题栏、可交互打分、自动计算严重等级"""

    _BAR_H = 44       # 标题栏高度
    _INFO_H = 38      # 信息栏高度
    _CTRL_W = 34      # 窗口按钮宽度
    _CTRL_H = 28      # 窗口按钮高度

    # ── 缓存字体对象，避免重复创建 ──────────────────────
    _F_TITLE = None   # 标题栏字体
    _F_SECTION = None  # 段标题字体
    _F_BADGE = None    # 编号圆点字体
    _F_HDR = None      # 表头字体
    _F_ROW = None      # 数据行字体
    _F_SCORE = None    # 分值字体
    _F_IND = None      # 指示器字体
    _F_INFO = None     # 信息栏字体
    _F_BTN = None      # 按钮字体
    _F_RESULT = None   # 结果数字字体
    _F_RESULT_SM = None  # 结果小字体
    _F_FORMULA = None  # 公式字体
    _F_STATUS = None   # 状态标签字体
    _F_LEVEL = None    # 等级字体

    def __init__(self, master):
        super().__init__(master)
        self.title(t("sv.title"))
        self.configure(fg_color=BG_COLOR)
        self.overrideredirect(True)
        self.geometry("1080x780")
        self.minsize(720, 520)

        # ── 窗口状态 ──
        self._is_maximized = False
        self._normal_geo: str | None = None
        self._drag_data = {"x": 0, "y": 0}

        # ── 选择状态 ──
        self._selections: dict[str, dict | None] = {
            "phase": None, "freq": None, "type": None, "impact": None,
        }
        self._row_refs: dict[str, list] = {
            "phase": [], "freq": [], "type": [], "impact": [],
        }
        self._res_labels: dict[str, ctk.CTkLabel] = {}
        self._total_label: ctk.CTkLabel | None = None
        self._level_badge: ctk.CTkLabel | None = None
        self._level_text: ctk.CTkLabel | None = None
        self._section_status: dict[str, ctk.CTkLabel] = {}
        self._section_toggles: dict[str, dict] = {}  # key → {frame, arrow, expanded}
        self._hover_jobs: dict[str, str | None] = {}  # key → after() id for debouncing

        # ── 缓存字体（只创建一次） ──
        self._init_fonts()

        # ── Excel 路径 ──
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self._xlsm_path = os.path.join(
            base, "Tools", "Problem Severity Rating Table",
            "Problem Severity Rating Table.xlsm")

        self._build_ui()
        self.after(60, self._center)

    def _init_fonts(self):
        """一次性创建所有复用字体对象"""
        SeverityTableDialog._F_TITLE = ctk.CTkFont(
            size=15, weight="bold", family=FONT_UI)
        SeverityTableDialog._F_SECTION = ctk.CTkFont(
            size=14, weight="bold", family=FONT_UI)
        SeverityTableDialog._F_BADGE = ctk.CTkFont(
            size=12, weight="bold", family=FONT_UI)
        SeverityTableDialog._F_HDR = ctk.CTkFont(
            size=12, weight="bold", family=FONT_UI)
        SeverityTableDialog._F_ROW = ctk.CTkFont(
            size=12, family=FONT_UI)
        SeverityTableDialog._F_SCORE = ctk.CTkFont(
            size=14, weight="bold", family=FONT_UI)
        SeverityTableDialog._F_IND = ctk.CTkFont(
            size=18, family=FONT_UI)
        SeverityTableDialog._F_INFO = ctk.CTkFont(
            size=11, family=FONT_UI)
        SeverityTableDialog._F_BTN = ctk.CTkFont(
            size=15, family=FONT_UI)
        SeverityTableDialog._F_RESULT = ctk.CTkFont(
            size=22, weight="bold", family=FONT_UI)
        SeverityTableDialog._F_RESULT_SM = ctk.CTkFont(
            size=11, family=FONT_UI)
        SeverityTableDialog._F_FORMULA = ctk.CTkFont(
            size=12, family=FONT_UI)
        SeverityTableDialog._F_STATUS = ctk.CTkFont(
            size=11, family=FONT_UI)
        SeverityTableDialog._F_LEVEL = ctk.CTkFont(
            size=16, weight="bold", family=FONT_UI)

    # ================================================================
    #  窗口居中
    # ================================================================
    def _center(self):
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = 1080, 780
        x, y = (sw - w) // 2, (sh - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")
        self._normal_geo = f"{w}x{h}+{x}+{y}"

    # ================================================================
    #  UI 构建
    # ================================================================
    def _build_ui(self):
        self._build_title_bar()
        self._build_info_bar()

        # ── 主内容 ──
        self._scroll = ctk.CTkScrollableFrame(
            self, fg_color=BG_COLOR,
            scrollbar_button_color=DIVIDER,
            scrollbar_button_hover_color=TEXT_LIGHT,
        )
        self._scroll.pack(fill="both", expand=True, padx=20, pady=(10, 0))

        # ── 第一行：1-2（各占半宽） ──
        row1 = ctk.CTkFrame(self._scroll, fg_color="transparent")
        row1.pack(fill="x", pady=(8, 4))
        row1.columnconfigure((0, 1), weight=1)

        self._add_section(row1, 0, "phase", t("sv.sec_phase"),
                          [t("sv.hdr_phase"), t("sv.hdr_phase_desc"), t("sv.score_header")],
                          self._phase_data(), [100, 170, 36])
        self._add_section(row1, 1, "freq", t("sv.sec_freq"),
                          [t("sv.hdr_freq"), t("sv.hdr_freq_def"), t("sv.score_header")],
                          self._frequency_data(), [100, 170, 36])

        # ── 第二行：3-4（各占半宽） ──
        row2 = ctk.CTkFrame(self._scroll, fg_color="transparent")
        row2.pack(fill="x", pady=(4, 4))
        row2.columnconfigure((0, 1), weight=1)

        self._add_section(row2, 0, "type", t("sv.sec_type"),
                          [t("sv.hdr_type"), t("sv.hdr_type_desc"), t("sv.score_header")],
                          self._type_data(), [100, 170, 36])
        self._add_section(row2, 1, "impact", t("sv.sec_impact"),
                          [t("sv.hdr_impact"), t("sv.hdr_impact_desc"), t("sv.score_header")],
                          self._impact_data(), [100, 170, 36])

        # ── 第三行：5（独占整宽） ──
        row3 = ctk.CTkFrame(self._scroll, fg_color="transparent")
        row3.pack(fill="x", pady=(4, 8))
        row3.columnconfigure(0, weight=1)

        self._add_level_section(row3, 0)

        self._build_result_panel()

    # ── 自定义标题栏 ──────────────────────────────────────
    def _build_title_bar(self):
        bar = ctk.CTkFrame(self, fg_color="#FFFFFF",
                            height=self._BAR_H, corner_radius=0)
        bar.pack(fill="x")
        bar.pack_propagate(False)

        # 图标 + 标题
        ctk.CTkLabel(
            bar, text="  📋  " + t("sv.title"),
            font=self._F_TITLE,
            text_color=TEXT_PRIMARY,
        ).pack(side="left", padx=(10, 0), pady=0)

        # 窗口按钮
        ctrl = ctk.CTkFrame(bar, fg_color="transparent")
        ctrl.pack(side="right", padx=8)

        _btn = dict(width=self._CTRL_W, height=self._CTRL_H,
                     corner_radius=RADIUS_SM, fg_color="transparent",
                     hover_color="#E8E9ED", text_color=TEXT_SECONDARY,
                     font=self._F_BTN)

        ctk.CTkButton(ctrl, text="─", command=self._minimize,
                       **_btn).pack(side="left", padx=2)
        self._max_btn = ctk.CTkButton(
            ctrl, text="□", command=self._toggle_maximize, **_btn)
        self._max_btn.pack(side="left", padx=2)
        ctk.CTkButton(
            ctrl, text="✕",
            command=self._close,
            **{**_btn, "hover_color": "#FEE2E2", "text_color": "#E81123"},
        ).pack(side="left", padx=2)

        # 拖动 & 双击最大化
        bar.bind("<Button-1>", self._start_drag)
        bar.bind("<B1-Motion>", self._do_drag)
        bar.bind("<Double-Button-1>", lambda _: self._toggle_maximize())

        # 底部分割线
        ctk.CTkFrame(self, fg_color="#E8E9ED", height=1).pack(fill="x")

    # ── 信息栏 ────────────────────────────────────────────
    def _build_info_bar(self):
        bar = ctk.CTkFrame(self, fg_color="#FFFFFF",
                            height=self._INFO_H, corner_radius=0)
        bar.pack(fill="x")
        bar.pack_propagate(False)

        inner = ctk.CTkFrame(bar, fg_color="transparent")
        inner.pack(fill="x", padx=20, pady=0)

        # 文件状态
        exists = os.path.isfile(self._xlsm_path)
        if exists:
            kb = os.path.getsize(self._xlsm_path) / 1024
            st, sc = t("sv.loaded").format(k=kb), GREEN
        else:
            st, sc = t("sv.not_found"), RED
        ctk.CTkLabel(inner, text=st,
                      font=self._F_INFO,
                      text_color=sc).pack(side="left")

        # 外部打开按钮
        ctk.CTkButton(
            inner, text=t("sv.open_excel"), width=130, height=24,
            corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT,
            hover_color=ACCENT_HOVER, text_color=ACCENT,
            font=self._F_INFO,
            command=self._open_external,
        ).pack(side="right")

        # 底部分割线
        ctk.CTkFrame(self, fg_color="#E8E9ED", height=1).pack(fill="x")

    # ── 可交互表格段 ──────────────────────────────────────

    def _add_section(self, parent, col, key, title, headers, rows, col_widths):
        """在 parent 的第 col 列创建一个可折叠卡片"""
        # ── 卡片外框 ──
        card = ctk.CTkFrame(parent, fg_color=CARD_BG,
                            corner_radius=RADIUS_LG,
                            border_width=1, border_color=DIVIDER)
        card.grid(row=0, column=col, sticky="nsew", padx=6, pady=6)

        # 顶部装饰线
        ctk.CTkFrame(card, fg_color=ACCENT, height=3,
                      corner_radius=0).pack(fill="x")

        # ── 卡片标题栏（可点击折叠） ──
        title_bar = ctk.CTkFrame(card, fg_color="transparent")
        title_bar.pack(fill="x", padx=10, pady=(8, 2))
        title_bar.configure(cursor="hand2")

        # 展开/折叠箭头
        arrow = ctk.CTkLabel(
            title_bar, text="▶", width=16,
            font=self._F_BADGE, text_color=ACCENT,
        )
        arrow.pack(side="left", padx=(0, 3))

        # 数字编号圆点
        num = title.split("、")[0]
        ctk.CTkLabel(
            title_bar, text=num,
            font=self._F_BADGE,
            fg_color=ACCENT, text_color="white",
            width=22, height=22, corner_radius=11,
        ).pack(side="left", padx=(0, 6))

        rest = title.split("、", 1)[1] if "、" in title else title
        ctk.CTkLabel(
            title_bar, text=rest,
            font=self._F_SECTION,
            text_color=TEXT_PRIMARY,
        ).pack(side="left")

        # 状态标签
        status = ctk.CTkLabel(
            title_bar, text=t("sv.select"),
            font=self._F_STATUS,
            text_color=TEXT_LIGHT,
        )
        status.pack(side="right", padx=(4, 0))
        self._section_status[key] = status

        # ── 内容区（可折叠） ──
        content = ctk.CTkFrame(card, fg_color="transparent")

        # 表格
        table = ctk.CTkFrame(content, fg_color=CARD_BG,
                              corner_radius=RADIUS_MD)
        table.pack(fill="x", padx=4, pady=(0, 6))

        # ── 表头 ──
        hdr = ctk.CTkFrame(table, fg_color=YELLOW,
                            corner_radius=RADIUS_MD, height=32)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)

        ctk.CTkLabel(hdr, text="", width=22,
                      fg_color=YELLOW
                      ).pack(side="left", padx=(3, 1))
        for w, htext in zip(col_widths, headers):
            anc = "center" if htext == "分值" else "w"
            ctk.CTkLabel(
                hdr, text=htext, width=w, anchor=anc,
                font=self._F_HDR, text_color="white",
            ).pack(side="left", padx=(3, 1))

        # ── 数据行 ──
        for idx, row in enumerate(rows):
            score_str = row[-1].strip()
            label_str = row[0]
            bg = _ROW_BG[idx % 2]

            row_frame = ctk.CTkFrame(table, fg_color=bg, corner_radius=0,
                                      height=30)
            row_frame.pack(fill="x")
            row_frame.pack_propagate(False)

            indicator = ctk.CTkLabel(
                row_frame, text="○", width=22, anchor="center",
                font=self._F_IND, text_color="#C0C4CC",
            )
            indicator.pack(side="left", padx=(3, 1))

            _k, _i, _s, _l = key, idx, score_str, label_str
            _click = lambda e=None, k=_k, i=_i, s=_s, l=_l: self._on_row_click(k, i, s, l)

            for i, (cell_text, cw) in enumerate(zip(row, col_widths)):
                is_score = (i == len(row) - 1)
                if is_score and cell_text.strip() in _SCORE_COLORS:
                    cbg, cfg = _SCORE_COLORS[cell_text.strip()]
                    lbl = ctk.CTkLabel(
                        row_frame, text=cell_text.strip(),
                        width=cw, anchor="center",
                        font=self._F_SCORE,
                        fg_color=cbg, corner_radius=RADIUS_SM,
                        text_color=cfg,
                    )
                    lbl.pack(side="left", padx=(3, 1))
                else:
                    lbl = ctk.CTkLabel(
                        row_frame, text=cell_text,
                        width=cw, anchor="w",
                        font=self._F_ROW, text_color=TEXT_PRIMARY,
                    )
                    lbl.pack(side="left", padx=(3, 1))
                # 仅绑定点击，Enter/Leave 由 row_frame 统一处理
                lbl.bind("<Button-1>", _click)
                lbl.configure(cursor="hand2")

            self._row_refs[key].append(
                (row_frame, score_str, label_str, indicator))

            row_frame.bind("<Button-1>", _click)
            row_frame.bind("<Enter>",
                           lambda e=None, k=key, i=idx: self._on_row_enter(k, i))
            row_frame.bind("<Leave>",
                           lambda e=None, k=key, i=idx: self._on_row_leave(k, i))
            row_frame.configure(cursor="hand2")

        # ── 绑定折叠 ──
        self._section_toggles[key] = {
            "frame": content, "arrow": arrow, "expanded": False,
            "title_bar": title_bar}
        _k = key
        title_bar.bind("<Button-1>",
                        lambda e=None, k=_k: self._toggle_section(k))
        for child in title_bar.winfo_children():
            child.bind("<Button-1>",
                       lambda e=None, k=_k: self._toggle_section(k))

    # ── 问题等级参考（只读） ──────────────────────────────
    _LVL_WIDTHS = [100, 150, 220]  # 等级 / 分值范围 / 说明

    def _add_level_section(self, parent, col):
        # ── 卡片外框 ──
        card = ctk.CTkFrame(parent, fg_color=CARD_BG,
                            corner_radius=RADIUS_LG,
                            border_width=1, border_color=DIVIDER)
        card.grid(row=0, column=col, sticky="nsew", padx=6, pady=6)

        # 顶部装饰线
        ctk.CTkFrame(card, fg_color=ACCENT, height=3,
                      corner_radius=0).pack(fill="x")

        # ── 标题栏（可点击折叠） ──
        title_bar = ctk.CTkFrame(card, fg_color="transparent")
        title_bar.pack(fill="x", padx=10, pady=(8, 2))
        title_bar.configure(cursor="hand2")

        arrow = ctk.CTkLabel(
            title_bar, text="▶", width=16,
            font=self._F_BADGE, text_color=ACCENT,
        )
        arrow.pack(side="left", padx=(0, 3))

        ctk.CTkLabel(
            title_bar, text="五",
            font=self._F_BADGE,
            fg_color=TEXT_SECONDARY, text_color="white",
            width=22, height=22, corner_radius=11,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkLabel(
            title_bar, text=t("sv.level_ref"),
            font=self._F_SECTION,
            text_color=TEXT_PRIMARY,
        ).pack(side="left")

        # ── 内容区（可折叠） ──
        content = ctk.CTkFrame(card, fg_color="transparent")

        table = ctk.CTkFrame(content, fg_color=CARD_BG,
                              corner_radius=RADIUS_MD)
        table.pack(fill="x", padx=4, pady=(0, 6))

        # ── 表头 ──
        hdr = ctk.CTkFrame(table, fg_color=YELLOW,
                            corner_radius=RADIUS_MD, height=32)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="", width=22,
                      fg_color=YELLOW
                      ).pack(side="left", padx=(3, 1))
        for w, htext in zip(self._LVL_WIDTHS,
                            [t("sv.level_header"), t("sv.range_header"), t("sv.desc_header")]):
            ctk.CTkLabel(
                hdr, text=htext, width=w, anchor="w",
                font=self._F_HDR, text_color="white",
            ).pack(side="left", padx=(3, 1))

        # ── 数据行 ──
        for idx, (level, rng, desc, lbg, lfg) in enumerate(_get_levels()):
            bg = _ROW_BG[idx % 2]
            row = ctk.CTkFrame(table, fg_color=bg, corner_radius=0,
                               height=30)
            row.pack(fill="x")
            row.pack_propagate(False)

            ctk.CTkLabel(row, text="", width=22
                          ).pack(side="left", padx=(3, 1))
            ctk.CTkLabel(
                row, text=f"  {level}  ", width=self._LVL_WIDTHS[0],
                anchor="w", font=self._F_SCORE,
                fg_color=lbg, corner_radius=RADIUS_SM, text_color=lfg,
            ).pack(side="left", padx=(3, 1))
            ctk.CTkLabel(
                row, text=rng, width=self._LVL_WIDTHS[1],
                anchor="w", font=self._F_ROW, text_color=TEXT_PRIMARY,
            ).pack(side="left", padx=(3, 1))
            ctk.CTkLabel(
                row, text=desc, width=self._LVL_WIDTHS[2],
                anchor="w", font=self._F_ROW, text_color=TEXT_SECONDARY,
            ).pack(side="left", padx=(3, 1))

        # 公式提示
        formula = ctk.CTkFrame(content, fg_color=ACCENT_LIGHT,
                                corner_radius=RADIUS_MD)
        formula.pack(fill="x", padx=4, pady=(0, 6))
        ctk.CTkLabel(
            formula,
            text="💡  " + t("sv.formula"),
            font=self._F_FORMULA,
            text_color=ACCENT,
        ).pack(padx=10, pady=8)

        # ── 绑定折叠 ──
        self._section_toggles["level"] = {
            "frame": content, "arrow": arrow, "expanded": False,
            "title_bar": title_bar}
        title_bar.bind("<Button-1>",
                        lambda e=None: self._toggle_section("level"))
        for child in title_bar.winfo_children():
            child.bind("<Button-1>",
                       lambda e=None: self._toggle_section("level"))

    # ── 结果面板 ──────────────────────────────────────────
    def _build_result_panel(self):
        outer = ctk.CTkFrame(self, fg_color=BG_COLOR)
        outer.pack(fill="x", padx=20, pady=(6, 10))

        panel = ctk.CTkFrame(outer, fg_color=CARD_BG,
                              corner_radius=RADIUS_LG,
                              border_width=1, border_color=DIVIDER)
        panel.pack(fill="x")

        # 上半区：四个维度选择摘要
        sel_row = ctk.CTkFrame(panel, fg_color="transparent")
        sel_row.pack(fill="x", padx=20, pady=(14, 6))

        for key, lbl in [("phase", t("sv.dim_phase")), ("freq", t("sv.dim_freq")),
                          ("type", t("sv.dim_type")), ("impact", t("sv.dim_impact"))]:
            badge = ctk.CTkFrame(sel_row, fg_color="#F0F2F5",
                                  corner_radius=RADIUS_SM)
            badge.pack(side="left", padx=(0, 12))
            ctk.CTkLabel(
                badge, text=f" {lbl} ",
                font=self._F_RESULT_SM,
                text_color=TEXT_SECONDARY,
            ).pack(side="left", padx=(6, 0), pady=5)
            val = ctk.CTkLabel(
                badge, text=" -- ",
                font=self._F_RESULT,
                text_color=TEXT_LIGHT,
            )
            val.pack(side="left", padx=(0, 8), pady=5)
            self._res_labels[key] = val

        # 分割线
        ctk.CTkFrame(panel, fg_color=DIVIDER, height=1).pack(
            fill="x", padx=16)

        # 下半区：总分 + 等级
        bottom = ctk.CTkFrame(panel, fg_color="transparent")
        bottom.pack(fill="x", padx=20, pady=(12, 14))

        ctk.CTkLabel(
            bottom, text=t("sv.total"),
            font=self._F_RESULT_SM,
            text_color=TEXT_SECONDARY,
        ).pack(side="left")

        self._total_label = ctk.CTkLabel(
            bottom, text="  0  ",
            font=self._F_RESULT,
            text_color=TEXT_LIGHT,
        )
        self._total_label.pack(side="left", padx=(6, 20))

        # 等级徽章
        self._level_badge = ctk.CTkLabel(
            bottom, text="  --  ",
            font=self._F_LEVEL,
            fg_color="#F0F2F5", corner_radius=RADIUS_SM,
            text_color=TEXT_LIGHT,
        )
        self._level_badge.pack(side="left", padx=(0, 14))

        self._level_text = ctk.CTkLabel(
            bottom, text=t("sv.hint_default"),
            font=self._F_INFO,
            text_color=TEXT_LIGHT,
        )
        self._level_text.pack(side="left")

    # ================================================================
    #  窗口控制
    # ================================================================
    def _minimize(self):
        """最小化到任务栏"""
        self.overrideredirect(False)
        self.update_idletasks()
        self.iconify()
        self.bind("<Map>", self._on_map)

    def _on_map(self, _event):
        self.after(20, self._restore_override)
        self.unbind("<Map>")

    def _restore_override(self):
        if not self._is_maximized:
            self.overrideredirect(True)
        # 如果是最大化状态，保持 overrideredirect(False) 以显示任务栏

    def _toggle_maximize(self):
        """最大化 / 还原"""
        if self._is_maximized:
            self.geometry(self._normal_geo)
            self._max_btn.configure(text="□")
            self._is_maximized = False
        else:
            self._normal_geo = self.geometry()
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            self.geometry(f"{sw}x{sh}+0+0")
            self._max_btn.configure(text="❐")
            self._is_maximized = True

    def _close(self):
        """关闭窗口"""
        try:
            self.destroy()
        except Exception:
            pass

    # ── 拖动 ─────────────────────────────────────────────
    def _start_drag(self, event):
        self._drag_data["x"] = event.x_root - self.winfo_x()
        self._drag_data["y"] = event.y_root - self.winfo_y()

    def _do_drag(self, event):
        x = event.x_root - self._drag_data["x"]
        y = event.y_root - self._drag_data["y"]
        self.geometry(f"+{x}+{y}")

    # ================================================================
    #  交互逻辑
    # ================================================================
    def _toggle_section(self, key):
        """折叠/展开指定段落"""
        info = self._section_toggles.get(key)
        if not info:
            return
        if info["expanded"]:
            info["frame"].pack_forget()
            info["arrow"].configure(text="▶")
            info["expanded"] = False
        else:
            info["frame"].pack(fill="x", padx=4, pady=(0, 6))
            info["arrow"].configure(text="▼")
            info["expanded"] = True

    def _on_row_click(self, section_key, idx, score_str, label_text):
        # 如果点击的是已选中的行，跳过更新
        cur = self._get_selected_idx(section_key)
        if cur == idx:
            return

        score = int(score_str)
        self._selections[section_key] = {
            "score": score, "label": label_text}

        for i, (frame, _sc, _lb, ind) in enumerate(
                self._row_refs[section_key]):
            if i == idx:
                frame.configure(fg_color=_ROW_SELECT_BG)
                ind.configure(text="●", text_color=ACCENT)
            elif str(frame.cget("fg_color")) != str(_ROW_BG[i % 2]):
                frame.configure(fg_color=_ROW_BG[i % 2])
                ind.configure(text="○", text_color="#C0C4CC")

        sname = {"phase": t("sv.dim_phase"), "freq": t("sv.dim_freq"),
                 "type": t("sv.dim_type"), "impact": t("sv.dim_impact")}.get(section_key, "")
        self._section_status[section_key].configure(
            text=t("sv.selected").format(l=label_text, s=score),
            text_color=ACCENT)

        self._update_result()

    def _on_row_enter(self, section_key, idx):
        # 防抖：取消同 section 的待处理 hover
        old = self._hover_jobs.get(section_key)
        if old:
            self.after_cancel(old)
        self._hover_jobs[section_key] = self.after(
            16, lambda k=section_key, i=idx: self._apply_hover(k, i))

    def _apply_hover(self, section_key, idx):
        self._hover_jobs[section_key] = None
        cur = self._get_selected_idx(section_key)
        if cur == idx:
            return
        frame = self._row_refs[section_key][idx][0]
        # 跳过已处于 hover 色的行
        if str(frame.cget("fg_color")) == str(_ROW_HOVER_BG):
            return
        frame.configure(fg_color=_ROW_HOVER_BG)

    def _on_row_leave(self, section_key, idx):
        # 防抖：取消同 section 的待处理 hover
        old = self._hover_jobs.get(section_key)
        if old:
            self.after_cancel(old)
        self._hover_jobs[section_key] = self.after(
            16, lambda k=section_key, i=idx: self._apply_leave(k, i))

    def _apply_leave(self, section_key, idx):
        self._hover_jobs[section_key] = None
        frame = self._row_refs[section_key][idx][0]
        if self._get_selected_idx(section_key) == idx:
            target = _ROW_SELECT_BG
        else:
            target = _ROW_BG[idx % 2]
        # 跳过已处于目标色的行
        if str(frame.cget("fg_color")) == str(target):
            return
        frame.configure(fg_color=target)

    def _get_selected_idx(self, section_key) -> int:
        sel = self._selections.get(section_key)
        if sel is None:
            return -1
        for i, (_, sc, lb, _) in enumerate(self._row_refs[section_key]):
            if sc == str(sel["score"]) and lb == sel["label"]:
                return i
        return -1

    def _update_result(self):
        total = 0
        all_sel = True

        for key in ("phase", "freq", "type", "impact"):
            sel = self._selections.get(key)
            lbl = self._res_labels.get(key)
            if sel and lbl:
                s = sel["score"]
                total += s
                _, fg = _SCORE_COLORS.get(str(s), ("", TEXT_PRIMARY))
                new_text = str(s)
                if str(lbl.cget("text")) != new_text:
                    lbl.configure(text=new_text, text_color=fg)
            elif lbl:
                if str(lbl.cget("text")) != " -- ":
                    lbl.configure(text=" -- ", text_color=TEXT_LIGHT)
                all_sel = False

        if self._total_label:
            new_total = f"  {total}  "
            if str(self._total_label.cget("text")) != new_total:
                self._total_label.configure(
                    text=new_total,
                    text_color=TEXT_PRIMARY if all_sel else TEXT_SECONDARY)

        if self._level_badge and self._level_text:
            if all_sel:
                lv, bg, fg, desc = self._get_level(total)
                self._level_badge.configure(
                    text=f"  {lv}  ", fg_color=bg, text_color=fg)
                self._level_text.configure(
                    text=desc, text_color=TEXT_SECONDARY)
            elif total > 0:
                self._level_badge.configure(
                    text="  …  ", fg_color="#F0F2F5",
                    text_color=TEXT_LIGHT)
                self._level_text.configure(
                    text=t("sv.hint_continue"), text_color=TEXT_LIGHT)
            else:
                self._level_badge.configure(
                    text="  --  ", fg_color="#F0F2F5",
                    text_color=TEXT_LIGHT)
                self._level_text.configure(
                    text=t("sv.hint_default"),
                    text_color=TEXT_LIGHT)

    @staticmethod
    def _get_level(score):
        for lv, rng, desc, bg, fg in _get_levels():
            if lv == "Blocker" and score > 15:
                return lv, bg, fg, t("sv.lv_score").format(s=score, d=desc)
            if lv == "Critical" and score >= 13:
                return lv, bg, fg, t("sv.lv_score").format(s=score, d=desc)
            if lv == "Major" and score >= 10:
                return lv, bg, fg, t("sv.lv_score").format(s=score, d=desc)
            if lv == "Minor" and score >= 7:
                return lv, bg, fg, t("sv.lv_score").format(s=score, d=desc)
        _levels = _get_levels()
        return ("Trivial", _levels[4][3], _levels[4][4],
                t("sv.lv_score").format(s=score, d=_levels[4][2]))

    # ================================================================
    #  外部打开
    # ================================================================
    def _open_external(self):
        if os.path.isfile(self._xlsm_path):
            os.startfile(self._xlsm_path)
        else:
            from tkinter import messagebox
            messagebox.showerror(
                t("sv.file_error"), t("sv.file_not_found").format(p=self._xlsm_path), parent=self)

    # ================================================================
    #  数据
    # ================================================================
    @staticmethod
    def _phase_data():
        return [
            [t("sv.ph1_name"), t("sv.ph1_desc"), "5"],
            [t("sv.ph2_name"), t("sv.ph2_desc"), "4"],
            [t("sv.ph3_name"), t("sv.ph3_desc"), "3"],
            [t("sv.ph4_name"), t("sv.ph4_desc"), "2"],
            [t("sv.ph5_name"), t("sv.ph5_desc"), "1"],
        ]

    @staticmethod
    def _frequency_data():
        return [
            [t("sv.fr1_name"), t("sv.fr1_desc"), "5"],
            [t("sv.fr2_name"), t("sv.fr2_desc"), "4"],
            [t("sv.fr3_name"), t("sv.fr3_desc"), "3"],
            [t("sv.fr4_name"), t("sv.fr4_desc"), "2"],
            [t("sv.fr5_name"), t("sv.fr5_desc"), "1"],
        ]

    @staticmethod
    def _type_data():
        return [
            [t("sv.ty1_name"), t("sv.ty1_desc"), "5"],
            [t("sv.ty2_name"), t("sv.ty2_desc"), "5"],
            [t("sv.ty3_name"), t("sv.ty3_desc"), "4"],
            [t("sv.ty4_name"), t("sv.ty4_desc"), "3"],
            [t("sv.ty5_name"), t("sv.ty5_desc"), "2"],
            [t("sv.ty6_name"), t("sv.ty6_desc"), "2"],
            [t("sv.ty7_name"), t("sv.ty7_desc"), "1"],
        ]

    @staticmethod
    def _impact_data():
        return [
            [t("sv.im1_name"), t("sv.im1_desc"), "5"],
            [t("sv.im2_name"), t("sv.im2_desc"), "4"],
            [t("sv.im3_name"), t("sv.im3_desc"), "3"],
            [t("sv.im4_name"), t("sv.im4_desc"), "2"],
            [t("sv.im5_name"), t("sv.im5_desc"), "1"],
        ]
