import customtkinter as ctk
import threading
import re
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_END, ACCENT_LIGHT, ACCENT_HOVER,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, GREEN, BLUE, RED,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI
)
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager


class PackageListDialog(BaseDialog):
    """查看当前前台应用的包名和 Activity，支持刷新与连续监控"""

    def __init__(self, master):
        super().__init__(master, title="查看当前应用包名", geometry="600x540")

        self._devices = ADBManager.list_devices()
        self._monitoring = False
        self._monitor_timer = None

        # ── 顶部：设备选择 + 刷新按钮 ──
        top = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=56)
        top.pack(fill="x", padx=20, pady=(16, 8))
        top.pack_propagate(False)

        ctk.CTkLabel(top, text="📦  当前应用包名",
                     font=ctk.CTkFont(size=16, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(side="left", padx=16)

        dev_vals = [f"{d['serial']} ({d.get('build_name') or d.get('model', '')})"
                    for d in self._devices] if self._devices else ["无设备"]
        self._device_menu = ctk.CTkOptionMenu(top, values=dev_vals, height=32,
                                              width=200, corner_radius=RADIUS_MD,
                                              font=ctk.CTkFont(size=12, family=FONT_UI),
                                              fg_color=ACCENT_LIGHT, text_color=ACCENT,
                                              button_color="#B0BFF9", button_hover_color="#818CF8",
                                              dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY,
                                              dropdown_hover_color=ACCENT_LIGHT,
                                              dropdown_font=ctk.CTkFont(size=12, family=FONT_UI),
                                              command=lambda _: self._refresh())
        self._device_menu.pack(side="left", padx=8)
        if dev_vals:
            self._device_menu.set(dev_vals[0])

        self._refresh_btn = ctk.CTkButton(top, text="🔄 刷新", width=72, height=32,
                                          corner_radius=RADIUS_SM, fg_color=ACCENT,
                                          hover_color=ACCENT_END, text_color="white",
                                          font=ctk.CTkFont(size=12, family=FONT_UI),
                                          command=self._refresh)
        self._refresh_btn.pack(side="right", padx=12)

        # ── 监控开关（独立行，避免在顶栏被挤压） ──
        monitor_row = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG, height=40)
        monitor_row.pack(fill="x", padx=20, pady=(0, 4))
        monitor_row.pack_propagate(False)

        self._monitor_var = ctk.BooleanVar(value=False)
        self._monitor_cb = ctk.CTkCheckBox(monitor_row, text="自动监控（每 2 秒刷新）",
                                           variable=self._monitor_var,
                                           font=ctk.CTkFont(size=13, family=FONT_UI),
                                           text_color=TEXT_SECONDARY,
                                           fg_color=ACCENT, hover_color=ACCENT_HOVER,
                                           command=self._toggle_monitor)
        self._monitor_cb.pack(side="left", padx=16, pady=4)

        # ── 结果区域 ──
        result_card = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        result_card.pack(fill="both", expand=True, padx=20, pady=(8, 16))

        # 包名行
        pkg_row = ctk.CTkFrame(result_card, fg_color="transparent")
        pkg_row.pack(fill="x", padx=20, pady=(20, 4))
        ctk.CTkLabel(pkg_row, text="包名",
                     font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(anchor="w")

        pkg_val_row = ctk.CTkFrame(result_card, fg_color="transparent")
        pkg_val_row.pack(fill="x", padx=20, pady=(0, 12))
        self._pkg_label = ctk.CTkLabel(pkg_val_row, text="—",
                                       font=ctk.CTkFont(size=15, weight="bold", family=FONT_UI),
                                       text_color=TEXT_PRIMARY, anchor="w")
        self._pkg_label.pack(side="left", fill="x", expand=True)
        self._pkg_copy = ctk.CTkButton(pkg_val_row, text="复制", width=52, height=26,
                                       corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT,
                                       text_color=ACCENT, hover_color=ACCENT_HOVER,
                                       font=ctk.CTkFont(size=11, family=FONT_UI),
                                       command=lambda: self._copy(self._pkg_label.cget("text")))
        self._pkg_copy.pack(side="right")

        # 分隔线
        ctk.CTkFrame(result_card, height=1, fg_color="#E5E6EB").pack(fill="x", padx=20, pady=4)

        # Activity 行
        act_row = ctk.CTkFrame(result_card, fg_color="transparent")
        act_row.pack(fill="x", padx=20, pady=(12, 4))
        ctk.CTkLabel(act_row, text="Activity",
                     font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(anchor="w")

        act_val_row = ctk.CTkFrame(result_card, fg_color="transparent")
        act_val_row.pack(fill="x", padx=20, pady=(0, 12))
        self._act_label = ctk.CTkLabel(act_val_row, text="—",
                                       font=ctk.CTkFont(size=13, family=FONT_UI),
                                       text_color=TEXT_PRIMARY, anchor="w", wraplength=380)
        self._act_label.pack(side="left", fill="x", expand=True)
        self._act_copy = ctk.CTkButton(act_val_row, text="复制", width=52, height=26,
                                       corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT,
                                       text_color=ACCENT, hover_color=ACCENT_HOVER,
                                       font=ctk.CTkFont(size=11, family=FONT_UI),
                                       command=lambda: self._copy(self._act_label.cget("text")))
        self._act_copy.pack(side="right")

        # 分隔线
        ctk.CTkFrame(result_card, height=1, fg_color="#E5E6EB").pack(fill="x", padx=20, pady=4)

        # Window 行（完整原始信息）
        win_row = ctk.CTkFrame(result_card, fg_color="transparent")
        win_row.pack(fill="x", padx=20, pady=(12, 4))
        ctk.CTkLabel(win_row, text="窗口信息",
                     font=ctk.CTkFont(size=12, weight="bold", family=FONT_UI),
                     text_color=TEXT_SECONDARY).pack(anchor="w")

        win_val_row = ctk.CTkFrame(result_card, fg_color="transparent")
        win_val_row.pack(fill="x", padx=20, pady=(0, 16))
        self._win_label = ctk.CTkLabel(win_val_row, text="—",
                                      font=ctk.CTkFont(size=12, family=FONT_UI),
                                      text_color=TEXT_LIGHT, anchor="w", wraplength=380)
        self._win_label.pack(side="left", fill="x", expand=True)
        self._win_copy = ctk.CTkButton(win_val_row, text="复制", width=52, height=26,
                                       corner_radius=RADIUS_SM, fg_color=ACCENT_LIGHT,
                                       text_color=ACCENT, hover_color=ACCENT_HOVER,
                                       font=ctk.CTkFont(size=11, family=FONT_UI),
                                       command=lambda: self._copy(self._win_label.cget("text")))
        self._win_copy.pack(side="right")

        # ── 底部状态横幅 ──
        self._status_banner = ctk.CTkFrame(self._content, fg_color="#F0F0F0",
                                           corner_radius=RADIUS_SM, height=36)
        self._status_banner.pack(fill="x", padx=20, pady=(0, 12))
        self._status_banner.pack_propagate(False)
        self._status_label = ctk.CTkLabel(self._status_banner,
                                          text="点击「刷新」获取当前前台应用",
                                          font=ctk.CTkFont(size=12, family=FONT_UI),
                                          text_color=TEXT_SECONDARY)
        self._status_label.pack(expand=True)

        # 关闭时清理监控
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # 初始自动刷新一次
        if self._devices:
            self.after(200, self._refresh)

    def _get_serial(self):
        dev = self._device_menu.get()
        return dev.split(" (")[0] if dev != "无设备" else None

    def _refresh(self):
        """获取当前前台应用信息"""
        serial = self._get_serial()
        if not serial:
            return
        self._refresh_btn.configure(state="disabled", text="查询中")
        self._set_status("正在查询...", ACCENT)

        def task():
            result = self._query_foreground_app(serial)
            self.after(0, lambda: self._on_result(result))

        threading.Thread(target=task, daemon=True).start()

    def _query_foreground_app(self, serial):
        """
        多策略查询前台应用:
        1. dumpsys activity activities → ResumedActivity / mResumedActivity（最可靠）
        2. dumpsys activity activities → mFocusedApp / mFocusedActivity（备选）
        3. dumpsys window → mCurrentFocus / mFocusedApp（兜底）
        """
        # 策略 1 & 2: dumpsys activity activities
        ok, output = ADBManager.run_command(serial, "dumpsys activity activities")
        if ok and output:
            result = self._parse_activity_activities(output)
            if result["package"]:
                return result

        # 策略 3: dumpsys window → mCurrentFocus
        ok, output = ADBManager.run_command(serial, "dumpsys window")
        if ok and output:
            result = self._parse_window_focus(output)
            if result["package"]:
                return result

        return {"package": "", "activity": "", "raw": ""}

    def _parse_activity_activities(self, output):
        """从 dumpsys activity activities 中解析前台应用
        Android 17+ 使用 'ResumedActivity' (无 m 前缀) 和 'mFocusedApp'
        较旧版本使用 'mResumedActivity' 和 'mFocusedActivity'
        """
        pkg = ""
        activity = ""
        raw = ""

        for line in output.splitlines():
            line = line.strip()
            # 优先匹配 ResumedActivity / mResumedActivity（表示当前正在交互的 Activity）
            is_resumed = ("ResumedActivity" in line or "mResumedActivity" in line)
            is_focused = ("mFocusedApp" in line or "mFocusedActivity" in line)

            if is_resumed and not pkg:
                raw = line
                pkg, activity = self._extract_pkg_activity(line)
            elif is_focused and not pkg:
                raw = line
                pkg, activity = self._extract_pkg_activity(line)

        return {"package": pkg, "activity": activity, "raw": raw}

    @staticmethod
    def _extract_pkg_activity(line):
        """从 dumpsys 输出行中提取包名和 Activity 名称"""
        pkg = ""
        activity = ""
        # 格式 1: {... u0 com.pkg/com.pkg.Activity ...}
        m = re.search(r'u0\s+(\S+)', line)
        if m:
            parts = m.group(1).rstrip('}').split("/")
            pkg = parts[0] if parts else ""
            activity = parts[1] if len(parts) > 1 else ""
        else:
            # 格式 2: {com.pkg/com.pkg.Activity}
            m2 = re.search(r'\{(\S+)/(\S+)\}', line)
            if m2:
                pkg = m2.group(1)
                activity = m2.group(2)
        return pkg, activity

    def _parse_window_focus(self, output):
        """从 dumpsys window 中解析 mCurrentFocus / mFocusedApp"""
        pkg = ""
        activity = ""
        raw = ""

        for line in output.splitlines():
            line = line.strip()
            if "mCurrentFocus" in line or "mFocusedApp" in line:
                raw = line
                pkg, activity = self._extract_pkg_activity(line)
                if pkg:
                    break

        return {"package": pkg, "activity": activity, "raw": raw}

    def _set_status(self, text, bg_color, text_color="white"):
        """设置底部状态横幅"""
        self._status_banner.configure(fg_color=bg_color)
        self._status_label.configure(text=text, text_color=text_color)

    def _on_result(self, result):
        self._refresh_btn.configure(state="normal", text="🔄 刷新")

        pkg = result["package"]
        act = result["activity"]
        raw = result["raw"]

        if pkg:
            self._pkg_label.configure(text=pkg, text_color=TEXT_PRIMARY)
            self._act_label.configure(text=act or "—", text_color=TEXT_PRIMARY)
            self._win_label.configure(text=raw or "—", text_color=TEXT_SECONDARY)
            self._set_status(f"✅  已获取  |  {pkg}", GREEN)
        else:
            self._pkg_label.configure(text="未获取到", text_color=TEXT_LIGHT)
            self._act_label.configure(text="—", text_color=TEXT_LIGHT)
            self._win_label.configure(text="—", text_color=TEXT_LIGHT)
            self._set_status("⚠️  未获取到前台应用信息，请检查设备连接", RED)

    def _copy(self, text):
        if text and text != "—" and text != "未获取到":
            self.clipboard_clear()
            self.clipboard_append(text)
            self._set_status(f"✅  已复制: {text}", GREEN)

    def _toggle_monitor(self):
        """切换连续监控模式"""
        if self._monitor_var.get():
            self._monitoring = True
            self._set_status("📡  自动监控中（每 2 秒刷新）", BLUE)
            self._do_monitor()
        else:
            self._monitoring = False
            if self._monitor_timer is not None:
                self.after_cancel(self._monitor_timer)
                self._monitor_timer = None
            self._set_status("监控已停止", "#F0F0F0", TEXT_SECONDARY)

    def _do_monitor(self):
        """执行一次监控查询并安排下一次"""
        if not self._monitoring:
            return
        self._refresh()
        self._monitor_timer = self.after(2000, self._do_monitor)

    def _on_close(self):
        """关闭时停止监控"""
        self._monitoring = False
        if self._monitor_timer is not None:
            self.after_cancel(self._monitor_timer)
            self._monitor_timer = None
        self.destroy()
