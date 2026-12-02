import sys
from datetime import datetime
import os
import random
import subprocess
import time
import re
import threading
import openpyxl

# 定义测试场景列表
TEST_SCENES = [
    "Front_AutoNV", "Front_LowLight", "Front_Flash", "Front_HDR", "Front_HightResolution",
    "Front_Portrait", "Rear_AutoNV", "Rear_LowLight", "Rear_DedicatedNV", "Rear_Flash",
    "Rear_HDR", "Rear_Wide_Auto_NV", "Rear_Ultra-Res", "Rear_ZoomfirstHDR", "Rear_Portrait",
    "Rear_SuperResolution", "Rear_WideHDR", "Rear_Wide"
]

COORDS_CONFIG = {
    # 前后摄切换按钮
    "SWITCH_CAMERA": (0.791, 0.909),  # x=79.1%, y=90.9%
    # 模式切换按钮
    "MODE_SWITCH": (0.370, 0.909),  # x=37.0%, y=90.9%
    # 快门按钮
    "SHUTTER": (0.5, 0.909),  # x=50%, y=90.9%
    # 桌面相机图标
    "CAMERA_ICON": (0.86, 0.89),  # x=86%, y=89%
}

# 保留旧版固定坐标（备用）
x2 = 650
x3 = 1050
x4 = 450
x5 = 650
y2 = 2600
y3 = 2600
y4 = 2400
y5 = 2900


# ========== 通用函数（无需类实例） ==========

def log_clear( device):
    """清除设备日志"""
    adbcmd(device, "shell logcat -c")

def launch_camera(device, wait_time=3):
    """启动相机"""
    adbcmd(device, "shell am start -a android.media.action.STILL_IMAGE_CAMERA")
    time.sleep(wait_time)


def extract_ms(log_path, tag):
    """从日志提取指定tag的数值"""
    values = []
    if not os.path.exists(log_path):
        print(f"警告：日志文件不存在 {log_path}")
        return values
    with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            m = re.search(rf'{tag}\s*:\s*(\d+)', line)
            if m:
                values.append(float(m.group(1)))
    return values


def save_excel(results, out_dir, filename="results.xlsx", sheet_name="Results", headers=None):
    """保存结果到Excel"""
    os.makedirs(out_dir, exist_ok=True)
    file_path = os.path.join(out_dir, filename)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name

    # 自定义表头
    if headers:
        ws.append(headers)
    else:
        ws.append(["Case", "Average Time (ms)"])

    # 写入数据
    for case, val in results.items():
        if isinstance(val, (list, tuple)):
            ws.append([case] + list(val))
        else:
            ws.append([case, round(val, 2)] if isinstance(val, float) else [case, val])

    wb.save(file_path)
    print(f"\nExcel 已生成：{file_path}")
    return file_path


def adbcmd(device, cmd):
    """执行adb命令"""
    try:
        result = subprocess.run(f"adb -s {device} {cmd}", shell=True, check=True, capture_output=True, text=True)
        return result.stdout.strip()
    except subprocess.CalledProcessError as e:
        print(f"Error executing command: {e}")
        return None


