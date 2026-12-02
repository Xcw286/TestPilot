# -*- coding: utf-8 -*-
"""打印工作台页面的布局几何，定位右面板被挤压的原因"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import app_window  # noqa: E402

app = app_window.TestPilotApp()


def dump(w, depth=0, maxd=3):
    if depth > maxd:
        return
    try:
        cls = w.winfo_class()
        info = "%dx%d @(%d,%d)" % (w.winfo_width(), w.winfo_height(), w.winfo_x(), w.winfo_y())
        req = "%dx%d" % (w.winfo_reqwidth(), w.winfo_reqheight())
    except Exception:
        return
    print("%s%-14s %-14s req=%s" % ("  " * depth, cls, info, req))
    try:
        kids = w.winfo_children()
    except Exception:
        return
    for k in kids:
        dump(k, depth + 1, maxd)


def go():
    page = app._pages.get("workspace")
    if page is None:
        print("no workspace page")
        app.destroy()
        return
    print("page %dx%d" % (page.winfo_width(), page.winfo_height()))
    dump(page, 0, 3)
    # body 两列的 grid 配置
    for child in page.winfo_children():
        if child.winfo_class() == "Frame":
            cols = []
            for i in range(2):
                try:
                    cols.append(child.grid_columnconfigure(i))
                except Exception:
                    pass
            if cols:
                print("body col cfg:", cols)
            break
    app.destroy()


app.after(1200, go)
app.mainloop()
