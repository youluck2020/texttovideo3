import sys
import re
import argparse
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import List, Tuple


# =========================
# 文本清洗 / 预处理
# =========================

CJK_PUNCT = "，。！？；：、（）《》【】“”‘’…—,.!?;:()[]<>\"' "


def strip_prompt_header(text: str) -> str:
    """
    支持 article.txt 里的格式：
    PROMPT: xxxxx
    ---
    正文...
    """
    if '---' in text:
        return text.split('---', 1)[1].strip()
    return text.strip()


def normalize_spaces(text: str) -> str:
    return re.sub(r'\s+', ' ', text).strip()


def normalize_for_match(text: str) -> str:
    """
    用于匹配的归一化文本：
    - 去空白
    - 保留中文/英文/数字
    - 去掉常见标点（ASR 常常没标点，原文有标点）
    """
    t = re.sub(r'\s+', '', text)
    t = re.sub(r'[，。！？；：、（）《》【】“”‘’…—,.!?;:()\[\]<>\"\'`~\-_/\\|]+', '', t)
    return t


def load_original_text(file_path: str) -> str:
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            raw = f.read()
        raw = strip_prompt_header(raw)
        raw = normalize_spaces(raw)
        return raw
    except FileNotFoundError:
        print(f"错误：未找到原文文件 {file_path}")
        sys.exit(1)
    except Exception as e:
        print(f"加载原文出错：{e}")
        sys.exit(1)


# =========================
# SRT 解析 / 生成
# =========================

@dataclass
class SRTSegment:
    index: int
    time_line: str
    text: str


def parse_srt(srt_path: str) -> List[SRTSegment]:
    """
    稳健解析 SRT：
    - 兼容 \r\n
    - 容忍轻微格式不规范
    - 保留原时间轴，不做任何改动
    """
    try:
        with open(srt_path, 'r', encoding='utf-8') as f:
            content = f.read().replace('\r\n', '\n').strip()

        blocks = re.split(r'\n\s*\n', content)
        segments: List[SRTSegment] = []

        for blk in blocks:
            lines = [x.strip() for x in blk.split('\n') if x.strip()]
            if len(lines) < 2:
                continue

            # 标准：序号 / 时间 / 文本...
            if re.match(r'^\d+$', lines[0]):
                idx = int(lines[0])
                if len(lines) < 3:
                    # 没文本也保留
                    time_line = lines[1]
                    text = ""
                else:
                    time_line = lines[1]
                    text = normalize_spaces(' '.join(lines[2:]))
            else:
                # 容错：没有序号
                idx = len(segments) + 1
                time_line = lines[0]
                text = normalize_spaces(' '.join(lines[1:]))

            segments.append(SRTSegment(index=idx, time_line=time_line, text=text))

        return segments

    except FileNotFoundError:
        print(f"错误：未找到SRT文件 {srt_path}")
        sys.exit(1)
    except Exception as e:
        print(f"解析SRT出错：{e}")
        sys.exit(1)


def write_srt(segments: List[SRTSegment], output_path: str) -> None:
    try:
        with open(output_path, 'w', encoding='utf-8') as f:
            for i, seg in enumerate(segments, start=1):
                f.write(f"{i}\n")
                f.write(f"{seg.time_line}\n")
                f.write(f"{seg.text}\n")
                if i != len(segments):
                    f.write("\n")
        print(f"✅ 校字后的 SRT 已保存：{output_path}")
    except Exception as e:
        print(f"写入SRT出错：{e}")
        sys.exit(1)


# =========================
# 核心：按原文顺序“纠字”，不改时间轴
# =========================

@dataclass
class MatchSpan:
    start: int
    end: int
    score: float


def build_norm_mapping(original_text: str) -> Tuple[str, List[int]]:
    """
    构建：
    - norm_text: 去标点/去空白后的原文（用于匹配）
    - norm_to_raw: norm_text 每个字符对应 original_text 中的原始下标
    """
    norm_chars = []
    norm_to_raw = []

    for i, ch in enumerate(original_text):
        if ch.isspace():
            continue
        if re.match(r'[，。！？；：、（）《》【】“”‘’…—,.!?;:()\[\]<>\"\'`~\-_/\\|]', ch):
            continue
        norm_chars.append(ch)
        norm_to_raw.append(i)

    return ''.join(norm_chars), norm_to_raw


