import customtkinter as ctk
from tkinter import ttk, messagebox, filedialog
from tkinter import Text as TkText
import threading
import os
import subprocess
import sys
import datetime
from config import (
    BG_COLOR, CARD_BG, TERMINAL_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, RED, YELLOW,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from adb_manager import ADBManager

# 查找 Python 解释器
def _find_python():
    """查找可用的 Python 解释器路径"""
    if getattr(sys, 'frozen', False):
        return None  # 打包后不使用系统 Python
    try:
        result = subprocess.run(
            [sys.executable, "--version"],
            capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            return sys.executable
    except Exception:
        pass
    # 尝试 PATH 中的 python
    try:
        result = subprocess.run(
            ["python", "--version"],
            capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            return "python"
    except Exception:
        pass
    return None

_PYTHON = _find_python()

def _check_python():
    """检查 Python 是否可用，不可用时弹窗提示用户"""
    if _PYTHON is None:
        messagebox.showerror(
            "Python 未安装",
            "测试依赖 Python 运行环境，请先完成 Python 安装后再执行测试\n\n"
            "请安装 Python 后重试：\n"
            "https://www.python.org/downloads/\n\n"
            '安装时请勾选 "Add Python to PATH"'
        )
        return False
    return True

# memory_kpi_reader.py 所在目录
if getattr(sys, 'frozen', False):
    # PyInstaller 打包后：脚本在 _MEIPASS/script/... 下
    _SCRIPT_DIR = os.path.join(sys._MEIPASS,
                               "script", "Manual Memory", "memory_kpi_reader_shared")
else:
    _SCRIPT_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                               "script", "Manual Memory", "memory_kpi_reader_shared")


class PageManualMemory(ctk.CTkFrame):
    """手动 Memory 测试页面 —— 运行 memory_kpi_reader 脚本采集相机进程内存 KPI"""

    def __init__(self, master):
        super().__init__(master, fg_color=BG_COLOR, corner_radius=0)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._device_vars = {}
        self._testing = False
        self._test_cancelled = False
        self._mem_proc = None          # 当前子进程
        self._wait_device_input = False  # 正在等待向脚本输入设备序号
        self._logcat_procs = {}       # {serial: Popen}

        # ══════════════════════════════════════════════
        #  顶部标题 + 工具栏
        # ══════════════════════════════════════════════
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(16, 0))
        header.grid_columnconfigure(1, weight=1)

        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.grid(row=0, column=0, columnspan=2, sticky="ew")

        ctk.CTkLabel(title_row, text="手动测试",
                     font=ctk.CTkFont(size=20, weight="bold"),
                     text_color=TEXT_PRIMARY).pack(side="left")
        ctk.CTkLabel(title_row, text="Memory KPI（相机进程内存采集）",
                     font=ctk.CTkFont(size=13),
                     text_color=TEXT_SECONDARY).pack(side="left", padx=(12, 0))

        toolbar = ctk.CTkFrame(header, fg_color="transparent")
        toolbar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        ctk.CTkButton(toolbar, text="刷新设备", width=100, height=32,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12),
                      command=self._refresh_devices
                      ).pack(side="left", padx=(0, 8))

        self._btn_start = ctk.CTkButton(
            toolbar, text="开始测试", width=110, height=32,
            fg_color=GREEN, text_color="white",
            hover_color="#16A34A", font=ctk.CTkFont(size=12, weight="bold"),
            command=self._start_test
        )
        self._btn_start.pack(side="left", padx=(0, 8))

        self._btn_stop = ctk.CTkButton(
            toolbar, text="停止测试", width=110, height=32,
            fg_color=RED, text_color="white",
            hover_color="#DC2626", font=ctk.CTkFont(size=12, weight="bold"),
            command=self._stop_test, state="disabled"
        )
        self._btn_stop.pack(side="left", padx=(0, 8))

        ctk.CTkButton(toolbar, text="清空日志", width=90, height=32,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=11),
                      command=self._clear_log
                      ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(toolbar, text="全选", width=60, height=32,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=11),
                      command=self._select_all_devices
                      ).pack(side="left")

        self._status_label = ctk.CTkLabel(
            toolbar, text="正在检测...",
            font=ctk.CTkFont(size=12), text_color=TEXT_SECONDARY
        )
        self._status_label.pack(side="right")

        # ══════════════════════════════════════════════
        #  主体：左侧设备 + 右侧设置/日志
        # ══════════════════════════════════════════════
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=24, pady=(8, 16))
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        # ── 左侧设备列表 ──
        dev_panel = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG, width=260)
        dev_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        dev_panel.grid_propagate(False)

        ctk.CTkLabel(dev_panel, text="已连接设备",
                     font=ctk.CTkFont(size=14, weight="bold"),
                     text_color=TEXT_PRIMARY
                     ).pack(padx=14, pady=(14, 8), anchor="w")
        self._dev_scroll = ctk.CTkScrollableFrame(dev_panel, fg_color="transparent")
        self._dev_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # ── 右侧 ──
        right_panel = ctk.CTkFrame(body, fg_color="transparent")
        right_panel.grid(row=0, column=1, sticky="nsew")
        right_panel.grid_columnconfigure(0, weight=1)
        right_panel.grid_rowconfigure(2, weight=1)

        # ── 设置卡片 ──
        settings_card = ctk.CTkFrame(right_panel, fg_color=CARD_BG, corner_radius=RADIUS_MD,
                                     border_width=1, border_color="#E8ECF4")
        settings_card.grid(row=0, column=0, sticky="ew", padx=0, pady=(0, 8))
        settings_card.grid_columnconfigure(0, weight=1)

        settings_header = ctk.CTkFrame(settings_card, fg_color="transparent")
        settings_header.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 4))
        ctk.CTkLabel(settings_header, text="测试设置",
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color="#E67700").pack(side="left")

        settings_row = ctk.CTkFrame(settings_card, fg_color="transparent")
        settings_row.grid(row=1, column=0, sticky="ew", padx=14, pady=(4, 6))

        # 慢速采样
        self._slow_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(settings_row, text="慢速采样 (-s)",
                        variable=self._slow_var,
                        font=ctk.CTkFont(size=12), text_color=TEXT_SECONDARY,
                        fg_color=ACCENT, hover_color=ACCENT
                        ).pack(side="left", padx=(0, 20))

        # 空闲内存
        self._free_ram_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(settings_row, text="空闲内存 (-f)",
                        variable=self._free_ram_var,
                        font=ctk.CTkFont(size=12), text_color=TEXT_SECONDARY,
                        fg_color=ACCENT, hover_color=ACCENT
                        ).pack(side="left", padx=(0, 20))

        # 进程过滤
        ctk.CTkLabel(settings_row, text="进程过滤:",
                     font=ctk.CTkFont(size=12), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(0, 4))
        self._process_entry = ctk.CTkEntry(
            settings_row, width=140, height=28, font=ctk.CTkFont(size=11),
            border_width=1, border_color="#D0D5DD",
            placeholder_text="可选，默认 camera"
        )
        self._process_entry.pack(side="left")

        # 保存目录
        dir_card = ctk.CTkFrame(settings_card, fg_color="#FAFAFA", corner_radius=RADIUS_SM)
        dir_card.grid(row=3, column=0, sticky="ew", padx=10, pady=(4, 12))
        dir_card.grid_columnconfigure(0, weight=1)

        self._output_dir = os.path.join(os.path.expanduser("~"), "Pictures", "Memory_KPI")
        self._dir_label = ctk.CTkLabel(
            dir_card, text=self._output_dir,
            font=ctk.CTkFont(size=11), text_color=TEXT_SECONDARY, anchor="w"
        )
        self._dir_label.grid(row=0, column=0, sticky="w", padx=10, pady=8)

        ctk.CTkButton(
            dir_card, text="更改", width=70, height=28,
            corner_radius=RADIUS_SM, fg_color=ACCENT, text_color="white",
            hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=11),
            command=self._choose_output_dir
        ).grid(row=0, column=1, padx=10, pady=8)

        # ── 日志输出区域 ──
        log_header = ctk.CTkFrame(right_panel, fg_color="transparent")
        log_header.grid(row=1, column=0, sticky="ew", padx=2, pady=(4, 0))
        ctk.CTkLabel(log_header, text="测试日志",
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=TEXT_PRIMARY).pack(side="left")

        text_container = ctk.CTkFrame(right_panel, fg_color=TERMINAL_BG, corner_radius=RADIUS_MD)
        text_container.grid(row=2, column=0, sticky="nsew", padx=0, pady=(4, 0))
        text_container.grid_rowconfigure(0, weight=1)
        text_container.grid_columnconfigure(0, weight=1)

        self._log_text = TkText(
            text_container, wrap="word", font=(FONT_MONO, 10),
            bg=TERMINAL_BG, fg="#E0E0E0", insertbackground="white",
            selectbackground=ACCENT, relief="flat", padx=10, pady=10,
            borderwidth=0
        )
        self._log_text.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(text_container, orient="vertical",
                                  command=self._log_text.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self._log_text.configure(yscrollcommand=scrollbar.set)

        self._log_text.tag_configure("info",    foreground="#81C784")
        self._log_text.tag_configure("warn",    foreground="#FFD54F")
        self._log_text.tag_configure("error",   foreground="#EF5350")
        self._log_text.tag_configure("success", foreground="#4CAF50")
        self._log_text.tag_configure("device_tag", foreground="#CE93D8")

        self._refresh_devices()

    # ══════════════════════════════════════════════
    #  日志输出
    # ══════════════════════════════════════════════

    def _append_log(self, text, tag="info"):
        def _do():
            self._log_text.configure(state="normal")
            self._log_text.insert("end", text, tag)
            self._log_text.see("end")
        self.after(0, _do)

    def _clear_log(self):
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")

    # ══════════════════════════════════════════════
    #  设备列表
    # ══════════════════════════════════════════════

    def _refresh_devices(self):
        self._status_label.configure(text="正在检测...", text_color=YELLOW)
        for w in self._dev_scroll.winfo_children():
            w.destroy()
        self._device_vars.clear()

        def _do():
            devices = ADBManager.list_devices()
            self.after(0, lambda: self._update_device_list(devices))
        threading.Thread(target=_do, daemon=True).start()

    def _update_device_list(self, devices):
        for w in self._dev_scroll.winfo_children():
            w.destroy()
        self._device_vars.clear()
        if not devices:
            ctk.CTkLabel(self._dev_scroll,
                         text="未检测到设备\n请确认 USB 调试已开启",
                         font=ctk.CTkFont(size=12), text_color=TEXT_LIGHT,
                         justify="center").pack(pady=30)
            self._status_label.configure(text="未检测到设备", text_color=RED)
            return

        for dev in devices:
            serial, state, model = dev['serial'], dev['state'], dev['model']
            var = ctk.BooleanVar(value=(state == "device"))
            self._device_vars[serial] = var
            is_online = (state == "device")
            card = ctk.CTkFrame(
                self._dev_scroll,
                fg_color=ACCENT_LIGHT if is_online else "#F5F5F5",
                corner_radius=RADIUS_MD, height=56
            )
            card.pack(fill="x", pady=3)
            card.pack_propagate(False)
            cb = ctk.CTkCheckBox(
                card, text="", variable=var,
                fg_color=ACCENT, hover_color=ACCENT,
                checkbox_height=18, checkbox_width=18, width=18,
                command=lambda: None,
            )
            cb.pack(side="left", padx=(8, 4), pady=18)
            info_frame = ctk.CTkFrame(card, fg_color="transparent")
            info_frame.pack(side="left", fill="both", expand=True, pady=6)
            name_text = dev.get('build_name') or model or serial
            ctk.CTkLabel(info_frame, text=name_text,
                         font=ctk.CTkFont(size=12, weight="bold"),
                         text_color=TEXT_PRIMARY, anchor="w"
                         ).pack(anchor="w")
            ctk.CTkLabel(
                info_frame,
                text=f"{serial} | {'已连接' if is_online else state}",
                font=ctk.CTkFont(size=10),
                text_color=GREEN if is_online else RED, anchor="w"
            ).pack(anchor="w")

        count = sum(1 for dev in devices if dev['state'] == "device")
        self._status_label.configure(
            text=f"{len(devices)} 台设备, {count} 台可用", text_color=GREEN)

    def _select_all_devices(self):
        vals = list(self._device_vars.values())
        all_on = all(v.get() for v in vals) if vals else False
        for v in vals:
            v.set(not all_on)

    # ══════════════════════════════════════════════
    #  测试控制
    # ══════════════════════════════════════════════

    def _choose_output_dir(self):
        path = filedialog.askdirectory(parent=self, title="选择测试结果保存目录")
        if path:
            self._output_dir = path
            self._dir_label.configure(text=path)

    def _start_test(self):
        # 检查 Python 环境
        if not _check_python():
            return

        # 检查脚本是否存在
        script_path = os.path.join(_SCRIPT_DIR, "memory_kpi_reader.py")
        if not os.path.isfile(script_path):
            messagebox.showerror("错误", f"找不到脚本:\n{script_path}", parent=self)
            return

        # 获取选中的设备
        selected = [s for s, v in self._device_vars.items() if v.get()]
        if not selected:
            # 没有手动勾选时使用第一个在线设备
            online = [s for s, v in self._device_vars.items()
                      if self._get_device_state(s) == "device"]
            if online:
                selected = online[:1]
            else:
                messagebox.showwarning("提示", "请至少选择一台设备", parent=self)
                return

        self._testing = True
        self._test_cancelled = False
        self._btn_start.configure(state="disabled")
        self._btn_stop.configure(state="normal")
        self._status_label.configure(text="测试中...", text_color=GREEN)
        self._clear_log()

        self._append_log(f"\n{'='*60}\n  手动 Memory KPI 测试\n{'='*60}\n", "device_tag")
        self._append_log(f"设备数量: {len(selected)}\n", "info")
        self._append_log(f"脚本路径: {script_path}\n", "info")
        self._append_log(f"保存目录: {self._output_dir}\n\n", "info")

        def task():
            self._run_all_memory_devices(selected, script_path)
        threading.Thread(target=task, daemon=True).start()

    def _stop_test(self):
        if self._testing:
            self._test_cancelled = True
            self._testing = False
            self._btn_start.configure(state="normal")
            self._btn_stop.configure(state="disabled")
            self._status_label.configure(text="已停止", text_color=YELLOW)
            self._append_log("\n[Memory] 测试已取消\n", "warn")
            # 终止子进程
            if self._mem_proc and self._mem_proc.poll() is None:
                try:
                    self._mem_proc.terminate()
                except Exception:
                    pass

    # ══════════════════════════════════════════════
    #  测试执行
    # ══════════════════════════════════════════════

    def _run_all_memory_devices(self, devices, script_path):
        """逐台设备运行 Memory KPI 测试"""
        total = len(devices)
        success = 0
        for idx, serial in enumerate(devices):
            if self._test_cancelled:
                break
            self.after(0, lambda s=idx+1: self._status_label.configure(
                text=f"测试中... ({s}/{total})", text_color=GREEN))
            try:
                self._run_memory_test(serial, script_path)
                success += 1
            except Exception as e:
                self._append_log(f"\n[ERROR] 设备 {serial} 测试异常: {e}\n", "error")
        self.after(0, self._on_test_done)

    def _run_memory_test(self, serial, script_path):
        """在后台线程中运行 memory_kpi_reader.py 子进程（单台设备）"""
        self._wait_device_input = False
        self._append_log(f"\n{'='*60}\n  设备: {serial}\n{'='*60}\n", "device_tag")

        # 同时启动 logcat
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        logcat_file = os.path.join(self._output_dir, f"logcat_{serial}_{ts}.log")
        self._start_logcat(serial, logcat_file)
        self._append_log(f"[logcat] 保存至: {logcat_file}\n", "info")

        # 构建命令行参数
        if getattr(sys, 'frozen', False):
            # 打包后：sys.executable 是 exe 本身，需要用系统 Python 运行脚本
            import shutil
            python_exe = shutil.which("python") or shutil.which("python3")
            if not python_exe:
                self._append_log("[ERROR] 打包版本需要系统安装 Python 才能运行 Memory 脚本\n", "error")
                self.after(0, self._on_test_done)
                return
        else:
            python_exe = sys.executable
        args = [python_exe, script_path]
        if self._slow_var.get():
            args.append("-s")
        if self._free_ram_var.get():
            args.append("-f")
        process_filter = self._process_entry.get().strip()
        if process_filter:
            args.extend(["-c", process_filter])

        self._append_log(f"命令: {' '.join(args)}\n", "info")
        self._append_log(f"{'─'*60}\n", "info")

        # 设置环境变量，确保脚本能找到 androidperf 等本地模块
        import copy
        env = copy.copy(os.environ)
        script_dir = os.path.dirname(script_path)
        python_path = env.get('PYTHONPATH', '')
        if python_path:
            env['PYTHONPATH'] = script_dir + os.pathsep + python_path
        else:
            env['PYTHONPATH'] = script_dir
        # 注意：切勿把 sys._MEIPASS(_internal) 加入子进程 PYTHONPATH。
        # _internal 内是打包内嵌的 Python 3.14 标准库(python314.dll / _socket.pyd 等)，
        # 而打包版是用【系统 Python】(shutil.which) 运行本脚本；一旦 _internal 进入模块
        # 搜索路径，系统 Python 会误加载 3.14 编译的 _socket 等扩展 → ABI 冲突：
        #   ImportError: Module use of python314.dll conflicts with this version of Python.
        # 本脚本只依赖标准库 + 同目录 androidperf，上面的 script_dir 已足够。
        # 确保 adb 在 PATH 中
        from adb_manager import ADBManager
        adb_path = ADBManager.get_adb_path()
        if adb_path and os.path.isfile(adb_path):
            adb_dir = os.path.dirname(adb_path)
            path = env.get('PATH', '')
            env['PATH'] = adb_dir + os.pathsep + path

        try:
            self._mem_proc = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.PIPE,
                cwd=_SCRIPT_DIR,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
            )
        except Exception as e:
            self._append_log(f"[ERROR] 启动脚本失败: {e}\n", "error")
            self.after(0, self._on_test_done)
            return

        # 逐行读取输出
        try:
            for line in self._mem_proc.stdout:
                if self._test_cancelled:
                    break
                self._append_log(line)

                # 自动处理多设备选择提示
                if "More than 1 device found" in line or "indicate which device" in line:
                    self._wait_device_input = True
                    try:
                        self._mem_proc.stdin.write(serial + "\n")
                        self._mem_proc.stdin.flush()
                        self._append_log(f"[自动] 已选择设备: {serial}\n", "info")
                    except Exception:
                        self._append_log("[WARN] 无法向脚本输入设备序号\n", "warn")
                    self._wait_device_input = False

                # 自动启动相机（检测到脚本等待相机前台的提示）
                if "Please launch camera app" in line:
                    self._append_log("[自动] 正在启动相机...\n", "info")
                    ok, _ = ADBManager.run_command(
                        serial,
                        "shell am start -a android.media.action.STILL_IMAGE_CAMERA")
                    if ok:
                        self._append_log("[自动] 相机已启动\n", "info")
                    else:
                        self._append_log("[WARN] 自动启动相机失败，请手动打开相机\n", "warn")
        except Exception as e:
            if not self._test_cancelled:
                self._append_log(f"\n[ERROR] 读取输出异常: {e}\n", "error")

        # 等待进程结束
        try:
            self._mem_proc.wait(timeout=10)
        except Exception:
            try:
                self._mem_proc.kill()
            except Exception:
                pass

        return_code = self._mem_proc.returncode
        self._mem_proc = None

        # 停止 logcat
        self._stop_logcat(serial)

        if self._test_cancelled:
            self._append_log("[Memory] 测试已终止\n", "warn")
        elif return_code == 0:
            self._append_log(f"\n{'─'*60}\n", "info")
            self._append_log("[Memory] 测试完成！\n", "success")
            # 检查是否生成了 CSV
            csv_path = os.path.join(_SCRIPT_DIR, "shared_memory.csv")
            if os.path.isfile(csv_path):
                self._append_log(f"结果文件: {csv_path}\n", "info")
        else:
            self._append_log(f"\n[Memory] 脚本退出，返回码: {return_code}\n", "warn")

    def _on_test_done(self):
        self._testing = False
        self._btn_start.configure(state="normal")
        self._btn_stop.configure(state="disabled")
        self._status_label.configure(text="测试完成", text_color=GREEN)

    # ══════════════════════════════════════════════
    #  Logcat 抓取
    # ══════════════════════════════════════════════

    def _start_logcat(self, serial, log_file):
        """启动 logcat 进程，写入指定文件"""
        log_dir = os.path.dirname(log_file)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        try:
            proc = subprocess.Popen(
                f"adb -s {serial} logcat -v time",
                shell=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace"
            )
            self._logcat_procs[serial] = proc
            def writer():
                try:
                    with open(log_file, "w", encoding="utf-8") as f:
                        for line in proc.stdout:
                            if not self._testing:
                                break
                            f.write(line)
                            f.flush()
                except Exception:
                    pass
            threading.Thread(target=writer, daemon=True).start()
            return proc
        except Exception:
            return None

    def _stop_logcat(self, serial):
        """停止 logcat 进程"""
        proc = self._logcat_procs.pop(serial, None)
        if proc:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _get_device_state(self, serial):
        """获取设备在线状态"""
        devices = ADBManager.list_devices()
        for d in devices:
            if d['serial'] == serial:
                return d.get('state', 'unknown')
        return 'unknown'

    # ══════════════════════════════════════════════
    #  关闭
    # ══════════════════════════════════════════════

    def cleanup(self):
        """页面切换/关闭时清理资源"""
        self._testing = False
        self._test_cancelled = True
        for serial in list(self._logcat_procs.keys()):
            self._stop_logcat(serial)
        if self._mem_proc and self._mem_proc.poll() is None:
            try:
                self._mem_proc.terminate()
            except Exception:
                pass
