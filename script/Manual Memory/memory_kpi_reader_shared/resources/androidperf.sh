#!/system/bin/sh

cpu_frequency=0
cpu_usage=0
memory_dumpsys=0
memory_showmap=0
free_memory=0
showmap=showmap
ion=0
thermal=0
battery=0
dmabuf=0
dmabuf_file=dmabuf_file
fd_count=0

process_list=""

function check_value_or_die() {
    if [ -z "$2" ]; then
        echo "missing value for $1"
        exit 1
    fi
}

while [ -n "$1" ]; do
    case "$1" in
        -f|--cpu-frequency)
            cpu_frequency=1
            ;;
        -u|--cpu-usage)
            cpu_usage=1
            ;;
        -e|--free_memory)
            free_memory=1
            ;;
        -m|--memory)
            check_value_or_die "$1" "$2"
            if [ "$2" == "dumpsys" ]; then
                memory_dumpsys=1
            else
                memory_showmap=1
            fi
            shift
            ;;
        -s|--showmap)
            check_value_or_die "$1" "$2"
            showmap="$2"
            shift
            ;;
        -i|--ion)
            ion=1
            ;;
        -t|--thermal)
            thermal=1
            ;;
        -b|--battery)
            battery=1
            ;;
        -c|--fd-count)
            fd_count=1
            ;;
        -d|--dmabuf)
            dmabuf=1
            ;;
        -a|--dmabuf_file)
            check_value_or_die "$1" "$2"
            dmabuf_file="$2"
            shift
            ;;
        -p|--process-list)
            check_value_or_die "$1" "$2"
            process_list="$2"
            shift
            ;;
        *)
            echo "unknown option $1"
            exit 1
            ;;
    esac
    shift
done

while true; do
    echo "##########START_OF_PEFORMANCE_BLOCK##########"
    if [ $cpu_frequency -ne 0 ]; then
        echo "<<<<<<<<<<CPU_FREQUENCY"
        grep -H "" /sys/devices/system/cpu/{present,online,*/cpufreq/{scaling_cur_freq,scaling_max_freq}}
        echo ">>>>>>>>>>"
    fi
    if [ $cpu_usage -ne 0 ]; then
        echo "<<<<<<<<<<CPU_USAGE"
        grep -H "" /proc/stat
        echo ">>>>>>>>>>"
    fi
    if [ $free_memory -ne 0 ]; then
        echo "<<<<<<<<<<FREE_MEMORY"
        cat /proc/meminfo
        echo ">>>>>>>>>>"
    fi
    for process in $process_list; do
        pid=`pidof $process`
        if [ -n "$pid" ]; then
            if [ $cpu_usage -ne 0 ]; then
                echo "<<<<<<<<<<CPU_USAGE_PROCESS=$process"
                grep -H "" /proc/$pid/{stat,task/*/stat}
                echo ">>>>>>>>>>"
            fi
            if [ $memory_dumpsys -ne 0 ]; then
                echo "<<<<<<<<<<MEMORY_PROCESS_DUMPSYS=$process"
                dumpsys meminfo --checkin $pid
                echo ">>>>>>>>>>"
            fi
            if [ $memory_showmap -ne 0 ]; then
                echo "<<<<<<<<<<MEMORY_PROCESS_SHOWMAP=$process"
                $showmap $pid
                echo ">>>>>>>>>>"
            fi
            if [ $dmabuf -ne 0 ]; then
                echo "<<<<<<<<<<DMABUF_DUMP=$process"
                $dmabuf_file $pid
                echo ">>>>>>>>>>"
            fi
            if [ $fd_count -ne 0 ]; then
                echo "<<<<<<<<<<FD_COUNT_PROCESS=$process"
                ls -l /proc/$pid/fd/ | sed -ne "s/.* -> \\(.*\\)/\\1/p" | sort | uniq -c
                echo ">>>>>>>>>>"
            fi
        fi
    done
    if [ $ion -ne 0 ]; then
        echo "<<<<<<<<<<ION"
        cat /d/ion/check_all_bufs
        echo ">>>>>>>>>>"
    fi
    if [ $thermal -ne 0 ]; then
        echo "<<<<<<<<<<THERMAL"
        grep -H "" /sys/class/hwmon/*/{name,temp1_input}
        grep -H "Result:[0-9]\+ Raw:[0-9a-f]\+" /sys/class/hwmon/*/device/*
        grep -H "" /sys/class/thermal/*/{type,temp}
        echo ">>>>>>>>>>"
    fi
    if [ $battery -ne 0 ]; then
        echo "<<<<<<<<<<BATTERY"
        grep -H "" /sys/class/power_supply/battery/{charge_counter,capacity,voltage_now,InstatVolt}
        echo ">>>>>>>>>>"
    fi
    echo "##########END_OF_PEFORMANCE_BLOCK##########"
    read -n 1
done
