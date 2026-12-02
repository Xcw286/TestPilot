"""跨线程 UI 回调的安全投递。

Tk 只允许在主线程操作控件。工作线程里直接调用 ``widget.after(0, fn)`` 在
"主线程尚未进入 mainloop" 时会抛 ``RuntimeError: main thread is not in main loop``
（窗口构造阶段很容易命中：构造慢，定时器已过期，Tk 的 update() 会提前执行它）。

这里在失败时短暂重试，等主线程真正进入 mainloop 后再投递；成功后立即返回，
不会给正常路径增加开销。
"""
import time


def post(widget, fn, attempts: int = 60, interval: float = 0.05) -> bool:
    """把 fn 投递到 widget 所属的 Tk 主线程执行。

    返回 True 表示成功排队；False 表示窗口已销毁或长时间无法投递。
    """
    for _ in range(attempts):
        try:
            if not widget.winfo_exists():
                return False
        except Exception:
            return False
        try:
            widget.after(0, fn)
            return True
        except RuntimeError:
            # 主线程还没进 mainloop，稍后重试
            time.sleep(interval)
        except Exception:
            return False
    return False
