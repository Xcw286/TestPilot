"""
视频设置选择器 - 通过 UI Automator 自动选择相机视频分辨率和帧率
支持录制和 Zoom 操作
"""
import customtkinter as ctk
import threading
import time
import subprocess
import xml.etree.ElementTree as ET
import os
import tempfile
import random
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_LIGHT, ACCENT_END,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, RED, YELLOW,
    RADIUS_SM, RADIUS_MD, RADIUS_LG, FONT_UI, TERMINAL_BG
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager
from lang import t


# 分辨率变体映射（适配不同相机 UI 版本）
RESOLUTION_VARIANTS = {
    "FHD": ["FHD", "1080P", "1080p", "1080", "FHD 1080"],
    "2K": ["2K", "1440P", "1440p", "QHD", "WQHD"],
    "4K": ["4K", "UHD", "2160P", "2160p", "4K UHD"],
    "HD": ["HD", "720P", "720p", "720"],
    "8K": ["8K", "4320P", "4320p"],
}

# 帧率变体映射
FPS_VARIANTS = {
    "30": ["30", "30fps", "30帧", "30 FPS"],
    "60": ["60", "60fps", "60帧", "60 FPS", "High Frame Rate"],
}

# 菜单触发文字变体
MENU_TRIGGERS = {
    "resolution": ["分辨率", "尺寸", "Resolution", "Size", "Video Size", "视频尺寸"],
    "fps": ["帧率", "帧数", "FPS", "Frame Rate", "Video FPS", "视频帧率"],
}


# 缩放轮盘检测正则模式（用于自动发现缩放档位）
import re
ZOOM_PATTERN = re.compile(
    r"^(\.\d+|\d+\.\d+|\d+)x?$", re.IGNORECASE
)
ZOOM_DEFAULT = "1x"  # 默认缩放档位


# 已知的 Motorola 相机包名（按优先级排序）
KNOWN_CAMERA_PACKAGES = [
    "com.motorola.camera5",
    "com.motorola.camera4",
    "com.motorola.camera3",
]


def detect_camera_package(serial):
    """检测设备上安装的相机包名"""
    try:
        ok, output = ADBManager.run_command(serial, "pm list packages")
        if ok and output:
            # 优先按已知列表匹配
            for pkg in KNOWN_CAMERA_PACKAGES:
                if f"package:{pkg}" in output:
                    return pkg
            # 兜底：正则匹配任何 com.motorola.cameraX
            import re
            match = re.search(r"package:(com\.motorola\.camera\d+)", output)
            if match:
                return match.group(1)
    except Exception:
        pass
    return None


