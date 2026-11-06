# Using more than one phone as a microphone

MicYou (like most phone-mic apps) connects one phone per app. To use several phones, each phone's audio
goes to its own input on a free mixer, and the mixer sends ONE combined signal to this app.
This uses Voicemeeter Banana (free, VB-Audio). I have not been able to test it on your machine, so
try it before a show. Steps 1-5 are the setup, step 6 is the only change in this app.

## What you need
- Voicemeeter **Banana** (vb-audio.com/Voicemeeter/banana.htm). The plain "Voicemeeter" is too small
  (one virtual input); Banana has two (Voicemeeter Input and Voicemeeter AUX Input); Potato has more.
- One phone-mic program per phone, each able to choose which PC output it plays to. Two copies of the
  same app on one PC often cannot run at once, so check that yours can, or use two different apps.
- Install Voicemeeter and restart Windows once.

## Setup
1. Phone A's mic app: set its PC output to **Voicemeeter Input**.
2. Phone B's mic app: set its PC output to **Voicemeeter AUX Input**.
3. Open Voicemeeter Banana. On the two virtual strips on the right ("Voicemeeter VAIO" and
   "Voicemeeter AUX"), switch **B1** on and **A1** off. B1 is the combined output for this app;
   A1 is your speakers, and you do not want the mics playing through them.
4. Speak into each phone. Both strips' meters should move. Lower a strip's fader if one phone is much
   louder than the other.
5. Leave Windows' default playback device on your normal speakers. If the default were a Voicemeeter
   input, the app's sound effects would feed back into the mics and could trigger cues.
6. In this app's folder, open **mic.txt**, delete the `#` in front of `Voicemeeter Out B1`, and save.
   Run `python check_setup.py`: the microphone section should say it opened the Voicemeeter device and
   show a level above 0.0000 while someone talks.

To go back to the single-phone setup, put the `#` back in mic.txt.

## Tips
- Two or three phones near the actors work better than many spread around: more open mics add room echo
  and overlapping voices, which makes Whisper tiny less accurate.
- Windows lists the same device under several names (MME, DirectSound, WASAPI). The app tries each match
  in turn, so a partial name like `Voicemeeter Out B1` is enough.
- If the app says it cannot open the microphone, close anything else using Voicemeeter Out B1 and retry.
