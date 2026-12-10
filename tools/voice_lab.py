"""Voice lab: audition the character cast (runs in GitHub Actions, which can reach the model hub).

  python tools/voice_lab.py refs    # Kokoro: a ~10 s reference clip per character (synthetic voices)
  python tools/voice_lab.py speak   # Chatterbox: perform test lines in each voice, Turbo (tags) and classic (exaggeration)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CAST = json.loads((ROOT / "voices" / "cast.json").read_text())
OUT = ROOT / "voices" / "lab"
REF = ROOT / "voices" / "refs"

LINES = {
    "ava": "Okay, real talk. [chuckle] If a text says you owe a toll and you don't even remember the road? That's your first red flag.",
    "max": "Phil. I don't own a car. [sigh] I own a bicycle and a deep distrust of links.",
    "phil": "Hiii! [laugh] This is your totally real toll agency. You owe a teeny tiny fee, so click this link right now, quick quick quick!",
    "reggie": "Ahem. [cough] It is I, a prince of enormous fortune. Kindly wire me a small processing fee, and the gold is yours, old sport.",
    "nana": "Oh, sweetie. [laugh] Gift cards? For the IRS? I wasn't born yesterday, I was born a very long time ago.",
    "hype": "This week... on Don't Click That... [gasp] the text message that wants your bank details!",
}


def refs():
    import numpy as np
    import soundfile as sf
    from kokoro import KPipeline
    REF.mkdir(parents=True, exist_ok=True)
    pipes = {}
    for key, c in CAST.items():
        if key.startswith("_"):
            continue
        lang = "b" if c["base"].startswith("b") else "a"
        pipes.setdefault(lang, KPipeline(lang_code=lang))
        audio = [a for _, _, a in pipes[lang](c["ref_line"], voice=c["base"], speed=1.0)]
        sf.write(REF / f"{key}.wav", np.concatenate(audio), 24000)
        print("ref", key, flush=True)


def speak():
    import torchaudio as ta
    from chatterbox.tts import ChatterboxTTS
    from chatterbox.tts_turbo import ChatterboxTurboTTS
    OUT.mkdir(parents=True, exist_ok=True)
    turbo = ChatterboxTurboTTS.from_pretrained(device="cpu")
    classic = ChatterboxTTS.from_pretrained(device="cpu")
    for key, line in LINES.items():
        ref = str(REF / f"{key}.wav")
        wav = turbo.generate(line, audio_prompt_path=ref, temperature=0.85)
        ta.save(str(OUT / f"{key}_turbo.wav"), wav, turbo.sr)
        plain = " ".join(w for w in line.split() if not w.startswith("["))
        for ex in (0.5, 0.85):
            wav = classic.generate(plain, audio_prompt_path=ref, exaggeration=ex, cfg_weight=0.35 if ex > 0.6 else 0.5)
            ta.save(str(OUT / f"{key}_classic_ex{int(ex * 100)}.wav"), wav, classic.sr)
        print("spoke", key, flush=True)


if __name__ == "__main__":
    {"refs": refs, "speak": speak}[sys.argv[1]]()