def create_summary_excel(all_results, out_dir):
    """创建汇总Excel，包含所有测试项目"""
    os.makedirs(out_dir, exist_ok=True)
    file_path = os.path.join(out_dir, "00_全部测试汇总.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "测试汇总"

    # 标题
    ws.append(["测试项目", "KPI编号", "测试值", "单位", "测试时间", "结果文件"])
    ws.append([])

    # 按测试类型分类写入
    for test_name, test_data in all_results.items():
        if not test_data:
            continue

        ws.append([test_name, "", "", "", "", ""])
        row_start = ws.max_row

        for item in test_data:
            ws.append([
                item.get("name", ""),
                item.get("kpi", ""),
                item.get("value", ""),
                item.get("unit", "ms"),
                item.get("time", ""),
                item.get("file", "")
            ])

        # 加粗标题行
        for cell in ws[row_start]:
            cell.font = openpyxl.styles.Font(bold=True)
        ws.append([])

    wb.save(file_path)
    print(f"\n【汇总报告】已生成：{file_path}")
    return file_path


# ========== 类定义 ==========

class wh_camera_kpi:
    def __init__(self):
        """初始化，缓存屏幕分辨率"""
        self._screen_cache = {}  # 缓存设备屏幕尺寸，避免重复获取

    def check(self):
        connected_devices = [i.split('\t')[0] for i in list(os.popen('adb devices')) if '\t' in i]
        if len(connected_devices) == 0:
            print("Please connect a device!")
            sys.exit(0)
        elif len(connected_devices) > 1:
            print("More than 1 device found, please indicate which device you want to test: " + str(connected_devices))
            device = input()
        else:
            device = connected_devices[0]
        self.adbcmd(device, "wait-for-device root")
        # 获取并缓存屏幕分辨率
        self._update_screen_cache(device)
        return device

    def _update_screen_cache(self, device):
        """更新屏幕分辨率缓存"""
        resolution = self.get_screen_resolution(device)
        if resolution:
            width, height, center_x, center_y, end_y = resolution
            self._screen_cache[device] = {
                'width': width,
                'height': height,
                'center_x': center_x,
                'center_y': center_y,
                'end_y': end_y
            }
            print(f"屏幕分辨率: {width}x{height}")
            # 打印切换按钮的计算坐标，方便验证
            sx, sy = self.get_preset_coord(device, "SWITCH_CAMERA")
            print(f"切换按钮坐标: ({sx}, {sy})")

    def get_screen_resolution(self, device):
        """获取屏幕尺寸"""
        resolution = self.adbcmd(device, 'shell wm size')
        match = re.search(r'(\d+)x(\d+)', resolution)
        if match:
            width = int(match.group(1))
            height = int(match.group(2))
            center_x = width // 2
            center_y = height // 2
            end_y = center_y - 500
            return width, height, center_x, center_y, end_y
        return None

    def get_coord_by_percent(self, device, percent_x, percent_y):
        """
        根据屏幕百分比获取实际坐标
        :param percent_x: x轴百分比 (0.0 ~ 1.0)
        :param percent_y: y轴百分比 (0.0 ~ 1.0)
        :return: (x, y) 实际像素坐标
        """
        if device not in self._screen_cache:
            self._update_screen_cache(device)

        screen = self._screen_cache.get(device)
        if not screen:
            # 如果获取失败，使用默认分辨率
            width, height = 1216, 2640
        else:
            width = screen['width']
            height = screen['height']

        x = int(width * percent_x)
        y = int(height * percent_y)
        return x, y

    def get_preset_coord(self, device, coord_name):
        """
        获取预设坐标的实际像素值
        :param coord_name: COORDS_CONFIG 中的键名
        :return: (x, y) 实际像素坐标
        """
        if coord_name not in COORDS_CONFIG:
            raise ValueError(f"未知的坐标名称: {coord_name}，可用: {list(COORDS_CONFIG.keys())}")

        px, py = COORDS_CONFIG[coord_name]
        x, y = self.get_coord_by_percent(device, px, py)
        return x, y

    def adbcmd(self, device, cmd):
        try:
            result = subprocess.run("adb -s {0} {1}".format(device, cmd), shell=True, check=True, capture_output=True,
                                    text=True)
            return result.stdout.strip()
        except subprocess.CalledProcessError as e:
            print(f"Error executing command !")
            print(e.stderr)
            return None

    def get_current_time(self):
        """获取当前时间用于
        """
        """获取当前时间用于日志"""
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def start_camera(self, device):
        """从桌面启动相机应用"""
        x, y = self.get_preset_coord(device, "CAMERA_ICON")
        print(f"Starting camera at ({x}, {y})...")
        self.adbcmd(device, f"shell input tap {x} {y}")

    def switch_camera(self, device):
        """
        切换前后摄相机（使用屏幕百分比自适应坐标）
        基于参考设备：1216x2640，切换按钮 (962, 2400)
        """
        x, y = self.get_preset_coord(device, "SWITCH_CAMERA")
        print(f"Switching camera at ({x}, {y})...")
        self.adbcmd(device, f"shell input tap {x} {y}")

    def switch_mode(self, device):
        """
        切换模式（使用屏幕百分比自适应坐标）
        """
        x, y = self.get_preset_coord(device, "MODE_SWITCH")
        print(f"Switching Mode at ({x}, {y})...")
        self.adbcmd(device, f"shell input tap {x} {y}")

    def switch_to_portrait(self, device):
        """
        切到人像模式（位于 Photo 右侧），支持点击或向右滑动
        """
        # 参考 Photo/Video 按钮所在的y坐标
        mode_y_percent = 0.773
        # Photo 按钮参考坐标（见 switch_mode.py）
        photo_x_percent = 0.674
        # Portrait 估计在 Photo 右侧，偏右的位置
        portrait_x_percent = 0.85

        # 先确保在 Photo 模式
        px, py = self.get_coord_by_percent(device, photo_x_percent, mode_y_percent)
        print(f"Ensure Photo mode at ({px}, {py})...")
        self.adbcmd(device, f"shell input tap {px} {py}")
        time.sleep(1.5)

        # 尝试直接点击人像
        tx, ty = self.get_coord_by_percent(device, portrait_x_percent, mode_y_percent)
        print(f"Try tap Portrait at ({tx}, {ty})...")
        self.adbcmd(device, f"shell input tap {tx} {ty}")
        time.sleep(2)

        # 再做一次向右滑动，确保切到人像
        sx1, sy = self.get_coord_by_percent(device, 0.60, mode_y_percent)
        sx2, _ = self.get_coord_by_percent(device, 0.86, mode_y_percent)
        print(f"Swipe right on mode bar: ({sx1},{sy}) -> ({sx2},{sy})")
        self.adbcmd(device, f"shell input swipe {sx1} {sy} {sx2} {sy}")
        time.sleep(2)

    def switch_flash_on(self, device, hint=None):
        if device not in self._screen_cache:
            self._update_screen_cache(device)
        width = self._screen_cache[device]['width']
        height = self._screen_cache[device]['height']
        def _to_percent(px, py):
            return px / width, py / height
        if hint and isinstance(hint, tuple):
            if len(hint) == 2 and isinstance(hint[0], tuple) and isinstance(hint[1], tuple):
                mxp, myp = _to_percent(hint[0][0], hint[0][1])
                oxp, oyp = _to_percent(hint[1][0], hint[1][1])
                mx, my = self.get_coord_by_percent(device, mxp, myp)
                print(f"Open flash menu at ({mx}, {my})...")
                self.adbcmd(device, f"shell input tap {mx} {my}")
                time.sleep(0.6)
                ox, oy = self.get_coord_by_percent(device, oxp, oyp)
                print(f"Select flash ON at ({ox}, {oy})...")
                self.adbcmd(device, f"shell input tap {ox} {oy}")
                time.sleep(1.0)
                return
            if len(hint) == 2 and isinstance(hint[0], tuple) and hint[1] is None:
                mxp, myp = _to_percent(hint[0][0], hint[0][1])
                mx, my = self.get_coord_by_percent(device, mxp, myp)
                print(f"Open flash menu at ({mx}, {my})...")
                self.adbcmd(device, f"shell input tap {mx} {my}")
                time.sleep(0.6)
                ox, oy = self.get_coord_by_percent(device, 0.50, myp)
                print(f"Select flash ON at ({ox}, {oy})...")
                self.adbcmd(device, f"shell input tap {ox} {oy}")
                time.sleep(1.0)
                return
            if len(hint) == 2 and isinstance(hint[0], (int, float)) and isinstance(hint[1], (int, float)):
                oxp, oyp = _to_percent(hint[0], hint[1])
                ox, oy = self.get_coord_by_percent(device, oxp, oyp)
                print(f"Select flash ON at ({ox}, {oy})...")
                self.adbcmd(device, f"shell input tap {ox} {oy}")
                time.sleep(1.0)
                return
        mx, my = self.get_coord_by_percent(device, 0.26, 0.095)
        print(f"Open flash menu at ({mx}, {my})...")
        self.adbcmd(device, f"shell input tap {mx} {my}")
        time.sleep(0.6)
        ox, oy = self.get_coord_by_percent(device, 0.49, 0.095)
        print(f"Select flash ON at ({ox}, {oy})...")
        self.adbcmd(device, f"shell input tap {ox} {oy}")
        time.sleep(1.0)
    def switch_to_rear_wide(self, device, hint=None):
        if device not in self._screen_cache:
            self._update_screen_cache(device)
        width = self._screen_cache[device]['width']
        height = self._screen_cache[device]['height']
        candidates = []
        if hint and isinstance(hint, tuple) and len(hint) == 2:
            hx, hy = hint
            if hx > 1 or hy > 1:
                hx = hx / width
                hy = hy / height
            base = (max(0.0, min(1.0, hx)), max(0.0, min(1.0, hy)))
            dxs = [-0.03, 0.0, 0.03]
            dys = [-0.015, 0.0, 0.015]
            for dx in dxs:
                for dy in dys:
                    candidates.append((max(0.0, min(1.0, base[0] + dx)), max(0.0, min(1.0, base[1] + dy))))
        else:
            candidates = [(0.395, 0.705), (0.43, 0.82), (0.37, 0.82), (0.49, 0.82)]
        for px, py in candidates:
            x, y = self.get_coord_by_percent(device, px, py)
            print(f"Try rear wide at ({x}, {y})...")
            self.adbcmd(device, f"shell input tap {x} {y}")
            time.sleep(0.8)
    def take_a_shot(self, device):
        """拍照"""
        print("Taking a shot...")
        self.adbcmd(device, "shell input keyevent KEYCODE_VOLUME_UP")

    def home(self, device):
        """返回桌面"""
        print("Back home...")
        self.adbcmd(device, "shell input keyevent 3")

    def kill_camera(self, device):
        """强制停止相机"""
        print("Killing camera process...")
        self.adbcmd(device, "shell am force-stop com.motorola.camera5")

    def clear_all_background(self, device):
        """强制停止相机 + 清理近期任务后台（兼容）"""
        print("\n>>> 清理后台应用...")
        # 1. 强制停止相机（包名级）
        self.kill_camera(device)
        # 2. 打开最近任务
        self.adbcmd(device, "shell input keyevent KEYCODE_APP_SWITCH")
        time.sleep(1)
        # 3. 连续上滑清空（可视化兼容）
        for _ in range(1):
            self.adbcmd(device, "shell input swipe 500 1200 500 200")
        time.sleep(1)
        self.adbcmd(device, "shell input keyevent KEYCODE_HOME")
        print("后台清理完成")

    def clear_gallery_photos(self, device):
        """清空相册中的照片"""
        print(">>> 清空相册照片...")
        self.adbcmd(device, "shell rm -rf /sdcard/DCIM/Camera/*")
        time.sleep(1)
        print("相册照片已清空")

    def get_device_info(self, device):
        """获取设备信息"""
        device_info = (
            subprocess.check_output(f'adb -s {device} shell getprop ro.build.description', shell=True)).decode(
            'utf-8').strip()
        version = device_info.split()[0] + "_" + device_info.split()[1] + "_" + device_info.split()[2]
        serial = subprocess.run(f"adb -s {device} get-serialno", shell=True, check=True, capture_output=True,
                                text=True).stdout.strip()
        info = {
            'version': version,
            'serial': serial
        }
        # 清理获取的值，替换可能存在的非法文件名字符
        for key in info:
            if info[key]:
                info[key] = re.sub(r'[\\/*?:"<>|]', '_', info[key].strip())
            else:
                info[key] = 'unknown'
        return info

    def start_logcat(self, device, log_file):
        print(f"Starting logcat, saving to {log_file}")
        # 自动创建日志目录
        log_dir = os.path.dirname(log_file)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        # 清空旧日志
        self.adbcmd(device, "logcat -c")
        logcat_process = subprocess.Popen(f"adb -s {device} logcat -v time > {log_file}", shell=True)
        return logcat_process

    def stop_logcat(self, device):
        print("Stopping logcat...")
        self.adbcmd(device, "root")
        self.adbcmd(device, "shell killall logcat")

    def run_test(self, scene, file):
        log_file = f"{file}/{scene}_logcat.txt"
        # 检测设备
        device = self.check()
        # 启动logcat抓取log
        logcat_process = self.start_logcat(device, log_file)
        # 打开相机（Front场景先冷启以提高确定性）
        if "Front" in scene:
            print("Cold start camera for Front scene...")
            self.kill_camera(device)
            time.sleep(1)
            self.start_camera(device)
            time.sleep(2)
            print("Switch to Front")
            self.switch_camera(device)
        else:
            self.start_camera(device)
        print(f"{scene} ：Camera started, wait 15s ...")
        time.sleep(15)  # 等待相机启动
        # 切到人像模式（如需）
        if "Portrait" in scene:
            print("Switch to Portrait mode...")
            self.switch_to_portrait(device)
            time.sleep(3)

        # 拍照
        for i in range(10):
            print(f"\n--- start {i + 1}/10 ---")
            self.take_a_shot(device)  # 拍照
            time.sleep(5)  # 拍照间隔时间

        # 最后一次拍照结束后，停止logcat抓取
        self.stop_logcat(logcat_process)
        # 最后一次拍照结束后，杀掉camera进程
        self.kill_camera(device)

        # 从日志中提取数据并计算平均值
        shot_to_shot = self.analyze_logcat(log_file, "SHOT_TO_SHOT_UI_O")
        total_capture_time = self.analyze_logcat(log_file, "TOTAL_CAPTURE_TIME_O")
        shot_to_shot_log = self.analyze_logcat(log_file, "SHOT_TO_SHOT_O")

        # 返回结果
        return {
            "Shot-to-Shot": shot_to_shot,
            "Total Capture Time": total_capture_time,
            "Shot-to-Shot Log": shot_to_shot_log
        }

    def analyze_logcat(self, log_file, keyword):
        print("\nAnalyzing logcat for collecting datas...")
        values = []
        try:
            with open(log_file, "r", encoding="utf-8", errors='ignore') as f:
                log_content = f.read()  # 读取整个日志文件内容
                # 使用正则表达式匹配关键词对应的值
                matches = re.findall(fr'{keyword}[:\s=]*(\d+)', log_content)
                if matches:
                    for match in matches:
                        value = float(match)
                        values.append(float(value))
                        print(f"Found data: {value}ms in line: {match.strip()}")

        except Exception as e:
            print(f"Error reading log file: {e}")
        if values:
            avg = sum(values) / len(values)
            print(f"\nAva datas {avg} ms")
            return avg
        return 0

    def write_excel(self, result, data_index, scene, file):
        # 创建一个Excel工作簿
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Test Results"

        # 写入表头
        sheet.append(["No", "Case", "Data"])

        # 将结果写入Excel
        if result["Shot-to-Shot"] is not None:
            sheet.append([data_index, f"{scene} / Shot-to-Shot", result["Shot-to-Shot"]])
        if result["Shot-to-Shot Log"] is not None:
            sheet.append([data_index, f"{scene} / Shot-to-Shot Log", result["Shot-to-Shot Log"]])
        if result["Total Capture Time"] is not None:
            sheet.append([data_index, f"{scene} / Total Capture Time", result["Total Capture Time"]])

        print(f"{scene} test completed, results have been written into Excel. ")

        # 保存Excel文件
        excel_file = f"{file}/camera_test_results.xlsx"
        workbook.save(excel_file)
        print(f"\nFinished! save to {excel_file}")
