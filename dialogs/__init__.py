from .base_dialog import BaseDialog
from .adb_query import ADBQueryDialog
from .log_capture import LogCaptureDialog
from .apk_install import APKInstallDialog
from .screenshot import ScreenshotDialog
from .file_manager import FileManagerDialog
from .system_info import SystemInfoDialog
from .device_control import DeviceControlDialog
from .bugreport import Bug2goReportDialog
from .monkey_test import MonkeyTestDialog
from .temp_monitor import TempMonitorDialog
from .manual_kpi import ManualKPIDialog
from .package_list import PackageListDialog
from .memory_monitor import MemoryMonitorDialog
from .record_script import RecordScriptDialog
from .severity_table import SeverityTableDialog
from .push_so import PushSODialog
from .sku_flash import SKUFlashDialog
import customtkinter as ctk
from config import ACCENT, ACCENT_LIGHT, TEXT_PRIMARY, FONT_UI

# Global registry for log capture dialog instance
_log_capture_instance = None

def register_log_capture(instance):
    """Register the log capture dialog instance globally"""
    global _log_capture_instance
    _log_capture_instance = instance

def get_log_capture():
    """Get the registered log capture dialog instance"""
    return _log_capture_instance

def ask_yes_no(parent, title, message, yes_text="Yes", no_text="No"):
    """Custom Yes/No confirmation dialog with bilingual support"""
    result = [False]
    
    dialog = ctk.CTkToplevel(parent)
    dialog.title(title)
    dialog.configure(fg_color="#F8F9FA")
    dialog.transient(parent)
    dialog.grab_set()
    dialog.resizable(False, False)
    
    # Set minimum size
    dialog.minsize(400, 200)
    
    # Main frame
    main_frame = ctk.CTkFrame(dialog, fg_color="transparent")
    main_frame.pack(fill="both", expand=True, padx=20, pady=20)
    
    # Message label
    msg_label = ctk.CTkLabel(
        main_frame, text=message,
        font=ctk.CTkFont(size=13, family=FONT_UI),
        text_color=TEXT_PRIMARY, justify="left", wraplength=350
    )
    msg_label.pack(pady=(10, 20), anchor="w")
    
    # Button frame
    btn_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
    btn_frame.pack(fill="x", side="bottom")
    
    def on_yes():
        result[0] = True
        dialog.destroy()
    
    def on_no():
        result[0] = False
        dialog.destroy()
    
    # No button (left)
    no_btn = ctk.CTkButton(
        btn_frame, text=no_text, width=100, height=32,
        fg_color="#E5E7EB", text_color="#374151",
        hover_color="#D1D5DB",
        font=ctk.CTkFont(size=12, family=FONT_UI),
        command=on_no
    )
    no_btn.pack(side="left", padx=(0, 10))
    
    # Yes button (right)
    yes_btn = ctk.CTkButton(
        btn_frame, text=yes_text, width=100, height=32,
        fg_color=ACCENT, text_color="white",
        hover_color=ACCENT_LIGHT,
        font=ctk.CTkFont(size=12, family=FONT_UI),
        command=on_yes
    )
    yes_btn.pack(side="right")
    
    # Center dialog on screen
    dialog.update_idletasks()
    w = dialog.winfo_width()
    h = dialog.winfo_height()
    sw = dialog.winfo_screenwidth()
    sh = dialog.winfo_screenheight()
    x = (sw - w) // 2
    y = (sh - h) // 2
    dialog.geometry(f"+{x}+{y}")
    
    # Wait for dialog to close
    dialog.wait_window()
    
    return result[0]

__all__ = [
    "BaseDialog",
    "ADBQueryDialog",
    "LogCaptureDialog",
    "APKInstallDialog",
    "ScreenshotDialog",
    "FileManagerDialog",
    "SystemInfoDialog",
    "DeviceControlDialog",
    "Bug2goReportDialog",
    "MonkeyTestDialog",
    "TempMonitorDialog",
    "ManualKPIDialog",
    "PackageListDialog",
    "MemoryMonitorDialog",
    "RecordScriptDialog",
    "SeverityTableDialog",
    "PushSODialog",
    "SKUFlashDialog",
    "ask_yes_no",
    "register_log_capture",
    "get_log_capture",
]
