"""设置对话框 - 关于 TestPilot"""
import customtkinter as ctk
from dialogs.base_dialog import BaseDialog
from config import (
    BG_COLOR, CARD_BG, ACCENT, ACCENT_LIGHT, ACCENT_HOVER,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_LIGHT, DIVIDER,
    FONT_UI, RADIUS_SM, RADIUS_MD, RADIUS_LG
)
from lang import t


def _CHANGELOG_ZH():
    return [
        {
            "version": "0.0.6",
            "date": "2026-12-02",
            "content": (
                "功能优化 & 问题修复：\n"
                "• 全局性能深度优化，大幅提升程序整体运行流畅度，优化启动速度与操作响应体验\n"
                "• 升级重载测试套件，兼容支持 BGS2.0、BGS3.0 双版本脚本测试能力，适配更多测试场景\n"
                "• 修改了禁用.bat，在测试空闲内存之前将 persist.sys.cam_bgs_process_enabled 改为 false，然后正常执行禁用组件功能\n"
                "• 优化 Bug2go 导出功能，修复文件导出异常、数据不全等相关问题，提升导出稳定性与文件完整性\n"
                "• 修复多项历史已知功能缺陷，进一步提升软件整体稳定性\n\n"
                "拓展测试模块新增能力：\n"
                "• 新增 Video Jitter 视频抖动自动化测试套件，完整落地自动化脚本测试效果\n"
                "• 新增 Video Jitter PTS 帧数据分析，支持 matplotlib 可视化图表生成，直观展示视频抖动、帧异常数据\n"
                "• 手动 Video Jitter 测试新增外部视频导入分析功能，支持离线视频导入解析、判定掉帧异常情况\n"
                "• 新增 Lost Photo 测试套件，同步适配支持 BGS2.0、BGS3.0 双版本脚本自动化测试\n"
                "• 新增 Lost Photo 检查照片机制，例如照片数量、照片质量的检查功能\n\n"
                "下载渠道：\n"
                "• GitHub：https://github.com/Xcw286/TestPilot\n"
                "• Gitee：https://gitee.com/xuande286/test-pilot\n\n"
                "备注：\n"
                "1、本次新增内容较大，程序使用时会出现卡顿现象为正常，待后续优化改善。\n"
                "2、云盘、乐聊渠道下载会触发拦截风险提示，只能通过U盘进行分享。\n"
                "3、如使用过程中遇到异常问题，请及时反馈，便于后续迭代优化。"
            ),
        },
        {
            "version": "0.0.5",
            "date": "2026-11-03",
            "content": (
                "功能优化 & 问题修复：\n"
                "• 全局性能深度优化，大幅提升程序整体运行流畅度，优化启动速度与操作响应体验\n"
                "• 升级重载测试套件，兼容支持 BGS2.0、BGS3.0 双版本脚本测试能力，适配更多测试场景\n"
                "• 修改了禁用.bat，在测试空闲内存之前将 persist.sys.cam_bgs_process_enabled 改为 false，然后正常执行禁用组件功能\n"
                "• 优化 Bug2go 导出功能，修复文件导出异常、数据不全等相关问题，提升导出稳定性与文件完整性\n"
                "• 修复多项历史已知功能缺陷，进一步提升软件整体稳定性\n\n"
                "拓展测试模块新增能力：\n"
                "• 新增 Video Jitter 视频抖动自动化测试套件，完整落地自动化脚本测试效果\n"
                "• 新增 Video Jitter PTS 帧数据分析，支持 matplotlib 可视化图表生成，直观展示视频抖动、帧异常数据\n"
                "• 手动 Video Jitter 测试新增外部视频导入分析功能，支持离线视频导入解析、判定掉帧异常情况\n"
                "• 新增 Lost Photo 测试套件，同步适配支持 BGS2.0、BGS3.0 双版本脚本自动化测试\n"
                "• 新增 Lost Photo 检查照片机制，例如照片数量、照片质量的检查功能\n\n"
                "备注：\n"
                "1、本次新增内容较大，程序使用时会出现卡顿现象为正常，待后续优化改善。\n"
                "2、云盘、乐聊渠道下载会触发拦截风险提示，只能通过U盘进行分享。\n"
                "3、如使用过程中遇到异常问题，请及时反馈，便于后续迭代优化。"
            ),
        },
        {
            "version": "0.0.4",
            "date": "2026-08-17",
            "content": (
                "功能优化 & 问题修复：\n"
                "• 全局性能调优，优化软件启动速度与日常交互体验，解决操作过程中卡顿问题\n"
                "• 优化录制脚本分批执行逻辑，修复 logcat 日志抓取异常、JSON 文件读取失败问题\n"
                "• 完善录制脚本自定义存储路径配置逻辑，支持脚本文件定向保存至指定目录\n"
                "• 处理录制脚本黑屏场景下执行中断故障，优化黑屏状态的兼容逻辑\n"
                "• 移除常用网站模块，精简程序功能体量\n"
                "• 修复多项历史已知缺陷，提升整体运行流畅性\n\n"
                "新增功能：\n"
                "• 手动测试模块：新增手动 Video Jitter 视频抖动专项测试能力\n"
                "• 拓展测试模块：新增重载测试套件，支持空闲内存采集、轻载、重载多场景压力测试\n"
                "• 新增 Auto Lost Capture 自动化捕获测试（区别于 Lost Photo 测试）\n"
                "• 新增 Monkey 终端日志抓取能力，完整捕获终端运行输出\n"
                "• 增强录制脚本能力，新增脚本保存、媒体文件校验检查功能\n"
                "• 新增 so 包分区推送功能，支持将 so 库文件推送至设备对应分区\n"
                "• 新增 SKU 刷写功能，支持设备 SKU 参数快速刷入\n"
                "• 上线日志追溯抓取能力，可回溯抓取历史运行日志\n"
                "• 新增跳过开机向导功能，设备刷机后可直接绕过开机引导流程\n\n"
                "备注：\n"
                "1、本次新增内容较大，程序使用时会出现卡顿现象为正常，待后续优化改善。\n"
                "2、云盘、乐聊渠道下载会触发拦截风险提示，只能通过U盘进行分享。\n"
                "3、如使用过程中遇到异常问题，请及时反馈，便于后续迭代优化。"
            ),
        },
        {
            "version": "0.0.3",
            "date": "2026-07-18",
            "content": (
                "优化：\n"
                "• 优化多处投屏显示效果，添加投屏提示\n"
                "• 优化刷机中心刷机结束提示\n"
                "• 修复 Android17 系统下查看应用包名展示异常问题\n"
                "• 改善程序启动及运行过程中的卡顿现象\n"
                "• 修复图标展示异常问题\n"
                "• 修复中英文切换时文本显示异常问题\n"
                "• 修复手动 Memory 测试调用异常问题\n\n"
                "新增：\n"
                "• 新增文件管理常用快捷路径\n"
                "• 新增问题定级表功能\n"
                "• 新增拓展测试 Reboot 重启测试功能\n"
                "• 新增录制脚本分次执行和多设备执行功能\n"
                "  （注：该脚本录制暂不支持 Parker、Horizon、CLI 屏幕）\n"
                "• 新增屏幕录制功能\n"
                "• 新增应用启动自动投屏逻辑\n\n"
                "备注：\n"
                "1、云盘、乐聊渠道下载会触发拦截风险提示，只能通过U盘进行分享。\n"
                "2、如使用过程中遇到异常问题，请及时反馈，便于后续迭代优化。"
            ),
        },
        {
            "version": "0.0.2",
            "date": "2026-04-08",
            "content": (
                "优化项：\n"
                "• 优化赋予 Root 权限、清除无障碍权限的交互提示\n"
                "• 优化程序打开和使用过程中卡顿现象\n"
                "• 修复多设备日志抓取存储异常问题\n"
                "• 更新程序图标及应用名称\n"
                "• 修复多设备刷机刷入异常问题\n"
                "• 修复常用网站页面显示异常问题\n\n"
                "新增项：\n"
                "• 脚本录制功能，修复脚本录制过程投屏相关问题\n"
                "• 中英文语言切换功能\n"
                "• 投屏模块新增读取屏幕尺寸、展示位置坐标信息\n\n"
                "备注：\n"
                "1、云盘、乐聊渠道下载会触发拦截风险提示，只能通过U盘进行分享。\n"
                "2、如使用过程中遇到异常问题，请及时反馈，便于后续迭代优化。"
            ),
        },
        {
            "version": "0.0.1",
            "date": "2026-03-14",
            "content": (
                "问题修复 & 优化：\n"
                "• 修复多设备投屏分辨率适配异常、投屏兼容性问题\n"
                "• 修复 Monkey 测试、日志抓取任务点击停止后无法立即终止的缺陷\n"
                "• 优化刷机中心，解决刷机日志展示不同步问题\n"
                "• 优化各功能窗口最大化、最小化交互体验\n\n"
                "新增功能：\n"
                "• 新增清除无障碍权限功能\n"
                "• 新增 aplog、CSI KPI trace 日志抓取能力\n"
                "• 新增设备温度监控，设备温度高于 38℃ 时弹出提示\n"
                "• 新增手动测试模块，支持手动 KPI 测试、内存测试\n"
                "• 新增常用网站快捷访问功能\n"
                "• 新增内存实时监控功能\n"
                "• 新增应用包名查看功能"
            ),
        },
    ]


