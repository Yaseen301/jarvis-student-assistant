"""Floating Windows panel for hands-free Jarvis."""

import ctypes
from ctypes import wintypes
import logging
import re
import sqlite3
from threading import Lock, Thread
from contextlib import closing
from queue import SimpleQueue
import os
import math
import winsound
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
    popup_size = (380, 132)
    timer_size = (150, 39)
    gap = 7

    def __init__(self, assistant):
        import tkinter as tk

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

        self.mode = None
        self.busy = False
        self.animation = None
        self.fading = None
        self.results = SimpleQueue()
        self.settings = {"island": 0, "tasks": 1, "motion": 1, "cues": 0}
        with closing(assistant.plan.connect()) as db:
            for key in self.settings:
                row = db.execute("SELECT value FROM settings WHERE key=?", ("panel_"+key,)).fetchone()
                if row:
                    self.settings[key] = row[0]
            pos = dict(db.execute("SELECT key,value FROM settings WHERE key IN ('panel_x','panel_y')"))
            if len(pos) == 2:
                self.anchor = (pos["panel_x"], pos["panel_y"])
        self.free_anchor = self.anchor
        self.orb = tk.Canvas(self.root, bg=TRANSPARENT, highlightthickness=0, cursor="hand2")
        self.orb.pack()
        self.draw_icon()
        self.animate_icon()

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
        self.menu = tk.Canvas(self.popup, bg=TRANSPARENT, highlightthickness=0)
        self.menu.pack()
        self.bindings = []
        self.entry = tk.Entry(self.menu, bg="#202024", fg=TEXT, insertbackground=TEXT,
                              relief="flat", font=("Segoe UI", -16), bd=0)
        self.minutes = tk.Entry(self.menu,bg="#29292f",fg=TEXT,insertbackground=TEXT,
                                justify="center",relief="flat",font=("Segoe UI Semibold",-16))
        self.set_minutes(25)
        self.entry.bind("<Return>", self.submit)
        self.popup.bind("<Escape>", lambda _: self.hide_menu())
        self.popup.bind("<FocusOut>", self.check_focus)
        self.orb.bind("<Button-3>", lambda _: self.open_panel("settings"))
        self.orb.bind("<Enter>", self.hover)
        self.orb.bind("<Leave>", self.schedule_hide)
        self.orb.bind("<ButtonPress-1>", self.drag_start)
        self.orb.bind("<B1-Motion>", self.drag_move)
        self.orb.bind("<ButtonRelease-1>", self.drag_end)
        for widget in (self.menu, clock):
            widget.bind("<Enter>", self.cancel_hide)
            widget.bind("<Leave>", self.schedule_hide)

    def draw_icon(self):
        from PIL import Image, ImageDraw, ImageTk
        self.island = bool(self.settings["island"])
        w, h = (102, 46) if self.island else (66, 66)
        self.size = w, h
        c = self.orb
        c.configure(width=w, height=h)
        c.delete("all")
        art = Image.new("RGBA", (w*3, h*3))
        d = ImageDraw.Draw(art)
        d.rounded_rectangle((4,4,w*3-5,h*3-5), h*1.5-4, "#0d0d10", "#79797e", 3)
        c.photo = ImageTk.PhotoImage(art.resize((w,h), Image.Resampling.LANCZOS))
        c.create_image(0,0,anchor="nw",image=c.photo)
        x, y = (26,23) if self.island else (33,33)
        r = 16 if self.island else 25
        c.create_oval(x-r,y-r,x+r,y+r,outline="#414147")
        self.arcs = [c.create_arc(x-r,y-r,x+r,y+r,style="arc",extent=83,width=2,
                                   outline=TEXT) for _ in range(2)]
        c.create_text(x,y-1,text="J",fill=TEXT,font=("Georgia",-r,"bold"))
        self.bars = []
        if self.island:
            for i in range(5):
                self.bars.append(c.create_line(56+i*7,20,56+i*7,26,width=3,capstyle="round",fill=TEXT))

    def animate_icon(self):
        motion = self.settings["motion"] and self.shown
        active = getattr(self, "active", False)
        t = time.monotonic() if motion else 0
        if self.shown:
            for i, arc in enumerate(self.arcs):
                self.orb.itemconfigure(arc,start=(t*(140 if active else 18)+i*180+12)%360,
                                       extent=90+18*math.sin(t*2),outline=TEXT if active or self.mode else MUTED)
            for i, bar in enumerate(self.bars):
                dy = 2 + (8 if active else 4)*(1+math.sin(t*(8 if active else 2)+i*1.4))/2
                self.orb.coords(bar,56+i*7,23-dy,56+i*7,23+dy)
        self.root.after(32 if motion else 160,self.animate_icon)

    def persist(self, **values):
        try:
            with closing(self.assistant.plan.connect()) as db, db:
                db.executemany("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
                               [("panel_"+k,int(v)) for k,v in values.items()])
        except sqlite3.Error:
            logger.warning("Could not save floating icon preferences")

    def switch(self, key, value):
        if key == "mic":
            self.assistant.toggle_pause(self.assistant.icon, None)
        else:
            self.settings[key] = int(value)
            self.persist(**{key:value})
            if key == "island":
                self.draw_icon()
                self.anchor = self.free_anchor
        self.open_panel("settings")

    def bind_item(self, tag, event, callback):
        token = self.menu.tag_bind(tag,event,callback)
        self.bindings.append((tag,event,token))

    def button(self, x, y, w, text, action, selected=False):
        c = self.menu
        tag = "button%d_%d" % (x,y)
        bg = "#eeeeef" if selected else "#262629"
        shape = c.create_polygon(x+10,y,x+10,y,x+w-10,y,x+w-10,y,x+w,y,
                                 x+w,y+10,x+w,y+10,x+w,y+24,x+w,y+24,x+w,y+34,
                                 x+w-10,y+34,x+w-10,y+34,x+10,y+34,x+10,y+34,x,y+34,
                                 x,y+24,x,y+24,x,y+10,x,y+10,x,y,smooth=True,fill=bg,tags=tag)
        c.create_text(x+w/2,y+17,text=text,fill="#101010" if selected else TEXT,
                      font=("Segoe UI Semibold",-13),tags=tag)
        def highlight(over):
            c.configure(cursor="hand2" if over else "")
            c.itemconfigure(shape,fill=("#ffffff" if selected else "#414145") if over else bg)
        self.bind_item(tag,"<Enter>",lambda _: highlight(True))
        self.bind_item(tag,"<Leave>",lambda _: highlight(False))
        self.bind_item(tag,"<Button-1>",lambda _: action())

    def refresh_summary(self):
        if not self.settings["tasks"]:
            return "Click the icon to type a command"
        try:
            with closing(self.assistant.plan.connect()) as db:
                row = db.execute("""SELECT title, count(*) OVER () FROM tasks WHERE done=0
                    ORDER BY CASE priority WHEN 'High' THEN 0 WHEN 'Normal' THEN 1 ELSE 2 END,
                    due='', due, id DESC LIMIT 1""").fetchone()
            return f"{row[1]} open  ·  {row[0]}" if row else "All caught up for now."
        except sqlite3.Error:
            return "Open My Workspace to see your tasks."

    def load_tasks(self):
        state = self.assistant.plan.snapshot()
        today = time.localtime()[:3]
        rows = [t for t in state["tasks"] if not t["done"] or
                (t["completed_at"] and time.localtime(t["completed_at"])[:3] == today)]
        target = state["focus_target"] or {}
        rows.sort(key=lambda t: ({"High":0,"Normal":1,"Low":2}.get(t["priority"],1),
                                 t["due"] or "9999", -t["id"]))
        return rows, state["focus_end"], state["focus_alarm_end"], target

    def show_tasks(self, page=0):
        try:
            self.task_state = self.load_tasks()
        except sqlite3.Error:
            self.root.bell()
            return
        self.page = max(0,min(page,(len(self.task_state[0])-1)//5))
        self.task_poll = time.monotonic()+1.5
        self.open_panel("tasks")

    def set_minutes(self, value):
        self.minutes.delete(0,"end")
        self.minutes.insert(0,str(value))

    def task_action(self, key=None, done=None):
        plan = self.assistant.plan
        try:
            if done is not None:
                plan.set_panel_task(key,done)
            elif key:
                value = self.minutes.get().strip()
                if not value.isdecimal() or len(value)>3 or not 1 <= int(value) <= 180:
                    self.menu.itemconfigure(self.hint,text="Enter 1–180 minutes, then click Focus.")
                    self.minutes.focus_set()
                    self.minutes.selection_range(0,"end")
                    return
                plan.focus(int(value), task_key=key, expected_end=self.task_state[1])
            else:
                plan.focus(0, expected_end=self.task_state[1])
            self.update_timer(int(time.time()))
            self.show_tasks(self.page)
        except (ValueError,sqlite3.Error):
            self.show_tasks(self.page)
            self.menu.itemconfigure(self.hint,text="Couldn’t apply that change. Check and retry.")

    def draw_tasks(self):
        c = self.menu
        self.task_clock = None
        rows, end, alarm, target = self.task_state
        running = end > time.time()
        def label(x,y,text,size=13,color=TEXT):
            return c.create_text(x,y,anchor="w",text=text,fill=color,font=("Segoe UI Semibold",-size))
        label(18,28,"Daily tasks",19)
        label(134,29,f"{sum(not t['done'] for t in rows)} open",13,MUTED)
        self.button(265,11,56,"Ask",lambda:self.open_panel("command"))
        self.button(327,11,35,"×",self.hide_menu)
        if not rows:
            label(20,131,"No tasks yet.",17)
            label(20,161,"Use Ask and type “Add a task called review notes”.",13,MUTED)
        for index,t in enumerate(rows[self.page*5:self.page*5+5]):
            y = 54+index*54
            key, done = t["focus_key"],bool(t["done"])
            active = running and key == target.get("task_key")
            c.create_line(18,y,362,y,fill="#303036")
            self.button(18,y+10,34,"✓" if done else "○",
                        lambda k=key,d=done:self.task_action(k,not d),done)
            name = label(63,y+17,"",14,MUTED if done else TEXT)
            self.fit(name,t["title"],284)
            if done:
                c.itemconfigure(name,font=("Segoe UI",-14,"overstrike"))
            detail = "Done today" if done else "In focus" if active else t["category"]
            if t["due"] and not done:
                detail += "  ·  Due " + t["due"]
            label(63,y+36,detail,12,MUTED)
            if not running and not alarm and not done:
                self.button(292,y+10,70,"Focus",lambda k=key:self.task_action(k),True)
            elif active:
                label(298,y+27,"Active",13)
        c.create_line(18,325,362,325,fill="#38383e")
        self.hint = label(18,345,"",12,MUTED)
        if alarm:
            self.fit(self.hint,"Focus session finished")
            self.button(18,364,344,"Stop alarm",self.dismiss_alarm,True)
        elif running:
            self.fit(self.hint,target.get("title","General study"))
            self.task_clock = label(19,381,countdown(end,time.time()),21)
            self.button(209,364,153,"End focus",self.task_action,True)
        else:
            self.fit(self.hint,"Choose minutes, then click Focus beside a task.")
            for i,n in enumerate((25,45,60)):
                self.button(18+i*57,364,51,str(n),lambda v=n:self.set_minutes(v))
            self.minutes.place(x=202,y=364,width=77,height=34)
            label(289,380,"min",13,MUTED)
        if self.page:
            self.button(18,412,93,"‹ Previous",lambda:self.show_tasks(self.page-1))
        c.create_text(190,429,text=f"{self.page+1} / {max(1,(len(rows)+4)//5)}",
                      fill=MUTED,font=("Segoe UI",-13))
        if (self.page+1)*5 < len(rows):
            self.button(269,412,93,"Next ›",lambda:self.show_tasks(self.page+1))

    def open_panel(self, mode):
        from PIL import Image, ImageDraw, ImageTk
        self.cancel_hide()
        if self.fading:
            self.root.after_cancel(self.fading)
            self.fading = None
        if self.animation:
            self.root.after_cancel(self.animation)
            self.animation = None
        opening = not self.mode
        leaving_tasks = self.mode == "tasks" and mode != "tasks"
        self.mode = mode
        if mode == "tasks":
            self.timer.withdraw()
        elif leaving_tasks and self.timer_visible and self.shown:
            show_floating(self.timer)
        self.menu_visible = True
        self.popup_size = w,h = (380, {"hover":132,"command":112,"settings":404,"tasks":460}[mode])
        self.place()
        c = self.menu
        for binding in self.bindings:
            c.tag_unbind(*binding)
        self.bindings.clear()
        c.delete("all")
        self.entry.place_forget()
        self.minutes.place_forget()
        c.configure(width=w,height=h,cursor="")
        surface = Image.new("RGBA",(w*3,h*3))
        draw = ImageDraw.Draw(surface)
        draw.rounded_rectangle((2,2,w*3-3,h*3-3),54,"#101013","#595960",3)
        if mode in ("command","settings"):
            draw.rounded_rectangle((48,136,1092,282),36,"#202024","#55555c",3)
        c.photo = ImageTk.PhotoImage(surface.resize((w,h),Image.Resampling.LANCZOS))
        c.create_image(0,0,anchor="nw",image=c.photo)
        self.status = c.create_text(358,24,anchor="e",fill=MUTED,font=("Segoe UI",-12))
        if mode == "tasks":
            self.draw_tasks()
        elif mode == "hover":
            hour = time.localtime().tm_hour
            greeting = "Morning" if hour < 12 else "Afternoon" if hour < 18 else "Evening"
            name = os.environ.get("JARVIS_DISPLAY_NAME","").strip()[:12]
            c.create_text(20,24,anchor="w",text=greeting+(", "+name if name else "")+".",
                          fill=TEXT,font=("Segoe UI Semibold",-19))
            self.summary = c.create_text(20,56,anchor="w",fill="#d0d0d4",font=("Segoe UI",-15))
            self.fit(self.summary,self.refresh_summary())
            self.button(18,82,99,"Tasks",self.show_tasks,True)
            self.button(124,82,83,"Ask",lambda:self.open_panel("command"))
            self.button(214,82,148,"My Workspace  ↗",self.return_to_workspace)
        else:
            self.reply = c.create_text(20,24,anchor="w",text="Ask Jarvis" if not self.busy else "Working…",
                                       fill=TEXT,font=("Segoe UI Semibold",-15))
            self.entry.place(x=29,y=55,width=238,height=29)
            self.button(273,53,38,"→",self.submit,True)
            self.button(317,53,37,"•••",lambda: self.open_panel("command" if mode=="settings" else "settings"))
            if mode == "command":
                self.button(289,6,72,"Tasks",self.show_tasks)
            if mode == "settings":
                self.button(18,109,169,"Free",lambda:self.switch("island",False),not self.island)
                self.button(195,109,167,"Island",lambda:self.switch("island",True),self.island)
                c.create_line(20,153,360,153,fill="#303036")
                for i,(key,title) in enumerate([("tasks","Task preview"),("motion","Animations"),
                                                ("cues","Sound cues"),("mic","Microphone")]):
                    on = not self.assistant.paused.is_set() if key=="mic" else self.settings[key]
                    y = 161+i*38
                    c.create_text(21,y+17,anchor="w",text=title,fill=TEXT,font=("Segoe UI",-15))
                    tag = "toggle_"+key
                    fill = TEXT if on else "#404044"
                    for x in (308,334):
                        c.create_oval(x,y+5,x+24,y+29,fill=fill,outline="",tags=tag)
                    c.create_rectangle(320,y+5,346,y+29,fill=fill,outline="",tags=tag)
                    x = 337 if on else 311
                    c.create_oval(x,y+8,x+18,y+26,fill="#17171a" if on else TEXT,outline="",tags=tag)
                    self.bind_item(tag,"<Button-1>",lambda _,k=key,v=on:self.switch(k,not v))
                    self.bind_item(tag,"<Enter>",lambda _: c.configure(cursor="hand2"))
                    self.bind_item(tag,"<Leave>",lambda _: c.configure(cursor=""))
                self.button(18,314,344,"What can I ask?   →",self.examples)
                self.button(18,356,205,"My Workspace  ↗",self.return_to_workspace,True)
                self.button(231,356,131,"Hide icon",lambda:self.assistant.toggle_panel(self.assistant.icon,None))
        self.update_status()
        if opening and self.settings["motion"]:
            self.popup.attributes("-alpha",0.01)
        self.popup.update_idletasks()
        self.popup.geometry(f"+{self.px}+{self.py}")
        self.popup.deiconify()
        if mode != "hover":
            (self.menu if mode=="tasks" else self.entry).focus_force()
        if opening and self.settings["motion"]:
            start = time.monotonic()
            def fade():
                t = min(1,(time.monotonic()-start)/.19)
                offset = (1-t)**3
                self.popup.attributes("-alpha",1-offset)
                self.popup.geometry(f"+{self.px}+{self.py+round(10*offset)}")
                self.animation = self.root.after(15,fade) if t < 1 else None
            fade()
        else:
            self.popup.attributes("-alpha",1)

    def examples(self):
        self.open_panel("settings")
        c = self.menu
        c.create_rectangle(10,96,370,354,fill="#101013",outline="")
        c.create_text(20,125,anchor="w",text="Choose an example, then press Enter",
                      fill=MUTED,font=("Segoe UI",-14))
        def choose(text):
            self.entry.delete(0,"end")
            self.entry.insert(0,text)
            self.open_panel("command")
        for i,text in enumerate(("What should I do next?", "Add a task called review notes",
                                 "Start a focus timer for 25 minutes", "Play rain sounds")):
            self.button(18,148+i*42,344,text,lambda t=text:choose(t))
        self.button(18,316,344,"←   Settings",lambda:self.open_panel("settings"))

    def fit(self, item, text, limit=360):
        text = " ".join(str(text).split())[:300]
        self.menu.itemconfigure(item,text=text)
        while text and self.menu.bbox(item)[2] > limit:
            text = text[:-1]
            self.menu.itemconfigure(item,text=text+"…")

    def check_focus(self, _event):
        def check():
            if self.mode in ("command","settings","tasks") and self.popup.focus_displayof() is None:
                self.hide_menu()
        self.root.after(100,check)

    def submit(self, _event=None):
        text = self.entry.get().strip()
        if not text or self.busy:
            return
        if len(text) > 300:
            self.fit(self.reply, "Use up to 300 characters.")
            return
        self.busy = True
        self.entry.delete(0,"end")
        self.menu.itemconfigure(self.reply,text="Working…")
        def work():
            try:
                result = self.assistant.direct_action(text)
                self.results.put(result or "Try “add a task called review notes”.")
            except Exception:
                self.results.put("Could not run this command.")
        Thread(target=work,daemon=True).start()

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
            self.open_panel("hover")

    def hide_menu(self):
        self.cancel_hide()
        if self.mode == "tasks" and self.shown and self.timer_visible:
            show_floating(self.timer)
        self.menu_visible = False
        self.mode = None
        if self.fading:
            self.root.after_cancel(self.fading)
            self.fading = None
        if self.animation:
            self.root.after_cancel(self.animation)
            self.animation = None
        self.popup.withdraw()

    def schedule_hide(self, _event=None):
        self.cancel_hide()
        if self.mode == "hover":
            self.hide_job = self.root.after(300, self.hide_when_outside)

    def hide_when_outside(self):
        self.hide_job = None
        x, y = self.root.winfo_pointerxy()
        for window in (self.root, self.popup, self.timer):
            if window.winfo_viewable():
                left, top = window.winfo_rootx(), window.winfo_rooty()
                if left <= x < left + window.winfo_width() and top <= y < top + window.winfo_height():
                    return
        if self.settings["motion"]:
            self.mode = None
            self.menu_visible = False
            start = time.monotonic()
            def fade():
                t = min(1,(time.monotonic()-start)/.14)
                self.popup.attributes("-alpha",1-t)
                if t < 1:
                    self.fading = self.root.after(15,fade)
                else:
                    self.fading = None
                    self.popup.withdraw()
            fade()
        else:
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
        if self.island:
            self.settings["island"] = 0
            self.persist(island=0)
            self.draw_icon()
        self.dragging = True
        if self.menu_visible:
            self.hide_menu()
        self.anchor = (self.drag_anchor[0] + dx, self.drag_anchor[1] + dy)
        self.place()

    def drag_end(self, _event):
        moved = self.dragging
        self.dragging = False
        if moved:
            self.free_anchor = self.anchor
            self.persist(x=self.anchor[0],y=self.anchor[1])
        elif self.mode in ("command","settings","tasks"):
            self.hide_menu()
        else:
            self.open_panel("command")

    def place(self):
        w,h = self.size
        if self.anchor is None:
            area = work_area(0,0)
            self.anchor = (area.right-w-20, area.bottom-h-20)
            self.free_anchor = self.anchor
        x,y = self.anchor
        area = work_area(x+w//2,y+h//2)
        if self.island:
            x,y = (area.left+area.right-w)//2, area.top+8
        x = max(area.left+4,min(x,area.right-w-4))
        y = max(area.top+4,min(y,area.bottom-h-4))
        self.anchor = (x,y)
        self.root.update_idletasks()
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        tw,th = self.timer_size
        tx = x-tw-self.gap if x-tw-self.gap >= area.left else x+w+self.gap
        self.timer.geometry(f"{tw}x{th}+{tx}+{y+(h-th)//2}")
        pw,ph = self.popup_size
        px = x+(w-pw)//2
        py = y+h+self.gap if y+h+self.gap+ph <= area.bottom else y-ph-self.gap
        if not self.island and (self.mode == "tasks" or not self.timer_visible or py < area.top):
            px = x-pw-self.gap if x-pw-self.gap >= area.left else x+w+self.gap
            py = y+(h-ph)//2
        self.px = max(area.left+4,min(px,area.right-pw-4))
        self.py = max(area.top+4,min(py,area.bottom-ph-4))
        self.popup.geometry(f"{pw}x{ph}+{self.px}+{self.py}")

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
            if self.mode:
                self.place()
            if running and self.shown and self.mode != "tasks":
                show_floating(self.timer)
            else:
                self.timer.withdraw()

    def update_status(self):
        state = self.assistant.dashboard_status
        labels = {
            "starting": ("idle", "Starting"),
            "activated": ("active", "Listening"),
            "listening for a follow-up": ("active", "Follow-up"),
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
        self.active = color == "active"
        if self.mode == "hover" and int(time.time()) != getattr(self,"summary_time",0):
            self.summary_time = int(time.time())
            self.fit(self.summary,self.refresh_summary())
        if self.mode:
            self.menu.itemconfigure(self.status,text=label if self.mode=="hover" else "")
        if not self.results.empty():
            result = self.results.get()
            self.busy = False
            if self.mode in ("command","settings"):
                self.fit(self.reply,result,282 if self.mode=="command" else 360)
            if self.settings["cues"]:
                winsound.MessageBeep()

    def tick(self):
        if self.assistant.stop.is_set():
            self.root.quit()
            return
        self.update_timer(int(time.time()))
        self.update_alarm()
        if self.mode == "tasks":
            if self.task_clock and self.task_state[1] > time.time():
                self.menu.itemconfigure(self.task_clock,text=countdown(self.task_state[1],time.time()))
            if time.monotonic() >= self.task_poll:
                self.task_poll = time.monotonic()+1.5
                try:
                    if self.load_tasks() != self.task_state:
                        self.show_tasks(self.page)
                except sqlite3.Error:
                    pass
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
        self.update_status()
        self.root.after(400, self.tick)

    def run(self):
        try:
            self.tick()
            self.root.mainloop()
        finally:
            self.root.destroy()
