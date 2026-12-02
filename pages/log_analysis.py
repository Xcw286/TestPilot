"""日志分析页 —— 自动化日志分析

关键字规则、文件收集与匹配逻辑直接复用 script/Log Check/log_checker_gui.py，
本页只负责把它嵌入 TestPilot 的界面风格中。
"""
import importlib.util
import os
import queue
import re
import sys
import threading

import customtkinter as ctk
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from config import (
    BG_COLOR, CARD_BG, TERMINAL_BG, ACCENT, ACCENT_END, ACCENT_LIGHT, ACCENT_HOVER,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT,
    RED, ORANGE,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from lang import t, get_lang

# 表格行最大显示条数（统计数字不受影响，防止超大日志卡顿）
MAX_TABLE_ROWS = 4000

# 与 Log Check 脚本一致的关键字行底色（浅色）
LIGHT_BGS = ["#FCE4EC", "#FBE9E7", "#E3F2FD", "#E8F5E9",
             "#F3E5F5", "#FFF3E0", "#E0F7FA", "#EFEBE9"]


# ══════════════════════════════════════════════════════════════════
#  Log Check 脚本加载（规则单一来源）
# ══════════════════════════════════════════════════════════════════
_LOG_CHECK_MOD = None
_LOG_CHECK_ERR = None


def _log_check_dir():
    """定位 script/Log Check 目录（兼容源码运行与 PyInstaller 打包）"""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for base in (getattr(sys, "_MEIPASS", ""), here):
        if not base:
            continue
        d = os.path.join(base, "script", "Log Check")
        if os.path.isfile(os.path.join(d, "log_checker_gui.py")):
            return d
    return ""


def load_log_checker():
    """动态加载 Log Check/log_checker_gui.py，返回模块对象"""
    global _LOG_CHECK_MOD, _LOG_CHECK_ERR
    if _LOG_CHECK_MOD is not None or _LOG_CHECK_ERR is not None:
        return _LOG_CHECK_MOD
    d = _log_check_dir()
    if not d:
        _LOG_CHECK_ERR = "script/Log Check/log_checker_gui.py not found"
        return None
    try:
        path = os.path.join(d, "log_checker_gui.py")
        spec = importlib.util.spec_from_file_location("testpilot_log_checker", path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["testpilot_log_checker"] = mod
        spec.loader.exec_module(mod)
        _LOG_CHECK_MOD = mod
    except Exception as e:
        _LOG_CHECK_ERR = f"{type(e).__name__}: {e}"
    return _LOG_CHECK_MOD


def _display_name(name, maxlen=30):
    """把脚本里的 [正则]/[字符串] 前缀按语言显示，并压缩超长的正则式"""
    if get_lang() == "en":
        name = name.replace("[正则]", "[regex]").replace("[字符串]", "[text]")
    body = name
    for pfx in ("[正则] ", "[字符串] ", "[regex] ", "[text] "):
        if body.startswith(pfx):
            body = body[len(pfx):]
            prefix = pfx
            break
    else:
        prefix = ""
    if len(body) > maxlen:
        body = body[:maxlen].rstrip() + "…"
    return prefix + body


class PageLogAnalysis(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master, fg_color=BG_COLOR, corner_radius=0)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=3)
        self.grid_rowconfigure(5, weight=2)

        self._lc = load_log_checker()
        self.keywords = [self._lc.Keyword(p, r) for p, r in self._lc.KEYWORDS] if self._lc else []
        self._perf_keys = list(self._lc.PERF_KEYWORDS) if self._lc else []

        self.results = []                 # List[Match]
        self._row_map = {}                # tree iid -> Match
        self._running = False
        self._q = queue.Queue()           # 后台线程 -> 主线程结果队列

        self._build_header()
        self._build_path_bar()
        self._build_info_row()
        self._build_status()
        self._build_table()
        self._build_highlight()

    # ── 顶部标题 ─────────────────────────────────────────────────
    def _build_header(self):
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=24, pady=(18, 6))

        ctk.CTkLabel(head, text=t("log.page_title"),
                     font=ctk.CTkFont(size=20, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left")

        badge_txt = (t("log.rule_src") if self._lc
                     else f"⚠ {_LOG_CHECK_ERR}")
        ctk.CTkLabel(head, text=badge_txt,
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_LIGHT if self._lc else RED,
                     fg_color=ACCENT_LIGHT if self._lc else "#FFF0F0",
                     corner_radius=RADIUS_SM, padx=10, pady=4).pack(side="right")

    # ── 路径 + 操作按钮 ──────────────────────────────────────────
    def _build_path_bar(self):
        bar = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=64)
        bar.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 10))
        bar.grid_propagate(False)
        bar.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(bar, text=t("log.log_path"),
                     font=ctk.CTkFont(size=13, family=FONT_UI),
                     text_color=TEXT_PRIMARY).grid(row=0, column=0, padx=(16, 6), pady=14)

        self._path_entry = ctk.CTkEntry(
            bar, height=34, corner_radius=RADIUS_SM,
            font=ctk.CTkFont(size=13, family=FONT_UI),
            placeholder_text=t("log.placeholder_path"))
        self._path_entry.grid(row=0, column=1, sticky="ew", padx=6, pady=14)

        ctk.CTkButton(bar, text=t("log.select_file"), width=88, height=34,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=13, family=FONT_UI),
                      command=self._pick_file).grid(row=0, column=2, padx=4, pady=14)

        ctk.CTkButton(bar, text=t("log.select_folder"), width=96, height=34,
                      corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=13, family=FONT_UI),
                      command=self._pick_folder).grid(row=0, column=3, padx=4, pady=14)

        self._btn_start = ctk.CTkButton(
            bar, text=t("log.start_check"), width=104, height=34, corner_radius=RADIUS_SM,
            fg_color=ACCENT, text_color="white", hover_color=ACCENT_END,
            font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
            command=self._run_check)
        self._btn_start.grid(row=0, column=4, padx=(6, 16), pady=14)

    # ── 关键字状态 + 性能指标 ────────────────────────────────────
    def _build_info_row(self):
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=2, column=0, sticky="ew", padx=24)
        row.grid_columnconfigure(0, weight=5)
        row.grid_columnconfigure(1, weight=4)

        # 关键字匹配状态
        kw_card = ctk.CTkFrame(row, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=136)
        kw_card.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        kw_card.grid_propagate(False)
        ctk.CTkLabel(kw_card, text=t("log.kw_status"),
                     font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(anchor="w", padx=14, pady=(10, 4))
        self._chips = ctk.CTkFrame(kw_card, fg_color="transparent")
        self._chips.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        # 性能指标统计
        perf_card = ctk.CTkFrame(row, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=136)
        perf_card.grid(row=0, column=1, sticky="nsew")
        perf_card.grid_propagate(False)
        ctk.CTkLabel(perf_card, text=t("log.perf_stats"),
                     font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(anchor="w", padx=14, pady=(10, 2))
        self._perf_box = ctk.CTkTextbox(perf_card, height=84, fg_color=BG_COLOR,
                                        text_color=TEXT_PRIMARY, wrap="word",
                                        font=ctk.CTkFont(size=11, family=FONT_MONO))
        self._perf_box.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        self._render_chips({})
        self._set_perf_text([f"{k}: {t('log.not_found')}" for k in self._perf_keys]
                            or [t("log.not_started")])

    # ── 状态行 ───────────────────────────────────────────────────
    def _build_status(self):
        self._status = ctk.CTkLabel(self, text=t("log.not_started"),
                                    font=ctk.CTkFont(size=13, family=FONT_UI),
                                    text_color=TEXT_LIGHT, anchor="w")
        self._status.grid(row=3, column=0, sticky="ew", padx=30, pady=(6, 4))

    # ── 匹配详情表格 ─────────────────────────────────────────────
    def _build_table(self):
        card = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        card.grid(row=4, column=0, sticky="nsew", padx=24, pady=4)
        card.grid_rowconfigure(1, weight=1)
        card.grid_columnconfigure(0, weight=1)

        bar = ctk.CTkFrame(card, fg_color="transparent", height=44)
        bar.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
        bar.grid_propagate(False)

        ctk.CTkLabel(bar, text=t("log.detail").strip(),
                     font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left", padx=(0, 14))

        ctk.CTkLabel(bar, text=t("log.kw_filter"),
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(side="left", padx=(0, 6))

        self._filter_values = [t("log.all_kw")] + [_display_name(k.name) for k in self.keywords]
        self._filter_menu = ctk.CTkOptionMenu(
            bar, values=self._filter_values or [t("log.all_kw")], width=210, height=30,
            corner_radius=RADIUS_MD, font=ctk.CTkFont(size=12, family=FONT_UI),
            fg_color=ACCENT_LIGHT, text_color=ACCENT,
            button_color="#B0BFF9", button_hover_color="#818CF8",
            dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY,
            dropdown_hover_color=ACCENT_LIGHT,
            dropdown_font=ctk.CTkFont(size=12, family=FONT_UI),
            command=lambda _: self._apply_filter())
        self._filter_menu.pack(side="left", padx=(0, 12))
        self._filter_menu.set(t("log.all_kw"))

        self._search_entry = ctk.CTkEntry(
            bar, width=240, height=30, corner_radius=RADIUS_SM, border_width=1,
            border_color="#D8DAE0", fg_color="white",
            font=ctk.CTkFont(size=12, family=FONT_UI),
            placeholder_text=t("log.search_log"))
        self._search_entry.pack(side="left")
        self._search_entry.bind("<KeyRelease>", lambda e: self._apply_filter())

        self._count_lbl = ctk.CTkLabel(bar, text="0",
                                       font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
                                       text_color=ACCENT, fg_color=ACCENT_LIGHT,
                                       corner_radius=RADIUS_SM, padx=10, pady=4)
        self._count_lbl.pack(side="right")

        tc = ctk.CTkFrame(card, fg_color="transparent")
        tc.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Auto.Treeview", background=CARD_BG, foreground=TEXT_PRIMARY,
                        fieldbackground=CARD_BG, rowheight=28, font=(FONT_MONO, 11))
        style.configure("Auto.Treeview.Heading", background=ACCENT_LIGHT, foreground=ACCENT,
                        font=(FONT_UI, 12, "bold"))
        style.map("Auto.Treeview", background=[("selected", ACCENT_LIGHT)])
        style.map("Auto.Treeview", foreground=[("selected", ACCENT)])

        cols = ("kw", "file", "line", "content")
        self._tree = ttk.Treeview(tc, columns=cols, show="headings", style="Auto.Treeview")
        for c, h, w in [("kw", t("log.col_kw2"), 240), ("file", t("log.col_file"), 150),
                        ("line", t("log.col_line"), 70), ("content", t("log.col_content"), 760)]:
            # 表头对齐方式与单元格保持一致，否则“居中表头 + 左对齐内容”会看着错位
            self._tree.heading(c, text=h, anchor="center" if c == "line" else "w")
            self._tree.column(c, width=w, minwidth=50,
                              anchor="center" if c == "line" else "w")
        for idx, kw in enumerate(self.keywords):
            self._tree.tag_configure(f"kw{idx}",
                                     background=LIGHT_BGS[idx % len(LIGHT_BGS)],
                                     foreground=self._kw_color(idx))
        self._tree.pack(fill="both", expand=True, side="left")
        sb = ctk.CTkScrollbar(tc, orientation="vertical", command=self._tree.yview)
        sb.pack(fill="y", side="right")
        self._tree.configure(yscrollcommand=sb.set)
        self._tree.bind("<<TreeviewSelect>>", lambda e: self._on_select())
        self._tree.bind("<Double-1>", lambda e: self._open_detail_popup())

    # ── 关键字高亮详情 ───────────────────────────────────────────
    def _build_highlight(self):
        card = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        card.grid(row=5, column=0, sticky="nsew", padx=24, pady=(6, 18))
        card.grid_rowconfigure(1, weight=1)
        card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(card, text=t("log.detail_title"),
                     font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).grid(row=0, column=0, sticky="w",
                                                   padx=14, pady=(10, 4))

        self._hl_text = tk.Text(card, height=8, font=("Consolas", 10), bg=TERMINAL_BG,
                                fg="#d4d4d4", relief="flat", state="disabled",
                                wrap="word", padx=10, pady=8, insertbackground="white")
        self._hl_text.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))

        for idx, _kw in enumerate(self.keywords):
            self._hl_text.tag_configure(f"hl_{idx}", foreground=self._kw_color(idx),
                                        font=("Consolas", 11, "bold"), background="#3A3F45")
        self._hl_text.configure(state="normal")
        self._hl_text.insert("end", t("log.detail_hint2"))
        self._hl_text.configure(state="disabled")

    # ══════════════════════════════════════════════════════════════
    #  工具方法
    # ══════════════════════════════════════════════════════════════
    def _kw_color(self, idx):
        colors = getattr(self._lc, "KEYWORD_COLORS", ["#E91E63"])
        return colors[idx % len(colors)]

    def _kw_index(self, name):
        for i, kw in enumerate(self.keywords):
            if kw.name == name:
                return i
        return 0

    def _set_perf_text(self, lines):
        self._perf_box.configure(state="normal")
        self._perf_box.delete("0.0", "end")
        self._perf_box.insert("end", "\n".join(lines))
        self._perf_box.configure(state="disabled")

    def _render_chips(self, counts):
        for w in self._chips.winfo_children():
            w.destroy()
        if not self.keywords:
            ctk.CTkLabel(self._chips, text=t("log.rule_missing"),
                         font=ctk.CTkFont(size=12, family=FONT_UI),
                         text_color=RED).grid(row=0, column=0, sticky="w", padx=4)
            return
        cols = 3
        for c in range(cols):
            self._chips.grid_columnconfigure(c, weight=1, uniform="chip")
        for i, kw in enumerate(self.keywords):
            cnt = counts.get(kw.name)
            short = _display_name(kw.name, maxlen=26)
            if cnt is None:
                text, bg, fg = f"{short}   {t('log.pending')}", "#F2F3F5", TEXT_SECONDARY
            elif cnt:
                text, bg, fg = f"{short}   {cnt}{t('log.hits_unit')}", "#EBFBEE", "#2B8A3E"
            else:
                text, bg, fg = f"{short}   ×", "#FFF0F0", RED
            ctk.CTkLabel(self._chips, text=text, corner_radius=RADIUS_SM,
                         fg_color=bg, text_color=fg, anchor="w",
                         font=ctk.CTkFont(size=11, weight="bold", family=FONT_UI),
                         padx=10, pady=6).grid(
                row=i // cols, column=i % cols, sticky="ew", padx=4, pady=3)

    # ══════════════════════════════════════════════════════════════
    #  选择路径 / 开始检查
    # ══════════════════════════════════════════════════════════════
    def _pick_file(self):
        path = filedialog.askopenfilename(
            title=t("log.hint_select"),
            filetypes=[(t("log.log_files"), "*.log *.txt"), (t("log.all_files"), "*.*")])
        if path:
            self._path_entry.delete(0, "end")
            self._path_entry.insert(0, path)

    def _pick_folder(self):
        path = filedialog.askdirectory(title=t("log.hint_select"))
        if path:
            self._path_entry.delete(0, "end")
            self._path_entry.insert(0, path)

    def _run_check(self):
        if self._running:
            return
        if not self._lc:
            messagebox.showerror(t("dlg.error"), f"{t('log.rule_missing')}\n{_LOG_CHECK_ERR}")
            return
        path = self._path_entry.get().strip()
        if not path:
            messagebox.showwarning(t("dlg.warning"), t("log.hint_start"))
            return
        if not os.path.exists(path):
            messagebox.showwarning(t("dlg.warning"), t("log.warn_path"))
            return

        self._running = True
        self._btn_start.configure(state="disabled", text=t("log.checking"))
        self._status.configure(text=t("log.status_analysis"), text_color=ORANGE)
        threading.Thread(target=self._do_check, args=(path,), daemon=True).start()
        # 主线程轮询结果，避免跨线程操作 Tk 控件
        self.after(80, self._poll_result)

    def _do_check(self, path):
        try:
            files = self._lc.collect_files(path)
            if not files:
                self._q.put(("err", t("log.warn_no_log2")))
                return
            results = self._lc.search_files(files, self.keywords)
        except Exception as e:
            self._q.put(("err", t("log.error_read").format(e=e)))
            return
        self._q.put(("ok", files, results))

    def _poll_result(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        try:
            payload = self._q.get_nowait()
        except queue.Empty:
            self.after(80, self._poll_result)
            return
        if payload[0] == "ok":
            self._render_results(payload[1], payload[2])
        else:
            self._finish_error(payload[1])

    def _finish_error(self, msg):
        self._running = False
        self._btn_start.configure(state="normal", text=t("log.start_check"))
        self._status.configure(text=msg, text_color=RED)

    # ══════════════════════════════════════════════════════════════
    #  结果渲染
    # ══════════════════════════════════════════════════════════════
    def _render_results(self, files, results):
        self._running = False
        self._btn_start.configure(state="normal", text=t("log.start_check"))
        self.results = results

        counts = {kw.name: 0 for kw in self.keywords}
        for r in results:
            if r.keyword in counts:
                counts[r.keyword] += 1
        self._render_chips(counts)

        # 性能指标
        perf_lines = []
        for key in self._perf_keys:
            vals = []
            for r in results:
                if key not in r.keyword:
                    continue
                m = re.search(rf"{re.escape(key)}\s*[=:\s]\s*([\d.]+)", r.content, re.I)
                if m:
                    try:
                        vals.append(float(m.group(1)))
                    except ValueError:
                        pass
            if not vals:
                hit = any(key in r.keyword for r in results)
                perf_lines.append(f"{key}: {t('log.no_value') if hit else t('log.not_found')}")
            else:
                preview = ", ".join(f"{v:.2f}" for v in vals[:8])
                more = ", ..." if len(vals) > 8 else ""
                perf_lines.append(
                    f"{key}: n={len(vals)}  {t('log.avg')}={sum(vals) / len(vals):.2f}")
                perf_lines.append(f"    [{preview}{more}]")
        self._set_perf_text(perf_lines)

        found = sum(1 for c in counts.values() if c)
        self._status.configure(
            text=t("log.status_scan").format(f=len(files), n=len(results),
                                             ok=found, x=len(self.keywords) - found),
            text_color=TEXT_SECONDARY)
        self._apply_filter()

        self._hl_text.configure(state="normal")
        self._hl_text.delete("1.0", "end")
        self._hl_text.insert("end", t("log.detail_hint2"))
        self._hl_text.configure(state="disabled")

    def _apply_filter(self):
        kw_sel = self._filter_menu.get() if hasattr(self, "_filter_menu") else t("log.all_kw")
        q = self._search_entry.get().strip().lower() if hasattr(self, "_search_entry") else ""

        filtered = []
        for r in self.results:
            if kw_sel != t("log.all_kw") and _display_name(r.keyword) != kw_sel:
                continue
            if q and q not in r.content.lower() and q not in str(r.line_no):
                continue
            filtered.append(r)

        for iid in self._tree.get_children():
            self._tree.delete(iid)
        self._row_map.clear()

        shown = filtered[:MAX_TABLE_ROWS]
        for r in shown:
            idx = self._kw_index(r.keyword)
            iid = self._tree.insert(
                "", "end",
                values=(_display_name(r.keyword), os.path.basename(r.file), r.line_no,
                        r.content.strip()[:300]),
                tags=(f"kw{idx}",))
            self._row_map[iid] = r

        total = len(self.results)
        if len(filtered) > len(shown):
            self._count_lbl.configure(
                text=t("log.count_capped").format(a=len(shown), b=len(filtered)))
        elif len(filtered) == total:
            self._count_lbl.configure(text=f"{total}")
        else:
            self._count_lbl.configure(text=f"{len(filtered)} / {total}")

    # ══════════════════════════════════════════════════════════════
    #  行交互
    # ══════════════════════════════════════════════════════════════
    def _on_select(self):
        sel = self._tree.selection()
        if not sel:
            return
        r = self._row_map.get(sel[0])
        if r is None:
            return
        content = r.content

        self._hl_text.configure(state="normal")
        self._hl_text.delete("1.0", "end")
        self._hl_text.insert("1.0", content)

        for idx, kw in enumerate(self.keywords):
            tag = f"hl_{idx}"
            if kw.is_regex and kw._compiled:
                for m in kw._compiled.finditer(content):
                    self._hl_text.tag_add(tag, f"1.0+{m.start()}c", f"1.0+{m.end()}c")
            else:
                pos = "1.0"
                while True:
                    pos = self._hl_text.search(kw.pattern, pos, stopindex="end", nocase=True)
                    if not pos:
                        break
                    end = f"{pos}+{len(kw.pattern)}c"
                    self._hl_text.tag_add(tag, pos, end)
                    pos = end

        self._hl_text.configure(state="disabled")

    def _open_detail_popup(self):
        sel = self._tree.selection()
        if not sel:
            return
        r = self._row_map.get(sel[0])
        if r is None:
            return

        win = ctk.CTkToplevel(self)
        win.title(t("log.title_match"))
        win.geometry("760x380")
        win.transient(self.winfo_toplevel())
        try:
            win.attributes("-topmost", True)
            win.lift()
            win.after(150, lambda: win.attributes("-topmost", False))
        except Exception:
            pass

        ctk.CTkLabel(
            win,
            text=f"{t('log.col_kw2')}: {_display_name(r.keyword)}    "
                 f"{t('log.col_file')}: {os.path.basename(r.file)}    "
                 f"{t('log.col_line')}: {r.line_no}",
            font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
            text_color=TEXT_PRIMARY).pack(anchor="w", padx=16, pady=(14, 6))

        box = ctk.CTkTextbox(win, fg_color=TERMINAL_BG, text_color="#C8D6E5",
                             font=ctk.CTkFont(size=12, family=FONT_MONO), wrap="word")
        box.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        box.insert("end", r.content)

        def _copy():
            self.clipboard_clear()
            self.clipboard_append(r.content)
            btn.configure(text=t("log.copied"))
            win.after(1000, lambda: btn.configure(text=t("log.copy")))

        btn = ctk.CTkButton(win, text=t("log.copy"), width=100, height=32,
                            corner_radius=RADIUS_SM, fg_color=ACCENT, hover_color=ACCENT_END,
                            font=ctk.CTkFont(size=12, family=FONT_UI), command=_copy)
        btn.pack(anchor="e", padx=16, pady=(0, 14))
