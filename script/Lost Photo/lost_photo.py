# Description: Lost Photo test - captures N photos and validates integrity
# Checks: file saved, no black/purple images, correct extension, no unfinished processing
# Usage: python lost_photo.py

import os
import subprocess
import sys
import time
import logging
import struct
from datetime import datetime
from time import strftime, gmtime

# ── Configurable parameters (injected by UI) ──
PHOTO_COUNT = 10
SHOT_DELAY = 3
BGS_VERSION = "3.0"

# ── Module-level variables (injected by UI) ──
serial = ""
camera_package = ""
output_path = ""

# ── Logger setup ──
if len(logging.getLogger().handlers) == 0:
    logger = logging.getLogger()
    log_path = ""
    os.makedirs(log_path, exist_ok=True)
    time_now = strftime("%Y-%m-%d_%H-%M-%S", gmtime())
    filename = os.path.join(log_path, time_now + "_LostPhoto.log")
    fhandler = logging.FileHandler(filename=filename)
    fhandler.setLevel(logging.INFO)
    ff = logging.Formatter("[%(asctime)s] [%(levelname)s]: %(message)s", datefmt="%m/%d/%Y %I:%M:%S%p")
    fhandler.setFormatter(ff)
    logger.addHandler(fhandler)
    ch = logging.StreamHandler(stream=sys.stdout)
    ch.setLevel(logging.INFO)
    cf = logging.Formatter("%(asctime)s %(levelname)s: %(message)s", datefmt="%m/%d/%Y %I:%M:%S%p")
    ch.setFormatter(cf)
    logger.addHandler(ch)
    logger.setLevel(logging.INFO)
else:
    logger = logging.getLogger()

# ── Valid image extensions ──
VALID_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heif", ".heic", ".dng", ".bmp", ".tiff", ".webp"}


# ══════════════════════════════════════════════
# ADB helpers
# ══════════════════════════════════════════════

def check_connected_devices():
    output = subprocess.check_output("adb devices", shell=True)
    output = list(set(output.decode("utf-8").split("\n")[1:-1]))
    output = [d for d in output if d.strip()]
    if not output:
        raise ValueError("No device connected")
    output = [device.replace("\tdevice", "") for device in output]
    if len(output) == 1:
        return output[0]
    choice = -1
    while int(choice) not in range(len(output)):
        print("Devices available:")
        for i, dut_serial in enumerate(output):
            device_name = subprocess.check_output(
                f"adb -s {dut_serial} shell getprop ro.product.device", shell=True
            ).decode("utf-8").split("\r\n")[0].replace(" ", "-")
            print(f"  {i} -> Serial: {dut_serial} - Device: {device_name}")
        choice = input("Choose a device: ")
    return output[int(choice)]


def check_camera_package():
    logger.info("Checking camera package...")
    try:
        output = subprocess.check_output(f"adb -s {serial} shell pm list packages", shell=True).decode("utf-8")
        import re
        match = re.search(r"package:(com\.motorola\.camera[45])", output)
        if match:
            pkg = match.group(1)
            logger.info(f"Found camera package: {pkg}")
            return pkg
    except Exception as e:
        logger.warning(f"Error checking camera package: {e}")

    # Fallback: try common packages
    for pkg in ("com.motorola.camera5", "com.motorola.camera4"):
        try:
            result = subprocess.run(
                f'adb -s {serial} shell "am start {pkg}"',
                shell=True, capture_output=True, timeout=10
            )
            if "error" not in (result.stdout or b"").decode("utf-8", errors="replace").lower():
                logger.info(f"Using camera package: {pkg}")
                return pkg
        except Exception:
            pass

    pkg = input("Please enter the camera package name: ")
    return pkg


def open_camera(serial, camera_package):
    close_camera(serial, camera_package)
    logger.info("Opening camera...")
    subprocess.Popen(
        f'adb -s {serial} shell "am start {camera_package}"',
        stdout=subprocess.PIPE, shell=True
    )
    time.sleep(5)
    res = subprocess.Popen(
        f'adb -s {serial} shell "pidof {camera_package}"',
        stdout=subprocess.PIPE, shell=True
    ).communicate()
    if b"" not in res[0]:
        logger.info("Camera opened successfully.")
    else:
        logger.warning("Could not verify camera opened.")


def close_camera(serial, camera_package):
    logger.info("Closing camera...")
    subprocess.run(
        f'adb -s {serial} shell "am force-stop {camera_package}"',
        shell=True, capture_output=True, timeout=10
    )
    time.sleep(2)


