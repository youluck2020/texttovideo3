#!/usr/bin/env bash
set -euo pipefail

# 可传项目目录，默认 ~/texttovideo3
PROJ="${1:-$HOME/texttovideo3}"

COVER="$PROJ/inputs/cover.png"
AUDIO="$PROJ/work/audio.mp3"
SRT="$PROJ/work/subtitles.srt"
ASS_IN="$PROJ/work/subtitles.ass"
OUT="$PROJ/outputs/final.mp4"
SPEC="$PROJ/work/overlay_spec.txt"
FC_FILE="$PROJ/work/filter_complex.$$.$RANDOM.txt"

mkdir -p "$PROJ/outputs" "$PROJ/work"

[ -f "$COVER" ] || { echo "missing $COVER" >&2; exit 1; }
[ -f "$AUDIO" ] || { echo "missing $AUDIO" >&2; exit 1; }
[ -f "$SRT" ]   || { echo "missing $SRT" >&2; exit 1; }

# SRT -> ASS（供 ffmpeg 字幕流封装）
rm -f "$ASS_IN"
ffmpeg -y -i "$SRT" "$ASS_IN" >/dev/null 2>&1
[ -f "$ASS_IN" ] || { echo "missing $ASS_IN" >&2; exit 1; }

AUDIO_DUR="$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$AUDIO")"

# 用当前字幕重建名字 cue（确保名字PNG时间跟最新字幕一致）
if [ -d "$PROJ/inputs/names" ]; then
  python3 "$PROJ/scripts/name_cues_from_srt.py" \
    "$PROJ/work/subtitles.srt" \
    "$PROJ/inputs/names" \
    "$PROJ/work/name_cues.tsv" || true
fi

# 生成 overlay spec（没匹配到名字会生成空文件）
rm -f "$SPEC"
python3 "$PROJ/scripts/overlay_names.py" "$PROJ" "$SPEC" base 3

# 生成 overlay spec（没匹配到名字会生成空文件）
rm -f "$SPEC"
python3 "$PROJ/scripts/overlay_names.py" "$PROJ" "$SPEC" base 3

# 基础缩放（封面）
BASE_CPU="scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2"

# =========================
# 编码器选择：CPU / GPU(NVENC)
# 用法：
#   USE_NVENC=1 bash compose_mp4.sh ~/texttovideo3
# =========================
if [[ "${USE_NVENC:-0}" == "1" ]]; then
  if ffmpeg -hide_banner -encoders 2>/dev/null | grep -q 'h264_nvenc'; then
    echo "[INFO] Using NVIDIA GPU encoder: h264_nvenc"
    VENC=( -c:v h264_nvenc -preset p5 -cq 23 )
  else
    echo "[WARN] h264_nvenc not found in ffmpeg, fallback to libx264"
    VENC=( -c:v libx264 -crf 23 )
  fi
else
  echo "[INFO] Using CPU encoder: libx264"
  VENC=( -c:v libx264 -crf 23 )
fi

# =========================
# 是否启用 GPU 滤镜链（overlay_cuda）
# 用法：
#   USE_GPU_FILTERS=1 USE_NVENC=1 bash compose_mp4.sh ~/texttovideo3
# 说明：
#   - 需要 ffmpeg 支持 hwupload_cuda / overlay_cuda
#   - overlay_spec 第一行需主要由 overlay 链构成（通常你的脚本是这样）
# =========================
GPU_FILTERS_OK=0
if [[ "${USE_GPU_FILTERS:-0}" == "1" ]]; then
  if ffmpeg -hide_banner -filters 2>/dev/null | grep -q 'hwupload_cuda' \
     && ffmpeg -hide_banner -filters 2>/dev/null | grep -q 'overlay_cuda'; then
    GPU_FILTERS_OK=1
    echo "[INFO] GPU filters enabled: hwupload_cuda + overlay_cuda"
  else
    echo "[WARN] GPU filters requested but ffmpeg lacks overlay_cuda/hwupload_cuda, fallback to CPU filters"
  fi
fi

# 没有 overlay（无人名图）
if [ ! -s "$SPEC" ]; then
  if [[ "$GPU_FILTERS_OK" == "1" && "${USE_NVENC:-0}" == "1" ]]; then
    # 封面缩放/补边在 CPU（更稳），再上传到 GPU 编码
    ffmpeg -y \
      -loop 1 -i "$COVER" \
      -i "$AUDIO" \
      -i "$ASS_IN" \
      -filter_complex "[0:v]${BASE_CPU},format=nv12,hwupload_cuda[v0]" \
      -map "[v0]" -map 1:a -map 2:0 \
      "${VENC[@]}" -r 30 \
      -c:a aac -b:a 128k \
      -c:s mov_text -metadata:s:s:0 language=chi \
      -t "$AUDIO_DUR" \
      "$OUT"
  else
    ffmpeg -y \
      -loop 1 -i "$COVER" \
      -i "$AUDIO" \
      -i "$ASS_IN" \
      -vf "$BASE_CPU" \
      "${VENC[@]}" -pix_fmt yuv420p -r 30 \
      -c:a aac -b:a 128k \
      -c:s mov_text -metadata:s:s:0 language=chi \
      -t "$AUDIO_DUR" \
      "$OUT"
  fi

  echo "OK: $OUT"
  exit 0
