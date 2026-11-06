# ui.py
# Purpose: The STAGESYNQ desktop interface (Nothing / CMF inspired):
# black canvas, dot-matrix lettering, one red accent, rounded pill controls.
#
#   top      status pills (mic / engine / script) + dot-matrix title
#   controls START LISTENING  STOP LISTENING  STOP ALL SOUNDS   LOAD SCRIPT
#   centre   live script (faded until heard)  |  up-next cues, legend, transcript
#   bottom   manual soundboard (works any time, independent of listening)

import glob
import json
import math
import os
import queue
import time
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk

from audio_engine import AudioEngine
import cues as library
from cues import cues
from setup_dialog import SetupDialog
from script_engine import ScriptTracker, scan_colors
from speech_engine import SpeechEngine

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_PATH = os.path.join(BASE_DIR, "settings.json")

# ------------------------------------------------------------------ theme ---
BG = "#050505"
SURF = "#0A0A0A"
SURF2 = "#121212"
LINE = "#232323"
TXT = "#F2F2F2"
DIM = "#8C8C8C"
FAINT = "#4A4A4A"
RED = "#D71921"           # Nothing red
RED_HI = "#FF2D37"
OK = "#3DDC84"
WARN = "#E8D44D"
CMF = "#FF6B1A"           # CMF orange: reserved for the credit line and the background particles
MONO = "Consolas"
SANS = "Segoe UI"
SCRIPT_SIZE = 15
NDOT = None               # set at start-up if an Ndot font file is found in the fonts/ folder