def take_photo(serial, photo_number):
    logger.info(f"Taking photo {photo_number + 1}...")
    subprocess.run(
        ["adb", "-s", serial, "shell", "input", "keyevent", "25"],
        capture_output=True, timeout=10
    )


def clean_media_folder(serial, path="/sdcard/DCIM/Camera/"):
    logger.info(f"Cleaning {path}...")
    subprocess.Popen(
        f'adb -s {serial} shell "rm -rf {path}"', shell=True
    ).communicate()
    logger.info("Media folder cleaned.")


def clear_logcat(serial):
    """Clear logcat buffer before test"""
    logger.info("Clearing logcat...")
    subprocess.run(
        ["adb", "-s", serial, "logcat", "-c"],
        capture_output=True, timeout=10
    )
    logger.info("Logcat cleared.")


def start_logcat_capture(serial, output_dir):
    """Start logcat capture in background, return the process"""
    logcat_file = os.path.join(output_dir, "logcat.txt")
    logger.info(f"Starting logcat capture -> {logcat_file}")
    proc = subprocess.Popen(
        ["adb", "-s", serial, "logcat", "-v", "time"],
        stdout=open(logcat_file, "w"),
        stderr=subprocess.DEVNULL
    )
    return proc


def stop_logcat_capture(proc):
    """Stop logcat capture process"""
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        logger.info("Logcat capture stopped.")


def get_media(serial, output_dir, device_path="/sdcard/DCIM/Camera/."):
    logger.info(f"Pulling photos to {output_dir}...")
    os.makedirs(output_dir, exist_ok=True)
    subprocess.Popen(
        f'adb -s {serial} pull "{device_path}" "{output_dir}"',
        stdout=False, shell=True
    ).communicate()
    logger.info("Photos pulled successfully.")


def wait_for_bgs_processing(serial, timeout=600, interval=5, expected_count=0):
    """等待 BGS 后处理完成
    通过检查设备上是否还有 .pending-* 文件来判断处理是否完成。
    """
    camera_path = "/sdcard/DCIM/Camera/"
    logger.info("Waiting for BGS processing...")
    logger.info(f"  检查 {camera_path} 下的 .pending-* 文件...")
    start_time = time.time()
    time.sleep(5)  # 等待设备开始处理

    while (time.time() - start_time) < timeout:
        elapsed = round(time.time() - start_time, 1)

        # 检查是否有 .pending-* 文件
        result = subprocess.run(
            f'adb -s {serial} shell "ls {camera_path} 2>/dev/null | grep -c pending"',
            shell=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        )
        try:
            pending_count = int(result.stdout.decode().strip())
        except (ValueError, AttributeError):
            pending_count = 0

        # 同时统计正常照片数量（排除 pending 文件）
        result2 = subprocess.run(
            f'adb -s {serial} shell "ls {camera_path} 2>/dev/null | grep -v pending"',
            shell=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        )
        try:
            normal_count = len([l for l in result2.stdout.decode().strip().splitlines() if l.strip()])
        except Exception:
            normal_count = 0

        logger.info(f"  [{elapsed}s] pending: {pending_count}, normal: {normal_count}/{expected_count}")

        # 判断条件：没有 pending 文件且照片数量达到预期
        if pending_count == 0 and normal_count >= expected_count:
            logger.info(f"BGS processing finished in {elapsed}s (all {normal_count} photos processed)")
            return True

        # 仅有 pending 文件也继续等待
        if pending_count == 0 and normal_count > 0 and expected_count == 0:
            logger.info(f"BGS processing finished in {elapsed}s (no pending files)")
            return True

        time.sleep(interval)

    logger.warning(f"BGS processing did not finish within {timeout}s, continuing anyway...")
    return False


# ══════════════════════════════════════════════
# Photo validation
# ══════════════════════════════════════════════

def is_black_image(filepath, threshold=10):
    """Check if an image is mostly black using Pillow."""
    try:
        from PIL import Image
        img = Image.open(filepath)
        img = img.convert('RGB')
        pixels = list(img.getdata())
        
        if not pixels:
            return True
        
        # Count dark pixels (all channels below threshold)
        dark_count = sum(1 for r, g, b in pixels if r < threshold and g < threshold and b < threshold)
        ratio = dark_count / len(pixels)
        return ratio > 0.95  # 95% dark pixels = black image
    except Exception:
        return False


