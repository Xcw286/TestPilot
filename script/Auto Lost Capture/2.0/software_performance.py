# Description: Script to run the Auto Lost Photos test
# Version: 0.1.3
# Usage: python software_performance.py

import os
import subprocess
from subprocess import PIPE
import sys
import time
from time import sleep, strftime, gmtime
from datetime import datetime
import logging
import re


if len(logging.getLogger().handlers) == 0:
    logger = logging.getLogger()
    log_path = "" # PUT THE PATH WHERE YOU WANT THE LOG TO BE SAVED ON THE MACHINE
    os.makedirs(log_path, exist_ok=True)
    time_now = strftime("%Y-%m-%d_%H-%M-%S", gmtime())
    filename = os.path.join(log_path, time_now + '_SoftwarePerformance.log')
    fhandler = logging.FileHandler(filename=filename)
    fhandler.setLevel(logging.INFO)
    ff = logging.Formatter('[%(asctime)s] [%(filename)s] [%(lineno)d] [%(levelname)s]: %(message)s',
                           datefmt='%m/%d/%Y %I:%M:%S%p')
    fhandler.setFormatter(ff)
    logger.addHandler(fhandler)
    ch = logging.StreamHandler(stream=sys.stdout)
    ch.setLevel(logging.INFO)
    cf = logging.Formatter('%(asctime)s %(levelname)s: %(message)s', datefmt='%m/%d/%Y %I:%M:%S%p')
    ch.setFormatter(cf)
    logger.addHandler(ch)
    logger.setLevel(logging.INFO)
else:
    logger = logging.getLogger()


def take_photo(m_number):
    logger.info(f'Taking photo number ({m_number+1})')
    os.system(f"adb -s {serial} shell input keyevent 25")


def open_camera_rear():
    close_camera()
    logger.info('Opening camera')
    subprocess.Popen(f'adb -s {serial} shell "am start {camera_package}"', stdout=PIPE, shell=True)
    sleep(5)
    res = subprocess.Popen(f'adb -s {serial} shell "pidof {camera_package}"', stdout=subprocess.PIPE, shell=True).communicate()
    if "b''" not in str(res).lower():
        logger.info("Camera opened.")
    else:
        logger.info("It was not possible to open camera automatically")
        #input("Please open camera and press enter")


def close_camera():
    logger.info('Closing camera')
    subprocess.run(f'adb -s {serial} shell "am force-stop {camera_package}"', shell=True)
    sleep(5)
    output = subprocess.Popen(f'adb -s {serial} shell "pidof {camera_package}"', stdout=subprocess.PIPE, shell=True).communicate()
    if "b''" in str(output).lower():
        logger.info("Camera closed.")
    else:
        logger.info("It was not possible to close camera automatically")
        #input("Please close camera and press enter")


def clean_media_folder(path_dut: str = r"/sdcard/DCIM/Camera/"):
    logger.info('Cleaning media folder...')
    if "/dcim/camera" in path_dut.lower():
        subprocess.Popen(f'adb -s {serial} shell "rm -rf {path_dut}"',shell=True )
    else:
        if not path_dut[-2:] == "/*":
            if path_dut[-1:] == "/":
                path_dut = path_dut + r"*"
            else:
                path_dut = path_dut + r"/*"
        subprocess.Popen(f'adb -s {serial} shell "rm -r {path_dut}"').communicate()
    logger.info(f'{path_dut} is clear')


def get_media(output: str, path_dut: str = r"/sdcard/DCIM/Camera/."):
    logger.info('Get media from device')
    start = time.time()
    if not path_dut[-2:] == "/.":
        if path_dut[-1:] == "/":
            path_dut = path_dut + r"."
        else:
            path_dut = path_dut + r"/."
    logger.info(f'Using {path_dut}')
    logger.info(f'Saving all images in {output}')
    os.makedirs(output, exist_ok=True)
    subprocess.Popen(f'adb -s {serial} pull "{path_dut}" "{output}"', stdout=False, shell=True).communicate()
    logger.info(f"Total time spent: {time.time() - start}s to copy all image files.")


