import functools
import gzip
import itertools
import json
import multiprocessing
import os
import re
import shlex
import socket
import subprocess
import threading
import time
import logging

_logger = logging.getLogger(__name__)

_ADB_LINESEP = '\n'

_ANDROIDPERF_SH = os.path.join(os.path.abspath(os.path.dirname(__file__)), 'resources', 'androidperf.sh')
_SHOWMAP = os.path.join(os.path.abspath(os.path.dirname(__file__)), 'resources', 'showmap_{}')
_DMABUF_DUMP = os.path.join(os.path.abspath(os.path.dirname(__file__)), 'resources', 'dmabuf_dump')
_DEVICE_PATH_SHOWMAP = '/data/data/showmap'
_DEVICE_PATH_DEFAULT_SHOWMAP = '/system/bin/showmap'
_DEVICE_PATH_DMABUF_DUMP = '/system/bin/dmabuf_dump'
_DEVICE_PATH_DEFAULT_DMABUF_DUMP = '/system/bin/dmabuf_dump'

# According to fabiofmm, the correct behavior is to only push the showmap file if it does not exist by default
_ALWAYS_PUSH_SHOWAP_FILE = False

_SOPB = '##########START_OF_PEFORMANCE_BLOCK##########' + _ADB_LINESEP
_EOPB = '##########END_OF_PEFORMANCE_BLOCK##########' + _ADB_LINESEP
_SOB_PREFIX = '<<<<<<<<<<'
_EOB = '>>>>>>>>>>' + _ADB_LINESEP

_ADB_HOST = '127.0.0.1'
_ADB_PORT = 5037
_ADB_WAIT = 3.0

_DATA_BUFSIZE = 1024
_LOGS_BUFSIZE = 4096

_SOCKET_TIMEOUT = 1.0
_POLL_TIMEOUT = 10.0
_JOIN_TIMEOUT = 1.0


def _clamp(value, minimum, maximum):
    return min(max(value, minimum), maximum)


def _set_if_true(d, key, value):
    if value:
        d[key] = value


def _send_request(sock, request):
    sock.send(bytes('{0:04x}{1}'.format(len(request), request), encoding='utf-8'))


def _recv_answer(sock):
    answer = sock.recv(4)
    if answer.decode(encoding='utf-8') == 'OKAY':
        return True
    if answer.decode(encoding='utf-8') == 'FAIL':
        length = int(sock.recv(4), 16)
        message = str(sock.recv(length))
        if message:
            _logger.debug('sock communication failure: ' + message)
    else:
        answer = str(answer)
        if answer:
            _logger.debug('sock protocol failure: ' + answer)
    return False


def _adb_shell_connect(serial, command):
    sock = socket.socket()
    sock.settimeout(_SOCKET_TIMEOUT)
    try:
        sock.connect((_ADB_HOST, _ADB_PORT))
        _send_request(sock, 'host:transport:{0}'.format(serial))
        if _recv_answer(sock):
            _send_request(sock, 'shell:{0}'.format(command))
            if _recv_answer(sock):
                return sock
    except (socket.timeout, socket.error, ValueError):
        pass
    sock.close()
    return None


def _adb_wait_for_device(serial, timeout):
    sock = socket.socket()
    sock.settimeout(_SOCKET_TIMEOUT)
    try:
        sock.connect((_ADB_HOST, _ADB_PORT))
        _send_request(sock, 'host:track-devices')
        if _recv_answer(sock):
            start = time.time()
            remaining_timeout = timeout
            while remaining_timeout > 0.0:
                sock.settimeout(remaining_timeout)
                length = int(sock.recv(4), 16)
                device_list = sock.recv(length).decode(encoding='utf-8') if length else ''
                if re.search('{0}\tdevice'.format(serial), device_list):
                    return True
                remaining_timeout = timeout - (time.time() - start)
    except (socket.timeout, socket.error, ValueError):
        pass
    finally:
        sock.close()
    return False


def _adb(serial, command, returncode=False, stdout=False, stderr=False):
    # Replacing to fix Windows backlash compatibility with shlex
    process = subprocess.Popen(shlex.split('adb -s {0} {1}'.format(serial, command).replace('\\', '\\\\')),
                               stdout=subprocess.PIPE if stdout else None,
                               stderr=subprocess.PIPE if stderr else None)
    (stdoutdata, stderrdata) = process.communicate()
    output = (process.returncode,) if returncode else ()
    if stdout:
        output += (stdoutdata,)
    if stderr:
        output += (stderrdata,)
    return output[0] if len(output) == 1 else output

def _sh(serial, command, returncode=False, stdout=False, stderr=False):
    # Replacing to fix Windows backlash compatibility with shlex
    process = subprocess.Popen(shlex.split('''adb -s {0} shell "{1}"'''.format(serial, command).replace('\\', '\\\\')),
                               stdout=subprocess.PIPE if stdout else None,
                               stderr=subprocess.PIPE if stderr else None)
    (stdoutdata, stderrdata) = process.communicate()
    output = (process.returncode,) if returncode else ()
    if stdout:
        output += (stdoutdata,)
    if stderr:
        output += (stderrdata,)
    return output[0] if len(output) == 1 else output

def _options_to_arguments(options):
    arguments = []
    if 'cpu_frequency' in options and options['cpu_frequency'] is True:
        arguments.append('-f')
    if 'cpu_usage' in options and options['cpu_usage'] is True:
        arguments.append('-u')
    if 'memory' in options:
        if options['memory'] is True or options['memory'] == 'dumpsys':
            arguments.append('-m dumpsys')
        elif options['memory'] == 'showmap':
            arguments.append('-m showmap')
    if 'showmap' in options and options['showmap']:
        arguments.append('-s "{0}"'.format(options['showmap']))
    if 'ion' in options and options['ion'] is True:
        arguments.append('-i')
    if 'thermal' in options and options['thermal'] is True:
        arguments.append('-t')
    if 'battery' in options and options['battery'] is True:
        arguments.append('-b')
    if 'free_memory' in options and options['free_memory'] is True:
        arguments.append('-e')
    if 'fd_count' in options and options['fd_count'] is True:
        arguments.append('-c')
    if 'dmabuf' in options and options['dmabuf'] is True:
        arguments.append('-d')
        arguments.append('-a "{0}"'.format(options['dmabuf_file']))
    if 'process_list' in options:
        arguments.append('-p "{0}"'.format(' '.join(options['process_list'])))
    return ' '.join(arguments)


