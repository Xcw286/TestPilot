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
    # 前后摄切换按钮 - 默认配置（基于1440x3168屏幕）
    "SWITCH_CAMERA": (0.791, 0.909),  # x=79.1%, y=90.9%
    # 模式切换按钮
    "MODE_SWITCH": (0.370, 0.909),  # x=37.0%, y=90.9%
    # 快门按钮
    "SHUTTER": (0.5, 0.909),  # x=50%, y=90.9%
    # 桌面相机图标
    "CAMERA_ICON": (0.86, 0.89),  # x=86%, y=89%
    # 变焦按钮（默认配置，会被DEVICE_COORDS_CONFIG覆盖）
    "ZOOM_1X": (0.5, 0.85),  # x=50%, y=85%
    "ZOOM_05X": (0.3, 0.85),  # x=30%, y=85%
    # 滤镜按钮（默认配置，会被DEVICE_COORDS_CONFIG覆盖）
    "FILTER_BUTTON": (0.877, 0.686),  # x=87.7%, y=68.6%
    # 滤镜滑条（默认配置，会被DEVICE_COORDS_CONFIG覆盖）
    "FILTER_SLIDER_START": (0.098, 0.678),  # x=9.8%, y=67.8%
    "FILTER_SLIDER_END": (0.721, 0.689),    # x=72.1%, y=68.9%
    # Timelapse按钮（默认配置，会被DEVICE_COORDS_CONFIG覆盖）
    "TIMELAPSE_BUTTON": (0.172, 0.553),  # x=17.2%, y=55.3%
    # Timelapse速度调节按钮（默认配置）
    "TIMELAPSE_SPEED_BUTTON": (0.885, 0.686),  # x=88.5%, y=68.6%
    # Timelapse速度选项（默认配置）
    "TIMELAPSE_8X": (0.311, 0.689),   # x=31.1%, y=68.9%
    "TIMELAPSE_16X": (0.549, 0.697),  # x=54.9%, y=69.7%
    "TIMELAPSE_32X": (0.770, 0.701),  # x=77.0%, y=70.1%
}