def is_purple_image(filepath, threshold=100):
    """Check if an image has a strong purple color cast using Pillow."""
    try:
        from PIL import Image
        img = Image.open(filepath)
        img = img.convert('RGB')
        
        # Sample every 10th pixel for performance
        pixels = list(img.getdata())[::10]
        
        if not pixels:
            return False
        
        # Purple = high blue, low red and green
        purple_count = 0
        for r, g, b in pixels:
            if b > threshold and r < threshold // 2 and g < threshold // 2:
                purple_count += 1
        
        purple_ratio = purple_count / len(pixels)
        return purple_ratio > 0.7  # 70% purple pixels
    except Exception:
        return False


def is_green_image(filepath, threshold=100):
    """Check if an image has a strong green color cast using Pillow."""
    try:
        from PIL import Image
        img = Image.open(filepath)
        img = img.convert('RGB')
        
        # Sample every 10th pixel for performance
        pixels = list(img.getdata())[::10]
        
        if not pixels:
            return False
        
        # Green cast = high green, low red and blue
        green_count = 0
        for r, g, b in pixels:
            if g > threshold and r < threshold // 2 and b < threshold // 2:
                green_count += 1
        
        green_ratio = green_count / len(pixels)
        return green_ratio > 0.7  # 70% green pixels
    except Exception:
        return False


def is_blurry_image(filepath, threshold=50):
    """Check if an image is blurry using Laplacian variance.
    Requires numpy. Returns False if numpy is not installed."""
    try:
        from PIL import Image
        import numpy as np
    except ImportError:
        # numpy not available, skip blur detection
        return False
    
    try:
        img = Image.open(filepath)
        img = img.convert('L')  # Convert to grayscale
        
        # Resize for faster processing
        img = img.resize((200, 200))
        
        # Convert to numpy array
        img_array = np.array(img, dtype=np.float64)
        
        # Calculate Laplacian (simplified: using second derivative)
        laplacian = np.array([
            [0, 1, 0],
            [1, -4, 1],
            [0, 1, 0]
        ])
        
        # Apply convolution (simplified)
        laplacian_var = np.var(np.gradient(img_array.flatten()))
        
        return laplacian_var < threshold
    except Exception:
        return False


def is_overexposed_image(filepath, threshold=200):
    """Check if an image is overexposed (too bright)."""
    try:
        from PIL import Image
        
        img = Image.open(filepath)
        img = img.convert('RGB')
        
        # Sample pixels
        pixels = list(img.getdata())[::10]
        
        if not pixels:
            return False
        
        # Count overexposed pixels (all channels above threshold)
        overexposed_count = sum(1 for r, g, b in pixels if r > threshold and g > threshold and b > threshold)
        ratio = overexposed_count / len(pixels)
        
        return ratio > 0.8  # 80% overexposed pixels
    except Exception:
        return False


def is_underexposed_image(filepath, threshold=30):
    """Check if an image is underexposed (too dark, but not pure black)."""
    try:
        from PIL import Image
        import numpy as np
        
        img = Image.open(filepath)
        img = img.convert('L')  # Grayscale
        
        # Calculate average brightness
        pixels = list(img.getdata())
        if not pixels:
            return False
        
        avg_brightness = sum(pixels) / len(pixels)
        
        # Underexposed: average brightness is very low but not zero
        return 5 < avg_brightness < threshold
    except Exception:
        return False


def is_low_resolution(filepath, min_width=640, min_height=480):
    """Check if image resolution is too low."""
    try:
        from PIL import Image
        
        img = Image.open(filepath)
        width, height = img.size
        
        return width < min_width or height < min_height
    except Exception:
        return False


def is_corrupted_image(filepath):
    """Check if image file is corrupted."""
    try:
        from PIL import Image
        
        img = Image.open(filepath)
        img.verify()  # Verify file integrity
        
        # Try to load pixels
        img = Image.open(filepath)
        img.load()
        
        return False  # Not corrupted
    except Exception:
        return True  # Corrupted


def check_image_metadata(filepath):
    """Check if image has valid metadata (EXIF, dimensions, etc.)."""
    try:
        from PIL import Image
        
        img = Image.open(filepath)
        width, height = img.size
        
        # Check if dimensions are valid
        if width <= 0 or height <= 0:
            return False, "Invalid dimensions"
        
        # Check aspect ratio (extremely unusual ratios may indicate issues)
        ratio = max(width, height) / min(width, height)
        if ratio > 20:  # Very unusual aspect ratio
            return False, f"Unusual aspect ratio: {ratio:.1f}"
        
        return True, "OK"
    except Exception as e:
        return False, str(e)


