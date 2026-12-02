#!/usr/bin/python

# Tool to read shared memory by all camera processes.
# By default script will read process RAM usage if process name contains keyword "camera".
# User could override this option via -c option.
# Please contact Yuan Gao (yuangao9@motorola.com) for questions or ideas.
# Updated 10/27/2025

import os
import re
from subprocess import getoutput
import time
import sys
import signal
import argparse
import json
import shlex
import subprocess
import androidperf
import traceback
from collections import Counter
from operator import itemgetter

RED = "\033[31m"
GREEN = "\033[32m"
RESET = "\033[0m"
MOTO_CAMERA3_PACKAGE = "com.motorola.camera3"
MOTO_CAMERA5_PACKAGE = "com.motorola.camera5"
DEVICES_ION_OPT_OUT = ['kane', 'troika']
MAX_RUN_TIME = 30
time_between_samples = 100  # set time between samples
meminfo_check_for_leak = ["Native Heap", "Dalvik Heap", "GL mtrack", "EGL mtrack"]
expected_print_sequence = [
    "android.hardware.camera.provider@2.4-service_64",
    "motorola.hardware.camera.imgtuner@1.0-service",
    "motorola.hardware.camera.imgtuner@2.0-service",
    "vendor.qti.camera.provider@2.7-service_64",
    "vendor.qti.camera.provider-service_64",
    "com.motorola.motcameradesktop",
    "motorola.hardware.camera.desktop@2.0-service",
    "cameraserver",
    "camerahalserver",
    "com.motorola.camera3",
    "com.motorola.camera5",
    "com.motorola.camera3.content.ai",
    "com.motorola.camera5.content.ai",
    "com.motorola.camera3:JobMgrService",
    "com.motorola.camera5:JobMgrService",
    "com.motorola.camera3:postProcService",
    "com.motorola.camera5:postProcService"]
unimportant_camera_processes = [
    "cameraserver",
    "motorola.hardware.camera.imgtuner@1.0-service",
    "motorola.hardware.camera.imgtuner@2.0-service",
    "com.motorola.motcameradesktop",
    "motorola.hardware.camera.desktop@2.0-service",
    "com.motorola.camera3.content.ai",
    "com.motorola.camera5.content.ai",
    "com.motorola.camera3:JobMgrService"
    "com.motorola.camera5:JobMgrService",
    "motorola.hardware.camera.imgtuner.aidl-service"]

skip_processes = ["com.motorola.motcameradesktop"]

base_path = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
if 'tools' in base_path:
    base_path = os.path.abspath(os.path.join(base_path, os.pardir))
dmabuf_dump_file = os.path.join(base_path, 'tools', 'scripts', 'memory_kpi_reader', 'resources', 'dmabuf_dump')
if not os.path.exists(dmabuf_dump_file):
    dmabuf_dump_file = os.path.join(os.path.dirname(__file__), 'resources', 'dmabuf_dump')


def adbcmd(device, cmd):
    try:
        return list(os.popen("adb -s {0} {1}".format(device, cmd)))
    except Exception:
        return ''


def get_device():
    connected_devices = [i.split('\t')[0] for i in list(os.popen('adb devices')) if '\t' in i]
    if len(connected_devices) == 0:
        print("Please connect a device!")
        sys.exit(0)
    elif len(connected_devices) > 1:
        print("More than 1 device found, please indicate which device you want to test: " + str(connected_devices))
        device = input()
    else:
        device = connected_devices[0]
    adbcmd(device, "wait-for-device root")
    return device


def is_camera_foreground(device, forground_camera_process):
    result = adbcmd(device, 'shell "dumpsys window|grep mCurrentFocus"')
    if len(result) > 0:
        return forground_camera_process in result[-1]
    else:
        return False


def get_camera_process(device):
    # return a lib of [process_name]
    result = adbcmd(device, 'shell "ps -A|grep -i camera"')
    camera_processes = []
    for line in result:
        camera_processes.append(line.split()[-1])
    return (camera_processes)


def find_pid_for_process(device, processes):
    result = adbcmd(device, 'shell "ps -A"')
    camera_processes = {}
    for line in result:
        if line.split()[-1] in processes:
            camera_processes[line.split()[1]] = line.split()[-1]
    return (camera_processes)


def cal_dmabuf(dmabuf_map):
    # input a map of dmabuf, output shared RAM size in dmabuf, pss per process in dmabuf
    # Use for MTK to replace EGL size, if EGL size use rss instead of pss
    Inode_list = []
    dmabuf_result = {}
    for process, value in dmabuf_map.items():
        Inode_list += value
    Inode_list = [i[0] for i in Inode_list]
    shared_Inode_list = [i for i, count in Counter(Inode_list).items() if count > 1]
    shared_buffer_list = [i[1] for i in dmabuf_map[process] if i[0] in shared_Inode_list]
    dmabuf_result['shared'] = sum(shared_buffer_list) / 1024
    for process, value in dmabuf_map.items():
        private_buffer_list = [i[1] for i in value if i[0] not in shared_Inode_list]
        private_result = sum(private_buffer_list) / 1024
        dmabuf_result[process] = private_result + dmabuf_result['shared'] / len(dmabuf_map)
    return dmabuf_result