# 多设备坐标配置（按屏幕分辨率匹配）
# 格式: {分辨率: {坐标名称: (x百分比, y百分比)}}
DEVICE_COORDS_CONFIG = {
    "1440x3168": {
        "SWITCH_CAMERA": (0.813, 0.832),  # (1170, 2635)
    },
    "1224x2992": {
        "SWITCH_CAMERA": (1000/1224, 2700/2992),  # (1000, 2700)
        "SHUTTER": (720/1224, 2670/2992),  # (720, 2670)
    },
    "1272x2772": {
        # 前后置切换坐标
        # (1020, 2400) -> 比例: (1020/1272, 2400/2772)
        "SWITCH_CAMERA": (1020/1272, 2400/2772),  # (0.802, 0.866)
        # 变焦按钮坐标
        # 1x: (580, 1960) -> 比例: (580/1272, 1960/2772)
        "ZOOM_1X": (580/1272, 1960/2772),    # (0.456, 0.707)
        # 0.5x: (450, 1930) -> 比例: (450/1272, 1930/2772)
        "ZOOM_05X": (450/1272, 1930/2772),   # (0.354, 0.696)
    },
    "1220x2712": {
        # 变焦按钮坐标（基于用户提供的实际坐标）
        # 1x: (650, 1840) -> 比例: (650/1220, 1840/2712)
        # 0.5x: (510, 1860) -> 比例: (510/1220, 1860/2712)
        "ZOOM_1X": (650/1220, 1840/2712),    # (0.533, 0.678)
        "ZOOM_05X": (510/1220, 1860/2712),   # (0.418, 0.686)
        # 前后置切换坐标
        # (1000, 2360) -> 比例: (1000/1220, 2360/2712)
        "SWITCH_CAMERA": (1000/1220, 2360/2712),  # (0.820, 0.870)
        # 滤镜按钮坐标
        # (1070, 1860) -> 比例: (1070/1220, 1860/2712)
        "FILTER_BUTTON": (1070/1220, 1860/2712),  # (0.877, 0.686)
        # 滤镜调节滑条坐标区间
        # 起点: (120, 1840) -> 比例: (120/1220, 1840/2712)
        # 终点: (880, 1870) -> 比例: (880/1220, 1870/2712)
        "FILTER_SLIDER_START": (120/1220, 1840/2712),  # (0.098, 0.678)
        "FILTER_SLIDER_END": (880/1220, 1870/2712),    # (0.721, 0.689)
        # Timelapse按钮坐标（在More菜单中）
        # (210, 1500) -> 比例: (210/1220, 1500/2712)
        "TIMELAPSE_BUTTON": (210/1220, 1500/2712),  # (0.172, 0.553)
        # Timelapse速度调节按钮坐标
        # 功能按钮: (1080, 1860) -> 比例: (1080/1220, 1860/2712)
        "TIMELAPSE_SPEED_BUTTON": (1080/1220, 1860/2712),  # (0.885, 0.686)
        # 速度选项坐标（横条调节）
        # 8X: (380, 1870) -> 比例: (380/1220, 1870/2712)
        "TIMELAPSE_8X": (380/1220, 1870/2712),   # (0.311, 0.689)
        # 16X: (670, 1890) -> 比例: (670/1220, 1890/2712)
        "TIMELAPSE_16X": (670/1220, 1890/2712),  # (0.549, 0.697)
        # 32X: (940, 1900) -> 比例: (940/1220, 1900/2712)
        "TIMELAPSE_32X": (940/1220, 1900/2712),  # (0.770, 0.701)
    },
    "1080x2640": {
        # 前后置切换坐标
        # (880, 2370) -> 比例: (880/1080, 2370/2640)
        "SWITCH_CAMERA": (880/1080, 2370/2640),  # (0.815, 0.898)
    },
    "1216x2640": {
        # 前后置切换坐标
        # (985, 2400) -> 比例: (985/1216, 2400/2640)
        "SWITCH_CAMERA": (985/1216, 2400/2640),  # (0.810, 0.909)
    },
    "1080x2400": {
        # 前后置切换坐标
        # (880, 2080) -> 比例: (880/1080, 2080/2400)
        "SWITCH_CAMERA": (880/1080, 2080/2400),  # (0.815, 0.867)
    },
}