def _calculate_cpu_usage(name, line, state):
    match = re.match(''.join([name] + [r' +([0-9]+)'] * 10 + [r'$']), line)
    if match:
        cpu_time = [int(x) for x in match.groups()]
        idle = sum(cpu_time[3:5])
        non_idle = sum(cpu_time[0:3] + cpu_time[5:8])
        total = idle + non_idle
        usage = 0.0
        if 'cpu_usage' not in state:
            state['cpu_usage'] = {}
        if name in state['cpu_usage']:
            idle_delta = idle - state['cpu_usage'][name]['idle']
            total_delta = total - state['cpu_usage'][name]['total']
            if total_delta != 0:
                usage = 100.0 * (total_delta - idle_delta) / total_delta
            if name == 'cpu':
                state['cpu_usage']['total_delta'] = total_delta
        state['cpu_usage'][name] = {'idle': idle, 'total': total}
        return _clamp(usage, 0.0, 100.0)
    return None


def _parse_proc_pid_stat(stat):
    match = re.match(''.join([r'([0-9]+) \((.*)\) ([RSDZT])', r' (-?[0-9]+)' * 49, r'$']), stat)
    if match:
        return {
            'pid': int(match.group(1)),
            'tcomm': match.group(2),
            'utime': int(match.group(14)),
            'stime': int(match.group(15)),
        }
    return None


def _calculate_proc_cpu_usage(stat, previous_stat, total_delta):
    if total_delta == 0:
        return 0.0
    usage = 100.0 * ((stat['utime'] + stat['stime']) - (previous_stat['utime'] + previous_stat['stime'])) / total_delta
    return _clamp(usage, 0.0, 100.0)


def _parse_cpu_frequency_block(block, entry):
    values = dict([tuple(x.split(':', 1)) for x in block.split(_ADB_LINESEP) if x])
    if '/sys/devices/system/cpu/present' in values:
        match = re.match(r'0-([0-9]+)$', values['/sys/devices/system/cpu/present'])
        if match:
            entry['cpu_frequency_current'] = []
            entry['cpu_frequency_maximum'] = []
            count = int(match.group(1)) + 1
            for i in range(count):
                cur_key = '/sys/devices/system/cpu/cpu{0}/cpufreq/scaling_cur_freq'.format(i)
                max_key = '/sys/devices/system/cpu/cpu{0}/cpufreq/scaling_max_freq'.format(i)
                current = 0
                maximum = 0
                if cur_key in values and max_key in values:
                    current = int(values[cur_key])
                    maximum = int(values[max_key])
                entry['cpu_frequency_current'].append(current)
                entry['cpu_frequency_maximum'].append(maximum)
            return True
    return False


def _parse_cpu_usage_block(block, entry, state):
    lines = [tuple(x.split(':', 1)) for x in block.split(_ADB_LINESEP) if x]
    values = dict([
        (k, functools.reduce(lambda x, y: x + [y[1]], g, []))
        for k, g in itertools.groupby(lines, lambda x: x[0])
    ])
    if '/proc/stat' in values:
        proc_stat = values['/proc/stat']
        line_count = len(proc_stat)
        if line_count > 1:
            usage = _calculate_cpu_usage('cpu', proc_stat[0], state)
            if usage is not None:
                entry['cpu_usage'] = usage
                entry['cpu_usage_cores'] = []
                cpu_index = 0
                while (cpu_index + 1) < line_count:
                    usage = _calculate_cpu_usage('cpu{0}'.format(cpu_index), proc_stat[cpu_index + 1], state)
                    if usage is None:
                        break
                    entry['cpu_usage_cores'].append(usage)
                    cpu_index += 1
                return True
    return False


def _parse_thermal_block(block, entry):
    entry['thermal'] = {}
    values = dict([tuple(x.split(':', 1)) for x in block.split(_ADB_LINESEP) if x])
    for key in values:
        match = re.match(r'/sys/class/thermal/thermal_zone([0-9]+)/type$', key)
        if match:
            type_ = values[key]
            temp_key = '/sys/class/thermal/thermal_zone{0}/temp'.format(match.group(1))
            if temp_key in values:
                temp = float(values[temp_key])
                while temp > 150:
                    temp /= 10
                entry['thermal'][type_] = temp
    return True


def _parse_battery_block(block, entry):
    entry['battery'] = {}
    values = dict([tuple(x.split(':', 1)) for x in block.split(_ADB_LINESEP) if x])
    if '/sys/class/power_supply/battery/capacity' in values:
        entry['battery']['capacity'] = int(values['/sys/class/power_supply/battery/capacity'])
    if '/sys/class/power_supply/battery/voltage_now' in values:
        entry['battery']['voltage'] = float(values['/sys/class/power_supply/battery/voltage_now']) / 1000
    if '/sys/class/power_supply/battery/InstatVolt' in values:
        entry['battery']['voltage'] = float(values['/sys/class/power_supply/battery/InstatVolt'])
    return True


def _ensure_process_entry_exists(entry, process):
    if 'processes' not in entry:
        entry['processes'] = {}
    if process not in entry['processes']:
        entry['processes'][process] = {}


