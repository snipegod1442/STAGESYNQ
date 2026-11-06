# speech_engine.py
# Purpose: Listen to the microphone, transcribe speech with Whisper, follow the
# script, and fire cues when their highlighted dialogue is actually spoken.

import os
import threading
import time
from collections import deque

import numpy as np
import sounddevice as sd
from rapidfuzz import fuzz

from cues import cues
from script_engine import threshold_for, normalize, RAMP_END as RAMP_FAR

MODEL_SIZE = "tiny.en"
WINDOW_SECONDS = 3
CHECK_EVERY_SECONDS = 0.5
COOLDOWN_SECONDS = 4            # the same sound will not auto-fire twice inside this
GLOBAL_COOLDOWN_SECONDS = 1.2   # nor any two auto cues this close together
SAMPLE_RATE = 16000
BUFFER_SECONDS = 6
SILENCE_RMS = 0.0008            # below this the window is digital silence: skip Whisper

# Based on this computer's device listing: CABLE Output via Windows WASAPI.
# Change to None to use the Windows default microphone.
MIC_DEVICE = 19


def phrase_score(key, heard):
    """How well the trigger phrase `key` appears inside the heard text (0-100)."""
    if not key or len(heard) < 0.7 * len(key):
        return 0           # too little heard to judge; avoids 'short text fits inside long phrase'
    return fuzz.partial_ratio(key, heard)


TAIL3_EXTRA = 4                 # the 3-word backup key must beat its threshold by a little more


def _score_cues(heard, tracker):
    """Score every cue still waiting to fire. Returns candidate dicts (best margin first)."""
    found = []

    def consider(cue, event, key, distance, nwords, extra=0):
        if not key:
            return
        score = phrase_score(key, heard)
        threshold = min(98.0, threshold_for(distance, nwords) + extra)
        found.append({"cue": cue, "event": event, "score": score, "threshold": threshold,
                      "distance": distance, "margin": score - threshold})

    if tracker is not None:
        for event in tracker.events:
            if event.fired:
                continue
            distance = tracker.distance(event)
            if event.repeats and not (-3 <= distance <= 12):
                continue                 # same words are spoken elsewhere: only trust it near its place
            if distance < 0:
                # The script position says this is already past. The position can be wrong
                # (garbled speech, skipped lines), so it is only treated as "far", never ignored.
                distance = RAMP_FAR
            consider(event.cue, event, event.key, distance, len(event.key.split()))
            if event.key3:
                consider(event.cue, event, event.key3, distance, 3, TAIL3_EXTRA)

    for cue_name, data in cues.items():  # optional extra phrases from cues.py
        for phrase in data.get("phrases", []):
            norm = normalize(phrase)
            consider(cue_name, None, norm, RAMP_FAR, len(norm.split()))
    found.sort(key=lambda c: -c["margin"])
    return found


def find_cue_debug(transcript, tracker=None):
    """Return (match, closest). `match` is the cue to fire (or None); `closest` is the
    best-scoring cue even when it falls short, so the UI can show how close it was."""
    heard = normalize(transcript)
    if len(heard.split()) < 2:
        return None, None
    found = _score_cues(heard, tracker)
    if not found:
        return None, None
    best = found[0]
    return (best if best["margin"] >= 0 else None), best


def find_cue(transcript, tracker=None):
    """Return the best cue the transcript satisfies, or None.

    Result: dict(cue, event, score, threshold, distance).
    Every cue needs a real spoken-phrase match >= its threshold, judged on the last
    five words of its highlighted passage (or, as a backup, the last three). The script
    position only LOWERS the threshold as the actor nears the cue (65 at the cue, 82 when
    far away). It can never fire a cue on its own, and it never blocks one either.
    """
    return find_cue_debug(transcript, tracker)[0]


MIC_NAME_HINT = "CABLE Output"      # used only if MIC_DEVICE cannot be opened


LOG_PATH = "heard_log.txt"       # what Whisper heard and how close each cue came (rewritten each run)


def _log_line(transcript, closest, match):
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            near = (f"{closest['cue']} {closest['score']:.0f}/{closest['threshold']:.0f}"
                    + (f" d={closest['distance']}" if closest["event"] is not None else "")) if closest else "-"
            f.write(f"{time.strftime('%H:%M:%S')}  {'FIRED ' if match else '      '}{near:28s} | {transcript}\n")
    except Exception:
        pass


def _resample_to_16k(block, rate):
    """Convert a mono block recorded at `rate` Hz to 16 kHz for Whisper."""
    if rate == SAMPLE_RATE or len(block) == 0:
        return block
    if rate % SAMPLE_RATE == 0:                       # e.g. 48000 -> 16000: average groups of 3
        factor = rate // SAMPLE_RATE
        usable = len(block) // factor * factor
        return block[:usable].reshape(-1, factor).mean(axis=1).astype("float32")
    n_out = int(len(block) * SAMPLE_RATE / rate)      # e.g. 44100 -> 16000
    return np.interp(np.linspace(0, len(block) - 1, n_out), np.arange(len(block)), block).astype("float32")