def _CHANGELOG_EN():
    return [
        {
            "version": "0.0.6",
            "date": "2026-12-02",
            "content": (
                "Optimization & Bug Fixes:\n"
                "• Deep global performance optimization, greatly improving overall smoothness, startup speed and response time\n"
                "• Upgraded the overload test suite to support both BGS2.0 and BGS3.0 scripts for more test scenarios\n"
                "• Updated the disable .bat script: persist.sys.cam_bgs_process_enabled is now set to false before idle memory testing, then components are disabled as usual\n"
                "• Optimized the Bug2go export feature, fixing export errors and incomplete data for better stability and file integrity\n"
                "• Fixed multiple known historical defects to further improve overall stability\n\n"
                "New Capabilities in Extended Test:\n"
                "• Added the Video Jitter automated test suite, delivering fully automated script testing\n"
                "• Added Video Jitter PTS frame data analysis with matplotlib chart generation to visualize jitter and frame anomalies\n"
                "• Manual Video Jitter now supports importing external videos for offline analysis and drop-frame detection\n"
                "• Added the Lost Photo test suite with both BGS2.0 and BGS3.0 automated script support\n"
                "• Added Lost Photo verification checks, including photo count and photo quality\n\n"
                "Download:\n"
                "• GitHub: https://github.com/Xcw286/TestPilot\n"
                "• Gitee: https://gitee.com/xuande286/test-pilot\n\n"
                "Notes:\n"
                "1. This update includes significant changes; temporary lag is normal and will be optimized.\n"
                "2. Cloud drive and chat app downloads may trigger security warnings. Use USB transfer.\n"
                "3. If you encounter any issues, please report them for future improvements."
            ),
        },
        {
            "version": "0.0.5",
            "date": "2026-11-03",
            "content": (
                "Optimization & Bug Fixes:\n"
                "• Deep global performance optimization, greatly improving overall smoothness, startup speed and response time\n"
                "• Upgraded the overload test suite to support both BGS2.0 and BGS3.0 scripts for more test scenarios\n"
                "• Updated the disable .bat script: persist.sys.cam_bgs_process_enabled is now set to false before idle memory testing, then components are disabled as usual\n"
                "• Optimized the Bug2go export feature, fixing export errors and incomplete data for better stability and file integrity\n"
                "• Fixed multiple known historical defects to further improve overall stability\n\n"
                "New Capabilities in Extended Test:\n"
                "• Added the Video Jitter automated test suite, delivering fully automated script testing\n"
                "• Added Video Jitter PTS frame data analysis with matplotlib chart generation to visualize jitter and frame anomalies\n"
                "• Manual Video Jitter now supports importing external videos for offline analysis and drop-frame detection\n"
                "• Added the Lost Photo test suite with both BGS2.0 and BGS3.0 automated script support\n"
                "• Added Lost Photo verification checks, including photo count and photo quality\n\n"
                "Notes:\n"
                "1. This update includes significant changes; temporary lag is normal and will be optimized.\n"
                "2. Cloud drive and chat app downloads may trigger security warnings. Use USB transfer.\n"
                "3. If you encounter any issues, please report them for future improvements."
            ),
        },
        {
            "version": "0.0.4",
            "date": "2026-08-17",
            "content": (
                "Optimization & Bug Fixes:\n"
                "• Global performance tuning, optimized startup speed and daily interaction experience\n"
                "• Optimized script batch execution logic, fixed logcat capture and JSON read failures\n"
                "• Improved custom storage path configuration for recording scripts\n"
                "• Fixed script interruption on black screen scenarios\n"
                "• Removed Common Websites module to streamline the application\n"
                "• Fixed multiple historical known defects for improved stability\n\n"
                "New Features:\n"
                "• Manual Test: Added Video Jitter testing capability\n"
                "• Extended Test: Added overload test suite with idle memory collection\n"
                "• Added Auto Lost Capture automated testing (distinct from Lost Photo test)\n"
                "• Added Monkey terminal log capture for runtime output\n"
                "• Enhanced script recording with save and media file validation\n"
                "• Added SO package partition push functionality\n"
                "• Added SKU flashing for rapid device SKU configuration\n"
                "• Added retrospective log capture for historical log retrieval\n"
                "• Added Skip Setup Wizard for post-flash device initialization\n\n"
                "Notes:\n"
                "1. This update includes significant changes; temporary lag is normal and will be optimized.\n"
                "2. Cloud drive and chat app downloads may trigger security warnings. Use USB transfer.\n"
                "3. If you encounter any issues, please report them for future improvements."
            ),
        },
        {
            "version": "0.0.3",
            "date": "2026-07-18",
            "content": (
                "Optimization:\n"
                "• Improved screen mirroring display and added tips\n"
                "• Improved flash center completion notification\n"
                "• Fixed Android17 package name display issue\n"
                "• Reduced app startup and runtime lag\n"
                "• Fixed icon display issues\n"
                "• Fixed Chinese/English switching text display issues\n"
                "• Fixed Manual Memory test invocation issues\n\n"
                "New Features:\n"
                "• Added common file manager shortcuts\n"
                "• Added Severity Rating Table feature\n"
                "• Added Extended Test Reboot feature\n"
                "• Added script recording with multi-device support\n"
                "  (Note: Screen recording not supported on Parker, Horizon, CLI screens)\n"
                "• Added screen recording feature\n"
                "• Added auto screen mirroring on app launch\n\n"
                "Notes:\n"
                "1. Cloud drive and chat app downloads may trigger security warnings. Use USB transfer instead.\n"
                "2. If you encounter any issues, please report them for future improvements."
            ),
        },
        {
            "version": "0.0.2",
            "date": "2026-04-08",
            "content": (
                "Optimization:\n"
                "• Improved interaction prompts for granting Root permission and clearing accessibility permission\n"
                "• Reduced lag when opening and using the application\n"
                "• Fixed abnormal storage in multi-device log capture\n"
                "• Updated the application icon and app name\n"
                "• Fixed abnormal input issues in multi-device flashing\n"
                "• Fixed display issues on the Common Websites page\n\n"
                "New Features:\n"
                "• Added script recording, with fixes for screen mirroring issues during recording\n"
                "• Added Chinese/English language switching\n"
                "• Added screen size reading and position coordinate display to the mirroring module\n\n"
                "Notes:\n"
                "1. Cloud drive and chat app downloads may trigger security warnings. Use USB transfer instead.\n"
                "2. If you encounter any issues, please report them for future improvements."
            ),
        },
        {
            "version": "0.0.1",
            "date": "2026-03-14",
            "content": (
                "Bug Fixes & Optimization:\n"
                "• Fixed multi-device mirroring resolution adaptation and compatibility issues\n"
                "• Fixed Monkey test and log capture tasks not stopping immediately after clicking Stop\n"
                "• Optimized the Flash Center and fixed unsynchronized flash log display\n"
                "• Optimized the maximize and minimize experience of feature windows\n\n"
                "New Features:\n"
                "• Added clear accessibility permission feature\n"
                "• Added aplog and CSI KPI trace log capture\n"
                "• Added device temperature monitoring with a prompt above 38\u00b0C\n"
                "• Added Manual Test module supporting manual KPI and memory tests\n"
                "• Added quick access to common websites\n"
                "• Added real-time memory monitoring\n"
                "• Added app package name viewer"
            ),
        },
    ]


