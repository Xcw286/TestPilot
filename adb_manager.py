import subprocess
import os
import sys
import time
import ctypes
import ctypes.wintypes
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed


# Windows 短路径名 (8.3) 支持，解决非 ASCII 字符/空格路径问题
if sys.platform == "win32":
    _kernel32 = ctypes.windll.kernel32
    _kernel32.GetShortPathNameW.argtypes = [
        ctypes.wintypes.LPCWSTR, ctypes.wintypes.LPWSTR, ctypes.wintypes.DWORD
    ]
    _kernel32.GetShortPathNameW.restype = ctypes.wintypes.DWORD

    def _get_short_path(path: str) -> str:
        """获取 Windows 短路径名 (8.3)"""
        if not path:
            return path
        try:
            buf = ctypes.create_unicode_buffer(512)
            _kernel32.GetShortPathNameW(path, buf, 512)
            short = buf.value
            if short and short != path:
                return short
        except Exception:
            pass
        return path
else:
    def _get_short_path(path: str) -> str:
        return path


def _get_safe_adb_path(original_adb: str) -> str:
    """
    获取安全的 adb.exe 路径，避免非 ASCII 字符/空格导致 scrcpy CreateProcessW 失败。
    如果路径包含非 ASCII 字符或空格，复制到临时目录。
    """
    has_non_ascii = any(ord(c) > 127 for c in original_adb)
    has_space = ' ' in original_adb
    
    if not has_non_ascii and not has_space:
        return original_adb
    
    try:
        temp_dir = tempfile.mkdtemp(prefix="testpilot_adb_")
        temp_adb = os.path.join(temp_dir, "adb.exe")
        shutil.copy2(original_adb, temp_adb)
        return temp_adb
    except Exception:
        return original_adb


# 打包为无控制台窗口的 exe 时，隐藏 adb / scrcpy 等子进程弹出的黑色命令行窗口
# （统一拦截 subprocess.Popen 初始化，subprocess.run 内部也走 Popen，一处生效）
if sys.platform == "win32" and not getattr(subprocess.Popen, "_no_window_patched", False):
    _CREATE_NO_WINDOW = 0x08000000
    _orig_popen_init = subprocess.Popen.__init__

    def _popen_init_no_window(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | _CREATE_NO_WINDOW
        _orig_popen_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = _popen_init_no_window
    subprocess.Popen._no_window_patched = True


def _candidate_tools_dirs():
    """可能存放 Tools 的目录（兼容源码运行与 PyInstaller 打包）"""
    dirs = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            dirs.append(os.path.join(meipass, "Tools"))       # onefile 解压目录
        dirs.append(os.path.join(os.path.dirname(sys.executable), "Tools"))  # exe 同级目录
    dirs.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "Tools"))
    return dirs


def _find_tools_dir():
    for d in _candidate_tools_dirs():
        if os.path.isdir(d):
            return d
    return _candidate_tools_dirs()[-1]


# 项目根目录与工具目录（打包后自动指向解压/可执行目录）
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
TOOLS_DIR = _find_tools_dir()