def _parse_cpu_usage_process_block(name, block, entry, state):
    process = name[len('CPU_USAGE_PROCESS='):]
    values = dict([tuple(x.split(':', 1)) for x in block.split(_ADB_LINESEP) if x])
    process_stat = None
    for key in values:
        if re.match(r'/proc/([0-9]+)/stat$', key):
            process_stat = _parse_proc_pid_stat(values[key])
            break
    if process_stat is not None:
        threads_stat = {}
        for key in values:
            if re.match(r'/proc/([0-9]+)/task/([0-9]+)/stat$', key):
                thread_stat = _parse_proc_pid_stat(values[key])
                if thread_stat is not None:
                    threads_stat[thread_stat['pid']] = thread_stat
        total_delta = 0
        if 'cpu_usage' in state and 'total_delta' in state['cpu_usage']:
            total_delta = state['cpu_usage']['total_delta']
        previous_process_stat = None
        previous_threads_stat = {}
        if 'cpu_usage_process' in state and process in state['cpu_usage_process']:
            if True or 'process' in state['cpu_usage_process'][process]:
                if state['cpu_usage_process'][process]['process']['pid'] == process_stat['pid']:
                    previous_process_stat = state['cpu_usage_process'][process]['process']
                    if 'threads' in state['cpu_usage_process'][process]:
                        previous_threads_stat = state['cpu_usage_process'][process]['threads']
        usage = 0.0
        if previous_process_stat is not None:
            usage = _calculate_proc_cpu_usage(process_stat, previous_process_stat, total_delta)
        process_entry = {
            'pid': process_stat['pid'],
            'name': process_stat['tcomm'],
            'cpu_usage': usage,
            'threads': []
        }
        for key in threads_stat:
            thread_stat = threads_stat[key]
            usage = 0.0
            if key in previous_threads_stat:
                usage = _calculate_proc_cpu_usage(thread_stat, previous_threads_stat[key], total_delta)
            thread_entry = {
                'tid': thread_stat['pid'],
                'name': thread_stat['tcomm'],
                'cpu_usage': usage
            }
            process_entry['threads'].append(thread_entry)
        _ensure_process_entry_exists(entry, process)
        entry['processes'][process].update(process_entry)
        if 'cpu_usage_process' not in state:
            state['cpu_usage_process'] = {}
        if process not in state['cpu_usage_process']:
            state['cpu_usage_process'][process] = {}
        state['cpu_usage_process'][process]['process'] = process_stat
        state['cpu_usage_process'][process]['threads'] = threads_stat
        return True
    return False


def _meminfo_int(value):
    if len(value) > 0 and value != 'N/A':
        return int(value)
    return 0


def _parse_meminfo_checkin_v4(process, values, entry):
    if len(values) >= 200:
        process_entry = {'pss': 0, 'uss': 0}
        heap = {}
        for i in range(0, 2):
            heap_entry = {}
            _set_if_true(heap_entry,       'max', _meminfo_int(values[3 + 0 * 4 + i]))
            _set_if_true(heap_entry, 'allocated', _meminfo_int(values[3 + 1 * 4 + i]))
            _set_if_true(heap_entry,      'free', _meminfo_int(values[3 + 2 * 4 + i]))
            _set_if_true(heap, ['native', 'dalvik'][i], heap_entry)
        _set_if_true(process_entry, 'heap', heap)
        memory = {}
        for i in range(0, 3):
            process_entry['pss'] += _meminfo_int(values[15 + 0 * 4 + i]) + _meminfo_int(values[15 + 7 * 4 + i])
            process_entry['uss'] += _meminfo_int(values[15 + 4 * 4 + i]) + _meminfo_int(values[15 + 5 * 4 + i])
            memory_entry = {}
            _set_if_true(memory_entry,             'pss', _meminfo_int(values[15 + 0 * 4 + i]))
            _set_if_true(memory_entry,   'swappable_pss', _meminfo_int(values[15 + 1 * 4 + i]))
            _set_if_true(memory_entry,    'shared_dirty', _meminfo_int(values[15 + 2 * 4 + i]))
            _set_if_true(memory_entry,    'shared_clean', _meminfo_int(values[15 + 3 * 4 + i]))
            _set_if_true(memory_entry,   'private_dirty', _meminfo_int(values[15 + 4 * 4 + i]))
            _set_if_true(memory_entry,   'private_clean', _meminfo_int(values[15 + 5 * 4 + i]))
            _set_if_true(memory_entry,     'swapped_out', _meminfo_int(values[15 + 6 * 4 + i]))
            _set_if_true(memory_entry, 'swapped_out_pss', _meminfo_int(values[15 + 7 * 4 + i]))
            _set_if_true(memory, ['native', 'dalvik', 'other'][i], memory_entry)
        _set_if_true(process_entry, 'memory', memory)
        memory_other = []
        for i in range(0, 17):
            other_entry = {}
            _set_if_true(other_entry,             'pss', _meminfo_int(values[47 + 9 * i + 1]))
            _set_if_true(other_entry,   'swappable_pss', _meminfo_int(values[47 + 9 * i + 2]))
            _set_if_true(other_entry,    'shared_dirty', _meminfo_int(values[47 + 9 * i + 3]))
            _set_if_true(other_entry,    'shared_clean', _meminfo_int(values[47 + 9 * i + 4]))
            _set_if_true(other_entry,   'private_dirty', _meminfo_int(values[47 + 9 * i + 5]))
            _set_if_true(other_entry,   'private_clean', _meminfo_int(values[47 + 9 * i + 6]))
            _set_if_true(other_entry,     'swapped_out', _meminfo_int(values[47 + 9 * i + 7]))
            _set_if_true(other_entry, 'swapped_out_pss', _meminfo_int(values[47 + 9 * i + 8]))
            if other_entry:
                other_entry['label'] = values[47 + 9 * i + 0]
                memory_other.append(other_entry)
        _set_if_true(process_entry, 'memory_other', memory_other)
        _ensure_process_entry_exists(entry, process)
        entry['processes'][process].update(process_entry)
        entry['processes'][process]['pid'] = _meminfo_int(values[1])


