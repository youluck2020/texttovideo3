#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import subprocess


def get_duration_precise(path: str) -> float:
    # stream duration 更稳
    cmd1 = [
        "ffprobe", "-v", "error",
        "-select_streams", "a:0",
        "-show_entries", "stream=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        path
    ]
    try:
        s = subprocess.check_output(cmd1).decode().strip()
        if s:
            return float(s)
    except Exception:
        pass

    cmd2 = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        path
    ]
    s = subprocess.check_output(cmd2).decode().strip()
    return float(s) if s else 0.0


def fmt(t: float) -> str:
    if t < 0:
        t = 0.0
    h = int(t // 3600)
    t %= 3600
    m = int(t // 60)
    s = t % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")


def read_names_list() -> list[str]:
    proj = os.path.expanduser("~/texttovideo3")
    names = []

    names_file = os.path.join(proj, "work/pending/names.txt")
    if os.path.exists(names_file):
        with open(names_file, "r", encoding="utf-8") as f:
            names = [ln.strip() for ln in f.read().splitlines() if ln.strip()]

    if not names:
        names_dir = os.path.join(proj, "inputs/names")
        if os.path.isdir(names_dir):
            for fn in os.listdir(names_dir):
                if fn.lower().endswith(".png"):
                    names.append(os.path.splitext(fn)[0])
            seen = set()
            names = [x for x in names if not (x in seen or seen.add(x))]

    return names


def main():
    if len(sys.argv) != 4:
        print("Usage: python3 scripts/autosrt.py <audio_mp3> <textfile> <out_srt>", file=sys.stderr)
        sys.exit(2)

    audio = sys.argv[1]
    out_srt = sys.argv[3]

    proj = os.path.expanduser("~/texttovideo3")
    tmp_dir = os.path.join(proj, "work/tmp_tts")
    manifest = os.path.join(tmp_dir, "manifest.tsv")

    os.makedirs(os.path.dirname(out_srt), exist_ok=True)

    segments = []  # (text, st, et)

    if os.path.exists(manifest) and os.path.getsize(manifest) > 0:
        with open(manifest, "r", encoding="utf-8") as f:
            lines = [x.strip() for x in f.read().splitlines() if x.strip()]

        blocks = []
        cur = 0.0
        idx = 1

        for line in lines:
            # manifest supports: "fn|text" or "fn\ttext"
            if "|" in line:
                fn, txt = line.split("|", 1)
            elif "\t" in line:
                fn, txt = line.split("\t", 1)
            else:
                continue
            fn = fn.strip()
            txt = txt.strip()
            if not fn or not txt:
                continue

            part_path = os.path.join(tmp_dir, fn)
            if not os.path.exists(part_path):
                continue

            d = get_duration_precise(part_path)
            st, et = cur, cur + d
            segments.append((txt, st, et))
            blocks.append(f"{idx}\n{fmt(st)} --> {fmt(et)}\n{txt}\n")
            cur = et
            idx += 1

        with open(out_srt, "w", encoding="utf-8") as f:
            f.write("\n".join(blocks))

        print("OK:", out_srt)
    else:
        raise RuntimeError("manifest.tsv missing — tts.py must generate it.")

    # name cues
    cues_out = os.path.join(proj, "work/name_cues.tsv")
    names = read_names_list()

    cues = []
    for name in names:
        for (p, st, et) in segments:
            if name in p:
                cues.append((name, st, et))
                break

    with open(cues_out, "w", encoding="utf-8") as f:
        for name, st, et in cues:
            f.write(f"{name}|{st:.2f}|{et:.2f}\n")

    print("OK:", cues_out, "items=", len(cues))


if __name__ == "__main__":
    main()
