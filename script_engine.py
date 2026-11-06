# script_engine.py
# Reads the Word script, finds every colour-marked sound cue, separates spoken
# dialogue from stage directions, and follows the performance through the script.
#
# Script content handling:
#   dialogue          -> shown, used for speech tracking
#   speaker names     -> shown, not matched
#   stage directions  -> shown, never matched   ([Enter ...], [Exit ...], etc.)
#   scene headings    -> shown, used as jump points
#   legend / title    -> legend is parsed for colours, never shown as script
#
# A "cue event" is one contiguous coloured passage. Its colour is looked up in the
# legend at the top of the Word file to find which sound it belongs to.

import os
import re
import threading

from rapidfuzz import fuzz

# ---------------------------------------------------------------- colours ---

# Word's fixed highlight palette (w:highlight values) -> display colour.
HIGHLIGHT_HEX = {
    "yellow": "#FFFF00", "green": "#00FF00", "cyan": "#00FFFF", "magenta": "#FF00FF",
    "blue": "#0000FF", "red": "#FF0000", "darkBlue": "#000080", "darkCyan": "#008080",
    "darkGreen": "#008000", "darkMagenta": "#800080", "darkRed": "#800000",
    "darkYellow": "#808000", "darkGray": "#808080", "lightGray": "#C0C0C0",
    "black": "#000000", "white": "#FFFFFF",
}
HIGHLIGHT_NAMES = {
    "yellow": "Yellow", "green": "Bright green", "cyan": "Turquoise", "magenta": "Pink",
    "blue": "Blue", "red": "Red", "darkBlue": "Dark blue", "darkCyan": "Teal",
    "darkGreen": "Green", "darkMagenta": "Violet", "darkRed": "Dark red",
    "darkYellow": "Dark yellow", "darkGray": "Dark gray", "lightGray": "Light gray",
    "black": "Black", "white": "White",
}


def color_hex(key):
    """'hl:yellow' / 'shd:6aa84f' -> '#RRGGBB' (None if unknown)."""
    if not key:
        return None
    kind, _, value = key.partition(":")
    if kind == "hl":
        return HIGHLIGHT_HEX.get(value)
    if kind == "shd" and re.fullmatch(r"[0-9a-f]{6}", value):
        return "#" + value.upper()
    return None


def color_name(key):
    kind, _, value = (key or "").partition(":")
    if kind == "hl":
        return HIGHLIGHT_NAMES.get(value, value)
    return "#" + value.upper() if kind == "shd" else str(key)


# ------------------------------------------------------------ text helpers ---

_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen "
         "fourteen fifteen sixteen seventeen eighteen nineteen").split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _num_words(match):
    n = int(match.group())
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("" if n % 10 == 0 else " " + _ONES[n % 10])
    return match.group()


def normalize(text):
    """Lower-case, spell out small numbers (Whisper writes '40'), strip punctuation."""
    text = (text or "").lower().replace("’", "'").replace("‘", "'")
    text = re.sub(r"[–—\-]", " ", text)
    text = re.sub(r"\b\d{1,2}\b", _num_words, text)
    text = re.sub(r"[^a-z0-9\s']", " ", text)
    return " ".join(text.split())


ACT_RE = re.compile(r"^\s*act\s+[ivxlc\d]+(?:\s*,?\s*scene\s+[ivxlc\d]+)?\s*[.:]?\s*$", re.I)
ENTER_RE = re.compile(r"^\[\s*enter", re.I)
EXIT_RE = re.compile(r"^\[\s*(exit|exeunt)", re.I)
SPEAKER_RE = re.compile(r"^[A-Z][A-Z0-9 ,&.'()\-]*$")


def is_speaker(text):
    t = text.strip()
    return 1 < len(t) <= 40 and bool(SPEAKER_RE.match(t)) and bool(re.search(r"[A-Z]{2}", t))


# ------------------------------------------------------------ docx reading ---

def _color_key_of_run(r_el):
    from docx.oxml.ns import qn
    rpr = r_el.find(qn("w:rPr"))
    if rpr is None:
        return None
    hl = rpr.find(qn("w:highlight"))
    if hl is not None:
        value = hl.get(qn("w:val"))
        if value and value != "none":
            return "hl:" + value
    shd = rpr.find(qn("w:shd"))
    if shd is not None:
        fill = (shd.get(qn("w:fill")) or "").lower()
        if fill and fill not in ("auto", "ffffff"):
            return "shd:" + fill
    return None