def _parse_memory_process_dumpsys_block(name, block, entry):
    process = name[len('MEMORY_PROCESS_DUMPSYS='):]
    values = [x.split(',') for x in block.split(_ADB_LINESEP)]
    if len(values) == 3 and len(values[0]) == 3 and len(values[1]) > 3 and len(values[2]) == 1 and \
            values[0][0] == 'time' and values[2][0] == '':
        if values[1][0] == '4':
            _parse_meminfo_checkin_v4(process, values[1], entry)
            entry['processes'][process]['time'] = int(values[0][2])
    return True


def _parse_showmap_value(obj):
    match = re.match('^(.{8}) (.{8}) (.{8}) (.{8}) (.{8}) (.{8}) (.{8})(?: (.{8})(?: (.{8}))? (.{4}) (.*))?$', obj)
    if match is None:
        if obj:
            _logger.debug('showmap value:' + obj)
        return ['', '', '', '', '', '', '', '', '', '', '', '']
    return [x.strip() if x is not None else '' for x in match.groups()]


def _validate_showmap_values(values):
    lengths = [len(x) for x in values]
    if len(values) > 8 and min(lengths) == 11 and max(lengths) == 11:
        header = [' '.join(x).strip() for x in zip(values[0], values[1])]
        footer = [' '.join(x).strip() for x in zip(values[-4], values[-3])]
        swap_pss = header[8] == 'swapPSS'
        fields = ['virtual size', 'RSS', 'PSS', 'shared clean', 'shared dirty', 'private clean', 'private dirty',
                  'swap', ('swapPSS' if swap_pss else ''), '#', 'object']
        separator = ['--------', '--------', '--------', '--------', '--------', '--------', '--------', '--------',
                     ('--------' if swap_pss else ''), '----', '------------------------------']
        return header == fields and values[2] == separator and values[-5] == separator and footer == fields and \
            values[-2] == separator and values[-1][10] == 'TOTAL'
    return False


def _get_showmap_object_name(object_):
    # showmap truncates object to 128 characters so this can return an incorrect name under some circumstances
    if object_.endswith(' (deleted)'):
        object_ = object_[:-len(' (deleted)')]
    if object_.startswith(('[heap]', '[anon:libc_malloc]')):
        return 'Native Heap'
    elif object_.startswith('[stack'):
        return 'Stack'
    elif object_.endswith('.so'):
        # bss included
        return '.so mmap'
    elif object_.endswith('.jar'):
        return '.jar mmap'
    elif object_.endswith('.apk'):
        return '.apk mmap'
    elif object_.endswith('.ttf'):
        return '.ttf mmap'
    elif '.dex' in object_ or object_.endswith(('.odex', '.vdex')):
        return '.dex mmap'
    elif object_.endswith('.oat'):
        return '.oat mmap'
    elif object_.endswith('.art'):
        return '.art mmap'
    elif object_.startswith('/dev/'):
        if object_.startswith('/dev/kgsl-3d0'):
            return 'Gfx dev'
        elif object_.startswith('/dev/ashmem'):
            if object_.startswith('/dev/ashmem/dalvik-'):
                if object_.startswith(('/dev/ashmem/dalvik-alloc space',
                                       '/dev/ashmem/dalvik-main space',
                                       '/dev/ashmem/dalvik-large object space',
                                       '/dev/ashmem/dalvik-free list large object space',
                                       '/dev/ashmem/dalvik-non moving space',
                                       '/dev/ashmem/dalvik-zygote space')):
                    return 'Dalvik Heap'
                else:
                    return 'Dalvik Other'
            elif object_.startswith('/dev/ashmem/CursorWindow'):
                return 'Cursor'
            elif object_.startswith('/dev/ashmem/libc malloc'):
                return 'Native Heap'
            else:
                return 'Ashmem'
        else:
            return 'Other dev'
    elif object_.startswith('[anon:'):
        return 'Unknown'
    elif len(object_) > 0:
        return 'Other mmap'
    else:
        return 'Unknown'


def _is_showmap_object_swappable(obj):
    return obj.endswith(('.so', '.jar', '.apk', '.ttf', '.dex', '.odex', '.vdex', '.oat', '.art'))


def _get_showmap_object_entry(value):
    virtual_size = int(value[0])
    rss = int(value[1])
    pss = int(value[2])
    shared_clean = int(value[3])
    shared_dirty = int(value[4])
    private_clean = int(value[5])
    private_dirty = int(value[6])
    swap = int(value[7])
    swap_pss = int(value[8]) if value[8] != '' else swap
    count = int(value[9])
    object_ = value[10]
    name = _get_showmap_object_name(object_)
    if _is_showmap_object_swappable(object_) and pss > 0:
        proportion = 0
        if shared_clean > 0 or shared_dirty > 0:
            proportion = (pss - private_clean - private_dirty) / (shared_clean + shared_dirty)
        swappable_pss = (proportion * shared_clean) + private_clean
    else:
        swappable_pss = 0
    object_entry = {}
    _set_if_true(object_entry,             'pss',           pss)
    _set_if_true(object_entry,   'swappable_pss', swappable_pss)
    _set_if_true(object_entry,    'shared_clean',  shared_clean)
    _set_if_true(object_entry,    'shared_dirty',  shared_dirty)
    _set_if_true(object_entry,   'private_clean', private_clean)
    _set_if_true(object_entry,   'private_dirty', private_dirty)
    _set_if_true(object_entry,            'swap',          swap)
    _set_if_true(object_entry, 'swapped_out_pss',      swap_pss)
    return name, object_entry


def _key_wise_add(d, s):
    for k, v in s.items():
        if k not in d:
            d[k] = 0
        d[k] += v


def _ensure_key_exists(d, k, v):
    if k not in d:
        d[k] = v


