import os
import sys
import argparse
import re
from openai import OpenAI
from pathlib import Path

def load_name_list(name_dir: str) -> set:
    """加载 inputs/names 目录下的人名（不含后缀）"""
    name_set = set()
    if not os.path.exists(name_dir):
        print(f"警告：人名图片目录 {name_dir} 不存在，跳过图片插入逻辑")
        return name_set
    for filename in os.listdir(name_dir):
        if filename.lower().endswith(".png"):
            name = os.path.splitext(filename)[0].strip()
            if name:
                name_set.add(name)
    return name_set

def openai_whisper_transcribe(audio_path: str, api_key: str) -> dict:
    """调用 OpenAI Whisper API 转写音频，返回带时间戳的结果"""
    client = OpenAI(api_key=api_key)
    try:
        with open(audio_path, "rb") as audio_file:
            transcription = client.audio.transcriptions.create(
                model="whisper-1",
                file=audio_file,
                response_format="verbose_json",
                language="zh",
                timestamp_granularity="word"
            )
        return transcription.model_dump()
    except Exception as e:
        print(f"Whisper 转写失败：{e}")
        sys.exit(1)

def extract_name_cues(transcription: dict, name_set: set) -> list:
    """从转写结果中提取人名出现的时间戳"""
    name_cues = []
    segments = transcription.get("segments", [])
    
    for seg in segments:
        words = seg.get("words", [])
        for word in words:
            word_text = word.get("word", "").strip()
            word_start = word.get("start", 0.0)
            word_end = word.get("end", 0.0)
            
            if word_text in name_set:
                if name_cues and name_cues[-1][0] == word_text and abs(word_start - name_cues[-1][2]) < 1.0:
                    name_cues[-1] = (word_text, name_cues[-1][1], word_end)
                else:
                    name_cues.append((word_text, word_start, word_end))
    
    return name_cues

def save_name_cues(cues: list, output_path: str):
    """保存人名时间戳到 work/name_cues.tsv"""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        for name, start, end in cues:
            f.write(f"{name}|{start:.2f}|{end:.2f}\n")
    print(f"✅ 人名时间戳已保存到：{output_path}")
    print(f"📊 检测到 {len(cues)} 个人名出现记录")

def main():
    parser = argparse.ArgumentParser(description="OpenAI Whisper ASR 转写+人名提取")
    parser.add_argument("--audio", required=True, help="音频文件路径（如 work/audio.mp3）")
    parser.add_argument("--name-dir", required=True, help="人名图片目录（如 inputs/names）")
    parser.add_argument("--output", required=True, help="输出人名时间戳文件（如 work/name_cues.tsv）")
    parser.add_argument("--api-key", default=os.getenv("OPENAI_API_KEY"), help="OpenAI API 密钥")
    args = parser.parse_args()

    if not args.api_key:
        print("错误：请设置 OPENAI_API_KEY 环境变量或通过 --api-key 参数传入")
        sys.exit(1)
    if not os.path.exists(args.audio):
        print(f"错误：音频文件 {args.audio} 不存在")
        sys.exit(1)

    # 加载人名列表
    print("📥 加载人名列表...")
    name_set = load_name_list(args.name_dir)
    if not name_set:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write("")
        print("⚠️ 未检测到有效人名，生成空的 name_cues.tsv")
        sys.exit(0)

    # Whisper 转写音频
    print("🎙️ 调用 OpenAI Whisper 转写音频...")
    transcription = openai_whisper_transcribe(args.audio, args.api_key)

    # 提取人名时间戳
    print("🔍 提取人名出现时间戳...")
    name_cues = extract_name_cues(transcription, name_set)

    # 保存结果
    save_name_cues(name_cues, args.output)

if __name__ == "__main__":
    main()
