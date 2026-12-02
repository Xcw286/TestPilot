import tkinter as tk
import threading
import os
import sys
import time
from lang import t

_ACCENT = "#4F6BFF"
_TEXT_PRIMARY = "#1D2129"
_TEXT_SECONDARY = "#4E5969"


class NativeSplash(tk.Tk):

    def __init__(self):
        super().__init__()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg="white")

        self._warm_done = False
        self._detect_done = False
        self._start = time.time()
        self._anim_angle = 0

        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        w, h = 420, 340
        self.geometry(f"{w}x{h}+{(sw-w)//2}+{(sh-h)//2}")

        # ── Logo（Tk 8.6 原生支持 PNG）──
        _base_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        _mei = getattr(sys, '_MEIPASS', '')
        logo_path = None
        for d in (_base_dir, _mei):
            p = os.path.join(d, "app_icon_preview.png")
            if os.path.isfile(p):
                logo_path = p
                break
        if logo_path:
            try:
                img = tk.PhotoImage(file=logo_path)
                ratio = max(1, img.width() // 96)
                img = img.subsample(ratio)
                self._logo_ref = img
                tk.Label(self, image=img, bg="white").pack(pady=(50, 10))
            except Exception:
                tk.Label(self, text="📷", bg="white",
                         font=("Times New Roman", 40)).pack(pady=(50, 10))
        else:
            tk.Label(self, text="📷", bg="white",
                     font=("Times New Roman", 40)).pack(pady=(50, 10))

        # ── 标题 ──
        tk.Label(self, text=t("splash.title"), bg="white", fg=_TEXT_PRIMARY,
                 font=("Times New Roman", 26, "bold")).pack(pady=(8, 4))
        tk.Label(self, text=t("splash.subtitle"), bg="white", fg=_TEXT_SECONDARY,
                 font=("Times New Roman", 12)).pack()

        # ── 加载动画 ──
        self._canvas = tk.Canvas(self, width=40, height=40, bg="white",
                                 highlightthickness=0)
        self._canvas.pack(pady=(16, 4))
        self._status = tk.Label(self, text=t("splash.detecting"), bg="white",
                                fg=_TEXT_SECONDARY, font=("Times New Roman", 11))
        self._status.pack()

        self._animate()

    def _animate(self):
        if not self.winfo_exists():
            return
        self._canvas.delete("all")
        cx, cy, r = 20, 20, 15
        self._canvas.create_arc(cx-r, cy-r, cx+r, cy+r, start=self._anim_angle,
                                extent=90, style="arc", width=3, outline=_ACCENT)
        self._canvas.create_arc(cx-r, cy-r, cx+r, cy+r, start=self._anim_angle+180,
                                extent=90, style="arc", width=3, outline="#B0B0B0")
        self._anim_angle = (self._anim_angle + 10) % 360
        self._anim_id = self.after(60, self._animate)

    # ── 完成信号 ──

    def mark_warm_done(self):
        self._warm_done = True
        self._check_done()

    def mark_detect_done(self, online):
        self._detect_done = True
        if online:
            self._status.configure(text=f"{online} {t('splash.connected')}", fg="#4CAF50")
        else:
            self._status.configure(text=t("splash.no_device"), fg="#EF5350")
        self._check_done()

    def _check_done(self):
        # 只需导入完成即可进入主界面（设备检测在后台进行，不阻塞启动）
        if self._warm_done and (time.time() - self._start) >= 0.5:
            try:
                self.after_cancel(getattr(self, '_anim_id', None))
            except Exception:
                pass
            self.quit()


def launch():
    import multiprocessing
    multiprocessing.freeze_support()

    # DPI 感知必须在创建任何窗口前设置
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    splash = NativeSplash()
    state = {"error": None}

    def warm():
        try:
            import app_window  # noqa: F401  (触发 customtkinter 与各页面导入)
        except Exception as e:
            state["error"] = e
        finally:
            splash._warm_done = True

    def detect():
        """快速设备检测（仅计数，跳过 getprop 等耗时操作，不阻塞主窗口）"""
        online = 0
        try:
            from adb_manager import ADBManager
            import subprocess
            adb = ADBManager.get_adb_path()
            result = subprocess.run(
                [adb, "devices"],
                capture_output=True, text=True, timeout=3,
                encoding="utf-8", errors="replace"
            )
            online = sum(
                1 for line in result.stdout.strip().splitlines()[1:]
                if line.strip() and len(line.strip().split()) >= 2
                and line.strip().split()[1] == 'device'
            )
        except Exception:
            online = 0
        splash._detect_done = True
        splash._online = online

    def poll_flags():
        """主线程定期检查后台线程完成状态"""
        if splash._warm_done:
            # 导入完成 → 关闭闪屏
            if splash._detect_done and hasattr(splash, '_online'):
                splash.mark_detect_done(splash._online)
            splash.mark_warm_done()
        elif splash._detect_done and hasattr(splash, '_online'):
            # 设备检测先完成 → 仅更新闪屏文字（不关闭）
            splash.mark_detect_done(splash._online)
            splash.after(50, poll_flags)
        else:
            splash.after(100, poll_flags)

    threading.Thread(target=warm, daemon=True).start()
    threading.Thread(target=detect, daemon=True).start()
    splash.after(100, poll_flags)

    # 确保 0.5 秒后再次检查（防止 flags 在 0.5 秒前设置导致遗漏）
    def _recheck():
        try:
            if splash.winfo_exists() and splash._warm_done:
                splash._check_done()
        except Exception:
            pass
    _recheck_id = splash.after(700, _recheck)

    # 安全超时：最多等待 5 秒后强制进入主界面
    def _force_start():
        try:
            if splash.winfo_exists() and not splash._warm_done:
                splash._warm_done = True
                splash._detect_done = True
                if not hasattr(splash, '_online'):
                    splash._online = 0
        except Exception:
            pass
    _force_id = splash.after(5000, _force_start)

    splash.mainloop()
    # 闪屏提前关闭时，取消仍在挂起的定时器，避免销毁后回调触发 "invalid command name"
    for _aid in (_recheck_id, _force_id):
        try:
            splash.after_cancel(_aid)
        except Exception:
            pass
    try:
        splash.destroy()
    except Exception:
        pass

    if state["error"] is not None:
        import tkinter.messagebox as mb
        mb.showerror("TestPilot", f"Failed to start: {state['error']}")
        sys.exit(1)

    from app_window import TestPilotApp
    app = TestPilotApp()
    app.mainloop()


def __getattr__(name):
    # 兼容旧入口 `from main import TestPilotApp`
    if name in ("TestPilotApp", "SplashScreen"):
        import app_window
        return getattr(app_window, name, None)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


if __name__ == "__main__":
    launch()