MIC_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mic.txt")


def read_mic_choice():
    """The first non-comment line of mic.txt: a device number or part of a device name ('' if unset)."""
    try:
        with open(MIC_FILE, "r", encoding="utf-8-sig") as f:
            for raw in f:
                text = raw.strip()
                if text and not text.startswith("#"):
                    return text
    except OSError:
        pass
    return ""


def _candidate_devices():
    """Devices to try, in order: the choice in mic.txt (if any), then MIC_DEVICE, then MIC_NAME_HINT matches."""
    found = []

    def add(index):
        if index not in found:
            found.append(index)

    try:
        devices = list(enumerate(sd.query_devices()))
    except Exception:
        devices = []
    choice = read_mic_choice()
    if choice.isdigit():
        add(int(choice))
    elif choice:
        for index, info in devices:
            if info["max_input_channels"] > 0 and choice.lower() in info["name"].lower():
                add(index)
    add(MIC_DEVICE)
    for index, info in devices:
        if info["max_input_channels"] > 0 and MIC_NAME_HINT.lower() in info["name"].lower():
            add(index)
    return found[:8]


def open_mic(on_block, on_status=None):
    """Open the microphone, adapting to what Windows accepts.

    Tries, in order, for MIC_DEVICE and then any device whose name contains MIC_NAME_HINT:
      1. 16 kHz mono (what Whisper wants)                   - the original behaviour
      2. 16 kHz with WASAPI automatic conversion
      3. the device's own sample rate, resampled to 16 kHz
    on_block(block16k, status) is called with mono float32 audio at 16 kHz.
    Returns (stream, description). Raises RuntimeError listing every attempt if all fail.
    """
    errors = []
    for device in _candidate_devices():
        try:
            info = sd.query_devices(device)
            native = int(info["default_samplerate"])
            name = info["name"]
        except Exception as error:
            errors.append(f"device {device}: {error}")
            continue
        attempts = [(SAMPLE_RATE, 1, False), (SAMPLE_RATE, 1, True), (native, 1, False), (native, 2, False)]
        for rate, channels, auto in attempts:
            if channels > info["max_input_channels"]:
                continue
            factor = rate // SAMPLE_RATE if rate % SAMPLE_RATE == 0 else 1

            def callback(indata, frames, time_info, status, rate=rate, channels=channels):
                block = indata[:, 0] if channels == 1 else indata.mean(axis=1)
                on_block(_resample_to_16k(block.astype("float32", copy=True), rate), status)

            try:
                kwargs = {"extra_settings": sd.WasapiSettings(auto_convert=True)} if auto else {}
                stream = sd.InputStream(samplerate=rate, channels=channels, dtype="float32",
                                        blocksize=1024 * factor, device=device, callback=callback, **kwargs)
                stream.start()
                note = f"device {device} ({name}) at {rate} Hz" + (", converted to 16 kHz" if rate != SAMPLE_RATE else "")
                return stream, note
            except Exception as error:
                errors.append(f"device {device} @ {rate} Hz x{channels}{' auto-convert' if auto else ''}: {error}")
    raise RuntimeError("Could not open the microphone. Tried: " + " | ".join(errors[-6:]))


