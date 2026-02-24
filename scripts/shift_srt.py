#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import re
import sys
from pathlib import Path

TIME_RE = re.compile(r"(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})")


def srt_time_to_ms(t: str) -> int:
    # 00:00:12,345
    h, m, s_ms = t.split(":")
    s, ms = s_ms.split(",")
    return (int(h) * 3600 + int(m) * 60 + int(s)) * 1000 + int(ms)


def ms_to_srt_time(ms: int) -> str:
    if ms < 0:
        ms = 0
    h = ms // 3_600_000
    ms %= 3_600_000
    m = ms // 60_000
    ms %= 60_000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def shift_srt_text(text: str, shift_sec: float) -> str:
    shift_ms = int(round(shift_sec * 1000))

    def repl(match: re.Match) -> str:
        start_str, end_str = match.group(1), match.group(2)
        start_ms = srt_time_to_ms(start_str) + shift_ms
        end_ms = srt_time_to_ms(end_str) + shift_ms

        # 防止结束时间早于开始时间
        if end_ms < start_ms:
            end_ms = start_ms + 200  # 至少 200ms

        return f"{ms_to_srt_time(start_ms)} --> {ms_to_srt_time(end_ms)}"

    return TIME_RE.sub(repl, text)


def main():
    if len(sys.argv) != 4:
        print("Usage: shift_srt.py <input.srt> <output.srt> <shift_sec>", file=sys.stderr)
        print("  shift_sec < 0 : 提前字幕", file=sys.stderr)
        print("  shift_sec > 0 : 延后字幕", file=sys.stderr)
        sys.exit(1)

    in_path = Path(sys.argv[1]).expanduser()
    out_path = Path(sys.argv[2]).expanduser()

    try:
        shift_sec = float(sys.argv[3])
    except ValueError:
        print(f"Invalid shift_sec: {sys.argv[3]}", file=sys.stderr)
        sys.exit(2)

    if not in_path.exists():
        print(f"Input file not found: {in_path}", file=sys.stderr)
        sys.exit(2)

    text = in_path.read_text(encoding="utf-8", errors="ignore")
    new_text = shift_srt_text(text, shift_sec)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(new_text, encoding="utf-8")
    print(f"OK: {out_path}")


if __name__ == "__main__":
    main()
