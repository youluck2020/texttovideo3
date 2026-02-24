# texttovideo3（OpenClaw Skill）

一个本地部署、自动化的「文本 → 配音 → 字幕 → 人名插图 → 合成 MP4」出片 Skill。  
当前版本已跑通：**Qwen3-TTS 配音 + Qwen ASR 生成递增 SRT + 两图滑动窗口插图 + 自动命名输出**。

---

## 主要能力

- **全本地 TTS（Qwen3-TTS）**：`inputs/article.txt` → `work/audio.mp3`
- **全本地 ASR（Qwen3-ASR）**：`work/audio.mp3` → `work/subtitles.srt`（**时间递增**）
  - 说明：不使用模型 time_stamps（在部分环境会全 0），而是 **ASR 只取 text + ffprobe 音频时长 + 按权重分配时间轴**，稳定可用。
- **人名插图自动叠加（Overlay）**：
  - 从字幕生成 **可重复触发** 的人名事件 `work/name_cues.tsv`（`name|t`）
  - “最多同时显示 2 张图”的滑动窗口规则：新名字右进左挤；重复提及可回拉到右侧（由 overlay 脚本实现）
  - 支持 **缩放 / 两图间距 / 淡入淡出**
- **合成 MP4（ffmpeg）**
  - 背景图：`inputs/cover.png`（可用 `inputs/bg.png/bg.jpg` 兜底）
  - 视频时长严格对齐音频（`-t AUDIO_DUR`）
  - 现版本：会把 `subtitles.srt` 转为 `subtitles.ass` 并作为字幕轨封装（mov_text），同时最终也会输出同名外挂 `.srt`（播放器加载更稳）
- **自动命名收口**
  - 输出：`outputs/hongfine_<8字标题>_YYYYMMDD_HHMM(_n).mp4`
  - 同步输出同名：`.srt`
  - 8 字标题从本次生成的 `work/subtitles.srt` 前几句提取（并去掉常见口头开场）

---

## 目录结构

```text
~/texttovideo3/
  inputs/
    article.txt          # 口播文本（最终用于TTS）
    cover.png            # 封面背景图（必须；可用 bg.png/bg.jpg 兜底）
    names/               # 人名图（PNG，文件名=人名，如 张靓颖.png）
  scripts/
    tts.py               # Qwen3-TTS
    qwen_asr_srt.py       # Qwen ASR → 递增 SRT（可含人名纠错规则）
    name_cues_from_srt.py # SRT → 人名事件（支持重复）
    overlay_names.py      # 人名事件 → overlay_spec（两图滑窗 + 淡入淡出）
    compose_mp4.sh        # ffmpeg 合成（背景+音频+overlay；字幕转ass后封装）
    video_from_raw.sh     # 可选：改写/处理原稿，输出到 inputs/article.txt
  work/
    audio.mp3
    subtitles.srt
    subtitles.ass
    name_cues.tsv
    overlay_spec.txt
    raw_in.txt
    user_prompt.txt
  outputs/
    final.mp4             # compose_mp4.sh 的中间产物（最终会被 mv 改名）
    hongfine_*.mp4
    hongfine_*.srt

~/.openclaw/workspace/skills/texttovideo3/
  make_video.sh           # OpenClaw 入口脚本
```

---

## 环境依赖

- WSL / Linux
- **ffmpeg / ffprobe**
- NVIDIA GPU + CUDA（推荐）
- Python venv：`~/venvs/qwen3-tts/`（建议专用）
  - 已安装：`qwen_tts` / `qwen_asr` / `torch` / `transformers` 等

> 备注：`compose_mp4.sh` 会调用 `python3`（系统 python）执行 `overlay_names.py`。确保系统 python 有所需依赖（仅标准库即可）。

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

### 3）调试出片（强烈推荐）

```bash
ALLOW_DIRECT_MAKE=1 bash -x ~/.openclaw/workspace/skills/texttovideo3/make_video.sh 2>&1 | tee ~/texttovideo3/work/full_run.log
```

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

## 常见问题排查

### 1）字幕时间不递增 / 全 0

检查：

```bash
grep -n " --> " ~/texttovideo3/work/subtitles.srt | head
```

本项目的修复原则是：**ASR 不依赖 time_stamps**，只取 text，然后按音频时长分配时间轴。  
如出现回滚，通常是脚本被覆盖或 make_video.sh 没调用正确的 `qwen_asr_srt.py`。

### 2）插图不显示 / overlay_spec 生成失败

检查：

```bash
python3 ~/texttovideo3/scripts/overlay_names.py ~/texttovideo3 ~/texttovideo3/work/overlay_spec.txt base 3
ls -la ~/texttovideo3/work/overlay_spec.txt
head -n 1 ~/texttovideo3/work/overlay_spec.txt | head -c 200; echo
```

若报 `no label available for <name>`，说明 split 次数不足：必须按**窗口段数**统计 need（脚本已修）。

### 3）标题变 “未命名”

`make_video.sh` 的 FINALIZE 段会从 `work/subtitles.srt` 前几句提取 8 字标题。若出现未命名，通常是：
- `work/subtitles.srt` 为空（ASR 失败）
- 或提取规则把样本过滤成空（可调整前缀列表）

---

## 修改指导（维护点位）

### A）调整字幕密度（每条字幕字数）

`qwen_asr_srt.py` 使用环境变量：

- `ASR_SRT_MAX_CHARS`（默认 22）

例如：

```bash
export ASR_SRT_MAX_CHARS=26
```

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

（在 `qwen_asr_srt.py` 的 `correct_names()` 中实现）

### D）make_video.sh 的重复字幕生成块

当前 `make_video.sh` 中可能存在两段重复的“生成 subtitles.srt”逻辑（历史 patch 残留）。建议保留一段即可：
- 保留：调用 `qwen_asr_srt.py` 生成 `work/subtitles.srt`
- 删除：重复调用与无关的 autosrt 逻辑

### E）字幕封装方式

`compose_mp4.sh` 当前会：
- `subtitles.srt -> subtitles.ass`
- 将 `subtitles.ass` 作为字幕轨封装进 mp4（mov_text）

同时，最终会输出外挂 `.srt`（播放器加载更稳）。  
若你希望 **完全不内嵌字幕**，可在 `compose_mp4.sh` 删除字幕输入与 `-c:s mov_text`，仅保留外挂 `.srt`。

---

## OpenClaw 接入建议

- 将 `~/.openclaw/workspace/skills/texttovideo3/make_video.sh` 作为 Skill 的执行入口
- 通过 OpenClaw 上传/写入：
  - `inputs/article.txt`
  - `inputs/cover.png`
  - `inputs/names/*.png`
- 调试时保留 `work/full_run.log` 便于定位

---

## 版本信息（关键脚本）

- OpenClaw 入口：`~/.openclaw/workspace/skills/texttovideo3/make_video.sh`
- 合成脚本：`~/texttovideo3/scripts/compose_mp4.sh`

> 本 README 根据当前脚本结构整理。如你修改了路径/文件名，请同步更新 README。

