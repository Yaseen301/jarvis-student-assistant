"""A local, non-activating teaching overlay. Tk owns all Windows UI calls."""
import ctypes
import logging
import math
import re
import threading
import time
import tkinter as tk

import sounddevice as sd
from floating_panel import TRANSPARENT, show_floating, work_area
from study_answers import capture_frame, visible_window_bounds
from tutor_steps import equation_anchor, find_words, generate, linear, locate, spoken

log = logging.getLogger("hey-jarvis")
MINT, WHITE, MUTED, DARK = "#73EBD6", "#F4F7FA", "#AAB5C2", "#11161D"
BLUE = "#86B9FF"
PICK = re.compile(r"\b(?:(?:part|portion|region) of (?:my|the|this) screen|(?:this|the|an?) (?:area|region|selection)|let me (?:select|pick|choose))\b", re.I)
DISMISS = re.compile(r"(?:stop|end|hide|close|dismiss|clear) (?:the |my )?(?:explanation|drawing[s]?|annotations|tutor|lesson|walkthrough|whiteboard|screen tutor|explaining)", re.I)


class Session:
    def __init__(self, handle, bounds, picking):
        self.handle, self.bounds = handle, bounds
        self.picking = picking
        self.crop = None
        self.closed = threading.Event()
        self.hidden = threading.Event()
        self.started = time.monotonic()
        self.steps, self.lines = [], []
        self.problem = self.error = ""
        self.index = 0
        self.revision = 0
        self.paused = self.finished = False
        self.review = 0

    def change(self, delta):
        target = self.index + delta
        if 0 <= target < len(self.steps):
            self.index = target
            self.revision += 1
            if self.review:
                self.review = time.monotonic()

    def toggle(self):
        if self.review:
            self.change(0)
        else:
            self.paused = not self.paused
            self.revision += 1


def narrate(app, text, interrupted):
    # Skip the assistant's persistent phrase cache for screen contents.
    with app.speech_lock:
        import numpy as np
        parts = list(app.voice.synthesize(spoken(text)))
        if not parts:
            return
        samples = np.concatenate([chunk.audio_int16_array for chunk in parts])
    with app.playback_lock:
        if interrupted():
            return
        sd.play(samples, parts[0].sample_rate)
        stream = sd.get_stream()
        try:
            while stream.active and not interrupted():
                time.sleep(.035)
        finally:
            if stream.active:
                stream.abort()
            stream.close()
            app.clear()


