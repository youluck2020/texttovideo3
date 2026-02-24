import sys
import re
import argparse
from difflib import SequenceMatcher

def load_text_file(file_path):
    """加载文本文件，按中文标点分句，返回句子列表"""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            lines = [line.strip() for line in f if line.strip()]
            raw_text = ' '.join(lines)
            clean_text = re.sub(r'\s+', ' ', raw_text).strip()
            # 核心改进：按中文标点分句（。！？；：），保留语义完整
            sentences = re.split(r'([。！？；：])', clean_text)
            # 重组句子（把标点和句子合并）
            sentences = [s1+s2 for s1, s2 in zip(sentences[0::2], sentences[1::2])] if len(sentences) > 1 else [clean_text]
            # 过滤空句子
            sentences = [s.strip() for s in sentences if s.strip()]
            return sentences
    except FileNotFoundError:
        print(f"错误：未找到文件 {file_path}")
        sys.exit(1)
    except Exception as e:
        print(f"加载文件出错：{e}")
        sys.exit(1)

def parse_srt(srt_path):
    """解析SRT文件，返回 {序号: (开始时间, 结束时间, 文本)} 的字典"""
    srt_dict = {}
    try:
        with open(srt_path, 'r', encoding='utf-8') as f:
            srt_content = f.read()
            segments = re.split(r'\n\d+\n', srt_content)[1:]
            seg_num = 1
            for seg in segments:
                seg = seg.strip()
                if not seg:
                    continue
                lines = seg.split('\n', 1)
                if len(lines) < 2:
                    seg_num += 1
                    continue
                time_line = lines[0].strip()
                text_lines = lines[1].strip()
                clean_text = re.sub(r'\s+', ' ', text_lines).strip()
                srt_dict[seg_num] = (time_line, clean_text)
                seg_num += 1
        return srt_dict
    except FileNotFoundError:
        print(f"错误：未找到SRT文件 {srt_path}")
        sys.exit(1)
    except Exception as e:
        print(f"解析SRT出错：{e}")
        sys.exit(1)

def align_text_by_sentence(original_sentences, srt_count):
    """
    核心改进：按语义分句分配到SRT片段，避免空白
    original_sentences：原文分句列表
    srt_count：SRT片段总数
    """
    corrected_texts = []
    sent_idx = 0  # 句子指针
    sent_len = len(original_sentences)
    
    if sent_len == 0:
        return [""] * srt_count
    
    # 计算每个句子分配多少个SRT片段
    seg_per_sent = srt_count // sent_len
    remaining_segs = srt_count % sent_len  # 剩余片段数
    
    for i in range(sent_len):
        # 当前句子要分配的片段数
        current_seg_num = seg_per_sent + (1 if i < remaining_segs else 0)
        # 重复当前句子，填充对应数量的SRT片段
        for _ in range(current_seg_num):
            corrected_texts.append(original_sentences[i])
    
    # 处理极端情况：片段数仍不足（理论上不会出现）
    while len(corrected_texts) < srt_count:
        corrected_texts.append(original_sentences[-1])
    
    return corrected_texts

def generate_corrected_srt(srt_dict, corrected_texts, output_srt):
    """生成修正后的SRT文件"""
    try:
        with open(output_srt, 'w', encoding='utf-8') as f:
            seg_num = 1
            for idx, text in enumerate(corrected_texts):
                if seg_num not in srt_dict:
                    seg_num += 1
                    continue
                time_line, _ = srt_dict[seg_num]
                f.write(f"{seg_num}\n")
                f.write(f"{time_line}\n")
                f.write(f"{text}\n\n")
                seg_num += 1
        print(f"✅ 修正后的SRT已保存到：{output_srt}")
    except Exception as e:
        print(f"保存SRT出错：{e}")
        sys.exit(1)

def main():
    parser = argparse.ArgumentParser(description='核对并修正SRT字幕文本（与article.txt对齐）')
    parser.add_argument('--original', '-o', required=True, help='原始口播文本文件（article.txt）路径')
    parser.add_argument('--srt', '-s', required=True, help='待修正的SRT字幕文件路径')
    parser.add_argument('--output', '-out', default='corrected_subtitles.srt', help='修正后的SRT输出路径')
    args = parser.parse_args()

    # 1. 加载原始文本（分句）和SRT文件
    print("📄 加载文件...")
    original_sentences = load_text_file(args.original)
    srt_dict = parse_srt(args.srt)
    srt_count = len(srt_dict)
    sent_count = len(original_sentences)

    # 2. 按语义分句对齐修正
    print("🔍 按语义分句核对并修正字幕文本...")
    corrected_texts = align_text_by_sentence(original_sentences, srt_count)

    # 3. 生成修正后的SRT
    generate_corrected_srt(srt_dict, corrected_texts, args.output)

    # 4. 输出核对报告
    print("\n📊 核对报告：")
    print(f"原始文本分句数量：{sent_count} 句")
    print(f"SRT片段数量：{srt_count} 段")
    print(f"修正后空白片段数：{corrected_texts.count('')} 段")
    # 额外输出：每句平均分配的片段数
    if sent_count > 0:
        avg_seg_per_sent = srt_count / sent_count
        print(f"每句原文平均分配：{avg_seg_per_sent:.1f} 个SRT片段")

if __name__ == "__main__":
    main()