"""Floating Windows panel for hands-free Jarvis."""

import ctypes
from ctypes import wintypes
import logging
import re
import sqlite3
from threading import Lock
import time

logger = logging.getLogger("hey-jarvis")
BACKGROUND = "#161616"
TEXT = "#f5f5f5"
MUTED = "#b4b4b4"
TRANSPARENT = "#010101"


class WorkspacePresence:
    """Track visible My Workspace tabs, including after a browser failure."""

    ttl = 8

    def __init__(self):
        self.tabs = {}
        self.lock = Lock()

    def report(self, data):
        tab = data.get("tab")
        visible = data.get("visible")
        sequence = data.get("sequence")
        if (not isinstance(tab, str) or not re.fullmatch(r"[\w-]{1,64}", tab)
                or type(visible) is not bool or type(sequence) is not int or sequence < 1):
            raise ValueError("Invalid workspace presence.")
        now = time.monotonic()
        with self.lock:
            previous = self.tabs.get(tab)
            if previous is None or sequence > previous[0]:
                self.tabs[tab] = (sequence, visible, now)

    def visible(self):
        cutoff = time.monotonic() - self.ttl
        with self.lock:
            self.tabs = {tab: info for tab, info in self.tabs.items() if info[2] >= cutoff}
            return any(visible for _, visible, _ in self.tabs.values())


def workspace_in_foreground():
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    title = ctypes.create_unicode_buffer(128)
    user.GetWindowTextW(user.GetForegroundWindow(), title, len(title))
    return title.value.startswith("JARVIS · My Workspace")


def countdown(deadline, now):
    remaining = max(0, int(deadline) - int(now))
    hours, rest = divmod(remaining, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"


class MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
    ]


def work_area(x, y):
    user = ctypes.windll.user32
    user.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
    user.MonitorFromPoint.restype = wintypes.HMONITOR
    user.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(MonitorInfo))
    monitor = user.MonitorFromPoint(wintypes.POINT(x, y), 2)
    info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
    if monitor and user.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return info.work
    area = wintypes.RECT()
    user.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)
    return area


def show_floating(window):
    user = ctypes.windll.user32
    user.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    user.GetAncestor.restype = wintypes.HWND
    user.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
    user.SetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.LONG)
    window.update_idletasks()
    # Set the native wrapper's tool-window and no-activate styles before showing it.
    handle = user.GetAncestor(window.winfo_id(), 2)
    if handle:
        style = user.GetWindowLongW(handle, -20)
        user.SetWindowLongW(handle, -20, (style | 0x08000080) & ~0x00040000)
    window.deiconify()


