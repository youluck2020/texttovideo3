#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import sys
import subprocess

ASR_PY = os.path.expanduser("~/venvs/qwen3-asr/bin/python")
ASR_SCRIPT = os.path.expanduser("~/texttovideo3/scripts/qwen_asr_srt.py")

def main():
    # 兼容两种调用方式：
    # 1) qwen_forcedalign_srt.py <audio.mp3> <ref_text.txt> <out.srt>
    # 2) qwen_forcedalign_srt.py <project_root>
    argv = sys.argv[1:]

    if not os.path.exists(ASR_PY):
        print(f"ERROR: ASR Python not found: {ASR_PY}", file=sys.stderr)
        sys.exit(2)
    if not os.path.exists(ASR_SCRIPT):
        print(f"ERROR: ASR script not found: {ASR_SCRIPT}", file=sys.stderr)
        sys.exit(2)

    if len(argv) == 1:
        # project_root 模式
        project_root = os.path.abspath(os.path.expanduser(argv[0]))
        cmd = [ASR_PY, ASR_SCRIPT, project_root]
    elif len(argv) >= 3:
        # audio/ref/out 模式（忽略中间 ref_text 参数，ASR不需要）
        audio_mp3 = os.path.abspath(os.path.expanduser(argv[0]))
        out_srt = os.path.abspath(os.path.expanduser(argv[2]))
        cmd = [ASR_PY, ASR_SCRIPT, audio_mp3, out_srt]
    else:
        print("Usage:", file=sys.stderr)
        print("  qwen_forcedalign_srt.py <audio.mp3> <ref_text.txt> <out.srt>", file=sys.stderr)
        print("  qwen_forcedalign_srt.py <project_root>", file=sys.stderr)
        sys.exit(1)

    print("[INFO] forcedalign wrapper -> ASR subtitles")
    print("[INFO] running:", " ".join(cmd))
    rc = subprocess.call(cmd)
    sys.exit(rc)

if __name__ == "__main__":
    main()