def _parse_memory_process_showmap_block(name, block, entry):
    process = name[len('MEMORY_PROCESS_SHOWMAP='):]
    block = block.replace(' swapPSS   # ', ' swapPSS    # ')  # Fix possibly misaligned header/footer.
    values = [_parse_showmap_value(x) for x in block.strip(_ADB_LINESEP).split(_ADB_LINESEP)]
    if _validate_showmap_values(values):
        process_entry = {'pss': 0, 'uss': 0}
        objects = {}
        values = values[3:-5]
        for value in values:
            if value is not None:
                name, object_entry = _get_showmap_object_entry(value)
                process_entry['pss'] += object_entry.get('pss', 0) + object_entry.get('swapped_out_pss', 0)
                process_entry['uss'] += object_entry.get('private_clean', 0) + object_entry.get('private_dirty', 0)
                _ensure_key_exists(objects, name, {})
                _key_wise_add(objects[name], object_entry)
        memory = {}
        for i in range(0, 3):
            object_entry = objects.pop(['Native Heap', 'Dalvik Heap', 'Unknown'][i], {})
            _set_if_true(memory, ['native', 'dalvik', 'other'][i], object_entry)
        memory_other = []
        for name in objects:
            object_entry = objects[name]
            _ensure_key_exists(memory, 'other', {})
            _key_wise_add(memory['other'], object_entry)
            object_entry['label'] = name
            memory_other.append(object_entry)
        _set_if_true(process_entry, 'memory', memory)
        _set_if_true(process_entry, 'memory_other', memory_other)
        _ensure_process_entry_exists(entry, process)
        entry['processes'][process].update(process_entry)
    return True


def _parse_fd_count_process_block(name, block, entry):
    if block:
        process = name[len('FD_COUNT_PROCESS='):]
        _ensure_process_entry_exists(entry, process)
        matches = re.findall(r' *([0-9]+) +(.+)', block)
        if matches is not None:
            entry['processes'][process]['fd_list'] = [{'name': match[1], 'count': int(match[0])} for match in matches]
            entry['processes'][process]['fd_count'] = sum([int(match[0]) for match in matches])
    return True

def _parse_dmabuf_dump_block(name, block, entry):
    if 'dmabuf info not found' not in block:
        process = name[len('DMABUF_DUMP='):]
        _ensure_process_entry_exists(entry, process)
        block = block.split('\n')
        ion_info = []
        exporter_available = False
        for line in block:
            if not exporter_available and 'Exporter' in line and 'Name' in line and 'Rss' in line:
                # new column "exporter" in dmabuf_dump - not save to output yet
                exporter_available = True
            if exporter_available:
                nline = re.search('.* [0-9]+ kB .*[0-9]+ kB .*[0-9]+ .*[0-9]+ .*',line)
                if nline and 'total' not in line:
                    ion_info.append([int(nline[0].split()[-2]),int(nline[0].split()[-7]),nline[0].split()[0]]) #[Inode,Rss,Buffer_Name]
            else:
                nline = re.search('.* [0-9]+ kB .*[0-9]+ kB .*[0-9]+ .*[0-9]+',line)
                if nline and 'total' not in line:
                    ion_info.append([int(nline[0].split()[-1]),int(nline[0].split()[-6]),nline[0].split()[0]]) #[Inode,Rss,Buffer_Name]
        entry['processes'][process]['dmabuf'] = ion_info
    return True

def _parse_dmabuf_dump_total_block(block, entry):
    # use dmabuf_dump -a to dump shared memroy usage - dumping speed is too slow
    pid_process = {}
    camera_pids = []
    pid_index = {}
    for process in entry['processes']:
        pid_process[str(entry['processes'][process]['pid'])] = process
        camera_pids.append(str(entry['processes'][process]['pid']))
    for line in block.split('\n'):
        if '|' in line:
            process_detail = [i.split(':')[-1].strip() for i in line.split('|')]
            if 'Dmabuf Inode' in process_detail[0]:
                for pid in camera_pids:
                    if pid in process_detail:
                        entry['processes'][pid_process[pid]]['dmabuf'] = []
                        pid_index[pid] = process_detail.index(pid)
            elif 'TOTAL' not in line:
                inode = int(process_detail[0].strip())
                size = int(process_detail[1].strip().split(' ')[0])
                for pid,indx in pid_index.items():
                    if '--' not in process_detail[indx]:
                        entry['processes'][pid_process[pid]]['dmabuf'].append([inode,size])
    return True

def _parse_ion_buffer(buf):
    match = re.match('^(.{16}) (.{16}) (.{12}) (.{12}) (.{20,}) {4}(.*)$', buf)
    if match is None:
        _logger.debug('ion buffer:' + buf)
        return None
    return [x.strip() for x in match.groups()]


def _parse_ion_block(block, entry):
    values = [_parse_ion_buffer(x) for x in block.strip(_ADB_LINESEP).split(_ADB_LINESEP)]
    header = values.pop(0)
    if header == ['heap', 'buffer', 'size', 'ref cnt', 'allocator', 'references']:
        entry['ion'] = []
        for value in values:
            if value is not None:
                entry['ion'].append({
                    'heap': value[0],
                    'buffer': value[1],
                    'size': int(value[2], 16),
                    'ref cnt': int(value[3]),
                    'allocator': value[4],
                    'references': [x.strip() for x in value[5].split(',')]
                })
    return True

def _parse_free_memory(block, entry):
    values = [x for x in block.strip(_ADB_LINESEP).split(_ADB_LINESEP)]
    memory_usage = {}
    for line in values:
        p_name = line.split(':')[0]
        p_value = int(line.split(' ')[-2])
        memory_usage[p_name] = p_value
    entry['free_memory'] = memory_usage['MemFree'] + memory_usage['Buffers'] + memory_usage['Cached']
    return True

