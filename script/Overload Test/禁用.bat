adb root
adb shell setprop persist.sys.cam_bgs_process_enabled false
adb reboot
adb wait-for-device
adb root

adb shell pm disable com.motorola.android.settings.modemdebug;
adb shell pm disable com.qualcomm.qti.modemtestmode;
adb shell pm disable com.motorola.dfpoints.android;
adb shell pm disable com.motorola.nfwlocationattribution;
adb shell pm disable com.motorola.imsconfigtest;
adb shell pm disable com.motorola.bug2go;
adb shell pm disable com.motorola.tools.batterytracer;
adb shell pm disable com.motorola.survey;
adb shell pm disable com.motorola.moto.demo;
adb shell pm disable com.motorola.iqdataupload;
adb shell pm disable com.motorola.iplog;
adb shell pm disable com.motorola.dfconnect.android;
adb shell pm disable com.motorola.emporium;
adb shell am force-stop com.motorola.imsconfigtest;
adb shell am force-stop com.motorola.bug2go;
adb shell am force-stop com.motorola.tools.batterytracer;
adb shell am force-stop com.motorola.survey;
adb shell am force-stop com.motorola.moto.demo;
adb shell am force-stop com.motorola.iqdataupload;
adb shell am force-stop com.motorola.iplog;
adb shell am force-stop com.motorola.dfconnect.android;
adb shell am force-stop com.motorola.emporium;
adb shell am force-stop com.motorola.dfpoints.android;
adb shell am force-stop com.qualcomm.qti.modemtestmode;
adb shell am force-stop com.motorola.android.settings.modemdebug
pause