class FloatingPanel:
    icon_size = 70
    popup_size = (215, 69)
    timer_size = (150, 39)
    gap = 7

    def __init__(self, assistant):
        import tkinter as tk
        from PIL import Image, ImageDraw, ImageTk

        self.assistant = assistant
        self.root = tk.Tk()
        from screen_tutor import ScreenTutor
        assistant.tutor = ScreenTutor(assistant, self.root)
        self.shown = False
        self.timer_visible = False
        self.menu_visible = False
        self.alarm_deadline = 0
        self.deadline = 0
        self.anchor = None
        self.hide_job = None
        self.dragging = False
        self.setup_window(self.root)

        self.orb = tk.Canvas(self.root, width=self.icon_size, height=self.icon_size,
                             bg=TRANSPARENT, highlightthickness=0, cursor="hand2")
        self.orb.pack()
        self.icons = {}
        for state, ring, hi, rim, fill in (
            ("ready", "#bdbdbd", "#ededed", "#5a5a5a", "#242424"),
            ("active", "#f3f3f3", "#ffffff", "#8c8c8c", "#373737"),
            ("idle", "#777777", "#b3b3b3", "#414141", "#202020"),
        ):
            icon = Image.new("RGBA", (self.icon_size * 3, self.icon_size * 3))
            draw = ImageDraw.Draw(icon)
            draw.ellipse((7, 7, 202, 202), fill="#111111", outline=rim, width=4)
            draw.ellipse((22, 22, 187, 187), outline="#343434", width=3)
            draw.arc((22, 22, 187, 187), 198, 300, fill=ring, width=5)
            draw.arc((22, 22, 187, 187), 18, 111, fill=ring, width=5)
            draw.arc((34, 34, 175, 175), 127, 153, fill=hi, width=4)
            draw.arc((34, 34, 175, 175), 305, 336, fill=hi, width=4)
            draw.ellipse((51, 51, 158, 158), fill=fill, outline=rim, width=3)
            draw.ellipse((91, 162, 118, 171), fill=ring)
            self.icons[state] = ImageTk.PhotoImage(icon.resize((self.icon_size, self.icon_size), Image.Resampling.LANCZOS))
        self.orb_image = self.orb.create_image(self.icon_size / 2, self.icon_size / 2, image=self.icons["idle"])
        self.orb.create_text(self.icon_size / 2, 34, text="J", fill=TEXT, font=("Segoe UI Semibold", 18))

        self.timer = tk.Toplevel(self.root)
        self.setup_window(self.timer)
        clock = self.card(self.timer, self.timer_size, 19, "#242424", "#585858")
        clock.create_text(13, 19, anchor="w", text="FOCUS", fill="#c9c9c9", font=("Segoe UI Semibold", 8))
        self.time_value = clock.create_text(self.timer_size[0] - 12, 19, anchor="e", text="", fill=TEXT, font=("Consolas", 15, "bold"))
        self.clock = clock

        self.alarm = tk.Toplevel(self.root)
        self.setup_window(self.alarm)
        self.alarm.title("Jarvis focus alarm")
        panel = tk.Frame(self.alarm, bg=BACKGROUND, highlightbackground="#646464", highlightthickness=1)
        panel.pack(fill="both", expand=True)
        tk.Label(panel, text="Focus timer complete", bg=BACKGROUND, fg=TEXT,
                 font=("Segoe UI Semibold", 15)).pack(pady=(13, 2))
        self.alarm_prompt = tk.Label(panel, bg=BACKGROUND, fg=MUTED, font=("Segoe UI", 10))
        self.alarm_prompt.pack()
        self.alarm_button = tk.Button(panel, text="Stop alarm", command=self.dismiss_alarm,
                                      bg=TEXT, fg=BACKGROUND, activebackground="#dedede",
                                      activeforeground=BACKGROUND, bd=0, cursor="hand2",
                                      font=("Segoe UI Semibold", 10), padx=20, pady=5)
        self.alarm_button.pack(pady=(11, 12))

        self.popup = tk.Toplevel(self.root)
        self.setup_window(self.popup)
        menu = self.card(self.popup, self.popup_size, 11, BACKGROUND, "#555555")
        self.status = menu.create_text(13, 16, anchor="w", text="Say Hey Jarvis", fill=MUTED, font=("Segoe UI", 9))
        self.menu = menu
        workspace = tk.Button(menu, text="Return to My Workspace  ↗", command=self.return_to_workspace,
                              bg="#313131", fg=TEXT, activebackground="#494949", activeforeground=TEXT,
                              bd=0, relief="flat", cursor="hand2", takefocus=False,
                              font=("Segoe UI Semibold", 9))
        menu.create_window(10, 29, anchor="nw", width=self.popup_size[0] - 20, height=29, window=workspace)

        self.orb.bind("<Enter>", self.hover)
        self.orb.bind("<Leave>", self.schedule_hide)
        self.orb.bind("<ButtonPress-1>", self.drag_start)
        self.orb.bind("<B1-Motion>", self.drag_move)
        self.orb.bind("<ButtonRelease-1>", self.drag_end)
        for widget in (menu, workspace, clock):
            widget.bind("<Enter>", self.cancel_hide)
            widget.bind("<Leave>", self.schedule_hide)

    def setup_window(self, window):
        window.withdraw()
        window.title("Jarvis floating panel")
        window.overrideredirect(True)
        window.attributes("-topmost", True, "-transparentcolor", TRANSPARENT)
        window.configure(bg=TRANSPARENT)
        window.resizable(False, False)

    def card(self, window, size, radius, fill, outline):
        import tkinter as tk
        from PIL import Image, ImageDraw, ImageTk

        width, height = size
        surface = Image.new("RGBA", (width * 3, height * 3))
        draw = ImageDraw.Draw(surface)
        draw.rounded_rectangle((2, 2, width * 3 - 3, height * 3 - 3),
                               radius=radius * 3, fill=fill, outline=outline, width=3)
        canvas = tk.Canvas(window, width=width, height=height, bg=TRANSPARENT, highlightthickness=0)
        canvas.pack()
        canvas.photo = ImageTk.PhotoImage(surface.resize(size, Image.Resampling.LANCZOS))
        canvas.create_image(0, 0, anchor="nw", image=canvas.photo)
        return canvas

    def cancel_hide(self, _event=None):
        if self.hide_job is not None:
            self.root.after_cancel(self.hide_job)
            self.hide_job = None

    def hover(self, _event=None):
        self.cancel_hide()
        if self.shown and not self.dragging and not self.menu_visible:
            self.menu_visible = True
            show_floating(self.popup)

    def hide_menu(self):
        self.cancel_hide()
        self.menu_visible = False
        self.popup.withdraw()

    def schedule_hide(self, _event=None):
        self.cancel_hide()
        self.hide_job = self.root.after(260, self.hide_when_outside)

    def hide_when_outside(self):
        self.hide_job = None
        x, y = self.root.winfo_pointerxy()
        for window in (self.root, self.popup, self.timer):
            if window.winfo_viewable():
                left, top = window.winfo_rootx(), window.winfo_rooty()
                if left <= x < left + window.winfo_width() and top <= y < top + window.winfo_height():
                    return
        self.hide_menu()

    def return_to_workspace(self):
        self.hide_menu()
        self.assistant.open_dashboard()

    def drag_start(self, event):
        self.drag_origin = (event.x_root, event.y_root)
        self.drag_anchor = self.anchor

    def drag_move(self, event):
        dx, dy = event.x_root - self.drag_origin[0], event.y_root - self.drag_origin[1]
        if not self.dragging and abs(dx) + abs(dy) < 5:
            return
        self.dragging = True
        if self.menu_visible:
            self.hide_menu()
        self.anchor = (self.drag_anchor[0] + dx, self.drag_anchor[1] + dy)
        self.place()

    def drag_end(self, _event):
        moved = self.dragging
        self.dragging = False
        if not moved:
            self.hover()

    def place(self):
        if self.anchor is None:
            area = work_area(0, 0)
            self.anchor = (area.right - self.icon_size - 20, area.bottom - self.icon_size - 20)
        x, y = self.anchor
        gap = self.gap
        size = self.icon_size
        area = work_area(x + size // 2, y + size // 2)
        x = max(area.left + 4, min(x, area.right - size - 4))
        y = max(area.top + 4, min(y, area.bottom - size - 4))
        self.anchor = (x, y)
        self.root.geometry(f"{size}x{size}+{x}+{y}")

        timer_w, timer_h = self.timer_size
        timer_x = x - timer_w - gap if x - timer_w - gap >= area.left else x + size + gap
        timer_y = y + (size - timer_h) // 2
        self.timer.geometry(f"{timer_w}x{timer_h}+{timer_x}+{timer_y}")

        popup_w, popup_h = self.popup_size
        popup_x = max(area.left + 4, min(x + size - popup_w, area.right - popup_w - 4))
        popup_y = y - popup_h - gap if y - popup_h - gap >= area.top else y + size + gap
        self.popup.geometry(f"{popup_w}x{popup_h}+{popup_x}+{popup_y}")

    def dismiss_alarm(self):
        try:
            self.assistant.focus_alarm.dismiss(self.alarm_deadline)
        except (sqlite3.Error, ValueError):
            logger.warning("Could not dismiss the focus alarm.", exc_info=True)
        self.update_alarm()

    def update_alarm(self):
        deadline = self.assistant.focus_alarm.ringing
        if deadline:
            voice_available = not (self.assistant.paused.is_set() or "error" in self.assistant.dashboard_status)
            self.alarm_prompt.configure(text='Say "Stop" or click below.' if voice_available else "Click below to silence it.")
        if deadline != self.alarm_deadline:
            self.alarm_deadline = deadline
            if deadline:
                area = work_area(*self.root.winfo_pointerxy())
                x = (area.left + area.right - 332) // 2
                self.alarm.geometry(f"332x135+{x}+{area.top + 24}")
                show_floating(self.alarm)
            else:
                self.alarm.withdraw()

    def update_timer(self, now):
        try:
            self.deadline = self.assistant.plan.focus_deadline()
        except sqlite3.Error:
            logger.warning("Floating icon could not read the focus timer.", exc_info=True)

        running = self.deadline > now
        if running:
            self.clock.itemconfigure(self.time_value, text=countdown(self.deadline, now))
        if running != self.timer_visible:
            self.timer_visible = running
            if running and self.shown:
                show_floating(self.timer)
            else:
                self.timer.withdraw()

    def update_status(self):
        state = self.assistant.dashboard_status
        labels = {
            "starting": ("idle", "Starting"),
            "activated": ("active", "Listening"),
            "waiting for command": ("active", "Listening"),
            "waiting for task name": ("active", "Waiting for a task name"),
            "waiting for focus duration": ("active", "Waiting for a duration"),
            "working": ("active", "Working"),
            "answering": ("active", "Answering"),
            "reading screen": ("active", "Reading screen"),
            "speaking": ("active", "Speaking"),
        }
        if self.assistant.paused.is_set():
            color, label = "idle", "Mic paused"
        elif "error" in state:
            color, label = "idle", "Mic unavailable"
        else:
            color, label = labels.get(state, ("ready", "Say Hey Jarvis"))
        self.orb.itemconfigure(self.orb_image, image=self.icons[color])
        self.menu.itemconfigure(self.status, text=label)

    def tick(self):
        if self.assistant.stop.is_set():
            self.root.quit()
            return
        self.update_timer(int(time.time()))
        self.update_alarm()
        visible = (not self.assistant.panel_hidden.is_set()
                   and self.assistant.tutor.current is None
                   and not self.assistant.workspace_presence.visible()
                   and not workspace_in_foreground())
        if visible != self.shown:
            self.shown = visible
            if visible:
                self.place()
                show_floating(self.root)
                if self.timer_visible:
                    show_floating(self.timer)
            else:
                self.hide_menu()
                self.timer.withdraw()
                self.root.withdraw()
        if self.shown:
            self.update_status()
        self.root.after(400, self.tick)

    def run(self):
        try:
            self.tick()
            self.root.mainloop()
        finally:
            self.root.destroy()