def parse_and_match_performances(performances):
    # Get a dict of performances from different processes and match them based on sampling timestamp.
    # For example, if time between samples is 50 ms, then if the first sample for a process measures 100 MB,
    # and next sample is seen 200 ms after, the 100 MB value will be used for all the samples between first
    # sample to the next new sample. If there are multiple samles in 50 ms, pick the largest one for the
    # samle. Could consider to make it a linear change, but this is no better than this direct sample.
    all_sample_timestamp = []
    updated_perfs = {}
    others_processes_list = []
    for p in performances:
        default_pid = 0
        if p != 'others':
            for sample in performances[p]['system']:
                if 'processes' in sample:
                    if 'time' in sample['processes'][p]:
                        all_sample_timestamp.append(sample['processes'][p]['time'])
                    else:
                        continue
                    if 'pid' in performances[p]['system'][0]['processes'][p]:
                        default_pid = performances[p]['system'][0]['processes'][p]['pid']
            updated_perfs[p] = dict(pss=0, uss=0, memory=dict(native=dict(), other=dict()), memory_other=[],
                                    pid=default_pid)
        else:
            first_valid_perf_data = {}
            for sample in performances['others']['system']:
                if 'processes' in sample:
                    if not first_valid_perf_data:
                        first_valid_perf_data = sample.copy()
                    for process, value in sample['processes'].items():
                        if process not in others_processes_list:
                            others_processes_list.append(process)
                        if 'time' in value:
                            all_sample_timestamp.append(sample['processes'][process]['time'])
                        else:
                            continue
                        if 'pid' in first_valid_perf_data['processes'][process]:
                            default_pid = first_valid_perf_data['processes'][process]['pid']
                        if process not in updated_perfs:
                            updated_perfs[process] = dict(pss=0, uss=0, memory=dict(native=dict(), other=dict()),
                                                          memory_other=[], pid=default_pid)

    all_sample_timestamp = sorted(all_sample_timestamp)
    samples_start = samples_now = all_sample_timestamp[0]
    samples_end = all_sample_timestamp[-1]
    result = {}
    result['system'] = []
    while samples_end > samples_now:
        for p in performances:
            if p != 'others':
                samples_on_time = [i['processes'][p] for i in performances[p]['system'] if ('processes' in i and
                                                                                            'time' in i['processes'][
                                                                                                p] and samples_now <
                                                                                            i['processes'][p][
                                                                                                'time'] < samples_now + time_between_samples)]
                if len(samples_on_time) == 1:
                    updated_perfs[p] = samples_on_time[0].copy()
                elif len(samples_on_time) > 1:
                    max_pss = 0
                    for sample in samples_on_time:
                        if sample['pss'] > max_pss:
                            updated_perfs[p] = sample.copy()
            else:
                for process in others_processes_list:
                    samples_on_time = [i['processes'][process] for i in performances['others']['system'] if
                                       ('processes' in i and
                                        'time' in i['processes'][process] and samples_now < i['processes'][process][
                                            'time'] < samples_now + time_between_samples)]
                    if len(samples_on_time) == 1:
                        updated_perfs[process] = samples_on_time[0].copy()
                    elif len(samples_on_time) > 1:
                        max_pss = 0
                        for sample in samples_on_time:
                            if sample['pss'] > max_pss:
                                updated_perfs[process] = sample.copy()
        result['system'].append(dict(time=samples_now, processes=updated_perfs.copy()))
        samples_now += time_between_samples
    return result


