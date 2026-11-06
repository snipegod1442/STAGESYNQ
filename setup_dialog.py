# setup_dialog.py
# Purpose: "Sounds & Colors" window. Add/remove sound files, name them, and say which script colour plays which sound.

from tkinter import filedialog

import customtkinter as ctk

import cues as library

CHOOSE, IGNORE = "- choose a sound -", "(ignore this colour)"


class SetupDialog(ctk.CTkToplevel):
    def __init__(self, app, theme, colors, on_apply, note=""):
        super().__init__(app)
        self.t, self.colors, self.on_apply = theme, colors, on_apply
        self.title("Sounds & Colors")
        self.geometry("780x680")
        self.minsize(640, 480)
        self.configure(fg_color=theme["BG"])
        self.transient(app)
        self.label_vars, self.color_vars, self._names = {}, {}, {}
        self.note = note
        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=14, pady=(14, 4))
        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.pack(fill="x", padx=18, pady=(4, 14))
        ctk.CTkButton(foot, text="APPLY", width=140, height=40, corner_radius=20, fg_color="#FFFFFF",
                      hover_color="#DDDDDD", text_color="#000000", font=(theme["SANS"], 13, "bold"),
                      command=self._apply).pack(side="right")
        ctk.CTkButton(foot, text="CANCEL", width=110, height=40, corner_radius=20, fg_color=theme["SURF2"],
                      hover_color="#242424", text_color=theme["TXT"], font=(theme["SANS"], 13, "bold"),
                      command=self.destroy).pack(side="right", padx=(0, 10))
        self._render()
        try:
            self.after(150, self.grab_set)
        except Exception:
            pass

    def _text(self, parent, text, size=11, color=None, bold=False, **kw):
        return ctk.CTkLabel(parent, text=text, font=(self.t["SANS"], size, "bold" if bold else "normal"),
                            text_color=color or self.t["TXT"], anchor="w", justify="left", **kw)

    def _render(self):
        t = self.t
        for child in self.body.winfo_children():
            child.destroy()
        self._text(self.body, "SOUNDS", 14, bold=True).pack(anchor="w", pady=(2, 0))
        self._text(self.body, self.note or "Add the sound files for your show, then tell the app which script colour "
                   "triggers which sound.", 10, t["DIM"], wraplength=680).pack(anchor="w", pady=(0, 8))
        for sid, data in library.cues.items():
            row = ctk.CTkFrame(self.body, fg_color=t["SURF2"], corner_radius=14)
            row.pack(fill="x", pady=3)
            row.grid_columnconfigure(1, weight=1)
            var = self.label_vars.setdefault(sid, ctk.StringVar())
            var.set(data["label"])
            ctk.CTkEntry(row, textvariable=var, width=200, height=30, corner_radius=10,
                         fg_color=t["SURF"], border_color=t["LINE"]).grid(row=0, column=0, padx=10, pady=8)
            self._text(row, data["sound"].split("/")[-1], 10, t["DIM"]).grid(row=0, column=1, sticky="w")
            ctk.CTkButton(row, text="REMOVE", width=80, height=28, corner_radius=14, fg_color=t["SURF"],
                          hover_color=t["RED"], text_color=t["TXT"], font=(t["SANS"], 10, "bold"),
                          command=lambda s=sid: self._remove(s)).grid(row=0, column=2, padx=10)
        ctk.CTkButton(self.body, text="+ ADD SOUND FILES", height=38, corner_radius=19, fg_color=t["SURF2"],
                      hover_color="#242424", text_color=t["TXT"], font=(t["SANS"], 12, "bold"),
                      command=self._add).pack(anchor="w", pady=(6, 14))

        self._text(self.body, "COLORS IN YOUR SCRIPT", 14, bold=True).pack(anchor="w")
        if not self.colors:
            self._text(self.body, "Load a script first (LOAD SCRIPT) and its highlight colours will be listed here.",
                       10, t["DIM"]).pack(anchor="w", pady=(0, 6))
            return
        self._text(self.body, "Every colour the script uses. Pick the sound it triggers, or ignore it.", 10,
                   t["DIM"]).pack(anchor="w", pady=(0, 8))
        self._names, used = {}, set()
        for sid, data in library.cues.items():
            label, n = data["label"], 2
            while label in used:
                label, n = f"{data['label']} ({n})", n + 1
            used.add(label)
            self._names[label] = sid
        values = [CHOOSE] + list(self._names) + [IGNORE]
        by_id = {sid: lab for lab, sid in self._names.items()}
        for info in self.colors:
            row = ctk.CTkFrame(self.body, fg_color=t["SURF2"], corner_radius=14)
            row.pack(fill="x", pady=3)
            row.grid_columnconfigure(1, weight=1)
            ctk.CTkFrame(row, width=22, height=22, corner_radius=11, fg_color=info["hex"]).grid(
                row=0, column=0, padx=(12, 8), pady=10)
            sample = f'  "{info["sample"]}"' if info["sample"] else ""
            self._text(row, f'{info["name"]}   {info["count"]} passage(s){sample}', 10, wraplength=340).grid(
                row=0, column=1, sticky="w")
            var = self.color_vars.get(info["key"])
            if var is None or var.get() not in values:
                start = by_id.get(info["known"]) or by_id.get(info["guess"])
                var = self.color_vars[info["key"]] = ctk.StringVar(
                    value=start or (IGNORE if info["ignored"] else CHOOSE))
            ctk.CTkOptionMenu(row, values=values, variable=var, width=220, height=30, corner_radius=12,
                              fg_color=t["SURF"], button_color=t["LINE"], text_color=t["TXT"],
                              font=(t["SANS"], 11)).grid(row=0, column=2, padx=10)

    def _sync_labels(self):
        library.set_labels({sid: var.get() for sid, var in self.label_vars.items() if sid in library.cues})

    def _add(self):
        paths = filedialog.askopenfilenames(parent=self, title="Choose sound files",
                                            filetypes=[("Audio", "*.mp3 *.wav *.ogg *.flac"), ("All files", "*.*")])
        if paths:
            self._sync_labels()
            library.add_sounds(list(paths))
            self._render()

    def _remove(self, sid):
        self._sync_labels()
        library.remove_sound(sid)
        self._render()

    def _apply(self):
        self._sync_labels()
        assign = {}
        for key, var in self.color_vars.items():
            value = var.get()
            if value == IGNORE:
                assign[key] = None
            elif value in self._names:
                assign[key] = self._names[value]
        library.apply_assignments(assign)
        self.on_apply()
        self.destroy()
