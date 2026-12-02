"""刷 SKU 对话框 - 配置设备 SKU 版本"""
import os
import re
import time
import threading
import subprocess as sp
import customtkinter as ctk
from tkinter import filedialog, messagebox

from config import (
    CARD_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, GREEN, YELLOW, RED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, BG_COLOR, DIVIDER,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO,
)
from lang import t
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager


class SKUFlashDialog(BaseDialog):
    """刷 SKU 对话框 - 支持 fastboot oem 和修改刷机包两种模式"""

    def __init__(self, master):
        super().__init__(master, title="刷 SKU", geometry="950x750")
        self._running = False
        self._current_process = None
        self._detecting = False  # 防止重复检测

        body = ctk.CTkFrame(self._content, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=12, pady=6)

        # ═══ 左侧参数区 ═══
        left = ctk.CTkFrame(body, fg_color="transparent", width=350)
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))
        left.pack_propagate(False)

        # ── SKU 来源 ──
        source_box = ctk.CTkFrame(left, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        source_box.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(source_box, text=t("sku_flash.title_sku"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(12, 6), anchor="w")

        # 手动输入 SKU
        sku_frame = ctk.CTkFrame(source_box, fg_color="transparent")
        sku_frame.pack(fill="x", padx=14, pady=(0, 12))

        ctk.CTkLabel(sku_frame, text=t("sku_flash.target_sku"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY, width=90, anchor="w").pack(side="left")

        self._sku_entry = ctk.CTkEntry(
            sku_frame, height=30,
            placeholder_text=t("sku_flash.sku_placeholder"),
            font=ctk.CTkFont(size=12, family=FONT_MONO),
            fg_color="white", text_color=TEXT_PRIMARY)
        self._sku_entry.pack(side="left", fill="x", expand=True)

        # 当前设备 SKU 显示
        self._current_sku_label = ctk.CTkLabel(
            source_box, text=t("sku_flash.current_sku_hint"),
            font=ctk.CTkFont(size=10, family=FONT_UI),
            text_color=TEXT_LIGHT, anchor="w")
        self._current_sku_label.pack(padx=14, pady=(0, 12), fill="x")

        # ── 模式选择 ──
        mode_box = ctk.CTkFrame(left, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        mode_box.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(mode_box, text=t("sku_flash.title_mode"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(12, 6), anchor="w")

        self._mode_var = ctk.StringVar(value="package")

        mode_frame = ctk.CTkFrame(mode_box, fg_color="transparent")
        mode_frame.pack(fill="x", padx=14, pady=(0, 8))

        ctk.CTkRadioButton(mode_frame, text=t("sku_flash.mode_a"),
                           variable=self._mode_var, value="package",
                           font=ctk.CTkFont(size=11, family=FONT_UI),
                           text_color=TEXT_PRIMARY,
                           command=self._on_mode_changed).pack(anchor="w")
        ctk.CTkLabel(mode_frame, text=t("sku_flash.mode_a_desc"),
                     font=ctk.CTkFont(size=10, family=FONT_UI),
                     text_color=TEXT_LIGHT).pack(anchor="w")

        ctk.CTkRadioButton(mode_frame, text=t("sku_flash.mode_b"),
                           variable=self._mode_var, value="fastboot",
                           font=ctk.CTkFont(size=11, family=FONT_UI),
                           text_color=TEXT_PRIMARY,
                           command=self._on_mode_changed).pack(anchor="w", pady=(8, 0))
        ctk.CTkLabel(mode_frame, text=t("sku_flash.mode_b_desc"),
                     font=ctk.CTkFont(size=10, family=FONT_UI),
                     text_color=TEXT_LIGHT).pack(anchor="w")

        # ── 刷机包模式参数（默认显示） ──
        self._package_box = ctk.CTkFrame(left, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        self._package_box.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(self._package_box, text=t("sku_flash.title_pkg_path"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(12, 6), anchor="w")

        pkg_frame = ctk.CTkFrame(self._package_box, fg_color="transparent")
        pkg_frame.pack(fill="x", padx=14, pady=(0, 8))

        self._pkg_entry = ctk.CTkEntry(
            pkg_frame, height=30,
            placeholder_text=t("sku_flash.pkg_placeholder"),
            font=ctk.CTkFont(size=11, family=FONT_UI),
            fg_color="white", text_color=TEXT_PRIMARY)
        self._pkg_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(pkg_frame, text=t("sku_flash.browse"), width=60, height=28,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._browse_package).pack(side="right")

        # 地区选择
        region_frame = ctk.CTkFrame(self._package_box, fg_color="transparent")
        region_frame.pack(fill="x", padx=14, pady=(0, 8))

        ctk.CTkLabel(region_frame, text=t("sku_flash.region"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY, width=90, anchor="w").pack(side="left")

        self._region_var = ctk.StringVar(value="LATAM")
        self._region_menu = ctk.CTkOptionMenu(
            region_frame, values=["LATAM", "EMEA", "APAC", "PRC", "NA"],
            variable=self._region_var, width=150, height=28,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            fg_color="white", button_color="#B0BFF9", button_hover_color="#818CF8",
            dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY,
            command=self._on_region_changed)
        self._region_menu.pack(side="left", padx=(0, 8))

        # 运营商选择（运行脚本后动态获取）
        carrier_frame = ctk.CTkFrame(self._package_box, fg_color="transparent")
        carrier_frame.pack(fill="x", padx=14, pady=(0, 12))

        ctk.CTkLabel(carrier_frame, text=t("sku_flash.carrier"),
                     font=ctk.CTkFont(size=11, family=FONT_UI),
                     text_color=TEXT_SECONDARY, width=90, anchor="w").pack(side="left")

        self._carrier_var = ctk.StringVar(value=t("sku_flash.detect_first"))
        self._carrier_menu = ctk.CTkOptionMenu(
            carrier_frame, values=[t("sku_flash.detect_first")],
            variable=self._carrier_var, width=150, height=28,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            fg_color="white", button_color="#B0BFF9", button_hover_color="#818CF8",
            dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY,
            text_color=TEXT_PRIMARY)
        self._carrier_menu.pack(side="left")

        # 检测可用运营商按钮
        ctk.CTkButton(carrier_frame, text=t("sku_flash.detect"), width=50, height=28,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=10, family=FONT_UI),
                      command=self._detect_carriers).pack(side="left", padx=(8, 0))

        # 存储运营商编号映射
        self._carrier_map = {}

        # ── 设备信息 ──
        dev_box = ctk.CTkFrame(left, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        dev_box.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(dev_box, text=t("sku_flash.title_device"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(12, 6), anchor="w")

        devices = ADBManager.list_devices()
        device_options = [f"{d['serial']} ({d.get('model', '')})" for d in devices] if devices else [t("sku_flash.no_device")]

        self._devices = devices
        self._device_menu = ctk.CTkOptionMenu(
            dev_box, values=device_options, width=280, height=32,
            font=ctk.CTkFont(size=11, family=FONT_UI),
            fg_color="white", button_color="#B0BFF9", button_hover_color="#818CF8",
            dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY,
            dropdown_hover_color=ACCENT_LIGHT,
            dropdown_font=ctk.CTkFont(size=11, family=FONT_UI),
            text_color=TEXT_PRIMARY)
        self._device_menu.pack(padx=14, pady=(0, 12), anchor="w")

        # 刷新设备按钮
        ctk.CTkButton(dev_box, text=t("sku_flash.refresh_detect"), width=180, height=28,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT,
                      hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=11, family=FONT_UI),
                      command=self._refresh_and_detect).pack(padx=14, pady=(0, 12), anchor="w")

        # ── 操作按钮 ──
        btn_frame = ctk.CTkFrame(left, fg_color="transparent")
        btn_frame.pack(fill="x", pady=(4, 0))

        self._btn_start = ctk.CTkButton(
            btn_frame, text=t("sku_flash.start_flash"), width=140, height=36,
            fg_color=GREEN, text_color="white", hover_color="#16A34A",
            font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
            command=self._start_flash)
        self._btn_start.pack(side="left", padx=(0, 12))

        self._status_label = ctk.CTkLabel(btn_frame, text=t("sku_flash.waiting"),
                                          font=ctk.CTkFont(size=11, family=FONT_UI),
                                          text_color=TEXT_SECONDARY)
        self._status_label.pack(side="left")

        # ═══ 右侧日志区 ═══
        right = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG, width=350)
        right.pack(side="right", fill="both", expand=True)
        right.pack_propagate(False)

        log_header = ctk.CTkFrame(right, fg_color="transparent")
        log_header.pack(fill="x", padx=14, pady=(12, 4))

        ctk.CTkLabel(log_header, text=t("sku_flash.log_title"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left")

        self._btn_clear = ctk.CTkButton(log_header, text=t("sku_flash.clear"), width=50, height=24,
                                        fg_color="#FEE2E2", text_color=RED,
                                        hover_color="#FECACA",
                                        font=ctk.CTkFont(size=10, family=FONT_UI),
                                        command=self._clear_log)
        self._btn_clear.pack(side="right")

        log_container = ctk.CTkFrame(right, fg_color="#1E1E1E", corner_radius=RADIUS_MD)
        log_container.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self._log_text = ctk.CTkTextbox(
            log_container, wrap="word",
            font=ctk.CTkFont(size=11, family=FONT_MONO),
            fg_color="#1E1E1E", text_color="#E0E0E0",
            corner_radius=RADIUS_MD)
        self._log_text.pack(fill="both", expand=True, padx=4, pady=4)
        self._log_text.configure(state="disabled")

    # ═══════════ UI 交互 ═══════════

    def _on_mode_changed(self):
        mode = self._mode_var.get()
        if mode == "package":
            self._package_box.pack(fill="x", pady=(0, 8))
        else:
            self._package_box.pack_forget()

    def _browse_package(self):
        path = filedialog.askdirectory(parent=self, title="选择刷机包目录")
        if path:
            self._pkg_entry.delete(0, "end")
            self._pkg_entry.insert(0, path)

    def _on_region_changed(self, choice):
        """地区变化时清空运营商选择"""
        self._carrier_var.set(t("sku_flash.detect_first"))
        self._carrier_menu.configure(values=[t("sku_flash.detect_first")])
        self._carrier_map = {}

    def _on_carrier_selected(self, choice):
        """运营商选择"""
        pass

    def _detect_carriers(self):
        """解析 programutags.bat 获取当前地区的运营商列表（无需交互式执行）"""
        if self._detecting:
            self._log("[INFO] 正在检测中，请稍候...")
            return
        
        pkg_path = self._pkg_entry.get().strip()
        if not pkg_path:
            messagebox.showwarning(t("sku_flash.warn_title"), t("sku_flash.warn_select_pkg"), parent=self)
            return

        bat_path = os.path.join(pkg_path, "programutags.bat")
        if not os.path.isfile(bat_path):
            messagebox.showwarning(t("sku_flash.warn_title"), t("sku_flash.warn_bat_not_found"), parent=self)
            return

        self._detecting = True
        self._set_status(t("sku_flash.detecting_carriers"), ACCENT)
        self._log("[INFO] 解析 programutags.bat 运营商列表...")

        def _do_detect():
            try:
                region = self._region_var.get()
                region_map = {"NA": "5", "LATAM": "1", "EMEA": "2", "APAC": "3", "PRC": "4"}
                region_num = region_map.get(region, "1")
                self._log(f"[DEBUG] 地区: {region}, 编号: {region_num}")

                # 直接解析 bat 文件获取运营商列表
                carrier_list, carrier_map = self._parse_carriers_from_bat(bat_path, region_num)

                if carrier_list:
                    self._carrier_map = carrier_map
                    self.after(0, lambda: self._carrier_menu.configure(values=carrier_list))
                    self.after(0, lambda: self._carrier_var.set(carrier_list[0]))
                    self.after(0, lambda: self._log(f"[OK] 检测到 {len(carrier_list)} 个运营商"))
                    self.after(0, lambda: self._set_status(t("sku_flash.detect_done"), GREEN))
                else:
                    self.after(0, lambda: self._log("[WARN] 未检测到运营商选项"))
                    self.after(0, lambda: self._set_status(t("sku_flash.detect_none"), YELLOW))

            except Exception as e:
                self.after(0, lambda: self._log(f"[ERROR] 检测失败: {e}"))
                self.after(0, lambda: self._set_status(t("sku_flash.detect_fail"), RED))
            finally:
                self._detecting = False

        threading.Thread(target=_do_detect, daemon=True).start()

    def _parse_carriers_from_bat(self, bat_path, region_num):
        """解析 programutags.bat 文件，提取指定地区的运营商列表"""
        carrier_list = []
        carrier_map = {}
        try:
            # 尝试多种编码读取 bat 文件
            content = None
            for enc in ('utf-8', 'gbk', 'cp936', 'latin-1'):
                try:
                    with open(bat_path, 'r', encoding=enc) as f:
                        content = f.read()
                    break
                except (UnicodeDecodeError, UnicodeError):
                    continue
            if content is None:
                return carrier_list, carrier_map

            lines = content.split('\n')
            # 找到对应的 carrier_menu_N 区域
            target_label = f":carrier_menu_{region_num}"
            in_target = False
            for line in lines:
                stripped = line.strip()
                # 进入目标区域
                if stripped.lower().startswith(target_label.lower()):
                    in_target = True
                    continue
                # 遇到下一个区域或退出则停止
                if in_target and (stripped.startswith(':carrier_menu_') or stripped.lower().startswith('exit')):
                    break
                if in_target:
                    # 解析 ECHO. N - 运营商名称
                    if stripped.upper().startswith('ECHO.'):
                        echo_content = stripped[5:].strip()
                        if ' - ' in echo_content:
                            parts = echo_content.split(' - ', 1)
                            num = parts[0].strip()
                            name = parts[1].strip()
                            if num.isdigit() and name and 'Quit' not in name:
                                carrier_list.append(name)
                                carrier_map[name] = num
                                self._log(f"[DEBUG] 添加运营商: {name} -> {num}")
        except Exception as e:
            self._log(f"[ERROR] 解析 bat 文件失败: {e}")
        return carrier_list, carrier_map

    def _parse_carrier_code(self, bat_path, region_num, carrier_num):
        """从 programutags.bat 解析指定地区和运营商编号对应的 carrier code"""
        try:
            content = None
            for enc in ('utf-8', 'gbk', 'cp936', 'latin-1'):
                try:
                    with open(bat_path, 'r', encoding=enc) as f:
                        content = f.read()
                    break
                except (UnicodeDecodeError, UnicodeError):
                    continue
            if content is None:
                return None

            lines = content.split('\n')
            target_label = f":carrier_menu_{region_num}"
            in_target = False
            for idx, line in enumerate(lines):
                stripped = line.strip()
                if stripped.lower().startswith(target_label.lower()):
                    in_target = True
                    continue
                if in_target and (stripped.startswith(':carrier_menu_') or stripped.lower().startswith('exit')):
                    break
                if in_target:
                    # 解析 IF "%choice%"=="N" ( SET carrier=xxx )
                    if 'IF "%choice%"' in line or 'if "%choice%"' in line.lower():
                        # 提取编号
                        import re
                        m = re.search(r'"%choice%"\s*==\s*"(\d+)"', line, re.IGNORECASE)
                        if m and m.group(1) == carrier_num:
                            # 下一行应该是 SET carrier=xxx
                            for j in range(idx + 1, min(idx + 5, len(lines))):
                                next_line = lines[j].strip()
                                if next_line.upper().startswith('SET') and 'carrier' in next_line.lower():
                                    # SET carrier=retbr
                                    cm = re.search(r'carrier\s*=\s*(\S+)', next_line, re.IGNORECASE)
                                    if cm:
                                        code = cm.group(1).strip().rstrip(')')
                                        self._log(f"[DEBUG] 解析 carrier code: {carrier_num} -> {code}")
                                        return code
        except Exception as e:
            self._log(f"[ERROR] 解析 carrier code 失败: {e}")
        return None

    def _refresh_and_detect(self):
        """刷新设备并检测当前 SKU（同时检测 adb 和 fastboot 设备）"""
        self._log("[INFO] 正在刷新设备列表...")
        self._set_status(t("sku_flash.detecting"), ACCENT)

        def _do_detect():
            # 检测 adb 设备
            adb_devices = ADBManager.list_devices()

            # 检测 fastboot 设备
            fastboot_devices = []
            try:
                result = sp.run("fastboot devices", shell=True, capture_output=True,
                                text=True, timeout=10)
                for line in (result.stdout or "").strip().splitlines():
                    line = line.strip()
                    if line and "\t" in line:
                        serial = line.split("\t")[0]
                        fastboot_devices.append({
                            "serial": serial,
                            "model": "[fastboot]",
                            "state": "fastboot"
                        })
            except Exception:
                pass

            # 合并设备列表
            devices = adb_devices + fastboot_devices
            self._devices = devices

            if devices:
                device_options = [f"{d['serial']} ({d.get('model', '')}) [{d.get('state', '')}]" for d in devices]
            else:
                device_options = [t("sku_flash.no_device")]

            self.after(0, lambda: self._device_menu.configure(values=device_options))

            if not devices:
                self.after(0, lambda: self._log("[WARN] 未检测到设备"))
                self.after(0, lambda: self._set_status(t("sku_flash.no_device"), RED))
                return

            self.after(0, lambda: self._log(f"[INFO] 检测到 {len(adb_devices)} 个 adb 设备, {len(fastboot_devices)} 个 fastboot 设备"))

            # 尝试获取当前 SKU（仅 adb 设备）
            if adb_devices:
                serial = adb_devices[0]['serial']
                try:
                    result = sp.run(
                        f'adb -s {serial} shell getprop ro.boot.hardware.sku',
                        shell=True, capture_output=True, text=True, timeout=10)
                    current_sku = (result.stdout or "").strip()
                    if current_sku:
                        self.after(0, lambda: self._current_sku_label.configure(
                            text=t("sku_flash.current_sku").format(sku=current_sku)))
                        self.after(0, lambda: self._log(f"[INFO] 当前 SKU: {current_sku}"))
                    else:
                        result2 = sp.run(
                            f'adb -s {serial} shell getprop ro.product.device',
                            shell=True, capture_output=True, text=True, timeout=10)
                        device_name = (result2.stdout or "").strip()
                        self.after(0, lambda: self._current_sku_label.configure(
                            text=t("sku_flash.current_device").format(name=device_name)))
                except Exception as e:
                    self.after(0, lambda: self._log(f"[WARN] 检测 SKU 失败: {e}"))
            elif fastboot_devices:
                self.after(0, lambda: self._current_sku_label.configure(
                    text=t("sku_flash.device_fastboot")))

            self.after(0, lambda: self._set_status(t("sku_flash.detect_done"), GREEN))

        threading.Thread(target=_do_detect, daemon=True).start()

    # ═══════════ 执行刷写 ═══════════

    def _start_flash(self):
        """开始刷写"""
        mode = self._mode_var.get()
        sku = self._sku_entry.get().strip()

        # 模式 B (fastboot oem) 需要 SKU
        if mode == "fastboot" and not sku:
            messagebox.showwarning(t("sku_flash.warn_title"), t("sku_flash.warn_input_sku"), parent=self)
            return

        # 获取选中设备
        selected = self._device_menu.get()
        if selected == t("sku_flash.no_device") or not self._devices:
            messagebox.showwarning(t("sku_flash.warn_title"), t("sku_flash.warn_select_device"), parent=self)
            return

        serial = selected.split(" ")[0]

        # 模式 A (修改刷机包) 检查刷机包路径
        if mode == "package":
            pkg_path = self._pkg_entry.get().strip()
            if not pkg_path:
                messagebox.showwarning(t("sku_flash.warn_title"), t("sku_flash.warn_select_dir"), parent=self)
                return
            bat_path = os.path.join(pkg_path, "programutags.bat")
            if not os.path.isfile(bat_path):
                messagebox.showwarning(t("sku_flash.warn_title"), t("sku_flash.warn_pkg_bat_not_found"), parent=self)
                return

        self._running = True
        self._btn_start.configure(state="disabled")
        self._set_status(t("sku_flash.running"), GREEN)
        self._log(f"\n{'='*50}")
        self._log(f"[START] 开始刷写 SKU: {sku}")
        self._log(f"模式: {'fastboot oem' if mode == 'fastboot' else '修改刷机包'}")
        self._log(f"设备: {serial}")
        self._log(f"{'='*50}\n")

        if mode == "fastboot":
            threading.Thread(target=self._flash_fastboot,
                             args=(serial, sku), daemon=True).start()
        else:
            pkg_path = self._pkg_entry.get().strip()
            threading.Thread(target=self._flash_package,
                             args=(serial, sku, pkg_path), daemon=True).start()

    def _flash_fastboot(self, serial, sku):
        """模式 B: fastboot oem 刷 SKU"""
        try:
            # 检查设备是否在 fastboot 模式
            self._log("[1/3] 检查设备状态...")
            result = sp.run("fastboot devices", shell=True, capture_output=True,
                            text=True, timeout=10)
            fastboot_devices = (result.stdout or "").strip()

            if serial not in fastboot_devices:
                self._log("[INFO] 设备不在 fastboot 模式，尝试重启到 fastboot...")
                sp.run(f"adb -s {serial} reboot bootloader", shell=True,
                       capture_output=True, timeout=30)
                time.sleep(5)

                # 再次检查
                result = sp.run("fastboot devices", shell=True, capture_output=True,
                                text=True, timeout=10)
                fastboot_devices = (result.stdout or "").strip()
                if serial not in fastboot_devices:
                    self._log("[ERROR] 设备未进入 fastboot 模式")
                    self._set_status(t("sku_flash.status_fail_device"), RED)
                    return

            self._log(f"[OK] 设备已在 fastboot 模式")

            # 执行 fastboot oem config sku
            self._log(f"\n[2/3] 执行: fastboot oem config sku {sku}")
            result = sp.run(
                f"fastboot -s {serial} oem config sku {sku}",
                shell=True, capture_output=True, text=True, timeout=60)

            output = (result.stdout or "").strip()
            err = (result.stderr or "").strip()
            if output:
                self._log(output)
            if err:
                self._log(err)

            if result.returncode != 0:
                self._log(f"[ERROR] fastboot oem config sku 失败 (code={result.returncode})")
                self._set_status(t("sku_flash.status_fail"), RED)
                return

            self._log("[OK] SKU 配置成功")

            # 执行 fastboot -w
            self._log(f"\n[3/3] 执行: fastboot -w (清除用户数据)")
            result = sp.run(
                f"fastboot -s {serial} -w",
                shell=True, capture_output=True, text=True, timeout=120)

            output = (result.stdout or "").strip()
            err = (result.stderr or "").strip()
            if output:
                self._log(output)
            if err:
                self._log(err)

            if result.returncode != 0:
                self._log(f"[WARN] fastboot -w 返回码: {result.returncode}")

            self._log(f"\n{'='*50}")
            self._log("[DONE] SKU 刷写完成！设备将重启...")
            self._set_status(t("sku_flash.status_done"), GREEN)

            # 重启设备
            sp.run(f"fastboot -s {serial} reboot", shell=True,
                   capture_output=True, timeout=30)

        except Exception as e:
            self._log(f"[ERROR] {e}")
            self._set_status(t("sku_flash.status_fail"), RED)
        finally:
            self._running = False
            self.after(0, lambda: self._btn_start.configure(state="normal"))

    def _flash_package(self, serial, sku, pkg_path):
        """模式 A: 修改刷机包刷 SKU"""
        try:
            bat_path = os.path.join(pkg_path, "programutags.bat")

            # 获取用户选择的地区和运营商
            region = self._region_var.get()
            carrier = self._carrier_var.get()

            # 解析 bat 文件获取 carrier code
            region_map = {"LATAM": "1", "EMEA": "2", "APAC": "3", "PRC": "4", "NA": "5"}
            region_num = region_map.get(region, "1")
            carrier_num = self._carrier_map.get(carrier, "1")

            self._log(f"[INFO] 地区: {region} ({region_num}), 运营商: {carrier} ({carrier_num})")

            # 直接从 bat 文件解析 carrier code，无需交互式执行
            carrier_code = self._parse_carrier_code(bat_path, region_num, carrier_num)
            if not carrier_code:
                self._log("[ERROR] 无法从 programutags.bat 解析运营商代码")
                self._set_status(t("sku_flash.status_fail_carrier"), RED)
                return

            self._log(f"[OK] 运营商代码: {carrier_code}")

            # 进入 fastboot 模式
            self._log(f"[0/2] 进入 fastboot 模式...")
            try:
                self._log("[INFO] 尝试使用 adb reboot bootloader...")
                result = sp.run(
                    ["adb", "-s", serial, "reboot", "bootloader"],
                    capture_output=True, text=True, timeout=30)
                if result.returncode == 0:
                    self._log("[OK] 已发送 reboot bootloader 命令")
                else:
                    self._log(f"[WARN] adb reboot bootloader 失败: {result.stderr}")
                    result = sp.run(
                        ["fastboot", "-s", serial, "reboot", "bootloader"],
                        capture_output=True, text=True, timeout=30)
                    if result.returncode == 0:
                        self._log("[OK] 已发送 fastboot reboot bootloader 命令")
                    else:
                        self._log(f"[WARN] fastboot reboot bootloader 失败: {result.stderr}")
            except sp.TimeoutExpired:
                self._log("[WARN] 命令执行超时，设备可能已进入 fastboot 模式")
            except Exception as e:
                self._log(f"[ERROR] 进入 fastboot 模式失败: {e}")
            
            self._log("[INFO] 等待设备进入 fastboot 模式 (10秒)...")
            time.sleep(10)
            self._log("[OK] 已进入 fastboot 模式")

            # 直接执行 fastboot 命令设置 carrier（替代 programutags.bat）
            self._log(f"[1/2] 执行 fastboot 命令...")
            self._log(f"  fastboot erase frp")
            result = sp.run(
                ["fastboot", "-s", serial, "erase", "frp"],
                capture_output=True, text=True, timeout=60)
            if result.returncode == 0:
                self._log("[OK] fastboot erase frp 完成")
            else:
                self._log(f"[WARN] fastboot erase frp: {(result.stdout or '').strip()} {(result.stderr or '').strip()}")

            self._log(f"  fastboot oem config carrier {carrier_code}")
            result = sp.run(
                ["fastboot", "-s", serial, "oem", "config", "carrier", carrier_code],
                capture_output=True, text=True, timeout=60)
            output = (result.stdout or "").strip()
            err = (result.stderr or "").strip()
            if output:
                self._log(output)
            if err:
                self._log(err)
            if result.returncode == 0:
                self._log("[OK] fastboot oem config carrier 完成")
            else:
                self._log(f"[ERROR] fastboot oem config carrier 失败 (code={result.returncode})")
                self._set_status(t("sku_flash.status_fail"), RED)
                return

            # 刷机步骤
            self._log(f"\n[2/2] 进入 fastboot 模式准备刷机...")
            try:
                self._log("[INFO] 尝试使用 adb reboot bootloader...")
                result = sp.run(
                    ["adb", "-s", serial, "reboot", "bootloader"],
                    capture_output=True, text=True, timeout=30)
                if result.returncode == 0:
                    self._log("[OK] 已发送 reboot bootloader 命令")
                else:
                    result = sp.run(
                        ["fastboot", "-s", serial, "reboot", "bootloader"],
                        capture_output=True, text=True, timeout=30)
                    if result.returncode == 0:
                        self._log("[OK] 已发送 fastboot reboot bootloader 命令")
                    else:
                        self._log(f"[WARN] fastboot reboot bootloader 失败: {result.stderr}")
            except sp.TimeoutExpired:
                self._log("[WARN] 命令执行超时，设备可能已进入 fastboot 模式")
            except Exception as e:
                self._log(f"[ERROR] 进入 fastboot 模式失败: {e}")
            
            self._log("[INFO] 等待设备进入 fastboot 模式 (10秒)...")
            time.sleep(10)
            self._log("[OK] 已进入 fastboot 模式")

            self._log(f"[2/2] 开始刷机...")
            flash_bat = os.path.join(pkg_path, "flashall.bat")
            if os.path.isfile(flash_bat):
                self._log(f"执行: fastboot -w")
                result = sp.run(
                    ["fastboot", "-s", serial, "-w"],
                    capture_output=True, text=True, timeout=120)
                if result.returncode == 0:
                    self._log("[OK] fastboot -w 完成")
                else:
                    self._log(f"[WARN] fastboot -w 失败: {result.stderr}")

                self._log(f"执行: fastboot erase frp")
                result = sp.run(
                    ["fastboot", "-s", serial, "erase", "frp"],
                    capture_output=True, text=True, timeout=60)
                if result.returncode == 0:
                    self._log("[OK] fastboot erase frp 完成")
                else:
                    self._log(f"[WARN] fastboot erase frp 失败: {result.stderr}")

                self._log(f"执行: call flashall.bat /eu /bd")
                result = sp.run(
                    ["cmd", "/c", "call", "flashall.bat", "/eu", "/bd"],
                    cwd=pkg_path,
                    capture_output=True, text=True, timeout=600)

                output = (result.stdout or "").strip()
                if output:
                    self._log(output[-2000:])

                if result.returncode == 0:
                    self._log("\n[DONE] 刷机完成！")
                    self._set_status(t("sku_flash.status_done"), GREEN)
                else:
                    self._log(f"\n[ERROR] 刷机失败 (code={result.returncode})")
                    self._set_status(t("sku_flash.status_fail"), RED)
            else:
                self._log("[WARN] 未找到 flashall.bat，请手动刷机")
                self._set_status(t("sku_flash.status_manual"), YELLOW)

        except Exception as e:
            self._log(f"[ERROR] {e}")
            self._set_status(t("sku_flash.status_fail"), RED)
        finally:
            self._running = False
            self._current_process = None
            self.after(0, lambda: self._btn_start.configure(state="normal"))

    # ═══════════ 工具方法 ═══════════

    def _log(self, msg):
        def _do():
            self._log_text.configure(state="normal")
            self._log_text.insert("end", msg + "\n")
            self._log_text.see("end")
            self._log_text.configure(state="disabled")
        self.after(0, _do)

    def _set_status(self, text, color=TEXT_SECONDARY):
        self.after(0, lambda: self._status_label.configure(text=text, text_color=color))

    def _clear_log(self):
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")
        self._log_text.configure(state="disabled")

    def destroy(self):
        """关闭时清理"""
        self._running = False
        if self._current_process:
            try:
                self._current_process.kill()
            except Exception:
                pass
        super().destroy()
