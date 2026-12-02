#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
空闲内存获取脚本
- 禁用多余进程 (禁用.bat)
- 运行 memory_kpi_reader.py -f 获取空闲内存
"""

import os
import sys
import subprocess
import time

# ═══ 参数 ═══
DEVICE_SERIALS = [""]

# 禁用/杀进程的包名列表
DISABLE_PACKAGES = [
    "com.motorola.android.settings.modemdebug",
    "com.qualcomm.qti.modemtestmode",
    "com.motorola.dfpoints.android",
    "com.motorola.nfwlocationattribution",
    "com.motorola.imsconfigtest",
    "com.motorola.bug2go",
    "com.motorola.tools.batterytracer",
    "com.motorola.survey",
    "com.motorola.moto.demo",
    "com.motorola.iqdataupload",
    "com.motorola.iplog",
    "com.motorola.dfconnect.android",
    "com.motorola.emporium",
]

FORCE_STOP_PACKAGES = [
    "com.motorola.imsconfigtest",
    "com.motorola.bug2go",
    "com.motorola.tools.batterytracer",
    "com.motorola.survey",
    "com.motorola.moto.demo",
    "com.motorola.iqdataupload",
    "com.motorola.iplog",
    "com.motorola.dfconnect.android",
    "com.motorola.emporium",
    "com.motorola.dfpoints.android",
    "com.qualcomm.qti.modemtestmode",
    "com.motorola.android.settings.modemdebug",
]

# ═══ 工具函数 ═══

def get_script_dir():
    """获取脚本目录，兼容从 temp 文件运行的情况"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    # 如果当前目录下没有 memory_kpi_reader_shared，尝试在各子目录查找
    for sub in ("memory_kpi_reader_shared", os.path.join("..", "Manual Memory", "memory_kpi_reader_shared")):
        if os.path.exists(os.path.join(script_dir, sub)):
            return script_dir
    # 向上查找 script 目录
    base = script_dir
    for _ in range(4):
        base = os.path.dirname(base)
        for sub in ("memory_kpi_reader_shared", os.path.join("Manual Memory", "memory_kpi_reader_shared")):
            if os.path.exists(os.path.join(base, sub)):
                return base
    return script_dir


def get_adb():
    """获取 adb 路径"""
    # 优先使用 TestPilot 自带的 adb
    testpilot_root = os.path.abspath(os.path.join(get_script_dir(), "..", ".."))
    bundled_adb = os.path.join(testpilot_root, "Tools", "scrcpy-win64-v2.6.1 1",
                               "scrcpy-win64-v2.6.1", "adb.exe")
    if os.path.exists(bundled_adb):
        return bundled_adb
    return "adb"


def adb_cmd(serial, args):
    """执行 adb 命令"""
    adb = get_adb()
    cmd = [adb, "-s", serial] + args
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                                encoding="utf-8", errors="replace")
        return result.stdout.strip()
    except Exception as e:
        print(f"  [WARN] adb command failed: {e}")
        return ""


def resolve_serials():
    """解析设备序列号，若为空则自动检测"""
    serials = [s.strip() for s in DEVICE_SERIALS if s.strip()]
    if not serials:
        # 自动检测
        adb = get_adb()
        try:
            result = subprocess.run([adb, "devices"], capture_output=True, text=True,
                                    timeout=10, encoding="utf-8", errors="replace")
            for line in result.stdout.strip().splitlines()[1:]:
                parts = line.split("\t")
                if len(parts) == 2 and parts[1] == "device":
                    serials.append(parts[0])
        except Exception:
            pass
    return serials


# ═══ 核心流程 ═══

def disable_processes(serial):
    """使用 adb -s <serial> 逐个禁用/杀进程"""
    print(f"\n[{serial}] Step 1: Disabling unnecessary processes...", flush=True)

    adb = get_adb()
    cmd_prefix = [adb, "-s", serial]

    # pm disable
    print(f"\n[{serial}] --- pm disable ---", flush=True)
    for pkg in DISABLE_PACKAGES:
        try:
            result = subprocess.run(
                cmd_prefix + ["shell", "pm", "disable", pkg],
                capture_output=True, text=True, timeout=15,
                encoding="utf-8", errors="replace"
            )
            output = (result.stdout or "").strip()
            status = "OK" if result.returncode == 0 else f"code={result.returncode}"
            detail = f" ({output})" if output else ""
            print(f"  [{serial}] pm disable {pkg} -> {status}{detail}", flush=True)
        except Exception as e:
            print(f"  [{serial}] pm disable {pkg} -> ERROR: {e}", flush=True)

    # am force-stop
    print(f"\n[{serial}] --- am force-stop ---", flush=True)
    for pkg in FORCE_STOP_PACKAGES:
        try:
            result = subprocess.run(
                cmd_prefix + ["shell", "am", "force-stop", pkg],
                capture_output=True, text=True, timeout=15,
                encoding="utf-8", errors="replace"
            )
            output = (result.stdout or "").strip()
            status = "OK" if result.returncode == 0 else f"code={result.returncode}"
            detail = f" ({output})" if output else ""
            print(f"  [{serial}] am force-stop {pkg} -> {status}{detail}", flush=True)
        except Exception as e:
            print(f"  [{serial}] am force-stop {pkg} -> ERROR: {e}", flush=True)

    print(f"\n[{serial}] Processes disabled.", flush=True)


def run_free_memory(serial):
    """运行 memory_kpi_reader.py -f 获取空闲内存"""
    print(f"\n[{serial}] Step 2: Running memory_kpi_reader -f ...")
    script_dir = get_script_dir()
    reader_dir = os.path.join(script_dir, "memory_kpi_reader_shared")
    reader_script = os.path.join(reader_dir, "memory_kpi_reader.py")

    if not os.path.exists(reader_script):
        print(f"  [ERROR] memory_kpi_reader.py not found at: {reader_script}")
        return

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"

    # 通过 stdin 传入 serial（兼容不支持 -d 参数的旧版本）
    try:
        process = subprocess.Popen(
            [sys.executable, "-u", "-X", "utf8", reader_script, "-f"],
            cwd=reader_dir,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
            bufsize=1, env=env
        )
        # 将 serial 写入 stdin，以便 memory_kpi_reader.py 的 input() 能读取
        try:
            process.stdin.write(serial + "\n")
            process.stdin.flush()
            process.stdin.close()
        except Exception:
            pass
        for line in process.stdout:
            print(line, end="", flush=True)
        process.wait()
        if process.returncode == 0:
            print(f"\n[{serial}] Free memory measurement complete.")
        else:
            print(f"\n[{serial}] memory_kpi_reader exited with code {process.returncode}")
    except Exception as e:
        print(f"  [ERROR] Failed to run memory_kpi_reader: {e}")


def main():
    serials = resolve_serials()
    if not serials:
        print("[ERROR] No devices found. Please connect a device via USB.")
        sys.exit(1)

    print(f"Found {len(serials)} device(s): {', '.join(serials)}")
    print("=" * 60)

    for serial in serials:
        print(f"\n{'=' * 60}")
        print(f"Processing device: {serial}")
        print(f"{'=' * 60}")

        # Step 1: 禁用多余进程
        disable_processes(serial)

        print(f"\n[{serial}] Waiting 5 seconds for processes to settle...")
        time.sleep(5)

        # Step 2: 获取空闲内存
        run_free_memory(serial)

    print(f"\n{'=' * 60}")
    print("All devices processed.")
    print("=" * 60)


if __name__ == "__main__":
    main()
