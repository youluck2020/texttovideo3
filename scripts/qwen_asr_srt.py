#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys, re, subprocess, glob

def fmt(t: float) -> str:
    if t < 0: t = 0.0
    ms = int(round(t * 1000))
    h = ms // 3600000; ms %= 3600000
    m = ms // 60000;   ms %= 60000
    s = ms // 1000;    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def audio_duration(path: str) -> float:
    s = subprocess.check_output([
        "ffprobe","-v","error","-show_entries","format=duration",
        "-of","default=nw=1:nk=1", path
    ]).decode().strip()
    return float(s) if s else 0.0

def split_text_cn(text: str, max_chars: int = 22):
    text = (text or "").strip()
    if not text:
        return []
    text = re.sub(r"\s+", "", text)

    parts = re.split(r"([。！？；…])", text)
    sents = []
    buf = ""
    for i in range(0, len(parts), 2):
        seg = parts[i]
        sep = parts[i+1] if i+1 < len(parts) else ""
        piece = (seg + sep).strip()
        if not piece:
            continue
        buf += piece
        if sep:
            sents.append(buf)
            buf = ""
        while len(buf) > max_chars:
            sents.append(buf[:max_chars])
            buf = buf[max_chars:]
    if buf:
        sents.append(buf)

    chunks = []
    for s in sents:
        if len(s) <= max_chars:
            chunks.append(s)
            continue
        sub = re.split(r"([，、])", s)
        b = ""
        for j in range(0, len(sub), 2):
            seg = sub[j]
            sep = sub[j+1] if j+1 < len(sub) else ""
            piece = (seg + sep).strip()
            if not piece:
                continue
            if len(b) + len(piece) <= max_chars:
                b += piece
            else:
                if b:
                    chunks.append(b)
                b = piece
        if b:
            chunks.append(b)

    return [c.strip() for c in chunks if c.strip()]

def allocate_times(chunks, total_dur: float, min_dur=1.0, max_dur=5.0):
    if not chunks:
        return []
    n = len(chunks)
    if total_dur <= 0:
        total_dur = max(10.0, n * 2.0)

    weights = []
    for c in chunks:
        w = len(c)
        if c.endswith(("。","！","？","；","…")):
            w += 6
        elif c.endswith(("，","、")):
            w += 2
        weights.append(max(1, w))

    wsum = sum(weights)
    raw = [total_dur * w / wsum for w in weights]

    raw = [min(max_dur, max(min_dur, x)) for x in raw]
    sraw = sum(raw)
    if sraw > 0:
        scale = total_dur / sraw
        raw = [x * scale for x in raw]

    items = []
    cur = 0.0
    for c, d in zip(chunks, raw):
        st = cur
        et = cur + d
        items.append((st, et, c))
        cur = et

    st, _, c = items[-1]
    items[-1] = (st, total_dur, c)
    return items

# ---------- name correction ----------
def edit_dist(a,b):
    n,m=len(a),len(b)
    dp=list(range(m+1))
    for i in range(1,n+1):
        prev, dp[0] = dp[0], i
        for j in range(1,m+1):
            cur = dp[j]
            cost = 0 if a[i-1]==b[j-1] else 1
            dp[j] = min(dp[j]+1, dp[j-1]+1, prev+cost)
            prev = cur
    return dp[m]

def load_names_from_png() -> list[str]:
    names_dir = os.path.expanduser("~/texttovideo3/inputs/names")
    names=[]
    for fp in glob.glob(os.path.join(names_dir, "*.png")):
        base=os.path.basename(fp)
        if ":" in base:
            continue
        names.append(os.path.splitext(base)[0])
    names=[n for n in names if 2 <= len(n) <= 5]
    names.sort(key=len, reverse=True)
    return names

def correct_names(text: str, names: list[str]) -> tuple[str, list[tuple[str,str]]]:
    """
    安全纠错策略：
    - 只纠正 3~4 字名字（避免 2 字词误伤）
    - 只在“同长度子串”上纠错
    - 必须：首字相同 且 末字相同（通常只中间字错）
    - 编辑距离 <= 1
    - 逐位置替换（不做全局 replace）
    """
    fixes=[]
    if not names or not text:
        return text, fixes

    # 只保留 3~4 字人名
    names = [n for n in names if 3 <= len(n) <= 4]

    i = 0
    out = []
    while i < len(text):
        replaced = False
        for nm in names:
            L = len(nm)
            if i + L > len(text):
                continue
            sub = text[i:i+L]
            if sub == nm:
                continue
            # 首尾必须相同
            if sub and (sub[0] == nm[0]) and (sub[-1] == nm[-1]):
                if edit_dist(sub, nm) <= 1:
                    out.append(nm)
                    fixes.append((sub, nm))
                    i += L
                    replaced = True
                    break
        if not replaced:
            out.append(text[i])
            i += 1

    return "".join(out), fixes
# -----------------------------------

def main():
    if len(sys.argv) != 3:
        print("Usage: python3 qwen_asr_srt.py <audio> <out_srt>", file=sys.stderr)
        sys.exit(2)

    audio = sys.argv[1]
    out_srt = sys.argv[2]

    asr_model = os.getenv("QWEN_ASR_MODEL", "Qwen/Qwen3-ASR-0.6B")
    aligner   = os.getenv("QWEN_ALIGNER_MODEL", "Qwen/Qwen3-ForcedAligner-0.6B")
    lang      = os.getenv("QWEN_ASR_LANG", "Chinese")
    max_chars = int(os.getenv("ASR_SRT_MAX_CHARS", "22"))

    import torch
    from qwen_asr import Qwen3ASRModel

    dtype = torch.bfloat16 if os.getenv("QWEN_ASR_DTYPE","bf16").lower()=="bf16" else torch.float16
    model = Qwen3ASRModel.from_pretrained(
        asr_model,
        dtype=dtype,
        device_map="cuda:0",
        forced_aligner=aligner,
        forced_aligner_kwargs=dict(dtype=dtype, device_map="cuda:0"),
    )

    r = model.transcribe(audio=audio, language=lang, return_time_stamps=False)[0]
    text = (getattr(r, "text", "") or "").strip()
    if len(text) < 5:
        raise SystemExit("ERROR: ASR text too short")

    names = load_names_from_png()
    text2, fixes = correct_names(text, names)
    if fixes:
        # 只打印前10条，避免刷屏
        for a,b in fixes[:10]:
            print(f"INFO: name_fix {a} -> {b}", file=sys.stderr)

    dur = audio_duration(audio)
    chunks = split_text_cn(text2, max_chars=max_chars)
    items = allocate_times(chunks, dur)

    os.makedirs(os.path.dirname(out_srt), exist_ok=True)
    with open(out_srt, "w", encoding="utf-8") as f:
        for i,(st,et,txt) in enumerate(items, 1):
            f.write(f"{i}\n{fmt(st)} --> {fmt(et)}\n{txt}\n\n")

    print("OK:", out_srt, "items=", len(items), "dur=", dur)

if __name__ == "__main__":
    main()
