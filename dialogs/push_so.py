"""Push SO 包弹窗 - 推送 SO 文件到设备并设置属性"""
import os
import time
import threading
import subprocess as sp
import customtkinter as ctk
from tkinter import filedialog, messagebox

from config import (
    CARD_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER, GREEN, YELLOW, RED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, BG_COLOR,
    RADIUS_LG, RADIUS_MD, RADIUS_SM, FONT_UI, FONT_MONO,
)
from lang import t
from dialogs.base_dialog import BaseDialog
from adb_manager import ADBManager


class PushSODialog(BaseDialog):
    """推送 SO 文件到设备并设置属性"""

    def __init__(self, master):
        super().__init__(master, title=t("push_so.title"), geometry="680x520")
        self._running = False

        # ── 主体 ──
        body = ctk.CTkFrame(self._content, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=12, pady=6)

        # ── 参数卡片 ──
        param_box = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        param_box.pack(fill="x", padx=0, pady=(0, 8))

        ctk.CTkLabel(param_box, text=t("push_so.params"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(12, 6), anchor="w")

        # 目标设备选择
        device_frame = ctk.CTkFrame(param_box, fg_color="transparent")
        device_frame.pack(fill="x", padx=14, pady=(4, 8))

        ctk.CTkLabel(device_frame, text=t("push_so.device"),
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_PRIMARY, width=100, anchor="w").pack(side="left")

        devices = ADBManager.list_devices()
        device_options = [t("push_so.all_devices")] + [f"{d['serial']} ({d.get('model', '')})" for d in devices] if devices else [t("push_so.no_device")]
        self._devices = devices
        self._device_menu = ctk.CTkOptionMenu(
            device_frame, values=device_options, width=280, height=32,
            font=ctk.CTkFont(size=12, family=FONT_UI),
            fg_color="white", button_color="#B0BFF9", button_hover_color="#818CF8",
            dropdown_fg_color="white", dropdown_text_color=TEXT_PRIMARY,
            dropdown_hover_color=ACCENT_LIGHT,
            dropdown_font=ctk.CTkFont(size=12, family=FONT_UI),
            text_color=ACCENT)
        self._device_menu.pack(side="left", fill="x", expand=True)

        # SO 文件选择
        file_frame = ctk.CTkFrame(param_box, fg_color="transparent")
        file_frame.pack(fill="x", padx=14, pady=(4, 8))

        ctk.CTkLabel(file_frame, text=t("push_so.so_file"),
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_PRIMARY, width=100, anchor="w").pack(side="left")

        self._so_entry = ctk.CTkEntry(
            file_frame, height=32, placeholder_text=t("push_so.select_so"),
            font=ctk.CTkFont(size=12, family=FONT_MONO),
            fg_color="white", text_color=TEXT_PRIMARY)
        self._so_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(file_frame, text=t("push_so.browse"), width=70, height=32,
                      fg_color=ACCENT_LIGHT, text_color=ACCENT, hover_color=ACCENT_HOVER,
                      font=ctk.CTkFont(size=12, family=FONT_UI),
                      command=self._browse_so).pack(side="right")

        # 推送路径
        path_frame = ctk.CTkFrame(param_box, fg_color="transparent")
        path_frame.pack(fill="x", padx=14, pady=(0, 8))

        ctk.CTkLabel(path_frame, text=t("push_so.dest_path"),
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_PRIMARY, width=100, anchor="w").pack(side="left")

        self._path_entry = ctk.CTkEntry(
            path_frame, height=32, placeholder_text="/system/lib64/",
            font=ctk.CTkFont(size=12, family=FONT_MONO),
            fg_color="white", text_color=TEXT_PRIMARY)
        self._path_entry.insert(0, "/system/lib64/")
        self._path_entry.pack(side="left", fill="x", expand=True)

        # ── 属性设置卡片 ──
        prop_box = ctk.CTkFrame(body, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        prop_box.pack(fill="x", padx=0, pady=(0, 8))

        ctk.CTkLabel(prop_box, text=t("push_so.properties"),
                     font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY).pack(padx=14, pady=(12, 6), anchor="w")

        # acquire
        acquire_frame = ctk.CTkFrame(prop_box, fg_color="transparent")
        acquire_frame.pack(fill="x", padx=14, pady=(0, 6))

        self._acquire_name = ctk.CTkEntry(
            acquire_frame, height=28, width=300,
            font=ctk.CTkFont(size=11, family=FONT_MONO),
            fg_color="white", text_color=TEXT_PRIMARY)
        self._acquire_name.insert(0, "debug.hwui.camera.bq.acquire")
        self._acquire_name.pack(side="left")

        self._acquire_entry = ctk.CTkEntry(
            acquire_frame, width=80, height=28,
            font=ctk.CTkFont(size=12, family=FONT_MONO),
            fg_color="white", text_color=TEXT_PRIMARY)
        self._acquire_entry.insert(0, "2")
        self._acquire_entry.pack(side="left", padx=(8, 0))

        # dequeue
        dequeue_frame = ctk.CTkFrame(prop_box, fg_color="transparent")
        dequeue_frame.pack(fill="x", padx=14, pady=(0, 10))

        self._dequeue_name = ctk.CTkEntry(
            dequeue_frame, height=28, width=300,
            font=ctk.CTkFont(size=11, family=FONT_MONO),
            fg_color="white", text_color=TEXT_PRIMARY)
        self._dequeue_name.insert(0, "debug.hwui.camera.bq.dequeue")
        self._dequeue_name.pack(side="left")

        self._dequeue_entry = ctk.CTkEntry(
            dequeue_frame, width=80, height=28,
            font=ctk.CTkFont(size=12, family=FONT_MONO),
            fg_color="white", text_color=TEXT_PRIMARY)
        self._dequeue_entry.insert(0, "1")
        self._dequeue_entry.pack(side="left", padx=(8, 0))

        # ── 按钮栏 ──
        btn_frame = ctk.CTkFrame(body, fg_color="transparent")
        btn_frame.pack(fill="x", padx=0, pady=(0, 8))

        self._btn_push = ctk.CTkButton(
            btn_frame, text=t("push_so.push"), width=140, height=36,
            fg_color=GREEN, text_color="white", hover_color="#16A34A",
            font=ctk.CTkFont(size=13, weight="bold", family=FONT_UI),
            command=self._start_push)
        self._btn_push.pack(side="left", padx=(0, 12))

        self._status_label = ctk.CTkLabel(btn_frame, text=t("push_so.waiting"),
                                          font=ctk.CTkFont(size=11, family=FONT_UI),
                                          text_color=TEXT_SECONDARY)
        self._status_label.pack(side="left")

        # ── 日志输出 ──
        log_box = ctk.CTkFrame(body, fg_color="#1E1E1E", corner_radius=RADIUS_MD)
        log_box.pack(fill="both", expand=True, padx=0)

        self._log_text = ctk.CTkTextbox(
            log_box, wrap="word", font=ctk.CTkFont(size=11, family=FONT_MONO),
            fg_color="#1E1E1E", text_color="#E0E0E0",
            corner_radius=RADIUS_MD)
        self._log_text.pack(fill="both", expand=True, padx=4, pady=4)

    def _browse_so(self):
        path = filedialog.askopenfilename(
            parent=self,
            title=t("push_so.select_so"),
            filetypes=[("SO Files", "*.so"), ("All Files", "*.*")])
        if path:
            self._so_entry.delete(0, "end")
            self._so_entry.insert(0, path)

    def _log(self, msg):
        def _do():
            self._log_text.configure(state="normal")
            self._log_text.insert("end", msg + "\n")
            self._log_text.see("end")
            self._log_text.configure(state="disabled")
        self.after(0, _do)

    def _set_status(self, text, color=TEXT_SECONDARY):
        self.after(0, lambda: self._status_label.configure(text=text, text_color=color))

    def _start_push(self):
        so_file = self._so_entry.get().strip()
        if not so_file:
            messagebox.showwarning(t("dlg.warning"), t("push_so.warn_so"), parent=self)
            return
        if not os.path.isfile(so_file):
            messagebox.showwarning(t("dlg.warning"), t("push_so.so_not_found"), parent=self)
            return

        dest_path = self._path_entry.get().strip()
        prop1_name = self._acquire_name.get().strip()
        prop1_val = self._acquire_entry.get().strip()
        prop2_name = self._dequeue_name.get().strip()
        prop2_val = self._dequeue_entry.get().strip()

        if not prop1_name or not prop1_val or not prop2_name or not prop2_val:
            messagebox.showwarning(t("dlg.warning"), t("push_so.warn_props"), parent=self)
            return

        # 获取选中的设备
        selected = self._device_menu.get()
        if selected == t("push_so.no_device") or not self._devices:
            messagebox.showwarning(t("dlg.warning"), t("push_so.warn_device"), parent=self)
            return

        if selected == t("push_so.all_devices"):
            target_serials = [d['serial'] for d in self._devices]
        else:
            # 提取序列号 (格式: "serial (model)")
            serial = selected.split(" (")[0]
            target_serials = [serial]

        self._running = True
        self._btn_push.configure(state="disabled")
        self._set_status(t("push_so.running"), GREEN)

        threading.Thread(target=self._push_worker,
                         args=(target_serials, so_file, dest_path, prop1_name, prop1_val, prop2_name, prop2_val),
                         daemon=True).start()

    def _run_adb(self, cmd, serial=None):
        """执行单条 ADB 命令"""
        try:
            if serial:
                full_cmd = f"adb -s {serial} {cmd}"
            else:
                full_cmd = f"adb {cmd}"
            self._log(f"> {full_cmd}")
            result = sp.run(full_cmd, shell=True, capture_output=True, text=True, timeout=60)
            output = (result.stdout or "").strip()
            err = (result.stderr or "").strip()
            if output:
                self._log(output)
            if err and err != output:
                self._log(err)
            return result.returncode == 0, output
        except Exception as e:
            self._log(f"[ERROR] {e}")
            return False, str(e)

    def _push_worker(self, target_serials, so_file, dest_path, prop1_name, prop1_val, prop2_name, prop2_val):
        try:
            so_name = os.path.basename(so_file)
            total = len(target_serials)

            for idx, serial in enumerate(target_serials, 1):
                if total > 1:
                    self._log(f"\n{'='*50}")
                    self._log(f"设备 [{idx}/{total}]: {serial}")
                    self._log(f"{'='*50}")

                # Step 1: adb root
                self._log(f"[1/11] {t('push_so.step_root')}")
                self._run_adb("root", serial)
                time.sleep(2)

                # Step 2: adb remount
                self._log(f"[2/11] {t('push_so.step_remount')}")
                self._run_adb("remount", serial)
                time.sleep(1)

                # Step 3: adb reboot
                self._log(f"[3/11] {t('push_so.step_reboot')}")
                self._run_adb("reboot", serial)

                # Step 4: wait-for-device
                self._log(f"[4/11] {t('push_so.step_wait')}")
                self._run_adb("wait-for-device", serial)
                time.sleep(3)

                # Step 5: adb root (again)
                self._log(f"[5/11] {t('push_so.step_root2')}")
                self._run_adb("root", serial)
                time.sleep(2)

                # Step 6: adb remount (again)
                self._log(f"[6/11] {t('push_so.step_remount2')}")
                self._run_adb("remount", serial)
                time.sleep(1)

                # Step 7: adb push
                self._log(f"[7/11] {t('push_so.step_push').format(f=so_name, p=dest_path)}")
                ok, _ = self._run_adb(f'push "{so_file}" {dest_path}', serial)
                if not ok:
                    self._log(t("push_so.push_fail"))
                    if total == 1:
                        self._set_status(t("push_so.failed"), RED)
                        return
                    continue

                # Step 8: setprop 1
                self._log(f"[8/11] setprop {prop1_name} = {prop1_val}...")
                self._run_adb(f"shell setprop {prop1_name} {prop1_val}", serial)

                # Step 9: setprop 2
                self._log(f"[9/11] setprop {prop2_name} = {prop2_val}...")
                self._run_adb(f"shell setprop {prop2_name} {prop2_val}", serial)

                # Step 10: shell stop
                self._log(f"[10/11] {t('push_so.step_stop')}")
                self._run_adb("shell stop", serial)

                # Step 11: shell start
                self._log(f"[11/11] {t('push_so.step_start')}")
                self._run_adb("shell start", serial)
                time.sleep(2)  # 等待设备重启完成

            self._log("")
            self._log(t("push_so.done"))
            self._set_status(t("push_so.success"), GREEN)

        except Exception as e:
            self._log(f"[ERROR] {e}")
            self._set_status(t("push_so.failed"), RED)
        finally:
            self._running = False
            self.after(0, lambda: self._btn_push.configure(state="normal"))