def _parse_block(name, block, entry, state):
    try:
        if name == 'CPU_FREQUENCY':
            return _parse_cpu_frequency_block(block, entry)
        elif name == 'CPU_USAGE':
            return _parse_cpu_usage_block(block, entry, state)
        elif name == 'THERMAL':
            return _parse_thermal_block(block, entry)
        elif name == 'BATTERY':
            return _parse_battery_block(block, entry)
        elif name.startswith('CPU_USAGE_PROCESS='):
            return _parse_cpu_usage_process_block(name, block, entry, state)
        elif name.startswith('MEMORY_PROCESS_DUMPSYS='):
            return _parse_memory_process_dumpsys_block(name, block, entry)
        elif name.startswith('MEMORY_PROCESS_SHOWMAP='):
            return _parse_memory_process_showmap_block(name, block, entry)
        elif name.startswith('FD_COUNT_PROCESS='):
            return _parse_fd_count_process_block(name, block, entry)
        elif name.startswith('DMABUF_DUMP='):
            return _parse_dmabuf_dump_block(name, block, entry)
        elif name == 'ION':
            return _parse_ion_block(block, entry)
        elif name == 'FREE_MEMORY':
            return _parse_free_memory(block, entry)
    except Exception as exception:
        _logger.debug('exception parsing block {0}: {1}\n{2}'.format(name, exception, block))
    return False


def _parse_performance_block(performance_block, state):
    entry = {
        'time': int(time.time() * 1000)
    }
    offset = 0
    while offset != -1:
        end = performance_block.find(_EOB, offset)
        if end != -1:
            start = performance_block.find(_SOB_PREFIX, offset)
            if start != -1 and end > (start + len(_SOB_PREFIX)):
                line_end = performance_block.find(_ADB_LINESEP, start)
                if line_end != -1 and line_end < end:
                    name = performance_block[(start + len(_SOB_PREFIX)):line_end]
                    block = performance_block[(line_end + len(_ADB_LINESEP)):end]
                    if not _parse_block(name, block, entry, state):
                        return None
            offset = end + len(_EOB)
        else:
            offset = -1
    return entry


def _block_timing(sock, delay, force_event):
    try:
        while True:
            if force_event.wait(delay):
                force_event.clear()
            try:
                sock.send(b'\n')
            except socket.timeout:
                pass
    except socket.error:
        pass


def _collect_data(serial, options, running, collecting, connection, entry_count, delay, force_event):
    entries = []
    try:
        if not options['go_fancy']:
            while running.value:
                state = {}
                block_start = -1
                block_end = -1
                cmd = ""
                for process in options['process_list']:
                    cmd += '''echo '{0}MEMORY_PROCESS_DUMPSYS={1}';'''.format(_SOB_PREFIX,process)
                    cmd += '''dumpsys meminfo --checkin `pidof {0}`;'''.format(process)
                    cmd += '''echo '{0}';'''.format(_EOB.strip(_ADB_LINESEP))
                    if options['dmabuf']:
                        cmd += '''echo '{0}DMABUF_DUMP={1}';'''.format(_SOB_PREFIX,process)
                        cmd += '''{0} `pidof {1}`;'''.format(options['dmabuf_file'], process)
                        cmd += '''echo '{0}';'''.format(_EOB.strip(_ADB_LINESEP))
                data = _sh(serial, cmd, stdout=True)
                data = data.decode(encoding='utf-8').replace('\r\n', '\n')
                data = _SOPB + data + _EOPB
                if block_start == -1:
                    block_start = data.find(_SOPB)
                if block_end == -1:
                    block_end = data.find(_EOPB)
                if block_start != -1 and block_end != -1:
                    if block_end > (block_start + len(_SOPB)):
                        block = data[(block_start + len(_SOPB)):block_end]
                        entry = _parse_performance_block(block, state)
                        if entry is not None:
                            if collecting.value:
                                entries.append(entry)
                                entry_count.value += 1
                                _logger.debug('Valid entry found')
                        else:
                            state = {}
                        data = data[(block_end + len(_EOPB)):]
                        block_start = -1
                        block_end = -1
                    else:
                        data = data[block_start:]
                        block_start = 0
                        block_end = -1
        else:
            command = '/system/bin/sh /sdcard/androidperf.sh {0} 2>/dev/null'.format(_options_to_arguments(options))
            while running.value:
                sock = None
                if _adb_wait_for_device(serial, _ADB_WAIT):
                    sock = _adb_shell_connect(serial, command)
                if sock is None:
                    continue
                block_timing = threading.Thread(target=_block_timing, args=(sock, delay, force_event))
                block_timing.start()
                state = {}
                data = ''
                block_start = -1
                block_end = -1
                while running.value:
                    _logger.debug('Processing a new performance dump')
                    try:
                        chunk = sock.recv(_DATA_BUFSIZE)
                    except socket.timeout:
                        _logger.debug('Socket timeout')
                        continue
                    except socket.error:
                        _logger.debug('Socket error')
                        break
                    if not chunk:
                        _logger.debug('No chunk')
                        break
                    data = ''.join([data, chunk.decode(encoding='utf-8')]).replace('\r\n', '\n')
                    if block_start == -1:
                        block_start = data.find(_SOPB)
                    if block_end == -1:
                        block_end = data.find(_EOPB)
                    if block_start != -1 and block_end != -1:
                        if block_end > (block_start + len(_SOPB)):
                            block = data[(block_start + len(_SOPB)):block_end]
                            entry = _parse_performance_block(block, state)
                            if entry is not None:
                                if collecting.value:
                                    entries.append(entry)
                                    entry_count.value += 1
                                    _logger.debug('Valid entry found')
                            else:
                                state = {}
                            data = data[(block_end + len(_EOPB)):]
                            block_start = -1
                            block_end = -1
                        else:
                            data = data[(block_end + len(_EOPB)):]
                            block_start = 0
                            block_end = -1
                sock.close()
                block_timing.join(_JOIN_TIMEOUT)
    except KeyboardInterrupt:
        pass
    connection.send(entries)


