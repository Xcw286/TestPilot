#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Standalone Video Jitter & Frame Drop Analyzer

Extracted from and compatible with MME automation video jitter analysis (video_analyzer).
Analyzes frame presentation timestamps (PTS) to detect frame drops, jitter, and stutters/lags.

Has NO dependencies on any internal MME test packages.
Works directly with standard Python libraries and matplotlib/numpy.
Supports pure-Python direct MP4 box parsing (zero external binary dependency),
with automatic fallback to ffprobe if available.
"""

import argparse
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
from collections import namedtuple

try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False

# Tolerance settings matching MME video_analyzer (JAGUAR-156802)
_DROP_TOL_LOWER = 15  # ms lower tolerance below nominal frame time
_DROP_TOL_UPPER = 15  # ms upper tolerance above nominal frame time

_DROP_WARN_PERCENTAGE = 0.01   # > 1% frame drop rate triggers WARN
_DROP_ERROR_PERCENTAGE = 0.03  # > 3% frame drop rate triggers FAIL

_RESULT_PASS = 'pass'
_RESULT_WARN = 'warn'
_RESULT_FAIL = 'fail'

FrameInfo = namedtuple('FrameInfo', ['index', 'size', 'duration', 'drop', 'frames_lost', 'pts_time'])
DropEvent = namedtuple('DropEvent', ['frame_index', 'pts_time', 'duration_ms', 'frames_lost'])

FrameDropReport = namedtuple(
    'FrameDropReport',
    ['frames', 'drops', 'rate', 'result', 'graph', 'total_lost_frames', 'drop_events', 'duration', 'fps']
)


def _parse_mp4_frames(filepath):
    """
    Pure Python parser for MP4/MOV container.
    Reads trak, mdhd, and stts/ctts/stsz boxes to extract frame presentation timestamps.
    Returns dict with timescale, duration, total_frames, pts_sec list, and sizes list.
    """
    with open(filepath, 'rb') as f:
        f.seek(0, 2)
        file_size = f.tell()

        def find_child_atom(start, length, target_path):
            curr_target = target_path[0]
            pos = start
            end = start + length
            while pos < end:
                f.seek(pos)
                hdr = f.read(8)
                if len(hdr) < 8:
                    break
                sz, name = struct.unpack('>I4s', hdr)
                name = name.decode('latin1', errors='replace')
                hdr_len = 8
                if sz == 1:
                    sz = struct.unpack('>Q', f.read(8))[0]
                    hdr_len = 16
                elif sz == 0:
                    sz = end - pos
                if name == curr_target:
                    if len(target_path) == 1:
                        return pos, sz, hdr_len
                    else:
                        return find_child_atom(pos + hdr_len, sz - hdr_len, target_path[1:])
                pos += sz
            return None

        # Find moov atom
        pos = 0
        moov = None
        while pos < file_size:
            f.seek(pos)
            hdr = f.read(8)
            if len(hdr) < 8:
                break
            sz, name = struct.unpack('>I4s', hdr)
            name = name.decode('latin1', errors='replace')
            hdr_len = 8
            if sz == 1:
                sz = struct.unpack('>Q', f.read(8))[0]
                hdr_len = 16
            if name == 'moov':
                moov = (pos + hdr_len, sz - hdr_len)
                break
            pos += sz

        if not moov:
            return None

        # Scan for video trak (contains vmhd inside minf)
        pos = moov[0]
        end = moov[0] + moov[1]
        video_track = None
        while pos < end:
            f.seek(pos)
            hdr = f.read(8)
            if len(hdr) < 8:
                break
            sz, name = struct.unpack('>I4s', hdr)
            name = name.decode('latin1', errors='replace')
            hdr_len = 8
            if sz == 1:
                sz = struct.unpack('>Q', f.read(8))[0]
                hdr_len = 16
            if name == 'trak':
                vmhd = find_child_atom(pos + hdr_len, sz - hdr_len, ['mdia', 'minf', 'vmhd'])
                if vmhd:
                    video_track = (pos + hdr_len, sz - hdr_len)
                    break
            pos += sz

        if not video_track:
            return None

        # mdhd: timescale and duration
        mdhd = find_child_atom(video_track[0], video_track[1], ['mdia', 'mdhd'])
        if not mdhd:
            return None
        f.seek(mdhd[0] + mdhd[2])
        ver = struct.unpack('>B', f.read(1))[0]
        f.read(3)  # flags
        if ver == 1:
            creation_time, mod_time, timescale, duration = struct.unpack('>QQIQ', f.read(28))
        else:
            creation_time, mod_time, timescale, duration = struct.unpack('>IIII', f.read(16))

        # stts: Time-to-Sample table (decoding time deltas)
        stts = find_child_atom(video_track[0], video_track[1], ['mdia', 'minf', 'stbl', 'stts'])
        if not stts:
            return None
        f.seek(stts[0] + stts[2] + 4)
        entry_count = struct.unpack('>I', f.read(4))[0]
        stts_entries = [struct.unpack('>II', f.read(8)) for _ in range(entry_count)]

        # ctts: Composition Time to Sample (for B-frames / presentation offset)
        ctts = find_child_atom(video_track[0], video_track[1], ['mdia', 'minf', 'stbl', 'ctts'])
        ctts_entries = []
        if ctts:
            f.seek(ctts[0] + ctts[2] + 4)
            c_count = struct.unpack('>I', f.read(4))[0]
            ctts_entries = [struct.unpack('>II', f.read(8)) for _ in range(c_count)]

        # stsz: Sample sizes
        stsz = find_child_atom(video_track[0], video_track[1], ['mdia', 'minf', 'stbl', 'stsz'])
        sample_sizes = []
        if stsz:
            f.seek(stsz[0] + stsz[2] + 4)
            sample_size, sample_count = struct.unpack('>II', f.read(8))
            if sample_size == 0:
                sample_sizes = [struct.unpack('>I', f.read(4))[0] for _ in range(sample_count)]
            else:
                sample_sizes = [sample_size] * sample_count

        # Build DTS
        dts_list = []
        current_dts = 0
        for count, delta in stts_entries:
            for _ in range(count):
                dts_list.append((current_dts, delta))
                current_dts += delta

        # Apply CTTS if present
        if ctts_entries:
            offsets = []
            for count, offset in ctts_entries:
                offsets.extend([offset] * count)
            pts_list = [dts + off for (dts, _), off in zip(dts_list, offsets)]
        else:
            pts_list = [dts for (dts, _) in dts_list]

        pts_sec = [p / float(timescale) for p in pts_list]
        dur_sec = duration / float(timescale) if timescale > 0 else (pts_sec[-1] if pts_sec else 0.0)

        return {
            'timescale': timescale,
            'duration': dur_sec,
            'total_frames': len(pts_sec),
            'pts_sec': pts_sec,
            'sizes': sample_sizes if len(sample_sizes) == len(pts_sec) else [0] * len(pts_sec),
        }


def _find_ffprobe_cmd():
    """Find available ffprobe command from PATH or static_ffmpeg."""
    cmd = shutil.which('ffprobe')
    if cmd:
        return cmd

    try:
        import static_ffmpeg
        static_ffmpeg.add_paths()
        cmd = shutil.which('ffprobe')
        if cmd:
            return cmd
    except ImportError:
        pass

    user_static = os.path.expanduser('~/.local/lib/python3.10/site-packages/static_ffmpeg/bin/linux/ffprobe')
    if os.path.isfile(user_static) and os.access(user_static, os.X_OK):
        return user_static

    return None


def _parse_frames_via_ffprobe(filepath, ffprobe_cmd):
    """Parse frame timestamps via ffprobe CLI."""
    cmd = f'"{ffprobe_cmd}" -show_frames -select_streams v -of xml "{filepath}"'
    output = subprocess.check_output(cmd, shell=True).decode('utf-8', errors='replace')
    pattern = r'(?:pkt_)?pts_time="(\d+(?:\.\d+)?)"[^>]*?(?:pkt_)?size="(\d+)"'
    matches = re.findall(pattern, output)
    if not matches:
        return None

    pts_sec = [float(m[0]) for m in matches]
    sizes = [int(m[1]) for m in matches]
    duration = pts_sec[-1] if pts_sec else 0.0

    return {
        'timescale': None,
        'duration': duration,
        'total_frames': len(pts_sec),
        'pts_sec': pts_sec,
        'sizes': sizes,
    }


def _normalize_frame_order(data):
    """把解析结果整理成“显示顺序 + 从 0 开始”的时间轴。

    MP4 的 sample 按**解码顺序**存储，含 B 帧时存储顺序的 PTS 不是递增的；
    若直接按存储顺序计算相邻帧间隔会得到负值，把正常视频判成极高掉帧率。
    另外首帧 PTS 往往不是 0（流起始偏移），会被当成第一帧的到达间隔而误报 1 次掉帧。

    sizes 与 pts 一一对应，排序时必须同步重排；已处理过的数据再次调用是空操作。
    """
    if not data:
        return data
    pts = list(data.get('pts_sec') or [])
    sizes = list(data.get('sizes') or [])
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
    normalized['pts_sec'] = pts
    normalized['sizes'] = sizes
    return normalized


class VideoAnalyzer(object):
    """
    Video analyzer class compatible with MME's VideoAnalyzer.
    Measures frame arrival jitter, dropped frames, and detects visible stutters.
    """

    def __init__(self, path_video, nominal_fps=None, drop_tol_lower=_DROP_TOL_LOWER, drop_tol_upper=_DROP_TOL_UPPER):
        self._path_video = path_video
        self._nominal_fps = nominal_fps
        self._duration = None
        self._fps = None
        self._frames_info = []
        self._drop_events = []
        self._total_frames = 0
        self._total_drops = 0
        self._total_lost_frames = 0
        self._frame_drop_rate = 0.0
        self._user_tol_lower = drop_tol_lower
        self._user_tol_upper = drop_tol_upper
        self._drop_tol_lower = None
        self._drop_tol_upper = None
        self._result = None

        self._analyze()

    @property
    def duration(self):
        return self._duration

    @property
    def fps(self):
        return self._fps

    @property
    def nominal_fps(self):
        return self._nominal_fps

    @property
    def total_frames(self):
        return self._total_frames

    @property
    def total_drops(self):
        return self._total_drops

    @property
    def total_lost_frames(self):
        return self._total_lost_frames

    @property
    def frame_drop_rate(self):
        return self._frame_drop_rate

    @property
    def drop_events(self):
        return self._drop_events

    @property
    def frames_info(self):
        return self._frames_info

    @property
    def result(self):
        return self._result

    def _analyze(self):
        data = None

        # 1. Try pure Python MP4 box parser first (fastest, zero external binary dependency)
        try:
            data = _parse_mp4_frames(self._path_video)
        except Exception:
            data = None

        # 2. If pure parser failed or file is not MP4, try ffprobe
        if not data:
            ffprobe_cmd = _find_ffprobe_cmd()
            if ffprobe_cmd:
                try:
                    data = _parse_frames_via_ffprobe(self._path_video, ffprobe_cmd)
                except Exception as e:
                    raise RuntimeError(f"Failed to parse video using ffprobe: {e}")
            else:
                raise RuntimeError(
                    f"Could not parse '{self._path_video}'. Pure MP4 parser did not succeed and ffprobe was not found."
                )

        # 按显示顺序排列、时间轴归零后再计算帧间隔（B 帧 / 起始偏移保护）
        data = _normalize_frame_order(data)

        pts_sec = data['pts_sec']
        sizes = data['sizes']
        self._total_frames = len(pts_sec)
        self._duration = data['duration']

        # Determine measured FPS
        if self._duration > 0 and self._total_frames > 1:
            self._fps = float(self._total_frames) / float(self._duration)
        else:
            self._fps = float(self._nominal_fps or 30.0)

        # Nominal FPS default
        if not self._nominal_fps:
            self._nominal_fps = int(round(self._fps))

        # Calculate tolerances
        frame_time = int(1000 / int(self._nominal_fps))
        self._drop_tol_lower = max(0, frame_time - self._user_tol_lower)
        self._drop_tol_upper = frame_time + self._user_tol_upper

        # Analyze frames
        drop_count = 0
        total_lost = 0
        pkt_pts_time = 0.0
        self._frames_info = []
        self._drop_events = []

        for index in range(self._total_frames):
            has_drop = False
            frames_lost = 0
            cur_pts = pts_sec[index]
            pkt_size = sizes[index] if index < len(sizes) else 0

            # Delta arrival time in ms
            duration = int(round((cur_pts - pkt_pts_time) * 1000.0))

            if index == 0:
                if duration > self._drop_tol_upper:
                    frames_lost = max(1, int(round(duration / float(frame_time))) - 1)
                    drop_count += 1
                    total_lost += frames_lost
                    has_drop = True
            else:
                if not (self._drop_tol_lower < duration < self._drop_tol_upper):
                    frames_lost = max(1, int(round(duration / float(frame_time))) - 1)
                    drop_count += 1
                    total_lost += frames_lost
                    has_drop = True

            if has_drop:
                self._drop_events.append(
                    DropEvent(
                        frame_index=index,
                        pts_time=cur_pts,
                        duration_ms=duration,
                        frames_lost=frames_lost
                    )
                )

            pkt_pts_time = cur_pts
            self._frames_info.append(
                FrameInfo(
                    index=index,
                    size=pkt_size,
                    duration=duration,
                    drop=has_drop,
                    frames_lost=frames_lost,
                    pts_time=cur_pts
                )
            )

        self._total_drops = drop_count
        self._total_lost_frames = total_lost
        self._frame_drop_rate = (self._total_drops / self._total_frames) if self._total_frames > 0 else 0.0

        # Result status evaluation (MME standard)
        if self._frame_drop_rate <= _DROP_WARN_PERCENTAGE:
            self._result = _RESULT_PASS
        elif _DROP_WARN_PERCENTAGE < self._frame_drop_rate <= _DROP_ERROR_PERCENTAGE:
            self._result = _RESULT_WARN
        else:
            self._result = _RESULT_FAIL

    def generate_graph(self, filename='frame_drops', show=False):
        """
        Generate frame arrival time graph matching MME video_analyzer format.
        """
        if not HAS_MATPLOTLIB:
            print("Warning: matplotlib/numpy not available. Skipping graph generation.")
            return filename

        if not filename.endswith('.png'):
            filename_png = f"{filename}.png"
        else:
            filename_png = filename

        title = f'Frame drops graph - {float(self._fps):.2f} fps'
        y_label = 'Frame arrival time (ms)'
        x_label = 'Frame number (frames)'
        in_graph_text = f'Total drops: {self._total_drops} (Lost: {self._total_lost_frames} frames)'
        sub_text = (
            f'Expected frames: {self._total_frames} ({float(self._duration):.2f}s x {int(self._nominal_fps)}fps) | '
            f'Captured frames: {self._total_frames - self._total_drops} | '
            f'Drop Rate: {self._frame_drop_rate * 100:.2f}% ({self._result.upper()})'
        )

        fig, ax = plt.subplots(figsize=(10, 5), dpi=120)
        ax.set_title(title, fontweight='bold', fontsize=12)
        ax.grid(True, linestyle='--', alpha=0.6)

        x_vals = list(range(self._total_frames))
        y_vals = [f.duration for f in self._frames_info]

        # Normal frame scatter
        ax.scatter(x_vals, y_vals, marker='+', color='#1f77b4', s=25, label='Captured frames', alpha=0.7)

        # Dropped / abnormal frames highlighted
        if self._drop_events:
            drop_indices = [d.frame_index for d in self._drop_events]
            drop_durs = [d.duration_ms for d in self._drop_events]
            ax.scatter(drop_indices, drop_durs, color='red', marker='o', s=50, label='Drop events', zorder=5)

            # Annotate major glitches (duration >= 50ms)
            for d in self._drop_events:
                if d.duration_ms >= 50:
                    ax.annotate(
                        f"#{d.frame_index} ({d.pts_time:.2f}s): {d.duration_ms}ms (~{d.frames_lost} dropped)",
                        xy=(d.frame_index, d.duration_ms),
                        xytext=(d.frame_index + 5, d.duration_ms + 10),
                        arrowprops=dict(facecolor='red', shrink=0.05, width=1, headwidth=5),
                        fontsize=8,
                        color='darkred',
                        fontweight='bold',
                        bbox=dict(boxstyle='round,pad=0.2', facecolor='yellow', alpha=0.7)
                    )

        # Upper and lower tolerance lines
        ax.axhline(self._drop_tol_upper, color='red', linestyle='--', linewidth=1.2,
                   label=f'Upper tol ({self._drop_tol_upper}ms)')
        ax.axhline(self._drop_tol_lower, color='orange', linestyle='--', linewidth=1.2,
                   label=f'Lower tol ({self._drop_tol_lower}ms)')

        ax.set_ylabel(y_label, fontsize=10)
        ax.set_xlabel(x_label, fontsize=10)
        ax.legend(loc='upper right', fontsize=8)

        ax.text(0.99, 0.02, in_graph_text, ha='right', va='bottom', transform=ax.transAxes,
                fontsize=9, color='red', fontweight='bold')
        fig.text(0.5, 0.01, sub_text, ha='center', va='bottom', fontsize=8)

        plt.subplots_adjust(bottom=0.15)
        plt.savefig(filename_png, bbox_inches='tight')

        if show:
            plt.show()
        else:
            plt.close(fig=fig)

        return filename_png


def get_frame_drop_report(path_video, fps=None, filename='frame_drops', show=False,
                          drop_tol_lower=_DROP_TOL_LOWER, drop_tol_upper=_DROP_TOL_UPPER):
    """
    Direct drop-in replacement for MME's get_frame_drop_report function.

    :param path_video: Path to input MP4 video file
    :param fps: Nominal target FPS (e.g. 30, 60), optional
    :param filename: Base filename to save plot image (.png)
    :param show: Whether to display interactive plot window
    :return: FrameDropReport namedtuple
    """
    va = VideoAnalyzer(
        path_video=path_video,
        nominal_fps=fps,
        drop_tol_lower=drop_tol_lower,
        drop_tol_upper=drop_tol_upper
    )

    graph_path = va.generate_graph(filename=filename, show=show)

    return FrameDropReport(
        frames=va.total_frames,
        drops=va.total_drops,
        rate=va.frame_drop_rate,
        result=va.result,
        graph=graph_path,
        total_lost_frames=va.total_lost_frames,
        drop_events=va.drop_events,
        duration=va.duration,
        fps=va.fps
    )


def print_detailed_report(report):
    """Prints a formatted terminal report."""
    print("\n" + "=" * 60)
    print("               VIDEO JITTER ANALYSIS REPORT")
    print("=" * 60)
    print(f"Duration:               {report.duration:.3f} s")
    print(f"Measured FPS:           {report.fps:.2f} fps")
    print(f"Total Frames Analyzed:  {report.frames}")
    print(f"Drop Events Detected:   {report.drops}")
    print(f"Estimated Lost Frames:  {report.total_lost_frames}")
    print(f"Drop Rate:              {report.rate * 100:.2f} %")
    print(f"Overall Result:         {report.result.upper()}")
    print(f"Graph Saved To:         {report.graph}")
    print("-" * 60)

    if report.drop_events:
        print("Detected Glitch / Lag Events:")
        print(f"  {'Frame':<8} {'Timestamp':<14} {'Interval':<12} {'Est. Lost Frames'}")
        print("  " + "-" * 52)
        for ev in report.drop_events:
            ts_str = f"{ev.pts_time:.3f}s"
            dur_str = f"{ev.duration_ms} ms"
            print(f"  #{ev.frame_index:<7} {ts_str:<14} {dur_str:<12} ~{ev.frames_lost} frame(s)")
    else:
        print("No jitter or frame drop anomalies detected! All frames within tolerances.")
    print("=" * 60 + "\n")


def _get_args():
    parser = argparse.ArgumentParser(
        description='Standalone Video Jitter & Frame Drop Analyzer (compatible with MME automation)'
    )
    parser.add_argument('path_video', type=str, help='Path to the video file (e.g. MP4)')
    parser.add_argument('--fps', type=int, required=False, default=None,
                        help='Nominal FPS (e.g. 30, 60). Auto-detected if omitted.')
    parser.add_argument('--filename', type=str, required=False, default='frame_drops',
                        help='Path/name for the output graph PNG file (default: frame_drops)')
    parser.add_argument('--tol-lower', type=int, default=_DROP_TOL_LOWER,
                        help=f'Lower tolerance in ms below frame time (default: {_DROP_TOL_LOWER})')
    parser.add_argument('--tol-upper', type=int, default=_DROP_TOL_UPPER,
                        help=f'Upper tolerance in ms above frame time (default: {_DROP_TOL_UPPER})')
    parser.add_argument('--show', action='store_true',
                        help='Display interactive plot window')
    parser.add_argument('--json', action='store_true',
                        help='Output report as JSON to stdout')
    return parser.parse_args()


def main():
    args = _get_args()
    if not os.path.exists(args.path_video):
        print(f"Error: Video file not found: {args.path_video}", file=sys.stderr)
        sys.exit(1)

    report = get_frame_drop_report(
        path_video=args.path_video,
        fps=args.fps,
        filename=args.filename,
        show=args.show,
        drop_tol_lower=args.tol_lower,
        drop_tol_upper=args.tol_upper
    )

    if args.json:
        data = {
            'video': args.path_video,
            'duration_sec': report.duration,
            'fps': report.fps,
            'total_frames': report.frames,
            'drop_events': report.drops,
            'estimated_lost_frames': report.total_lost_frames,
            'drop_rate_pct': report.rate * 100.0,
            'result': report.result,
            'graph_file': report.graph,
            'glitches': [
                {
                    'frame': ev.frame_index,
                    'pts_sec': ev.pts_time,
                    'duration_ms': ev.duration_ms,
                    'lost_frames': ev.frames_lost
                }
                for ev in report.drop_events
            ]
        }
        print(json.dumps(data, indent=2))
    else:
        print_detailed_report(report)

    sys.exit(0 if report.result == _RESULT_PASS else (1 if report.result == _RESULT_FAIL else 2))


if __name__ == '__main__':
    main()
