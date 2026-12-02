"""生成多分辨率 ICO 图标 + 各尺寸 PNG（供 iconphoto 使用）"""
from PIL import Image
import os

SRC = "app_icon_preview.png"
ICO_OUT = "app.ico"
PNG_DIR = "icons"  # 输出目录

# Windows 推荐的 ICO 分辨率
SIZES = [16, 32, 48, 64, 128, 256, 512]

img = Image.open(SRC).convert("RGBA")
os.makedirs(PNG_DIR, exist_ok=True)

# 生成各尺寸（高质量 LANCZOS 重采元）
resized = []
for s in SIZES:
    copy = img.copy()
    copy.thumbnail((s, s), Image.LANCZOS)
    # 居中放置到正方形画布上（保持比例）
    canvas = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    offset = ((s - copy.width) // 2, (s - copy.height) // 2)
    canvas.paste(copy, offset)
    resized.append(canvas)
    # 同时保存为 PNG
    canvas.save(os.path.join(PNG_DIR, f"icon_{s}x{s}.png"), "PNG")

# 保存 ICO：sizes 参数指定每个尺寸的版本
resized[-1].save(ICO_OUT, format="ICO", sizes=[(s, s) for s in SIZES])

# 验证
ico = Image.open(ICO_OUT)
print(f"Generated {ICO_OUT}: default={ico.size}, file={os.path.getsize(ICO_OUT)} bytes")
print(f"PNGs saved to {PNG_DIR}/: {', '.join(f'icon_{s}x{s}.png' for s in SIZES)}")
