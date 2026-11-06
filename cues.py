# cues.py
# Purpose: The list of sounds for the current show, saved in project.json.
# Nothing is hard-coded: add sounds and match script colours to them from inside the app
# (SOUNDS & COLORS). `cues` is one shared dictionary that is updated in place, so every module sees changes.
#
# Each sound:  id -> {"label", "sound" (path, relative to this folder), "color" (Word colour key or None),
#                     "aliases" (extra colour keys for the same sound), "name" (colour name), "phrases" (optional)}
# Colour keys look like  hl:yellow  (Word highlight)  or  shd:8b3dff  (Word shading).

import json
import os
import re
import shutil

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_PATH = os.path.join(BASE_DIR, "project.json")
SOUND_DIR = os.path.join(BASE_DIR, "sounds")
AUDIO_EXT = (".mp3", ".wav", ".ogg", ".flac")

cues = {}        # sound id -> settings (see above)
ignored = []     # colour keys the user chose to ignore


def _name(color):
    if not color:
        return ""
    from script_engine import color_name
    return color_name(color)


def load_project():
    cues.clear()
    ignored.clear()
    try:
        with open(PROJECT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    for item in data.get("sounds", []):
        sid, path = item.get("id"), item.get("sound")
        if not sid or not path:
            continue
        cues[sid] = {"label": item.get("label") or sid, "sound": path, "color": item.get("color"),
                     "aliases": list(item.get("aliases", [])), "phrases": list(item.get("phrases", []))}
        cues[sid]["name"] = _name(cues[sid]["color"])
    ignored.extend(data.get("ignored", []))


def save_project():
    data = {"sounds": [{"id": k, "label": v["label"], "sound": v["sound"], "color": v["color"],
                        "aliases": v["aliases"], "phrases": v["phrases"]} for k, v in cues.items()],
            "ignored": list(ignored)}
    with open(PROJECT_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def add_sounds(paths):
    """Copy sound files into sounds/ and add them. Returns the new sound ids."""
    os.makedirs(SOUND_DIR, exist_ok=True)
    added = []
    for path in paths:
        if not path.lower().endswith(AUDIO_EXT):
            continue
        dest = os.path.join(SOUND_DIR, os.path.basename(path))
        if os.path.abspath(path) != os.path.abspath(dest):
            base, ext = os.path.splitext(dest)
            n = 2
            while os.path.exists(dest):
                dest = f"{base}_{n}{ext}"
                n += 1
            shutil.copy2(path, dest)
        rel = os.path.relpath(dest, BASE_DIR).replace("\\", "/")
        if any(v["sound"] == rel for v in cues.values()):
            continue
        stem = os.path.splitext(os.path.basename(dest))[0]
        sid = base_id = re.sub(r"[^a-z0-9]+", "_", stem.lower()).strip("_") or "sound"
        n = 2
        while sid in cues:
            sid = f"{base_id}_{n}"
            n += 1
        label = re.sub(r"[_\-]+", " ", stem).strip()
        cues[sid] = {"label": label.title() if label.islower() else label, "sound": rel, "color": None,
                     "aliases": [], "phrases": [], "name": ""}
        added.append(sid)
    save_project()
    return added


def remove_sound(sid):
    cues.pop(sid, None)
    save_project()


def set_labels(labels):
    for sid, text in labels.items():
        if sid in cues and text.strip():
            cues[sid]["label"] = text.strip()


def apply_assignments(assign):
    """assign: {colour key: sound id, or None to ignore that colour}. Earlier assignments are kept."""
    mapping = {}
    for sid, v in cues.items():
        for key in [v["color"]] + list(v["aliases"]):
            if key:
                mapping[key] = sid
    for key, sid in assign.items():
        if sid in cues:
            mapping[key] = sid
            if key in ignored:
                ignored.remove(key)
        else:
            mapping.pop(key, None)
            if key not in ignored:
                ignored.append(key)
    for v in cues.values():
        v["color"], v["aliases"] = None, []
    for key, sid in mapping.items():
        v = cues[sid]
        if v["color"] is None:
            v["color"] = key
        else:
            v["aliases"].append(key)
    for v in cues.values():
        v["name"] = _name(v["color"])
    save_project()


load_project()
