# -*- coding: utf-8 -*-
"""在真实默认窗口下测量布局（不改 geometry，等预热结束后 dump）"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 与 main.py 保持一致：system DPI aware，否则窗口尺寸与真实运行不同
try:
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

import app_window  # noqa: E402

app = app_window.TestPilotApp()


def find_scrollables(w, acc):
    if hasattr(w, "_parent_canvas"):
        acc.append(w)
    try:
        for k in w.winfo_children():
            find_scrollables(k, acc)
    except Exception:
        pass
    return acc


def dump():
    app.update_idletasks()
    page = app._pages.get("workspace")
    print("window %dx%d  page %dx%d req=%dx%d" % (
        app.winfo_width(), app.winfo_height(),
        page.winfo_width(), page.winfo_height(),
        page.winfo_reqwidth(), page.winfo_reqheight()))
    container = app._container
    print("container %dx%d" % (container.winfo_width(), container.winfo_height()))

    body = None
    for c in page.winfo_children():
        gi = c.grid_info()
        if gi and gi.get("row") == 1:
            body = c
            break
    print("body %dx%d req=%dx%d" % (body.winfo_width(), body.winfo_height(),
                                    body.winfo_reqwidth(), body.winfo_reqheight()))
    for i in (0, 1):
        print("  col%d bbox=%s" % (i, body.grid_bbox(i, 0)))

    for s in find_scrollables(page, []):
        cv = s._parent_canvas
        print("scrollable parent=%dx%d canvas=%dx%d inner=%dx%d" % (
            s._parent_frame.winfo_width(), s._parent_frame.winfo_height(),
            cv.winfo_width(), cv.winfo_height(), s.winfo_width()))
        for k in s.winfo_children()[:3]:
            print("   card %dx%d col=%s" % (k.winfo_width(), k.winfo_height(),
                                            k.grid_info().get("column")))
    app.destroy()


def wait_done():
    if app._prebuilding:
        app.after(200, wait_done)
        return
    app.after(600, dump)


app.after(300, wait_done)
app.after(40000, dump)
app.mainloop()
