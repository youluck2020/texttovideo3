#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

TIME_RE = re.compile(r"(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})")


@dataclass
class TimeSpan:
    start_ms: int
    end_ms: int
    line_index: int


def srt_time_to_ms(t: str) -> int:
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


def parse_all_times(text: str) -> List[TimeSpan]:
    spans: List[TimeSpan] = []
    for i, line in enumerate(text.splitlines()):
        m = TIME_RE.search(line)
        if not m:
            continue
        start_ms = srt_time_to_ms(m.group(1))
        end_ms = srt_time_to_ms(m.group(2))
        spans.append(TimeSpan(start_ms=start_ms, end_ms=end_ms, line_index=i))
    return spans


def build_linear_warp(spans: List[TimeSpan], shift_start_sec: float, shift_end_sec: float):
    """
    返回一个函数 warp(ms) -> new_ms
    在首条字幕开始时间到末条字幕结束时间范围内，偏移从 shift_start 线性变化到 shift_end。
    """
    if not spans:
        raise ValueError("No subtitle time spans found.")

    t0 = spans[0].start_ms
    t1 = spans[-1].end_ms

    # 防止全是同一时间（极端情况）
    if t1 <= t0:
        t1 = t0 + 1

    shift0_ms = int(round(shift_start_sec * 1000))
    shift1_ms = int(round(shift_end_sec * 1000))

    def warp(ms: int) -> int:
        if ms <= t0:
            shift_ms = shift0_ms
        elif ms >= t1:
            shift_ms = shift1_ms
        else:
            ratio = (ms - t0) / (t1 - t0)
            shift_ms = int(round(shift0_ms + (shift1_ms - shift0_ms) * ratio))
        return ms + shift_ms

    return warp


def warp_srt_text(text: str, shift_start_sec: float, shift_end_sec: float) -> str:
    spans = parse_all_times(text)
    warp_fn = build_linear_warp(spans, shift_start_sec, shift_end_sec)

    def repl(match: re.Match) -> str:
        start_str, end_str = match.group(1), match.group(2)
        start_ms = srt_time_to_ms(start_str)
        end_ms = srt_time_to_ms(end_str)

        new_start = warp_fn(start_ms)
        new_end = warp_fn(end_ms)

        # 保证结束时间在开始时间之后
        if new_end <= new_start:
            new_end = new_start + max(200, end_ms - start_ms)

        return f"{ms_to_srt_time(new_start)} --> {ms_to_srt_time(new_end)}"

    return TIME_RE.sub(repl, text)


def main():
    if len(sys.argv) != 5:
        print("Usage: warp_srt.py <input.srt> <output.srt> <shift_start_sec> <shift_end_sec>", file=sys.stderr)
        print("  示例: warp_srt.py in.srt out.srt -2.0 -3.2", file=sys.stderr)
        print("  含义: 开头提前2.0秒，结尾提前3.2秒，中间线性过渡", file=sys.stderr)
        sys.exit(1)

    in_path = Path(sys.argv[1]).expanduser()
    out_path = Path(sys.argv[2]).expanduser()

    try:
        shift_start_sec = float(sys.argv[3])
        shift_end_sec = float(sys.argv[4])
    except ValueError:
        print("shift_start_sec / shift_end_sec 必须是数字", file=sys.stderr)
        sys.exit(2)

    if not in_path.exists():
        print(f"Input file not found: {in_path}", file=sys.stderr)
        sys.exit(2)

    text = in_path.read_text(encoding="utf-8", errors="ignore")
    new_text = warp_srt_text(text, shift_start_sec, shift_end_sec)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(new_text, encoding="utf-8")
    print(f"OK: {out_path}")


if __name__ == "__main__":
    main()
