# -*- coding: utf-8 -*-
"""video_jitter_analyzer 桥接层（程序侧适配）

页面里的视频掉帧分析统一从这里走，脚本文件本身保持原样、可独立运行。

职责：
  1. 定位并加载 script/video_jitter_analyzer/video_jitter_analyzer.py
     （源码运行与 PyInstaller 打包两种路径都支持）
  2. 给脚本喂入“规范化”的解析结果：
       - 按显示顺序排序：MP4 里样本按解码顺序存储，含 B 帧时存储顺序的 PTS
         不是递增的，脚本按存储顺序算相邻间隔会得到负值，把正常视频判成极高掉帧率
       - 时间轴归零：流起始偏移（首帧 PTS 往往不是 0）会被脚本当成第一帧的
         到达间隔，从而误报 1 次掉帧
     这两步只是在脚本返回数据后做整理，不修改脚本源码，也不改它的判定/评级逻辑；
     若脚本以后自行处理了这两点，这里会自动变成空操作（幂等）。
  3. 暴露 analyze() 统一入口，直接返回脚本的 FrameDropReport
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import threading

_LOCK = threading.Lock()
_MODULE = None
_ERROR = None

_SCRIPT_REL = os.path.join("script", "video_jitter_analyzer", "video_jitter_analyzer.py")


def script_path():
    """分析脚本的绝对路径（源码 / 打包后一致）"""
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, _SCRIPT_REL)


def _normalize_frames(data):
    """把脚本的解析结果整理成“显示顺序 + 从 0 开始”的时间轴"""
    if not data:
        return data
    pts = list(data.get("pts_sec") or [])
    sizes = list(data.get("sizes") or [])
    if len(pts) < 2:
        return data

    if any(pts[i] > pts[i + 1] for i in range(len(pts) - 1)):
        order = sorted(range(len(pts)), key=lambda i: pts[i])
        pts = [pts[i] for i in order]
        if len(sizes) == len(order):
            sizes = [sizes[i] for i in order]

    base = pts[0]
    if base:
        pts = [p - base for p in pts]

    normalized = dict(data)
    normalized["pts_sec"] = pts
    normalized["sizes"] = sizes
    return normalized


def _wrap_parser(parser):
    def wrapped(*args, **kwargs):
        return _normalize_frames(parser(*args, **kwargs))
    wrapped.__name__ = getattr(parser, "__name__", "parser")
    return wrapped


def _patch_input_normalization(module):
    """给脚本的两个解析函数套上输入整理（只做一次）"""
    if getattr(module, "_testpilot_normalized", False):
        return module
    for name in ("_parse_mp4_frames", "_parse_frames_via_ffprobe"):
        parser = getattr(module, name, None)
        if callable(parser):
            setattr(module, name, _wrap_parser(parser))
    module._testpilot_normalized = True
    return module


def load_analyzer():
    """加载脚本模块（缓存）。返回模块对象，失败返回 None，原因见 load_error()"""
    global _MODULE, _ERROR
    with _LOCK:
        if _MODULE is not None or _ERROR is not None:
            return _MODULE
        path = script_path()
        if not os.path.isfile(path):
            _ERROR = "not found: %s" % path
            return None
        try:
            spec = importlib.util.spec_from_file_location("video_jitter_analyzer", path)
            if spec is None or spec.loader is None:
                _ERROR = "cannot create module spec: %s" % path
                return None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except Exception as e:
            _ERROR = "load failed: %s" % e
            return None
        _MODULE = _patch_input_normalization(module)
        return _MODULE


def load_error():
    """最近一次加载失败的原因"""
    return _ERROR


def is_available():
    return load_analyzer() is not None


def analyze(video_path, fps=None, out_base="frame_drops", show=False):
    """调用脚本分析视频，返回脚本的 FrameDropReport

    脚本的纯 Python 解析器只认 MP4/MOV；遇到 mkv/3gp/avi 等容器且本机没有
    ffprobe 时，先用 ffmpeg 无损转封装成临时 MP4 再交给脚本（原文件不动）。
    """
    module = load_analyzer()
    if module is None:
        raise RuntimeError(_ERROR or "video_jitter_analyzer unavailable")

    options = dict(fps=fps, filename=out_base, show=show)
    try:
        return module.get_frame_drop_report(path_video=video_path, **options)
    except Exception as first_error:
        remuxed = _remux_to_mp4(video_path)
        if not remuxed:
            raise
        try:
            return module.get_frame_drop_report(path_video=remuxed, **options)
        except Exception:
            raise first_error
        finally:
            _remove_quietly(remuxed)


def _find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass
    return None


def _remove_quietly(path):
    try:
        os.remove(path)
    except Exception:
        pass


def _remux_to_mp4(video_path):
    """无损转封装成临时 MP4（保留原始时间戳）。失败返回 None"""
    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        return None
    handle, tmp_path = tempfile.mkstemp(prefix="testpilot_jitter_", suffix=".mp4")
    os.close(handle)
    try:
        proc = subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-i", video_path,
             "-map", "0:v:0", "-c", "copy", "-movflags", "+faststart", tmp_path],
            capture_output=True, timeout=180)
    except Exception:
        _remove_quietly(tmp_path)
        return None
    if proc.returncode != 0 or os.path.getsize(tmp_path) < 1024:
        _remove_quietly(tmp_path)
        return None
    return tmp_path
