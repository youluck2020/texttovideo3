#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import sys
from pathlib import Path
from faster_whisper import WhisperModel

def fmt_srt_time(seconds: float) -> str:
    if seconds < 0:
        seconds = 0.0
    ms = int(round(seconds * 1000))
    h = ms // 3600000
    ms %= 3600000
    m = ms // 60000
    ms %= 60000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def write_srt(segments, out_path: Path):
    lines = []
    idx = 1
    for seg in segments:
        text = (seg.text or "").strip()
        if not text:
            continue
        start = float(seg.start or 0.0)
        end = float(seg.end or start + 0.2)
        if end <= start:
            end = start + 0.2

        lines.append(str(idx))
        lines.append(f"{fmt_srt_time(start)} --> {fmt_srt_time(end)}")
        lines.append(text)
        lines.append("")
        idx += 1

    out_path.write_text("\n".join(lines), encoding="utf-8")

def main():
    if len(sys.argv) != 3:
        print("Usage: whisper_srt.py <input_audio> <output_srt>", file=sys.stderr)
        sys.exit(1)

    audio_path = Path(sys.argv[1]).expanduser()
    out_srt = Path(sys.argv[2]).expanduser()

    if not audio_path.exists():
        print(f"Audio not found: {audio_path}", file=sys.stderr)
        sys.exit(2)

    # 可通过环境变量调整
    model_name = "large-v3"   # tiny/base/small/medium/large-v3
    device = "cuda"          # 有GPU可改成 "cuda"
    compute_type = "float16"   # CPU推荐 int8；GPU可试 float16

    print(f"[INFO] Loading faster-whisper model: {model_name} ({device}, {compute_type})")
    model = WhisperModel(model_name, device=device, compute_type=compute_type)

    print(f"[INFO] Transcribing: {audio_path}")
    segments, info = model.transcribe(
        str(audio_path),
        language="zh",
        vad_filter=True,               # 开启VAD，时间通常更稳
        vad_parameters=dict(min_silence_duration_ms=300),
        beam_size=5,
        condition_on_previous_text=False
    )

    seg_list = list(segments)
    print(f"[INFO] Segments: {len(seg_list)}")
    out_srt.parent.mkdir(parents=True, exist_ok=True)
    write_srt(seg_list, out_srt)
    print(f"[OK] wrote: {out_srt}")

if __name__ == "__main__":
    main()
