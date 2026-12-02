"""
Overload Test — 重载/轻载相机压力测试
根据设备 RAM 自动选择应用列表，打开应用后触发相机拍照，测试相机性能。
支持 BGS 2.0 / 3.0 版本，重载 (overload) 和轻载 (noneload) 模式。
"""
import subprocess, os, sys, time, re, csv, random
from datetime import datetime

# ============ 配置区域 (由 extended_test.py 动态修改) ============
DEVICE_SERIALS = ["auto"]
TOTAL_ROUNDS = 21
BGS_VERSION = "3.0"       # "2.0" or "3.0"
MODE = "overload"         # "overload" or "noneload"
OUTPUT_DIR = ""           # 留空则自动创建

# 坐标配置 (基于 1080x2400 按比例计算，可手动覆盖)
# 设为 0 则自动按屏幕分辨率计算
CAMERA_X = 0               # 相机图标 X 坐标 (0=自动)
CAMERA_Y = 0               # 相机图标 Y 坐标 (0=自动)
CLEAR_X = 0                # 清理后台按钮 X 坐标 (0=自动)
CLEAR_Y = 0                # 清理后台按钮 Y 坐标 (0=自动)
# ================================================================

def _find_adb():
    """查找 adb 路径，优先使用 TestPilot 自带的 adb"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    # 优先: script/Overload Test/../../Tools/.../adb.exe
    bundled = os.path.join(script_dir, "..", "..", "Tools",
                          "scrcpy-win64-v2.6.1 1", "scrcpy-win64-v2.6.1", "adb.exe")
    bundled = os.path.normpath(bundled)
    if os.path.exists(bundled):
        return bundled
    return "adb"


ADB_PATH = _find_adb()

# ── 应用列表 (按 RAM 分级) ──
# 每个元素: "package/activity"
APPS_4GB = [
    "com.ss.android.article.lite/.activity.SplashActivity",
    "com.youku.phone/com.youku.v2.HomePageEntry",
    "com.ss.android.ugc.aweme/.splash.SplashActivity",
    "com.kugou.android/.app.splash.SplashActivity",
    "com.hunantv.imgo.activity/.MainActivity",
]
APPS_6GB = APPS_4GB + [
    "tv.danmaku.bili/.MainActivityV2",
    "air.tv.douyu.android/tv.douyu.view.activity.launcher.DYSplashLauncherActivity",
    "com.sina.weibo/.SplashActivity",
]
APPS_8GB = APPS_6GB + [
    "com.netease.cloudmusic/.activity.IconChangeDefaultAlias",
    "com.autonavi.minimap/com.autonavi.map.activity.SplashActivity",
]
APPS_12GB = APPS_8GB + [
    "com.tencent.qqlive/.ona.activity.SplashHomeActivity",
    "com.duowan.kiwi/.simpleactivity.SplashActivity",
    "com.dragon.read/.pages.splash.SplashActivity",
    "com.tencent.android.qqdownloader/com.tencent.pangu.link.SplashActivity",
    "com.UCMobile/.main.UCMobile",
]
APPS_16GB = APPS_12GB + [
    "com.Qunar/com.mqunar.splash.SplashActivity",
    "com.mt.mtxx.mtxx/.MainActivity",
    "com.eastmoney.android.berlin/.activity.MainActivity",
    "com.sdu.didi.psnger/com.didi.sdk.app.launch.splash.SplashActivity",
    "ctrip.android.view/ctrip.business.splash.CtripSplashActivity",
    "com.dianping.v1/.NovaMainActivity",
    "cn.damai/.launcher.splash.SplashMainActivity",
    "com.youdao.dict/.activity.DictSplashActivity",
    "com.baidu.BaiduMap/com.baidu.baidumaps.WelcomeScreen.Alias0",
    "com.tencent.mtt/.SplashActivity",
    "com.taobao.taobao/com.taobao.tao.welcome.Welcome",
    "com.jingdong.app.mall/.MainFrameActivity",
]

RAM_APP_MAP = {
    "4GB": APPS_4GB,
    "6GB": APPS_6GB,
    "8GB": APPS_8GB,
    "12GB": APPS_12GB,
    "16GB": APPS_16GB,
}


def adb_cmd(serial, *args, timeout=30):
    cmd = [ADB_PATH]
    if serial and serial != "auto":
        cmd += ["-s", serial]
    cmd += list(args)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
        return r.stdout.strip()
    except subprocess.TimeoutExpired:
        return None
    except Exception:
        return None


def get_screen_size(serial):
    result = adb_cmd(serial, "shell", "wm", "size")
    if not result:
        return 1080, 2400
    m = re.search(r"(\d+)x(\d+)", result)
    if m:
        return int(m.group(1)), int(m.group(2))
    return 1080, 2400


def get_ram(serial):
    raw = adb_cmd(serial, "shell", "getprop", "ro.vendor.hw.ram") or ""
    print(f"[{serial}] getprop ro.vendor.hw.ram => {repr(raw)}")
    m = re.search(r"\[(\d+GB)\]", raw)
    if m:
        return m.group(1)
    # 备用: 尝试 /proc/meminfo
    raw2 = adb_cmd(serial, "shell", "cat", "/proc/meminfo") or ""
    print(f"[{serial}] /proc/meminfo MemTotal line: {[l for l in raw2.splitlines() if 'MemTotal' in l]}")
    m2 = re.search(r"MemTotal:\s+(\d+)\s+kB", raw2)
    if m2:
        kb = int(m2.group(1))
        gb = kb // (1024 * 1024)
        if gb <= 4:
            return "4GB"
        elif gb <= 6:
            return "6GB"
        elif gb <= 8:
            return "8GB"
        elif gb <= 12:
            return "12GB"
        else:
            return "16GB"
    return None


def get_camera_activity(serial):
    """检测设备上的相机 Activity"""
    pkgs = ["com.motorola.camera5", "com.motorola.camera3", "com.motorola.camera"]
    installed = adb_cmd(serial, "shell", "pm", "list", "packages") or ""
    for pkg in pkgs:
        if f"package:{pkg}" in installed:
            return pkg, f"{pkg}/com.motorola.camera.Camera"
    return "com.motorola.camera5", "com.motorola.camera5/com.motorola.camera.Camera"


def get_installed_packages(serial):
    """获取设备上已安装的所有包名"""
    result = adb_cmd(serial, "shell", "pm", "list", "packages") or ""
    return set(line.replace("package:", "").strip() for line in result.splitlines() if line.strip())


def check_required_apps(serial):
    """检查重载测试所需的应用是否全部安装，返回 (all_installed, missing_list)"""
    required_packages = set()
    for app_list in RAM_APP_MAP.values():
        for activity in app_list:
            pkg = activity.split("/")[0]
            required_packages.add(pkg)

    installed = get_installed_packages(serial)
    missing = sorted(required_packages - installed)
    return len(missing) == 0, missing


def disable_background_apps(serial):
    """禁用后台应用 (对应 禁用.bat)"""
    pkgs = [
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
    for pkg in pkgs:
        adb_cmd(serial, "shell", "pm", "disable", pkg, timeout=10)
        adb_cmd(serial, "shell", "am", "force-stop", pkg, timeout=10)


def run_test(serial):
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_dir = OUTPUT_DIR or os.path.join(os.path.dirname(os.path.abspath(__file__)), f"output_{serial}_{ts}")
    os.makedirs(base_dir, exist_ok=True)

    is_overload = MODE.lower() == "overload"
    mode_label = "重载" if is_overload else "轻载"
    bgs_label = f"BGS {BGS_VERSION}"

    print(f"\n{'='*60}")
    print(f"  [{serial}] {mode_label}测试 ({bgs_label})")
    print(f"  总轮数: {TOTAL_ROUNDS} | 输出目录: {base_dir}")
    print(f"{'='*60}\n")

    # 检测 RAM 和应用列表
    apps = []
    if is_overload:
        ram = get_ram(serial)
        if not ram:
            print(f"[{serial}] [错误] 无法获取设备 RAM 信息")
            return
        print(f"[{serial}] 设备 RAM: {ram}")
        apps = RAM_APP_MAP.get(ram)
        if not apps:
            print(f"[{serial}] [错误] 不支持的 RAM: {ram}，支持 4GB/6GB/8GB/12GB/16GB")
            return
        print(f"[{serial}] 需要打开 {len(apps)} 个应用")

        # 检查应用是否安装
        installed = get_installed_packages(serial)
        missing = [a.split("/")[0] for a in apps if a.split("/")[0] not in installed]
        if missing:
            print(f"[{serial}] [警告] 以下应用未安装:")
            for p in missing:
                print(f"  - {p}")
            print(f"[{serial}] 继续测试...")

    # 获取屏幕尺寸
    w, h = get_screen_size(serial)
    center_x, center_y = w // 2, h // 2
    end_y = center_y - 500
    print(f"[{serial}] 屏幕分辨率: {w}x{h}")

    # 相机图标坐标 (支持手动覆盖或按比例自动计算)
    if CAMERA_X > 0 and CAMERA_Y > 0:
        camera_x, camera_y = CAMERA_X, CAMERA_Y
    else:
        camera_x = int(w * 915 / 1080)
        camera_y = int(h * 2285 / 2400)
    if CLEAR_X > 0 and CLEAR_Y > 0:
        clear_x, clear_y = CLEAR_X, CLEAR_Y
    else:
        clear_x = int(w * 560 / 1080)
        clear_y = int(h * 2310 / 2400)

    # 检测相机
    camera_pkg, camera_act = get_camera_activity(serial)
    print(f"[{serial}] 相机: {camera_pkg}")

    # 清空 logcat
    adb_cmd(serial, "shell", "logcat", "-c", timeout=10)
    time.sleep(1)

    # 开始抓取 logcat
    log_file = os.path.join(base_dir, f"log_{serial}.txt")
    logcat_proc = subprocess.Popen(
        [ADB_PATH] + (["-s", serial] if serial != "auto" else []) + ["shell", "logcat"],
        stdout=open(log_file, "w", encoding="utf-8", errors="replace"),
        stderr=subprocess.DEVNULL
    )

    # BGS 版本差异: 拍照后等待时间和后台切换等待时间
    bgs_ver = BGS_VERSION.strip()
    capture_wait = 5 if bgs_ver == "3.0" else 10
    switch_wait = 10 if bgs_ver == "3.0" else 5

    try:
        for i in range(TOTAL_ROUNDS):
            print(f"\n[{serial}] ─── 第{i+1}/{TOTAL_ROUNDS}轮 ({mode_label}) ───")

            # 重载模式: 打开应用
            if is_overload and apps:
                print(f"[{serial}] 打开 {len(apps)} 个应用...")
                for idx, activity in enumerate(apps):
                    adb_cmd(serial, "shell", "am", "start", "-n", activity, timeout=10)
                    time.sleep(5)
                    # 随机点击或滑动 10 秒
                    start_t = time.time()
                    while time.time() - start_t < 10:
                        if random.random() < 0.5:
                            adb_cmd(serial, "shell", "input", "tap", str(center_x), str(center_y), timeout=5)
                        else:
                            adb_cmd(serial, "shell", "input", "swipe",
                                    str(center_x), str(center_y), str(center_x), str(end_y), timeout=5)
                        time.sleep(1)
                    adb_cmd(serial, "shell", "input", "keyevent", "3", timeout=5)  # HOME
                    time.sleep(0.2)
                print(f"[{serial}] 应用打开完成")

            # 保存 meminfo
            meminfo_file = os.path.join(base_dir, f"dumpsys_meminfo_{i}.txt")
            meminfo = adb_cmd(serial, "shell", "dumpsys", "meminfo", timeout=30)
            if meminfo:
                with open(meminfo_file, "w", encoding="utf-8") as f:
                    f.write(meminfo)

            # 最后一轮抓取 atrace
            trace_proc = None
            if i == TOTAL_ROUNDS - 1:
                print(f"[{serial}] 开始抓取 atrace...")
                # 使用 shell=True 传入完整命令字符串，与 shell 脚本行为完全一致
                sn_part = f"-s {serial}" if serial and serial != "auto" else ""
                atrace_str = f'"{ADB_PATH}" {sn_part} shell "atrace gfx input view wm am bionic power sched camera freq idle video -t 32 -b 20480 -o /sdcard/trace.html"'
                print(f"[{serial}] atrace cmd: {atrace_str}")
                try:
                    trace_proc = subprocess.Popen(
                        atrace_str,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        shell=True
                    )
                    print(f"[{serial}] atrace PID={trace_proc.pid}")
                except Exception as e:
                    print(f"[{serial}] atrace start FAILED: {e}")

            # 打开相机
            print(f"[{serial}] 打开相机...")
            adb_cmd(serial, "shell", "input", "tap", str(camera_x), str(camera_y), timeout=10)
            time.sleep(5)

            # 拍照 (KEYCODE_VOLUME_UP = 25, 可触发 3.0 算法)
            print(f"[{serial}] 拍照...")
            adb_cmd(serial, "shell", "input", "keyevent", "25", timeout=10)
            time.sleep(capture_wait)

            # 切到后台
            adb_cmd(serial, "shell", "input", "keyevent", "KEYCODE_APP_SWITCH", timeout=10)
            time.sleep(switch_wait)

            # 最后一轮: 停止 atrace 并导出
            if i == TOTAL_ROUNDS - 1 and trace_proc:
                try:
                    print(f"[{serial}] Stopping atrace...")
                    if trace_proc.poll() is None:
                        print(f"[{serial}] atrace still running, sending --async_stop...")
                        # 同样使用 shell=True 保持一致
                        sn_part2 = f"-s {serial}" if serial and serial != "auto" else ""
                        stop_str = f'"{ADB_PATH}" {sn_part2} shell atrace --async_stop'
                        subprocess.run(stop_str, shell=True,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       timeout=15)
                        try:
                            trace_proc.wait(timeout=30)
                            print(f"[{serial}] atrace process ended, rc={trace_proc.returncode}")
                        except subprocess.TimeoutExpired:
                            print(f"[{serial}] atrace timeout, killing process")
                            trace_proc.kill()
                    else:
                        print(f"[{serial}] atrace already ended, rc={trace_proc.returncode}")
                except Exception as e:
                    print(f"[{serial}] Stop atrace error: {e}")
                trace_local = os.path.join(base_dir, f"trace_{i+1}_{serial}.html")
                adb_cmd(serial, "pull", "sdcard/trace.html", trace_local, timeout=300)
                if os.path.exists(trace_local):
                    print(f"[{serial}] trace 已导出: {trace_local}")

            # 清理后台
            adb_cmd(serial, "shell", "input", "tap", str(clear_x), str(clear_y), timeout=10)
            time.sleep(2)
            adb_cmd(serial, "shell", "am", "force-stop", camera_pkg, timeout=10)
            time.sleep(1)
            adb_cmd(serial, "shell", "input", "keyevent", "3", timeout=5)
            time.sleep(5)

            print(f"[{serial}] 第{i+1}轮完成")

    except KeyboardInterrupt:
        print(f"\n[{serial}] [中断] 测试被用户中止")
    finally:
        # 停止 logcat
        if logcat_proc:
            logcat_proc.terminate()
            try:
                logcat_proc.wait(timeout=5)
            except Exception:
                logcat_proc.kill()

    # 解析日志
    print(f"\n[{serial}] 解析日志...")
    parse_logs(serial, log_file, base_dir)
    print(f"\n[{serial}] 测试完成! 结果保存在: {base_dir}")


def parse_logs(serial, log_file, output_dir):
    """解析 logcat 日志，提取相机性能指标"""
    if not os.path.exists(log_file):
        print(f"[{serial}] 日志文件不存在: {log_file}")
        return

    keywords = {
        "TOTAL_STARTUP_O": [],
        "TOTAL_CAPTURE_TIME_O": [],
        "TOGGLE_MODE_O": [],
        "TOGGLE_CAMERA_O": [],
    }

    pattern_map = {
        "TOTAL_STARTUP_O": re.compile(r"TOTAL_STARTUP_O\s*:\s*(\d+)\s*ms"),
        "TOTAL_CAPTURE_TIME_O": re.compile(r"TOTAL_CAPTURE_TIME_O\s*:\s*(\d+)\s*ms"),
        "TOGGLE_MODE_O": re.compile(r"TOGGLE_MODE_O\s*:\s*(\d+)\s*ms"),
        "TOGGLE_CAMERA_O": re.compile(r"TOGGLE_CAMERA_O\s*:\s*(\d+)\s*ms"),
    }

    with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            for key, pat in pattern_map.items():
                m = pat.search(line)
                if m:
                    keywords[key].append(int(m.group(1)))

    # 统计
    for key, vals in keywords.items():
        print(f"[{serial}] {key}: {len(vals)} 条")

    max_count = max((len(v) for v in keywords.values()), default=0)
    if max_count == 0:
        print(f"[{serial}] 未解析到性能数据")
        return

    # 输出 CSV
    csv_path = os.path.join(output_dir, f"overload_result_{serial}.csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        # NUMBER 行
        writer.writerow(["NUMBER"] + list(range(1, max_count + 1)))
        # 数据行
        for key in ["TOTAL_STARTUP_O", "TOTAL_CAPTURE_TIME_O"]:
            vals = keywords[key]
            row = [f"{key}(ms)"] + vals + ["N/A"] * (max_count - len(vals))
            writer.writerow(row[:max_count + 1])

        # photo_to_video (TOGGLE_MODE_O 偶数索引)
        mode_times = keywords["TOGGLE_MODE_O"]
        p2v = mode_times[0::2]
        row = ["photo_to_video(ms)"] + p2v + ["N/A"] * (max_count - len(p2v))
        writer.writerow(row[:max_count + 1])

        # video_to_photo (TOGGLE_MODE_O 奇数索引)
        v2p = mode_times[1::2]
        row = ["video_to_photo(ms)"] + v2p + ["N/A"] * (max_count - len(v2p))
        writer.writerow(row[:max_count + 1])

        # rear_to_front (TOGGLE_CAMERA_O 偶数索引)
        cam_times = keywords["TOGGLE_CAMERA_O"]
        r2f = cam_times[0::2]
        row = ["rear_to_front(ms)"] + r2f + ["N/A"] * (max_count - len(r2f))
        writer.writerow(row[:max_count + 1])

        # front_to_rear (TOGGLE_CAMERA_O 奇数索引)
        f2r = cam_times[1::2]
        row = ["front_to_rear(ms)"] + f2r + ["N/A"] * (max_count - len(f2r))
        writer.writerow(row[:max_count + 1])

    print(f"[{serial}] 结果已保存: {csv_path}")


def get_all_devices():
    r = adb_cmd(None, "devices")
    return [line.split()[0] for line in (r or "").splitlines()[1:]
            if "device" in line and "unauthorized" not in line]


def main():
    devices = DEVICE_SERIALS
    if not devices or devices == ["auto"]:
        devices = get_all_devices()
    if not devices:
        print("[错误] 未检测到 ADB 设备")
        sys.exit(1)

    print(f"[信息] 检测到 {len(devices)} 台设备: {', '.join(devices)}")

    if len(devices) == 1:
        run_test(devices[0])
    else:
        import threading
        threads = [threading.Thread(target=run_test, args=(d,), daemon=True) for d in devices]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    print("\n[完成] 所有设备测试结束")


if __name__ == "__main__":
    main()
