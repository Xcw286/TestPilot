#!/bin/bash

# ========== 配置变量 ==========
#设置设备序列号
#设置设备序列号
DEVICE_SN="N2HA210108"

CAMERA_ICON_X=915       # 相机图标X坐标
CAMERA_ICON_Y=2285      # 相机图标Y坐标
CLEAR_ALL_X=560         # 清理全部后台按钮X坐标
CLEAR_ALL_Y=2310        # 清理全部后台按钮Y坐标
#备用坐标
CAPTURE_X= 0            #拍照按钮X坐标
CAPTURE_Y= 0		    #拍照按钮Y坐标

LOG_FILE="./log.txt"    # 日志文件路径
OUTPUT_FILE="./horizontal.csv"  # 解析结果文件

# ========== ADB ==========
adb_cmd() {
    if [ -n "$DEVICE_SN" ]; then
        adb -s "$DEVICE_SN" "$@"
    else
        adb "$@"
    fi
}

# ========== 应用数组 ==========
# 定义要打开的应用程序的Activity: ActivityTaskManager: START u0 今日头条，优酷视频，抖音，酷狗音乐，芒果TV			
app_4GB=(  			
    "com.ss.android.article.lite/.activity.SplashActivity"  			
    "com.youku.phone/com.youku.v2.HomePageEntry"  			
    "com.ss.android.ugc.aweme/.splash.SplashActivity"    			
    "com.kugou.android/.app.splash.SplashActivity"  			
    "com.hunantv.imgo.activity/.MainActivity" 			
)

# 定义要打开的应用程序的Activity: ActivityTaskManager: START u0 今日头条，优酷视频，哔哩哔哩，斗鱼，抖音，酷狗音乐，芒果TV，微博			
app_6GB=(  			
    "com.ss.android.article.lite/.activity.SplashActivity"  			
    "com.youku.phone/com.youku.v2.HomePageEntry"   			
    "tv.danmaku.bili/.MainActivityV2"  			
    "air.tv.douyu.android/tv.douyu.view.activity.launcher.DYSplashLauncherActivity"	  			
    "com.ss.android.ugc.aweme/.splash.SplashActivity"    			
    "com.kugou.android/.app.splash.SplashActivity"   			
    "com.hunantv.imgo.activity/.MainActivity"		
    "com.sina.weibo/.SplashActivity"  			
)

# 定义要打开的应用程序的Activity: ActivityTaskManager: START u0 今日头条，优酷视频，哔哩哔哩，斗鱼，抖音，酷狗音乐，芒果TV，微博，网易云音乐，高德地图			
app_8GB=(  			
    "com.ss.android.article.lite/.activity.SplashActivity"  			
    "com.youku.phone/com.youku.v2.HomePageEntry"   			
    "tv.danmaku.bili/.MainActivityV2"  			
    "air.tv.douyu.android/tv.douyu.view.activity.launcher.DYSplashLauncherActivity"	 			
    "com.ss.android.ugc.aweme/.splash.SplashActivity"    			
    "com.kugou.android/.app.splash.SplashActivity"  			
    "com.hunantv.imgo.activity/.MainActivity"		
    "com.sina.weibo/.SplashActivity" 			
    "com.netease.cloudmusic/.activity.IconChangeDefaultAlias"			
    "com.autonavi.minimap/com.autonavi.map.activity.SplashActivity"		
)

# 定义要打开的应用程序的Activity: ActivityTaskManager: START u0 今日头条，优酷视频，哔哩哔哩，斗鱼，抖音，酷狗音乐，芒果TV，微博，网易云音乐，高德地图，腾讯视频，虎牙直播，腾讯视频，番茄免费小说,应用宝，UC浏览器 (美图秀秀,东方财富，滴滴,携程旅行，大众点评，大麦,有道词典，百度地图，QQ浏览器)			
app_12GB=(    			
    "com.ss.android.article.lite/.activity.SplashActivity"
    "com.youku.phone/com.youku.v2.HomePageEntry"
    "tv.danmaku.bili/.MainActivityV2"
    "air.tv.douyu.android/tv.douyu.view.activity.launcher.DYSplashLauncherActivity"
    "com.ss.android.ugc.aweme/.splash.SplashActivity"
    "com.kugou.android/.app.splash.SplashActivity"
    "com.hunantv.imgo.activity/.MainActivity"
    "com.sina.weibo/.SplashActivity"
    "com.netease.cloudmusic/.activity.IconChangeDefaultAlias"
    "com.autonavi.minimap/com.autonavi.map.activity.SplashActivity"
    "com.tencent.qqlive/.ona.activity.SplashHomeActivity"
    "com.duowan.kiwi/.simpleactivity.SplashActivity"
    "com.dragon.read/.pages.splash.SplashActivity"
    "com.tencent.android.qqdownloader/com.tencent.pangu.link.SplashActivity"
    "com.UCMobile/.main.UCMobile"
)

