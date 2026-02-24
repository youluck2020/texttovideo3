#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os, re, sys, subprocess
from pathlib import Path

import torch
import soundfile as sf
from qwen_tts import Qwen3TTSModel

def split_text(text: str, max_chars: int = 80):
    text = (text or "").strip()
    if not text:
        return []
    text = re.sub(r"[ \t]+", " ", text)
    paras = [x.strip() for x in re.split(r"\n+", text) if x.strip()]

    pieces = []
    for para in paras:
        parts = re.split(r"([。！？!?；;])", para)
        buf = ""
        for i in range(0, len(parts), 2):
            seg = parts[i].strip()
            sep = parts[i + 1] if i + 1 < len(parts) else ""
            sent = (seg + sep).strip()
            if not sent:
                continue
            if len(sent) > max_chars:
                if buf:
                    pieces.append(buf); buf = ""
                for j in range(0, len(sent), max_chars):
                    chunk = sent[j:j + max_chars].strip()
                    if chunk:
                        pieces.append(chunk)
                continue
            if not buf:
                buf = sent
            elif len(buf) + 1 + len(sent) <= max_chars:
                buf = buf + " " + sent
            else:
                pieces.append(buf); buf = sent
        if buf:
            pieces.append(buf)
    return [x.strip() for x in pieces if x.strip()]

def run(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"Command failed:\n{' '.join(cmd)}\n\n{p.stdout}")
    return p.stdout

def ffmpeg_wav_to_mp3(wav_path: Path, mp3_path: Path):
    run(["ffmpeg", "-y", "-i", str(wav_path), "-ar", "24000", "-ac", "1", "-b:a", "48k", str(mp3_path)])

def ffmpeg_concat_mp3(parts, out_mp3: Path):
    lst = out_mp3.parent / "concat_list.txt"
    with lst.open("w", encoding="utf-8") as f:
        for p in parts:
            f.write(f"file '{p.resolve()}'\n")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out_mp3)])

def main():
    if len(sys.argv) != 3:
        print("Usage: python3 scripts/tts.py <input_text_file> <output_mp3>", file=sys.stderr)
        sys.exit(2)

    input_txt = Path(sys.argv[1])
    out_mp3 = Path(sys.argv[2])

    root = Path(__file__).resolve().parents[1]
    work = root / "work"
    tmp = work / "tmp_tts"
    tmp.mkdir(parents=True, exist_ok=True)
    out_mp3.parent.mkdir(parents=True, exist_ok=True)

    text = input_txt.read_text(encoding="utf-8").strip()
    max_chars = int(os.getenv("QWEN3_MAX_CHARS", "80"))
    chunks = split_text(text, max_chars=max_chars)

    model_id = os.getenv("QWEN3_MODEL_ID", "Qwen/Qwen3-TTS-12Hz-1.7B-Base")
    ref_audio = os.getenv("QWEN3_REF_AUDIO", str(root / "inputs/ref/ref.wav"))
    ref_text_path = os.getenv("QWEN3_REF_TEXT", str(root / "inputs/ref/ref.txt"))
    language = os.getenv("QWEN3_LANGUAGE", "Chinese")
    dtype = torch.bfloat16 if os.getenv("QWEN3_DTYPE", "fp16").lower() == "bf16" else torch.float16
    attn_impl = os.getenv("QWEN3_ATTN", "sdpa")
    xvec_only = os.getenv("QWEN3_XVEC_ONLY", "1") == "1"

    if not Path(ref_audio).exists():
        raise SystemExit(f"ERROR: ref_audio missing: {ref_audio}")
    if not Path(ref_text_path).exists():
        raise SystemExit(f"ERROR: ref_text missing: {ref_text_path}")
    ref_text = Path(ref_text_path).read_text(encoding="utf-8").strip()
    if len(ref_text) < 5 and not xvec_only:
        raise SystemExit("ERROR: ref_text too short (and XVEC_ONLY=0)")

    model = Qwen3TTSModel.from_pretrained(
        model_id,
        device_map="cuda:0",
        dtype=dtype,
        attn_implementation=attn_impl,
    )

    voice_prompt = model.create_voice_clone_prompt(
        ref_audio=ref_audio,
        ref_text=ref_text,
        x_vector_only_mode=xvec_only,
    )

    manifest = tmp / "manifest.tsv"
    mp3_parts = []

    with manifest.open("w", encoding="utf-8") as mf:
        for i, chunk in enumerate(chunks, 1):
            part_wav = tmp / f"part_{i:03d}.wav"
            part_mp3 = tmp / f"part_{i:03d}.mp3"

            wavs, sr = model.generate_voice_clone(
                text=chunk,
                language=language,
                voice_clone_prompt=voice_prompt,
            )
            sf.write(str(part_wav), wavs[0], sr)
            ffmpeg_wav_to_mp3(part_wav, part_mp3)
            mp3_parts.append(part_mp3)

            mf.write(f"{part_wav.name}\t{chunk}\n")

    ffmpeg_concat_mp3(mp3_parts, out_mp3)
    print(f"OK: {out_mp3}")

if __name__ == "__main__":
    main()