def _get_changelog():
    from lang import get_lang
    return _CHANGELOG_EN() if get_lang() == "en" else _CHANGELOG_ZH()


class SettingsDialog(BaseDialog):
    """设置弹窗 - 更新历史（左右分栏）"""

    _SEL_BG = ACCENT_LIGHT
    _HOVER_BG = "#F0F2F5"
    _ITEM_H = 64

    def __init__(self, master):
        super().__init__(master, title=t("settings.about_title"), geometry="900x650")
        self.configure(fg_color=BG_COLOR)

        self._changelog = _get_changelog()
        self._version_btns = []
        self._selected_idx = 0

        # 主容器
        main = ctk.CTkFrame(self._content, fg_color=CARD_BG, corner_radius=RADIUS_LG)
        main.pack(fill="both", expand=True, padx=24, pady=24)
        main.grid_columnconfigure(0, weight=0, minsize=200)
        main.grid_columnconfigure(1, weight=1)
        main.grid_rowconfigure(0, weight=1)

        # ── 左侧：版本列表 ──
        left = ctk.CTkFrame(main, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nswe", padx=(12, 0), pady=12)

        ctk.CTkLabel(left, text=t("settings.version_history"),
                     font=ctk.CTkFont(size=15, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY, anchor="w").pack(
            fill="x", padx=12, pady=(12, 8))

        # 分隔线
        ctk.CTkFrame(left, fg_color=DIVIDER, height=1).pack(fill="x", padx=12)

        self._version_list = ctk.CTkFrame(left, fg_color="transparent")
        self._version_list.pack(fill="both", expand=True, padx=4, pady=(8, 0))

        for idx, entry in enumerate(self._changelog):
            self._build_version_item(self._version_list, idx, entry)

        # ── 右侧：更新详情 ──
        self._detail_frame = ctk.CTkFrame(main, fg_color="transparent")
        self._detail_frame.grid(row=0, column=1, sticky="nswe", padx=(0, 12), pady=12)

        self._build_detail(0)

    def _build_version_item(self, parent, idx, entry):
        """构建左侧版本条目"""
        is_selected = (idx == self._selected_idx)
        bg = self._SEL_BG if is_selected else "transparent"

        item = ctk.CTkFrame(parent, fg_color=bg, corner_radius=RADIUS_SM,
                            height=self._ITEM_H, cursor="hand2")
        item.pack(fill="x", padx=4, pady=2)
        item.pack_propagate(False)

        # 左侧固定宽度指示区域（对齐用）
        indicator = ctk.CTkFrame(item, fg_color=ACCENT if is_selected else "transparent",
                                 width=3, corner_radius=2)
        indicator.pack(side="left", fill="y", padx=(8, 8))

        text_frame = ctk.CTkFrame(item, fg_color="transparent")
        text_frame.pack(side="left", fill="both", expand=True)

        version_lbl = ctk.CTkLabel(text_frame, text=f"V{entry['version']}",
                                   font=ctk.CTkFont(size=14, weight="bold", family=FONT_UI),
                                   text_color=ACCENT if is_selected else TEXT_PRIMARY,
                                   anchor="w")
        version_lbl.pack(anchor="w", pady=(10, 0))

        date_lbl = ctk.CTkLabel(text_frame, text=entry["date"],
                                font=ctk.CTkFont(size=11, family=FONT_UI),
                                text_color=TEXT_LIGHT, anchor="w")
        date_lbl.pack(anchor="w")

        # 悬停效果
        def on_enter(e):
            if idx != self._selected_idx:
                item.configure(fg_color=self._HOVER_BG)

        def on_leave(e):
            if idx != self._selected_idx:
                item.configure(fg_color="transparent")

        def on_click(e):
            self._select_version(idx)

        for w in (item, text_frame, version_lbl, date_lbl):
            w.bind("<Enter>", on_enter)
            w.bind("<Leave>", on_leave)
            w.bind("<Button-1>", on_click)

        self._version_btns.append({"frame": item, "version": version_lbl, "date": date_lbl})

    def _select_version(self, idx):
        """切换选中版本"""
        if idx == self._selected_idx:
            return
        old = self._selected_idx
        self._selected_idx = idx

        # 更新左侧高亮
        for i, btn in enumerate(self._version_btns):
            is_sel = (i == idx)
            btn["frame"].configure(fg_color=self._SEL_BG if is_sel else "transparent")
            btn["version"].configure(text_color=ACCENT if is_sel else TEXT_PRIMARY)

        # 更新右侧详情
        self._build_detail(idx)

    def _build_detail(self, idx):
        """构建右侧更新详情"""
        for w in self._detail_frame.winfo_children():
            w.destroy()

        entry = self._changelog[idx]

        # 标题
        ctk.CTkLabel(self._detail_frame, text=t("settings.update_detail"),
                     font=ctk.CTkFont(size=16, weight="bold", family=FONT_UI),
                     text_color=TEXT_PRIMARY, anchor="w").pack(
            fill="x", padx=16, pady=(16, 4))

        # 日期
        ctk.CTkLabel(self._detail_frame, text=entry["date"],
                     font=ctk.CTkFont(size=12, family=FONT_UI),
                     text_color=TEXT_LIGHT, anchor="w").pack(
            fill="x", padx=16, pady=(0, 12))

        # 分隔线
        ctk.CTkFrame(self._detail_frame, fg_color=DIVIDER, height=1).pack(
            fill="x", padx=16)

        # 内容
        content = entry["content"].strip() if entry["content"].strip() else t("settings.update_empty")

        scroll = ctk.CTkScrollableFrame(self._detail_frame, fg_color="transparent",
                                        scrollbar_button_color=DIVIDER,
                                        scrollbar_button_hover_color=TEXT_LIGHT)
        scroll.pack(fill="both", expand=True, padx=8, pady=(12, 8))

        ctk.CTkLabel(scroll, text=content,
                     font=ctk.CTkFont(size=13, family=FONT_UI),
                     text_color=TEXT_SECONDARY, anchor="w",
                     justify="left").pack(fill="x", padx=12, pady=8)
