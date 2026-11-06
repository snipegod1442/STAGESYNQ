# audio_engine.py
# Purpose: Play and stop sound effects. Sounds are decoded once at start-up so a
# cue starts instantly instead of decoding an MP3 at the moment it is needed.

import os
import threading

import soundfile as sf


class AudioEngine:
    def __init__(self):
        self._lock = threading.Lock()
        self._cache = {}          # path -> (float32 samples, sample rate)

    def _load(self, path):
        if path not in self._cache:
            if not os.path.isfile(path):
                raise FileNotFoundError(f"Sound file not found: {path}")
            data, sample_rate = sf.read(path, dtype="float32")
            self._cache[path] = (data, sample_rate)
        return self._cache[path]

    def preload(self, paths):
        """Decode every file now. Returns {path: error message} for any that failed."""
        problems = {}
        for path in paths:
            try:
                self._load(path)
            except Exception as error:      # missing file, unreadable MP3, ...
                problems[path] = str(error)
        return problems

    def play_sound(self, path):
        """Start a sound (replacing any that is playing). Returns its length in seconds."""
        import sounddevice as sd
        data, sample_rate = self._load(path)
        with self._lock:
            sd.stop()
            sd.play(data, sample_rate)
        return len(data) / float(sample_rate)

    def stop_all(self):
        import sounddevice as sd
        with self._lock:
            sd.stop()

    def close(self):
        try:
            self.stop_all()
        except Exception:
            pass