def get_max_memory_usage(device, performance_data, camera_processes):
    max_memory = 0
    max_dmabuf_memory = 0
    max_processes_memory_map = {}
    max_dmabuf_memory_map = {}
    all_samples_data = []
    processes_detail = {}
    processes_detail['overall'] = []
    replace_EGL_with_dmabuf = False
    remove_EGL_for_qc = False
    high_kernel_v = False
    if is_mtk_device(device):
        count_dmabuf_in_overall = False  # Still calculate dmabuf but not count in overall usage, as shared buffer is already counted into different processes
        kernel_v = adbcmd(device, 'shell cat /proc/version')
        kernel_v = kernel_v[0].split(' ')[2].split('.')
        if (int(kernel_v[0]) == 5 and int(kernel_v[1]) >= 10) or int(kernel_v[0]) > 5:
            high_kernel_v = True
    else:
        count_dmabuf_in_overall = True
    for process in camera_processes:
        processes_detail[process] = []
    # print('free ram,camera ram,dmabuf')

    for sample in performance_data['system']:
        bad_sample = False
        processes = sample['processes']
        sample_processes_memory = 0
        sample_dmabuf_memory = 0
        sample_EGL_memory = 0
        sample_dmabuf_memory_map = {}
        sample_process_memory_map = {}
        sample_dmabuf_memory_list = []

        for process in processes:
            try:
                # pid = processes[process]['pid']
                process_pss = processes[process].get('pss', 0)
                if process_pss == 0 and process == "cameraserver":
                    # Skip sample if one of the process recorded memory usage of 0 to ensure all samples are corrected by dmabuf
                    raise Exception
                process_memory = process_pss / 1024
                sample_process_memory_map[process] = process_memory
                sample_processes_memory += process_memory
                process_detail_memory = {}
                process_detail_memory['overall'] = process_memory
                process_detail_memory['Native Heap'] = processes[process]["memory"]["native"].get('pss',
                                                                                                  0) / 1024 if "native" in \
                                                                                                               processes[
                                                                                                                   process][
                                                                                                                   "memory"] else 0
                process_detail_memory['Dalvik Heap'] = processes[process]["memory"]["dalvik"].get('pss',
                                                                                                  0) / 1024 if "dalvik" in \
                                                                                                               processes[
                                                                                                                   process][
                                                                                                                   "memory"] else 0
                process_detail_memory['Dalvik Other'] = 0
                process_detail_memory['Stack'] = 0
                process_detail_memory['Cursor'] = 0
                process_detail_memory['Ashmem'] = 0
                process_detail_memory['Gfx dev'] = 0
                process_detail_memory['Other dev'] = 0
                process_detail_memory['.so mmap'] = 0
                process_detail_memory['.jar mmap'] = 0
                process_detail_memory['.apk mmap'] = 0
                process_detail_memory['.ttf mmap'] = 0
                process_detail_memory['.dex mmap'] = 0
                process_detail_memory['.oat mmap'] = 0
                process_detail_memory['.art mmap'] = 0
                process_detail_memory['Other mmap'] = 0
                process_detail_memory['EGL mtrack'] = 0
                process_detail_memory['GL mtrack'] = 0
                process_detail_memory['Other mtrack'] = 0
                for pp in processes[process]["memory_other"]:
                    process_detail_memory[pp['label']] = pp.get('pss', 0) / 1024
                processes_detail[process].append(process_detail_memory.copy())
                sample_EGL_memory += process_detail_memory['EGL mtrack']

                if 'dmabuf' in processes[process]:
                    sample_dmabuf_memory_map[process] = processes[process]['dmabuf']
                    sample_dmabuf_memory_list += processes[process]['dmabuf']
            except:
                # print("Sample error, discard this sample")
                bad_sample = True
                break
        if bad_sample:
            continue

        if sample_dmabuf_memory_list:
            uniq_pid_dmabuf = [list(i) for i in set(tuple(i) for i in sample_dmabuf_memory_list)]
            sample_dmabuf_memory = round(sum([i[1] for i in uniq_pid_dmabuf]) / 1024, 2)
        else:
            sample_dmabuf_memory = 0

        if not count_dmabuf_in_overall and sample_dmabuf_memory_list and high_kernel_v:
            # check to see if EGL cal is wrong on MTK products
            if sample_EGL_memory >= sample_dmabuf_memory * 1.1 or (
                    sample_EGL_memory - sample_dmabuf_memory > 50) or replace_EGL_with_dmabuf:  # Allow 10% or less than 50MB difference
                replace_EGL_with_dmabuf = True
                dmabuf_result = cal_dmabuf(sample_dmabuf_memory_map)
                for process in dmabuf_result:
                    if process != 'shared':
                        sample_processes_memory -= processes_detail[process][-1]['overall']
                        processes_detail[process][-1]['overall'] = (processes_detail[process][-1]['overall'] -
                                                                    processes_detail[process][-1]['EGL mtrack'] +
                                                                    dmabuf_result[process])
                        processes_detail[process][-1]['EGL mtrack'] = dmabuf_result[process]
                        sample_process_memory_map[process] = processes_detail[process][-1]['overall']
                        sample_processes_memory += processes_detail[process][-1]['overall']

        if count_dmabuf_in_overall and sample_dmabuf_memory:
            # for QC products, check to see if EGL is already counted in processes
            if sample_EGL_memory > 10 or remove_EGL_for_qc:
                remove_EGL_for_qc = True
                # before_change = 0
                # after_change = 0
                for process in processes_detail:
                    if process != 'shared':
                        # before_change += processes_detail[process][-1]['overall']
                        if processes_detail[process] and 'EGL mtrack' in processes_detail[process][-1]:
                            sample_processes_memory -= processes_detail[process][-1]['overall']
                            processes_detail[process][-1]['overall'] -= processes_detail[process][-1]['EGL mtrack']
                            processes_detail[process][-1]['EGL mtrack'] = 0
                            sample_process_memory_map[process] = processes_detail[process][-1]['overall']
                            sample_processes_memory += processes_detail[process][-1]['overall']
                        # after_change += processes_detail[process][-1]['overall']
                # print("before change: {0}, after change: {1}, reduced {2}".format(before_change,after_change,after_change-before_change))

        if count_dmabuf_in_overall:
            sample_memory = sample_dmabuf_memory + sample_processes_memory
        else:
            sample_memory = sample_processes_memory

        if sample_memory > max_memory:
            max_memory = sample_memory
            max_processes_memory_map = sample_process_memory_map
            max_dmabuf_memory = sample_dmabuf_memory
            max_dmabuf_memory_map = sample_dmabuf_memory_map

        # print(str(round(sample['free_memory']/1024,2))+','+str(round(sample_memory,2))+','+str(round(sample_dmabuf_memory,2)))
        sample_process_memory_map.update(dmabuf=sample_dmabuf_memory, overall=sample_memory)
        processes_detail['overall'].append(sample_process_memory_map.copy())
        all_samples_data.append(sample_process_memory_map.copy())

    return [max_memory, max_processes_memory_map, max_dmabuf_memory, max_dmabuf_memory_map, all_samples_data,
            processes_detail, replace_EGL_with_dmabuf, remove_EGL_for_qc]


