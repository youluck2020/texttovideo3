# texttovideo3（OpenClaw Skill）

一个本地部署、自动化的「文本 → 配音 → 字幕 → 人名插图 → 合成 MP4」出片 Skill。  
当前版本重点是：**Qwen3-TTS 配音 +（优先）Forced Align 精准字幕 + 两图滑动窗口插图 + 自动命名输出**。

---

## 主要能力

- **全本地 TTS（Qwen3-TTS）**：`inputs/article.txt` → `work/audio.mp3`
- **字幕生成（两种模式）**
  - **推荐：Forced Align（`qwen_forcedalign_srt.py`）**
    - 输入：`work/audio.mp3 + inputs/article.txt`
    - 输出：`work/subtitles.srt`
    - 用法：按字级对齐结果切句，避免 ASR 纯文本分配时间带来的累积漂移
  - **备选：ASR 分段（`qwen_asr_srt.py`）**
    - 在某些环境可作为兜底
- **人名插图自动叠加（Overlay）**：
  - 从字幕生成 **可重复触发** 的人名事件 `work/name_cues.tsv`（`name|t`）
  - “最多同时显示 2 张图”的滑动窗口规则：新名字右进左挤；重复提及可回拉到右侧（由 overlay 脚本实现）
  - 支持 **缩放 / 两图间距 / 淡入淡出**
- **合成 MP4（ffmpeg）**
  - 背景图：`inputs/cover.png`（可用 `inputs/bg.png/bg.jpg` 兜底）
  - 视频时长对齐音频（`-t AUDIO_DUR`）
  - 可内嵌字幕轨，同时输出外挂 `.srt`
- **自动命名收口**
  - 输出：`outputs/hongfine_<8字标题>_YYYYMMDD_HHMM(_n).mp4`
  - 同步输出同名：`.srt`

---

## 目录结构

```text
~/texttovideo3/
  inputs/
    article.txt             # 口播文本（最终用于TTS）
    cover.png               # 封面背景图（必须；可用 bg.png/bg.jpg 兜底）
    names/                  # 人名图（PNG，文件名=人名，如 张靓颖.png）
  scripts/
    tts.py                  # Qwen3-TTS
    qwen_forcedalign_srt.py # 音频+原文 -> Forced Align SRT（推荐）
    qwen_asr_srt.py         # Qwen ASR -> SRT（备选）
    name_cues_from_srt.py   # SRT -> 人名事件（支持重复）
    overlay_names.py        # 人名事件 -> overlay_spec（两图滑窗 + 淡入淡出）
    compose_mp4.sh          # ffmpeg 合成（背景+音频+overlay+字幕）
    video_from_raw.sh       # 可选：改写/处理原稿，输出到 inputs/article.txt
  work/
    audio.mp3
    subtitles.srt
    subtitles.ass
    align_raw.json          # Forced Align 原始结果（调试用）
    name_cues.tsv
    overlay_spec.txt
    raw_in.txt
    user_prompt.txt
  outputs/
    final.mp4               # compose_mp4.sh 的中间产物（最终会被 mv 改名）
    hongfine_*.mp4
    hongfine_*.srt

~/.openclaw/workspace/skills/texttovideo3/
  make_video.sh             # OpenClaw 入口脚本
```

---

## 环境依赖

- WSL / Linux
- **ffmpeg / ffprobe**
- NVIDIA GPU + CUDA（推荐）
- Python venv：`~/venvs/qwen3-tts/`（建议专用）
  - `torch` / `transformers`
  - `qwen_tts`（新版包路径通常是 `qwen_tts`，而不是早期示例里的 `qwen_tts.model`）

> 备注：`compose_mp4.sh` 会调用 `python3`（系统 python）执行 `overlay_names.py`。确保系统 python 有所需依赖（通常标准库即可）。

---

## 快速开始（命令行）

### 1）准备输入

- `~/texttovideo3/inputs/cover.png`
- `~/texttovideo3/inputs/article.txt`
- 可选：`~/texttovideo3/inputs/names/*.png`

### 2）直接出片

```bash
ALLOW_DIRECT_MAKE=1 bash ~/.openclaw/workspace/skills/texttovideo3/make_video.sh
```

输出在：

- `~/texttovideo3/outputs/hongfine_*.mp4`
- `~/texttovideo3/outputs/hongfine_*.srt`

### 3）调试出片（推荐）

```bash
ALLOW_DIRECT_MAKE=1 bash -x ~/.openclaw/workspace/skills/texttovideo3/make_video.sh 2>&1 | tee ~/texttovideo3/work/full_run.log
```

---

## make_video.sh 里字幕生成建议（重点）

建议只保留 **一段** 字幕生成逻辑，并使用 Forced Align：