def _paragraph_shade(p_el):
    from docx.oxml.ns import qn
    ppr = p_el.find(qn("w:pPr"))
    if ppr is None:
        return None
    shd = ppr.find(qn("w:shd"))
    if shd is None:
        return None
    fill = (shd.get(qn("w:fill")) or "").lower()
    return "shd:" + fill if fill and fill not in ("auto", "ffffff") else None


def _read_docx(path):
    """Return [(text, italic_only, bold_only, [(colour_key, start, end), ...]), ...]."""
    try:
        from docx import Document
        from docx.oxml.ns import qn
        from docx.text.run import Run
    except ImportError:
        raise RuntimeError("Reading .docx needs python-docx:  python -m pip install python-docx")
    doc = Document(path)
    out = []
    for paragraph in doc.paragraphs:
        pieces = []
        for r_el in paragraph._p.xpath(".//w:r"):
            run = Run(r_el, paragraph)
            text = run.text.replace("\n", " ").replace("\t", " ").replace("\r", " ")
            pieces.append((text, _color_key_of_run(r_el), run))
        full = "".join(p[0] for p in pieces)
        spans, pos = [], 0
        for text, key, _run in pieces:
            if key and text:
                if spans and spans[-1][0] == key and not full[spans[-1][2]:pos].strip():
                    spans[-1] = (key, spans[-1][1], pos + len(text))
                else:
                    spans.append((key, pos, pos + len(text)))
            pos += len(text)
        if not spans and full.strip():
            shade = _paragraph_shade(paragraph._p)
            if shade:
                spans = [(shade, 0, len(full))]
        visible = [p[2] for p in pieces if p[0].strip()]
        italic = bool(visible) and all(r.italic for r in visible)
        out.append((full, italic, spans))
    return out


def _read_pdf(path):
    """Read a PDF export of the script (e.g. from Google Docs): text lines plus the colour of any
    filled rectangle behind the words. Returns the same structure as _read_docx."""
    try:
        import pdfplumber
    except ImportError:
        raise RuntimeError("Reading .pdf needs pdfplumber:  python -m pip install pdfplumber")
    out = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            boxes = []
            for r in page.rects:
                col = r.get("non_stroking_color")
                if not r.get("fill") or not col or len(col) != 3:
                    continue
                if r["x1"] - r["x0"] > page.width * 0.9 or all(v > 0.97 for v in col):
                    continue                                          # page background / white
                key = "shd:" + "".join("%02x" % round(v * 255) for v in col)
                boxes.append((r["x0"], r["x1"], r["top"], r["bottom"], key))
            rows = []
            for ch in sorted(page.chars, key=lambda c: ((c["top"] + c["bottom"]) / 2, c["x0"])):
                mid = (ch["top"] + ch["bottom"]) / 2
                if rows and abs(mid - rows[-1][0]) < 4:
                    rows[-1][1].append(ch)
                else:
                    rows.append([mid, [ch]])
            for _mid, chars in rows:
                chars.sort(key=lambda c: c["x0"])
                cells = []
                for ch in chars:
                    cx, cy = (ch["x0"] + ch["x1"]) / 2, (ch["top"] + ch["bottom"]) / 2
                    key = next((b[4] for b in boxes if b[0] - 0.5 <= cx <= b[1] + 0.5 and b[2] - 1 <= cy <= b[3] + 1), None)
                    cells.append((ch["text"].replace("\u00a0", " "), key, "Italic" in ch.get("fontname", "")))
                while cells and not cells[0][0].strip():
                    cells.pop(0)
                while cells and not cells[-1][0].strip():
                    cells.pop()
                if not cells:
                    continue
                text = "".join(c[0] for c in cells)
                spans, start = [], None
                for i, (_t, key, _it) in enumerate(cells + [("", "\0", False)]):
                    if start is not None and (key != cells[start][1] or i == len(cells)):
                        spans.append((cells[start][1], start, i))
                        start = None
                    if start is None and key not in (None, "\0") and i < len(cells):
                        start = i
                spans = [(k, a, b) for k, a, b in spans if text[a:b].strip()]
                visible = [c for c in cells if c[0].strip()]
                out.append((text, bool(visible) and all(c[2] for c in visible), spans))
    return out