def process_cpu_usage(performance):
    # Print overall cpu usage + overall camera cpu usage
    print("overall cpu,camera cpu")
    for p in performance['system']:
        overall_cpu = p['cpu_usage']
        camera_cpu = 0
        for i in p['processes']:
            camera_cpu += p['processes'][i]['cpu_usage']
        print(str(round(overall_cpu, 2)) + ',' + str(round(camera_cpu, 2)))


def is_mtk_device(device):
    result = adbcmd(device, "shell getprop Build.BRAND")
    if result:
        return result[0].strip().lower() == 'mtk'
    result = adbcmd(device, "shell getprop ro.boot.hardware")
    return result[0].strip().lower() == 'mtk'


def get_product(device):
    device_product = adbcmd(device, "shell getprop ro.boot.device")[0].strip()
    if not device_product:
        device_product = adbcmd(device, "shell getprop ro.product.name")[0].strip()
        if not device_product:
            device_product = adbcmd(device, "shell getprop ro.vendor.hw.device")[0].strip()
            if not device_product:
                device_product = ''
    return device_product


def int_value(value):
    if len(value) > 0 and value != 'N/A':
        return int(value)
    return 0


def calculate_mb(dividend):
    """
    Calculate the value in MB by dividing the given value by 1024.
    :param dividend: The value to be converted, in KB.
    :return: The value in MB as an integer.
    """
    result = dividend // 1024  # Integer division
    return result


def split_last_samples(data, last_n, section_size):
    last_samples = data[-last_n:]
    if last_n % section_size != 0:
        raise ValueError(f"Cannot split {last_n} samples into sections of {section_size} evenly.")

    num_sections = last_n // section_size
    sections = [last_samples[i * section_size:(i + 1) * section_size] for i in range(num_sections)]
    return sections


def check_growth(data, section_growth_expectation, growth_ratio):
    sections = len(data)
    seg_stats = []
    for seg in data:
        if not seg:
            continue
        avg = sum(seg) / len(seg)
        max_val = max(seg)
        min_val = min(seg)
        seg_stats.append((avg, max_val, min_val))

    growth_success = 0

    # check average growth per section
    avg_growth = [
        seg_stats[i][0] > seg_stats[i - 1][0] * section_growth_expectation or seg_stats[i][0] - seg_stats[i - 1][0] > 10
        for i in range(1, sections)]
    if sum(avg_growth) / len(avg_growth) >= growth_ratio:
        growth_success += 1

    # check max growth per section
    max_growth = [
        seg_stats[i][1] > seg_stats[i - 1][1] * section_growth_expectation or seg_stats[i][1] - seg_stats[i - 1][1] > 10
        for i in range(1, sections)]
    if sum(max_growth) / len(max_growth) >= growth_ratio:
        growth_success += 1

    # check min growth per section
    min_growth = [
        seg_stats[i][2] > seg_stats[i - 1][2] * section_growth_expectation or seg_stats[i][2] - seg_stats[i - 1][2] > 10
        for i in range(1, sections)]
    if sum(min_growth) / len(min_growth) >= growth_ratio:
        growth_success += 1

    return growth_success, seg_stats


