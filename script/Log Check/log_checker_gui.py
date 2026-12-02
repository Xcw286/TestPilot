import re, os, glob
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from dataclasses import dataclass, field
from typing import List, Dict

# 关键字高亮颜色配置
KEYWORD_COLORS = [
    "#e91e63",  # 粉红
    "#ff5722",  # 深橙
    "#2196f3",  # 蓝色
    "#4caf50",  # 绿色
    "#9c27b0",  # 紫色
    "#ff9800",  # 橙色
    "#00bcd4",  # 青色
    "#795548",  # 棕色
]

# 关键字配置: (模式, 是否正则)
KEYWORDS = [
    ("sceneMode", False), ("_TEMP", False),
    (r"FaceBeauty|BeautyMode|PortraitBeauty|AIBeauty|BeautyShot|beauty_mode|portrait_mode", True),
    ("mirror image to JPG image", False),
    ("TOTAL_CAPTURE_TIME_O", False), ("SHOT_TO_SHOT_UI_O", False),
]
PERF_KEYWORDS = ["TOTAL_CAPTURE_TIME_O", "SHOT_TO_SHOT_UI_O"]

@dataclass
class Keyword:
    pattern: str
    is_regex: bool
    _compiled: re.Pattern = field(default=None, init=False, repr=False)
    
    def __post_init__(self):
        if self.is_regex:
            self._compiled = re.compile(self.pattern, re.IGNORECASE)
    
    def match(self, text: str) -> bool:
        return self._compiled.search(text) is not None if self._compiled else self.pattern in text
    
    @property
    def name(self) -> str:
        return f"[正则] {self.pattern}" if self.is_regex else f"[字符串] {self.pattern}"

@dataclass
class Match:
    file: str
    line_no: int
    content: str
    keyword: str

def collect_files(path: str) -> List[str]:
    if os.path.isfile(path): return [path]
    if os.path.isdir(path):
        return sorted(f for ext in ("*.txt", "*.log") for f in glob.glob(os.path.join(path, "**", ext), recursive=True))
    return sorted(glob.glob(path, recursive=True))

def search_files(files: List[str], keywords: List[Keyword]) -> List[Match]:
    results = []
    for fp in files:
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                for no, line in enumerate(f, 1):
                    for kw in keywords:
                        if kw.match(line):
                            results.append(Match(fp, no, line.rstrip("\n\r"), kw.name))
        except Exception as e:
            print(f"[错误] {fp}: {e}")
    return results