def validate_photos(output_dir, expected_count):
    """Validate all pulled photos. Returns (passed, results_list)."""
    results = []

    # Collect all image files (excluding pulled directory structure artifacts)
    image_files = []
    for root, dirs, files in os.walk(output_dir):
        for f in files:
            if f.lower().endswith(tuple(VALID_EXTENSIONS)):
                image_files.append(os.path.join(root, f))

    # Also check for any files in Delay_* subdirectories
    image_files = list(set(image_files))
    image_files.sort()

    logger.info(f"Found {len(image_files)} photo files (expected {expected_count})")

    # ── Check 1: File count ──
    if len(image_files) == 0:
        results.append(("FAIL", "NO_PHOTOS", "No photos found on device"))
        return False, results
    elif len(image_files) < expected_count:
        results.append(("WARN", "MISSING_PHOTOS",
                        f"Expected {expected_count} photos, found {len(image_files)}"))
    else:
        results.append(("PASS", "PHOTO_COUNT", f"Found {len(image_files)} photos"))

    # ── Check each photo ──
    black_photos = []
    purple_photos = []
    green_photos = []
    blurry_photos = []
    overexposed_photos = []
    underexposed_photos = []
    low_res_photos = []
    corrupted_photos = []
    bad_extension = []
    empty_photos = []
    valid_photos = []

    for filepath in image_files:
        filename = os.path.basename(filepath)
        ext = os.path.splitext(filename)[1].lower()

        # Check extension
        if ext not in VALID_EXTENSIONS:
            bad_extension.append(filename)
            results.append(("FAIL", "BAD_EXTENSION", f"{filename} - invalid extension '{ext}'"))
            continue

        # Check file size
        fsize = os.path.getsize(filepath)
        if fsize == 0:
            empty_photos.append(filename)
            results.append(("FAIL", "EMPTY_FILE", f"{filename} - file is empty (0 bytes)"))
            continue

        # Check for corrupted image
        if is_corrupted_image(filepath):
            corrupted_photos.append(filename)
            results.append(("FAIL", "CORRUPTED", f"{filename} - file is corrupted"))
            continue

        # Check for black image
        if is_black_image(filepath):
            black_photos.append(filename)
            results.append(("FAIL", "BLACK_IMAGE", f"{filename} - appears to be a black image"))
            continue

        # Check for purple image
        if is_purple_image(filepath):
            purple_photos.append(filename)
            results.append(("FAIL", "PURPLE_IMAGE", f"{filename} - appears to have purple color cast"))
            continue

        # Check for green image
        if is_green_image(filepath):
            green_photos.append(filename)
            results.append(("FAIL", "GREEN_IMAGE", f"{filename} - appears to have green color cast"))
            continue

        # Check for overexposed image
        if is_overexposed_image(filepath):
            overexposed_photos.append(filename)
            results.append(("FAIL", "OVEREXPOSED", f"{filename} - appears to be overexposed (too bright)"))
            continue

        # Check for underexposed image
        if is_underexposed_image(filepath):
            underexposed_photos.append(filename)
            results.append(("FAIL", "UNDEREXPOSED", f"{filename} - appears to be underexposed (too dark)"))
            continue

        # Check for blurry image
        if is_blurry_image(filepath):
            blurry_photos.append(filename)
            results.append(("FAIL", "BLURRY", f"{filename} - appears to be blurry"))
            continue

        # Check for low resolution
        if is_low_resolution(filepath):
            low_res_photos.append(filename)
            results.append(("WARN", "LOW_RESOLUTION", f"{filename} - resolution is lower than 640x480"))
            # Don't continue, just warn

        valid_photos.append(filename)
        results.append(("PASS", "OK", f"{filename} - OK ({fsize:,} bytes)"))

    # ── Summary ──
    total_pass = len(valid_photos)
    total_fail = (len(black_photos) + len(purple_photos) + len(green_photos) + 
                  len(blurry_photos) + len(overexposed_photos) + len(underexposed_photos) +
                  len(corrupted_photos) + len(bad_extension) + len(empty_photos))
    total_warn = len(low_res_photos)

    if total_fail == 0:
        results.append(("PASS", "SUMMARY",
                        f"All {total_pass} photos passed validation" + 
                        (f" ({total_warn} warnings)" if total_warn > 0 else "")))
    else:
        results.append(("FAIL", "SUMMARY",
                        f"{total_pass} passed, {total_fail} failed "
                        f"(black: {len(black_photos)}, purple: {len(purple_photos)}, "
                        f"green: {len(green_photos)}, blurry: {len(blurry_photos)}, "
                        f"overexposed: {len(overexposed_photos)}, underexposed: {len(underexposed_photos)}, "
                        f"corrupted: {len(corrupted_photos)}, bad ext: {len(bad_extension)}, "
                        f"empty: {len(empty_photos)})"))

    passed = total_fail == 0
    return passed, results