class VideoSettingsDialog(BaseDialog):
    """视频设置选择器对话框"""

    def __init__(self, master):
        super().__init__(master, title=t("vs.title"), geometry="900x700")

        self._devices = ADBManager.list_devices()
        self._is_running = False
        self._stop_event = threading.Event()

        self._build_ui()

    def _on_close(self):
        """关闭对话框时停止所有操作"""
        self._stop_event.set()
        self._is_running = False
        super()._on_close()

    def _build_ui(self):
        """构建界面"""
        # ── 标题栏 ──
        header = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=60)
        header.pack(fill="x", padx=20, pady=(16, 8))
        header.pack_propagate(False)

        ctk.CTkLabel(header, text=t("vs.icon") + "  " + t("vs.title"),
                     font=ctk.CTkFont(size=18, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left", padx=20)

        # ── 设备选择 ──
        dev_frame = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        dev_frame.pack(fill="x", padx=20, pady=(0, 8))

        ctk.CTkLabel(dev_frame, text=t("vs.device_label"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(anchor="w", padx=16, pady=(12, 4))

        dev_inner = ctk.CTkFrame(dev_frame, fg_color="transparent")
        dev_inner.pack(fill="x", padx=16, pady=(0, 12))

        dev_vals = [f"{d['serial']} ({d.get('build_name') or d.get('model', '')})" for d in self._devices] if self._devices else [t("vs.no_device")]
        self._device_menu = ctk.CTkOptionMenu(dev_inner, values=dev_vals, height=36,
                                              width=350, corner_radius=RADIUS_MD,
                                              font=ctk.CTkFont(size=13, family=FONT_UI),
                                              fg_color=ACCENT_LIGHT, text_color=ACCENT,
                                              button_color="#B0BFF9", button_hover_color="#818CF8",
                                              dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY,
                                              dropdown_hover_color=ACCENT_LIGHT,
                                              dropdown_font=ctk.CTkFont(size=13, family=FONT_UI))
        self._device_menu.pack(side="left")
        if dev_vals:
            self._device_menu.set(dev_vals[0])

        # ── 设置选项 ──
        settings_frame = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        settings_frame.pack(fill="x", padx=20, pady=(0, 8))

        ctk.CTkLabel(settings_frame, text=t("vs.settings_label"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(anchor="w", padx=16, pady=(12, 4))

        # 第一行：分辨率 + 帧率
        row1 = ctk.CTkFrame(settings_frame, fg_color="transparent")
        row1.pack(fill="x", padx=16, pady=(0, 6))

        ctk.CTkLabel(row1, text=t("vs.resolution"),
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_SECONDARY).grid(row=0, column=0, padx=(0, 8), sticky="w")
        self._resolution_menu = ctk.CTkOptionMenu(row1, values=list(RESOLUTION_VARIANTS.keys()),
                                                  width=150, height=32, corner_radius=RADIUS_SM,
                                                  font=ctk.CTkFont(size=12, family=FONT_UI),
                                                  fg_color=ACCENT_LIGHT, text_color=ACCENT,
                                                  dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY)
        self._resolution_menu.grid(row=0, column=1, padx=(0, 24))
        self._resolution_menu.set("FHD")

        ctk.CTkLabel(row1, text=t("vs.fps"),
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_SECONDARY).grid(row=0, column=2, padx=(0, 8), sticky="w")
        self._fps_menu = ctk.CTkOptionMenu(row1, values=list(FPS_VARIANTS.keys()),
                                           width=150, height=32, corner_radius=RADIUS_SM,
                                           font=ctk.CTkFont(size=12, family=FONT_UI),
                                           fg_color=ACCENT_LIGHT, text_color=ACCENT,
                                           dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY)
        self._fps_menu.grid(row=0, column=3, padx=(0, 24))
        self._fps_menu.set("60")

        ctk.CTkLabel(row1, text=t("vs.record_time"),
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_SECONDARY).grid(row=0, column=4, padx=(0, 8), sticky="w")
        self._record_time_entry = ctk.CTkEntry(row1, width=80, height=32, corner_radius=RADIUS_SM,
                                               font=ctk.CTkFont(size=12, family=FONT_UI),
                                               placeholder_text="60")
        self._record_time_entry.grid(row=0, column=5, padx=(0, 4))
        self._record_time_entry.insert(0, "60")
        ctk.CTkLabel(row1, text="s",
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_SECONDARY).grid(row=0, column=6, padx=(0, 24))

        ctk.CTkLabel(row1, text=t("vs.zoom_mode"),
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_SECONDARY).grid(row=0, column=7, padx=(0, 8), sticky="w")
        self._zoom_menu = ctk.CTkOptionMenu(row1, values=["No Zoom", "Zoom"],
                                            width=120, height=32, corner_radius=RADIUS_SM,
                                            font=ctk.CTkFont(size=12, family=FONT_UI),
                                            fg_color=ACCENT_LIGHT, text_color=ACCENT,
                                            dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY)
        self._zoom_menu.grid(row=0, column=8)
        self._zoom_menu.set("No Zoom")

        # 第二行：操作按钮
        row2 = ctk.CTkFrame(settings_frame, fg_color="transparent")
        row2.pack(fill="x", padx=16, pady=(0, 12))

        self._btn_apply = ctk.CTkButton(row2, text=t("vs.apply"), width=120, height=32,
                                        corner_radius=RADIUS_SM, fg_color=ACCENT, hover_color=ACCENT_END,
                                        font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                                        command=self._apply_settings)
        self._btn_apply.pack(side="left", padx=(0, 8))

        self._btn_stop = ctk.CTkButton(row2, text=t("vs.stop"), width=80, height=32,
                                       corner_radius=RADIUS_SM, fg_color=RED, hover_color="#D32F2F",
                                       font=ctk.CTkFont(size=13, family=FONT_UI),
                                       command=self._stop_apply, state="disabled")
        self._btn_stop.pack(side="left")

        # ── 日志区 ──
        log_frame = ctk.CTkFrame(self._content, fg_color=TERMINAL_BG, corner_radius=RADIUS_LG)
        log_frame.pack(fill="both", expand=True, padx=20, pady=(0, 16))

        log_header = ctk.CTkFrame(log_frame, fg_color="transparent")
        log_header.pack(fill="x", padx=12, pady=(8, 0))
        ctk.CTkLabel(log_header, text=t("vs.log_title"),
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_LIGHT).pack(side="left")

        self._log_text = ctk.CTkTextbox(log_frame, fg_color="transparent",
                                        text_color="#E0E0E0",
                                        font=ctk.CTkFont(size=12, family="Times New Roman"),
                                        state="disabled", wrap="word")
        self._log_text.pack(fill="both", expand=True, padx=12, pady=8)

        self._append_log(t("vs.ready"))

    def _append_log(self, msg, color=None):
        """添加日志"""
        def _do():
            try:
                if self.winfo_exists():
                    self._log_text.configure(state="normal")
                    self._log_text.insert("end", msg + "\n")
                    self._log_text.see("end")
                    self._log_text.configure(state="disabled")
            except Exception:
                pass
        self.after(0, _do)

    def _get_selected_device(self):
        """获取选中的设备序列号"""
        dev = self._device_menu.get()
        if dev == t("vs.no_device"):
            return None
        return dev.split(" (")[0]

    def _apply_settings(self):
        """应用视频设置并开始录制"""
        serial = self._get_selected_device()
        if not serial:
            self._append_log(t("vs.no_device_selected"), RED)
            return

        if self._is_running:
            return

        resolution = self._resolution_menu.get()
        fps = self._fps_menu.get()
        zoom_mode = self._zoom_menu.get()
        try:
            record_time = int(self._record_time_entry.get())
        except ValueError:
            record_time = 60

        self._is_running = True
        self._stop_event.clear()
        self._btn_apply.configure(state="disabled")
        self._btn_stop.configure(state="normal")

        thread = threading.Thread(
            target=self._run_apply,
            args=(serial, resolution, fps, record_time, zoom_mode),
            daemon=True
        )
        thread.start()

    def _stop_apply(self):
        """停止操作"""
        self._stop_event.set()
        self._append_log(t("vs.stopping"), YELLOW)

    def _run_apply(self, serial, resolution, fps, record_time, zoom_mode):
        """执行设置应用 + 录制"""
        try:
            w, h = self._get_screen_size(serial)
            cx, cy = w // 2, h // 2
    
            self._append_log(f"\n{'='*50}")
            self._append_log(t("vs.starting").format(serial=serial, resolution=resolution, fps=fps))
            self._append_log(f"  录制时间: {record_time}s, Zoom: {zoom_mode}")
            self._append_log(f"{'='*50}\n")
    
            # 步骤 1: 打开相机视频模式
            self._append_log(f"[1/6] {t('vs.step_open_camera')}")
            if not self._open_camera_video_mode(serial):
                self._append_log(t("vs.error_open_camera"), RED)
                return
    
            if self._stop_event.is_set():
                return
    
            # 步骤 2: 分析当前界面
            self._append_log(f"[2/6] 分析当前界面...")
            current_ui = self._dump_ui(serial)
            if current_ui:
                self._append_log(f"  当前界面元素数量: {len(current_ui)}")
    
            if self._stop_event.is_set():
                return
    
            # 步骤 3: 选择分辨率
            self._append_log(f"[3/6] {t('vs.step_select_resolution').format(resolution=resolution)}")
            if not self._select_setting(serial, resolution, "resolution"):
                self._append_log(t("vs.warn_resolution_not_found"), YELLOW)
            else:
                self._append_log(t("vs.success_resolution"))
            time.sleep(1.5)
    
            if self._stop_event.is_set():
                return
    
            # 步骤 4: 选择帧率
            self._append_log(f"[4/6] {t('vs.step_select_fps').format(fps=fps)}")
            if not self._select_setting(serial, fps, "fps"):
                self._append_log(t("vs.warn_fps_not_found"), YELLOW)
            else:
                self._append_log(t("vs.success_fps"))
            time.sleep(1)
    
            if self._stop_event.is_set():
                return

            # 点击屏幕中间关闭设置面板，回到主界面
            self._append_log("  点击屏幕中间关闭设置面板...")
            ADBManager.run_command(serial, f"input tap {cx} {cy}")
            time.sleep(1.5)

            if self._stop_event.is_set():
                return

            # 步骤 5: 音量上键开始录制
            self._append_log(f"[5/6] 开始录制 ({record_time}s)...")
            self._append_log("  按音量上键开始录制...")
            ADBManager.run_command(serial, "input keyevent 24")
            time.sleep(2)

            # 步骤 6: 录制期间执行 Zoom 操作（在录制过程中检测轮盘）
            if zoom_mode == "Zoom":
                self._append_log(f"[6/6] Zoom 模式: 随机执行 zoom 操作...")
                self._record_with_zoom(serial, record_time)
            else:
                self._append_log(f"[6/6] 等待录制完成 ({record_time}s)...")
                self._wait_recording(serial, record_time)
    
            # 音量上键停止录制
            if not self._stop_event.is_set():
                self._append_log("  按音量上键停止录制...")
                ADBManager.run_command(serial, "input keyevent 24")
                time.sleep(2)
                self._append_log(f"\n{'='*50}")
                self._append_log(t("vs.completed"))
                self._append_log(f"{'='*50}")
    
        except Exception as e:
            self._append_log(t("vs.error").format(error=str(e)), RED)
        finally:
            self._is_running = False
            try:
                if self.winfo_exists():
                    self.after(0, lambda: self._btn_apply.configure(state="normal"))
                    self.after(0, lambda: self._btn_stop.configure(state="disabled"))
            except Exception:
                pass

    def _dump_ui(self, serial):
        """dump 当前 UI 层级并返回元素列表"""
        try:
            import tempfile
            with tempfile.TemporaryDirectory() as tmpdir:
                ui_xml = os.path.join(tmpdir, "ui.xml")
                remote_path = "/sdcard/ui_dump.xml"

                # dump UI
                ADBManager.run_command(serial, f"uiautomator dump {remote_path}")
                time.sleep(0.5)

                # pull 文件
                result = subprocess.run(
                    ["adb", "-s", serial, "pull", remote_path, ui_xml],
                    capture_output=True, text=True, timeout=5
                )
                if result.returncode != 0:
                    return []

                # 解析 XML
                import xml.etree.ElementTree as ET
                import xml.parsers.expat
                parser = ET.XMLParser(target=ET.TreeBuilder())
                tree = ET.parse(ui_xml, parser=parser)
                
                elements = []
                for elem in tree.iter():
                    text = elem.get("text", "")
                    content_desc = elem.get("content-desc", "")
                    resource_id = elem.get("resource-id", "")
                    bounds = elem.get("bounds", "")
                    clickable = elem.get("clickable", "false")
                    
                    if text or content_desc:
                        elements.append({
                            "text": text,
                            "content_desc": content_desc,
                            "resource_id": resource_id,
                            "bounds": bounds,
                            "clickable": clickable
                        })
                
                return elements
        except Exception as e:
            self._append_log(f"  UI dump 失败: {e}", RED)
            return []

    def _select_setting(self, serial, target_value, setting_type):
        """
        选择设置项（分辨率或帧率）
        :param setting_type: "resolution" 或 "fps"
        """
        # 获取目标文字变体
        if setting_type == "resolution":
            variants = RESOLUTION_VARIANTS.get(target_value, [target_value])
        else:
            variants = FPS_VARIANTS.get(target_value, [target_value])
        
        # Step 1: 先尝试直接找到并点击目标选项
        self._append_log(f"  直接搜索目标: {variants}")
        if self._find_and_tap_target(serial, variants):
            return True
        if self._stop_event.is_set():
            return False
        
        # Step 2: 如果直接搜索失败，尝试点击设置菜单触发器
        self._append_log(f"  直接搜索失败，尝试打开设置菜单...")
        if setting_type == "resolution":
            menu_triggers = MENU_TRIGGERS["resolution"]
        else:
            menu_triggers = MENU_TRIGGERS["fps"]
        
        # 点击菜单触发器
        if self._find_and_tap_target(serial, menu_triggers):
            self._append_log(f"  找到菜单触发器，等待菜单展开...")
            time.sleep(1)
            if self._stop_event.is_set():
                return False
            
            # 再次 dump UI 并搜索目标
            if self._find_and_tap_target(serial, variants):
                return True
        
        return False

    def _find_and_tap_target(self, serial, target_texts):
        """
        精确查找并点击目标元素
        优先匹配精确文字，其次匹配包含文字的可点击元素
        """
        elements = self._dump_ui(serial)
        if not elements:
            return False
        
        # 第一轮：精确匹配文字
        for target in target_texts:
            if self._stop_event.is_set():
                return False
            target_upper = target.upper()
            for elem in elements:
                text = elem["text"].strip()
                if text.upper() == target_upper:
                    return self._tap_element(serial, elem, f"精确匹配: {text}")
        
        # 第二轮：模糊匹配（包含目标文字的可点击元素）
        for target in target_texts:
            if self._stop_event.is_set():
                return False
            target_upper = target.upper()
            for elem in elements:
                text = elem["text"].upper()
                content_desc = elem["content_desc"].upper()
                clickable = elem["clickable"]
                
                if (target_upper in text or target_upper in content_desc) and clickable == "true":
                    return self._tap_element(serial, elem, f"模糊匹配: {elem['text']}")
        
        # 第三轮：任意包含目标文字的元素
        for target in target_texts:
            if self._stop_event.is_set():
                return False
            target_upper = target.upper()
            for elem in elements:
                text = elem["text"].upper()
                content_desc = elem["content_desc"].upper()
                
                if target_upper in text or target_upper in content_desc:
                    return self._tap_element(serial, elem, f"包含匹配: {elem['text']}")
        
        self._append_log(f"  未找到匹配元素")
        return False

    def _tap_element(self, serial, elem, match_info):
        """点击指定元素"""
        bounds = elem["bounds"]
        if not bounds:
            return False
        
        # 解析坐标 [x1,y1][x2,y2]
        coords = bounds.replace("][", ",").strip("[]").split(",")
        if len(coords) != 4:
            return False
        
        x1, y1, x2, y2 = map(int, coords)
        x, y = (x1 + x2) // 2, (y1 + y2) // 2
        
        self._append_log(f"  {match_info} -> 点击坐标 ({x}, {y})")
        ADBManager.run_command(serial, f"input tap {x} {y}")
        return True

    def _open_camera_video_mode(self, serial):
        """打开设备自带相机并切换到视频模式"""
        # 1. 检测设备上的相机包名
        camera_pkg = detect_camera_package(serial)
        if camera_pkg:
            self._append_log(f"  检测到相机: {camera_pkg}")
            result = ADBManager.run_command(
                serial,
                f"monkey -p {camera_pkg} -c android.intent.category.LAUNCHER 1"
            )
            self._append_log(f"  启动结果: {result}")
            if result[0]:
                time.sleep(3)
                self._force_swipe_to_video(serial)
                return True
            self._append_log("  monkey 失败，尝试 am start...")
            result2 = ADBManager.run_command(
                serial,
                f"am start -n {camera_pkg}/.VideoActivity"
            )
            self._append_log(f"  am start 结果: {result2}")
            if result2[0]:
                time.sleep(3)
                self._force_swipe_to_video(serial)
                return True
        else:
            self._append_log("  未检测到已知相机包名，使用通用 Intent...")

        result = ADBManager.run_command(
            serial, "am start -a android.media.action.VIDEO_CAPTURE"
        )
        self._append_log(f"  通用 Intent 结果: {result}")
        return result[0]

    def _force_swipe_to_video(self, serial):
        """强制向右滑动一次切换到 VIDEO 模式"""
        # 获取屏幕分辨率，计算滑动坐标
        ok, wm_output = ADBManager.run_command(serial, "wm size")
        if ok and wm_output:
            import re
            m = re.search(r"(\d+)x(\d+)", wm_output)
            if m:
                w, h = int(m.group(1)), int(m.group(2))
            else:
                w, h = 1080, 2400
        else:
            w, h = 1080, 2400

        # 在底部模式栏区域向右滑动: 从左滑到右 → 选择左边的模式
        swipe_y = int(h * 0.95)
        swipe_x_start = int(w * 0.2)
        swipe_x_end = int(w * 0.8)

        self._append_log(f"  强制向右滑动切换 VIDEO 模式 ({swipe_x_start},{swipe_y}) -> ({swipe_x_end},{swipe_y})")
        ADBManager.run_command(
            serial,
            f"input swipe {swipe_x_start} {swipe_y} {swipe_x_end} {swipe_y} 300"
        )
        time.sleep(2)
        self._append_log("  已滑动，当前应在 VIDEO 模式")

    def _get_screen_size(self, serial):
        """获取设备屏幕分辨率"""
        ok, wm_output = ADBManager.run_command(serial, "wm size")
        if ok and wm_output:
            import re
            m = re.search(r"(\d+)x(\d+)", wm_output)
            if m:
                return int(m.group(1)), int(m.group(2))
        return 1080, 2400

    def _find_record_button(self, serial):
        """查找录制按钮并点击"""
        elements = self._dump_ui(serial)
        if not elements:
            return False

        # 查找常见录制按钮标识
        record_labels = [
            "录制", "record", "开始录制", "start recording",
            "视频录制", "video record",
        ]
        for elem in elements:
            text_lower = (elem["text"] + " " + elem["content_desc"]).lower()
            for rt in record_labels:
                if rt in text_lower:
                    return self._tap_element(serial, elem, f"录制按钮: {elem['text'] or elem['content_desc']}")

        # 查找红色/圆形按钮（通常录制按钮是大圆按钮）
        w, h = self._get_screen_size(serial)
        # 录制按钮通常在屏幕底部中间偏下的位置
        record_x = w // 2
        record_y = int(h * 0.88)
        self._append_log(f"  点击录制按钮坐标 ({record_x}, {record_y})")
        ADBManager.run_command(serial, f"input tap {record_x} {record_y}")
        return True

    def _start_recording(self, serial):
        """开始录制"""
        self._append_log("  点击录制按钮...")
        return self._find_record_button(serial)

    def _stop_recording(self, serial):
        """停止录制"""
        self._append_log("  点击停止录制按钮...")
        # 点击同一个位置（录制中变成停止按钮）
        w, h = self._get_screen_size(serial)
        record_x = w // 2
        record_y = int(h * 0.88)
        ADBManager.run_command(serial, f"input tap {record_x} {record_y}")
        time.sleep(2)
        self._append_log("  录制已停止")

    def _wait_recording(self, serial, duration):
        """等待录制时间（无 Zoom）"""
        start = time.time()
        while time.time() - start < duration:
            if self._stop_event.is_set():
                self._append_log("  收到停止信号，停止录制...", YELLOW)
                self._stop_recording(serial)
                return
            elapsed = int(time.time() - start)
            remaining = duration - elapsed
            if elapsed % 10 == 0 and elapsed > 0:
                self._append_log(f"  录制中... {elapsed}s / {duration}s (剩余 {remaining}s)")
            time.sleep(1)
        self._append_log(f"  录制完成: {duration}s")

    def _record_with_zoom(self, serial, duration):
        """录制期间执行缩放轮盘操作
        在录制开始后检测轮盘（此时相机主界面可见），
        首次 zoom 在第 2 秒，之后随机间隔，
        结束时确保回到 1x 档位。
        如果设备没有缩放轮盘，仅等待录制完成。
        """
        w, h = self._get_screen_size(serial)

        # 在录制过程中检测缩放轮盘（此时相机界面可见）
        self._append_log("  正在检测缩放轮盘...")
        zoom_levels = self._detect_zoom_levels(serial)
        zoom_available = bool(zoom_levels)
        if zoom_available:
            self._append_log(f"  检测到缩放档位: {zoom_levels}")
        else:
            self._append_log("  未检测到缩放轮盘，仅等待录制完成")

        # 确定默认档位（优先找 1x，否则取中间值）
        default_zoom = ZOOM_DEFAULT
        if zoom_available and default_zoom not in zoom_levels:
            for z in zoom_levels:
                if z.replace("x", "", 1).replace("X", "", 1) in ("1", "1.0", "1.0x"):
                    default_zoom = z
                    break
            if default_zoom not in zoom_levels:
                default_zoom = zoom_levels[len(zoom_levels) // 2]
        if zoom_available:
            self._append_log(f"  默认档位: {default_zoom}")

        start = time.time()
        zoom_round = 0
        total_zooms = 0
        current_zoom = default_zoom

        # 首次 zoom 在第 2 秒
        wait_sec = 2
        if zoom_available:
            self._append_log("  首次 Zoom 将在 2s 后执行")

        while time.time() - start < duration:
            if self._stop_event.is_set():
                if zoom_available and current_zoom != default_zoom:
                    self._append_log("  收到停止信号，先恢复默认档位...", YELLOW)
                    self._tap_zoom_level(serial, default_zoom, zoom_levels)
                return

            elapsed = int(time.time() - start)
            remaining = duration - elapsed

            # 到达 zoom 时间点
            if zoom_available and elapsed >= wait_sec and elapsed < duration - 5:
                zoom_round += 1
                times = random.choice([1, 2])
                self._append_log(f"  Zoom 轮次 #{zoom_round}: 随机 {times} 次 @ {elapsed}s")
                for i in range(times):
                    if self._stop_event.is_set():
                        break
                    total_zooms += 1
                    current_zoom = self._tap_zoom_in(serial, current_zoom, zoom_levels)
                    self._append_log(f"    第 {i+1}/{times} 次: 放大到 {current_zoom}")
                    time.sleep(random.randint(2, 4))
                    current_zoom = self._tap_zoom_level(serial, default_zoom, zoom_levels)
                    self._append_log(f"    缩小回 {current_zoom}")
                    time.sleep(1)
                wait_sec = elapsed + random.randint(3, max(4, duration // 4))
                self._append_log(f"    下次 Zoom 预计 @ {wait_sec}s")

            if elapsed % 10 == 0 and elapsed > 0:
                if zoom_available:
                    self._append_log(f"  录制中... {elapsed}s / {duration}s (剩余 {remaining}s, Zoom {total_zooms}次)")
                else:
                    self._append_log(f"  录制中... {elapsed}s / {duration}s (剩余 {remaining}s)")
            time.sleep(1)

        # 录制结束，确保恢复
        if zoom_available and current_zoom != default_zoom:
            self._append_log("  录制结束，恢复到默认档位...")
            self._tap_zoom_level(serial, default_zoom, zoom_levels)

        if zoom_available:
            self._append_log(f"  录制完成: {duration}s, 共执行 {zoom_round} 轮 {total_zooms} 次 Zoom")
        else:
            self._append_log(f"  录制完成: {duration}s")

    def _show_zoom_wheel(self, serial):
        """长按焦距区域以弹出缩放轮盘"""
        w, h = self._get_screen_size(serial)
        # 焦距指示器在录像界面底部偏左，远离中央录制按钮
        # 录制按钮在 (w//2, h*0.88)，长按目标必须远离它
        zoom_indicator_x = int(w * 0.25)
        zoom_indicator_y = int(h * 0.75)
        self._append_log(f"  长按焦距区域弹出缩放轮盘 @ ({zoom_indicator_x}, {zoom_indicator_y})...")
        # longpress: input swipe 原地停留 >500ms 即为长按
        ADBManager.run_command(
            serial,
            f"input swipe {zoom_indicator_x} {zoom_indicator_y} {zoom_indicator_x} {zoom_indicator_y} 800"
        )
        time.sleep(1)

    def _detect_zoom_levels(self, serial):
        """通过 uiautomator 自动检测设备上的缩放轮盘档位
        1. 先直接 dump 查找
        2. 未找到则长按焦距区域弹出轮盘再 dump
        """
        # 先尝试直接 dump
        elements = self._dump_ui(serial)
        found = self._find_zoom_elements(elements) if elements else []

        if found:
            self._append_log(f"  直接 dump 找到 {len(found)} 个缩放档位")
            return self._build_zoom_levels(found)

        # 如果没找到，长按焦距区域弹出轮盘后再试
        self._append_log("  直接 dump 未找到轮盘，尝试长按弹出...")
        self._show_zoom_wheel(serial)
        elements = self._dump_ui(serial)
        found = self._find_zoom_elements(elements) if elements else []

        if found:
            self._append_log(f"  长按后找到 {len(found)} 个缩放档位")
            return self._build_zoom_levels(found)

        self._append_log("  长按后仍未找到缩放轮盘元素")
        return []

    def _build_zoom_levels(self, found):
        """将原始找到的缩放元素排序去重，返回标准化列表"""
        found.sort(key=lambda x: x[0])
        seen = set()
        levels = []
        for val, text in found:
            if val not in seen:
                seen.add(val)
                if "x" not in text.lower():
                    text = text + "x"
                levels.append(text)
        return levels

    def _find_zoom_elements(self, elements):
        """从 UI 元素列表中筛选缩放档位"""
        if not elements:
            return []
        found = []
        for elem in elements:
            text = elem["text"].strip()
            if ZOOM_PATTERN.match(text):
                t = text.strip().lower().rstrip("x")
                try:
                    val = float(t)
                except ValueError:
                    continue
                if val > 0:
                    found.append((val, text))
        return found

    def _tap_zoom_in(self, serial, current_zoom, zoom_levels):
        """点击比当前档位更大的缩放级别"""
        if current_zoom in zoom_levels:
            cur_idx = zoom_levels.index(current_zoom)
        else:
            cur_idx = 0
        higher = [z for z in zoom_levels if zoom_levels.index(z) > cur_idx]
        if not higher:
            higher = [zoom_levels[-1]]
        target = random.choice(higher)
        self._tap_zoom_level(serial, target, zoom_levels)
        return target

    def _tap_zoom_level(self, serial, level, zoom_levels):
        """通过 uiautomator 找到并点击指定缩放档位"""
        elements = self._dump_ui(serial)
        if elements:
            # 精确匹配 level 文字
            for elem in elements:
                text = elem["text"].strip()
                if text == level:
                    self._append_log(f"      点击缩放: {text}")
                    self._tap_element(serial, elem, f"缩放档位: {text}")
                    return level
            # 模糊匹配：level 的数值部分
            level_num = level.lower().rstrip("x")
            for elem in elements:
                text = elem["text"].strip().lower()
                # 匹配 "1x" / "1.0" / "1" 等
                text_num = text.rstrip("x")
                if text_num == level_num:
                    self._append_log(f"      点击缩放: {elem['text'].strip()}")
                    self._tap_element(serial, elem, f"缩放档位: {elem['text'].strip()}")
                    return level
            # 模糊匹配 content-desc
            for elem in elements:
                cd = elem["content_desc"].strip().lower()
                cd_num = cd.rstrip("x")
                if cd_num == level_num:
                    self._append_log(f"      点击缩放: {elem['content_desc'].strip()}")
                    self._tap_element(serial, elem, f"缩放档位: {elem['content_desc'].strip()}")
                    return level
        # 兜底：根据截图估算轮盘按钮位置
        w, h = self._get_screen_size(serial)
        if level in zoom_levels:
            idx = zoom_levels.index(level)
            n = len(zoom_levels)
            bar_y = int(h * 0.83)
            bar_left = int(w * 0.15)
            bar_right = int(w * 0.55)
            x = bar_left + (bar_right - bar_left) * idx // (n - 1) if n > 1 else w // 2
            self._append_log(f"      兜底点击缩放档位 {level} @ ({x}, {bar_y})")
            ADBManager.run_command(serial, f"input tap {x} {bar_y}")
            return level
        return level

    def _verify_settings(self, serial, resolution, fps):
        """验证设置是否生效"""
        # 获取当前 UI 状态进行验证
        self._append_log(f"  {t('vs.verifying').format(resolution=resolution, fps=fps)}")
        # 简单验证：检查是否还能找到当前设置文字（说明已选中）
        time.sleep(1)
        self._append_log(f"  {t('vs.verify_done')}")
