#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Logcat Inspector - 实时 ADB logcat 抓取与检查工具
支持多设备选择、级别/Tag/关键字过滤、颜色高亮、搜索、导出
"""

import re
import os
import sys
import threading
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime
from collections import defaultdict


# ── 颜色配置 ──────────────────────────────────────────────────────────────
LEVEL_COLORS = {
    "V": "#9E9E9E",  # Verbose - gray
    "D": "#42A5F5",  # Debug   - blue
    "I": "#66BB6A",  # Info    - green
    "W": "#FFA726",  # Warn    - orange
    "E": "#EF5350",  # Error   - red
    "F": "#D32F2F",  # Fatal   - dark red
}
LEVEL_NAMES = {"V": "Verbose", "D": "Debug", "I": "Info",
               "W": "Warn", "E": "Error", "F": "Fatal"}
LEVEL_TAGS = {k: f"lv_{k}" for k in LEVEL_COLORS}
BG_DARK = "#1E1E1E"
FG_DEFAULT = "#D4D4D4"


# ── ADB 工具类 ────────────────────────────────────────────────────────────
class ADBHelper:
    """封装的 ADB 操作"""

    @staticmethod
    def _find_adb():
        """查找 adb 可执行文件"""
        # 优先使用环境变量 ANDROID_ADB
        env_adb = os.environ.get("ANDROID_ADB")
        if env_adb and os.path.isfile(env_adb):
            return env_adb
        # 其次查找 PATH
        for p in os.environ.get("PATH", "").split(os.pathsep):
            candidate = os.path.join(p, "adb.exe")
            if os.path.isfile(candidate):
                return candidate
            candidate = os.path.join(p, "adb")
            if os.path.isfile(candidate):
                return candidate
        return "adb"  # 退回默认

    ADB_PATH = _find_adb.__func__()

    @classmethod
    def list_devices(cls):
        """列出已连接设备，返回 [(serial, state, model), ...]"""
        try:
            result = subprocess.run(
                [cls.ADB_PATH, "devices", "-l"],
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
            devices = []
            for line in result.stdout.strip().splitlines()[1:]:
                line = line.strip()
                if not line:
                    continue
                parts = line.split()
                serial = parts[0]
                state = parts[1] if len(parts) > 1 else "unknown"
                model = ""
                for p in parts[2:]:
                    if p.startswith("model:"):
                        model = p.replace("model:", "").replace("_", " ")
                        break
                devices.append((serial, state, model))
            return devices
        except Exception:
            return []

    @classmethod
    def clear_logcat(cls, serial):
        """清空设备 logcat 缓冲区"""
        try:
            subprocess.run(
                [cls.ADB_PATH, "-s", serial, "logcat", "-c"],
                capture_output=True, timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
            return True
        except Exception:
            return False

    @classmethod
    def start_logcat(cls, serial, filter_spec=""):
        """启动 logcat 进程，返回 Popen 对象"""
        cmd = [cls.ADB_PATH, "-s", serial, "logcat", "-v", "threadtime"]
        if filter_spec:
            cmd.append(filter_spec)
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                bufsize=1,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
            return proc
        except Exception:
            return None


# ── 主应用 ────────────────────────────────────────────────────────────────
class LogcatInspector:
    """Logcat 实时抓取与检查工具"""

    # ── logcat 行解析 ──────────────────────────────────────────────────
    # threadtime 格式: "07-28 10:00:00.123  1234  5678 I Camera: message"
    _LOGCAT_RE = re.compile(
        r"^\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\.\d+\s+\d+\s+\d+\s+([V D I W E F])\s+"
    )

    @classmethod
    def _parse_level(cls, line: str) -> str:
        """从 logcat 行提取日志级别，默认 'I'"""
        m = cls._LOGCAT_RE.match(line)
        return m.group(1) if m else "I"

    # ── 初始化 ─────────────────────────────────────────────────────────
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Logcat Inspector - ADB 日志抓取检查工具")
        self.root.geometry("1150x780")
        self.root.minsize(900, 600)
        self.root.configure(bg="#f5f5f5")

        # 跨平台字体
        if sys.platform == "win32":
            self.font_family = "微软雅黑"
        elif sys.platform == "darwin":
            self.font_family = "PingFang SC"
        else:
            self.font_family = "WenQuanYi Zen Hei"

        # 状态变量
        self._capturing = False
        self._processes: dict[str, subprocess.Popen] = {}
        self._line_count = 0
        self._auto_scroll = tk.BooleanVar(value=True)
        self._filter_text = ""
        self._last_search = ""
        self._device_vars: dict[str, tk.BooleanVar] = {}

        # 构建 UI
        self._build_ui()
        self._refresh_devices()

    # ── UI 构建 ────────────────────────────────────────────────────────
    def _build_ui(self):
        BG = "#f5f5f5"
        CARD = "#ffffff"
        f_ui = (self.font_family, 10)
        f_btn = (self.font_family, 9)
        f_bold = (self.font_family, 10, "bold")

        # ═══ 顶部工具栏 ════════════════════════════════════════════════
        toolbar = tk.Frame(self.root, bg=CARD)
        toolbar.pack(fill="x", padx=10, pady=(10, 5))

        btn_cfg = {"relief": "flat", "cursor": "hand2", "bd": 0, "padx": 12, "pady": 4}

        tk.Button(toolbar, text="🔄 刷新设备", bg="#1976D2", fg="white",
                  font=f_btn, command=self._refresh_devices, **btn_cfg
                  ).pack(side="left", padx=2, pady=6)

        self._btn_start = tk.Button(toolbar, text="▶ 开始抓取", bg="#2E7D32", fg="white",
                                    font=f_bold, command=self._start_capture, **btn_cfg)
        self._btn_start.pack(side="left", padx=2, pady=6)

        self._btn_stop = tk.Button(toolbar, text="⏹ 停止抓取", bg="#C62828", fg="white",
                                   font=f_bold, command=self._stop_capture,
                                   state="disabled", **btn_cfg)
        self._btn_stop.pack(side="left", padx=2, pady=6)

        tk.Button(toolbar, text="🗑 清空", bg="transparent", fg="#555",
                  font=f_btn, command=self._clear_log, **btn_cfg
                  ).pack(side="left", padx=2, pady=6)

        tk.Button(toolbar, text="💾 导出", bg="#1565C0", fg="white",
                  font=f_btn, command=self._export_log, **btn_cfg
                  ).pack(side="left", padx=2, pady=6)

        # 自动滚动
        tk.Checkbutton(toolbar, text="自动滚动", variable=self._auto_scroll,
                       font=f_ui, bg=CARD, fg="#333",
                       selectcolor="#E3F2FD"
                       ).pack(side="left", padx=(12, 2), pady=6)

        # 清空缓冲区按钮
        tk.Button(toolbar, text="🧹 清除设备 Logcat", bg="#6A1B9A", fg="white",
                  font=f_btn, command=self._clear_device_logcat, **btn_cfg
                  ).pack(side="left", padx=2, pady=6)

        # 状态标签
        self._status_lbl = tk.Label(toolbar, text="正在检测设备...",
                                    font=f_ui, bg=CARD, fg="#888")
        self._status_lbl.pack(side="right", padx=14, pady=6)

        # ═══ 过滤器区域 ════════════════════════════════════════════════
        filter_frame = tk.LabelFrame(self.root, text=" 过滤器 ", font=f_bold,
                                     bg=CARD, relief="groove", bd=2)
        filter_frame.pack(fill="x", padx=10, pady=5)

        inner = tk.Frame(filter_frame, bg=CARD)
        inner.pack(fill="x", padx=8, pady=6)

        # 级别过滤
        tk.Label(inner, text="级别:", font=f_ui, bg=CARD, fg="#333"
                 ).pack(side="left", padx=(0, 4))
        self._level_var = tk.StringVar(value="全部")
        level_menu = ttk.Combobox(inner, textvariable=self._level_var, width=10,
                                  font=("Consolas", 10), state="readonly")
        level_menu["values"] = ("全部", "Verbose", "Debug", "Info", "Warn", "Error", "Fatal")
        level_menu.pack(side="left", padx=(0, 12))

        # Tag 过滤
        tk.Label(inner, text="Tag:", font=f_ui, bg=CARD, fg="#333"
                 ).pack(side="left", padx=(0, 4))
        self._tag_var = tk.StringVar()
        tk.Entry(inner, textvariable=self._tag_var, width=20,
                 font=("Consolas", 10), relief="solid", bd=1
                 ).pack(side="left", padx=(0, 12))

        # 关键字过滤
        tk.Label(inner, text="关键字:", font=f_ui, bg=CARD, fg="#333"
                 ).pack(side="left", padx=(0, 4))
        self._keyword_var = tk.StringVar()
        kw_entry = tk.Entry(inner, textvariable=self._keyword_var, width=25,
                            font=("Consolas", 10), relief="solid", bd=1)
        kw_entry.pack(side="left", padx=(0, 12))
        kw_entry.bind("<KeyRelease>", lambda e: self._apply_keyword_filter())

        # 设备选择提示
        self._dev_info = tk.Label(inner, text="(未选择设备)", font=f_ui, bg=CARD, fg="#888")
        self._dev_info.pack(side="right", padx=8)

        # ═══ 主区域: 左侧设备 + 右侧日志 ═══════════════════════════════
        paned = tk.PanedWindow(self.root, orient="horizontal", bg=BG, sashwidth=4, sashrelief="ridge")
        paned.pack(fill="both", expand=True, padx=10, pady=5)

        # ─── 左侧: 设备列表 ────────────────────────────────────────────
        dev_container = tk.Frame(paned, bg=CARD)
        dev_header = tk.Frame(dev_container, bg=CARD)
        dev_header.pack(fill="x", padx=8, pady=(8, 2))
        tk.Label(dev_header, text="📱 已连接设备", font=f_bold, bg=CARD, fg="#333"
                 ).pack(side="left")
        self._dev_count = tk.Label(dev_header, text="", font=(self.font_family, 9),
                                   bg=CARD, fg="#888")
        self._dev_count.pack(side="right")

        # 设备列表滚动区
        self._dev_canvas = tk.Canvas(dev_container, bg=CARD, highlightthickness=0, width=220)
        self._dev_scroll = ttk.Scrollbar(dev_container, orient="vertical",
                                         command=self._dev_canvas.yview)
        self._dev_inner = tk.Frame(self._dev_canvas, bg=CARD)
        self._dev_inner.bind("<Configure>",
                             lambda e: self._dev_canvas.configure(scrollregion=self._dev_canvas.bbox("all")))
        self._dev_canvas.create_window((0, 0), window=self._dev_inner, anchor="nw", tags="inner")
        self._dev_canvas.configure(yscrollcommand=self._dev_scroll.set)
        self._dev_canvas.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        self._dev_scroll.pack(side="right", fill="y", pady=8, padx=(0, 8))

        # 绑定鼠标滚轮
        def _on_mousewheel(event):
            self._dev_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        self._dev_canvas.bind_all("<MouseWheel>", _on_mousewheel, add="+")

        # 全选 / 取消全选
        sel_frame = tk.Frame(dev_container, bg=CARD)
        sel_frame.pack(fill="x", padx=8, pady=(0, 8))
        tk.Button(sel_frame, text="全选", bg="#E3F2FD", fg="#1976D2",
                  font=f_btn, relief="flat", cursor="hand2", bd=0, padx=12, pady=2,
                  command=self._select_all_devices
                  ).pack(side="left", padx=2)
        tk.Button(sel_frame, text="取消", bg="#F5F5F5", fg="#666",
                  font=f_btn, relief="flat", cursor="hand2", bd=0, padx=12, pady=2,
                  command=self._deselect_all_devices
                  ).pack(side="left", padx=2)

        paned.add(dev_container, stretch="never")

        # ─── 右侧: 日志输出 ────────────────────────────────────────────
        log_container = tk.Frame(paned, bg=CARD)
        log_container.grid_rowconfigure(1, weight=1)
        log_container.grid_columnconfigure(0, weight=1)

        # 日志头
        log_header = tk.Frame(log_container, bg=CARD)
        log_header.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 4))
        tk.Label(log_header, text="📋 实时日志", font=f_bold, bg=CARD, fg="#333"
                 ).pack(side="left")
        self._line_count_lbl = tk.Label(log_header, text="0 行", font=f_ui,
                                        bg=CARD, fg="#888")
        self._line_count_lbl.pack(side="right")

        # 日志文本框
        text_container = tk.Frame(log_container, bg=BG_DARK, relief="flat", bd=0)
        text_container.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        text_container.grid_rowconfigure(0, weight=1)
        text_container.grid_columnconfigure(0, weight=1)

        self._log_text = tk.Text(
            text_container,
            wrap="word",
            font=("Consolas", 10),
            bg=BG_DARK,
            fg=FG_DEFAULT,
            insertbackground="white",
            selectbackground="#264F78",
            relief="flat",
            padx=8,
            pady=6,
            state="disabled",
        )
        self._log_text.grid(row=0, column=0, sticky="nsew")

        # 滚动条
        log_scroll = ttk.Scrollbar(text_container, orient="vertical",
                                   command=self._log_text.yview)
        log_scroll.grid(row=0, column=1, sticky="ns")
        self._log_text.configure(yscrollcommand=log_scroll.set)

        # 配置日志级别标签（颜色）
        for level, color in LEVEL_COLORS.items():
            self._log_text.tag_configure(LEVEL_TAGS[level], foreground=color)
        self._log_text.tag_configure("device_tag", foreground="#CE93D8", font=("Consolas", 10, "bold"))
        self._log_text.tag_configure("filter_highlight", background="#FFEB3B", foreground="#000000")
        self._log_text.tag_configure("timestamp", foreground="#888888")

        paned.add(log_container, stretch="always")

        # ═══ 底栏 ══════════════════════════════════════════════════════
        self._bottom_lbl = tk.Label(
            self.root,
            text="[LOGCAT] 就绪 - 请选择设备后点击「开始抓取」",
            font=("Consolas", 10),
            bg=CARD, fg="#888", anchor="w", padx=14, pady=4
        )
        self._bottom_lbl.pack(fill="x", padx=10, pady=(0, 10))

    # ── 设备管理 ───────────────────────────────────────────────────────
    def _refresh_devices(self):
        """刷新设备列表"""
        self._status_lbl.configure(text="正在检测设备...", fg="#FFA000")
        # 清除旧设备项
        for w in self._dev_inner.winfo_children():
            w.destroy()
        self._device_vars.clear()

        def _do():
            devices = ADBHelper.list_devices()
            self.root.after(0, lambda: self._update_device_list(devices))
        threading.Thread(target=_do, daemon=True).start()

    def _update_device_list(self, devices):
        """更新设备列表 UI"""
        for w in self._dev_inner.winfo_children():
            w.destroy()
        self._device_vars.clear()

        if not devices:
            lbl = tk.Label(
                self._dev_inner,
                text="⚠ 未检测到设备\n\n请确认:\n• USB 调试已开启\n• adb 已添加到 PATH\n• 设备已授权",
                font=(self.font_family, 9),
                bg="#ffffff", fg="#999", justify="left"
            )
            lbl.pack(pady=30, padx=10)
            self._status_lbl.configure(text="未检测到设备", fg="#C62828")
            self._dev_info.configure(text="(无设备)")
            self._dev_count.configure(text="0 台")
            return

        online_count = 0
        for serial, state, model in devices:
            is_online = (state == "device")
            if is_online:
                online_count += 1
            var = tk.BooleanVar(value=is_online)
            self._device_vars[serial] = var

            card = tk.Frame(self._dev_inner, bg="#E8F5E9" if is_online else "#F5F5F5",
                            relief="groove", bd=1, padx=6, pady=4)
            card.pack(fill="x", padx=4, pady=2)

            # 复选框
            cb = tk.Checkbutton(
                card, variable=var,
                bg=card["bg"], fg="#333", activebackground=card["bg"],
                selectcolor="#C8E6C9" if is_online else "#E0E0E0"
            )
            cb.pack(side="left")

            info_frame = tk.Frame(card, bg=card["bg"])
            info_frame.pack(side="left", fill="both", expand=True)

            name = model if model else serial
            tk.Label(info_frame, text=name, font=(self.font_family, 10, "bold"),
                     bg=card["bg"], fg="#333", anchor="w"
                     ).pack(anchor="w")
            tk.Label(info_frame,
                     text=f"{serial[:20]}{'...' if len(serial) > 20 else ''} | {'✅ 已连接' if is_online else '⛔ ' + state}",
                     font=(self.font_family, 8),
                     bg=card["bg"], fg="#2E7D32" if is_online else "#C62828",
                     anchor="w"
                     ).pack(anchor="w")

        self._status_lbl.configure(
            text=f"{len(devices)} 台设备, {online_count} 台可用",
            fg="#2E7D32" if online_count else "#C62828"
        )
        self._dev_info.configure(text=f"{online_count}/{len(devices)} 在线")
        self._dev_count.configure(text=f"{len(devices)} 台")

    def _select_all_devices(self):
        for v in self._device_vars.values():
            v.set(True)

    def _deselect_all_devices(self):
        for v in self._device_vars.values():
            v.set(False)

    # ── 抓取控制 ───────────────────────────────────────────────────────
    def _start_capture(self):
        selected = [s for s, v in self._device_vars.items() if v.get()]
        if not selected:
            messagebox.showwarning("提示", "请至少选择一台在线设备")
            return

        # 构建过滤参数
        level_map = {"全部": "", "Verbose": "V", "Debug": "D",
                     "Info": "I", "Warn": "W", "Error": "E", "Fatal": "F"}
        level = level_map.get(self._level_var.get(), "")
        tag = self._tag_var.get().strip()

        filter_spec = ""
        if tag and level:
            filter_spec = f"{tag}:{level}"
        elif tag:
            filter_spec = f"{tag}:V"
        elif level:
            filter_spec = f"*:{level}"

        # 先清空缓冲区
        self._bottom_lbl.configure(text="[LOGCAT] 正在清空日志缓冲区...", fg="#FFA000")
        for serial in selected:
            ADBHelper.clear_logcat(serial)

        self._capturing = True
        self._btn_start.configure(state="disabled")
        self._btn_stop.configure(state="normal")
        self._status_lbl.configure(text="📡 抓取中...", fg="#2E7D32")

        msg = f"[LOGCAT] 开始抓取 {len(selected)} 台设备"
        if filter_spec:
            msg += f" | 过滤: {filter_spec}"
        self._bottom_lbl.configure(text=msg, fg="#1565C0")

        for serial in selected:
            proc = ADBHelper.start_logcat(serial, filter_spec)
            if proc:
                self._processes[serial] = proc
                t = threading.Thread(
                    target=self._read_logcat, args=(serial, proc), daemon=True
                )
                t.start()
                self._append_log(f"\n{'='*60}\n  ▶ 设备: {serial}\n{'='*60}\n", "device_tag")
            else:
                self._append_log(f"[ERROR] 无法启动 logcat: {serial}\n", "error")

    def _stop_capture(self):
        self._capturing = False
        for proc in self._processes.values():
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        self._processes.clear()
        self._btn_start.configure(state="normal")
        self._btn_stop.configure(state="disabled")
        self._status_lbl.configure(text="已停止", fg="#888")
        self._bottom_lbl.configure(
            text=f"[LOGCAT] 已停止, 共 {self._line_count} 行", fg="#888"
        )
        self._line_count_lbl.configure(text=f"{self._line_count} 行")

    def _clear_device_logcat(self):
        """清除已选设备的 logcat 缓冲区"""
        selected = [s for s, v in self._device_vars.items() if v.get()]
        if not selected:
            messagebox.showwarning("提示", "请先选择设备")
            return
        for serial in selected:
            ADBHelper.clear_logcat(serial)
        self._bottom_lbl.configure(
            text=f"[LOGCAT] 已清除 {len(selected)} 台设备的缓冲区", fg="#6A1B9A"
        )

    def _clear_log(self):
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")
        self._line_count = 0
        self._line_count_lbl.configure(text="0 行")

    # ── 日志读取与渲染 ────────────────────────────────────────────────
    def _read_logcat(self, serial, proc):
        """后台线程读取 logcat 输出"""
        try:
            for line in iter(proc.stdout.readline, ""):
                if not self._capturing:
                    break
                line = line.rstrip("\n\r")
                if not line:
                    continue
                level = self._parse_level(line)
                tag = LEVEL_TAGS.get(level, "info")
                self._append_log(line + "\n", tag)
        except Exception:
            pass
        finally:
            try:
                proc.terminate()
            except Exception:
                pass

    def _append_log(self, text, tag="info"):
        """向日志文本框追加内容（线程安全）"""

        def _do():
            self._log_text.configure(state="normal")
            self._log_text.insert("end", text, tag)
            self._line_count += 1
            if self._line_count % 50 == 0:
                self._line_count_lbl.configure(text=f"{self._line_count} 行")
            if self._auto_scroll.get():
                self._log_text.see("end")
            # 限制最大行数（防止内存溢出）
            if self._line_count > 50000:
                self._log_text.delete("1.0", "2.0")

        self.root.after(0, _do)

    # ── 关键字过滤（只影响显示）───────────────────────────────────────
    def _apply_keyword_filter(self):
        """高亮关键字匹配的行（不隐藏不匹配行）"""
        kw = self._keyword_var.get().strip()
        # 清除之前的高亮
        self._log_text.tag_remove("filter_highlight", "1.0", "end")
        if not kw:
            return
        # 高亮所有匹配行
        pos = "1.0"
        while True:
            pos = self._log_text.search(kw, pos, stopindex="end", nocase=True)
            if not pos:
                break
            line_end = f"{pos} lineend"
            self._log_text.tag_add("filter_highlight", pos, line_end)
            pos = f"{line_end}+1c"

    # ── 导出 ───────────────────────────────────────────────────────────
    def _export_log(self):
        content = self._log_text.get("1.0", "end").strip()
        if not content:
            messagebox.showinfo("提示", "暂无日志可导出")
            return
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("文本文件", "*.txt"), ("日志文件", "*.log"), ("所有文件", "*.*")],
            title="导出日志",
            initialfile=f"logcat_{timestamp}.txt"
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            self._bottom_lbl.configure(
                text=f"[EXPORT] 日志已导出: {os.path.basename(path)}", fg="#1565C0"
            )
            messagebox.showinfo("导出成功", f"日志已保存到:\n{path}")
        except Exception as e:
            messagebox.showerror("导出失败", f"保存文件时出错:\n{e}")

    # ── 窗口关闭 ───────────────────────────────────────────────────────
    def destroy(self):
        self._capturing = False
        for proc in self._processes.values():
            try:
                proc.terminate()
            except Exception:
                pass
        self.root.destroy()


# ── 入口 ──────────────────────────────────────────────────────────────────
def main():
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    app = LogcatInspector(root)
    root.protocol("WM_DELETE_WINDOW", app.destroy)
    root.mainloop()


if __name__ == "__main__":
    main()
