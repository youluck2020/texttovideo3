#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import re
import sys
from pathlib import Path
from difflib import SequenceMatcher

TIME_RE = re.compile(r"^\d{2}:\d{2}:\d{2},\d{3}\s+-->\s+\d{2}:\d{2}:\d{2},\d{3}$")

# 中文句子切分（保留标点）
SENT_SPLIT_RE = re.compile(r'([^。！？!?；;]+[。！？!?；;，,、]*)')

def clean_text(s: str) -> str:
    s = s.strip()
    s = re.sub(r"\s+", "", s)
    return s

def split_article_sentences(text: str):
    text = text.replace("\r\n", "\n")
    # 去掉 PROMPT: 这种行（如果你有写在 article 顶部）
    lines = []
    for line in text.splitlines():
        if line.strip().startswith("PROMPT:"):
            continue
        lines.append(line)
    text = "\n".join(lines).strip()

    # 按中文标点切句
    parts = []
    for m in SENT_SPLIT_RE.finditer(text):
        seg = m.group(1).strip()
        if seg:
            parts.append(seg)

    # 兜底：如果切不出来，就按行
    if not parts:
        parts = [x.strip() for x in text.splitlines() if x.strip()]

    # 合并过短句（避免字幕太碎）
    merged = []
    buf = ""
    for p in parts:
        if not buf:
            buf = p
        else:
            # 太短就合并到上一句
            if len(clean_text(buf)) < 8:
                buf += p
            else:
                merged.append(buf)
                buf = p
    if buf:
        merged.append(buf)

    return [x.strip() for x in merged if x.strip()]

def parse_srt(path: Path):
    text = path.read_text(encoding="utf-8", errors="ignore")
    blocks = re.split(r"\n\s*\n", text.strip(), flags=re.M)
    items = []
    for block in blocks:
        lines = [x.rstrip("\n") for x in block.splitlines()]
        if len(lines) < 2:
            continue
        # 常见结构：index / time / text...
        idx = None
        time_line = None
        text_lines = []

        if lines and lines[0].strip().isdigit():
            idx = lines[0].strip()
            if len(lines) >= 2 and TIME_RE.match(lines[1].strip()):
                time_line = lines[1].strip()
                text_lines = lines[2:]
        elif TIME_RE.match(lines[0].strip()):
            idx = str(len(items) + 1)
            time_line = lines[0].strip()
            text_lines = lines[1:]

        if not time_line:
            continue

        txt = "".join([t.strip() for t in text_lines]).strip()
        items.append({
            "idx": idx or str(len(items)+1),
            "time": time_line,
            "text": txt,
        })
    return items

def srt_duration_ms(time_line: str) -> int:
    a, b = [x.strip() for x in time_line.split("-->")]
    return to_ms(b) - to_ms(a)

def to_ms(t: str) -> int:
    h, m, s_ms = t.split(":")
    s, ms = s_ms.split(",")
    return (int(h)*3600 + int(m)*60 + int(s))*1000 + int(ms)

def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, clean_text(a), clean_text(b)).ratio()

def align_sentences_to_srt(srt_items, article_sents):
    """
    简化但实用的对齐策略：
    - 按顺序推进
    - 对每个字幕段，在“当前位置附近”找最相似的原文句
    - 若字幕段较长，可拼接2句原文
    """
    result_texts = []
    j = 0
    n = len(article_sents)

    for item in srt_items:
        asr_text = item["text"].strip()
        if not asr_text:
            result_texts.append("")
            continue

        # 搜索窗口（防止错位太大）
        start = max(j, 0)
        end = min(n, j + 8)

        best_score = -1.0
        best_take = None
        best_j_next = j

        # 候选1：单句
        for k in range(start, end):
            cand = article_sents[k]
            score = similarity(asr_text, cand)

            # 长度接近加一点分
            len_ratio = min(len(clean_text(asr_text)), len(clean_text(cand))) / max(1, max(len(clean_text(asr_text)), len(clean_text(cand))))
            score += 0.15 * len_ratio

            if score > best_score:
                best_score = score
                best_take = cand
                best_j_next = k + 1

        # 候选2：拼两句（适合一个字幕段覆盖两句原文）
        for k in range(start, min(end, n - 1)):
            cand = article_sents[k] + article_sents[k + 1]
            score = similarity(asr_text, cand)
            len_ratio = min(len(clean_text(asr_text)), len(clean_text(cand))) / max(1, max(len(clean_text(asr_text)), len(clean_text(cand))))
            score += 0.15 * len_ratio
            if score > best_score:
                best_score = score
                best_take = cand
                best_j_next = k + 2

        # 如果相似度太低，退化为按顺序取一句（避免乱跳）
        if best_take is None:
            if j < n:
                best_take = article_sents[j]
                best_j_next = j + 1
            else:
                best_take = asr_text
                best_j_next = j
        elif best_score < 0.25:
            if j < n:
                best_take = article_sents[j]
                best_j_next = j + 1

        result_texts.append(best_take)
        j = best_j_next

    return result_texts

def wrap_text_for_srt(text: str, max_chars: int = 18):
    """
    简单中文换行：按字数切行，避免一行太长
    """
    t = clean_text(text)
    if len(t) <= max_chars:
        return t
    lines = []
    i = 0
    while i < len(t):
        lines.append(t[i:i+max_chars])
        i += max_chars
    return "\n".join(lines)

def write_srt(path: Path, items, texts):
    lines = []
    for i, (item, new_text) in enumerate(zip(items, texts), start=1):
        lines.append(str(i))
        lines.append(item["time"])
        lines.append(wrap_text_for_srt(new_text, max_chars=18))
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")

def main():
    if len(sys.argv) != 4:
        print("Usage: fix_srt_text_from_article.py <input.srt> <article.txt> <output.srt>", file=sys.stderr)
        sys.exit(1)

    srt_in = Path(sys.argv[1]).expanduser()
    article_in = Path(sys.argv[2]).expanduser()
    srt_out = Path(sys.argv[3]).expanduser()

    if not srt_in.exists():
        print(f"Missing SRT: {srt_in}", file=sys.stderr)
        sys.exit(2)
    if not article_in.exists():
        print(f"Missing article: {article_in}", file=sys.stderr)
        sys.exit(2)

    srt_items = parse_srt(srt_in)
    if not srt_items:
        print("No valid subtitle items found.", file=sys.stderr)
        sys.exit(3)

    article_text = article_in.read_text(encoding="utf-8", errors="ignore")
    article_sents = split_article_sentences(article_text)
    if not article_sents:
        print("No valid article sentences found.", file=sys.stderr)
        sys.exit(3)

    fixed_texts = align_sentences_to_srt(srt_items, article_sents)

    srt_out.parent.mkdir(parents=True, exist_ok=True)
    write_srt(srt_out, srt_items, fixed_texts)
    print(f"OK: {srt_out}")
    print(f"[INFO] SRT items: {len(srt_items)}, article sentences: {len(article_sents)}")

if __name__ == "__main__":
    main()