def check_connected_devices():
    output = subprocess.check_output("adb devices", shell=True)
    output = list(set(output.decode("utf-8").split("\n")[1:-1]))
    output.remove("")
    if not output:
        raise ValueError("No device connected")
    output = [device.replace("\tdevice", "") for device in output]
    if len(output) == 1:
        return output[int(0)]
    choice = -1
    while int(choice) not in range(len(output)):
        print("Devices available:")
        for i, dut_serial in enumerate(output):
            device_name = subprocess.check_output(f'adb -s {dut_serial} shell getprop ro.product.device',
                                                  shell=True).decode("utf-8").split("\r\n")
            device_name = device_name[0].replace(" ", "-")
            print(
                f"{i} -> Serial: {dut_serial} - Device name: {device_name}")
        choice = input("Choose a device: ")

    return output[int(choice)]


def check_camera_package():
    logger.info('Checking if the camera package is correct...')
    try:
        output = subprocess.check_output(f'adb -s {serial} shell pm list packages', shell=True).decode("utf-8")
        match = re.search(r'package:(com\.motorola\.camera[45])', output)
        if match:
            found_package = match.group(1)
            logger.info(f"Found camera package: {found_package}")

            output = subprocess.Popen(f'adb -s {serial} shell "am start {found_package}"', stdout=False,shell=True,
                                    stderr=PIPE).communicate()
            if "error" in str(output).lower():
                 logger.info('It was not possible to get camera package automatically')
                 new_camera_package = input("Please insert the camera package: ")
                 return new_camera_package
            else:
                logger.info('Camera package correct!')
                return found_package
        else:
            logger.info('It was not possible to get camera package automatically')
            new_camera_package = input("Please insert the camera package: ")
            return new_camera_package
    except Exception as e:
        logger.warning(f"Error checking camera package: {e}")
        new_camera_package = input("Please insert the camera package: ")
        return new_camera_package


def check_media(output_path, delay):
    file_path = f"{output_path}/Delay_{delay}s"
    files = [os.path.join(file_path, file) for file in os.listdir(file_path)]
    with open(f'{output_path}/images_collected_log.txt', 'a') as f:
        f.write(f"\n{delay} | {len(files)}")



def run_test(initial_delay: int, step_delay: int, minimum_delay: int = 2, media: int = 25):
    device_name = subprocess.check_output(f'adb -s {serial} shell getprop ro.product.device', shell=True).decode("utf-8").split("\r\n")
    device_name = device_name[0].replace(" ", "-")

    current_date = datetime.now()
    current_date = '_'.join([str(current_date.year), str('{0:0=2d}'.format(current_date.month)), str('{0:0=2d}'.format(
        current_date.day))])

    output_path = "" # PUT THE OUTPUT PATH WHERE YOU WANT THE LOG TO BE SAVED ON THE MACHINE
    os.makedirs(output_path, exist_ok=True)

    with open(f'{output_path}/images_collected_log.txt', 'w') as f:
        f.write("Delay | Images Found")

    clean_media_folder()

    delay = initial_delay

    while delay >= minimum_delay:
        open_camera_rear()
        sleep(10)

        for m_number in range(media):
            take_photo(m_number)
            sleep(int(delay))

        sleep(5)

        try:
            logger.info(
                f"[{serial}] Waiting for the cooling time for the next round of tests and returning to the home screen")
            subprocess.run(f"adb -s {serial} shell input keyevent KEYCODE_HOME", shell=True)
            time.sleep(120)  # https://idart.mot.com/browse/CTAD-8
        except Exception as e:
            logger.error(f"[{serial}] Failed to go HOME screen: {e}")

        get_media(output=f"{output_path}/Delay_{delay}s")
        clean_media_folder()
        close_camera()
        check_media(output_path, delay)
        delay -= step_delay


if __name__ == "__main__":
    start_time = time.time()
    serial = check_connected_devices()
    subprocess.run(f"adb -s {serial} root", shell=True)
    camera_package = check_camera_package()
    run_test(
        initial_delay=9,
        step_delay=1,
        media=25
    )
    logger.info(f"Total time in minutes to perform this test {round((time.time() - start_time) / 60)}min")
    logger.info(f"Total time in hours to perform this test {round((time.time() - start_time) / 3600)}h")
