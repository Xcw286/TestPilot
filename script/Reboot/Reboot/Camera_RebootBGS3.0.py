import subprocess, os, time, sys, threading, re
from datetime import datetime

# ============ 配置区域 ============
ADB_PATH = "adb"
DEVICE_SERIALS = ["N8SI2G0175"]
TOTAL_ROUNDS = 10
REBOOT_WAIT = 30
PRE_SHOT_WAIT = 5
BOOT_TIMEOUT = 120
PHONE_PHOTO_DIR = "/sdcard/DCIM/Camera"
CAMERA_CANDIDATES = ["com.motorola.camera5", "com.motorola.camera3", "com.motorola.camera"]
# ==================================


def adb(*args, timeout=30, dev=None):
    cmd = [ADB_PATH] + (['-s', dev] if dev else []) + list(args)
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return result.stdout.decode('utf-8', errors='ignore').strip() if result.stdout else None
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

    print(f"[{dev}] 清除手机照片和 logcat 缓存...")
    adb("shell", "rm", "-rf", PHONE_PHOTO_DIR, dev=dev)
    adb("shell", "mkdir", "-p", PHONE_PHOTO_DIR, dev=dev)
    adb("logcat", "-c", dev=dev)
    # 禁用锁屏，避免重启后需要 PIN/密码解锁
    adb("shell", "locksettings", "set-disabled", "true", dev=dev)
    print(f"[{dev}] 已禁用锁屏")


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
    """检测并点击USB模式选择弹窗中的File Transfer选项"""
    # 检查是否有USB相关通知（只取前2000字符避免输出太大）
    result = adb("shell", "dumpsys", "notification", dev=dev, timeout=5)
    has_usb = result and len(result) > 0 and ("USB" in result[:2000] or "usb" in result[:2000].lower())
    
    if not has_usb:
        print(f"[{dev}] 未检测到USB弹窗，跳过点击")
        return True
    
    print(f"[{dev}] 检测到USB弹窗，下拉通知栏...")
    # 下拉通知栏
    w, h = get_screen_size(dev)
    adb("shell", "input", "swipe", str(int(w/2)), "50", str(int(w/2)), str(int(h/3)), dev=dev)
    time.sleep(1)
    
    # 点击File Transfer选项
    x = int(w * 540 / 1080)   # 水平居中
    y = int(h * 1830 / 2352)  # 垂直位置（第一个选项）
    print(f"[{dev}] 点击File Transfer选项 ({x},{y})")
    adb("shell", "input", "tap", str(x), str(y), dev=dev)
    time.sleep(1)
    print(f"[{dev}] 已设置USB模式为文件传输")
    return True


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
    time.sleep(2); disable_smart_feed(dev)
    return True


def refresh_gallery(dev):
    """触发手机相册刷新，通过广播通知MediaScanner扫描相机目录"""
    result = adb("shell", "am", "broadcast",
                 "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
                 "-d", f"file://{PHONE_PHOTO_DIR}", dev=dev)
    if result:
        print(f"[{dev}] 已触发相册刷新（MediaScanner扫描{PHONE_PHOTO_DIR}）")
    else:
        print(f"[{dev}] 相册刷新广播发送失败")


def open_gallery(dev):
    """打开系统相册应用"""
    adb("shell", "am", "start", "-a", "android.intent.action.VIEW",
        "-d", f"content://media/internal/images/media", dev=dev)
    print(f"[{dev}] 已打开相册")


def pull_photos(dev, new_photos, round_num, photo_dir):
    os.makedirs(photo_dir, exist_ok=True)
    pulled = 0
    for name in new_photos:
        if not name.strip(): continue
        local_name = f"round_{round_num:04d}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{name}"
        local_path = os.path.join(photo_dir, local_name)
        result = adb("pull", f"{PHONE_PHOTO_DIR}/{name}", local_path, dev=dev)
        if result and "error" not in result.lower() and "failed" not in result.lower() \
                and os.path.exists(local_path) and os.path.getsize(local_path) > 0:
            print(f"[{dev}] [保存成功] 第{round_num}轮 -> {local_name} ({os.path.getsize(local_path)} bytes)")
            pulled += 1
        else:
            print(f"[{dev}] [保存成功] {name}")
    return pulled


