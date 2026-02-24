#!/usr/bin/env bash
set -euo pipefail

ROOT="${1:-$HOME/texttovideo3}"
ASR_PY="${ASR_PY:-$HOME/venvs/qwen3-asr/bin/python}"
ASR_SCRIPT="${ASR_SCRIPT:-$ROOT/scripts/qwen_asr_srt.py}"

AUDIO_IN="$ROOT/work/audio.mp3"
AUDIO_TRIM="$ROOT/work/audio_trim.mp3"
SRT_RAW="$ROOT/work/subtitles_raw.srt"
SRT_OUT="$ROOT/work/subtitles.srt"

SHIFT_SCRIPT="$ROOT/scripts/shift_srt.py"
WARP_SCRIPT="$ROOT/scripts/warp_srt.py"

# 可选参数（通过环境变量传）
# 1) 整体平移（秒）：负数提前，正数延后
#    export SRT_SHIFT_SEC=-2.5
SRT_SHIFT_SEC="${SRT_SHIFT_SEC:-}"

# 2) 线性校准（秒）：开头偏移、结尾偏移
#    export SRT_WARP_START=-2.0
#    export SRT_WARP_END=-3.0
SRT_WARP_START="${SRT_WARP_START:-}"
SRT_WARP_END="${SRT_WARP_END:-}"

# 3) 去静音阈值（可调）
SILENCE_THRESHOLD="${SILENCE_THRESHOLD:--40dB}"
SILENCE_MIN="${SILENCE_MIN:-0.1}"

echo "[INFO] ROOT=$ROOT"

if [[ ! -f "$AUDIO_IN" ]]; then
  echo "[ERROR] missing audio: $AUDIO_IN" >&2
  exit 2
fi

if [[ ! -x "$ASR_PY" ]]; then
  echo "[ERROR] ASR python not found: $ASR_PY" >&2
  exit 2
fi

if [[ ! -f "$ASR_SCRIPT" ]]; then
  echo "[ERROR] ASR script not found: $ASR_SCRIPT" >&2
  exit 2
fi

# 0) 确保目录存在
mkdir -p "$ROOT/work"

# 1) 去开头静音（不覆盖原音频）
if command -v ffmpeg >/dev/null 2>&1; then
  echo "[INFO] Trimming leading silence -> $AUDIO_TRIM"
  ffmpeg -y -i "$AUDIO_IN" \
    -af "silenceremove=start_periods=1:start_silence=${SILENCE_MIN}:start_threshold=${SILENCE_THRESHOLD}" \
    "$AUDIO_TRIM" >/dev/null 2>&1 || {
      echo "[WARN] ffmpeg trim failed, fallback to original audio"
      cp -f "$AUDIO_IN" "$AUDIO_TRIM"
    }
else
  echo "[WARN] ffmpeg not found, skip trim"
  cp -f "$AUDIO_IN" "$AUDIO_TRIM"
fi

# 2) ASR 重生成字幕（尽量兼容两种参数风格）
echo "[INFO] Running ASR -> $SRT_RAW"
set +e
"$ASR_PY" "$ASR_SCRIPT" "$AUDIO_TRIM" "$SRT_RAW"
rc=$?
set -e

if [[ $rc -ne 0 ]]; then
  echo "[WARN] ASR script audio/out mode failed, try project-root mode..."
  "$ASR_PY" "$ASR_SCRIPT" "$ROOT"
  # 如果脚本写死输出到 subtitles.srt，这里做个兜底拷贝
  if [[ -f "$SRT_OUT" && ! -f "$SRT_RAW" ]]; then
    cp -f "$SRT_OUT" "$SRT_RAW"
  fi
fi

if [[ ! -f "$SRT_RAW" ]]; then
  echo "[ERROR] ASR did not produce subtitles: $SRT_RAW" >&2
  exit 3
fi

# 3) 校准字幕（优先线性校准，其次整体平移，否则直接使用 raw）
if [[ -n "$SRT_WARP_START" && -n "$SRT_WARP_END" && -f "$WARP_SCRIPT" ]]; then
  echo "[INFO] Applying warp: start=$SRT_WARP_START end=$SRT_WARP_END"
  python3 "$WARP_SCRIPT" "$SRT_RAW" "$SRT_OUT" "$SRT_WARP_START" "$SRT_WARP_END"
elif [[ -n "$SRT_SHIFT_SEC" && -f "$SHIFT_SCRIPT" ]]; then
  echo "[INFO] Applying shift: $SRT_SHIFT_SEC sec"
  python3 "$SHIFT_SCRIPT" "$SRT_RAW" "$SRT_OUT" "$SRT_SHIFT_SEC"
else
  echo "[INFO] No calibration requested, using raw subtitles"
  cp -f "$SRT_RAW" "$SRT_OUT"
fi

# 4) 简单检查
echo "[INFO] Subtitle preview:"
grep -n " --> " "$SRT_OUT" | head || true

echo "[OK] wrote: $SRT_OUT"
