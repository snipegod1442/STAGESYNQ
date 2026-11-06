# STAGESYNQ

Speech-triggered sound cues for any play. STAGESYNQ listens to the actors through a microphone, follows
your script, and plays a sound effect when the words you highlighted are spoken. It also has a manual soundboard.

Created by Noel Aramath and Geet Boddu. Emotional support by Christian Omvig.

## How it works
1. In a Word script (.docx, or a PDF export or .txt), **highlight or shade** the last words of each moment where a sound should
   play. Use one colour per sound. Only spoken dialogue triggers cues, not stage directions.
2. Open STAGESYNQ, press **SOUNDS & COLORS**, and **add your sound files** (mp3, wav, ogg, flac).
3. Press **LOAD SCRIPT**. The app lists every colour it found. **Choose which sound each colour plays** (or ignore it).
   If the script has a legend at the top (a line with the sound's name shaded in its colour, after a line "Sound Cue Legend"),
   the choices are filled in for you. Your choices are saved in `project.json` and reused for the next script.
4. Press **START LISTENING**. The script fades in as it is heard, UP NEXT shows the coming cue with a countdown in lines,
   and HEARD shows how close the next cue is to firing.

A different play later? Load the new script; only colours the app has not seen before are asked about.

## Install (Windows)
1. Install Python 3.10+ and ffmpeg. 2. `python -m pip install -r requirements.txt`
3. Run `python check_setup.py`, then `python main.py`.

PDF scripts need `pdfplumber` (included in requirements). Speech recognition uses OpenAI Whisper `tiny.en` (English only).

## Microphone
The app listens to the input device in `mic.txt`; leave it empty to use the default (VB-Audio Virtual Cable "CABLE Output",
for example fed by a phone-mic app). See `MULTI_PHONE.md` for several phones. `python check_setup.py` lists your devices.

## Script format tips
- Scenes are detected from lines like `ACT I, SCENE II`; speakers from lines in capitals (`NARRATOR`).
- Stage directions in [brackets] are shown but never matched.
- The last five words of a highlighted passage are the trigger. Wording that repeats elsewhere only fires near its place.

## Tuning
`heard_log.txt` records what was heard and each cue's score. Matching thresholds (65% near the cue up to 82% far away)
are in `script_engine.py`. Optional Ndot font: put the font file in `fonts/`.

## Files
`main.py` start, `ui.py` interface, `setup_dialog.py` sounds & colours window, `speech_engine.py` mic + Whisper + matching,
`script_engine.py` script parsing and tracking, `cues.py` the saved sound list, `audio_engine.py` playback.

MIT license.