def score_candidate(a: str, b: str) -> float:
    """
    a = SRT归一化文本
    b = 原文候选归一化片段
    """
    if not a or not b:
        return 0.0

    ratio = SequenceMatcher(None, a, b).ratio()

    # 字符覆盖率（防止 ratio 在短文本时偶然偏高）
    set_a = set(a)
    set_b = set(b)
    overlap = len(set_a & set_b) / max(1, len(set_a))

    # 长度惩罚（太长/太短都扣分）
    len_penalty = min(len(a), len(b)) / max(len(a), len(b))

    # 综合分数
    return ratio * 0.65 + overlap * 0.25 + len_penalty * 0.10


def find_best_span_for_segment(
    seg_norm: str,
    norm_text: str,
    cursor: int,
    max_backtrack: int = 20,
    max_ahead: int = 220
) -> MatchSpan:
    """
    在原文 norm_text 中，从 cursor 附近查找与 seg_norm 最接近的连续片段。
    返回 norm_text 上的 [start, end)
    """
    if not seg_norm:
        return MatchSpan(cursor, cursor, 0.0)

    n = len(norm_text)
    if n == 0:
        return MatchSpan(0, 0, 0.0)

    # 搜索区域：允许少量回退，避免上一段对齐略偏导致连锁错误
    search_start = max(0, cursor - max_backtrack)
    search_end = min(n, cursor + max_ahead)

    if search_start >= search_end:
        return MatchSpan(cursor, min(cursor + len(seg_norm), n), 0.0)

    target_len = len(seg_norm)
    min_len = max(1, int(target_len * 0.55))
    max_len = max(min_len, int(target_len * 1.75))

    best = MatchSpan(start=cursor, end=min(cursor + target_len, n), score=-1.0)

    # 控制复杂度：步长随文本长度自适应
    # 短段尽量细搜，长段适当跳步
    step = 1 if target_len <= 12 else (2 if target_len <= 30 else 3)

    for s in range(search_start, search_end, step):
        # 起点之后剩余不足，直接跳过
        if s >= n:
            break

        local_max_end = min(search_end, s + max_len)
        local_min_end = min(n, s + min_len)
        if local_min_end <= s:
            continue

        # 优先尝试接近 target_len 的长度，减少误匹配
        candidate_lengths = []
        for delta in (0, -1, 1, -2, 2, -3, 3):
            L = target_len + delta
            if min_len <= L <= max_len:
                candidate_lengths.append(L)

        # 再补一些跨度长度，增强鲁棒性
        if target_len > 8:
            candidate_lengths += [min_len, max_len]

        # 去重
        seen = set()
        for L in candidate_lengths:
            if L in seen:
                continue
            seen.add(L)
            e = s + L
            if e > local_max_end:
                continue
            cand = norm_text[s:e]
            sc = score_candidate(seg_norm, cand)

            # 轻微偏好“更靠近 cursor”的结果（保持顺序稳定）
            dist_penalty = abs(s - cursor) * 0.0008
            sc_adj = sc - dist_penalty

            if sc_adj > best.score:
                best = MatchSpan(s, e, sc_adj)

    # 兜底：若评分太差，仍按顺序截取等长片段，至少不重复、不跳很远
    if best.score < 0.18:
        s = min(max(cursor, 0), n)
        e = min(s + len(seg_norm), n)
        return MatchSpan(s, e, best.score)

    return best