def _collect_logs(serial, options, running, collecting, connection):
    logs = {
        'annotations': []
    }
    try:
        while running.value:
            sock = None
            if _adb_wait_for_device(serial, _ADB_WAIT):
                if _adb(serial, 'shell logcat -c', returncode=True) == 0:
                    sock = _adb_shell_connect(serial, 'logcat -b main')
            if sock is None:
                continue
            data = ''
            while running.value:
                try:
                    chunk = sock.recv(_LOGS_BUFSIZE)
                except socket.timeout:
                    continue
                if not chunk:
                    break
                data = ''.join([data, chunk.decode(encoding='utf-8')]).replace('\r\n', '\n')
                line_end = data.find(_ADB_LINESEP)
                while line_end != -1:
                    line = data[:line_end]
                    data = data[(line_end + len(_ADB_LINESEP)):]
                    if collecting.value:
                        for callback in options['log_callbacks']:
                            if 'function' in callback:
                                if 'data' in callback:
                                    callback['function'](line, logs, callback['data'])
                                else:
                                    callback['function'](line, logs)
                    line_end = data.find(_ADB_LINESEP)
            sock.close()
    except KeyboardInterrupt:
        pass
    connection.send(logs)


def _merge_annotations(data, annotations):
    i = 0
    j = 0
    while i < len(data) and j < len(annotations):
        annotation = annotations[j]
        if annotation['time'] < data[i]['time'] or i == (len(data) - 1):
            if 'annotations' not in data[i]:
                data[i]['annotations'] = []
            data[i]['annotations'].append({
                'tag': annotation['tag'],
                'message': annotation['message']
            })
            j += 1
        else:
            i += 1


def _get_architecture(serial):
    stdout = _adb(serial=serial, command='shell uname -m', stdout=True)
    return '64' if b'aarch64' in stdout else '32'


def add_annotation(annotations, tag, message):
    annotations.append({
        'time': int(time.time() * 1000),
        'tag': tag,
        'message': message
    })


def thermal_engine_callback(line, logs):
    match = re.search(r'ThermalEngine: ACTION: Hotplugged (ON|OFF) CPU\[([0-9]+)\]', line)
    if match:
        message = ('Core {0} Online' if match.group(1) == 'ON' else 'Core {0} Offline').format(match.group(2))
        add_annotation(logs['annotations'], 'Thermal', message)