class ScreenTutor:
    width, height = 446, 354

    def __init__(self, app, root):
        self.app, self.root = app, root
        self.current = self.shown = None
        self.windows = []
        self.user = ctypes.windll.user32
        self.user.GetForegroundWindow.restype = ctypes.c_void_p
        self.tick()

    def dismiss(self):
        s = self.current
        if s and not s.closed.is_set():
            s.closed.set()
            return True
        return False

    def teach(self, text):
        app = self.app
        if self.dismiss():
            self.current.hidden.wait(.5)
        app.status("reading screen")
        handle, bounds, frame = capture_frame()
        s = Session(handle, bounds, bool(PICK.search(text)))
        self.current = s

        def cancelled():
            return s.closed.is_set() or app.stop.is_set() or app.paused.is_set() or bool(app.voice_alert())

        try:
            while s.picking and not cancelled():
                s.closed.wait(.05)
            if cancelled():
                return
            if s.crop:
                l, t, r, b = bounds
                x1, y1, x2, y2 = s.crop
                frame = frame.crop((round(x1*frame.width/(r-l)), round(y1*frame.height/(b-t)),
                                    round(x2*frame.width/(r-l)), round(y2*frame.height/(b-t))))
            for target, args in ((find_words, (s, frame)), (generate, (app, s, frame, text))):
                threading.Thread(target=target, args=args, daemon=True, name="tutor-" + target.__name__).start()
            del frame
            while not cancelled():
                if s.paused or s.index >= len(s.steps):
                    if s.finished and not s.steps:
                        break
                    if not s.steps and time.monotonic() - s.started > 100:
                        s.error = "Reading this is taking too long. Select a smaller area."
                        break
                    s.closed.wait(.05)
                    continue
                app.status("speaking")
                rev = s.revision
                interrupted = lambda: cancelled() or s.revision != rev
                narrate(app, s.steps[s.index].say, interrupted)
                wait_until = time.monotonic() + .75
                while not interrupted() and (time.monotonic() < wait_until or
                                            (s.index+1 >= len(s.steps) and not s.finished)):
                    s.closed.wait(.045)
                if interrupted():
                    continue
                if s.index+1 >= len(s.steps):
                    break
                s.change(1)
            if not cancelled():
                if s.error:
                    narrate(app, s.error, cancelled)
                s.review = time.monotonic()
        finally:
            if not s.review or cancelled():
                s.closed.set()

    def window(self, width, height, x, y, bg):
        win = tk.Toplevel(self.root)
        self.windows.append(win)
        win.withdraw()
        win.title("Jarvis · Screen tutor")
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.geometry(f"{width}x{height}+{x}+{y}")
        canvas = tk.Canvas(win, bg=bg, highlightthickness=0, width=width, height=height)
        canvas.pack()
        return win, canvas

    def select(self, s):
        l, t, r, b = s.bounds
        w, h = r-l, b-t
        win, c = self.window(w, h, l, t, "#071222")
        win.attributes("-alpha", .48)
        c.configure(cursor="crosshair")
        c.create_text(w/2, 40, fill=WHITE, font=("Segoe UI Semibold", -21),
                      text="Drag around one question     ·     Esc to cancel")
        def begin(e):
            self.origin = e.x, e.y
        def move(e):
            c.delete("box")
            c.create_rectangle(*self.origin, e.x, e.y, outline=MINT, width=5, tags="box")
        def done(e):
            x1, x2 = sorted((self.origin[0], max(0, min(w, e.x))))
            y1, y2 = sorted((self.origin[1], max(0, min(h, e.y))))
            if x2-x1 >= 35 and y2-y1 >= 18:
                s.crop = (x1, y1, x2, y2)
                s.started = time.monotonic()
                s.picking = False
            else:
                c.delete("box")
        c.bind("<ButtonPress-1>", begin)
        c.bind("<B1-Motion>", move)
        c.bind("<ButtonRelease-1>", done)
        c.bind("<Button-3>", lambda _: s.closed.set())
        show_floating(win)

    def build(self, s):
        l, t, r, b = s.bounds
        self.area = work_area((l+r)//2, (t+b)//2)
        self.left = self.area.right - self.width - 30
        self.top = self.area.bottom - self.height - 34
        self.dragged = False
        win, self.ink = self.window(r-l, b-t, l, t, TRANSPARENT)
        win.attributes("-transparentcolor", TRANSPARENT)
        show_floating(win)
        handle = self.user.GetAncestor(win.winfo_id(), 2)
        style = self.user.GetWindowLongW(handle, -20)
        self.user.SetWindowLongW(handle, -20, style | 0x20 | 0x80000)  # click-through
        self.board, c = self.window(self.width, self.height, self.left, self.top, DARK)
        self.c = c
        c.create_rectangle(1, 1, self.width-1, self.height-1, outline="#425364")
        c.create_oval(19, 18, 27, 26, fill=MINT, outline="")
        self.label(38, 22, "J A R V I S    /    S C R E E N   T U T O R", 12, WHITE)
        def grab(e):
            self.origin = (e.x, e.y) if e.y < 47 else None
        def drag(e):
            if self.origin:
                self.dragged = True
                self.place(e.x_root-self.origin[0], e.y_root-self.origin[1])
        c.bind("<ButtonPress-1>", grab)
        c.bind("<B1-Motion>", drag)
        c.bind("<Motion>", lambda e: c.configure(cursor="fleur" if e.y < 47 else ""))
        self.button(409, 7, 30, "×", s.closed.set, 21)
        self.prev = self.button(19, 304, 86, "‹  Back", lambda: s.change(-1))
        self.pause = self.button(113, 304, 100, "Pause", s.toggle)
        self.next = self.button(221, 304, 86, "Next  ›", lambda: s.change(1))
        self.button(341, 304, 84, "Close", s.closed.set)
        self.key = self.controls = None
        self.step_label = self.label(318, 22, "", 12, MINT)
        self.last_draw = 0
        self.anchor = None
        show_floating(self.board)

    def place(self, x, y):
        a = self.area
        self.left = max(a.left, min(a.right-self.width, x))
        self.top = max(a.top, min(a.bottom-self.height, y))
        self.board.geometry(f"+{self.left}+{self.top}")
        self.last_draw = 0

    def label(self, x, y, text, size, color, font="Segoe UI Semibold", **kw):
        return self.c.create_text(x, y, anchor="w", fill=color, font=(font, -size),
                                  text=text, **kw)

    def button(self, x, y, w, text, action, size=14):
        btn = tk.Button(self.c, text=text, command=action, bd=0, relief="flat", takefocus=False,
                        cursor="hand2", fg=WHITE, bg="#222D39", disabledforeground="#68798A",
                        font=("Segoe UI Semibold", -size), activeforeground=DARK, activebackground=MINT)
        self.c.create_window(x, y, window=btn, width=w, height=32, anchor="nw")
        return btn

    def target(self, s, step):
        l, t, r, b = s.bounds
        x, y, x2, y2 = s.crop or (0, 0, r-l, b-t)
        # A worksheet may have a separate "Solve for x" heading. Target the
        # equation itself and skip the marker if OCR found only the heading.
        if linear(s.problem):
            rect = equation_anchor(s.lines, s.problem, step.highlight)
        else:
            # Avoid pointing at an unrelated word in a toolbar.
            source = locate(s.lines, s.problem)
            lines = s.lines
            if source:
                lines = [row for row in lines if row[0][1][1] <= source[3] and row[0][1][3] >= source[1]]
            rect = locate(lines, step.highlight) or source
        if rect:
            a, u, d, v = rect
            return (x+a*(x2-x), y+u*(y2-y), x+d*(x2-x), y+v*(y2-y))
        return s.crop

    def mark(self, s, progress):
        c = self.ink
        c.delete("all")
        if not self.anchor:
            return
        x, y, r, b = self.anchor
        x, y, r, b = x-5, y-5, r+5, b+5
        # Draw a contrasting stroke beneath the phrase and curl an arrow towards it.
        length = min(1, progress*2.5)
        def stroke(coords, arrow="none"):
            for color, width in (("#102132", 6), (MINT, 3)):
                c.create_line(*coords, smooth=True, width=width, fill=color, capstyle="round",
                              arrow=arrow, arrowshape=(11, 14, 6))
        stroke((x, b, x+(r-x)*length*.52, b+3, x+(r-x)*length, b))
        if progress < .4:
            return
        for edge, direction in ((x, 1), (r, -1)):
            stroke((edge+direction*6, y, edge, y, edge, b, edge+direction*6, b))
        # A short pointer stays within the source, leaving surrounding text usable.
        below = b+80 < s.bounds[3]-s.bounds[1]
        sign = 1 if below else -1
        tx, ty = (x+r)/2, b+10 if below else y-9
        side = 1 if tx > 115 else -1
        pts = []
        for i in range(1+max(1, int(20*(progress-.4)/.6))):
            k = 1-i/20
            pts.extend((tx-side*76*k*k, ty+sign*(85*k-33*k*k)))
        stroke(pts, "last")

    def diagram(self, s, step, p):
        c = self.c
        c.delete("motion")
        p = 1-(1-p)**2
        def line(*pts, color=MINT, width=2, **kw):
            c.create_line(*pts, fill=color, width=width, tags="motion", **kw)
        def note(x, y, text, color=MUTED):
            c.create_text(x, y, text=text, fill=color, font=("Segoe UI", -13), tags="motion")
        def dot(x, y):
            c.create_oval(x-5, y-5, x+5, y+5, fill=MINT, outline="", tags="motion")

        value = re.fullmatch(r"x\s*=\s*(-?\d+(?:/\d+|\.\d+)?)", step.write)
        if value and len(value[1]) <= 14:
            from fractions import Fraction
            try:
                n = float(Fraction(value[1]))
            except (ValueError, ZeroDivisionError):
                return
            line(48, 180, 398, 180, color="#556475", arrow="both")
            for i in range(11):
                x = 73+30*i
                line(x, 175, x, 185, color="#728499")
            if n:
                note(223, 197, "0")
            x = 223 + (120 if n > 0 else -120 if n < 0 else 0)
            line(223, 180, 223+(x-223)*p, 180)
            dot(223+(x-223)*p, 180)
            note(x, 163, value[1], MINT)
        elif linear(s.problem) and s.index in (0, 1):
            # Show the same inverse operation being applied to both sides.
            if s.index == 0:
                symbol, term = step.highlight.split()
                operation = ("− " if symbol == "+" else "+ ") + term
            else:
                operation = "÷ " + step.write.split("x")[0]
            line(223, 181, 208, 205, 238, 205, 223, 181, color=MUTED)
            line(89, 181, 357, 181, color=BLUE, width=3)
            for x in (118, 328):
                line(x-43, 184, x-35, 193, x+35, 193, x+43, 184, color=BLUE)
                note(x, 151+17*p, operation, MINT)
            note(223, 165, "=", WHITE)
        elif re.search(r"\b(?:speed|travel[s]?|moves|distance|velocity)\b", s.problem, re.I) and re.search(
                r"\b(?:m/s|km/h|mph|speed)\b", s.problem, re.I):
            line(46, 180, 398, 180, color="#556475", arrow="last")
            note(53, 198, "Start")
            note(381, 198, "Finish")
            line(50, 180, 50+329*p, 180)
            dot(50+329*p, 180)
        elif re.search(r"right[- ](?:angled )?triangle|pythagor|hypotenuse", s.problem, re.I):
            line(156, 151, 156, 203, 286, 203, color=BLUE)
            line(156, 192, 167, 192, 167, 203, width=1)
            line(156, 151, 156+130*p, 151+52*p)
            note(235, 161, "c", MINT)
            note(144, 176, "a")
            note(221, 213, "b")
        else:
            # Connect a source phrase to the reasoning and highlight it in the question.
            phrase = step.highlight.strip()
            if len(phrase) > 47:
                phrase = phrase[:44].rstrip() + "…"
            note(223, 166, phrase, BLUE)
            line(52, 186, 394, 186, color="#30404F", width=1)
            line(52, 186, 52+342*p, 186, arrow="last")
            line(223, 187, 223, 187+23*p, arrow="last", color=BLUE)

    def fit(self, y, text, maxsize, height, color, font):
        for size in range(maxsize, 12, -1):
            item = self.label(22, y, text, size, color, font, width=401, tags="work")
            a, b, r, d = self.c.bbox(item)
            if d-b <= height:
                return item
            self.c.delete(item)
        while len(text) > 5:
            text = text[:-6]
            item = self.label(22, y, text+"…", 14, color, font, width=401, tags="work")
            a, b, r, d = self.c.bbox(item)
            if d-b <= height:
                return item
            self.c.delete(item)

    def draw(self, s):
        now = time.monotonic()
        c = self.c
        i = s.index
        step = s.steps[i] if i < len(s.steps) else None
        controls = (i, len(s.steps), s.paused, bool(s.review), s.finished)
        if controls != self.controls:
            c.itemconfigure(self.step_label, text=(f"STEP {i+1}" + (f" / {len(s.steps)}" if s.finished else ""))
                            if step else "")
            self.prev.configure(state="normal" if i else "disabled")
            self.next.configure(state="normal" if i+1 < len(s.steps) else "disabled")
            self.pause.configure(text="Redraw" if s.review else "Resume" if s.paused else "Pause",
                                 state="normal" if step else "disabled")
            self.controls = controls
        key = (step, i, s.revision if not s.paused else None, bool(s.lines), s.error, s.problem)
        if key != self.key:
            self.key = key
            self.animation = now - (2 if s.paused else 0)
            self.last_draw = 0
            c.delete("work")
            c.delete("wipe")
            c.delete("motion")
            self.ink.delete("all")
            if not step:
                self.label(22, 98, "Looking at your question…" if not s.error else "Try a closer look", 24, WHITE, tags="work")
                self.fit(163, s.error or s.problem or "Keep the question in view while I read it.", 17, 98, MUTED, "Segoe UI")
                self.label(22, 260, "Esc to close   ·   Drag the header to move", 14, MUTED, tags="work")
            else:
                self.anchor = self.target(s, step)
                if self.anchor and not self.dragged:
                    a, u, d, v = self.anchor
                    l, t = s.bounds[:2]
                    if (l+d > self.left-20 and t+v > self.top-20 and
                            l+a < self.left+self.width+20 and t+u < self.top+self.height+20):
                        self.place(self.left, self.area.top+28 if t+u > self.area.top+self.height+60
                                   else self.area.bottom-self.height-28)
                self.fit(62, s.steps[i-1].write if i else s.problem, 16, 40, MUTED, "Segoe UI")
                self.equation = self.fit(115, step.write, 30, 66, WHITE, "Segoe UI Semibold")
                self.fit(257, step.say, 17, 76, "#CAD5E1", "Segoe UI")
        if not step:
            if not s.error:
                c.delete("motion")
                x = 22 + 157*(1-math.cos((now-s.started)*3))
                c.create_line(x, 224, x+82, 224, width=3, fill=MINT, tags="motion")
            return
        p = min(1, max(0, (now-self.animation)/1.8))
        if self.last_draw == 1 or (self.last_draw == p and p > 0):
            return
        self.last_draw = p
        self.mark(s, min(1, p*2))
        self.diagram(s, step, p)
        # Reveal the finished, wrapped equation from left to right like a pen stroke.
        c.delete("wipe")
        if p < .83:
            x = 22 + 402*min(1, max(0, (p-.12)/.71))
            c.create_rectangle(x, 82, 432, 149, fill=DARK, outline="", tags="wipe")
            c.create_line(x, 100, x, 129, width=2, fill=MINT, tags="wipe")

    def clear(self):
        for win in self.windows:
            win.destroy()
        self.windows.clear()
        if self.shown and self.shown.closed.is_set():
            self.shown.hidden.set()
        self.shown = None
        self.key = self.anchor = None

    def tick(self):
        s = self.current
        try:
            if self.shown and self.shown != s:
                self.clear()
            if s:
                now = time.monotonic()
                if (self.user.GetForegroundWindow() != s.handle or self.user.GetAsyncKeyState(27) & 0x8000
                        or (s.review and now-s.review > 180) or (s.picking and now-s.started > 45)
                        or visible_window_bounds(self.user, s.handle) != s.bounds):
                    s.closed.set()
                if s.closed.is_set():
                    self.clear()
                    s.hidden.set()
                    if self.current is s:
                        self.current = None
                    return
                if self.shown != s or self.picking != s.picking:
                    self.clear()
                    self.shown = s
                    self.picking = s.picking
                    if self.picking:
                        self.select(s)
                    else:
                        self.build(s)
                if not self.picking:
                    self.draw(s)
        except Exception:
            log.exception("Could not display the teaching overlay")
            if s:
                s.closed.set()
            self.clear()
        finally:
            self.root.after(30 if s else 95, self.tick)