class SpeechEngine:
    """Runs the listen -> transcribe -> follow script -> fire cue loop on a thread.

    Callbacks (all called from the worker thread; the UI queues them):
      on_status(text)   on_transcript(text)   on_cue(cue_name, info dict)
      on_position(snapshot dict)   on_state(running bool)   on_mic(state str)
    """

    def __init__(self, on_status, on_transcript, on_cue, on_position=None,
                 on_state=None, on_mic=None, on_near=None):
        self.on_status = on_status
        self.on_transcript = on_transcript
        self.on_cue = on_cue
        self.on_position = on_position or (lambda snap: None)
        self.on_state = on_state or (lambda running: None)
        self.on_mic = on_mic or (lambda state: None)
        self.on_near = on_near or (lambda info: None)

        self.tracker = None
        self.level = 0.0                  # smoothed mic level 0..1, polled by the UI
        self.last_audio_time = 0.0
        self._model = None
        self._stop_event = threading.Event()
        self._thread = None
        self._running_lock = threading.Lock()
        self._running = False
        self._error = False

    @property
    def is_running(self):
        with self._running_lock:
            return self._running

    def start(self):
        if self.is_running:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        self.on_status("Stopping listener...")

    # ------------------------------------------------------------------------

    def _load_model(self):
        if self._model is None:
            try:
                import whisper
            except ImportError:
                raise RuntimeError("Whisper is not installed. Run: python -m pip install openai-whisper")
            self.on_status(f"Loading Whisper {MODEL_SIZE} model (first start only)...")
            self._model = whisper.load_model(MODEL_SIZE)
        return self._model

    def _listen_loop(self):
        with self._running_lock:
            self._running = True
        self.on_state(True)
        self.level = 0.0
        self._error = False
        try:
            open(LOG_PATH, "w", encoding="utf-8").close()
        except Exception:
            pass

        try:
            model = self._load_model()
            if self._stop_event.is_set():
                return
            tracker = self.tracker

            self.on_status("Opening microphone...")
            audio_blocks = deque()
            audio_lock = threading.Lock()
            buffer_samples = SAMPLE_RATE * BUFFER_SECONDS
            buffered_samples = 0

            def audio_callback(block, status):
                nonlocal buffered_samples
                if status:
                    self.on_status(f"Microphone status: {status}")
                if len(block) == 0:
                    return
                rms = float(np.sqrt(np.mean(block ** 2))) if len(block) else 0.0
                self.level = max(rms * 6.0, self.level * 0.85)   # fast attack, slow fall
                self.last_audio_time = time.time()
                with audio_lock:
                    audio_blocks.append(block)
                    buffered_samples += len(block)
                    while buffered_samples > buffer_samples:
                        excess = buffered_samples - buffer_samples
                        if len(audio_blocks[0]) <= excess:
                            removed = audio_blocks.popleft()
                            buffered_samples -= len(removed)
                        else:
                            audio_blocks[0] = audio_blocks[0][excess:]
                            buffered_samples -= excess

            def get_latest_audio(seconds):
                required = int(SAMPLE_RATE * seconds)
                with audio_lock:
                    if buffered_samples < required:
                        return None
                    audio = np.concatenate(list(audio_blocks))
                return audio[-required:].copy()

            last_trigger_time = {}
            last_any_trigger = 0.0

            try:
                stream, mic_note = open_mic(audio_callback)
            except Exception as error:
                self.on_mic("error")
                raise RuntimeError(
                    f"{error}.  Start your phone-mic app first. Then run  python check_setup.py  to see the device list; "
                    "if the number changed, put the device name or number in mic.txt.")

            try:
                self.on_mic("open")
                self.on_status(f"Listening for cues...  ({mic_note})")
                if self._stop_event.wait(WINDOW_SECONDS):
                    return

                while not self._stop_event.is_set():
                    cycle_start = time.time()
                    audio = get_latest_audio(WINDOW_SECONDS)
                    if audio is None:
                        self._stop_event.wait(0.1)
                        continue
                    if float(np.sqrt(np.mean(audio ** 2))) < SILENCE_RMS:
                        self._stop_event.wait(CHECK_EVERY_SECONDS)
                        continue

                    result = model.transcribe(
                        audio, language="en", task="transcribe", fp16=False,
                        verbose=False, temperature=0, beam_size=1,
                        condition_on_previous_text=False, without_timestamps=True)
                    if self._stop_event.is_set():
                        break

                    transcript = result["text"].strip()
                    if transcript:
                        self.on_transcript(transcript)

                    if tracker is not None and transcript:
                        snap = tracker.update(transcript)
                        if snap:
                            self.on_position(snap)

                        heard_norm = normalize(transcript)
                        found = _score_cues(heard_norm, tracker) if len(heard_norm.split()) >= 2 else []
                        closest = found[0] if found else None
                        match = closest if closest is not None and closest["margin"] >= 0 else None
                        upcoming = next((r for r in tracker.upcoming(3) if r["state"] != "missed"), None)
                        if upcoming is not None:     # show how close the cue that is actually NEXT is
                            own = [c for c in found if c["event"] is upcoming["event"]]
                            if own:
                                top = max(own, key=lambda c: c["margin"])
                                self.on_near({"cue": upcoming["event"].cue, "score": int(top["score"]),
                                              "threshold": int(top["threshold"]), "fired": bool(match)})
                        _log_line(transcript, closest, match)
                        if match:
                            now = time.time()
                            name = match["cue"]
                            if (now - last_trigger_time.get(name, 0) >= COOLDOWN_SECONDS
                                    and now - last_any_trigger >= GLOBAL_COOLDOWN_SECONDS):
                                last_trigger_time[name] = last_any_trigger = now
                                event = match["event"]
                                if event is not None:
                                    event.fired = True
                                    self.on_position(tracker.sync_to_event(event))
                                self.on_cue(name, {
                                    "event_id": event.id if event else None,
                                    "text": event.text if event else "",
                                    "score": int(match["score"]),
                                    "threshold": int(match["threshold"]),
                                    "distance": match["distance"]})
                            else:
                                self.on_status(f"Cooldown: {cues[name]['label']}")

                    self._stop_event.wait(max(0.05, CHECK_EVERY_SECONDS - (time.time() - cycle_start)))
            finally:
                stream.stop()
                stream.close()

        except Exception as error:
            self._error = True
            self.on_status(f"ERROR: {error}")
        finally:
            with self._running_lock:
                self._running = False
            self.level = 0.0
            self.on_mic("idle")
            self.on_state(False)
            if not self._error:
                self.on_status("Listener stopped.")
