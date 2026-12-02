import customtkinter as ctk
from config import BG_COLOR, FONT_UI


class BaseDialog(ctk.CTkToplevel):
    """Base dialog using native Windows title bar (minimize, maximize, close)
    and centered positioning on screen."""

    def __init__(self, master, title="", geometry="800x600"):
        super().__init__(master)

        self.title(title)
        self.configure(fg_color=BG_COLOR)
        # Associate with parent window for proper Windows behavior
        self.transient(master)

        # Parse intended dimensions from geometry string (e.g. "960x700")
        try:
            parts = geometry.split("x")
            self._intended_w = int(parts[0])
            self._intended_h = int(parts[1])
        except (ValueError, IndexError):
            self._intended_w = 800
            self._intended_h = 600

        # Apply geometry
        self.geometry(f"{self._intended_w}x{self._intended_h}")
        self.minsize(400, 300)

        # Content area (all dialog widgets go here)
        self._content = ctk.CTkFrame(self, fg_color=BG_COLOR)
        self._content.pack(fill="both", expand=True)

        # Defer centering until after content is fully laid out
        self.after(50, self._center_on_screen)

    def _center_on_screen(self):
        """Center the dialog on the screen using intended dimensions."""
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        w = self._intended_w
        h = self._intended_h
        x = (sw - w) // 2
        y = (sh - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")
        # Ensure dialog is in front (topmost trick for Windows)
        try:
            self.attributes("-topmost", True)
            self.lift()
            self.focus_force()
            self.after(150, lambda: self.attributes("-topmost", False))
        except Exception:
            pass

    def _on_close(self):
        """Close the dialog. Override in subclasses for cleanup."""
        self.destroy()