# 5x7 dot-matrix glyphs for the title and the countdown.
GLYPHS = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "C": [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "G": [".####", "#....", "#....", "#.###", "#...#", "#...#", ".###."],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"],
    "J": ["..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "N": ["#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "Q": [".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "V": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"],
    "X": ["#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"],
    "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
    "Z": ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"],
    "0": [".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."],
    "1": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "2": [".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"],
    "3": ["####.", "....#", "....#", ".###.", "....#", "....#", "####."],
    "4": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."],
    "5": ["#####", "#....", "####.", "....#", "....#", "#...#", ".###."],
    "6": [".###.", "#....", "#....", "####.", "#...#", "#...#", ".###."],
    "7": ["#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."],
    "8": [".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."],
    "9": [".###.", "#...#", "#...#", ".####", "....#", "....#", ".###."],
    "-": [".....", ".....", ".....", "#####", ".....", ".....", "....."],
    " ": ["....."] * 7,
}


def mix(a, b, t):
    """Blend colour a toward colour b by t (0..1); both '#RRGGBB'."""
    a, b = a.lstrip("#"), b.lstrip("#")
    out = []
    for i in (0, 2, 4):
        x, y = int(a[i:i + 2], 16), int(b[i:i + 2], 16)
        out.append(round(x + (y - x) * t))
    return "#%02X%02X%02X" % tuple(out)


def contrast(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#000000" if (0.299 * r + 0.587 * g + 0.114 * b) > 140 else "#FFFFFF"


def font(size, weight="normal", family=MONO, slant="roman"):
    return ctk.CTkFont(family=family, size=size, weight=weight, slant=slant)


class DotText(tk.Canvas):
    """Text drawn as a dot matrix (Nothing-style). Unlit dots stay faintly visible."""

    def __init__(self, master, text="", dot=4, gap=2, on=TXT, off="#1B1B1B", bg=BG, show_off=True):
        self.dot, self.gap, self.on, self.off, self.show_off = dot, gap, on, off, show_off
        self.pitch = dot + gap
        super().__init__(master, highlightthickness=0, bd=0, bg=bg, height=7 * self.pitch - gap)
        self.set(text)

    def set(self, text, on=None):
        """`text` is a string, or a list of (string, colour) pieces to colour parts of the line."""
        on = on or self.on
        self.delete("all")
        x = 0
        pieces = text if isinstance(text, list) else [(text, on)]
        chars = [(ch, colour) for piece, colour in pieces for ch in str(piece).upper()]
        for ch, on in chars:
            glyph = GLYPHS.get(ch, GLYPHS[" "])
            for r, row in enumerate(glyph):
                for c, cell in enumerate(row):
                    if cell != "#" and not self.show_off:
                        continue
                    x0, y0 = x + c * self.pitch, r * self.pitch
                    self.create_oval(x0, y0, x0 + self.dot, y0 + self.dot, outline="",
                                     fill=on if cell == "#" else self.off)
            x += 6 * self.pitch
        self.configure(width=max(1, x - self.gap * 4))


def _ttf_family(path):
    """Read the family name from a .ttf/.otf file (so the user does not have to know it)."""
    import struct
    with open(path, "rb") as f:
        data = f.read()
    count = struct.unpack(">H", data[4:6])[0]
    for i in range(count):
        tag, _chk, offset, _length = struct.unpack(">4sIII", data[12 + 16 * i:28 + 16 * i])
        if tag == b"name":
            _fmt, n, string_offset = struct.unpack(">HHH", data[offset:offset + 6])
            best = None
            for j in range(n):
                plat, enc, _lang, name_id, length, off = struct.unpack(">HHHHHH", data[offset + 6 + 12 * j:offset + 18 + 12 * j])
                if name_id in (1, 16):
                    raw = data[offset + string_offset + off: offset + string_offset + off + length]
                    text = raw.decode("utf-16-be" if plat in (0, 3) else "latin-1", "ignore")
                    if text and (best is None or name_id == 16):
                        best = text
            return best
    return None


def load_ndot():
    """Use the Ndot font if the user has put its .ttf/.otf in the fonts/ folder."""
    global NDOT
    for path in glob.glob(os.path.join(BASE_DIR, "fonts", "*")):
        if path.lower().endswith((".ttf", ".otf")) and "ndot" in os.path.basename(path).lower():
            try:
                if ctk.FontManager.load_font(path):
                    NDOT = _ttf_family(path)
                    return
            except Exception:
                pass


def disp(size, weight="bold"):
    """Display font: Ndot when installed in fonts/, otherwise the monospace label font."""
    if NDOT:
        return ctk.CTkFont(family=NDOT, size=size + 2, weight="normal")
    return font(size, weight)


class DotWave(tk.Canvas):
    """Live microphone waveform drawn as a dot matrix (newest sample on the right)."""

    def __init__(self, master, cols=68, rows=13, dot=3, gap=2, bg=BG):
        self.cols, self.rows, self.pitch, self.dot = cols, rows, dot + gap, dot
        super().__init__(master, highlightthickness=0, bd=0, bg=bg, width=cols * (dot + gap) - gap,
                         height=rows * (dot + gap) - gap)
        self.off = "#141414"
        self.cells = [[self.create_oval(c * self.pitch, r * self.pitch, c * self.pitch + dot, r * self.pitch + dot,
                                        outline="", fill=self.off) for r in range(rows)] for c in range(cols)]
        self.fills = [[self.off] * rows for _ in range(cols)]
        self.history = [0.0] * cols
        self.shown = [None] * cols

    def push(self, level):
        self.history = self.history[1:] + [max(0.0, min(1.0, level))]
        mid, half = self.rows // 2, self.rows // 2 + 1
        for c, value in enumerate(self.history):
            n = int(round(value ** 0.6 * half))          # rows lit on each side of the centre line
            if n == self.shown[c]:
                continue
            self.shown[c] = n
            colour_on = RED_HI if n >= half else TXT
            for r in range(self.rows):
                if n == 0:
                    fill = "#3A3A3A" if r == mid else self.off        # idle: a faint centre line
                else:
                    fill = colour_on if abs(r - mid) < n else self.off
                if fill != self.fills[c][r]:
                    self.fills[c][r] = fill
                    self.itemconfigure(self.cells[c][r], fill=fill)


class WaveBackdrop(tk.Canvas):
    """Window background: a sparse dotted wave surface fading into black (after the reference image).
    Drawn once per window size (debounced); it never animates, so it costs nothing while listening."""

    def __init__(self, master):
        super().__init__(master, bg=BG, highlightthickness=0, bd=0)
        self._pending, self._size = None, (0, 0)
        self.bind("<Configure>", self._on_resize)

    def _on_resize(self, event):
        if self._pending:
            self.after_cancel(self._pending)
        self._pending = self.after(250, self._draw)

    def _draw(self):
        self._pending = None
        w, h = self.winfo_width(), self.winfo_height()
        if w < 200 or h < 200 or (w, h) == self._size:
            return
        self._size = (w, h)
        self.delete("wave")
        lines, points = 36, 120                                  # dotted lines (front to back) x dots per line
        sin, cos = math.sin, math.cos

        def height(a, b):                                          # rolling surface, 0..1 coordinates
            return 0.80 * sin(3.0 * a + 2.4 * b) + 0.45 * sin(5.6 * a - 1.8 * b + 1.2) + 0.25 * cos(8.0 * a + 3.1 * b)

        for i in range(lines):
            b = i / (lines - 1)
            for j in range(points):
                a = j / (points - 1)
                z = height(a, b)
                x = w * (a * 1.06 - 0.03) + b * w * 0.05
                y = h * (0.03 + 0.80 * b ** 0.85) - z * h * 0.19 * (1.0 - 0.25 * b)
                da = (height(a + 0.01, b) - z) / 0.01
                db = (height(a, b + 0.01) - z) / 0.01
                light = 0.42 + 0.30 * da - 0.55 * db
                fade = ((1.0 - 0.72 * a) ** 1.1) * (1.0 - 0.30 * b)
                level = min(255, int(255 * (max(0.0, min(1.0, light)) ** 1.4) * fade * 1.15))
                if level < 38 or not (0 <= x < w and 0 <= y < h * 0.98):
                    continue
                size = 2 if level > 105 else 1
                shade = "#%02X%02X%02X" % (level, level, level)
                if level >= 70 and (i * 7 + j * 3) % 17 == 0:            # sparse CMF-orange particles
                    k = min(1.0, level / 190)
                    shade = "#%02X%02X%02X" % (int(255 * k), int(107 * k), int(26 * k))
                    size = 2
                self.create_rectangle(x, y, x + size, y + size, outline="", fill=shade, tags="wave")
        self.tag_lower("wave")


class StatusDots(tk.Canvas):
    """Three small circles (reference style): listening / script loaded / mic signal."""

    def __init__(self, master, bg=BG):
        super().__init__(master, width=64, height=16, bg=bg, highlightthickness=0, bd=0)
        self.items = [self.create_oval(2 + i * 20, 2, 14 + i * 20, 14, width=1.5) for i in range(3)]
        self.set(False, False, False)

    def set(self, listening, script, signal):
        for item, on, colour in zip(self.items, (listening, script, signal), (RED, TXT, TXT)):
            self.itemconfigure(item, fill=colour if on else "", outline=colour if on else "#6A6A6A")


def tail(text, limit):
    """Last `limit` characters of a passage (the end is what triggers the cue), cut at a word."""
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[-limit:]
    return "\u2026" + cut[cut.find(" ") + 1:] if " " in cut else "\u2026" + cut


class Chip(ctk.CTkFrame):
    """A small rounded colour label."""

    def __init__(self, master, size=11, bold=False, wrap=0, radius=10):
        super().__init__(master, corner_radius=radius, fg_color=FAINT)
        self.label = tk.Label(self, text="", bg=FAINT, fg="#000000", font=(SANS, size, "bold" if bold else "normal"),
                              wraplength=wrap, justify="left", anchor="w", padx=0, pady=0)
        self.label.pack(padx=radius - 1, pady=max(3, radius // 2), anchor="w")

    def set(self, text, bg, fg):
        self.configure(fg_color=bg)
        self.label.configure(text=text, bg=bg, fg=fg)


class NextCue(ctk.CTkFrame):
    """The next cue in full: which sound it plays, its colour, and the line that triggers it."""

    def __init__(self, master, on_play):
        super().__init__(master, fg_color=SURF2, corner_radius=22, border_width=2, border_color=LINE)
        self.on_play, self.cue_key, self.compact = on_play, None, False
        self.grid_columnconfigure(1, weight=1)
        self.bar = ctk.CTkFrame(self, width=6, corner_radius=3, fg_color=FAINT)
        self.bar.grid(row=0, column=0, rowspan=4, sticky="ns", padx=(18, 10), pady=16)
        self.name = ctk.CTkLabel(self, text="", font=disp(16), text_color=TXT, anchor="w", height=22)
        self.name.grid(row=0, column=1, sticky="w", pady=(12, 0))
        self.eta = ctk.CTkLabel(self, text="", font=font(11), text_color=DIM, anchor="e", height=22)
        self.eta.grid(row=0, column=2, sticky="e", padx=(0, 18), pady=(12, 0))
        meta = ctk.CTkFrame(self, fg_color="transparent")
        meta.grid(row=1, column=1, columnspan=2, sticky="w", pady=(2, 0))
        self.chip = Chip(meta, size=9, bold=True, radius=9)
        self.chip.pack(side="left")
        self.plays = ctk.CTkLabel(meta, text="", font=font(10), text_color=DIM, anchor="w", height=20)
        self.plays.pack(side="left", padx=(8, 0))
        self.passage = Chip(self, size=11, wrap=248, radius=10)
        self.passage.grid(row=2, column=1, columnspan=2, sticky="w", padx=(0, 18), pady=(6, 0))
        self.who = ctk.CTkLabel(self, text="", font=font(9), text_color=DIM, anchor="w", height=18)
        self.who.grid(row=3, column=1, sticky="w", pady=(2, 12))

    def show(self, row, color, data):
        event = row["event"]
        self.cue_key = event.cue
        self.bar.configure(fg_color=color)
        self.name.configure(text=data["label"].upper())
        self.eta.configure(text="NOW" if row["state"] == "now" else f"~{row['seconds']:.0f}S",
                           text_color=TXT if row["state"] == "now" else DIM)
        self.chip.set(data.get("name", "").upper(), color, contrast(color))
        self.plays.configure(text="PLAYS  " + os.path.basename(data["sound"]).upper())
        self.passage.set(tail(event.text, 40 if self.compact else 66), color, contrast(color))
        self.who.configure(text=f"{event.speaker}  /  {event.scene}".upper())
        self.who.grid_remove() if self.compact else self.who.grid()
        self.configure(border_color=color)


class UpMini(ctk.CTkFrame):
    """A compact later-cue row: colour dot, sound, line excerpt, time (or MISSED + PLAY)."""

    def __init__(self, master, on_play):
        super().__init__(master, fg_color=SURF2, corner_radius=14, border_width=1, border_color=LINE, height=44)
        self.on_play, self.cue_key = on_play, None
        self.grid_columnconfigure(2, weight=1)
        self.dot = ctk.CTkFrame(self, width=12, height=12, corner_radius=6, fg_color=FAINT)
        self.dot.grid(row=0, column=0, padx=(14, 8), pady=14)
        self.name = ctk.CTkLabel(self, text="", font=disp(12), text_color=TXT, anchor="w", width=84)
        self.name.grid(row=0, column=1, sticky="w")
        self.excerpt = ctk.CTkLabel(self, text="", font=font(10, family=SANS), text_color=DIM, anchor="w")
        self.excerpt.grid(row=0, column=2, sticky="ew", padx=(0, 6))
        self.eta = ctk.CTkLabel(self, text="", font=font(10), text_color=DIM, anchor="e")
        self.eta.grid(row=0, column=3, sticky="e", padx=(0, 12))
        self.play = ctk.CTkButton(self, text="PLAY", width=48, height=22, corner_radius=11, fg_color=RED,
                                  hover_color=RED_HI, text_color="#FFFFFF", font=font(9, "bold"),
                                  command=lambda: self.cue_key and self.on_play(self.cue_key))
        self.play.grid(row=0, column=4, padx=(0, 10))

    def show(self, row, color, data):
        event, state = row["event"], row["state"]
        self.cue_key = event.cue
        self.dot.configure(fg_color=color)
        self.name.configure(text=data["label"].upper())
        self.excerpt.configure(text=tail(event.text, 26))
        if state == "missed":
            self.eta.configure(text="MISSED", text_color=RED_HI)
            self.play.grid()
        else:
            self.play.grid_remove()
            self.eta.configure(text="NOW" if state == "now" else f"~{row['seconds']:.0f}S",
                               text_color=TXT if state == "now" else DIM)


class StageSynqApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        load_ndot()
        self.title("STAGESYNQ")
        width = min(1400, self.winfo_screenwidth() - 40)
        height = min(940, self.winfo_screenheight() - 80)
        self.geometry(f"{width}x{height}+10+10")
        self.minsize(1300, 700)
        ctk.set_appearance_mode("dark")
        self.configure(fg_color=BG)

        self.events = queue.Queue()
        self.closing = False
        self.tracker = None
        self.script_path = None
        self.listening = False
        self.mic_state = "idle"
        self.audio = AudioEngine()
        self.speech = SpeechEngine(
            on_status=lambda m: self.events.put(("status", m)),
            on_transcript=lambda m: self.events.put(("transcript", m)),
            on_cue=lambda name, info: self.events.put(("cue", (name, info))),
            on_position=lambda snap: self.events.put(("pos", snap)),
            on_state=lambda running: self.events.put(("state", running)),
            on_mic=lambda state: self.events.put(("mic", state)),
            on_near=lambda info: self.events.put(("near", info)),
        )

        self.cue_colors = {k: self._default_color(k) for k in cues}
        self.item_to_line, self.line_to_item = {}, {}
        self.item_state, self.event_state_cache = [], {}
        self.progress, self.current = -1, None
        self.pads, self.pad_after, self.playing_token = {}, {}, 0
        self.sound_ok = {}
        self.scene_map = {}

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.stage = WaveBackdrop(self)
        self.stage.grid(row=0, column=0, sticky="nsew")
        st = self.stage
        st.grid_columnconfigure(0, weight=0)
        st.grid_columnconfigure(1, weight=1)
        st.grid_columnconfigure(2, weight=0, minsize=350)
        st.grid_columnconfigure(3, weight=0, minsize=124)
        st.grid_rowconfigure(3, weight=1)
        self._build_header()
        self._build_controls()
        self._build_status_strip()
        self._build_main()
        self._build_soundboard()
        self._build_footer()
        self._preload_sounds()

        self.bind("<Escape>", lambda e: self.stop_all())
        self.protocol("WM_DELETE_WINDOW", self.close_app)
        self.after(80, self._pump)
        self.after(200, self._autoload_script)

    # ---------------------------------------------------------------- build ---

    def _default_color(self, key):
        from script_engine import color_hex
        return color_hex(cues[key].get("color")) or "#888888"

    def _pill(self, parent, title):
        frame = ctk.CTkFrame(parent, fg_color=SURF, corner_radius=16, border_width=1, border_color=LINE)
        dot = ctk.CTkLabel(frame, text="●", font=font(14), text_color=FAINT, width=22)
        dot.grid(row=0, column=0, rowspan=2, padx=(12, 2), pady=8)
        ctk.CTkLabel(frame, text=title, font=font(10), text_color=DIM, anchor="w").grid(
            row=0, column=1, sticky="w", padx=(0, 14), pady=(8, 0))
        value = ctk.CTkLabel(frame, text="-", font=disp(13), text_color=TXT, anchor="w")
        value.grid(row=1, column=1, sticky="w", padx=(0, 14), pady=(0, 8))
        return frame, dot, value, None

    def _build_header(self):
        st = self.stage
        left = ctk.CTkFrame(st, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w", padx=(30, 10), pady=(30, 16))
        DotText(left, "STAGESYNQ", dot=4, gap=2, on=TXT).pack(anchor="w")
        ctk.CTkLabel(left, text="SPEECH-TRIGGERED SOUND CUES FOR THE STAGE", font=font(10),
                     text_color=DIM).pack(anchor="w", pady=(8, 0))
        self.wave_card = ctk.CTkFrame(st, fg_color=SURF, corner_radius=22, border_width=1, border_color=LINE)
        self.wave_card.grid(row=0, column=0, columnspan=4, pady=(24, 10))       # no sticky: centred on the window
        self.wave = DotWave(self.wave_card, cols=64, rows=13, dot=3, gap=2, bg=SURF)
        self.wave.pack(padx=20, pady=15)
        pills = ctk.CTkFrame(st, fg_color="transparent")
        pills.grid(row=0, column=1, columnspan=3, sticky="e", padx=(0, 30), pady=(30, 16))
        f, self.mic_dot, self.mic_val, _ = self._pill(pills, "MICROPHONE")
        f.pack(side="left", padx=(0, 8))
        f, self.eng_dot, self.eng_val, _ = self._pill(pills, "LISTENER")
        f.pack(side="left", padx=(0, 8))
        f, self.scr_dot, self.scr_val, _ = self._pill(pills, "SCRIPT")
        f.pack(side="left")
        self.mic_val.configure(text="IDLE")
        self.eng_val.configure(text="STOPPED")
        self.scr_val.configure(text="NONE LOADED")

    def _build_controls(self):
        st = self.stage
        bar = ctk.CTkFrame(st, fg_color="transparent")
        bar.grid(row=1, column=0, columnspan=2, sticky="w", padx=(30, 0), pady=(0, 10))
        self.start_btn = ctk.CTkButton(
            bar, text="START LISTENING", command=self.start_listening, width=216, height=50,
            corner_radius=25, fg_color="#FFFFFF", hover_color="#D9D9D9", text_color="#000000",
            text_color_disabled="#5A5A5A", font=disp(15))
        self.start_btn.pack(side="left", padx=(0, 10))
        self.stop_btn = ctk.CTkButton(
            bar, text="STOP LISTENING", command=self.stop_listening, width=196, height=50,
            corner_radius=25, fg_color="transparent", hover_color="#1E1E1E", text_color=TXT,
            text_color_disabled="#4A4A4A", border_width=2, border_color="#5A5A5A", font=disp(15),
            state="disabled")
        self.stop_btn.pack(side="left", padx=(0, 10))
        self.stop_all_btn = ctk.CTkButton(
            bar, text="\u25a0  STOP ALL SOUNDS", command=self.stop_all, width=232, height=50,
            corner_radius=25, fg_color=RED, hover_color=RED_HI, text_color="#FFFFFF", font=disp(15))
        self.stop_all_btn.pack(side="left")
        self.load_btn = ctk.CTkButton(
            st, text="LOAD SCRIPT", command=self.load_script, width=160, height=50, corner_radius=25,
            fg_color=SURF2, hover_color="#222222", text_color=TXT, border_width=1, border_color="#3A3A3A",
            font=disp(14))
        self.load_btn.grid(row=1, column=2, columnspan=2, sticky="e", padx=(0, 30), pady=(0, 10))

    def _build_status_strip(self):
        st = self.stage
        self.status_label = ctk.CTkLabel(st, text="READY", font=font(11), text_color=DIM, anchor="w",
                                         wraplength=760, justify="left")
        self.status_label.grid(row=2, column=0, columnspan=2, sticky="w", padx=(34, 0), pady=(0, 8))
        self.now_playing = ctk.CTkLabel(st, text="", font=font(11, "bold"), text_color=TXT, anchor="e")
        self.now_playing.grid(row=2, column=2, columnspan=2, sticky="e", padx=(0, 34), pady=(0, 8))

    def _build_main(self):
        st = self.stage
        self._build_script_card(st)
        self._build_side(st)
        self._build_legend(st)

    def _card(self, parent):
        return ctk.CTkFrame(parent, fg_color=SURF, corner_radius=22, border_width=1, border_color=LINE)

    def _build_script_card(self, parent):
        card = self._card(parent)
        card.grid(row=3, column=0, columnspan=2, sticky="nsew", padx=(30, 10), pady=(0, 8))
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(2, weight=1)

        head = ctk.CTkFrame(card, fg_color="transparent")
        head.grid(row=0, column=0, columnspan=2, sticky="ew", padx=18, pady=(14, 0))
        head.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(head, text="SCRIPT", font=disp(13), text_color=TXT).grid(row=0, column=0, sticky="w")
        self.pos_label = ctk.CTkLabel(head, text="NO SCRIPT LOADED", font=font(11), text_color=DIM, anchor="w")
        self.pos_label.grid(row=1, column=0, sticky="w")
        self.scene_menu = ctk.CTkOptionMenu(
            head, values=["JUMP TO SCENE"], command=self._on_scene_pick, width=170, height=30, corner_radius=15,
            fg_color=SURF2, button_color=SURF2, button_hover_color="#252525", text_color=TXT,
            dropdown_fg_color=SURF2, dropdown_text_color=TXT, dropdown_hover_color="#2A2A2A",
            font=font(11), dropdown_font=font(11), dynamic_resizing=False)
        self.scene_menu.grid(row=0, column=1, rowspan=2, padx=(8, 6))
        ctk.CTkButton(head, text="REWIND", command=self.rewind, width=86, height=30, corner_radius=15,
                      fg_color=SURF2, hover_color="#252525", text_color=TXT, font=font(11, "bold")
                      ).grid(row=0, column=2, rowspan=2, padx=(0, 10))
        self.follow_var = tk.BooleanVar(value=True)
        ctk.CTkSwitch(head, text="AUTO-SCROLL", variable=self.follow_var, font=font(10), text_color=DIM,
                      progress_color=RED, button_color="#FFFFFF", button_hover_color="#DDDDDD",
                      fg_color="#2A2A2A", width=44).grid(row=0, column=3, rowspan=2)

        ctk.CTkLabel(card, text="FADED = NOT HEARD YET   /   DOUBLE-CLICK A LINE TO START FROM IT",
                     font=font(9), text_color=FAINT, anchor="w").grid(row=1, column=0, sticky="w", padx=18,
                                                                       pady=(6, 4))
        self.script_text = tk.Text(
            card, wrap="word", bg=SURF, fg=TXT, insertbackground=SURF, relief="flat", borderwidth=0,
            highlightthickness=0, padx=18, pady=10, font=(SANS, SCRIPT_SIZE), state="disabled",
            cursor="arrow", spacing1=1, spacing3=1, selectbackground="#2A2A2A", selectforeground="#FFFFFF")
        self.script_text.grid(row=2, column=0, sticky="nsew", padx=(8, 0), pady=(0, 12))
        scroll = ctk.CTkScrollbar(card, command=self.script_text.yview, fg_color="transparent",
                                  button_color="#2E2E2E", button_hover_color="#4A4A4A")
        scroll.grid(row=2, column=1, sticky="ns", padx=(0, 8), pady=(0, 12))
        self.script_text.configure(yscrollcommand=scroll.set)
        self.script_text.bind("<Double-Button-1>", self._on_script_double_click)
        self._setup_tags()

    def _build_side(self, parent):
        side = ctk.CTkFrame(parent, fg_color="transparent")
        side.grid(row=3, column=2, sticky="nsew", padx=(0, 8), pady=(0, 8))
        side.grid_columnconfigure(0, weight=1)
        side.grid_rowconfigure(0, weight=1)

        # ---- up next ----
        nxt = self._card(side)
        nxt.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        nxt.grid_columnconfigure(0, weight=1)
        nxt.grid_rowconfigure(5, weight=1)
        self.nxt_card = nxt
        self.mini_slots = 2
        nxt.bind("<Configure>", self._fit_rows)
        top = ctk.CTkFrame(nxt, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=20, pady=(12, 6))
        self.nxt_top = top
        top.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(top, text="UP NEXT", font=disp(13), text_color=TXT, height=20).grid(row=0, column=0, sticky="sw")
        ctk.CTkLabel(top, text="LINES UNTIL NEXT CUE", font=font(9), text_color=DIM, height=16).grid(row=1, column=0, sticky="nw")
        self.countdown = DotText(top, "--", dot=4, gap=2, on=RED_HI, bg=SURF)
        self.countdown.grid(row=0, column=1, rowspan=2, sticky="e")
        self.feature = NextCue(nxt, self.play_manual)
        self.feature.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 6))
        self.feature.grid_remove()
        self.up_rows = []
        for i in range(2):
            row = UpMini(nxt, self.play_manual)
            row.grid(row=2 + i, column=0, sticky="ew", padx=14, pady=(0, 6))
            row.grid_remove()
            self.up_rows.append(row)
        self.up_empty = ctk.CTkLabel(nxt, text="LOAD A SCRIPT TO SEE UPCOMING CUES", font=font(10),
                                     text_color=FAINT)
        self.up_empty.grid(row=1, column=0, pady=20)

        # ---- heard ----
        heard = self._card(side)
        heard.grid(row=1, column=0, sticky="ew")
        heard.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(heard, text="HEARD", font=disp(13), text_color=TXT, height=20).grid(
            row=0, column=0, sticky="w", padx=18, pady=(8, 0))
        self.heard_label = ctk.CTkLabel(heard, text="-", font=font(12, family=SANS), text_color=DIM,
                                        wraplength=300, justify="left", anchor="w", height=32)
        self.heard_label.grid(row=1, column=0, sticky="ew", padx=18)
        self.near_label = ctk.CTkLabel(heard, text="NEXT CUE MATCH: -", font=font(10), text_color=FAINT,
                                       anchor="w", wraplength=300, justify="left", height=18)
        self.near_label.grid(row=2, column=0, sticky="ew", padx=18)
        self.last_cue_label = ctk.CTkLabel(heard, text="LAST AUTO CUE: NONE YET", font=font(10),
                                           text_color=DIM, wraplength=300, justify="left", anchor="w", height=18)
        self.last_cue_label.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 10))

    def _build_legend(self, parent):
        """Slim vertical legend: one coloured dot and name per sound, spread down the right edge."""
        self.rail = self._card(parent)
        self.rail.grid(row=3, column=3, sticky="nsew", padx=(0, 30), pady=(0, 8))
        self.rail.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(self.rail, text="LEGEND", font=font(10, "bold"), text_color=DIM).grid(
            row=0, column=0, pady=(14, 2))
        self.legend_swatch, self.legend_cells = {}, []
        self._fill_legend()

    def _fill_legend(self):
        for cell in self.legend_cells:
            cell.destroy()
        self.legend_cells, self.legend_swatch = [], {}
        rail = self.rail
        for n, (key, data) in enumerate(cues.items()):
            rail.grid_rowconfigure(1 + n, weight=1, minsize=26)
            cell = ctk.CTkFrame(rail, fg_color="transparent")
            cell.grid(row=1 + n, column=0, sticky="w", padx=(16, 8))
            dot = ctk.CTkFrame(cell, width=14, height=14, corner_radius=7, fg_color=self.cue_colors.get(key, "#888888"))
            dot.grid(row=0, column=0, padx=(0, 8))
            ctk.CTkLabel(cell, text=data["label"].upper()[:14], font=font(10, "bold"), text_color=TXT,
                         anchor="w").grid(row=0, column=1, sticky="w")
            self.legend_swatch[key] = dot
            self.legend_cells.append(cell)
        if not cues:
            cell = ctk.CTkLabel(rail, text="NO SOUNDS\nYET", font=font(9), text_color=FAINT)
            cell.grid(row=1, column=0, pady=20)
            self.legend_cells.append(cell)

    def _build_soundboard(self):
        board = ctk.CTkFrame(self.stage, fg_color="transparent")
        board.grid(row=4, column=0, columnspan=4, sticky="ew", padx=30, pady=(2, 8))
        head = ctk.CTkFrame(board, fg_color="transparent")
        head.pack(fill="x", pady=(0, 6))
        ctk.CTkLabel(head, text="SOUNDBOARD", font=disp(13), text_color=TXT).pack(side="left")
        ctk.CTkLabel(head, text="   MANUAL  /  ALWAYS AVAILABLE, EVEN WHILE LISTENING", font=font(9),
                     text_color=DIM).pack(side="left")
        self.dots = StatusDots(head, bg=BG)
        self.dots.pack(side="right", padx=(0, 4))
        ctk.CTkButton(head, text="SOUNDS & COLORS", width=150, height=28, corner_radius=14, fg_color=SURF2,
                      hover_color="#242424", text_color=TXT, font=font(10, "bold"),
                      command=self.open_setup).pack(side="right", padx=(0, 14))
        self.board_grid = ctk.CTkFrame(board, fg_color="transparent")
        self.board_grid.pack(fill="x")
        self._fill_board()

    def _fill_board(self):
        grid = self.board_grid
        for child in grid.winfo_children():
            child.destroy()
        self.pads = {}
        columns = max(1, min(8, len(cues)))
        grid.grid_columnconfigure(tuple(range(8)), weight=0, uniform="")
        grid.grid_columnconfigure(tuple(range(columns)), weight=1, uniform="pad")
        for n, (key, data) in enumerate(cues.items()):
            btn = ctk.CTkButton(
                grid, text=f"{data['label'].upper()[:16]}\n{n + 1:02d}", command=lambda k=key: self.play_manual(k),
                height=64, corner_radius=18, fg_color=SURF2, hover_color="#242424", text_color=TXT,
                border_width=2, border_color=self.cue_colors.get(key, "#888888"), font=disp(14))
            btn.grid(row=n // 8, column=n % 8, sticky="ew", padx=4, pady=(0, 6) if len(cues) > 8 else 0)
            self.pads[key] = btn
        if not cues:
            ctk.CTkLabel(grid, text="NO SOUNDS YET  -  PRESS SOUNDS & COLORS TO ADD YOUR SOUND FILES",
                         font=font(10), text_color=DIM, height=64).grid(row=0, column=0, sticky="w", padx=6)

    # ------------------------------------------------- sounds & colours setup ---

    def open_setup(self, colors=None, note=""):
        if self.speech.is_running:
            self._set_status("STOP LISTENING BEFORE CHANGING SOUNDS OR COLORS", "warn")
            return
        if colors is None and self.script_path:
            try:
                colors = scan_colors(self.script_path, cues, library.ignored)
            except Exception:
                colors = []
        dialog = SetupDialog(self, dict(BG=BG, SURF=SURF, SURF2=SURF2, LINE=LINE, TXT=TXT, DIM=DIM, RED=RED,
                                        SANS=SANS), colors or [], self._library_changed, note)
        self.wait_window(dialog)

    def _library_changed(self):
        self.cue_colors = {k: self._default_color(k) for k in cues}
        self.sound_ok = {}
        self._fill_legend()
        self._fill_board()
        self._preload_sounds()
        if self.script_path:
            self._load_script_path(self.script_path, ask=False)

    def _build_footer(self):
        foot = ctk.CTkFrame(self.stage, fg_color="transparent")
        foot.grid(row=5, column=0, columnspan=4, sticky="ew", padx=34, pady=(0, 12))
        credit = ctk.CTkFrame(foot, fg_color="transparent")
        credit.pack(side="left", anchor="s")
        GREY = "#B4B4B4"
        for pieces in ([("CREATED BY ", GREY), ("NOEL ARAMATH", CMF), (" AND ", GREY), ("GEET BODDU", CMF)],
                       [("EMOTIONAL SUPPORT BY ", GREY), ("CHRISTIAN OMVIG", CMF)]):
            DotText(credit, pieces, dot=2, gap=1, on=GREY, bg=BG, show_off=False).pack(anchor="w", pady=(0, 3))
        ctk.CTkLabel(foot, text="LAT  32.8810043\u00b0 N\nLON  96.9930877\u00b0 W", font=font(10), text_color=DIM,
                     justify="right", anchor="e").pack(side="right", anchor="s")

    # ----------------------------------------------------------- script view ---

    def _setup_tags(self):
        t = self.script_text
        groups = {
            #  group      font                                  margins      spacing   future     reached    current
            "dialogue": ((SANS, SCRIPT_SIZE), 34, 1, 1, "#474747", "#EDEDED", "#FFFFFF"),
            "speaker": ((MONO, 11, "bold"), 34, 16, 2, "#383838", RED_HI, RED_HI),
            "dir": ((SANS, 12, "italic"), 34, 6, 6, "#383838", "#8A8A8A", "#C4C4C4"),
            "heading": ((SANS, 21, "bold"), 0, 36, 4, "#404040", "#FFFFFF", "#FFFFFF"),
            "title": ((MONO, 12), 0, 4, 4, "#404040", "#8A8A8A", "#8A8A8A"),
        }
        for group, (fnt, margin, above, below, future, reached, current) in groups.items():
            common = dict(font=fnt, lmargin1=margin, lmargin2=margin, spacing1=above, spacing3=below)
            t.tag_configure(f"{group}_future", foreground=future, **common)
            t.tag_configure(f"{group}_reached", foreground=reached, **common)
            bold = (fnt[0], fnt[1], "bold") if group == "dialogue" else fnt
            t.tag_configure(f"{group}_current", foreground=current, background="#1C1C1C",
                            **dict(common, font=bold))
        self.kind_group = {"title": "title", "heading": "heading", "setting": "dir", "enter": "dir",
                           "exit": "dir", "direction": "dir", "speaker": "speaker", "dialogue": "dialogue"}

    def _render_script(self):
        t, tracker = self.script_text, self.tracker
        t.configure(state="normal")
        t.delete("1.0", "end")
        self.item_to_line, self.line_to_item = {}, {}
        prefix = {"enter": "→  ", "exit": "←  "}
        for item in tracker.items:
            line = int(t.index("end-1c").split(".")[0])
            self.item_to_line[item.index] = line
            self.line_to_item[line] = item.index
            text = item.text.strip("\n") if item.kind == "dialogue" else item.text.strip()
            if item.kind == "heading":
                text = text.upper()
            t.insert("end", prefix.get(item.kind, "") + text + "\n", (f"{self.kind_group[item.kind]}_future",))
        self.total_lines = int(t.index("end-1c").split(".")[0])
        # Cue passages keep their Word colours. Created last, so they outrank the state tags.
        self.event_state_cache = {}
        for event in tracker.events:
            tag = f"ev{event.id}"
            t.tag_configure(tag)
            for item_index, c0, c1 in event.segs:
                line = self.item_to_line[item_index]
                t.tag_add(tag, f"{line}.{c0}", f"{line}.{c1}")
        t.configure(state="disabled")
        self.item_state = ["future"] * len(tracker.items)
        self.progress, self.current = -1, None

    def _event_style(self, color, state):
        if state == "future":
            return dict(background=mix(color, SURF, 0.62), foreground=mix(color, "#FFFFFF", 0.45),
                        underline=False, font=(SANS, SCRIPT_SIZE))
        if state == "next":
            return dict(background=color, foreground=contrast(color), underline=True,
                        font=(SANS, SCRIPT_SIZE, "bold"))
        return dict(background=color, foreground=contrast(color), underline=False, font=(SANS, SCRIPT_SIZE))

    def _refresh_event_tags(self):
        tracker = self.tracker
        if not tracker:
            return
        nearest = None
        for event in tracker.events:
            if not event.fired and tracker.event_state(event) != "reached":
                nearest = event
                break
        for event in tracker.events:
            state = tracker.event_state(event)
            style = "future"
            if state == "reached":
                style = "reached"
            elif event is nearest or state == "now":
                style = "next"
            if self.event_state_cache.get(event.id) != style:
                self.event_state_cache[event.id] = style
                self.script_text.tag_configure(f"ev{event.id}",
                                               **self._event_style(self.cue_colors[event.cue], style))

    def _set_item_state(self, index, state):
        if self.item_state[index] == state:
            return
        item = self.tracker.items[index]
        group = self.kind_group[item.kind]
        line = self.item_to_line[index]
        a, b = f"{line}.0", f"{line + 1}.0"
        t = self.script_text
        t.tag_remove(f"{group}_{self.item_state[index]}", a, b)
        t.tag_add(f"{group}_{state}", a, b)
        self.item_state[index] = state

    def _apply_progress(self, progress, current):
        """Everything up to `progress` is normal text; the rest stays faded."""
        count = len(self.item_state)
        lo = min(self.progress, progress, -1 if current is None else current)
        hi = max(self.progress, progress, -1 if self.current is None else self.current)
        touched = set(range(max(0, lo), min(count - 1, hi) + 1))
        for old in (self.current, current):
            if old is not None:
                touched.add(old)
        for i in sorted(touched):
            if i >= count:
                continue
            if i == current:
                state = "current"
            elif i <= progress:
                state = "reached"
            else:
                state = "future"
            self._set_item_state(i, state)
        self.progress, self.current = progress, current

    def _scroll_to(self, item_index):
        line = self.item_to_line.get(item_index)
        if line:
            self.script_text.see(f"{min(self.total_lines, line + 8)}.0")
            self.script_text.see(f"{max(1, line - 3)}.0")

    def _apply_snapshot(self, snap, scroll=True):
        if not self.tracker or not self.item_state:
            return
        self._apply_progress(snap["progress_item"], snap["current_item"])
        self._refresh_event_tags()
        self._refresh_upcoming()
        scene = (snap["scene"] or "").upper() or "ACT I"
        self.pos_label.configure(
            text=f"{scene}   /   LINE {max(snap['position'], 0) + 1} OF {snap['total']}" if snap["position"] >= 0
            else f"READY   /   {snap['total']} SPOKEN LINES")
        if scroll and self.follow_var.get():
            target = snap["current_item"] if snap["current_item"] is not None else snap["progress_item"] + 1
            self._scroll_to(max(0, target))

    def _fit_rows(self, event=None):
        """Show as many later-cue rows as fit under the featured next cue (Windows display scaling varies)."""
        try:
            height = self.nxt_card.winfo_height()
            if height < 60:
                return
            feature = self.feature.winfo_reqheight() if self.feature.winfo_ismapped() else 0
            free = height - self.nxt_top.winfo_height() - feature - 30
            slots = max(0, min(2, int(free // 50)))
            compact = free < -4                                  # not even the featured cue fits: shrink it
        except Exception:
            return
        if slots != self.mini_slots or compact != self.feature.compact:
            self.mini_slots = slots
            self.feature.compact = compact
            if self.tracker:
                self._refresh_upcoming()

    def _refresh_upcoming(self):
        rows = self.tracker.upcoming(5) if self.tracker else []
        lead = next((r for r in rows if r["state"] != "missed"), None)
        others = [r for r in rows if r is not lead][:self.mini_slots]
        if lead:
            self.up_empty.grid_remove()
            self.feature.show(lead, self.cue_colors[lead["event"].cue], cues[lead["event"].cue])
            self.feature.grid()
        else:
            self.feature.grid_remove()
            self.up_empty.configure(text="NO MORE CUES IN THIS SCRIPT" if self.tracker else
                                    "LOAD A SCRIPT TO SEE UPCOMING CUES")
            self.up_empty.grid()
        for i, widget in enumerate(self.up_rows):
            if i < len(others):
                widget.show(others[i], self.cue_colors[others[i]["event"].cue], cues[others[i]["event"].cue])
                widget.grid()
            else:
                widget.grid_remove()
        if lead is None:
            self.countdown.set("--")
        elif lead["lines"] <= 0:
            self.countdown.set("NOW")
        else:
            self.countdown.set(f"{min(lead['lines'], 999):02d}")
        self.after_idle(self._fit_rows)

    # ----------------------------------------------------------- script load ---

    def _autoload_script(self):
        path = None
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                path = json.load(f).get("script")
        except Exception:
            pass
        if not (path and os.path.isfile(path)):
            candidates = [p for pattern in ("script/*.docx", "script/*.pdf", "*.docx") for p in
                          glob.glob(os.path.join(BASE_DIR, pattern)) if not os.path.basename(p).startswith("~$")]
            path = candidates[0] if candidates else None
        if path:
            self._load_script_path(path)

    def load_script(self):
        if self.speech.is_running:
            self._set_status("STOP LISTENING BEFORE LOADING A DIFFERENT SCRIPT", "warn")
            return
        start_dir = os.path.join(BASE_DIR, "script") if os.path.isdir(os.path.join(BASE_DIR, "script")) else BASE_DIR
        path = filedialog.askopenfilename(
            title="Choose the script", initialdir=start_dir,
            filetypes=[("Script (Word, PDF or text)", "*.docx *.pdf *.txt"), ("All files", "*.*")])
        if path:
            self._load_script_path(path)

    def _load_script_path(self, path, ask=True):
        if ask:                                   # new colours in the script? let the user match them to sounds
            try:
                colors = scan_colors(path, cues, library.ignored)
            except Exception:
                colors = []
            new = [c for c in colors if c["known"] is None and not c["ignored"]]
            if new or (colors and not cues):
                note = ("New colours were found in this script. Choose which sound each one plays "
                        "(add your sound files first if the list is empty).")
                self.open_setup(colors, note)
        try:
            tracker = ScriptTracker(path, cues)
        except Exception as error:
            messagebox.showerror("Could not load script", str(error))
            self._set_status(f"SCRIPT ERROR: {error}", "error")
            return
        self.tracker = tracker
        self.script_path = path
        self.speech.tracker = tracker
        self.cue_colors = dict(tracker.cue_colors)
        self._render_script()
        for key in cues:
            self.legend_swatch[key].configure(fg_color=self.cue_colors[key])
            self.pads[key].configure(border_color=self.cue_colors[key])
        self.heard_label.configure(text="-", text_color=DIM)
        self.near_label.configure(text="NEXT CUE MATCH: -", text_color=FAINT)
        self.last_cue_label.configure(text="LAST AUTO CUE: NONE YET", text_color=DIM)
        self._clear_playing()
        self.scene_map = {label: idx for label, idx in tracker.scenes}
        self.scene_menu.configure(values=["JUMP TO SCENE"] + list(self.scene_map))
        self.scene_menu.set("JUMP TO SCENE")
        name = os.path.basename(path)
        self.scr_val.configure(text=f"{len(tracker.events)} CUES")
        self.scr_dot.configure(text_color=OK)
        message = (f"SCRIPT LOADED: {name}   /   {len(tracker.dialogue)} SPOKEN LINES   /   {len(tracker.events)} CUES   /   "
                   + "  ".join(f"{cues[k]['label']} {n}" for k, n in tracker.cue_counts.items() if n))
        if tracker.warnings:
            message += "   /   NOTE: " + "; ".join(tracker.warnings)
        self._set_status(message.upper(), "warn" if tracker.warnings else "ok")
        try:
            with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
                json.dump({"script": path}, f)
        except Exception:
            pass
        self._apply_snapshot(tracker.snapshot(), scroll=False)
        self.script_text.see("1.0")

    def rewind(self):
        if not self.tracker:
            return
        self.tracker.reset()
        self._apply_snapshot(self.tracker.snapshot(), scroll=False)
        self.script_text.see("1.0")
        self._set_status("REWOUND TO THE START", "info")

    def _on_scene_pick(self, choice):
        if self.tracker and choice in self.scene_map:
            self._apply_snapshot(self.tracker.jump_to_item(self.scene_map[choice]))
            self._set_status(f"JUMPED TO {choice.upper()}", "info")
        self.scene_menu.set("JUMP TO SCENE")

    def _on_script_double_click(self, event):
        if self.tracker:
            line = int(self.script_text.index(f"@{event.x},{event.y}").split(".")[0])
            item = self.line_to_item.get(line)
            if item is not None:
                self._apply_snapshot(self.tracker.jump_to_item(item), scroll=False)
                self._set_status("JUMPED: STARTING FROM " + self.tracker.items[item].text.strip()[:50].upper(), "info")
        return "break"

    # -------------------------------------------------------------- controls ---

    def start_listening(self):
        if self.speech.is_running:
            return
        if not self.tracker:
            self._set_status("LOAD THE SCRIPT FIRST (LOAD SCRIPT, TOP RIGHT)", "warn")
            return
        self.speech.tracker = self.tracker
        self.speech.start()
        self.start_btn.configure(state="disabled", text="LISTENING...")
        self.stop_btn.configure(state="normal")
        self.load_btn.configure(state="disabled")
        self.eng_val.configure(text="STARTING")
        self.eng_dot.configure(text_color=WARN)

    def stop_listening(self):
        if self.speech.is_running:
            self.speech.stop()
            self.stop_btn.configure(state="disabled")
            self.eng_val.configure(text="STOPPING")

    def stop_all(self):
        try:
            self.audio.stop_all()
        except Exception as error:
            self._set_status(f"COULD NOT STOP AUDIO: {error}", "error")
            return
        self._clear_playing()
        self._set_status("ALL SOUNDS STOPPED", "info")

    # ---------------------------------------------------------------- sounds ---

    def _sound_path(self, key):
        return os.path.join(BASE_DIR, cues[key]["sound"])

    def _preload_sounds(self):
        problems = self.audio.preload([self._sound_path(k) for k in cues])
        missing = []
        for key in cues:
            ok = self._sound_path(key) not in problems
            self.sound_ok[key] = ok
            if not ok:
                missing.append(cues[key]["label"])
                self.pads[key].configure(text_color=RED_HI)
        if not cues:
            self._set_status("ADD YOUR SOUND FILES AND LOAD A SCRIPT TO BEGIN (SOUNDS & COLORS)", "info")
        elif missing:
            self._set_status("SOUND FILES NOT LOADED: " + ", ".join(missing).upper(), "error")
        else:
            self._set_status(f"{len(cues)} OF {len(cues)} SOUNDS LOADED", "ok")

    def play_manual(self, key):
        self.play_sound(key, "MANUAL")

    def play_sound(self, key, source):
        label = cues[key]["label"]
        try:
            seconds = self.audio.play_sound(self._sound_path(key))
        except Exception as error:
            self._set_status(f"COULD NOT PLAY {label.upper()}: {error}", "error")
            return False
        self._clear_playing()
        self.playing_token += 1
        token = self.playing_token
        color = self.cue_colors[key]
        self.pads[key].configure(fg_color=color, text_color=contrast(color))
        self.now_playing.configure(text=f"▶  NOW PLAYING: {label.upper()}   ({source})")
        self.after(int(seconds * 1000) + 150, lambda: self._playing_done(token))
        return True

    def _playing_done(self, token):
        if token == self.playing_token:
            self._clear_playing()

    def _clear_playing(self):
        self.playing_token += 1
        self.now_playing.configure(text="")
        for key, btn in self.pads.items():
            btn.configure(fg_color=SURF2, text_color=RED_HI if not self.sound_ok.get(key, True) else TXT)

    # ------------------------------------------------------- events from engine ---

    def _set_status(self, message, kind="info"):
        color = {"info": DIM, "ok": OK, "warn": WARN, "error": RED_HI}.get(kind, DIM)
        self.status_label.configure(text=message, text_color=color)

    def _pump(self):
        try:
            while True:
                kind, payload = self.events.get_nowait()
                getattr(self, f"_on_{kind}")(payload)
        except queue.Empty:
            pass
        self._tick_mic()
        if not self.closing:
            self.after(80, self._pump)

    def _on_status(self, message):
        text = message.upper()
        if message.startswith("ERROR"):
            self._set_status(text, "error")
        else:
            self._set_status(text, "info")
        if message.startswith("Loading Whisper"):
            self.eng_val.configure(text="LOADING MODEL")
            self.eng_dot.configure(text_color=WARN)
        elif message.startswith("Opening microphone"):
            self.eng_val.configure(text="OPENING MIC")
        elif message.startswith("Listening"):
            self.eng_val.configure(text="LISTENING")
            self.eng_dot.configure(text_color=OK)

    def _on_transcript(self, text):
        self.heard_label.configure(text=text, text_color=TXT)

    def _on_near(self, info):
        label = cues[info["cue"]]["label"].upper()
        self.near_label.configure(
            text=f"NEXT CUE MATCH: {label}  {info['score']}%  (NEEDS {info['threshold']}%)",
            text_color=OK if info["fired"] else DIM)

    def _on_pos(self, snap):
        self._apply_snapshot(snap)

    def _on_mic(self, state):
        self.mic_state = state

    def _on_state(self, running):
        self.listening = running
        if running:
            return
        self.start_btn.configure(state="normal", text="START LISTENING")
        self.stop_btn.configure(state="disabled")
        self.load_btn.configure(state="normal")
        self.eng_val.configure(text="STOPPED")
        self.eng_dot.configure(text_color=FAINT)

    def _on_cue(self, payload):
        name, info = payload
        label = cues[name]["label"]
        self.play_sound(name, "AUTO")
        passage = (info.get("text") or "").strip()
        stamp = time.strftime("%H:%M:%S")
        self.last_cue_label.configure(
            text=f"LAST AUTO CUE: {label.upper()}   {stamp}   MATCH {info['score']}%"
                 + (f'   "{passage}"' if passage else ""), text_color=TXT)
        self._set_status(f"AUTO CUE: {label.upper()}", "ok")
        if self.tracker:
            self._refresh_event_tags()
            self._refresh_upcoming()

    def _tick_mic(self):
        level = 0.0
        if self.mic_state == "error":
            self.mic_dot.configure(text_color=RED_HI)
            self.mic_val.configure(text="ERROR", text_color=RED_HI)
        elif self.mic_state == "open" and self.listening:
            if time.time() - self.speech.last_audio_time > 3:
                self.mic_dot.configure(text_color=WARN)
                self.mic_val.configure(text="NO SIGNAL", text_color=WARN)
            else:
                self.mic_dot.configure(text_color=OK)
                self.mic_val.configure(text="CONNECTED", text_color=TXT)
                level = min(1.0, self.speech.level)
        else:
            self.mic_dot.configure(text_color=FAINT)
            self.mic_val.configure(text="IDLE", text_color=TXT)
        self.wave.push(level)
        self.dots.set(self.listening, self.tracker is not None, level > 0.02)

    def close_app(self):
        self.closing = True
        try:
            self.speech.stop()
        except Exception:
            pass
        self.audio.close()
        self.destroy()