def get_device_coord(resolution, coord_name):
    """
    根据分辨率获取坐标比例（独立函数，无需类实例）
    :param resolution: 屏幕分辨率字符串，如 "1080x2640"
    :param coord_name: 坐标名称，如 "SWITCH_CAMERA"
    :return: (x比例, y比例)
    """
    if resolution in DEVICE_COORDS_CONFIG and coord_name in DEVICE_COORDS_CONFIG[resolution]:
        return DEVICE_COORDS_CONFIG[resolution][coord_name]
    return COORDS_CONFIG.get(coord_name, (0.5, 0.9))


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
        获取预设坐标的实际像素值（支持多设备分辨率适配）
        :param coord_name: COORDS_CONFIG 中的键名
        :return: (x, y) 实际像素坐标
        """
        if coord_name not in COORDS_CONFIG:
            raise ValueError(f"未知的坐标名称: {coord_name}，可用: {list(COORDS_CONFIG.keys())}")

        # 获取设备屏幕分辨率
        screen_info = self._screen_cache.get(device)
        if screen_info:
            resolution = f"{screen_info['width']}x{screen_info['height']}"
            print(f"[DEBUG] 当前设备分辨率: {resolution}")
            print(f"[DEBUG] 可用设备配置: {list(DEVICE_COORDS_CONFIG.keys())}")
            # 检查是否有针对该分辨率的特殊配置
            if resolution in DEVICE_COORDS_CONFIG:
                device_config = DEVICE_COORDS_CONFIG[resolution]
                print(f"[DEBUG] 当前设备可用坐标: {list(device_config.keys())}")
                if coord_name in device_config:
                    px, py = device_config[coord_name]
                    print(f"使用设备专用坐标 [{resolution}]: {coord_name} = ({px:.3f}, {py:.3f})")
                else:
                    px, py = COORDS_CONFIG[coord_name]
                    print(f"使用默认坐标: {coord_name} = ({px:.3f}, {py:.3f})")
            else:
                px, py = COORDS_CONFIG[coord_name]
                print(f"使用默认坐标: {coord_name} = ({px:.3f}, {py:.3f})")
        else:
            px, py = COORDS_CONFIG[coord_name]
            print(f"使用默认坐标: {coord_name} = ({px:.3f}, {py:.3f})")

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

    # ========== 相册操作方法 ==========
    
    def clear_gallery(self, device, media_type="all"):
        """
        清空相册中的媒体文件
        :param media_type: "photos", "videos", or "all"
        """
        print(f">>> 清空相册{media_type}...")
        paths = ["/sdcard/DCIM/Camera/", "/sdcard/DCIM/100ANDRO/", "/sdcard/Pictures/"]
        
        for path in paths:
            if media_type in ["photos", "all"]:
                self.adbcmd(device, f"shell rm -rf {path}*.jpg")
                self.adbcmd(device, f"shell rm -rf {path}*.jpeg")
                self.adbcmd(device, f"shell rm -rf {path}*.png")
            if media_type in ["videos", "all"]:
                self.adbcmd(device, f"shell rm -rf {path}*.mp4")
                self.adbcmd(device, f"shell rm -rf {path}*.mov")
                self.adbcmd(device, f"shell rm -rf {path}*.3gp")
        
        time.sleep(1)
        print(f"相册{media_type}已清空")

    def count_gallery(self, device, media_type="all"):
        """
        统计相册中的媒体文件数量（去重）
        :param media_type: "photos", "videos", or "all"
        :return: 文件数量
        """
        print(f">>> 统计相册{media_type}...")

        # 获取root权限并刷新媒体库
        self.adbcmd(device, "root")
        time.sleep(2)
        self.adbcmd(device, "shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file:///sdcard")
        time.sleep(2)

        found_files = set()
        paths = [
            "/sdcard/DCIM/Camera/",
            "/sdcard/DCIM/100ANDRO/",
            "/sdcard/Pictures/",
            "/sdcard/DCIM/OpenCamera/",
            "/sdcard/DCIM/",
            "/storage/emulated/0/DCIM/Camera/",
            "/storage/emulated/0/Pictures/",
            "/sdcard/"
        ]

        for path in paths:
            # 使用adb shell ls命令，不使用重定向
            all_files = self.adbcmd(device, f"shell ls {path}")
            if all_files and all_files.strip():
                # 过滤掉错误信息
                if "No such file or directory" not in all_files and "ls:" not in all_files:
                    file_list = [f for f in all_files.strip().split('\n') if f.strip()]
                    for filename in file_list:
                        lower_name = filename.lower()
                        is_photo = any(ext in lower_name for ext in ['.jpg', '.jpeg', '.png', '.dng'])
                        is_video = any(ext in lower_name for ext in ['.mp4', '.mov', '.3gp', '.mkv'])

                        if media_type == "photos" and is_photo:
                            found_files.add(filename)
                        elif media_type == "videos" and is_video:
                            found_files.add(filename)
                        elif media_type == "all" and (is_photo or is_video):
                            found_files.add(filename)

        count = len(found_files)
        print(f"  找到 {count} 个文件")
        return count

    # ========== 视频录制方法 ==========
    
    def switch_to_video_mode(self, device):
        """向左滑动切换到视频模式"""
        print(">>> Switch to Video Mode")
        swipe_start_x, swipe_y = self.get_coord_by_percent(device, 0.15, 0.88)
        swipe_end_x, _ = self.get_coord_by_percent(device, 0.85, 0.88)
        self.adbcmd(device, f"shell input swipe {swipe_start_x} {swipe_y} {swipe_end_x} {swipe_y} 300")
        time.sleep(2)

    def switch_to_portrait_mode(self, device):
        """向右滑动切换到人像模式（从Photo模式向右滑动）"""
        print(">>> Switch to Portrait Mode")
        swipe_start_x, swipe_y = self.get_coord_by_percent(device, 0.85, 0.88)
        swipe_end_x, _ = self.get_coord_by_percent(device, 0.15, 0.88)
        self.adbcmd(device, f"shell input swipe {swipe_start_x} {swipe_y} {swipe_end_x} {swipe_y} 300")
        time.sleep(2)

    def switch_to_photo_mode(self, device):
        """向左滑动切换到拍照模式（从其他模式向左滑动）"""
        print(">>> Switch to Photo Mode")
        swipe_start_x, swipe_y = self.get_coord_by_percent(device, 0.15, 0.88)
        swipe_end_x, _ = self.get_coord_by_percent(device, 0.85, 0.88)
        self.adbcmd(device, f"shell input swipe {swipe_start_x} {swipe_y} {swipe_end_x} {swipe_y} 300")
        time.sleep(2)

    def tap_zoom(self, device, zoom_level):
        """
        点击变焦按钮
        :param zoom_level: "1X" 或 "0.5X"
        """
        print(f">>> Tap Zoom {zoom_level}")
        if zoom_level == "1X":
            x, y = self.get_preset_coord(device, "ZOOM_1X")
        elif zoom_level == "0.5X":
            x, y = self.get_preset_coord(device, "ZOOM_05X")
        else:
            print(f"  Warning: Unknown zoom level {zoom_level}")
            return
        self.adbcmd(device, f"shell input tap {x} {y}")
        time.sleep(0.5)

    def switch_to_low_light_mode(self, device):
        """向左滑动切换到低光/夜景模式（从Photo模式向左滑动到最左边）"""
        print(">>> Switch to Low Light Mode")
        # 通常需要向左滑动多次才能到达夜景模式
        swipe_start_x, swipe_y = self.get_coord_by_percent(device, 0.15, 0.88)
        swipe_end_x, _ = self.get_coord_by_percent(device, 0.85, 0.88)
        # 滑动3次确保到达最左边的夜景模式
        for _ in range(3):
            self.adbcmd(device, f"shell input swipe {swipe_start_x} {swipe_y} {swipe_end_x} {swipe_y} 300")
            time.sleep(1)
        time.sleep(2)

    def switch_to_timelapse_mode(self, device):
        """切换到延时摄影模式（通过More菜单）"""
        print(">>> Switch to Timelapse Mode")
        # 向右滑动到最右边的"More"
        print("  Swipe to More...")
        swipe_start_x, swipe_y = self.get_coord_by_percent(device, 0.85, 0.88)
        swipe_end_x, _ = self.get_coord_by_percent(device, 0.15, 0.88)
        # 多次滑动确保到达最右边
        for _ in range(3):
            self.adbcmd(device, f"shell input swipe {swipe_start_x} {swipe_y} {swipe_end_x} {swipe_y} 300")
            time.sleep(1)
        time.sleep(2)

        # 点击 Timelapse 按钮
        print("  Click Timelapse button...")
        timelapse_x, timelapse_y = self.get_preset_coord(device, "TIMELAPSE_BUTTON")
        self.adbcmd(device, f"shell input tap {timelapse_x} {timelapse_y}")
        time.sleep(2)

    def set_timelapse_speed(self, device, speed="8X"):
        """
        设置延时摄影倍速
        :param speed: "4X", "8X", "16X", "32X"
        """
        print(f">>> Set Timelapse Speed to {speed}")

        # 1. 先点击速度调节按钮打开横条
        print("  Open speed selector...")
        speed_btn_x, speed_btn_y = self.get_preset_coord(device, "TIMELAPSE_SPEED_BUTTON")
        self.adbcmd(device, f"shell input tap {speed_btn_x} {speed_btn_y}")
        time.sleep(1)

        # 2. 点击对应速度坐标
        speed_coord_map = {
            "4X": "TIMELAPSE_8X",    # 如果没有4X，使用8X位置
            "8X": "TIMELAPSE_8X",
            "16X": "TIMELAPSE_16X",
            "32X": "TIMELAPSE_32X",
        }

        if speed in speed_coord_map:
            coord_name = speed_coord_map[speed]
            x, y = self.get_preset_coord(device, coord_name)
            print(f"  Select {speed} at ({x}, {y})")
            self.adbcmd(device, f"shell input tap {x} {y}")
            time.sleep(1)
        else:
            print(f"  Warning: Unknown speed {speed}, skipping")

    def open_filter_panel(self, device):
        """打开滤镜调节面板"""
        print(">>> Open Filter Panel")
        filter_x, filter_y = self.get_preset_coord(device, "FILTER_BUTTON")
        print(f"  Filter button at ({filter_x}, {filter_y})")
        self.adbcmd(device, f"shell input tap {filter_x} {filter_y}")
        time.sleep(1)

    def adjust_filter_intensity(self, device, intensity=0.5):
        """
        调节滤镜强度
        :param intensity: 0.0-1.0 之间的值，0.0为最小，1.0为最大
        """
        print(f">>> Adjust Filter Intensity to {intensity}")
        start_x, start_y = self.get_preset_coord(device, "FILTER_SLIDER_START")
        end_x, end_y = self.get_preset_coord(device, "FILTER_SLIDER_END")
        
        # 计算目标位置
        target_x = int(start_x + (end_x - start_x) * intensity)
        target_y = int(start_y + (end_y - start_y) * intensity)
        
        print(f"  Slider from ({start_x}, {start_y}) to ({target_x}, {target_y})")
        self.adbcmd(device, f"shell input swipe {start_x} {start_y} {target_x} {target_y} 300")
        time.sleep(1)

    def start_recording(self, device):
        """开始视频录制"""
        record_x, record_y = self.get_preset_coord(device, "SHUTTER")
        print(f">>> Start recording at ({record_x}, {record_y})")
        self.adbcmd(device, f"shell input tap {record_x} {record_y}")
        time.sleep(2)

    def stop_recording(self, device):
        """停止视频录制"""
        record_x, record_y = self.get_preset_coord(device, "SHUTTER")
        print(f">>> Stop recording at ({record_x}, {record_y})")
        self.adbcmd(device, f"shell input tap {record_x} {record_y}")
        time.sleep(2)

    def pause_recording(self, device):
        """暂停视频录制（暂停按钮在录制按钮对称位置）"""
        # 获取录制按钮坐标
        record_x, record_y = self.get_preset_coord(device, "SHUTTER")
        # 计算暂停按钮坐标（左侧对称位置）
        screen_right_x, _ = self.get_coord_by_percent(device, 1.0, 0.5)
        pause_x = screen_right_x - record_x
        pause_y = record_y
        print(f">>> Pause recording at ({pause_x}, {pause_y})")
        self.adbcmd(device, f"shell input tap {pause_x} {pause_y}")
        time.sleep(1)

    def resume_recording(self, device):
        """恢复视频录制（点击同一暂停按钮）"""
        record_x, record_y = self.get_preset_coord(device, "SHUTTER")
        screen_right_x, _ = self.get_coord_by_percent(device, 1.0, 0.5)
        pause_x = screen_right_x - record_x
        pause_y = record_y
        print(f">>> Resume recording at ({pause_x}, {pause_y})")
        self.adbcmd(device, f"shell input tap {pause_x} {pause_y}")
        time.sleep(1)

    def take_snapshot(self, device):
        """在视频录制时拍摄快照"""
        # 快照按钮位置与切换摄像头按钮相同
        snapshot_x, snapshot_y = self.get_preset_coord(device, "SWITCH_CAMERA")
        print(f">>> Take snapshot at ({snapshot_x}, {snapshot_y})")
        self.adbcmd(device, f"shell input tap {snapshot_x} {snapshot_y}")
        time.sleep(1)

    # ========== 图库操作方法 ==========
    
    def open_gallery(self, device):
        print(">>> Open Gallery")
        # 使用固定屏幕比例坐标
        gallery_x, gallery_y = self.get_coord_by_percent(device, 0.164, 0.863)
        print(f"  图库按钮坐标: ({gallery_x}, {gallery_y})")
        self.adbcmd(device, f"shell input tap {gallery_x} {gallery_y}")
        time.sleep(3)

    def play_video(self, device):
        """播放视频（点击屏幕中心）"""
        print(">>> Play video")
        play_x, play_y = self.get_coord_by_percent(device, 0.5, 0.5)
        self.adbcmd(device, f"shell input tap {play_x} {play_y}")
        time.sleep(2)

    def stop_video(self, device):
        """停止视频播放（点击屏幕中心）"""
        print(">>> Stop video")
        play_x, play_y = self.get_coord_by_percent(device, 0.5, 0.5)
        self.adbcmd(device, f"shell input tap {play_x} {play_y}")
        time.sleep(2)

    def return_to_camera(self, device):
        """返回相机应用"""
        print(">>> Return to Camera")
        self.adbcmd(device, "shell am start -a android.media.action.STILL_IMAGE_CAMERA")
        time.sleep(3)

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

    # ========== 通用测试流程方法 ==========

    def simple_test_init(self, test_name, rounds=500, media_type="photos", should_launch_camera=True, wait_time=3):
        """
        简化的测试初始化：一键完成设备检查、日志清理、相册清空
        :param test_name: 测试名称
        :param rounds: 测试轮数
        :param media_type: 媒体类型 ("photos", "videos", "all")
        :param should_launch_camera: 是否启动相机
        :param wait_time: 启动相机后的等待时间(秒)
        :return: (device, out_dir, log_path, initial_count)
        """
        # 检查设备
        device = self.check()
        if not device:
            print("No device connected!")
            return None, None, None, None
        
        # 清空日志
        log_clear(device)
        
        # 获取设备信息和输出目录
        device_info = self.get_device_info(device)
        date_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        stress_dir = os.path.dirname(os.path.abspath(__file__))
        out_dir = f"{stress_dir}/logs/{device_info['version']}_{device_info['serial']}_{date_str}"
        log_path = f"{out_dir}/{test_name}_logcat.txt"
        
        # 清空相册并统计初始数量
        self.clear_gallery(device, media_type)
        initial_count = self.count_gallery(device, media_type)
        
        # 启动logcat
        self.start_logcat(device, log_path)
        
        # 启动相机（可选）
        print(f">>> Test: {test_name}")
        print(f">>> Rounds: {rounds}")
        print(f">>> Initial {media_type}: {initial_count}")
        
        if should_launch_camera:
            launch_camera(device, wait_time)
            time.sleep(wait_time)
        
        return device, out_dir, log_path, initial_count

    def simple_test_finish(self, device, test_name, out_dir, expected_count, initial_count, media_type="photos", wait_after_stop=5, assert_on_fail=True):
        """
        简化的测试结束：一键完成停止logcat、验证结果、保存Excel、清理后台
        :param device: 设备
        :param test_name: 测试名称
        :param out_dir: 输出目录
        :param expected_count: 期望数量
        :param initial_count: 初始数量
        :param media_type: 媒体类型
        :param wait_after_stop: 停止相机后的等待时间(秒)
        :param assert_on_fail: 失败时是否抛出断言异常
        :return: True if pass, False if fail
        """
        # 停止logcat
        self.stop_logcat(device)
        
        # 退出相机
        self.kill_camera(device)
        
        # 等待媒体保存
        print(f">>> Waiting for media save ({wait_after_stop}s)...")
        time.sleep(wait_after_stop)
        
        # 统计结果
        final_count = self.count_gallery(device, media_type)
        actual_count = final_count - initial_count
        
        # 验证结果
        print(f"\n>>> Results:")
        print(f"  Expected: {expected_count}, Actual: {actual_count}")
        
        # 保存结果
        results = {
            f"{test_name}_Expected": expected_count,
            f"{test_name}_Actual": actual_count,
            f"{test_name}_Result": "PASS" if actual_count == expected_count else "FAIL"
        }
        save_excel(results, out_dir, f"{test_name}_results.xlsx", test_name)
        
        # 清理后台
        self.clear_all_background(device)
        
        if actual_count == expected_count:
            print(f"\nTest {test_name}: PASS")
            return True
        else:
            print(f"\nTest {test_name}: FAIL")
            if assert_on_fail:
                assert actual_count == expected_count, f"{media_type}数量不匹配！期望新增 {expected_count}，实际新增 {actual_count}"
            return False

    def simple_test_finish_multi(self, device, test_name, out_dir, expected_counts, initial_counts, media_types=["photos", "videos"]):
        """
        简化的测试结束（支持多种媒体类型）：一键完成停止logcat、验证结果、保存Excel、清理后台
        :param device: 设备
        :param test_name: 测试名称
        :param out_dir: 输出目录
        :param expected_counts: 期望数量列表，与media_types对应
        :param initial_counts: 初始数量列表，与media_types对应
        :param media_types: 媒体类型列表，如["photos", "videos"]
        :return: True if all pass, False if any fail
        """
        # 停止logcat
        self.stop_logcat(device)
        
        # 退出相机
        self.kill_camera(device)
        
        # 等待媒体保存
        print(">>> Waiting for media save...")
        time.sleep(5)
        
        # 统计结果
        results = {}
        all_pass = True
        
        for i, media_type in enumerate(media_types):
            expected_count = expected_counts[i]
            initial_count = initial_counts[i]
            final_count = self.count_gallery(device, media_type)
            actual_count = final_count - initial_count
            
            print(f"\n>>> {media_type}:")
            print(f"  Expected: {expected_count}, Actual: {actual_count}")
            
            results[f"{test_name}_{media_type}_Expected"] = expected_count
            results[f"{test_name}_{media_type}_Actual"] = actual_count
            results[f"{test_name}_{media_type}_Result"] = "PASS" if actual_count == expected_count else "FAIL"
            
            if actual_count != expected_count:
                all_pass = False
        
        # 保存结果
        save_excel(results, out_dir, f"{test_name}_results.xlsx", test_name)
        
        # 清理后台
        self.clear_all_background(device)
        
        if all_pass:
            print(f"\nTest {test_name}: PASS")
            return True
        else:
            print(f"\nTest {test_name}: FAIL")
            assert all_pass, f"测试失败！"
            return False

    def test_init(self, device, test_name, target_times):
        """
        测试初始化：检查设备、清空相册和日志、创建日志文件
        :return: (device, log_file_path)
        """
        if not device:
            print("No device connected!")
            return None, None
        
        # 获取stress目录路径，确保日志保存在stress文件夹下
        stress_dir = os.path.dirname(os.path.abspath(__file__))
        logs_dir = os.path.join(stress_dir, "logs")
        os.makedirs(logs_dir, exist_ok=True)
        
        log_file = os.path.join(logs_dir, f"{test_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
        
        print(f">>> Test: {test_name}")
        print(f">>> Target times: {target_times}")
        
        # 清空相册和日志
        self.clear_gallery(device, "all")
        log_clear(device)
        print(">>> Gallery and logs cleared")
        time.sleep(2)
        
        return device, log_file

    def test_finish(self, device, test_name, results_dict, log_file):
        """
        测试结束：保存Excel结果、停止logcat、退出相机、清除后台
        :param results_dict: 结果字典，如 {"Total_Photos": 10, "Total_Videos": 5}
        """
        # 获取stress目录路径
        stress_dir = os.path.dirname(os.path.abspath(__file__))
        logs_dir = os.path.join(stress_dir, "logs")
        os.makedirs(logs_dir, exist_ok=True)
        
        # 保存结果到Excel（保存在stress/logs目录下）
        save_excel(results_dict, logs_dir, f"{test_name}_results.xlsx", test_name)
        
        # 停止logcat
        self.stop_logcat(device)
        
        # 退出相机并清除后台
        self.kill_camera(device)
        self.clear_all_background(device)
        
        # 保存日志
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"Test completed. Result: PASS\n")
            for key, value in results_dict.items():
                f.write(f"  {key}: {value}\n")
        print(f">>> Log saved to {log_file}")

    def verify_media_count(self, device, media_type, expected_count, initial_count=0):
        """
        验证媒体文件数量
        :param media_type: "photos" or "videos"
        :param expected_count: 预期数量
        :param initial_count: 初始数量（用于增量计算）
        :return: 实际数量
        """
        final_count = self.count_gallery(device, media_type)
        actual_count = final_count - initial_count
        
        print(f"\n>>> 结果验证:")
        print(f"  初始: {initial_count}, 最终: {final_count}")
        print(f"  预期新增: {expected_count}, 实际新增: {actual_count}")
        
        assert actual_count == expected_count, f"{media_type}数量不匹配！期望新增 {expected_count}，实际新增 {actual_count}"
        print(f"   测试通过 - 数量匹配")
        
        return actual_count