class ADBManager:
    """封装 ADB 命令，支持多设备并行操作"""

    _scrcpy_path = None   # 缓存已定位的 scrcpy.exe 路径
    _adb_path = None      # 缓存已定位的 adb.exe 路径
    _fastboot_path = None # 缓存已定位的 fastboot.exe 路径

    @classmethod
    def _search_tools(cls, exe_name):
        """在所有候选 Tools 目录中递归查找指定可执行文件"""
        for base in _candidate_tools_dirs():
            if os.path.isdir(base):
                for root, _, files in os.walk(base):
                    if exe_name in files:
                        return os.path.join(root, exe_name)
        return None

    @classmethod
    def get_autoclicker_apk(cls):
        """在 Tools 目录中查找内置的连点器 APK，找不到返回 None"""
        for base in _candidate_tools_dirs():
            if os.path.isdir(base):
                for root, _, files in os.walk(base):
                    for f in files:
                        if f.lower().endswith(".apk"):
                            return os.path.join(root, f)
        return None

    @classmethod
    def get_adb_path(cls):
        """优先使用 Tools 目录自带的 adb.exe，找不到则退回 PATH 中的 adb"""
        if cls._adb_path and os.path.isfile(cls._adb_path):
            return cls._adb_path
        found = cls._search_tools("adb.exe")
        cls._adb_path = found if found else "adb"
        return cls._adb_path

    @classmethod
    def get_scrcpy_path(cls):
        """在 Tools 目录下递归查找自带的 scrcpy.exe，找不到则退回 PATH 中的 scrcpy"""
        if cls._scrcpy_path and os.path.isfile(cls._scrcpy_path):
            return cls._scrcpy_path
        found = cls._search_tools("scrcpy.exe")
        cls._scrcpy_path = found if found else "scrcpy"
        return cls._scrcpy_path

    @classmethod
    def list_devices(cls):
        """获取所有已连接设备  返回: [{'serial':..., 'state':..., 'model':..., 'build_name':...}, ...]"""
        try:
            result = subprocess.run(
                [cls.get_adb_path(), "devices", "-l"],
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace"
            )
            devices = []
            for line in result.stdout.strip().splitlines()[1:]:
                line = line.strip()
                if not line:
                    continue
                parts = line.split()
                if len(parts) >= 2:
                    serial = parts[0]
                    state = parts[1]
                    model = ""
                    for p in parts[2:]:
                        if p.startswith("model:"):
                            model = p.replace("model:", "").replace("_", " ")
                            break
                    devices.append({'serial': serial, 'state': state, 'model': model})
            # 并行获取所有在线设备的构建名（避免串行 adb 调用导致卡顿）
            online_devs = [d for d in devices if d['state'] == 'device']
            if online_devs:
                adb = cls.get_adb_path()
                def _fetch_build(dev):
                    try:
                        r = subprocess.run(
                            [adb, "-s", dev['serial'],
                             "shell", "getprop ro.build.display.id"],
                            capture_output=True, text=True, timeout=5,
                            encoding="utf-8", errors="replace"
                        )
                        bid = (r.stdout or "").strip()
                        dev['build_name'] = bid.split('_')[0] if bid else dev['model']
                    except Exception:
                        dev['build_name'] = dev['model']
                with ThreadPoolExecutor(max_workers=min(len(online_devs), 5)) as pool:
                    list(pool.map(_fetch_build, online_devs))
            for dev in devices:
                if dev['state'] != 'device':
                    dev['build_name'] = dev['model']
            return devices
        except Exception:
            return []

    @classmethod
    def run_command(cls, serial, command, timeout=15):
        """对指定设备执行 ADB shell 命令  返回: (success, output)"""
        try:
            cmd = [cls.get_adb_path(), "-s", serial, "shell", command]
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout,
                encoding="utf-8", errors="replace"
            )
            if result.returncode == 0:
                return True, result.stdout.strip()
            else:
                return False, result.stderr.strip() or "命令执行失败"
        except subprocess.TimeoutExpired:
            return False, "命令执行超时"
        except Exception as e:
            return False, str(e)

    @classmethod
    def grant_root(cls, serial):
        """
        对指定设备执行 adb root + adb remount 赋予 root 权限
        返回: (success, message)
        """
        adb = cls.get_adb_path()
        try:
            # adb root：重启 adbd 为 root 模式（生产版本设备会拒绝）
            result = subprocess.run(
                [adb, "-s", serial, "root"],
                capture_output=True, text=True, timeout=20,
                encoding="utf-8", errors="replace"
            )
            out = (result.stdout + result.stderr).strip()
            if "cannot run as root" in out or "adbd cannot" in out:
                return False, "设备不支持 root（生产版本）"

            # adb remount：重新挂载系统分区为可读写
            result = subprocess.run(
                [adb, "-s", serial, "remount"],
                capture_output=True, text=True, timeout=20,
                encoding="utf-8", errors="replace"
            )
            out = (result.stdout + result.stderr).strip()
            if result.returncode == 0 and "failed" not in out.lower():
                return True, "root + remount 成功"
            return False, out or "remount 失败"
        except subprocess.TimeoutExpired:
            return False, "命令执行超时"
        except Exception as e:
            return False, str(e)

    @classmethod
    def clear_logcat(cls, serial):
        """清空指定设备的 logcat 缓冲区"""
        try:
            cmd = [cls.get_adb_path(), "-s", serial, "logcat", "-c"]
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace"
            )
            return result.returncode == 0
        except Exception:
            return False

    @classmethod
    def start_logcat(cls, serial, filter_tag="", filter_level=""):
        """
        启动 logcat 进程，返回 Popen 对象
        :param serial: 设备序列号
        :param filter_tag: 标签过滤 (如 "System.out:V")
        :param filter_level: 级别过滤 (如 "W")
        """
        cmd = [cls.get_adb_path(), "-s", serial, "logcat", "-v", "threadtime"]
        if filter_tag:
            cmd.extend(["-s", filter_tag])
        if filter_level:
            cmd.append(f"{filter_level}:*")
        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace",
                bufsize=0  # 无缓冲，确保实时输出
            )
            return proc
        except Exception:
            return None

    @classmethod
    def get_device_time(cls, serial):
        """
        获取设备当前时间（epoch 秒数）
        通过重定向到文件读取，避免 Windows 管道死锁
        :return: (success, epoch_seconds)
        """
        import tempfile
        adb = cls.get_adb_path()
        out_fd, out_path = tempfile.mkstemp(suffix=".txt", prefix="adb_time_")
        os.close(out_fd)
        fd, bat_path = tempfile.mkstemp(suffix=".bat", prefix="adb_time_")
        bat_content = f'@echo off\n"{adb}" -s {serial} shell date +%s > "{out_path}"\n'
        os.write(fd, bat_content.encode("utf-8"))
        os.close(fd)
        proc = None
        try:
            proc = subprocess.Popen(
                ["cmd.exe", "/c", bat_path]
            )
            proc.wait(timeout=10)
            if os.path.isfile(out_path) and os.path.getsize(out_path) > 0:
                with open(out_path, "r", encoding="utf-8", errors="replace") as f:
                    epoch_str = f.read().strip()
                if epoch_str.isdigit():
                    return True, int(epoch_str)
            return False, "Device time query failed"
        except subprocess.TimeoutExpired:
            if proc:
                try:
                    proc.kill()
                except Exception:
                    pass
            return False, "Device time query timeout"
        except Exception as e:
            if proc:
                try:
                    proc.kill()
                except Exception:
                    pass
            return False, str(e)
        finally:
            for p in (bat_path, out_path):
                try:
                    os.remove(p)
                except Exception:
                    pass

    @classmethod
    def dump_logcat_from_time(cls, serial, since_time, filter_tag="", filter_level=""):
        """
        从指定时间点 dump logcat，输出重定向到文件后读取
        与 bash 中: adb logcat -d -v threadtime -t "MM-DD HH:MM:SS.000" > log.txt 完全一致
        :param serial: 设备序列号
        :param since_time: 起始时间，格式 "MM-DD HH:MM:SS.000"
        :param filter_tag: 标签过滤
        :param filter_level: 级别过滤
        :return: (success, output_or_filepath)
        """
        import tempfile
        adb = cls.get_adb_path()

        # adb 命令（与用户在 CMD 中输入完全一致）
        adb_cmd = f'"{adb}" -s {serial} logcat -d -v threadtime -t "{since_time}"'
        if filter_tag:
            adb_cmd += f' -s {filter_tag}'
        if filter_level:
            adb_cmd += f' {filter_level}:*'

        # 输出重定向到临时文件，避免管道死锁
        out_fd, out_path = tempfile.mkstemp(suffix=".txt", prefix="adb_logcat_")
        os.close(out_fd)

        # 写入 .bat 文件：adb ... > out.txt
        bat_content = f'@echo off\n{adb_cmd} > "{out_path}"\n'
        fd, bat_path = tempfile.mkstemp(suffix=".bat", prefix="adb_logcat_")
        os.write(fd, bat_content.encode("utf-8"))
        os.close(fd)

        proc = None
        try:
            proc = subprocess.Popen(
                ["cmd.exe", "/c", bat_path]
            )
            proc.wait(timeout=30)

            # 读取重定向输出的文件
            if os.path.isfile(out_path) and os.path.getsize(out_path) > 0:
                with open(out_path, "r", encoding="utf-8", errors="replace") as f:
                    output = f.read().strip()
                return True, output
            else:
                return False, "Logcat dump returned empty (file)"
        except subprocess.TimeoutExpired:
            if proc:
                try:
                    proc.kill()
                except Exception:
                    pass
            return False, "Logcat dump timeout"
        except Exception as e:
            if proc:
                try:
                    proc.kill()
                except Exception:
                    pass
            return False, str(e)
        finally:
            for p in (bat_path, out_path):
                try:
                    os.remove(p)
                except Exception:
                    pass

    @classmethod
    def start_monkey(cls, serial, package, throttle=200, seed=100000,
                     count=40000, extra_args=None):
        """启动 monkey 压力测试进程，返回 Popen 对象（流式输出）
        对应命令: adb -s <serial> shell monkey -v --throttle <t> -s <seed>
                     --ignore-security-exceptions -p <package> <count>"""
        cmd = [cls.get_adb_path(), "-s", serial, "shell", "monkey",
               "-v", "--throttle", str(throttle), "-s", str(seed),
               "--ignore-security-exceptions"]
        if extra_args:
            cmd.extend(extra_args)
        cmd.extend(["-p", package, str(count)])
        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                bufsize=1  # 行缓冲
            )
            return proc
        except Exception:
            return None

    @classmethod
    def stop_monkey(cls, serial):
        """终止设备上正在运行的 monkey 进程（多层保障）"""
        adb = cls.get_adb_path()
        killed = False
        # 方法1: pkill
        try:
            subprocess.run(
                [adb, "-s", serial, "shell", "pkill", "-9", "-f",
                 "com.android.commands.monkey"],
                capture_output=True, text=True, timeout=5,
                encoding="utf-8", errors="replace"
            )
            killed = True
        except Exception:
            pass
        # 方法2: 通过 pidof 获取 PID 后 kill -9
        try:
            r = subprocess.run(
                [adb, "-s", serial, "shell", "pidof", "com.android.commands.monkey"],
                capture_output=True, text=True, timeout=5,
                encoding="utf-8", errors="replace"
            )
            pids = r.stdout.strip().split()
            for pid in pids:
                if pid.isdigit():
                    subprocess.run(
                        [adb, "-s", serial, "shell", "kill", "-9", pid],
                        capture_output=True, text=True, timeout=5,
                        encoding="utf-8", errors="replace"
                    )
                    killed = True
        except Exception:
            pass
        # 方法3: killall（某些设备支持）
        try:
            subprocess.run(
                [adb, "-s", serial, "shell", "killall", "-9", "monkey"],
                capture_output=True, text=True, timeout=5,
                encoding="utf-8", errors="replace"
            )
        except Exception:
            pass
        return killed

    @classmethod
    def screenshot(cls, serial, save_path):
        """截取设备屏幕并保存到本地文件"""
        adb = cls.get_adb_path()
        remote_tmp = "/sdcard/screencap_tmp.png"
        try:
            # 1) 在设备上截图保存到临时路径
            r1 = subprocess.run(
                [adb, "-s", serial, "shell", "screencap", "-p", remote_tmp],
                capture_output=True, text=True, timeout=15,
                encoding="utf-8", errors="replace"
            )
            # 2) 拉取到本地（adb pull 传输 PNG 二进制无损）
            r2 = subprocess.run(
                [adb, "-s", serial, "pull", remote_tmp, save_path],
                capture_output=True, text=True, timeout=15,
                encoding="utf-8", errors="replace"
            )
            # 3) 清理设备上的临时文件
            subprocess.run(
                [adb, "-s", serial, "shell", "rm", remote_tmp],
                capture_output=True, text=True, timeout=5,
                encoding="utf-8", errors="replace"
            )
            if r2.returncode == 0 and os.path.isfile(save_path):
                return True, save_path
            return False, r2.stdout.strip() or r2.stderr.strip() or "截图失败"
        except Exception as e:
            return False, str(e)

    @classmethod
    def start_screenrecord(cls, serial, max_time=180):
        """启动设备屏幕录制，返回 subprocess.Popen 供后续停止。"""
        adb = cls.get_adb_path()
        remote_path = "/sdcard/testpilot_record.mp4"
        try:
            proc = subprocess.Popen(
                [adb, "-s", serial, "shell", "screenrecord",
                 "--time-limit", str(max_time), remote_path],
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
            return True, proc, remote_path
        except Exception as e:
            return False, str(e), None

    @classmethod
    def stop_screenrecord(cls, serial, proc, remote_path, save_path):
        """停止屏幕录制、拉取文件到本地并清理设备临时文件。"""
        adb = cls.get_adb_path()
        try:
            # 1) 终止 screenrecord 进程（设备端会正常结束录制并写入文件）
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
            # 2) 等待设备写入完成
            time.sleep(1)
            # 3) 拉取录制文件到本地
            r = subprocess.run(
                [adb, "-s", serial, "pull", remote_path, save_path],
                capture_output=True, text=True, timeout=30,
                encoding="utf-8", errors="replace"
            )
            # 4) 清理设备端临时文件
            subprocess.run(
                [adb, "-s", serial, "shell", "rm", remote_path],
                capture_output=True, text=True, timeout=5,
                encoding="utf-8", errors="replace"
            )
            if r.returncode == 0 and os.path.isfile(save_path):
                return True, save_path
            return False, r.stdout.strip() or r.stderr.strip() or "录屏文件拉取失败"
        except Exception as e:
            return False, str(e)

    @classmethod
    def install_apk(cls, serial, apk_path, flags=None):
        """安装 APK，flags 为标志列表如 ['-r', '-g', '-d']"""
        try:
            cmd = [cls.get_adb_path(), "-s", serial, "install"]
            if flags:
                cmd.extend(flags)
            cmd.append(apk_path)
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=120,
                encoding="utf-8", errors="replace"
            )
            output = result.stdout.strip()
            if "Success" in output:
                return True, "安装成功"
            return False, output or result.stderr.strip() or "安装失败"
        except subprocess.TimeoutExpired:
            return False, "安装超时（超过120秒）"
        except Exception as e:
            return False, str(e)

    @classmethod
    def list_files(cls, serial, path="/sdcard"):
        """列出设备目录内容，返回 [(name, is_dir, size, date)]"""
        try:
            cmd = [cls.get_adb_path(), "-s", serial, "shell", f"ls -la '{path}'"]
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=15,
                encoding="utf-8", errors="replace"
            )
            if result.returncode != 0:
                return False, result.stderr.strip() or "无法访问目录"

            lines = result.stdout.strip().splitlines()
            files = []

            for line in lines:
                if not line or line.startswith("total"):
                    continue
                parts = line.split()
                if len(parts) < 5:
                    continue

                perms = parts[0]
                if not any(c in perms for c in ('r', 'w', 'x', '-')):
                    continue
                if len(perms) < 6:
                    continue

                is_dir = perms.startswith("d") or perms.startswith("l")

                has_selinux = len(parts) > 5 and parts[1].startswith("u:")
                if has_selinux:
                    size_idx, date_idx, name_idx = 4, 5, 7
                else:
                    size_idx, date_idx, name_idx = 4, 5, 7

                if len(parts) > name_idx:
                    size = parts[size_idx]
                    date_str = parts[date_idx]
                    if date_idx + 1 < name_idx:
                        date_str += " " + parts[date_idx + 1]
                    name = " ".join(parts[name_idx:])
                    if " -> " in name:
                        name = name.split(" -> ")[0]
                    if name in (".", ".."):
                        continue
                    files.append((name, is_dir, size, date_str))
                elif len(parts) > size_idx + 1:
                    name = " ".join(parts[size_idx + 1:])
                    if " -> " in name:
                        name = name.split(" -> ")[0]
                    if name in (".", ".."):
                        continue
                    files.append((name, is_dir, parts[size_idx], ""))

            return True, files
        except Exception as e:
            return False, str(e)

    @classmethod
    def pull_file(cls, serial, remote_path, local_path):
        """从设备拉取文件"""
        try:
            cmd = [cls.get_adb_path(), "-s", serial, "pull", remote_path, local_path]
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=60,
                encoding="utf-8", errors="replace"
            )
            return result.returncode == 0, result.stdout.strip() or result.stderr.strip()
        except Exception as e:
            return False, str(e)

    @classmethod
    def push_file(cls, serial, local_path, remote_path):
        """推送文件到设备"""
        try:
            cmd = [cls.get_adb_path(), "-s", serial, "push", local_path, remote_path]
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=60,
                encoding="utf-8", errors="replace"
            )
            return result.returncode == 0, result.stdout.strip() or result.stderr.strip()
        except Exception as e:
            return False, str(e)

    @classmethod
    def get_system_info(cls, serial):
        """读取设备综合系统信息，返回 [(section_key, [(field_key, value)])]
        使用线程池并行执行所有 ADB 命令，大幅缩短查询时间。
        section_key 和 field_key 都是 lang.py 中的翻译 key。"""
        info_sections = [
            ("sys.sec.basic_model", [
                ("sys.f.brand", "getprop ro.product.brand"),
                ("sys.f.model", "getprop ro.product.model"),
                ("sys.f.device_name", "getprop ro.product.device"),
                ("sys.f.serial", "getprop ro.serialno"),
            ]),
            ("sys.sec.os_version", [
                ("sys.f.android_ver", "getprop ro.build.version.release"),
                ("sys.f.api_level", "getprop ro.build.version.sdk"),
                ("sys.f.build_id", "getprop ro.build.display.id"),
                ("sys.f.security_patch", "getprop ro.build.version.security_patch"),
                ("sys.f.kernel", "uname -r"),
            ]),
            ("sys.sec.hardware", [
                ("sys.f.hw_ver", "getprop ro.vendor.hw.revision"),
                ("sys.f.cpu", "getprop ro.product.cpu.abi"),
                ("sys.f.memory", "cat /proc/meminfo | head -1"),
            ]),
            ("sys.sec.storage", [
                ("sys.f.storage_cap", "df /data | tail -1 | head -1"),
            ]),
            ("sys.sec.network", [
                ("sys.f.ip", "ip route | grep wlan0 | awk '{print $9}'"),
                ("sys.f.mac", "cat /sys/class/net/wlan0/address"),
            ]),
            ("sys.sec.battery", [
                ("sys.f.battery", "dumpsys battery | grep level | head -1"),
                ("sys.f.charge", "dumpsys battery | grep status | head -1"),
                ("sys.f.temp", "dumpsys battery | grep temperature | head -1"),
            ]),
        ]
        # 收集所有命令并行执行
        all_commands = []
        for section_name, commands in info_sections:
            for key, cmd in commands:
                all_commands.append((section_name, key, cmd))
        results = {}
        with ThreadPoolExecutor(max_workers=min(len(all_commands), 8)) as pool:
            futures = {
                pool.submit(cls.run_command, serial, cmd): (section_name, key)
                for section_name, key, cmd in all_commands
            }
            for future in as_completed(futures):
                section_name, key = futures[future]
                try:
                    ok, val = future.result()
                except Exception:
                    ok, val = False, ""
                results[(section_name, key)] = val if ok else "N/A"
        # 按原顺序组装结果
        result = []
        for section_name, commands in info_sections:
            section_data = [(key, results.get((section_name, key), "N/A"))
                           for key, _ in commands]
            result.append((section_name, section_data))
        return result

    # ────────────── Fastboot / 刷机相关 ──────────────

    @staticmethod
    def get_fastboot_path():
        """优先使用 Tools 目录自带的 fastboot.exe，找不到则退回 PATH 中的 fastboot"""
        if ADBManager._fastboot_path and os.path.isfile(ADBManager._fastboot_path):
            return ADBManager._fastboot_path
        found = ADBManager._search_tools("fastboot.exe")
        ADBManager._fastboot_path = found if found else "fastboot"
        return ADBManager._fastboot_path

    @classmethod
    def reboot_bootloader(cls, serial):
        """重启指定设备到 bootloader (fastboot) 模式"""
        try:
            cmd = [cls.get_adb_path(), "-s", serial, "reboot", "bootloader"]
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=15,
                encoding="utf-8", errors="replace"
            )
            return result.returncode == 0, result.stderr.strip() or "OK"
        except Exception as e:
            return False, str(e)

    @classmethod
    def fastboot_devices(cls):
        """获取 fastboot 模式下的设备序列号列表"""
        try:
            result = subprocess.run(
                [cls.get_fastboot_path(), "devices"],
                capture_output=True, text=True, timeout=10,
                encoding="utf-8", errors="replace"
            )
            serials = []
            for line in result.stdout.strip().splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[1] == "fastboot":
                    serials.append(parts[0])
            return serials
        except Exception:
            return []

    @classmethod
    def wait_for_fastboot(cls, serial, timeout=120):
        """等待指定设备进入 fastboot 模式"""
        import time
        deadline = time.time() + timeout
        while time.time() < deadline:
            if serial in cls.fastboot_devices():
                return True
            time.sleep(2)
        return False

    @classmethod
    def fastboot_command(cls, serial, args, timeout=300, on_process=None):
        """对指定设备执行 fastboot 命令，如 ['-w'] 或 ['erase', 'frp']
        多台设备时必须通过 -s 指定序列号
        :param on_process: 可选回调，接收 Popen 对象，用于外部跟踪/终止进程"""
        try:
            cmd = [cls.get_fastboot_path(), "-s", serial] + list(args)
            # 隐藏 fastboot.exe 的控制台窗口
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0  # SW_HIDE
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace",
                startupinfo=startupinfo
            )
            if on_process:
                on_process(proc)
            stdout, stderr = proc.communicate(timeout=timeout)
            output = (stdout or "") + (stderr or "")
            return proc.returncode == 0, output.strip()
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except Exception:
                pass
            return False, "fastboot 命令执行超时"
        except Exception as e:
            return False, str(e)

    @classmethod
    def run_flashall(cls, serial, firmware_dir, extra_args, on_line=None, on_process=None, timeout=1800):
        """在固件目录下执行 flashall.bat
        通过 VBScript wscript.exe 执行，确保 flashall.bat 及其子进程
        （fastboot.exe 等）都不会弹出 CMD 窗口。
        关键：将序列号通过 /d 参数传递给 flashall.bat，
        使其走单设备路径，避免 flashall.bat 内部 start cmd /k 创建多个窗口。
        同时通过 < NUL 抑制 flashall.bat 末尾的 PAUSE 命令。
        通过将输出重定向到临时日志文件来捕获 flashall.bat 的执行输出。
        :param on_line: 可选回调，每读到一行输出时调用
        :param on_process: 可选回调，接收 Popen 对象，用于外部跟踪/终止进程"""
        bat = os.path.join(firmware_dir, "flashall.bat")
        if not os.path.isfile(bat):
            return False, "固件目录中未找到 flashall.bat"
        # 临时文件路径（包含序列号，避免多设备并行时文件冲突）
        suffix = f"_{serial}"
        wrapper_bat = os.path.join(firmware_dir, f"_wh_wrapper_flash{suffix}.bat")
        wrapper_vbs = os.path.join(firmware_dir, f"_wh_wrapper_flash{suffix}.vbs")
        log_file = os.path.join(firmware_dir, f"_wh_flash_log{suffix}.txt")
        try:
            # 构建 flashall.bat 命令行参数
            # 关键：追加 /d {serial}，让 flashall.bat 只刷指定设备，
            # 避免其内部 start cmd /k 创建多个可见 CMD 窗口
            bat_args = list(extra_args) + ["/d", serial]
            args_str = " ".join(bat_args)
            # < NUL 抑制 flashall.bat 末尾的 PAUSE 命令
            # > log_file 2>&1 将输出重定向到临时日志文件
            with open(wrapper_bat, "w", encoding="utf-8") as f:
                f.write("@echo off\n")
                f.write(f'"{bat}" {args_str} < NUL > "{log_file}" 2>&1\n')

            # 写入临时 VBScript：通过 wscript.exe 运行批处理，不分配控制台窗口
            with open(wrapper_vbs, "w", encoding="utf-8") as f:
                f.write('Set shell = CreateObject("WScript.Shell")\n')
                f.write(f'shell.CurrentDirectory = "{firmware_dir}"\n')
                # VBScript 中 "" 表示字符串内的双引号（0=隐藏窗口，True=等待完成）
                bat_escaped = wrapper_bat.replace('"', '""')
                f.write('shell.Run "cmd.exe /c ""' + bat_escaped + '""", 0, True\n')

            cmd = ["wscript.exe", wrapper_vbs]
            if on_line:
                on_line(f"> {bat} {args_str}")

            # 创建 Job Object 兜底（防止极少数场景下仍有窗口泄漏）
            job_handle = cls._create_hidden_job()

            # 创建挂起的进程，确保在加入 Job 前不执行
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0  # SW_HIDE

            proc = subprocess.Popen(
                cmd, cwd=firmware_dir,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW | 0x00000004,  # CREATE_SUSPENDED
                startupinfo=startupinfo
            )

            # 将进程加入 Job Object
            if job_handle:
                cls._assign_process_to_job(job_handle, proc.handle)

            # 恢复主线程执行
            cls._resume_main_thread_by_pid(proc.pid)

            if on_process:
                on_process(proc)

            # 读取日志文件获取 flashall.bat 的输出
            # 通过轮询日志文件实现逐行输出
            import time
            all_lines = []
            last_pos = 0
            while proc.poll() is None:
                try:
                    if os.path.isfile(log_file):
                        with open(log_file, "r", encoding="utf-8", errors="replace") as lf:
                            lf.seek(last_pos)
                            new_data = lf.read()
                            if new_data:
                                last_pos = lf.tell()
                                for line in new_data.splitlines():
                                    if line and line not in all_lines:
                                        all_lines.append(line)
                                        if on_line:
                                            on_line(line)
                except Exception:
                    pass
                time.sleep(0.5)

            # 进程结束后，读取剩余的输出
            try:
                if os.path.isfile(log_file):
                    with open(log_file, "r", encoding="utf-8", errors="replace") as lf:
                        lf.seek(last_pos)
                        remaining = lf.read()
                        for line in remaining.splitlines():
                            if line and line not in all_lines:
                                all_lines.append(line)
                                if on_line:
                                    on_line(line)
            except Exception:
                pass

            proc.wait(timeout=timeout)
            # 关闭 Job Object
            if job_handle:
                cls._close_handle(job_handle)
            if proc.returncode != 0:
                output = "\n".join(all_lines[-30:])
                return False, output or f"flashall.bat 执行失败 (code={proc.returncode})"
            return True, "\n".join(all_lines[-30:])
        except subprocess.TimeoutExpired:
            return False, "flashall.bat 执行超时"
        except Exception as e:
            return False, str(e)
        finally:
            # 清理临时文件
            for tmp in (wrapper_bat, wrapper_vbs, log_file):
                try:
                    if os.path.isfile(tmp):
                        os.remove(tmp)
                except Exception:
                    pass

    @staticmethod
    def _create_hidden_job():
        """创建 Windows Job Object，禁止子进程创建可见窗口"""
        try:
            import ctypes
            from ctypes import wintypes

            # JobObjectBasicLimitInformation
            class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
                _fields_ = [
                    ('PerProcessUserTimeLimit', ctypes.c_int64),
                    ('PerJobUserTimeLimit', ctypes.c_int64),
                    ('LimitFlags', wintypes.DWORD),
                    ('MinimumWorkingSetSize', ctypes.c_size_t),
                    ('MaximumWorkingSetSize', ctypes.c_size_t),
                    ('ActiveProcessLimit', wintypes.DWORD),
                    ('AffinityPriorityClass', ctypes.POINTER(ctypes.c_ulong)),
                    ('SchedulingClass', wintypes.DWORD),
                ]

            # 使用简化的结构
            kernel32 = ctypes.windll.kernel32

            # 创建 Job Object
            job_handle = kernel32.CreateJobObjectW(None, None)
            if not job_handle:
                return None

            # 设置限制：禁止创建桌面窗口
            # JOB_OBJECT_LIMIT_DESKTOP_WINDOWMANIPULATION = 0x00000004
            # JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
            class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
                _fields_ = [
                    ('BasicLimitInformation', JOBOBJECT_BASIC_LIMIT_INFORMATION),
                    ('IoInfo', ctypes.c_byte * 80),
                    ('ProcessMemoryLimit', ctypes.c_size_t),
                    ('JobMemoryLimit', ctypes.c_size_t),
                    ('PeakProcessMemoryUsed', ctypes.c_size_t),
                    ('PeakJobMemoryUsed', ctypes.c_size_t),
                ]

            info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            info.BasicLimitInformation.LimitFlags = 0x00000004  # JOB_OBJECT_LIMIT_DESKTOP_WINDOWMANIPULATION

            # JobObjectExtendedLimitInformation = 9
            ret = kernel32.SetInformationJobObject(
                job_handle, 9, ctypes.byref(info),
                ctypes.sizeof(info)
            )
            if not ret:
                kernel32.CloseHandle(job_handle)
                return None

            return job_handle
        except Exception:
            return None

    @staticmethod
    def _assign_process_to_job(job_handle, process_handle):
        """将进程加入 Job Object"""
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            kernel32.AssignProcessToJobObject(job_handle, process_handle)
        except Exception:
            pass

    @staticmethod
    def _resume_main_thread_by_pid(pid):
        """根据进程 ID 恢复主线程"""
        try:
            import ctypes
            from ctypes import wintypes
    
            kernel32 = ctypes.windll.kernel32
    
            # 获取进程快照
            TH32CS_SNAPTHREAD = 0x00000004
            snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
            if snapshot == -1:
                return
    
            class THREADENTRY32(ctypes.Structure):
                _fields_ = [
                    ('dwSize', wintypes.DWORD),
                    ('cntUsage', wintypes.DWORD),
                    ('th32ThreadID', wintypes.DWORD),
                    ('th32OwnerProcessID', wintypes.DWORD),
                    ('tpBasePri', wintypes.LONG),
                    ('tpDeltaPri', wintypes.LONG),
                    ('dwFlags', wintypes.DWORD),
                ]
    
            te = THREADENTRY32()
            te.dwSize = ctypes.sizeof(te)
    
            # 遍历线程，找到主线程（属于目标进程的第一个线程）
            ret = kernel32.Thread32First(snapshot, ctypes.byref(te))
            while ret:
                if te.th32OwnerProcessID == pid:
                    THREAD_SUSPEND_RESUME = 0x0002
                    thread_handle = kernel32.OpenThread(THREAD_SUSPEND_RESUME, False, te.th32ThreadID)
                    if thread_handle:
                        kernel32.ResumeThread(thread_handle)
                        kernel32.CloseHandle(thread_handle)
                        break
                ret = kernel32.Thread32Next(snapshot, ctypes.byref(te))
    
            kernel32.CloseHandle(snapshot)
        except Exception:
            pass
    
    @staticmethod
    def _resume_thread(thread_handle):
        """恢复挂起的线程"""
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            kernel32.ResumeThread(thread_handle)
        except Exception:
            pass

    @staticmethod
    def _close_handle(handle):
        """关闭 Windows 句柄"""
        try:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(handle)
        except Exception:
            pass





    @classmethod
    def pull_aplog(cls, serial, local_dir, on_progress=None):
        adb = cls.get_adb_path()
        remote_path = "/data/vendor/aplogd"
        try:
            if on_progress:
                on_progress(f"[{serial}] 开始拉取 APLog...")
            os.makedirs(local_dir, exist_ok=True)
            cmd = [adb, "-s", serial, "pull", remote_path, local_dir]
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=120,
                encoding="utf-8", errors="replace"
            )
            if result.returncode == 0:
                # 统计拉取的文件数量
                pulled = 0
                for line in result.stdout.splitlines():
                    if "pulled" in line and "file" in line:
                        # e.g. "3 files pulled, 0 skipped."
                        parts = line.split()
                        if parts and parts[0].isdigit():
                            pulled = int(parts[0])
                    elif ">" in line or ":" in line:
                        pulled += 1
                msg = f"[{serial}] APLog 拉取完成: {pulled} 个文件 -> {local_dir}"
                if on_progress:
                    on_progress(msg)
                return True, msg
            else:
                err = result.stderr.strip() or result.stdout.strip() or "拉取失败"
                msg = f"[{serial}] APLog 拉取失败: {err}"
                if on_progress:
                    on_progress(msg)
                return False, msg
        except subprocess.TimeoutExpired:
            msg = f"[{serial}] APLog 拉取超时"
            if on_progress:
                on_progress(msg)
            return False, msg
        except Exception as e:
            msg = f"[{serial}] APLog 拉取异常: {e}"
            if on_progress:
                on_progress(msg)
            return False, msg

    @classmethod
    def capture_csi_kpi_trace(cls, serial, save_dir, duration=32,
                             buffer_kb=20480, on_progress=None):
        """
        抓取 CSI KPI Trace (atrace) 并拉取到本地。
        命令: atrace gfx input view wm am bionic power sched camera freq idle video
                  -t <duration> -b <buffer_kb> -o /sdcard/trace.html
        """
        adb = cls.get_adb_path()
        remote_path = "/sdcard/trace.html"
        try:
            if on_progress:
                on_progress(f"[{serial}] 开始 CSI KPI Trace 抓取 (时长 {duration}s)...")
            os.makedirs(save_dir, exist_ok=True)

            # 执行 atrace 命令（会阻塞约 duration 秒）
            atrace_cmd = (
                f'atrace gfx input view wm am bionic power sched camera freq idle video '
                f'-t {duration} -b {buffer_kb} -o {remote_path}'
            )
            if on_progress:
                on_progress(f"[{serial}] 执行: {atrace_cmd}")
            r_atrace = subprocess.run(
                [adb, "-s", serial, "shell", atrace_cmd],
                capture_output=True, text=True, timeout=duration + 60,
                encoding="utf-8", errors="replace"
            )
            if r_atrace.returncode != 0 and r_atrace.stderr.strip():
                if on_progress:
                    on_progress(f"[{serial}] atrace 警告: {r_atrace.stderr.strip()}")

            # 拉取 trace.html 到本地
            if on_progress:
                on_progress(f"[{serial}] 拉取 {remote_path} ...")
            local_file = os.path.join(save_dir, "trace.html")
            r_pull = subprocess.run(
                [adb, "-s", serial, "pull", remote_path, local_file],
                capture_output=True, text=True, timeout=60,
                encoding="utf-8", errors="replace"
            )
            if r_pull.returncode == 0:
                msg = f"[{serial}] CSI KPI Trace 抓取完成 -> {local_file}"
                if on_progress:
                    on_progress(msg)
                return True, msg
            else:
                err = r_pull.stderr.strip() or r_pull.stdout.strip() or "拉取失败"
                msg = f"[{serial}] CSI KPI Trace 拉取失败: {err}"
                if on_progress:
                    on_progress(msg)
                return False, msg
        except subprocess.TimeoutExpired:
            msg = f"[{serial}] CSI KPI Trace 抓取超时"
            if on_progress:
                on_progress(msg)
            return False, msg
        except Exception as e:
            msg = f"[{serial}] CSI KPI Trace 异常: {e}"
            if on_progress:
                on_progress(msg)
            return False, msg

    @classmethod
    def wake_screen(cls, serial):
        """唤醒设备屏幕（KEYCODE_WAKEUP）"""
        adb = cls.get_adb_path()
        try:
            subprocess.run(
                [adb, "-s", serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP"],
                capture_output=True, text=True, timeout=5,
                encoding="utf-8", errors="replace"
            )
        except Exception:
            pass

    @classmethod
    def start_scrcpy(cls, serial, extra_args=None):
        """启动 scrcpy 投屏（优先使用 Tools 目录自带的 scrcpy.exe）"""
        # 唤醒设备屏幕（息屏状态会导致投屏内容不完整）
        cls.wake_screen(serial)
        import time as _time
        _time.sleep(0.3)

        scrcpy = cls.get_scrcpy_path()
        try:
            cmd = [
                scrcpy, "-s", serial,
                "--max-size", "1920",
                "--video-bit-rate", "16M",
                "--no-audio",
            ]
            if extra_args:
                cmd.extend(extra_args)

            # 若使用自带 scrcpy.exe，将其目录作为工作目录并加入 PATH，
            # 以便它能找到同目录下的 DLL、scrcpy-server 和 adb.exe
            cwd = None
            env = os.environ.copy()
            if os.path.isfile(scrcpy):
                cwd = os.path.dirname(scrcpy)
                # 使用安全路径解决非 ASCII 字符/空格路径问题
                safe_cwd = _get_safe_adb_path(cwd) if (' ' in cwd or any(ord(c) > 127 for c in cwd)) else cwd
                env["PATH"] = safe_cwd + os.pathsep + env.get("PATH", "")
                bundled_adb = os.path.join(cwd, "adb.exe")
                if os.path.isfile(bundled_adb):
                    env["ADB"] = _get_safe_adb_path(bundled_adb)   # scrcpy 使用该环境变量定位 adb

            subprocess.Popen(
                cmd, cwd=cwd, env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            return True, "投屏已启动"
        except FileNotFoundError:
            return False, "未找到 scrcpy，请确认 Tools 目录中包含 scrcpy.exe"
        except Exception as e:
            return False, str(e)


# 常用 ADB 属性查询列表
ADB_PROP_PRESETS = [
    ("硬件版本",     "getprop ro.vendor.hw.revision"),
    ("构建编号",     "getprop ro.build.display.id"),
    ("设备型号",     "getprop ro.product.model"),
    ("设备品牌",     "getprop ro.product.brand"),
    ("Android版本",  "getprop ro.build.version.release"),
    ("API级别",      "getprop ro.build.version.sdk"),
    ("安全补丁级别", "getprop ro.build.version.security_patch"),
    ("序列号",       "getprop ro.serialno"),
    ("基带版本",     "getprop gsm.version.baseband"),
    ("内核版本",     "uname -r"),
    ("CPU信息",      "cat /proc/cpuinfo | head -20"),
    ("内存信息",     "cat /proc/meminfo | head -5"),
    ("磁盘空间",     "df -h"),
    ("电池信息",     "dumpsys battery"),
    ("IP地址",       "ip addr show wlan0 | grep inet"),
    ("MAC地址",      "cat /sys/class/net/wlan0/address"),
]