def take_photo(round_num, dev, photo_dir, camera_pkg, camera_act):
    """拍照，返回 (status, photo_count): status为 success/no_photo/pull_fail"""
    old = get_photos(dev)
    w, h = get_screen_size(dev)
    adb("shell", "input", "keyevent", "KEYCODE_WAKEUP", dev=dev); time.sleep(1)
    # 打开相机，USB弹窗会在此时出现
    adb("shell", "am", "start", "-n", camera_act, dev=dev)
    print(f"[{dev}] 等待USB模式选择弹窗...")
    time.sleep(4)  # 等待3-5秒让USB弹窗出现
    handle_usb_mode(dev)  # 点击File Transfer
    # 等待相机重新获得焦点（重启后需要更长时间）
    print(f"[{dev}] 等待相机就绪...")
    time.sleep(5)
    # 检查相机是否在运行
    running = adb("shell", "pidof", camera_pkg, dev=dev, timeout=5)
    if not running:
        print(f"[{dev}] [警告] 相机未运行，重新打开...")
        adb("shell", "am", "start", "-n", camera_act, dev=dev)
        time.sleep(5)
    # 用音量键拍照
    print(f"[{dev}] 音量键拍照...")
    adb("shell", "input", "keyevent", "KEYCODE_VOLUME_UP", dev=dev)
    time.sleep(5)
    adb("shell", "am", "force-stop", camera_pkg, dev=dev)
    print(f"[{dev}] 等待20秒确保照片保存..."); time.sleep(20)
    new = get_photos(dev) - old
    if not new:
        print(f"[{dev}] 未检测到，再等10秒..."); time.sleep(10)
        new = get_photos(dev) - old
    if not new:
        print(f"[{dev}] [错误] 第{round_num}轮未检测到新照片"); return 'no_photo', 0
    print(f"[{dev}] 检测到{len(new)}张新照片: {', '.join(sorted(new))}")
    # 拉取前先打开相册，等待5秒确保照片完全写入
    print(f"[{dev}] 打开相册...")
    open_gallery(dev)
    print(f"[{dev}] 等待5秒确保照片写入完成...")
    time.sleep(5)
    pulled = pull_photos(dev, new, round_num, photo_dir)
    # 拍照完成后触发相册刷新，让手机相册立即识别新照片
    refresh_gallery(dev)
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
    print(f"  拍照成功:       {s['success']}")
    print(f"    ├ 未生成照片: {s['no_photo']}")
    print(f"    ├ 拉取:   {s['pull_fail']}")
    print(f"    └ 重启/ADB失败: {s['adb_timeout']}")
    print(f"  拍摄照片总数:   {s['total_photos']}")
    if s['executed_rounds'] > 0:
        print(f"  成功率:         {s['success']/s['executed_rounds']*100:.1f}%")
    print(f"{'='*60}")
    # 缺失照片详情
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
        print("  未发现异常日志 ")
    else:
        print(f"  共发现 {len(anomalies)} 条异常日志:")
        for idx, a in enumerate(anomalies[:100], 1):
            print(f"  [{idx}] {a['file']}:{a['line']}  {a['content'][:200]}")
        if len(anomalies) > 100:
            print(f"  ... 还有 {len(anomalies)-100} 条未显示，请查看日志文件")
    print(f"\n{'='*60}\n")


def run_device_test(dev, total_rounds):
    camera_pkg, camera_act = detect_camera(dev)
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    output_dir = f"output_{dev}_{ts}"
    photo_dir, log_dir = os.path.join(output_dir, "photos"), os.path.join(output_dir, "logs")
    os.makedirs(photo_dir, exist_ok=True); os.makedirs(log_dir, exist_ok=True)
    clear_device(dev); handle_usb_mode(dev)
    logcat = LogcatCapture(dev, log_dir); logcat.start()
    print(f"\n{'='*50}\n[{dev}] 测试开始 | 轮数:{total_rounds} | 输出:{os.path.abspath(output_dir)}\n{'='*50}")

    stats = {'total_rounds': total_rounds, 'executed_rounds': 0,
             'success': 0, 'fail_total': 0, 'no_photo': 0,
             'pull_fail': 0, 'adb_timeout': 0, 'total_photos': 0,
             'missing_photos': []}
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
            status, cnt = take_photo(i, dev, photo_dir, camera_pkg, camera_act)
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
    threads = [threading.Thread(target=run_device_test, args=(d, TOTAL_ROUNDS), daemon=True) for d in devices]
    for t in threads: t.start()
    try:
        for t in threads: t.join()
    except KeyboardInterrupt:
        print("\n[中断] 所有测试已停止")

if __name__ == "__main__":
    main()
