f="$(adb shell 'ls -t /sdcard/DCIM/Camera/* 2>/dev/null | head -n 1' | tr -d '\r')" && n="$(basename "$f")" && adb pull "$f" "$n" && python video_jitter_analyzer.py "$n" --fps 30 && rm -f "$n"
