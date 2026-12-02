import customtkinter as ctk
from tkinter import ttk, messagebox, filedialog
from tkinter import Text as TkText
import threading
import sys
import os
import io
import re
import time
import datetime
import subprocess
from config import (
    BG_COLOR, CARD_BG, TERMINAL_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, RED, YELLOW,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager


class ManualKPIDialog(BaseDialog):
    """手动 KPI 测试弹窗（多设备相机性能测试）"""

    def __init__(self, master):
        super().__init__(master, title="手动 KPI - 相机性能测试", geometry="1100x760")

        self._device_vars = {}
        self._testing = False
        self._test_cancelled = False
        self._logcat_procs = {}

        # ── 顶部工具栏 ──
        toolbar = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=54)
        toolbar.pack(fill="x", padx=12, pady=(10, 6))

        ctk.CTkButton(toolbar, text="刷新设备", width=100, height=32,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER, font=ctk.CTkFont(size=12),
                      command=self._refresh_devices
                      ).pack(side="left", padx=10, pady=10)

        self._btn_start = ctk.CTkButton(
            toolbar, text="开始测试", width=110, height=32,
            fg_color=GREEN, text_color="white",
            hover_color="#16A34A", font=ctk.CTkFont(size=12, weight="bold"),
            command=self._start_test
        )
        self._btn_start.pack(side="left", padx=6, pady=10)

        self._btn_stop = ctk.CTkButton(
            toolbar, text="停止测试", width=110, height=32,
            fg_color=RED, text_color="white",
            hover_color="#DC2626", font=ctk.CTkFont(size=12, weight="bold"),
            command=self._stop_test, state="disabled"
        )
        self._btn_stop.pack(side="left", padx=6, pady=10)

        ctk.CTkButton(toolbar, text="清空日志", width=90, height=32,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=11),
                      command=self._clear_log
                      ).pack(side="left", padx=6, pady=10)

        ctk.CTkButton(toolbar, text="全选", width=60, height=32,
                      fg_color="transparent", text_color=TEXT_SECONDARY,
                      hover_color=ACCENT_LIGHT, font=ctk.CTkFont(size=11),
                      command=self._select_all_devices
                      ).pack(side="left", padx=6, pady=10)

        self._status_label = ctk.CTkLabel(
            toolbar, text="正在检测...",
            font=ctk.CTkFont(size=12), text_color=TEXT_SECONDARY
        )
        self._status_label.pack(side="right", padx=14, pady=10)

        # ── 主体：左侧设备 + 右侧设置/日志 ──
        body = ctk.CTkFrame(self._content, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=12, pady=6)
        body.grid_columnconfigure(0, weight=0)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        # 左侧设备列表
        dev_panel = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG, width=240)
        dev_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        dev_panel.grid_propagate(False)

        ctk.CTkLabel(dev_panel, text="已连接设备",
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color=TEXT_PRIMARY
                     ).pack(padx=14, pady=(14, 8), anchor="w")
        self._dev_scroll = ctk.CTkScrollableFrame(dev_panel, fg_color="transparent")
        self._dev_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # 右侧
        right_panel = ctk.CTkFrame(body, fg_color="transparent")
        right_panel.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right_panel.grid_columnconfigure(0, weight=1)
        right_panel.grid_rowconfigure(1, weight=1)

        # ── 设置卡片 ──
        settings_card = ctk.CTkFrame(right_panel, fg_color=CARD_BG, corner_radius=RADIUS_MD,
                                     border_width=1, border_color="#E8ECF4")
        settings_card.grid(row=0, column=0, sticky="ew", padx=0, pady=(0, 6))
        settings_card.grid_columnconfigure(0, weight=1)

        settings_header = ctk.CTkFrame(settings_card, fg_color="transparent")
        settings_header.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 4))
        ctk.CTkLabel(settings_header, text="测试设置",
                     font=ctk.CTkFont(size=13, weight="bold"),
                     text_color="#E67700").pack(side="left")

        settings_row = ctk.CTkFrame(settings_card, fg_color="transparent")
        settings_row.grid(row=1, column=0, sticky="ew", padx=14, pady=(4, 6))

        # 拍照次数
        ctk.CTkLabel(settings_row, text="拍照次数:",
                     font=ctk.CTkFont(size=11), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(0, 4))
        self._shot_count_entry = ctk.CTkEntry(
            settings_row, width=50, height=28, font=ctk.CTkFont(size=11),
            border_width=1, border_color="#D0D5DD"
        )
        self._shot_count_entry.insert(0, "10")
        self._shot_count_entry.pack(side="left", padx=(0, 2))
        ctk.CTkLabel(settings_row, text="次",
                     font=ctk.CTkFont(size=11), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(0, 16))

        # 拍照间隔
        ctk.CTkLabel(settings_row, text="拍照间隔:",
                     font=ctk.CTkFont(size=11), text_color=TEXT_SECONDARY
                     ).pack(side="left", padx=(0, 4))
        self._interval_entry = ctk.CTkEntry(
            settings_row, width=50, height=28, font=ctk.CTkFont(size=11),
            border_width=1, border_color="#D0D5DD"
        )
        self._interval_entry.insert(0, "5")
        self._interval_entry.pack(side="left", padx=(0, 2))
        ctk.CTkLabel(settings_row, text="秒",
                     font=ctk.CTkFont(size=11), text_color=TEXT_SECONDARY
                     ).pack(side="left")

        # 保存目录
        dir_card = ctk.CTkFrame(settings_card, fg_color="#FAFAFA", corner_radius=RADIUS_SM)
        dir_card.grid(row=2, column=0, sticky="ew", padx=10, pady=(4, 12))
        dir_card.grid_columnconfigure(0, weight=1)

        self._output_dir = os.path.join(os.path.expanduser("~"), "Pictures", "KPI_Test")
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
                     font=ctk.CTkFont(size=12, weight="bold"),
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

        # 底部状态栏
        self._bottom_label = ctk.CTkLabel(
            self._content, text="[KPI] 等待操作...",
            font=ctk.CTkFont(size=11, family="Consolas"),
            text_color=TEXT_LIGHT, anchor="w"
        )
        self._bottom_label.pack(fill="x", padx=16, pady=(0, 8))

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

    def _set_bottom(self, text):
        self._bottom_label.configure(text=text)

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
        selected = [s for s, v in self._device_vars.items() if v.get()]
        if not selected:
            messagebox.showwarning("提示", "请至少选择一台设备", parent=self)
            return

        try:
            shot_count = int(self._shot_count_entry.get().strip())
            if shot_count <= 0:
                shot_count = 10
        except (ValueError, AttributeError):
            shot_count = 10

        try:
            interval = float(self._interval_entry.get().strip())
            if interval <= 0:
                interval = 5.0
        except (ValueError, AttributeError):
            interval = 5.0

        self._testing = True
        self._test_cancelled = False
        self._btn_start.configure(state="disabled")
        self._btn_stop.configure(state="normal")
        self._status_label.configure(text="测试中...", text_color=GREEN)
        self._clear_log()
        self._set_bottom(f"[KPI] 开始测试 {len(selected)} 台设备 | 拍照 {shot_count} 次, 间隔 {interval}s")

        self._append_log(f"\n{'='*60}\n  手动 KPI 相机性能测试\n{'='*60}\n", "device_tag")
        self._append_log(f"设备数量: {len(selected)}\n", "info")
        self._append_log(f"拍照次数: {shot_count} | 间隔: {interval}s\n", "info")
        self._append_log(f"保存目录: {self._output_dir}\n\n", "info")

        def task():
            self._run_all_devices(selected, shot_count, interval)
        threading.Thread(target=task, daemon=True).start()

    def _stop_test(self):
        if self._testing:
            self._test_cancelled = True
            self._testing = False
            self._btn_start.configure(state="normal")
            self._btn_stop.configure(state="disabled")
            self._status_label.configure(text="已停止", text_color=YELLOW)
            self._append_log("\n[KPI] 测试已取消\n", "warn")
            self._set_bottom("[KPI] 测试已停止")

    # ══════════════════════════════════════════════
    #  测试执行
    # ══════════════════════════════════════════════

    def _run_all_devices(self, devices, shot_count, interval):
        total = len(devices)
        success = 0
        for idx, serial in enumerate(devices):
            if self._test_cancelled:
                break
            self.after(0, lambda s=idx+1: self._status_label.configure(
                text=f"测试中... ({s}/{total})", text_color=GREEN))
            try:
                self._run_single_device(serial, shot_count, interval)
                success += 1
            except Exception as e:
                self._append_log(f"\n[ERROR] 设备 {serial} 测试异常: {e}\n", "error")

        self.after(0, lambda: self._on_test_done(success, total))

    def _on_test_done(self, success, total):
        self._testing = False
        self._btn_start.configure(state="normal")
        self._btn_stop.configure(state="disabled")
        self._status_label.configure(text="测试完成", text_color=GREEN)
        self._append_log(f"\n{'='*60}\n", "info")
        self._append_log(f"全部完成: {success}/{total} 台设备测试成功\n", "success")
        self._set_bottom(f"[KPI] 测试完成 -> {success}/{total} 台成功")

    def _run_single_device(self, serial, shot_count, interval):
        """对单台设备执行 KPI 测试"""
        self._append_log(f"\n{'='*60}\n  设备: {serial}\n{'='*60}\n", "device_tag")

        # 获取设备信息
        ok, model = ADBManager.run_command(serial, "getprop ro.product.model")
        model = model.strip() if ok and model else serial
        self._append_log(f"型号: {model}\n", "info")

        ok, build = ADBManager.run_command(serial, "getprop ro.build.description")
        build_str = build.strip().replace(" ", "_").replace("/", "_").replace(":", "_") if ok and build else "unknown"

        # 创建输出目录
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = os.path.join(self._output_dir, f"{build_str}_{serial}_{ts}")
        os.makedirs(out_dir, exist_ok=True)
        self._append_log(f"保存目录: {out_dir}\n\n", "info")

        # 需要的测试场景
        scenes = [
            "Rear_HDR", "Rear_AutoNV", "Rear_Flash", "Rear_Portrait",
            "Rear_Wide", "Front_AutoNV", "Front_HDR", "Front_Flash",
        ]

        for scene in scenes:
            if self._test_cancelled:
                self._append_log("\n[KPI] 测试已取消\n", "warn")
                return

            self._append_log(f"\n--- {scene} ---\n", "device_tag")

            try:
                result = self._run_scene(
                    serial, scene, out_dir, shot_count, interval
                )
                if result:
                    for kpi_name, val in result.items():
                        if val and val > 0:
                            self._append_log(f"  {kpi_name}: {val:.1f}ms\n", "info")
                        else:
                            self._append_log(f"  {kpi_name}: N/A\n", "warn")
            except Exception as e:
                self._append_log(f"  [ERROR] {scene} 失败: {e}\n", "error")

        # 清理后台
        self._append_log("\n清理后台...\n", "info")
        self._clear_background(serial)
        self._append_log(f"\n设备 {serial} 测试完成\n", "success")
        self._append_log(f"结果目录: {out_dir}\n", "info")

    def _run_scene(self, serial, scene, out_dir, shot_count, interval):
        """执行单个场景测试"""
        log_file = os.path.join(out_dir, f"{scene}_logcat.txt")

        # 清理相册
        self._adb_cmd(serial, "shell rm -rf /sdcard/DCIM/Camera/*")
        time.sleep(0.5)

        # 清空日志
        self._append_log(f"  清空日志...\n", "info")
        self._adb_cmd(serial, "shell logcat -c")

        # 启动 logcat
        logcat = self._start_logcat(serial, log_file)

        # 启动相机
        self._append_log(f"  启动相机...\n", "info")
        if "Front" in scene:
            self._kill_camera(serial)
            time.sleep(1)
        self._launch_camera(serial)
        time.sleep(5)

        # 前摄切换
        if "Front" in scene:
            self._append_log(f"  切换前摄...\n", "info")
            self._switch_camera(serial)
            time.sleep(2)

        # 人像模式
        if "Portrait" in scene:
            self._append_log(f"  切换人像模式...\n", "info")
            self._switch_to_portrait(serial)
            time.sleep(3)

        # 闪光灯
        if "Flash" in scene:
            self._append_log(f"  开启闪光灯...\n", "info")
            self._switch_flash_on(serial)
            time.sleep(1)

        # 拍照
        self._append_log(f"  拍照 {shot_count} 次...\n", "info")
        for i in range(shot_count):
            if self._test_cancelled:
                break
            self._take_shot(serial)
            time.sleep(interval)

        # 停止 logcat
        self._stop_logcat(serial)
        self._kill_camera(serial)
        time.sleep(1)

        # 分析结果
        self._append_log(f"  分析日志...\n", "info")
        result = {}
        result["Shot-to-Shot_UI"] = self._analyze_log(log_file, "SHOT_TO_SHOT_UI_O")
        result["Total_Capture_Time"] = self._analyze_log(log_file, "TOTAL_CAPTURE_TIME_O")
        result["Shot-to-Shot_Log"] = self._analyze_log(log_file, "SHOT_TO_SHOT_O")

        # 保存 Excel
        self._save_scene_excel(result, scene, out_dir)

        return result

    # ══════════════════════════════════════════════
    #  ADB 辅助方法（从 KPI 脚本适配）
    # ══════════════════════════════════════════════

    def _adb_cmd(self, serial, cmd):
        """执行 ADB 命令"""
        try:
            result = subprocess.run(
                f"adb -s {serial} {cmd}", shell=True,
                capture_output=True, text=True, timeout=30,
                encoding="utf-8", errors="replace"
            )
            return result.stdout.strip() if result.returncode == 0 else None
        except Exception:
            return None

    def _launch_camera(self, serial):
        """启动相机"""
        self._adb_cmd(serial, "shell am start -a android.media.action.STILL_IMAGE_CAMERA")
        time.sleep(3)

    def _take_shot(self, serial):
        """拍照（音量键触发）"""
        self._adb_cmd(serial, "shell input keyevent KEYCODE_VOLUME_UP")

    def _kill_camera(self, serial):
        """强制停止相机"""
        self._adb_cmd(serial, "shell am force-stop com.motorola.camera5")

    def _clear_background(self, serial):
        """清理后台"""
        self._kill_camera(serial)
        self._adb_cmd(serial, "shell input keyevent KEYCODE_APP_SWITCH")
        time.sleep(1)
        self._adb_cmd(serial, "shell input swipe 500 1200 500 200")
        time.sleep(1)
        self._adb_cmd(serial, "shell input keyevent KEYCODE_HOME")

    def _switch_camera(self, serial):
        """切换前后摄（基于屏幕百分比自适应坐标）"""
        res = self._adb_cmd(serial, "shell wm size")
        match = re.search(r'(\d+)x(\d+)', res or "")
        if match:
            w, h = int(match.group(1)), int(match.group(2))
        else:
            w, h = 1216, 2640
        x, y = int(w * 0.791), int(h * 0.909)
        self._adb_cmd(serial, f"shell input tap {x} {y}")

    def _switch_to_portrait(self, serial):
        """切换人像模式"""
        res = self._adb_cmd(serial, "shell wm size")
        match = re.search(r'(\d+)x(\d+)', res or "")
        if match:
            w, h = int(match.group(1)), int(match.group(2))
        else:
            w, h = 1216, 2640
        mode_y = int(h * 0.773)
        photo_x = int(w * 0.674)
        portrait_x = int(w * 0.85)
        self._adb_cmd(serial, f"shell input tap {photo_x} {mode_y}")
        time.sleep(1.5)
        self._adb_cmd(serial, f"shell input tap {portrait_x} {mode_y}")
        time.sleep(2)

    def _switch_flash_on(self, serial):
        """开启闪光灯"""
        res = self._adb_cmd(serial, "shell wm size")
        match = re.search(r'(\d+)x(\d+)', res or "")
        if match:
            w, h = int(match.group(1)), int(match.group(2))
        else:
            w, h = 1216, 2640
        mx, my = int(w * 0.26), int(h * 0.095)
        ox, oy = int(w * 0.49), int(h * 0.095)
        self._adb_cmd(serial, f"shell input tap {mx} {my}")
        time.sleep(0.6)
        self._adb_cmd(serial, f"shell input tap {ox} {oy}")
        time.sleep(1)

    def _start_logcat(self, serial, log_file):
        """启动 logcat 进程"""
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
            # 后台线程写日志文件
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
        """停止 logcat"""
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

    def _analyze_log(self, log_file, keyword):
        """从日志提取 KPI 数值并返回平均值"""
        values = []
        try:
            if not os.path.exists(log_file):
                return 0
            with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            matches = re.findall(rf'{keyword}[:\s=]*(\d+)', content)
            for m in matches:
                values.append(float(m))
        except Exception:
            pass
        if values:
            avg = sum(values) / len(values)
            return avg
        return 0

    def _save_scene_excel(self, result, scene, out_dir):
        """保存单个场景的测试结果到 Excel"""
        try:
            import openpyxl
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = scene
            ws.append(["No", "Case", "Data"])
            idx = 1
            for kpi_name, val in result.items():
                if val and val > 0:
                    ws.append([idx, f"{scene} / {kpi_name}", round(val, 2)])
                    idx += 1
            excel_file = os.path.join(out_dir, f"{scene}_results.xlsx")
            wb.save(excel_file)
            self._append_log(f"  Excel: {excel_file}\n", "info")
        except ImportError:
            self._append_log("  [WARN] openpyxl 未安装，跳过 Excel 生成\n", "warn")
        except Exception as e:
            self._append_log(f"  [ERROR] Excel 保存失败: {e}\n", "error")

    # ══════════════════════════════════════════════
    #  关闭
    # ══════════════════════════════════════════════

    def _on_close(self):
        self._testing = False
        self._test_cancelled = True
        for serial in list(self._logcat_procs.keys()):
            self._stop_logcat(serial)
        super()._on_close()