# 定义要打开的应用程序的Activity: ActivityTaskManager: START u0 
#今日头条，优酷视频，哔哩哔哩，斗鱼，抖音，酷狗音乐，芒果TV，微博，网易云音乐，高德地图 --10
#腾讯视频，虎牙直播，番茄免费小说,去哪旅行,UC浏览器  --15
#美图秀秀,东方财富，滴滴出行,携程旅行，大众点评  --20
#大麦,有道词典，百度地图，QQ浏览器
#京东，淘宝  --26
app_16GB=(
    "com.ss.android.article.lite/.activity.SplashActivity"
    "com.youku.phone/com.youku.v2.HomePageEntry"
    "tv.danmaku.bili/.MainActivityV2"
    "air.tv.douyu.android/tv.douyu.view.activity.launcher.DYSplashLauncherActivity"
    "com.ss.android.ugc.aweme/.splash.SplashActivity"
    "com.kugou.android/.app.splash.SplashActivity"
    "com.hunantv.imgo.activity/.MainActivity"
    "com.sina.weibo/.SplashActivity"
    "com.netease.cloudmusic/.activity.IconChangeDefaultAlias"
    "com.autonavi.minimap/com.autonavi.map.activity.SplashActivity" #10
    "com.tencent.qqlive/.ona.activity.SplashHomeActivity"
    "com.duowan.kiwi/.simpleactivity.SplashActivity"
    "com.dragon.read/.pages.splash.SplashActivity"
    "com.Qunar/com.mqunar.splash.SplashActivity"
    "com.UCMobile/.main.UCMobile" #15
    "com.mt.mtxx.mtxx/.MainActivity"
    "com.eastmoney.android.berlin/.activity.MainActivity"
    "com.sdu.didi.psnger/com.didi.sdk.app.launch.splash.SplashActivity"
    "ctrip.android.view/ctrip.business.splash.CtripSplashActivity"
    "com.dianping.v1/.NovaMainActivity" #20
    "cn.damai/.launcher.splash.SplashMainActivity"
    "com.youdao.dict/.activity.DictSplashActivity"
    "com.baidu.BaiduMap/com.baidu.baidumaps.WelcomeScreen.Alias0"
    "com.tencent.mtt/.SplashActivity"
    "com.taobao.taobao/com.taobao.tao.welcome.Welcome"
    "com.jingdong.app.mall/.MainFrameActivity"
)


# 获取屏幕分辨率
resolution=$(adb_cmd shell wm size)
if [[ $resolution =~ ([0-9]+)x([0-9]+) ]]; then
    width=${BASH_REMATCH[1]}
    height=${BASH_REMATCH[2]}
    
    # 计算中心点和滑动终点
    center_x=$((width/2))
    center_y=$((height/2))
    end_y=$((center_y-500))  # 向上滑动500像素
fi

# 执行adb命令获取手机内存属性值
raw_line=$(adb_cmd shell getprop | grep "ro.vendor.hw.ram")

# 提取内存值
if [[ $raw_line =~ \[([0-9]+GB)\] ]]; then
    RAM="${BASH_REMATCH[1]}"
    echo "Phone RAM: $RAM"
    
    # 根据内存大小设置对应数组
    case "$RAM" in
        "4GB") apps=("${app_4GB[@]}") ;;
        "6GB") apps=("${app_6GB[@]}") ;;
        "8GB") apps=("${app_8GB[@]}") ;;
        "12GB") apps=("${app_12GB[@]}") ;;
        "16GB") apps=("${app_16GB[@]}") ;;
        *) 
            echo "不支持的RAM内存: $RAM"
            exit 1
            ;;
    esac
fi

LOG_FILE="./log_${DEVICE_SN:-default}.txt"
echo "" > $LOG_FILE
# 开始记录日志
echo -e "clear old logs"
adb_cmd shell logcat -c
sleep 1s
echo -e "start capture log for device: ${DEVICE_SN:-default}\n"
adb_cmd shell logcat > $LOG_FILE &
LOG_PID=$!
    
