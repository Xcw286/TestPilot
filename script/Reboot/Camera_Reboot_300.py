import subprocess, os, time, sys, threading
from datetime import datetime
from wh_camera import get_device_coord

# ============ 配置区域 ============
ADB_PATH = "adb"
DEVICE_SERIALS = ["NF0M2M0120"]
PHASE1_ROUNDS = 2 # 第1阶段：后置拍照
PHASE2_ROUNDS = 2 # 后置→前置拍一张→切回后置拍一张
PHASE3_ROUNDS = 2 # 第3阶段：切换前置拍照
TOTAL_ROUNDS = PHASE1_ROUNDS + PHASE2_ROUNDS + PHASE3_ROUNDS
REBOOT_WAIT = 30
PRE_SHOT_WAIT = 5
BOOT_TIMEOUT = 120
PHONE_PHOTO_DIR = "/sdcard/DCIM/Camera"
CAMERA_CANDIDATES = ["com.motorola.camera5", "com.motorola.camera3", "com.motorola.camera"]
# ==================================


def adb(*args, timeout=30, dev=None):
    cmd = [ADB_PATH] + (['-s', dev] if dev else []) + list(args)
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except subprocess.TimeoutExpired:
        return None


def reconnect_device(dev):
    """尝试重连指定设备，不影响其他设备"""
    try:
        print(f"[{dev}] 尝试重连设备...")
        subprocess.run([ADB_PATH, '-s', dev, 'reconnect'], capture_output=True, timeout=10)
        time.sleep(3)
        return True
    except Exception as e:
        print(f"[{dev}] 设备重连失败: {e}")
        return False


def restart_adb_server():
    """重启ADB服务器以解决连接问题（仅单设备时使用）"""
    try:
        print("  重启ADB服务器...")
        subprocess.run([ADB_PATH, 'kill-server'], capture_output=True, timeout=5)
        time.sleep(1)
        subprocess.run([ADB_PATH, 'start-server'], capture_output=True, timeout=5)
        time.sleep(2)
        print("  ADB服务器已重启")
        return True
    except Exception as e:
        print(f"  ADB服务器重启失败: {e}")
        return False


def detect_camera(dev):
    """自动检测设备上的相机包名"""
    pkgs = adb("shell", "pm", "list", "packages", dev=dev) or ""
    for pkg in CAMERA_CANDIDATES:
        if f"package:{pkg}" in pkgs:
            activity = f"{pkg}/com.motorola.camera.Camera"
            print(f"[{dev}] 检测到相机: {pkg}")
            return pkg, activity
    print(f"[{dev}] 未检测到已知相机包，使用默认camera5")
    return "com.motorola.camera5", "com.motorola.camera5/com.motorola.camera.Camera"


def clear_device(dev):
    print(f"[{dev}] 清除手机照片和logcat缓存...")
    adb("shell", "rm", "-rf", PHONE_PHOTO_DIR, dev=dev)
    adb("shell", "mkdir", "-p", PHONE_PHOTO_DIR, dev=dev)
    adb("logcat", "-c", dev=dev)


class LogcatCapture:
    def __init__(self, dev, log_dir):
        self.dev, self.log_dir, self.proc = dev, log_dir, None
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        self.log_file = os.path.join(log_dir, f"phone_log_{ts}.txt")

    def start(self):
        self.stop()
        try:
            self.proc = subprocess.Popen(
                [ADB_PATH, "-s", self.dev, "logcat", "-v", "time"],
                stdout=open(self.log_file, "a", encoding="utf-8"), stderr=subprocess.PIPE)
            print(f"[{self.dev}] 开始捕获日志: {self.log_file}")
        except Exception as e:
            print(f"[{self.dev}] 日志捕获启动失败: {e}")

    def stop(self):
        if self.proc:
            self.proc.terminate()
            try: self.proc.wait(timeout=5)
            except: self.proc.kill()
            self.proc = None