```bash
# -------- TTS（克隆音色）--------
rm -rf "$PROJ/work/tmp_tts"/*
rm -f "$PROJ/work/audio.mp3"
"$HOME/venvs/qwen3-tts/bin/python" "$PROJ/scripts/tts.py" "$PROJ/inputs/article.txt" "$PROJ/work/audio.mp3"

# ---- regenerate subtitles from audio every run (Forced Align) ----
rm -f "$PROJ/work/subtitles.srt"
"$HOME/venvs/qwen3-tts/bin/python" "$PROJ/scripts/qwen_forcedalign_srt.py" \
  "$PROJ/work/audio.mp3" "$PROJ/inputs/article.txt" "$PROJ/work/subtitles.srt"

# ---- regenerate name cues from subtitles ----
rm -f "$PROJ/work/name_cues.tsv"
python3 "$PROJ/scripts/name_cues_from_srt.py" "$PROJ/work/subtitles.srt" "$PROJ/inputs/names" "$PROJ/work/name_cues.tsv"
```

### 注意

- 不要在后面再重复 `rm -f "$PROJ/work/subtitles.srt"` 并再生成一次（会覆盖前面的正确结果）
- 历史残留的 `qwen_asr_srt.py` 调用块可以先注释掉，避免混淆

---

## 输入格式：在 article.txt 里写 PROMPT（可选）

`make_video.sh` 支持从 `inputs/article.txt` 解析一行 `PROMPT:`，并将其写入：

- `work/user_prompt.txt`
- 同时导出环境变量：`USER_PROMPT` / `QWEN3_STYLE_PROMPT`

格式示例：

```text
PROMPT: 语气更轻松、停顿多一点、像口播短视频
---
这里是正文内容……（--- 后面的内容会覆盖写回 inputs/article.txt）
```

---

## 人名插图规则

- `inputs/names/梅艳芳.png` 表示“梅艳芳”插图
- `name_cues_from_srt.py` 会扫描 `work/subtitles.srt`，每次出现名字就输出事件：
  - `work/name_cues.tsv`：`姓名|时间秒`
- `overlay_names.py` 会按事件生成“最多 2 张图”的滑动窗口 overlay：
  - 第 1 个名字：单图居中
  - 第 2 个名字：两图并排（旧左新右）
  - 第 3 个名字：挤掉最左（右图左移，新图到右）
  - 重复提及：可回拉到右侧（由脚本实现）

---

## 近期踩坑总结（必须保留，给 OpenClaw/维护者）

### 1）字幕“逐渐变慢/越到后面越延时”

症状：
- 不是整体固定偏移，而是越往后延时越明显
- VLC 和其他播放器都一样

原因：
- 纯 ASR 文本分段 + 按长度/权重分配时间轴，容易产生**累积误差**
- 每句多偏一点，后面就越偏越大

解决：
- 改用 **Forced Align**（`qwen_forcedalign_srt.py`）
- 用字级时间切句，而不是整段均分

---

### 2）SRT 突然在某个时刻“整段爆出”，后面字幕消失

典型现象：
- 大量字幕拥有同一个时间戳，例如：
  - `00:04:33,333 --> 00:04:33,933` 重复很多次
- 播放时在某一时刻一次性闪出后续字幕，然后不再正常显示

原因：
- 切句/时间推进逻辑有 bug（常见于脚本 patch 过程中）
- `cur_t` 未正确推进，或 fallback 时间重复使用固定值

排查命令：

```bash
grep " --> " "$PROJ/work/subtitles.srt" | uniq -c | sort -nr | head
```

如果看到某个时间段重复很多次，说明 SRT 生成逻辑坏了。

---

### 3）`qwen_forcedalign_srt.py` 常见报错与含义

#### a) `IndentationError` / `SyntaxError: unterminated f-string`

原因：
- 手工 patch Python 脚本时缩进或字符串拼接写坏

先做语法检查：

```bash
python3 -m py_compile ~/texttovideo3/scripts/qwen_forcedalign_srt.py
```

---

#### b) `Qwen3ForcedAligner.align() missing 1 required positional argument: 'language'`

原因：
- 新版接口需要显式传 `language`

修复：
- 调用 `align(...)` 时补上参数，例如 `language="zh"`（或脚本内兼容处理）

---

#### c) `ModuleNotFoundError: No module named 'qwen_tts.model'`

原因：
- 使用了旧版导入路径

修复：
- 改为从新版 `qwen_tts` 包的实际导出路径导入（不同版本导出名可能不同，建议在 venv 内 `python` 交互确认）
- 已确认包存在：
  - `/home/alibaba/venvs/qwen3-tts/lib/python3.12/site-packages/qwen_tts/__init__.py`

---

#### d) `Qwen/Qwen3-TTS ... is not a valid model identifier`

原因：
- 代码里写的模型名与实际下载模型不一致
- 或离线环境无法从 HuggingFace 拉取

