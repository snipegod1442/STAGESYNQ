# check_setup.py
# Run this before a show:   python check_setup.py
# It checks packages, your sound files, the script, and lists audio inputs.

import importlib
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
sys.path.insert(0, BASE)
bad = 0


def line(ok, text):
    global bad
    print(("  OK    " if ok else "  FAIL  ") + text)
    bad += 0 if ok else 1


print("\nPackages")
for module, pip_name in [("whisper", "openai-whisper"), ("rapidfuzz", "rapidfuzz"), ("sounddevice", "sounddevice"),
                         ("soundfile", "soundfile"), ("numpy", "numpy"), ("customtkinter", "customtkinter"),
                         ("docx", "python-docx")]:
    try:
        importlib.import_module(module)
        line(True, module)
    except Exception as error:
        line(False, f"{module}  ->  python -m pip install {pip_name}   ({error})")

print("\nSound files")
from cues import cues
if not cues:
    print("  (no sounds added yet: open the app and press SOUNDS & COLORS)")
for key, data in cues.items():
    line(os.path.isfile(data["sound"]), f"{data['label']:10s} {data['sound']}")
try:
    from audio_engine import AudioEngine
    problems = AudioEngine().preload([d["sound"] for d in cues.values() if os.path.isfile(d["sound"])])
    for path, message in problems.items():
        line(False, f"could not decode {path}: {message}")
    if not problems:
        line(True, "all present files decode")
except Exception as error:
    line(False, f"audio check: {error}")

print("\nScript")
import glob
paths = [p for p in glob.glob("script/*.docx") + glob.glob("*.docx") if not os.path.basename(p).startswith("~$")]
if not paths:
    line(False, "no .docx found in the script folder")
for path in paths[:1]:
    try:
        from script_engine import ScriptTracker, color_name
        tracker = ScriptTracker(path, cues)
        line(True, f"{os.path.basename(path)}: {len(tracker.dialogue)} spoken lines, {len(tracker.events)} cue passages")
        for key, data in cues.items():
            colour = color_name(tracker.cue_color_keys[key])
            line(tracker.cue_counts[key] > 0, f"{data['label']:10s} {colour:12s} x{tracker.cue_counts[key]}")
        for warning in tracker.warnings:
            print("  NOTE  " + warning)
    except Exception as error:
        line(False, f"script: {error}")

print("\nMicrophone")
try:
    import sounddevice as sd
    from speech_engine import MIC_DEVICE, read_mic_choice
    choice = read_mic_choice()
    print(f"  mic.txt: {choice or '(empty, using the default CABLE Output device)'}")
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            mark = "  <-- MIC_DEVICE" if i == MIC_DEVICE else ""
            print(f"  {i:3d}  {d['name']}  ({sd.query_hostapis(d['hostapi'])['name']}){mark}")
    try:
        import time
        from speech_engine import open_mic
        heard = []
        stream, note = open_mic(lambda block, status: heard.append(float((block ** 2).mean() ** 0.5)))
        time.sleep(1.5)
        stream.stop()
        stream.close()
        line(bool(heard), f"opened {note}")
        if heard:
            print(f"        loudest level in 1.5 s: {max(heard):.4f}  (0.0000 means silence: check the phone-mic app on the phone and the PC)")
    except Exception as error:
        line(False, f"could not open the microphone: {error}\n        Start the phone-mic app, re-run, or put the device name in mic.txt")
except Exception as error:
    line(False, f"microphone check: {error}")

print("\n" + ("Everything looks good." if not bad else f"{bad} problem(s) found above."))
input("\nPress Enter to close...")