class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Log 自检工具")
        self.root.geometry("960x780")
        self.root.minsize(800, 600)
        self.root.configure(bg="#f5f5f5")
        
        # 跨平台字体
        import sys
        if sys.platform == "win32":
            self.font_name = "微软雅黑"
        elif sys.platform == "darwin":
            self.font_name = "PingFang SC"
        else:
            self.font_name = "WenQuanYi Zen Hei"
        
        self.keywords = [Keyword(p, r) for p, r in KEYWORDS]
        self.results: List[Match] = []
        self.kw_labels: Dict[str, tk.Label] = {}
        self._build_ui()

    def _build_ui(self):
        BG, CARD = "#f5f5f5", "#ffffff"
        font_ui = (self.font_name, 10)
        font_btn = (self.font_name, 9)
        font_bold = (self.font_name, 10, "bold")
        
        # 顶部：路径选择
        top = tk.Frame(self.root, bg=CARD)
        top.pack(fill="x", padx=10, pady=(10, 5))
        tk.Label(top, text="日志路径:", font=font_ui, bg=CARD).pack(side="left", padx=(10, 5), pady=8)
        self.path_var = tk.StringVar()
        tk.Entry(top, textvariable=self.path_var, font=("Consolas", 10), relief="solid", bd=1).pack(side="left", fill="x", expand=True, padx=5, pady=8)
        btn_kw = {"relief": "flat", "cursor": "hand2", "bd": 0, "padx": 12, "pady": 4}
        tk.Button(top, text="选择文件", command=self._select_file, bg="#1976d2", fg="white", font=font_btn, **btn_kw).pack(side="left", padx=2, pady=8)
        tk.Button(top, text="选择文件夹", command=self._select_dir, bg="#1976d2", fg="white", font=font_btn, **btn_kw).pack(side="left", padx=2, pady=8)
        tk.Button(top, text="开始检查", command=self._run_check, bg="#2e7d32", fg="white",
                  font=font_bold, relief="flat", cursor="hand2", bd=0, padx=16, pady=4).pack(side="left", padx=(8, 10), pady=8)

        # 关键字状态
        kw_frame = tk.LabelFrame(self.root, text=" 关键字匹配状态 ", font=font_bold, bg=CARD, relief="groove", bd=2)
        kw_frame.pack(fill="x", padx=10, pady=5)
        self.kw_status = tk.Frame(kw_frame, bg=CARD)
        self.kw_status.pack(fill="x", padx=8, pady=6)

        # 性能指标
        perf_frame = tk.LabelFrame(self.root, text=" 性能指标统计 ", font=font_bold, bg=CARD, relief="groove", bd=2)
        perf_frame.pack(fill="x", padx=10, pady=5)
        self.perf_text = tk.Text(perf_frame, height=4, font=("Consolas", 9), bg="#fafafa", relief="flat", state="disabled")
        self.perf_text.pack(fill="x", padx=8, pady=6)

        # 摘要
        self.summary = tk.Label(self.root, text="请选择日志文件或文件夹后开始检查", font=font_ui, bg=CARD, fg="#555", anchor="w")
        self.summary.pack(fill="x", padx=10, pady=5)

        # 详情表格
        detail = tk.LabelFrame(self.root, text=" 匹配详情 ", font=font_bold, bg=CARD, relief="groove", bd=2)
        detail.pack(fill="both", expand=True, padx=10, pady=(5, 10))
        cols = ("keyword", "file", "line", "content")
        self.tree = ttk.Treeview(detail, columns=cols, show="headings", height=15)
        for c, w, t in [("keyword", 180, "匹配关键字"), ("file", 160, "文件"), ("line", 60, "行号"), ("content", 500, "日志内容")]:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, minwidth=w//2, anchor="center" if c == "line" else "w")
        sb = ttk.Scrollbar(detail, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=6)
        sb.pack(side="right", fill="y", padx=(0, 8), pady=6)
        self.tree.tag_configure("even", background="#f9f9f9")

        # 为不同关键字配置行颜色标签
        self._kw_color_map: Dict[str, str] = {}
        # 浅色背景映射（用于表格行）
        light_bgs = ["#fce4ec", "#fbe9e7", "#e3f2fd", "#e8f5e9", "#f3e5f5", "#fff3e0", "#e0f7fa", "#efebe9"]
        for idx, kw in enumerate(self.keywords):
            color = KEYWORD_COLORS[idx % len(KEYWORD_COLORS)]
            self._kw_color_map[kw.name] = color
            tag_name = f"kw_{idx}"
            self.tree.tag_configure(tag_name, background=light_bgs[idx % len(light_bgs)], foreground=color, font=(self.font_name, 9, "bold"))

        # 关键字高亮详情面板
        hl_frame = tk.LabelFrame(self.root, text=" 关键字高亮详情 (点击表格行查看) ", font=font_bold, bg=CARD, relief="groove", bd=2)
        hl_frame.pack(fill="x", padx=10, pady=(0, 10))
        self.hl_text = tk.Text(hl_frame, height=4, font=("Consolas", 10), bg="#1e1e1e", fg="#d4d4d4",
                               relief="flat", state="disabled", wrap="word", padx=8, pady=6,
                               insertbackground="white")
        self.hl_text.pack(fill="x", padx=8, pady=6)
        # 绑定选中事件
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # 初始化关键字卡片
        for kw in self.keywords:
            lbl = tk.Label(self.kw_status, text=f"  {kw.name}  ──  待检查  ", font=(self.font_name, 9),
                           bg="#e0e0e0", fg="#666", relief="groove", bd=1, padx=8, pady=4)
            lbl.pack(side="left", padx=4, pady=2)
            self.kw_labels[kw.name] = lbl

    def _select_file(self):
        if p := filedialog.askopenfilename(title="选择日志文件", filetypes=[("日志文件", "*.txt *.log"), ("所有文件", "*.*")]):
            self.path_var.set(p)

    def _select_dir(self):
        if p := filedialog.askdirectory(title="选择日志文件夹"):
            self.path_var.set(p)

    def _run_check(self):
        path = self.path_var.get().strip()
        if not path or not os.path.exists(path):
            messagebox.showwarning("提示" if path else "提示", "路径不存在！" if path and not os.path.exists(path) else "请先选择日志文件！")
            return
        
        files = collect_files(path)
        if not files:
            messagebox.showwarning("提示", f"未找到 .txt / .log 文件：\n{path}")
            return

        self.results = search_files(files, self.keywords)
        counts = {kw.name: sum(1 for r in self.results if r.keyword == kw.name) for kw in self.keywords}

        # 更新卡片
        for kw in self.keywords:
            c = counts[kw.name]
            self.kw_labels[kw.name].configure(
                text=f"  {kw.name}  ──  找到 {c} 处  " if c else f"  {kw.name}  ──  未找到  ",
                bg="#e8f5e9" if c else "#ffebee", fg="#2e7d32" if c else "#c62828", font=(self.font_name, 9, "bold"))

        found = sum(1 for c in counts.values() if c > 0)
        self.summary.configure(text=f"扫描 {len(files)} 个文件 | {len(self.results)} 条匹配 | [OK] {found} 个 | [X] {len(self.keywords)-found} 个")

        # 更新表格
        for item in self.tree.get_children(): self.tree.delete(item)
        for i, r in enumerate(self.results):
            kw_idx = next((j for j, kw in enumerate(self.keywords) if kw.name == r.keyword), 0)
            tag_name = f"kw_{kw_idx}"
            self.tree.insert("", "end", values=(r.keyword, os.path.basename(r.file), r.line_no, r.content[:200]), tags=(tag_name,))

        # 性能统计
        self.perf_text.configure(state="normal")
        self.perf_text.delete("1.0", "end")
        for kw_name in PERF_KEYWORDS:
            vals = [float(m.group(1)) for r in self.results if kw_name in r.keyword 
                    for m in [re.search(rf"{re.escape(kw_name)}\s*[=:\s]\s*([\d.]+)", r.content, re.I)] if m]
            if not vals:
                self.perf_text.insert("end", f"{kw_name}: {'未找到' if not any(kw_name in r.keyword for r in self.results) else '未能提取数值'}\n")
            else:
                avg = sum(vals)/len(vals)
                vals_str = ", ".join(f"{v:.2f}" for v in vals)
                self.perf_text.insert("end", f"{kw_name}: 共 {len(vals)} 个数据 [{vals_str}]，平均值 = {avg:.2f}\n")
        self.perf_text.configure(state="disabled")

        # 清空高亮详情
        self.hl_text.configure(state="normal")
        self.hl_text.delete("1.0", "end")
        self.hl_text.insert("end", "[ Click row to view detail ]")
        self.hl_text.configure(state="disabled")

        # 未找到提示
        not_found = [kw.name for kw in self.keywords if counts[kw.name] == 0]
        if not_found:
            messagebox.showinfo("未找到关键字", "以下关键字在日志中未找到：\n\n" + "\n".join(f"  [X] {n}" for n in not_found))

    def _on_select(self, event):
        sel = self.tree.selection()
        if not sel:
            return
        item = self.tree.item(sel[0])
        values = item["values"]
        if not values or len(values) < 4:
            return
        keyword_name = values[0]
        content = str(values[3])
        # 找到对应的完整内容
        idx = self.tree.index(sel[0])
        if 0 <= idx < len(self.results):
            content = self.results[idx].content

        self.hl_text.configure(state="normal")
        self.hl_text.delete("1.0", "end")

        # 查找内容中所有关键字并高亮
        color = self._kw_color_map.get(keyword_name, "#ffeb3b")
        tag_name = "hl_match"
        self.hl_text.tag_configure(tag_name, foreground=color, font=("Consolas", 11, "bold"),
                                   background="#3a3a3a")
        # 也配置其他关键字的颜色标签
        for kw in self.keywords:
            kw_color = self._kw_color_map[kw.name]
            t_name = f"hl_{id(kw)}"
            self.hl_text.tag_configure(t_name, foreground=kw_color, font=("Consolas", 11, "bold"),
                                       background="#3a3a3a")

        # 先插入全文
        self.hl_text.insert("1.0", content)

        # 对所有关键字进行高亮标记
        for kw in self.keywords:
            t_name = f"hl_{id(kw)}"
            if kw.is_regex and kw._compiled:
                for m in kw._compiled.finditer(content):
                    start = f"1.0+{m.start()}c"
                    end = f"1.0+{m.end()}c"
                    self.hl_text.tag_add(t_name, start, end)
            else:
                pos = "1.0"
                while True:
                    pos = self.hl_text.search(kw.pattern, pos, stopindex="end", nocase=True)
                    if not pos:
                        break
                    end = f"{pos}+{len(kw.pattern)}c"
                    self.hl_text.tag_add(t_name, pos, end)
                    pos = end

        self.hl_text.configure(state="disabled")

def main():
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except: pass
    App(tk.Tk())
    tk.mainloop()

if __name__ == "__main__":
    main()