def raw_span_from_norm_span(norm_start: int, norm_end: int, norm_to_raw: List[int], raw_text: str) -> Tuple[int, int]:
    """
    把 norm_text 的下标区间映射回原文 raw_text 的下标区间。
    返回 raw_text 上 [raw_s, raw_e)
    """
    if not norm_to_raw:
        return 0, 0
    if norm_start >= len(norm_to_raw):
        return len(raw_text), len(raw_text)
    if norm_end <= norm_start:
        raw_s = norm_to_raw[norm_start]
        return raw_s, raw_s

    raw_s = norm_to_raw[norm_start]
    raw_e = norm_to_raw[min(norm_end - 1, len(norm_to_raw) - 1)] + 1
    return raw_s, raw_e


def trim_raw_chunk(chunk: str) -> str:
    """
    轻微清洗输出片段：
    - 去首尾空白
    - 不强行改句子，不重分配
    """
    chunk = chunk.strip()

    # 去掉两端多余引号/逗号类噪声（可选，保守处理）
    chunk = re.sub(r'^[,，、]+', '', chunk).strip()
    chunk = re.sub(r'[,，、]+$', '', chunk).strip()

    return chunk


def proofread_srt_text_only(original_text: str, segments: List[SRTSegment]) -> Tuple[List[SRTSegment], dict]:
    """
    核心目标：
    - 只纠正字幕文本（用原文片段替换）
    - 不改时间轴
    - 不重分配句子
    - 不整句重复覆盖
    """
    norm_text, norm_to_raw = build_norm_mapping(original_text)
    cursor = 0  # 在 norm_text 上顺序推进

    corrected_segments: List[SRTSegment] = []

    stats = {
        "total": len(segments),
        "empty_input": 0,
        "replaced": 0,
        "kept_original": 0,
        "low_confidence": 0,
    }

    for seg in segments:
        asr_text = seg.text.strip()
        seg_norm = normalize_for_match(asr_text)

        # 空字幕：直接保留为空，不动时间轴
        if not seg_norm:
            corrected_segments.append(SRTSegment(seg.index, seg.time_line, ""))
            stats["empty_input"] += 1
            continue

        best = find_best_span_for_segment(seg_norm, norm_text, cursor)
        raw_s, raw_e = raw_span_from_norm_span(best.start, best.end, norm_to_raw, original_text)
        replacement = trim_raw_chunk(original_text[raw_s:raw_e])

        # 低置信度时：保守一点，优先保留原字幕（避免错替换）
        # 但如果 replacement 非空且和原文差异明显，也可用 replacement。
        if best.score < 0.25 or not replacement:
            corrected_text = asr_text
            stats["kept_original"] += 1
            stats["low_confidence"] += 1
            # cursor 仍小幅推进，避免卡住
            cursor = max(cursor, best.end)
        else:
            corrected_text = replacement
            stats["replaced"] += 1
            cursor = max(cursor, best.end)

        corrected_segments.append(SRTSegment(seg.index, seg.time_line, corrected_text))

    return corrected_segments, stats


# =========================
# CLI
# =========================

def main():
    parser = argparse.ArgumentParser(
        description='SRT 字幕校字（只纠字，不改时间轴，不重分配，不整句覆盖）'
    )
    parser.add_argument('--original', '-o', required=True, help='原始口播文本（article.txt）路径')
    parser.add_argument('--srt', '-s', required=True, help='待校字的SRT字幕路径')
    parser.add_argument('--output', '-out', default='corrected_subtitles.srt', help='输出SRT路径')
    args = parser.parse_args()

    print("📄 加载原文与字幕...")
    original_text = load_original_text(args.original)
    segments = parse_srt(args.srt)

    print("🔍 开始校字（保留时间轴）...")
    corrected_segments, stats = proofread_srt_text_only(original_text, segments)

    write_srt(corrected_segments, args.output)

    print("\n📊 校字报告：")
    print(f"SRT 段数：{stats['total']}")
    print(f"空字幕段：{stats['empty_input']}")
    print(f"成功替换：{stats['replaced']}")
    print(f"保留原字幕：{stats['kept_original']}")
    print(f"低置信度段：{stats['low_confidence']}")
    print("说明：低置信度段会保守保留原字幕，避免错替换。")


if __name__ == "__main__":
    main()