def has_infinite_growth_trend(data, section_size=100, growth_ratio=0.8):
    # Try to detect if there is a memory leak by looking at the data if has a trend of unlimited growing
    section_growth_expectation = section_size / 100 * 0.1 + 1

    if len(data) < 20:
        return False

    trimmed_data = []
    for i, value in enumerate(data):
        if value > 0:
            trimmed_data = data[i:]
            break

    if len(trimmed_data) < 300:
        return False

    # split all data into sections (100 samples per section) and check if there is leak
    n = len(trimmed_data)
    sections = n // section_size
    segments = split_last_samples(trimmed_data, sections * section_size, section_size)
    leak_result_by_100_samples, seg_stats_100_samples = check_growth(segments, section_growth_expectation, growth_ratio)

    # split all data into 4 sections and check if there is leak
    segment_length = n // 4
    segments = [
        trimmed_data[:segment_length],
        trimmed_data[segment_length:2 * segment_length],
        trimmed_data[2 * segment_length:3 * segment_length],
        trimmed_data[3 * segment_length:]
    ]
    leak_result_4_sections, seg_stats_4_sections = check_growth(segments, section_growth_expectation, growth_ratio)

    return leak_result_by_100_samples >= 2 or leak_result_4_sections >= 2


def get_total_memory(value):
    """
    Calculate the total memory value based on input criteria.
    :param value: The memory value to be evaluated.
    :return: The adjusted memory value.
    """
    try:
        integer_value = int(value)
        if integer_value < 2048:
            result = 2048
        elif integer_value < 3072:
            result = 3072
        elif integer_value < 4096:
            result = 4096
        elif integer_value < 6144:
            result = 6144
        elif integer_value < 8192:
            result = 8192
        elif integer_value < 12288:
            result = 12288
        elif integer_value < 16384:
            result = 16384
        else:
            result = integer_value
        return result
    except ValueError:
        raise ValueError("Invalid input. Please provide a numeric value.")


def get_free_normalized_ram():
    print(
        "Please make sure device is booted for 10 mins and no apps launched. Device should be in homescreen and unlocked.")
    print("Script will kill all running process in the background.")
    print("Detailed requirement is mentioned in https://idart.mot.com/browse/KPITEST-489564")
    device = get_device()
    uptime = adbcmd(device, "shell uptime")
    print("Device uptime: " + uptime[0].strip('\n'))
    adbcmd(device, "shell am kill-all")
    time.sleep(3)
    adbcmd(device, "shell am kill-all")  # Run twice to follow platform team script v2.0.20250117
    print("Applied kill-all, sleep 60s before read MemAvailable...\n")
    time.sleep(60)  # Wait 60s, follow instruction in script v2.0.20250618
    meminfo = adbcmd(device, "shell cat /proc/meminfo")
    memTotal = 0
    memAvailable = 0
    for line in meminfo:
        if 'MemTotal:' in line:
            match = re.search(r"MemTotal:\s+(\d+)\s+kB", line)
            memTotal = int(match.group(1))
        elif 'MemAvailable:' in line:
            match = re.search(r"MemAvailable:\s+(\d+)\s+kB", line)
            memAvailable = int(match.group(1))
    dumpsys = adbcmd(device, "shell dumpsys -t 30 meminfo -S")
    zramphysicaldata = 0
    zramswapdata = 0
    for line in dumpsys:
        if "ZRAM" in line:
            matches = re.findall(r"(\d{1,3}(?:,\d{3})*)K", line)
            extracted_numbers = [int(num.replace(",", "")) for num in matches[:2]]
            if extracted_numbers:
                zramphysicaldata = extracted_numbers[0]
                zramswapdata = extracted_numbers[1]
    nonSwapAvailable = memAvailable + zramphysicaldata - zramswapdata
    # zram_ratio = round(zramswapdata / zramphysicaldata, 2)
    # zram_ratio_100 = zram_ratio * 100 / 1
    zram_ratio_100 = 266
    resultTotal = get_total_memory(calculate_mb(memTotal))
    resultNonSwapAvailableMB = calculate_mb(nonSwapAvailable)
    resultmemAvailableMB = calculate_mb(memAvailable)
    resultnormalizedavaialble = round(resultNonSwapAvailableMB + zram_ratio_100 - 100)
    print("Total RAM: {0} MB, MemAvailable: {1} MB, Normalized MemAvailable: {2} MB.\n".format(resultTotal,
                                                                                               resultmemAvailableMB,
                                                                                               resultnormalizedavaialble))

    med_ram_pressure = 1000
    high_ram_pressure = 750
    if resultTotal > 8000:
        med_ram_pressure = 2000
        high_ram_pressure = 1500
    pressure_to_add_for_med = (resultnormalizedavaialble - med_ram_pressure) * 1000 / 8
    pressure_to_add_for_high = (resultnormalizedavaialble - high_ram_pressure) * 1000 / 8
    no_pressure_value = adbcmd(device, "shell cat /sys/kernel/tracing/buffer_size_kb")
    print(
        'To add Medium RAM pressure (avaiable {0} MB), use this command: adb shell "echo {1} > /sys/kernel/tracing/buffer_size_kb"'.format(
            med_ram_pressure, int(pressure_to_add_for_med)))
    print(
        'To add High RAM pressure (avaiable {0} MB), use this command: adb shell "echo {1} > /sys/kernel/tracing/buffer_size_kb"'.format(
            high_ram_pressure, int(pressure_to_add_for_high)))
    print('To reset RAM pressure, use this command: adb shell "echo {0} > /sys/kernel/tracing/buffer_size_kb"'.format(
        no_pressure_value[0].strip()))


