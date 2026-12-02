import datetime
import os
import random
import time
import wh_camera_kpi as wh

# 定义拍照次数
CAPTURE_COUNT = 10
# 拍照等待时间
TIME_TO_WAIT = 5
SCENE = "Rear_HDR"

# ================== 主流程 ==================
camera = wh.wh_camera_kpi()
device = camera.check()
wh.log_clear(device)

# 测试前清空相册
camera.clear_gallery_photos(device)

# 设置日志文件名
device_info = camera.get_device_info(device)
date_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
out_dir = f"logs/{device_info['version']}_{device_info['serial']}_{date_str}"
log_file = f"{out_dir}/{SCENE}_logcat.txt"

# 提示用户设置测试环境
input("\n布置好环境后，按 Enter 继续...")

# 执行测试
print(f"\n开始测试: {SCENE}")
result = camera.run_test(SCENE, out_dir)

# 保存结果到统一Excel
results = {
    f"{SCENE}_Shot-to-Shot": result.get("Shot-to-Shot", 0),
    f"{SCENE}_Total_Capture_Time": result.get("Total Capture Time", 0),
    f"{SCENE}_Shot-to-Shot_Log": result.get("Shot-to-Shot Log", 0)
}
wh.save_excel(results, out_dir, f"{SCENE}_results.xlsx", SCENE)

# 清理后台
camera.clear_all_background(device)
