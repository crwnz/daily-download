"""Free cast voices, two stages (run in GitHub Actions, which can reach the model hub).

  python tools/cast_voices.py design  KEY [KEY ...]   # Qwen3-TTS VoiceDesign: invent each voice from its text description
  python tools/cast_voices.py perform KEY [KEY ...]   # Chatterbox (classic): perform the lines in that voice, with exaggeration

Every voice is synthetic and designed from a written description in voices/cast.json ("voice"),
so no real person's voice is cloned. Stage 1 writes voices/design/<key>.wav (the character saying
its intro, which doubles as the reference clip); stage 2 writes voices/cast/<key>_intro.wav and
<key>_short.wav. The two stages need different `transformers` pins, so they run in separate venvs.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CAST = {k: v for k, v in json.loads((ROOT / "voices" / "cast.json").read_text()).items() if not k.startswith("_")}
DESIGN = ROOT / "voices" / "design"
OUT = ROOT / "voices" / "cast"


def design(keys):
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel
    torch.set_num_threads(max(1, torch.get_num_threads()))
    model = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign", device_map="cpu",
                                          dtype=torch.float32, attn_implementation="sdpa")
    DESIGN.mkdir(parents=True, exist_ok=True)
    for key in keys:
        c = CAST[key]
        if (DESIGN / f"{key}.wav").exists():
            continue
        wavs, sr = model.generate_voice_design(text=c["intro"], language="English", instruct=c["voice"])
        sf.write(DESIGN / f"{key}.wav", wavs[0], sr)
        print("designed", key, flush=True)


def _sentences(text: str) -> list[str]:
    import re
    # classic Chatterbox has no paralinguistic tags: say them as words instead of reading the brackets
    text = re.sub(r"\[laugh\]", "Heh heh.", text, flags=re.I)
    text = re.sub(r"\[gasp\]", "Oh!", text, flags=re.I)
    text = re.sub(r"\[[^\]]+\]", "", text)
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text) if p.strip()]
    out = []
    for p in parts:                      # glue very short bits ("ORDER!") onto the next sentence
        if out and len(out[-1].split()) < 3:
            out[-1] = f"{out[-1]} {p}"
        else:
            out.append(p)
    if len(out) > 1 and len(out[-1].split()) < 3:
        last = out.pop()
        out[-1] = f"{out[-1]} {last}"
    return out


def perform(keys):
    import subprocess
    import torch
    import torchaudio as ta
    from chatterbox.tts import ChatterboxTTS
    OUT.mkdir(parents=True, exist_ok=True)
    tts = ChatterboxTTS.from_pretrained(device="cpu")
    for key in keys:
        c = CAST[key]
        ref = Path(f"/tmp/ref_{key}.wav")      # Chatterbox wants a short reference: the first ~9 s, 24 kHz mono 16-bit
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(DESIGN / f"{key}.wav"), "-t", "9", "-ac", "1",
                        "-ar", "24000", "-sample_fmt", "s16", str(ref)], check=True)
        ex = float(c.get("ex", 0.6))
        cfg = 0.3 if ex >= 0.7 else 0.45          # lower cfg slows the pace a bit when the read is big
        for part in ("intro", "short"):
            pieces = []
            for line in _sentences(c[part]):      # one sentence at a time: steadier on CPU, better timing
                wav = tts.generate(line, audio_prompt_path=str(ref), exaggeration=ex, cfg_weight=cfg)
                pieces += [wav, torch.zeros(1, int(0.16 * tts.sr))]
            ta.save(str(OUT / f"{key}_{part}.wav"), torch.cat(pieces[:-1], dim=1), tts.sr)
            print("performed", key, part, flush=True)


if __name__ == "__main__":
    cmd, keys = sys.argv[1], sys.argv[2:] or list(CAST)
    {"design": design, "perform": perform}[cmd](keys)