fi

# -------------------------
# 有人名 overlay：读取 overlay_spec
# 第一行：filter_complex 片段
# 其余行：图片路径
# -------------------------
FILTER_COMPLEX_RAW="$(python3 - <<'PY2' "$SPEC"
import sys
lines = open(sys.argv[1], 'r', encoding='utf-8', errors='ignore').read().splitlines()
print(lines[0] if lines else "")
PY2
)"

mapfile -t IMGS < <(tail -n +2 "$SPEC" | sed '/^\s*$/d')

CMD=(ffmpeg -y -loop 1 -i "$COVER" -i "$AUDIO" -i "$ASS_IN")
for img in "${IMGS[@]}"; do
  CMD+=(-loop 1 -framerate 30 -i "$img")
done

if [[ "$GPU_FILTERS_OK" == "1" && "${USE_NVENC:-0}" == "1" ]]; then
  # ============================================================
  # GPU 滤镜版（多图 overlay）
  # 思路：
  # 1) 基底封面在 CPU 先 scale/pad，再 hwupload_cuda => [base]
  # 2) 每张叠加图 -> format=rgba, hwupload_cuda => [g3], [g4]...
  # 3) 将 overlay_spec 里的 [3:v]/[4:v]... 替换成 [g3]/[g4]...
  # 4) 将 overlay 改为 overlay_cuda
  # ============================================================

  # 先生成每张图的 GPU 预处理链
  GPU_PRE=""
  # 输入索引从 3 开始（0=cover,1=audio,2=ass）
  input_idx=3
  for _img in "${IMGS[@]}"; do
    # overlay 图通常带 alpha，用 rgba 上传到 GPU
    # 注意：overlay_cuda 需要两边都是 GPU 帧
    GPU_PRE="${GPU_PRE}[${input_idx}:v]format=rgba,hwupload_cuda[g${input_idx}];"
    input_idx=$((input_idx + 1))
  done

  # 用 python 转换 overlay_spec 的 filter 链（CPU overlay -> overlay_cuda）
  FILTER_COMPLEX_GPU="$(python3 - <<'PY3' "$FILTER_COMPLEX_RAW"
import re, sys
s = sys.argv[1]

# [3:v] -> [g3], [4:v] -> [g4] ...
def repl_stream(m):
    idx = int(m.group(1))
    if idx >= 3:
        return f"[g{idx}]"
    return m.group(0)

s = re.sub(r"\[(\d+):v\]", repl_stream, s)

# overlay=  -> overlay_cuda=
# overlay=x= -> overlay_cuda=x=
s = re.sub(r'(?<!_)overlay(?==|:)', 'overlay_cuda', s)

# 某些生成器会带 overlay=format=auto 之类参数，overlay_cuda 可能不认，去掉 format=...
# 这里只在 overlay_cuda 参数段中尽量温和清理
s = re.sub(r'overlay_cuda=([^;\[]*?)\:format=[^:\;\[]+', r'overlay_cuda=\1', s)

print(s)
PY3
)"

  # 拼完整 filter_complex
  # 基底封面：CPU scale/pad -> nv12 -> 上传 GPU
  # 然后接 GPU_PRE 和 FILTER_COMPLEX_GPU
  printf "%s\n" "[0:v]${BASE_CPU},format=nv12,hwupload_cuda[base];${GPU_PRE}${FILTER_COMPLEX_GPU}" > "$FC_FILE"
  chmod 644 "$FC_FILE"

  LAST_LABEL="$(echo "$FILTER_COMPLEX_GPU" | grep -oE '\[v[0-9]+\]$' | tail -n 1 | tr -d '[]')"
  [ -n "${LAST_LABEL:-}" ] || LAST_LABEL="base"

  echo "[INFO] GPU filter_complex_script: $FC_FILE"
  echo "[INFO] Last label: $LAST_LABEL"

  "${CMD[@]}" \
    -filter_complex_script "$FC_FILE" \
    -map "[$LAST_LABEL]" -map 1:a -map 2:0 \
    "${VENC[@]}" -r 30 \
    -c:a aac -b:a 128k \
    -c:s mov_text -metadata:s:s:0 language=chi \
    -t "$AUDIO_DUR" \
    "$OUT"

else
  # =========================
  # CPU 滤镜版（原逻辑）
  # =========================
  printf "%s\n" "[0:v]${BASE_CPU}[base];${FILTER_COMPLEX_RAW}" > "$FC_FILE"
  chmod 644 "$FC_FILE"

  LAST_LABEL="$(echo "$FILTER_COMPLEX_RAW" | grep -oE '\[v[0-9]+\]$' | tail -n 1 | tr -d '[]')"
  [ -n "${LAST_LABEL:-}" ] || LAST_LABEL="base"

  "${CMD[@]}" \
    -filter_complex_script "$FC_FILE" \
    -map "[$LAST_LABEL]" -map 1:a -map 2:0 \
    "${VENC[@]}" -pix_fmt yuv420p -r 30 \
    -c:a aac -b:a 128k \
    -c:s mov_text -metadata:s:s:0 language=chi \
    -t "$AUDIO_DUR" \
    "$OUT"
fi

echo "OK: $OUT"