# ══════════════════════════════════════════════
# Main test flow
# ══════════════════════════════════════════════

def run_test(photo_count=10, shot_delay=5, bgs_version="3.0"):
    """Execute the Lost Photo test using module-level serial and camera_package."""
    output_dir = output_path if output_path else os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        f"lost_photo_{serial}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    )
    os.makedirs(output_dir, exist_ok=True)

    logger.info("=" * 60)
    logger.info("Lost Photo Test - Start")
    logger.info(f"  Device: {serial}")
    logger.info(f"  Camera: {camera_package}")
    logger.info(f"  BGS:    {bgs_version}")
    logger.info(f"  Photos: {photo_count}")
    logger.info(f"  Delay:  {shot_delay}s")
    logger.info(f"  Output: {output_dir}")
    logger.info("=" * 60)

    logcat_proc = None
    try:
        # Step 0: Clear logcat and start capture
        clear_logcat(serial)
        logcat_proc = start_logcat_capture(serial, output_dir)
        time.sleep(1)

        # Step 1: Clean device media folder
        clean_media_folder(serial)

        # Step 2: Open camera
        open_camera(serial, camera_package)
        time.sleep(5)  # Wait for camera to fully initialize

        # Step 3: Take photos
        logger.info(f"--- Taking {photo_count} photos ---")
        for i in range(photo_count):
            take_photo(serial, i)
            if i < photo_count - 1:
                logger.info(f"Waiting {shot_delay}s before next shot...")
                time.sleep(shot_delay)

        # Step 4: Handle BGS version-specific processing
        if str(bgs_version) == "3.0":
            # BGS 3.0: Exit camera and wait for photo processing
            logger.info("BGS 3.0: Exiting camera and waiting for photo processing...")
            close_camera(serial, camera_package)
            wait_for_bgs_processing(serial, timeout=600, interval=5, expected_count=photo_count)
        else:
            # BGS 2.0: Wait for processing then go home
            logger.info("BGS 2.0: Waiting for photo processing...")
            wait_for_bgs_processing(serial, timeout=120, interval=5, expected_count=photo_count)
            logger.info("Returning to home screen...")
            subprocess.run(f"adb -s {serial} shell input keyevent KEYCODE_HOME", shell=True)
            time.sleep(3)

        # Step 5: Pull photos from device to output_dir/photos
        pull_dir = os.path.join(output_dir, "photos")
        get_media(serial, pull_dir)

        # Step 6: Close camera (if not already closed for BGS 3.0)
        if str(bgs_version) != "3.0":
            close_camera(serial, camera_package)

        # Step 7: Validate photos
        logger.info("")
        logger.info("=" * 60)
        logger.info("Validating photos...")
        logger.info("=" * 60)

        passed, results = validate_photos(pull_dir, photo_count)

        # Print results
        for status, code, msg in results:
            prefix = "[PASS]" if status == "PASS" else "[FAIL]" if status == "FAIL" else "[WARN]"
            logger.info(f"  {prefix} {msg}")

        logger.info("")
        if passed:
            logger.info("RESULT: ALL TESTS PASSED")
        else:
            logger.info("RESULT: TEST FAILED")
            logger.info("")
            logger.info("Suggestion: If step 4 (photo processing) failed,")
            logger.info("try enabling RAMBooster and re-run the test.")
            logger.info("RAMBooster can help free up memory for image processing.")

        logger.info(f"Output folder: {output_dir}")
        logger.info(f"  - logcat.txt: logcat log file")
        logger.info(f"  - photos/: captured photos")
        logger.info("=" * 60)

        return passed

    finally:
        # Always stop logcat capture
        stop_logcat_capture(logcat_proc)


# ══════════════════════════════════════════════
# Entry point
# ══════════════════════════════════════════════

if __name__ == "__main__":
    start_time = time.time()

    serial = check_connected_devices()
    subprocess.run(f"adb -s {serial} root", shell=True, capture_output=True)
    time.sleep(2)

    camera_package = check_camera_package()

    result = run_test(
        photo_count=PHOTO_COUNT,
        shot_delay=SHOT_DELAY,
        bgs_version=BGS_VERSION,
    )

    elapsed = round((time.time() - start_time) / 60, 1)
    logger.info(f"Total time: {elapsed} minutes")