class Collector:
    def __init__(self, serial, showmap_file=None, always_push_showmap_file=_ALWAYS_PUSH_SHOWAP_FILE):
        _logger.debug('Instantiating the performance collector...')
        self.serial = serial
        self.running = None
        self.collecting = None
        self.entry_count = None
        self.force_event = None
        self.annotations = []
        self.pauses = []
        self.pause_start = None
        self.delay = 0.0
        self.data_process = None
        self.data_connection = None
        self.logs_process = None
        self.logs_connection = None
        self.device_path_showmap = None
        self.device_path_dmabuf_dump = None
        self.showmap_file = showmap_file
        self.always_push_showmap_file = always_push_showmap_file
        self.androidperf_sh_name = 'androidperf-{0}-{1}.sh'.format(self.serial, str(time.time()))
        self.androidperf_sh_name = re.sub(r'[/:*?"<>|]', '_', self.androidperf_sh_name)
        self.setup_completed = False

    def _start_process(self, target, options, opt_args=()):
        connection, child_connection = multiprocessing.Pipe(duplex=False)
        process = multiprocessing.Process(target=target, args=(
            self.serial, options, self.running, self.collecting, child_connection) + opt_args)
        process.daemon = True
        process.start()
        return process, connection

    def setup(self):
        _logger.info('Starting the phone setup to support the performance collection...')
        try:
            with open(self.androidperf_sh_name, 'wb') as androidperf_sh:
                with open(_ANDROIDPERF_SH, 'rb') as _androidperf_sh:
                    androidperf_sh.write(_androidperf_sh.read())
            _adb(self.serial, 'root')
            # Pushing the androidperf.sh shell script
            if _adb(self.serial,
                    'push {0} /sdcard/androidperf.sh'.format(self.androidperf_sh_name), returncode=True) != 0:
                raise RuntimeError('Collector could not be created')
            # Pushing the showmap file if it does not exist or if it should always be pushed
            if self.always_push_showmap_file or \
                    _adb(self.serial, 'shell ls {0}'.format(_DEVICE_PATH_DEFAULT_SHOWMAP), returncode=True) != 0:
                if not self.always_push_showmap_file:
                    _logger.warning('Not possible to find a showmap file inside the device, pushing the binary')
                showmap_file = _SHOWMAP.format(_get_architecture(self.serial)) \
                    if not self.showmap_file else self.showmap_file
                if _adb(self.serial,
                        'push {0} {1}'.format(showmap_file, _DEVICE_PATH_SHOWMAP), returncode=True) != 0:
                    raise RuntimeError('showmap file could not be pushed')
                self.device_path_showmap = _DEVICE_PATH_SHOWMAP
            else:
                _logger.info('Using the device default showmap')
                self.device_path_showmap = _DEVICE_PATH_DEFAULT_SHOWMAP
            # Pushing the dmabuf_dump file if it does not exist
            if _adb(self.serial, 'shell ls {0}'.format(_DEVICE_PATH_DEFAULT_DMABUF_DUMP), returncode=True) != 0:
                _adb(self.serial, 'remount')
                if _adb(self.serial,
                        'push {0} {1}'.format(_DMABUF_DUMP, _DEVICE_PATH_DMABUF_DUMP), returncode=True) != 0:
                    _logger.warning('dmabuf_dump file could not be pushed, please remount the device and try again!')
                self.device_path_dmabuf_dump = _DEVICE_PATH_DMABUF_DUMP
            else:
                _logger.info('Using the device default dmabuf_dump')
                self.device_path_dmabuf_dump = _DEVICE_PATH_DEFAULT_DMABUF_DUMP
            _logger.info('Phone setup for performance collection completed')
            self.setup_completed = True
        finally:
            os.unlink(self.androidperf_sh_name)

    def find_setup(self):
        if _adb(self.serial, 'shell ls {0}'.format(_DEVICE_PATH_DEFAULT_SHOWMAP), stdout=True, returncode=True) != 0:
            self.device_path_showmap = _DEVICE_PATH_SHOWMAP
        else:
            self.device_path_showmap = _DEVICE_PATH_DEFAULT_SHOWMAP
        if _adb(self.serial, 'shell ls {0}'.format(_DEVICE_PATH_DEFAULT_DMABUF_DUMP), stdout=True, returncode=True) != 0:
            self.device_path_dmabuf_dump = _DEVICE_PATH_DMABUF_DUMP
        else:
            self.device_path_dmabuf_dump = _DEVICE_PATH_DEFAULT_DMABUF_DUMP
        self.setup_completed = True

    def start(self, options, start_paused=False, go_fancy=True, skip_setup = False):
        if skip_setup:
            self.find_setup()
        elif not self.setup_completed:
            self.setup()  # Pushing necessary files to the device if setup was not completed yet
        _logger.info('Starting the performance collector...')
        if self.data_process is not None:
            raise RuntimeError('Collector is already running')
        self.running = multiprocessing.Value('i', 1)
        self.collecting = multiprocessing.Value('i', 0 if start_paused else 1)
        self.entry_count = multiprocessing.Value('i', 0)
        self.force_event = multiprocessing.Event()
        self.annotations = []
        self.pauses = []
        self.pause_start = None
        self.delay = options['delay'] if 'delay' in options else 1.0
        if options['memory'] == 'showmap' and ('showmap' not in options or not options['showmap']):
            options['showmap'] = self.device_path_showmap
        if options['dmabuf']:
            options['dmabuf_file'] = self.device_path_dmabuf_dump
        options['go_fancy'] = go_fancy
        self.data_process, self.data_connection = self._start_process(
            _collect_data, options, (self.entry_count, self.delay, self.force_event))
        if 'log_callbacks' in options:
            self.logs_process, self.logs_connection = self._start_process(_collect_logs, options)
        self.wait_for_start()

    def stop(self):
        if self.data_process is None:
            raise RuntimeError('Collector is not running')
        self.running.value = 0
        data = None
        if self.data_connection.poll(_POLL_TIMEOUT):
            data = self.data_connection.recv()
        self.data_process.join(_JOIN_TIMEOUT)
        if self.data_process.is_alive():
            self.data_process.terminate()
        logs = None
        if self.logs_process is not None:
            if self.logs_connection.poll(_POLL_TIMEOUT):
                logs = self.logs_connection.recv()
            self.logs_process.join(_JOIN_TIMEOUT)
            if self.logs_process.is_alive():
                self.logs_process.terminate()
        self.running = None
        self.data_process = None
        self.data_connection = None
        self.logs_process = None
        self.logs_connection = None
        output = {}
        if data is not None:
            _merge_annotations(data, self.annotations)
            if logs is not None and 'annotations' in logs:
                _merge_annotations(data, logs['annotations'])
            output['system'] = data
        if logs is not None:
            del logs['annotations']
            if logs:
                output.update(logs)
        if len(self.pauses):
            offset = 0
            pause = self.pauses.pop(0)
            if 'system' in output:
                for entry in output['system']:
                    if pause is not None and entry['time'] >= (pause['start'] + pause['stop']) / 2:
                        offset += pause['stop'] - pause['start']
                        pause = self.pauses.pop(0) if len(self.pauses) else None
                    entry['time'] -= offset
        return output

    def is_running(self):
        return self.data_process is not None

    def wait_for_start(self, timeout=600, time_step=1):
        start_time = time.time()
        while time.time() - start_time <= timeout:
            if self.is_running():
                _logger.info('Performance collector started')
                return
            _logger.debug('Not possible to start the performance collector, trying again if timeout not reached')
            time.sleep(time_step)
        raise RuntimeError('Not possible to start the Collector after waiting {0} seconds'.format(timeout))

    def resume(self):
        if self.is_running():
            _logger.info('Resuming the performance collector...')
            if self.collecting.value:
                _logger.debug('Performance collector is already resuming')
                return
            self.collecting.value = 1
            if self.pause_start is not None:
                self.pauses.append({'start': self.pause_start, 'stop': int(time.time() * 1000)})
        else:
            _logger.debug('Not possible to resume as the performance collector was not started')

    def pause(self):
        if self.is_running():
            _logger.info('Pausing the performance collector...')
            if not self.collecting.value:
                _logger.debug('Performance collector is already paused')
                return
            self.collecting.value = 0
            self.pause_start = int(time.time() * 1000)
        else:
            _logger.debug('Not possible to resume as the performance collector was not started')

    def wait(self, count=5, timeout=600):
        if self.data_process is None:
            raise RuntimeError('Collector is not running')
        if not self.collecting.value:
            raise RuntimeError('Collector is not resumed')
        start = time.time()
        initial_count = self.entry_count.value
        remaining_timeout = timeout
        while remaining_timeout > 0.0:
            if (self.entry_count.value - initial_count) >= count:
                break
            time.sleep(self.delay)
            remaining_timeout = timeout - (time.time() - start)

    def force(self):
        self.force_event.set()

    def annotate(self, tag, message):
        add_annotation(self.annotations, tag, message)


def save_file(filename, data):
    _logger.info('Saving performance file as {0}'.format(os.path.abspath(filename)))
    with gzip.open(filename, 'wb') as out_file:
        out_file.write(bytes(json.dumps(data, separators=(',', ':')), 'utf-8'))


if __name__ == '__main__':
    pass