def get_photos(dev):
    r = adb("shell", "ls", PHONE_PHOTO_DIR, dev=dev)
    return set(r.split("\n")) if r else set()


def wait_boot(dev):
    print(f"[{dev}] 等待开机（最多{BOOT_TIMEOUT}秒）...")
    for _ in range(BOOT_TIMEOUT // 2):
        if "1" in (adb("shell", "getprop", "sys.boot_completed", dev=dev) or ""):
            print(f"[{dev}] 开机完成"); time.sleep(3); return True
        time.sleep(2)
    print(f"[{dev}] 开机超时"); return False


def get_screen_size(dev):
    result = adb("shell", "wm", "size", dev=dev)
    if not result: return 1080, 2400
    s = result.split(": ")[1].strip() if ": " in result else result.strip()
    try: return tuple(map(int, s.split("x")))
    except: return 1080, 2400


def handle_usb_mode(dev):
    dump = adb("shell", "dumpsys", "window", "windows", dev=dev)
    if not dump or "Select USB mode" not in dump: return False
    w, h = get_screen_size(dev)
    x, y = int(w * 608 / 1080), int(h * 2090 / 2400)
    print(f"[{dev}] 检测到USB弹窗，分辨率{w}x{h}，点击File Transfer ({x},{y})")
    adb("shell", "input", "tap", str(x), str(y), dev=dev)
    time.sleep(1); return True


def disable_smart_feed(dev):
    for scope in ["secure", "global"]:
        adb("shell", "settings", "put", scope, "moto_smartfeed_enabled", "0", dev=dev)


def reboot_phone(dev):
    print(f"[{dev}] 重启手机...")
    adb("reboot", dev=dev)
    print(f"[{dev}] 等待{REBOOT_WAIT}秒..."); time.sleep(REBOOT_WAIT)
    
    # 尝试连接设备
    for i in range(10):
        if dev in (adb("devices") or ""):
            print(f"[{dev}] ADB连接正常"); break
        print(f"[{dev}] ADB未检测到，重试 {i+1}/10..."); time.sleep(3)
        
        # 如果重试3次后仍然失败，尝试针对该设备重连
        if i == 2:
            reconnect_device(dev)
        # 如果重试5次后仍然失败，再次尝试设备重连
        if i == 5:
            reconnect_device(dev)
    else:
        print(f"[{dev}] [错误] ADB连接失败"); return False
    
    adb("wait-for-device", timeout=15, dev=dev)
    if not wait_boot(dev): return False
    time.sleep(2); handle_usb_mode(dev); disable_smart_feed(dev)
    return True


def pull_photos(dev, new_photos, round_num, photo_dir, phase_label="", cam_type=""):
    os.makedirs(photo_dir, exist_ok=True)
    pulled = 0
    for name in new_photos:
        if not name.strip(): continue
        suffix = f"_{phase_label}{cam_type}" if phase_label or cam_type else ""
        local_name = f"round_{round_num:04d}{suffix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{name}"
        local_path = os.path.join(photo_dir, local_name)
        if adb("pull", f"{PHONE_PHOTO_DIR}/{name}", local_path, dev=dev):
            print(f"[{dev}] [保存] 第{round_num}轮{cam_type} -> {local_name}"); pulled += 1
    return pulled


def switch_camera(dev):
    """切换前后置相机"""
    w, h = get_screen_size(dev)
    x_ratio, y_ratio = get_device_coord(f"{w}x{h}", "SWITCH_CAMERA")
    x, y = int(w * x_ratio), int(h * y_ratio)
    print(f"[{dev}] 切换镜头，分辨率{w}x{h}，坐标({x},{y})")
    adb("shell", "input", "tap", str(x), str(y), dev=dev)
    time.sleep(2)


def open_camera(dev, camera_act):
    """打开相机应用"""
    adb("shell", "am", "start", "-n", camera_act, dev=dev)
    time.sleep(5)


def take_single_photo(dev):
    """拍摄单张照片"""
    adb("shell", "input", "keyevent", "KEYCODE_VOLUME_UP", dev=dev)
    time.sleep(5)


def take_photo_phase1(round_num, dev, photo_dir, camera_pkg, camera_act):
    """第1阶段：后置拍照（和原文件一致）"""
    old = get_photos(dev)
    w, h = get_screen_size(dev)
    adb("shell", "input", "keyevent", "KEYCODE_WAKEUP", dev=dev); time.sleep(1)
    sx, sy1, sy2 = int(w * 500 / 1080), int(h * 1500 / 2400), int(h * 500 / 2400)
    adb("shell", "input", "swipe", str(sx), str(sy1), str(sx), str(sy2), dev=dev); time.sleep(1)
    handle_usb_mode(dev)
    open_camera(dev, camera_act)
    take_single_photo(dev)
    new = get_photos(dev) - old
    if not new:
        print(f"[{dev}] 未检测到，再等5秒..."); time.sleep(5)
        new = get_photos(dev) - old
    if not new:
        print(f"[{dev}] [错误] 第{round_num}轮未检测到新照片"); return 'no_photo', 0
    pulled = pull_photos(dev, new, round_num, photo_dir, "P1", "_rear")
    adb("shell", "am", "force-stop", camera_pkg, dev=dev)
    return ('success', pulled) if pulled > 0 else ('pull_fail', 0)


def take_photo_phase2(round_num, dev, photo_dir, camera_pkg, camera_act):
    """第2阶段：后置打开→切换前置拍一张→切回后置拍一张"""
    old = get_photos(dev)
    w, h = get_screen_size(dev)
    adb("shell", "input", "keyevent", "KEYCODE_WAKEUP", dev=dev); time.sleep(1)
    sx, sy1, sy2 = int(w * 500 / 1080), int(h * 1500 / 2400), int(h * 500 / 2400)
    adb("shell", "input", "swipe", str(sx), str(sy1), str(sx), str(sy2), dev=dev); time.sleep(1)
    handle_usb_mode(dev)
    open_camera(dev, camera_act)
    switch_camera(dev)
    take_single_photo(dev)
    switch_camera(dev)
    take_single_photo(dev)
    new = get_photos(dev) - old
    if not new:
        print(f"[{dev}] 未检测到，再等5秒..."); time.sleep(5)
        new = get_photos(dev) - old
    if not new:
        print(f"[{dev}] [错误] 第{round_num}轮未检测到新照片"); return 'no_photo', 0
    pulled = pull_photos(dev, new, round_num, photo_dir, "P2", "_both")
    adb("shell", "am", "force-stop", camera_pkg, dev=dev)
    return ('success', pulled) if pulled > 0 else ('pull_fail', 0)


def take_photo_phase3(round_num, dev, photo_dir, camera_pkg, camera_act):
    """第3阶段：切换到前置拍照"""
    old = get_photos(dev)
    w, h = get_screen_size(dev)
    adb("shell", "input", "keyevent", "KEYCODE_WAKEUP", dev=dev); time.sleep(1)
    sx, sy1, sy2 = int(w * 500 / 1080), int(h * 1500 / 2400), int(h * 500 / 2400)
    adb("shell", "input", "swipe", str(sx), str(sy1), str(sx), str(sy2), dev=dev); time.sleep(1)
    handle_usb_mode(dev)
    open_camera(dev, camera_act)
    switch_camera(dev)
    take_single_photo(dev)
    new = get_photos(dev) - old
    if not new:
        print(f"[{dev}] 未检测到，再等5秒..."); time.sleep(5)
        new = get_photos(dev) - old
    if not new:
        print(f"[{dev}] [错误] 第{round_num}轮未检测到新照片"); return 'no_photo', 0
    pulled = pull_photos(dev, new, round_num, photo_dir, "P3", "_front")
    adb("shell", "am", "force-stop", camera_pkg, dev=dev)
    return ('success', pulled) if pulled > 0 else ('pull_fail', 0)


def analyze_logs(log_dir, dev):
    """分析logcat日志，收集相机异常（崩溃、闪退、ANR等）"""
    crash_kw = ["fatal exception", "androidruntime", "crash",
                "force finishing activity", "activitymanager: killing",
                "anr in", "anr: ", "not responding",
                "outofmemoryerror", "nullpointerexception",
                "signal 11 (sigsegv)", "tombstone"]
    camera_tags = ["camera", "cameraservice", "cameradevice",
                   "cameraprovider", "com.motorola.camera"]
    camera_kw = ["camera crash", "camera error", "cameraservice: error",
                 "cameradevice: error", "cameraprovider died", "camera has died"]

    anomalies = []
    log_files = sorted(f for f in os.listdir(log_dir) if f.startswith("phone_log_") and f.endswith(".txt"))
    for log_file in log_files:
        try:
            with open(os.path.join(log_dir, log_file), "r", encoding="utf-8", errors="ignore") as f:
                for line_no, line in enumerate(f, 1):
                    s = line.strip()
                    if not s: continue
                    sl = s.lower()
                    hit = any(k in sl for k in camera_kw)
                    if not hit and any(k in sl for k in crash_kw):
                        hit = any(t in sl for t in camera_tags)
                    if hit:
                        anomalies.append({"file": log_file, "line": line_no, "content": s})
        except Exception as e:
            anomalies.append({"file": log_file, "line": 0, "content": f"读取失败: {e}"})
    return anomalies


def print_test_summary(dev, stats, log_dir):
    s = stats
    print(f"\n{'='*60}")
    print(f"  [{dev}] 测试统计汇总报告")
    print(f"{'='*60}")
    print(f"  总轮数:         {s['total_rounds']}")
    print(f"  已执行轮数:     {s['executed_rounds']}")
    print(f"  ├─ 第1阶段(后置):   {s['phase1_rounds']}")
    print(f"  ├─ 第2阶段(前后):   {s['phase2_rounds']}")
    print(f"  └─ 第3阶段(前置):   {s['phase3_rounds']}")
    print(f"  未生成照片:   {s['no_photo']}")
    print(f"  拉取:       {s['pull_fail']}")
    print(f"    └ 重启/ADB失败: {s['adb_timeout']}")
    print(f"  拍摄照片总数:   {s['total_photos']}")
    if s['executed_rounds'] > 0:
        print(f"  成功率:         {s['success']/s['executed_rounds']*100:.1f}%")
    print(f"{'='*60}")
    missing = s.get('missing_photos', [])
    if missing:
        print(f"\n  [{dev}] 缺失照片记录 (共{len(missing)}轮):")
        print(f"  {'-'*56}")
        for m in missing:
            print(f"  第{m['round']:>4}轮  |  {m['time']}")
        print(f"{'='*60}")
    print(f"\n  [{dev}] 异常日志收集:")
    print(f"  {'-'*56}")
    anomalies = analyze_logs(log_dir, dev)
    if not anomalies:
        print("  未发现异常日志 ✓")
    else:
        print(f"  共发现 {len(anomalies)} 条异常日志:")
        for idx, a in enumerate(anomalies[:100], 1):
            print(f"  [{idx}] {a['file']}:{a['line']}  {a['content'][:200]}")
        if len(anomalies) > 100:
            print(f"  ... 还有 {len(anomalies)-100} 条未显示，请查看日志文件")
    print(f"\n{'='*60}\n")


def run_device_test(dev, phase1_rounds, phase2_rounds, phase3_rounds):
    camera_pkg, camera_act = detect_camera(dev)
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    output_dir = f"output_{dev}_{ts}"
    photo_dir, log_dir = os.path.join(output_dir, "photos"), os.path.join(output_dir, "logs")
    os.makedirs(photo_dir, exist_ok=True); os.makedirs(log_dir, exist_ok=True)
    clear_device(dev); handle_usb_mode(dev)
    logcat = LogcatCapture(dev, log_dir); logcat.start()
    total_rounds = phase1_rounds + phase2_rounds + phase3_rounds
    print(f"\n{'='*50}\n[{dev}] 测试开始 | 总轮数:{total_rounds} (P1:{phase1_rounds}/P2:{phase2_rounds}/P3:{phase3_rounds}) | 输出:{os.path.abspath(output_dir)}\n{'='*50}")

    phase1_end = phase1_rounds
    phase2_end = phase1_rounds + phase2_rounds

    stats = {'total_rounds': total_rounds, 'executed_rounds': 0,
             'success': 0, 'fail_total': 0, 'no_photo': 0,
             'pull_fail': 0, 'adb_timeout': 0, 'total_photos': 0,
             'missing_photos': [],
             'phase1_rounds': 0, 'phase2_rounds': 0, 'phase3_rounds': 0}
    try:
        for i in range(1, total_rounds + 1):
            print(f"\n[{dev}] --- 第{i}轮 ---")
            if i > 1:
                logcat.stop()
                if not reboot_phone(dev):
                    stats['adb_timeout'] += 1; stats['fail_total'] += 1
                    print(f"[{dev}] [跳过] 第{i}轮 ADB连接/重启失败"); continue
                logcat.start()
            stats['executed_rounds'] += 1
            time.sleep(PRE_SHOT_WAIT)

            if i <= phase1_end:
                print(f"[{dev}] 第1阶段: 后置拍照")
                stats['phase1_rounds'] += 1
                status, cnt = take_photo_phase1(i, dev, photo_dir, camera_pkg, camera_act)
            elif i <= phase2_end:
                print(f"[{dev}] 第2阶段: 后置→前置拍一张→切回后置拍一张")
                stats['phase2_rounds'] += 1
                status, cnt = take_photo_phase2(i, dev, photo_dir, camera_pkg, camera_act)
            else:
                print(f"[{dev}] 第3阶段: 切换前置拍照")
                stats['phase3_rounds'] += 1
                status, cnt = take_photo_phase3(i, dev, photo_dir, camera_pkg, camera_act)

            stats['total_photos'] += cnt
            if status == 'success': stats['success'] += 1
            elif status == 'no_photo':
                stats['no_photo'] += 1; stats['fail_total'] += 1
                stats['missing_photos'].append({'round': i, 'time': datetime.now().strftime('%Y-%m-%d %H:%M:%S')})
            elif status == 'pull_fail': stats['pull_fail'] += 1; stats['fail_total'] += 1
    except KeyboardInterrupt: print(f"\n[{dev}] [中断]")
    finally: logcat.stop()
    print_test_summary(dev, stats, log_dir)


def get_all_devices():
    r = adb("devices")
    return [l.split()[0] for l in (r or "").split("\n")[1:] if "device" in l and "unauthorized" not in l]


def main():
    devices = DEVICE_SERIALS or get_all_devices()
    if not devices:
        print("[错误] 未检测到ADB设备"); sys.exit(1)
    print(f"[信息] 检测到 {len(devices)} 台设备: {', '.join(devices)}")
    print(f"[信息] 测试配置: 第1阶段{PHASE1_ROUNDS}轮 | 第2阶段{PHASE2_ROUNDS}轮 | 第3阶段{PHASE3_ROUNDS}轮 | 总计{TOTAL_ROUNDS}轮")
    threads = [threading.Thread(target=run_device_test, args=(d, PHASE1_ROUNDS, PHASE2_ROUNDS, PHASE3_ROUNDS), daemon=True) for d in devices]
    for t in threads: t.start()
    try:
        for t in threads: t.join()
    except KeyboardInterrupt:
        print("\n[中断] 所有测试已停止")


if __name__ == "__main__":
    main()