当前机器已发现本地缓存目录（示例）：

- `/home/alibaba/.cache/huggingface/hub/models--Qwen--Qwen3-TTS-12Hz-1.7B-Base`
- `/home/alibaba/.cache/huggingface/hub/models--Qwen--Qwen3-TTS-12Hz-1.7B-CustomVoice`

修复建议：

```bash
export QWEN_TTS_MODEL="/home/alibaba/.cache/huggingface/hub/models--Qwen--Qwen3-TTS-12Hz-1.7B-CustomVoice"
```

然后让 `qwen_forcedalign_srt.py` 优先读取环境变量 `QWEN_TTS_MODEL`。

> 注意：HuggingFace 缓存目录下真正可加载路径有时还需要指向 `snapshots/<hash>/`。如果直接指向 `models--...` 仍报错，就进入该目录继续找 `snapshots` 下的实际快照目录。

---

### 4）MP3 起始静音导致字幕整体略慢/略快

用 `ffmpeg silencedetect` 可看到音频开头常有 ~0.48s 静音：

```bash
ffmpeg -hide_banner -i "$PROJ/work/audio.mp3" -af silencedetect=n=-35dB:d=0.15 -f null - 2>&1 | head -n 80
```

观察到：
- `silence_end: 0.486708`

实践结论：
- 以 `0.48` 作为开头偏移时，字幕会 **略微超前**
- 说明需要用更保守值（例如 ~`0.43`）或让脚本自动以首字对齐结果为准，不强行写死偏移

建议：
- 让 `qwen_forcedalign_srt.py` 以 forced align 的首字时间为准
- 如要手调，可设置一个小的 `START_SHIFT_MS` 并通过 A/B 测试微调

---

## 常用自检命令（非常实用）

### 1）看字幕是否递增、是否有异常重复时间

```bash
grep -n " --> " "$PROJ/work/subtitles.srt" | head -n 10
grep " --> " "$PROJ/work/subtitles.srt" | uniq -c | sort -nr | head
```

### 2）对比音频时长与 SRT 末尾时间

```bash
echo "=== audio duration ==="
ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$PROJ/work/audio.mp3"

echo "=== srt last end ==="
python3 - <<'PY'
import re
from pathlib import Path
p=Path("/home/alibaba/texttovideo3/work/subtitles.srt")
t=p.read_text(encoding="utf-8",errors="ignore")
times=re.findall(r"\d\d:\d\d:\d\d,\d\d\d --> (\d\d:\d\d:\d\d,\d\d\d)", t)
print(times[-1] if times else "NONE")
PY
```

### 3）脚本语法检查（每次 patch 后必跑）

```bash
python3 -m py_compile ~/texttovideo3/scripts/qwen_forcedalign_srt.py && echo "syntax OK"
```

---

## 修改指导（维护点位）

### A）调整字幕密度（每条字幕字数）

`qwen_forcedalign_srt.py` / `qwen_asr_srt.py` 常见参数：

- `MAX_CHARS`（示例默认 22）
- `GAP_SEC`（例如 0.35）

建议：
- 中文口播：`MAX_CHARS=18~24`
- 过密会影响阅读，过稀会导致切分太碎

### B）调整插图大小/间距/淡入淡出

在 `overlay_names.py` 里常用参数：

- `IMG_H=int(H*0.72)`：人物图高度比例（更大可 0.76）
- `GAP=30`：两图间距（更小更紧 20）
- `FADE=0.35`：淡入淡出秒数（更柔 0.5）

### C）人名纠错策略（避免 ASR 把人名识别错）

建议采用 **保守纠错**：
- 仅纠正 3~4 字人名
- 首尾字相同
- 编辑距离 <= 1

### D）字幕封装方式

`compose_mp4.sh` 可选两种：
- **内嵌字幕轨**（MP4 内）
- **外挂 SRT**（更稳，播放器兼容性更好）

建议保留外挂 `.srt`，排查字幕问题更方便。

---

## OpenClaw 接入建议

- 将 `~/.openclaw/workspace/skills/texttovideo3/make_video.sh` 作为 Skill 的执行入口
- 通过 OpenClaw 上传/写入：
  - `inputs/article.txt`
  - `inputs/cover.png`
  - `inputs/names/*.png`
- 调试时保留 `work/full_run.log`、`work/align_raw.json`、`work/subtitles.srt` 便于定位

---

## 备注（给后续维护者）

本项目最近一次问题集中在 **字幕链路**：
1. ASR 分配时间导致累积漂移  
2. Forced Align 脚本 patch 过程中出现语法/缩进错误  
3. QwenTTS 包升级后导入路径与模型名不一致  

因此后续改动时请优先遵守：
- **先 `py_compile` 再运行**
- **先生成 SRT 检查，再合成 MP4**
- **确认本地模型路径有效，再调模型代码**
