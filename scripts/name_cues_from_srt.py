#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import re, sys
from pathlib import Path

def parse_ts(s: str) -> float:
    h,m,rest = s.split(":")
    sec, ms = rest.split(",")
    return int(h)*3600 + int(m)*60 + int(sec) + int(ms)/1000.0

def read_srt(path: Path):
    txt = path.read_text(encoding="utf-8", errors="ignore")
    blocks = re.split(r"\n\s*\n", txt.strip(), flags=re.M)
    for b in blocks:
        lines = [x.strip() for x in b.splitlines() if x.strip()]
        if len(lines) < 3:
            continue
        m = re.match(r"(\d\d:\d\d:\d\d,\d\d\d)\s*-->\s*(\d\d:\d\d:\d\d,\d\d\d)", lines[1])
        if not m:
            continue
        st = parse_ts(m.group(1))
        et = parse_ts(m.group(2))
        content = "".join(lines[2:])
        yield st, et, content

def main():
    if len(sys.argv) != 4:
        print("Usage: name_cues_from_srt.py <srt> <names_dir> <out_tsv>", file=sys.stderr)
        sys.exit(2)

    srt = Path(sys.argv[1])
    names_dir = Path(sys.argv[2])
    out = Path(sys.argv[3])

    names = []
    for p in names_dir.glob("*.png"):
        if ":" in p.name:
            continue
        names.append(p.stem)
    names.sort(key=len, reverse=True)

    events = []
    for st, et, content in read_srt(srt):
        hits = []
        for nm in names:
            i = content.find(nm)
            if i >= 0:
                hits.append((i, nm))
        if not hits:
            continue
        hits.sort(key=lambda x: x[0])
        for k,(_,nm) in enumerate(hits):
            events.append((st + k*0.001, nm))

    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for t,nm in events:
            f.write(f"{nm}|{t:.3f}\n")
    print("OK:", out, "items=", len(events))

if __name__ == "__main__":
    main()