def main(set_camera_process, slow_sample):
    print("Using dmabuf_dump to acquire camera process shared memory and gather full memory KPI (require root!).")
    device = get_device()
    time.sleep(2)
    product_moto_result = False
    motcamera_package = ""
    package_list = adbcmd(device, "shell pm list packages {}".format(MOTO_CAMERA3_PACKAGE))
    if len(package_list) > 0:
        product_moto_result = True
        motcamera_package = MOTO_CAMERA3_PACKAGE
    else:
        package_list = adbcmd(device, "shell pm list packages {}".format(MOTO_CAMERA5_PACKAGE))
        if len(package_list) > 0:
            product_moto_result = True
            motcamera_package = MOTO_CAMERA5_PACKAGE

    # The 'options' argument defines the behavior of the collector
    options = {
        'delay': .05,
        'cpu_frequency': False,
        'cpu_usage': False,
        'memory': 'dumpsys',
        'free_memory': False,
        'ion': False,
        'showmap': None,
        'dmabuf': True,
        'fd_count': False,
        'thermal': False,
        'battery': False,
        'current_drain': False,
        'process_list': []
    }

    # Do not calculate dmabuf for mtk product
    product_name = get_product(device)
    if product_name in DEVICES_ION_OPT_OUT:
        options['dmabuf'] = False
    if set_camera_process:
        options['process_list'] = set_camera_process.split(',')

    if not options['process_list']:
        if product_moto_result:
            forground_camera_process = motcamera_package
        else:
            forground_camera_process = 'camera'
        while not is_camera_foreground(device, forground_camera_process):
            print("Please launch camera app so script could get the list of camera processes...")
            time.sleep(2)
        camera_processes = get_camera_process(device)
        options['process_list'] = camera_processes
    else:
        camera_processes = options['process_list']
    max_dmabuf = 0
    max_memory = 0
    max_dmabuf_Inode = ''
    print("Checking memory for {0} processes:".format(len(camera_processes)))
    for process in camera_processes:
        print(process)
    if not set_camera_process:
        if ('com.motorola.camera3:postProcService' not in camera_processes and
                'com.motorola.camera2:postProcService' not in camera_processes and
                'com.motorola.camera4:postProcService' not in camera_processes and
                motcamera_package != MOTO_CAMERA5_PACKAGE):
            print(
                "WARNING!!! postProcService is not in the list of running processes, consider to restart the script while camera running for a few seconds.\n")

    # Create a Collector object associated with this particular device
    collector = androidperf.Collector(device)

    # Start the data collection
    go_fancy = True
    collector.start(options, start_paused=False, go_fancy=go_fancy)

    print("let's start a trial run (wait for 5 seconds)...")
    time.sleep(5)
    performance = collector.stop()
    if not performance['system']:
        print("Do not go fancy... let's go old fashioned (slower sampling)")
        go_fancy = False
    else:
        print("Performance collection runs as expected")

    print("\n[INFO] You may choose to close camera app now, if you want to measure startup RAM usage.")
    time.sleep(5)

    if not slow_sample:
        collectors = {}
        unimportant_processes_to_check = []
        for p in camera_processes:
            if p in unimportant_camera_processes:
                unimportant_processes_to_check.append(p)
                continue
            options['process_list'] = [p]
            collectors[p] = androidperf.Collector(device)
            collectors[p].start(options, start_paused=False, go_fancy=go_fancy, skip_setup=True)
            print("Started performance collector for " + p)
        if unimportant_processes_to_check:
            options['process_list'] = unimportant_processes_to_check
            collectors['others'] = androidperf.Collector(device)
            collectors['others'].start(options, start_paused=False, go_fancy=go_fancy, skip_setup=True)
            print("Started performance collector for " + str(unimportant_processes_to_check))
    else:
        collector.start(options, start_paused=False, go_fancy=go_fancy)

    # Perform manual test, stop at 30 mins by default
    try:
        elapsed_time = 0
        all_memory_usage_result = []
        all_samples_data = []
        test_start_time = time.time()
        print(
            "\n[INFO] Please manually perform actions on the camera app now (eg. launch camera, tap shutter or wait in idle...)")
        if not slow_sample:
            print(
                "If device performance is impacted too much (slow down when this tool is running, obvious on low end products), you may use -s to rerun this tool with lighter sampling rate.")

        # ========== 拍摄+退出相机返回主界面 操作提示 ==========
        input("\n[ACTION REQUIRED] 请你现在完成手动拍摄操作，拍摄完成后**退出相机APP返回手机主界面**，再按回车键继续...")
        print("\n开始等待2分钟（120秒），期间持续采集内存数据...")
        wait_seconds = 120
        for i in range(wait_seconds, 0, -1):
            sys.stdout.write(f"等待倒计时: {i}秒\r")
            sys.stdout.flush()
            time.sleep(1)
        print("\n2分钟等待完成，继续后续数据采集...")
        # ========== 操作提示结束 ==========

        while (elapsed_time / 60 < MAX_RUN_TIME):
            elapsed_time = int((time.time() - test_start_time))
            sys.stdout.write(
                "Test running for {0} seconds, press Ctrl+C to stop performance data collection...\r".format(
                    elapsed_time))
            sys.stdout.flush()
            time.sleep(1)
        print("Reached maximum execution time!")
    except KeyboardInterrupt:
        elapsed_time = int((time.time() - test_start_time))
        print("\nTest stopped!")

    print("Looking for max memory usage...")
    # Stop the data collection and return the collected data
    if not slow_sample:
        performances = {}
        min_samples = 5000
        for p in camera_processes:
            if p in unimportant_processes_to_check:
                continue
            performances[p] = collectors[p].stop()
            print("Stopped performance collector for " + p)
            if len(performances[p]['system']) < min_samples and len(performances[p]['system']) != 0:
                min_samples = len(performances[p]['system'])
        if unimportant_processes_to_check:
            performances['others'] = collectors['others'].stop()
            print("Stopped performance collector for " + str(unimportant_processes_to_check))
        performance = parse_and_match_performances(performances)
    else:
        performance = collector.stop()

    max_memory, max_processes_memory_map, max_dmabuf_memory, max_dmabuf_memory_map, all_samples_data, processes_detail, replace_EGL_with_dmabuf, remove_EGL_for_qc = get_max_memory_usage(
        device, performance, camera_processes)
    if options['cpu_frequency']:
        process_cpu_usage(performance)

    if options['dmabuf']:
        print("\nShared memory allocation (when overall Max memory usage is met):\nSize(KB)\t|\tCount")
    uniq_Inode_buffer = []
    pid_Inode_map = {}
    for pid, value in max_dmabuf_memory_map.items():
        uniq_Inode_buffer += value
        pid_Inode_map[pid] = [i[0] for i in value]

    uniq_Inode_buffer = [list(i) for i in set(tuple(i) for i in uniq_Inode_buffer)]
    all_buffer_size = [i[1] for i in uniq_Inode_buffer]
    uniq_buffer_size = sorted(list(set(all_buffer_size)), reverse=True)
    counter_buffer = Counter(all_buffer_size)
    if options['dmabuf']:
        dmabuf_count_to_csv = []
        for buffer_size in uniq_buffer_size:
            print(str(buffer_size) + '\t\t|\t' + str(counter_buffer[buffer_size]))
            dmabuf_count_to_csv.append(str(buffer_size) + ',' + str(counter_buffer[buffer_size]) + '\n')

    all_Inodes = sorted(list(set([i[0] for i in uniq_Inode_buffer])))
    lines_to_save = []
    for inode in all_Inodes:
        all_pids_using_the_memory = [i for i in pid_Inode_map if inode in pid_Inode_map[i]]
        pid_usage = ','.join(all_pids_using_the_memory)
        shared_memory = [i[1] for i in uniq_Inode_buffer if i[0] == inode][0]
        dmabuf_name = [i[2] for i in uniq_Inode_buffer if i[0] == inode][0].replace(",", ".")
        lines_to_save.append([inode, shared_memory, dmabuf_name, pid_usage])

    lines_to_save = sorted(lines_to_save, key=itemgetter(1), reverse=True)  # Sort by shared_memory size
    csv_detail_file = "shared_memory.csv"
    with open(csv_detail_file, "w") as f:
        f.write('Max Memory usage(MB): {0}\n'.format(round(max_memory, 2)))
        if is_mtk_device(device):
            f.write("Note: This is MTK product, dmabuf is not added to overall memory usage," +
                    " as shared buffer is already distributed in different processes\n")
        f.write("All memory usage samples\n")
        process_to_write = ["dmabuf"] + camera_processes + ["overall"]
        f.write(",".join(process_to_write) + "\n")
        for line in all_samples_data:
            nline = []
            for p in process_to_write:
                if p in line:
                    nline.append(str(round(line[p], 2)))
                else:
                    nline.append("")
            nline = ",".join(nline) + "\n"
            f.write(nline)
        f.write('\n')
        if options['dmabuf']:
            f.write("Shared usage count per block size (when overall Max memroy usage is met):\n")
            f.write('size(KB),count\n')
            for line in dmabuf_count_to_csv:
                f.write(line)
            f.write('\n')
            f.write("Shared usage (MB) (when overall Max memory usage is met): " + str(max_dmabuf_memory) + "\n")
            f.write('Inode,size(KB),Dmabuf_name,Process\n')
            for line in lines_to_save:
                line = ','.join([str(i) for i in line])
                f.write(line + '\n')
        print("Detailed memory allocation result saved to " + str(csv_detail_file))

    # Process and acquire max memory usage
    number_of_samples = len(performance['system'])
    if not slow_sample:
        sample_frequency = round(elapsed_time / min_samples, 2)
    else:
        sample_frequency = round(elapsed_time / number_of_samples, 2)
    print("\nOverall maximum memory usage: {0} MB".format(round(max_memory, 2)))
    print("Memory Used(MB)\t|\tProcess")
    if is_mtk_device(device):
        print("(" + str(max_dmabuf_memory) + ")\t|\tdmabuf (shared, MTK not counted in overall usage)")
    else:
        print(str(max_dmabuf_memory) + "\t\t|\tdmabuf (shared)")
    printed_processes = []
    for line in expected_print_sequence:
        if line in max_processes_memory_map:
            print(str(round(max_processes_memory_map[line], 2)) + '\t\t|\t' + str(line))
            printed_processes.append(line)
    for process, value in max_processes_memory_map.items():
        if process not in ['dmabuf', 'overall'] and process not in printed_processes:
            print(str(round(value, 2)) + '\t\t|\t' + str(process))
    print("\n{0} samples collected, sample rate is {1}s per sample (for slowest sampled process).".format(
        number_of_samples, sample_frequency))
    if replace_EGL_with_dmabuf:
        print("[INFO] Found EGL RAM calculation error, replaced EGL usage by dmabuf share.")
    if remove_EGL_for_qc:
        print(
            "[INFO] Found EGL over count for QC products (count twice in process and dmabuf), removed EGL count in individual process.")
    if max_dmabuf_memory == 0:
        print(
            "dmabuf memory reading is 0, most likely caused by no root permission. Please acquire root permission and rerun the test.")

    # Detect memory leak, only execute when data collected for more than 30s
    if elapsed_time >= 30:
        if elapsed_time < 60:
            print("To better check memory leak, suggest to run test for at least 60s.")
        leaked = False
        for process in camera_processes:
            for p in meminfo_check_for_leak:
                data = [i[p] for i in processes_detail[process]]
                leak_result = has_infinite_growth_trend(data)
                leaked = leaked or leak_result
                if leak_result:
                    print(f"{RED}[WARNING]{RESET} Potential memory leak detected in {process}:{p}")
        if max_dmabuf_memory != 0:
            leak_result = has_infinite_growth_trend([i["dmabuf"] for i in all_samples_data])
            leaked = leaked or leak_result
            if leak_result:
                print(f"{RED}[WARNING]{RESET} Potential memory leak detected in dmabuf")
        if not leaked:
            print(f"{GREEN}NO LEAK FOUND!{RESET} (It is suggested to run 120s test to confirm a memory leak)")
        else:
            print("Please check shared_memory.csv for details.")
    else:
        print(
            "Not checked for memory leak - if desire to check memory leak, please collect memory data for more than 30s (longer the better).")


def config_parser():
    parser = argparse.ArgumentParser(prog='memory_kpi_reader',
                                     description='Motorola Mobility - Camera Tools - Read performance data for camera processes')
    parser.add_argument('-c', '--camera_process',
                        help='Give certain camera process to be checked, separate by comma. Without this option, test will search for running process in foreground based on keywork "camera"',
                        type=str)
    parser.add_argument('-s', '--slow_sampling',
                        help='Less memory result samples (traditional way), less impact on device performance, but result may be less accurate',
                        action='store_true')
    parser.add_argument('-f', '--free_ram', help='Read device free RAM (need device freshly boot up)',
                        action='store_true')
    args = parser.parse_args()
    if args.slow_sampling:
        slow_sample = True
    else:
        slow_sample = False
    free_ram = args.free_ram if args.free_ram else False
    set_camera_process = args.camera_process if args.camera_process else ''
    return set_camera_process, slow_sample, free_ram


if __name__ == "__main__":
    set_camera_process, slow_sample, free_ram = config_parser()
    if free_ram:
        get_free_normalized_ram()
        sys.exit(0)
    else:
        main(set_camera_process, slow_sample)