i=0
while ((i < 21))          
do          
echo -e "${DEVICE_SN:-default}第$((i+1))次重载测试\n"          
# 使用for循环打开每个应用程序            
for app in "${apps[@]}"; do              
    # 打开应用        
    adb_cmd shell am start -n "$app" &             
    # 等待应用加载        
    sleep 5s          
    # 记录开始时间        
    start_time=$(date +%s)          
    # 在 20 秒内随机点击或滑动        
    while [ $(($(date +%s) - start_time)) -lt 10 ]; do        
        # 随机选择点击或滑动    
        if [ $((RANDOM % 2)) -eq 0 ]; then    
            # 随机点击  
            adb_cmd shell input tap $center_x $center_y
        else    
            # 随机滑动  
            adb_cmd shell input swipe $center_x $center_y $center_x $end_y
        fi    
        sleep 1s  # 每秒执行一次    
    done        
    # 将应用切到后台        
    adb_cmd shell input keyevent 3        
    sleep 0.2s        
done
    
echo $i
FILENAME="dumpsys_meminfo_${i}.txt"
adb_cmd shell dumpsys meminfo > "$FILENAME"
if [ $i -eq 20 ]; then  
# 使用atrace抓取systrace信息
adb_cmd shell "atrace gfx input view wm am bionic power sched camera freq idle video -t 32 -b 20480 -o /sdcard/trace.html" & 
TRACE_PID=$!
fi
        
echo -e "Open camera on device: ${DEVICE_SN:-default}"
sleep 1s
#点击打开相机
adb_cmd shell input tap $CAMERA_ICON_X $CAMERA_ICON_Y
sleep 5s

#拍照
echo -e "Capture begin\n"
#坐标模拟点击拍照 可以触发3.0算法
#adb_cmd shell input tap $CAPTURE_X $CAPTURE_Y
#关键字keyevent KEYCODE_CAMERA 拍照 //不能触发3.0
#adb_cmd shell input keyevent KEYCODE_CAMERA 
#关键字keyevent KEYCODE_VOLUME_UP 拍照 //可以触发3.0算法
adb_cmd shell input keyevent 25
echo -e "Capture one done\n"            
sleep 10s
    
echo -e "Capture end\n"            
#进后台
adb_cmd shell input keyevent KEYCODE_APP_SWITCH
sleep 5s

if [ $i -eq 20 ]; then                
    # 停止atrace抓取，并导出trace文件
    if ps -p $TRACE_PID > /dev/null; then 
        adb_cmd shell atrace --async_stop
    fi 
    adb_cmd pull sdcard/trace.html "./trace_$((i+1))_${DEVICE_SN:-default}.html"
fi
#clear all 后台
adb_cmd shell input tap $CLEAR_ALL_X $CLEAR_ALL_Y  #button
sleep 2s 
adb_cmd shell am force-stop com.motorola.camera5
sleep 1s            
adb_cmd shell input keyevent 3            
sleep 5s    
((i++))            
echo -e "Test end on device: ${DEVICE_SN:-default}\n"            
done 

# 停止抓取log
if ps -p $LOG_PID > /dev/null; then kill $LOG_PID; fi

echo "log抓取完毕，开始解析"