def _read_text(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return [(line, False, []) for line in f.read().splitlines()]


# -------------------------------------------------------------- data model ---

class Item:
    """One displayed script line."""
    __slots__ = ("index", "kind", "text", "speaker", "scene", "dlg")

    def __init__(self, index, kind, text, speaker="", scene="", dlg=None):
        self.index, self.kind, self.text = index, kind, text
        self.speaker, self.scene, self.dlg = speaker, scene, dlg


class CueEvent:
    """One colour-marked passage that should fire a sound."""
    def __init__(self, eid, cue, color_key, segs, text, speaker, scene,
                 first_dlg, last_dlg, first_item, last_item):
        self.id, self.cue, self.color_key = eid, cue, color_key
        self.segs = segs                      # [(item_index, col_start, col_end)]
        self.text, self.speaker, self.scene = text, speaker, scene
        self.first_dlg, self.last_dlg = first_dlg, last_dlg
        self.first_item, self.last_item = first_item, last_item
        self.norm = normalize(text)
        words = self.norm.split()
        self.nwords = len(words)
        # Trigger key: the END of the passage (last <=5 words). The sound fires
        # when the actor reaches the end of the marked words, and long passages
        # still fit inside one short listening window.
        self.key = " ".join(words[-5:])
        self.key3 = " ".join(words[-3:]) if len(words) >= 4 else None   # backup: just the final words
        self.fired = False
        self.ends_line = True
        self.repeats = False


# ----------------------------------------------------------- proximity rule ---

MIN_THRESHOLD = 65      # most lenient the match ever gets (cue is immediately due)
FAR_THRESHOLD = 82      # strictness when the script says the cue is far away
RAMP_START = 2          # dialogue lines away: at or below this -> MIN_THRESHOLD
RAMP_END = 30           # dialogue lines away: at or above this -> FAR_THRESHOLD


def threshold_for(distance, nwords):
    """Matching threshold for a cue `distance` dialogue lines ahead.

    Lowers gradually as the actor approaches the cue. Short trigger phrases need
    a stricter match. The threshold never drops below MIN_THRESHOLD, so a spoken
    phrase match is always required: script position alone can never fire a cue.
    """
    if distance <= RAMP_START:
        base = MIN_THRESHOLD
    elif distance >= RAMP_END:
        base = FAR_THRESHOLD
    else:
        base = MIN_THRESHOLD + (FAR_THRESHOLD - MIN_THRESHOLD) * (distance - RAMP_START) / (RAMP_END - RAMP_START)
    if nwords <= 2:
        base += 12
    elif nwords == 3:
        base += 8
    return min(98.0, base)


# ------------------------------------------------------------------ tracker ---

def scan_colors(path, cue_library, ignored=()):
    """Colours used in a script: [{key, hex, name, count, sample, known (sound id), guess (sound id from a legend)}]."""
    ext = os.path.splitext(path)[1].lower()
    raw = {".docx": _read_docx, ".pdf": _read_pdf, ".txt": _read_text}.get(ext)
    if raw is None:
        raise ValueError("Supported script formats are .docx, .pdf and .txt")
    raw = raw(path)
    labels = {normalize(d["label"]): n for n, d in cue_library.items()}
    mapping = {}
    for name, d in cue_library.items():
        for key in [d.get("color")] + list(d.get("aliases", [])):
            if key:
                mapping[key] = name
    found, guess = {}, {}
    for text, _italic, spans in raw:
        norm = normalize(text)
        legend_line = norm == "sound cue legend" or (len(norm) < 40 and any(
            norm == lab or norm.startswith(lab + " ") for lab in labels))
        for key, a, b in spans:
            if legend_line:
                for lab, name in labels.items():
                    if norm == lab or norm.startswith(lab + " "):
                        guess.setdefault(key, name)
                continue
            info = found.setdefault(key, {"count": 0, "sample": ""})
            info["count"] += 1
            if not info["sample"]:
                info["sample"] = " ".join(text[a:b].split())[:60]
    out = []
    for key, info in found.items():
        known = ScriptTracker._resolve_cue(dict(mapping), key)
        out.append({"key": key, "hex": color_hex(key) or "#888888", "name": color_name(key), "count": info["count"],
                    "sample": info["sample"], "known": known, "guess": guess.get(key),
                    "ignored": key in ignored})
    out.sort(key=lambda c: -c["count"])
    return out


class ScriptTracker:
    """Parsed script plus the live 'where are we' state."""

    WORDS_PER_SECOND = 2.5
    ACCEPT = 78            # minimum adjusted score to move the script position
    RESYNC_AFTER = 4       # unmatched listens before searching the whole script
    WINDOW_BACK = 2
    WINDOW_FWD = 40

    def __init__(self, path, cue_library):
        self.path = path
        self.lock = threading.RLock()
        ext = os.path.splitext(path)[1].lower()
        if ext == ".docx":
            raw = _read_docx(path)
        elif ext == ".pdf":
            raw = _read_pdf(path)
        elif ext == ".txt":
            raw = _read_text(path)
        else:
            raise ValueError("Supported script formats are .docx, .pdf and .txt")

        self.cue_library = cue_library
        self.warnings = []
        self.items = []
        self.dialogue = []           # dialogue index -> Item
        self.norm = []               # dialogue index -> normalised text
        self.nwords = []
        self.word_prefix = [0]
        self.events = []
        self.scenes = []             # [(label, item_index)]
        self._parse(raw)
        if not self.dialogue:
            raise ValueError("No dialogue lines were found in the script.")
        self.reset()

    # -- parsing --------------------------------------------------------------

    def _legend(self, raw, first_heading):
        """Colour key -> cue name, from the legend paragraphs before Act I."""
        labels = {normalize(d["label"]): name for name, d in self.cue_library.items()}
        mapping = {}
        for name, d in self.cue_library.items():
            for key in [d.get("color")] + list(d.get("aliases", [])):
                if key:
                    mapping[key] = name
        found = {}
        legend_idx = set()
        for i in range(first_heading):
            text, _italic, spans = raw[i]
            norm = normalize(text)
            if norm == "sound cue legend":
                legend_idx.add(i)
                continue
            name = labels.get(norm)
            if name is None:
                for label_norm, cue_name in sorted(labels.items(), key=lambda kv: -len(kv[0])):
                    if norm.startswith(label_norm + " "):     # e.g. "Magic 2 (whoosh)"
                        name = cue_name
                        break
            if name is not None:
                legend_idx.add(i)
                if spans:
                    found[spans[0][0]] = name
        mapping.update(found)
        return mapping, found, legend_idx

    @staticmethod
    def _resolve_cue(mapping, key):
        """Cue for a Word colour key: exact match, else the closest known colour (slightly different shade)."""
        cue = mapping.get(key)
        if cue is not None:
            return cue
        want = color_hex(key)
        if not want:
            return None
        w = [int(want[i:i + 2], 16) for i in (1, 3, 5)]
        best, best_d = None, 48.0
        for known, name in mapping.items():
            have = color_hex(known)
            if not have:
                continue
            d = sum((a - int(have[i:i + 2], 16)) ** 2 for a, i in zip(w, (1, 3, 5))) ** 0.5
            if d < best_d:
                best, best_d = name, d
        if best is not None:
            mapping[key] = best                      # remember it for the rest of the script
        return best

    def _parse(self, raw):
        first_heading = next((i for i, (t, _, _) in enumerate(raw) if ACT_RE.match(t.strip())), 0)
        mapping, found, legend_idx = self._legend(raw, first_heading)
        self.color_to_cue = mapping
        self.legend_found = found
        # Colour shown for each sound is fixed (cues.py), whatever colours a script happens to use.
        self.cue_colors = {name: color_hex(data.get("color")) or "#888888"
                           for name, data in self.cue_library.items()}
        self.cue_color_keys = {name: next((k for k, v in found.items() if v == name),
                                          self.cue_library[name].get("color")) for name in self.cue_library}
        self.legend_from_document = bool(found)

        speaker, scene = "", ""
        in_bracket, bracket_kind = False, "direction"
        prev_kind = None
        open_event = None            # event still extendable by the next dialogue line
        unmapped = {}

        for i, (text, italic, spans) in enumerate(raw):
            if i in legend_idx:
                continue
            stripped = text.strip()
            if not stripped:
                continue
            idx = len(self.items)

            if in_bracket or stripped.startswith("["):
                if not in_bracket:
                    bracket_kind = "enter" if ENTER_RE.match(stripped) else \
                                   "exit" if EXIT_RE.match(stripped) else "direction"
                in_bracket = "]" not in stripped
                self.items.append(Item(idx, bracket_kind, text, speaker, scene))
                prev_kind, open_event = bracket_kind, None
                continue
            if ACT_RE.match(stripped):
                scene = stripped.rstrip(".:")
                speaker = ""
                self.items.append(Item(idx, "heading", text, "", scene))
                self.scenes.append((scene, idx))
                prev_kind, open_event = "heading", None
                continue
            if i < first_heading:                                   # title block
                self.items.append(Item(idx, "title", text))
                prev_kind = "title"
                continue
            if prev_kind == "heading" and not is_speaker(stripped):  # "Athens. A wood."
                self.items.append(Item(idx, "setting", text, "", scene))
                prev_kind = "setting"
                continue
            if is_speaker(stripped):
                speaker = stripped
                self.items.append(Item(idx, "speaker", text, speaker, scene))
                prev_kind, open_event = "speaker", None
                continue

            # ---- spoken dialogue ----
            norm = normalize(stripped)
            dlg = None
            if norm:
                dlg = len(self.dialogue)
            item = Item(idx, "dialogue", text, speaker, scene, dlg)
            self.items.append(item)
            prev_kind = "dialogue"
            if dlg is None:
                continue
            self.dialogue.append(item)
            self.norm.append(norm)
            self.nwords.append(len(norm.split()))
            self.word_prefix.append(self.word_prefix[-1] + len(norm.split()))

            for key, c0, c1 in spans:
                cue = self._resolve_cue(mapping, key)
                if cue is None or cue not in self.cue_library:
                    unmapped[key] = unmapped.get(key, 0) + 1
                    continue
                span_text = text[c0:c1]
                starts_line = not text[:c0].strip()
                if (open_event is not None and open_event.color_key == key and starts_line
                        and open_event.last_dlg == dlg - 1 and open_event.ends_line):
                    open_event.segs.append((idx, c0, c1))
                    open_event.text += " " + span_text.strip()
                    open_event.last_dlg, open_event.last_item = dlg, idx
                else:
                    open_event = CueEvent(len(self.events), cue, key, [(idx, c0, c1)],
                                          span_text.strip(), speaker, scene, dlg, dlg, idx, idx)
                    self.events.append(open_event)
                open_event.ends_line = not text[c1:].strip()
            if not spans or (open_event is not None and open_event.last_dlg != dlg):
                open_event = None

        full_text = " ".join(self.norm)
        for event in self.events:                      # finalise derived fields
            event.norm = normalize(event.text)
            words = event.norm.split()
            event.nwords = len(words)
            event.key = " ".join(words[-5:])
            event.key3 = " ".join(words[-3:]) if len(words) >= 4 else None
            # Wording that occurs more than once in the script cannot identify a cue on its own.
            if event.key3 and full_text.count(event.key3) > 1:
                event.key3 = None
            event.repeats = full_text.count(event.key) > 1
        self.events = [e for e in self.events if e.nwords]

        for key, count in unmapped.items():
            self.warnings.append(f"{count} passage(s) use colour {color_name(key)} which is not in the legend")
        self.cue_counts = {name: 0 for name in self.cue_library}
        for event in self.events:
            self.cue_counts[event.cue] += 1
        for name, count in self.cue_counts.items():
            if count == 0:
                self.warnings.append(
                    f"No highlighted passages found for {self.cue_library[name]['label']} - manual button only")

    # -- state ----------------------------------------------------------------

    def reset(self):
        with self.lock:
            self.position = -1             # dialogue index of the last line heard
            self.progress_item = -1        # every item up to here counts as reached
            self.current_item = None       # dialogue item to highlight as "now"
            self.misses = 0
            for event in self.events:
                event.fired = False

    def snapshot(self):
        with self.lock:
            item = self.dialogue[self.position] if self.position >= 0 else None
            return {"position": self.position, "total": len(self.dialogue),
                    "progress_item": self.progress_item, "current_item": self.current_item,
                    "scene": item.scene if item else "", "speaker": item.speaker if item else ""}

    def _unfire_after(self, position):
        for event in self.events:
            if event.first_dlg > position:
                event.fired = False

    def jump_to_item(self, item_index):
        """Operator jump: the chosen item is the NEXT thing about to be spoken."""
        with self.lock:
            item_index = max(0, min(item_index, len(self.items) - 1))
            self.position = sum(1 for d in self.dialogue if d.index < item_index) - 1
            self.progress_item = item_index - 1
            self.current_item = None
            self.misses = 0
            self._unfire_after(self.position)
            return self.snapshot()

    def sync_to_event(self, event):
        with self.lock:
            if event.last_dlg > self.position:
                self.position = event.last_dlg
                self.progress_item = max(self.progress_item, event.last_item)
                self.current_item = event.last_item
            return self.snapshot()

    def update(self, transcript):
        """Advance through the dialogue from what was just heard. Returns a snapshot
        if the script position changed, otherwise None."""
        heard = normalize(transcript)
        words = heard.split()
        if len(words) < 3:
            return None
        tail = " ".join(words[-5:]) if len(words) >= 5 else None
        with self.lock:
            pos, n = self.position, len(self.dialogue)
            wide = self.misses >= self.RESYNC_AFTER
            lo, hi = (0, n) if wide else (max(0, pos - self.WINDOW_BACK), min(n, pos + 1 + self.WINDOW_FWD))
            best_i, best_rank, best_raw = None, 0, 0
            for i in range(lo, hi):
                if self.nwords[i] < 3:
                    continue
                line = self.norm[i]
                score = fuzz.partial_ratio(line, heard) if len(heard) >= 0.5 * len(line) else 0
                if tail and len(line) >= 0.8 * len(tail):
                    score = max(score, fuzz.partial_ratio(tail, line) - 4)
                d = i - pos
                if wide:
                    if self.nwords[i] < 3 or len(words) < 5:
                        continue
                    penalty = 0 if score >= 88 else 100
                elif d < 0:
                    penalty = 4 * -d
                elif d <= 8:
                    penalty = 0
                else:
                    penalty = min(25, 0.7 * (d - 8))
                rank = score - penalty
                if rank >= best_rank:
                    best_i, best_rank, best_raw = i, rank, score
            if best_i is None or best_rank < self.ACCEPT:
                if len(words) >= 5:
                    self.misses += 1
                return None
            self.misses = 0
            if best_i == pos or (best_i < pos and not wide):
                return None
            backwards = best_i < pos
            self.position = best_i
            self.progress_item = self.dialogue[best_i].index
            self.current_item = self.dialogue[best_i].index
            if backwards:
                self._unfire_after(best_i)
            return self.snapshot()

    # -- cue proximity ----------------------------------------------------------

    def distance(self, event):
        """Dialogue lines until the cue's passage begins (0 = being spoken now,
        negative = already past)."""
        with self.lock:
            pos = self.position
            if pos < event.first_dlg:
                return event.first_dlg - pos
            if pos <= event.last_dlg:
                return 0
            return event.last_dlg - pos

    def seconds_until(self, event):
        with self.lock:
            start = max(self.position + 1, 0)
            words = max(0, self.word_prefix[event.first_dlg] - self.word_prefix[min(start, event.first_dlg)])
            return words / self.WORDS_PER_SECOND

    def event_state(self, event):
        """'reached' | 'now' | 'future'"""
        with self.lock:
            if self.position >= event.last_dlg:
                return "reached"
            if self.position >= event.first_dlg:
                return "now"
            return "future"

    def context_score(self, event):
        """How much the script position has relaxed this cue's threshold (0..20)."""
        return round(FAR_THRESHOLD - threshold_for(self.distance(event), event.nwords), 1)

    def upcoming(self, count=4, missed_window=3):
        """Next unfired cues, plus any cue that just passed without firing."""
        with self.lock:
            rows = []
            for event in self.events:
                if event.fired:
                    continue
                d = self.distance(event)
                if -missed_window <= d < 0:
                    rows.append({"event": event, "state": "missed", "lines": d, "seconds": 0})
                elif d >= 0:
                    rows.append({"event": event, "state": "now" if d == 0 else "future", "lines": d,
                                 "seconds": self.seconds_until(event)})
            rows.sort(key=lambda r: (r["state"] != "missed", r["lines"]))
            return rows[:count]