# ========== 日志解析函数 ==========
parse_logs() {
    local LOG_FILE="$1"
    local OUTPUT_FILE="$2"
    
    KEYWORD1="TOTAL_STARTUP_O"
    KEYWORD2="TOTAL_CAPTURE_TIME_O"
    KEYWORD3="TOGGLE_MODE_O"
    KEYWORD4="TOGGLE_CAMERA_O"

    if [ ! -f "$LOG_FILE" ]; then
        echo "日志文件不存在: $LOG_FILE"
        exit 1
    fi

    echo "已读取log，开始解析"
    sleep 1

    # 提取TOTAL_STARTUP_O的耗时
    times1=($(grep "$KEYWORD1" "$LOG_FILE" \
        | sed -n 's/.*TOTAL_STARTUP_O[[:space:]]*:[[:space:]]*\([0-9]\+\)[[:space:]]*ms.*/\1/p'))

    # 提取TOTAL_CAPTURE_TIME_O的耗时
    times2=($(grep "$KEYWORD2" "$LOG_FILE" \
        | sed -n 's/.*TOTAL_CAPTURE_TIME_O[[:space:]]*:[[:space:]]*\([0-9]\+\)[[:space:]]*ms.*/\1/p'))

    # 提取TOGGLE_MODE_O的所有时间
    mode_times=($(grep "$KEYWORD3" "$LOG_FILE" \
        | sed -n 's/.*TOGGLE_MODE_O[[:space:]]*:[[:space:]]*\([0-9]\+\)[[:space:]]*ms.*/\1/p'))

    # 提取TOGGLE_CAMERA_O的所有时间
    camera_times=($(grep "$KEYWORD4" "$LOG_FILE" \
        | sed -n 's/.*TOGGLE_CAMERA_O[[:space:]]*:[[:space:]]*\([0-9]\+\)[[:space:]]*ms.*/\1/p'))

    # 统计数量
    count1=${#times1[@]}
    count2=${#times2[@]}
    count_mode=${#mode_times[@]}
    count_camera=${#camera_times[@]}

    echo "数据统计:"
    echo "  TOTAL_STARTUP_O: $count1 条"
    echo "  TOTAL_CAPTURE_TIME_O: $count2 条"
    echo "  TOGGLE_MODE_O: $count_mode 条"
    echo "  TOGGLE_CAMERA_O: $count_camera 条"

    sleep 2

    # 取最大的count值用于循环
    max_count=$count1  # 以TOTAL_STARTUP_O为基准

    # ---------- 第一行：NUMBER ----------
    echo -n "NUMBER" > "$OUTPUT_FILE"
    for ((i=1; i<=max_count; i++)); do
        echo -n ",$i" >> "$OUTPUT_FILE"
    done
    echo >> "$OUTPUT_FILE"

    # ---------- 第二行：TOTAL_STARTUP_O ----------
    echo -n "${KEYWORD1}(ms)" >> "$OUTPUT_FILE"
    for ((i=0; i<max_count; i++)); do
        if [ $i -lt $count1 ]; then
            echo -n ",${times1[i]}" >> "$OUTPUT_FILE"
        else
            echo -n ",N/A" >> "$OUTPUT_FILE"
        fi
    done
    echo >> "$OUTPUT_FILE"

    # ---------- 第三行：TOTAL_CAPTURE_TIME_O ----------
    echo -n "${KEYWORD2}(ms)" >> "$OUTPUT_FILE"
    for ((i=0; i<max_count; i++)); do
        if [ $i -lt $count2 ]; then
            echo -n ",${times2[i]}" >> "$OUTPUT_FILE"
        else
            echo -n ",N/A" >> "$OUTPUT_FILE"
        fi
    done
    echo >> "$OUTPUT_FILE"

    # ---------- 第四行：photo_to_video ----------
    echo -n "photo_to_video(ms)" >> "$OUTPUT_FILE"
    photo_to_video_index=0
    for ((i=0; i<count_mode; i+=2)); do
        echo -n ",${mode_times[i]}" >> "$OUTPUT_FILE"
        ((photo_to_video_index++))
    done
    # 如果数据不够，补N/A
    for ((i=photo_to_video_index; i<max_count; i++)); do
        echo -n ",N/A" >> "$OUTPUT_FILE"
    done
    echo >> "$OUTPUT_FILE"

    # ---------- 第五行：video_to_photo ----------
    echo -n "video_to_photo(ms)" >> "$OUTPUT_FILE"
    video_to_photo_index=0
    for ((i=1; i<count_mode; i+=2)); do
        echo -n ",${mode_times[i]}" >> "$OUTPUT_FILE"
        ((video_to_photo_index++))
    done
    # 如果数据不够，补N/A
    for ((i=video_to_photo_index; i<max_count; i++)); do
        echo -n ",N/A" >> "$OUTPUT_FILE"
    done
    echo >> "$OUTPUT_FILE"

    # ---------- 第六行：rear_to_front ----------
    echo -n "rear_to_front(ms)" >> "$OUTPUT_FILE"
    rear_to_front_index=0
    for ((i=0; i<count_camera; i+=2)); do
        echo -n ",${camera_times[i]}" >> "$OUTPUT_FILE"
        ((rear_to_front_index++))
    done
    # 如果数据不够，补N/A
    for ((i=rear_to_front_index; i<max_count; i++)); do
        echo -n ",N/A" >> "$OUTPUT_FILE"
    done
    echo >> "$OUTPUT_FILE"

    # ---------- 第七行：front_to_rear ----------
    echo -n "front_to_rear(ms)" >> "$OUTPUT_FILE"
    front_to_rear_index=0
    for ((i=1; i<count_camera; i+=2)); do
        echo -n ",${camera_times[i]}" >> "$OUTPUT_FILE"
        ((front_to_rear_index++))
    done
    # 如果数据不够，补N/A
    for ((i=front_to_rear_index; i<max_count; i++)); do
        echo -n ",N/A" >> "$OUTPUT_FILE"
    done
    echo >> "$OUTPUT_FILE"

    echo "log解析完成：$OUTPUT_FILE"
    sleep 1
}

# 调用日志解析函数
parse_logs "$LOG_FILE" "${OUTPUT_FILE%.csv}_${DEVICE_SN:-default}.csv"

# 按Ctrl+C停止脚本的简单处理
trap 'if ps -p $LOG_PID > /dev/null; then kill $LOG_PID; fi
      if ps -p $TRACE_PID > /dev/null; then kill $TRACE_PID; fi
      exit' INT
wait