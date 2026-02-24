#!/usr/bin/env bash
set -euo pipefail

TITLE="${1:-untitled}"
PROJ="$HOME/texttovideo3"
RAW="$PROJ/work/raw_in.txt"
TTS="$PROJ/inputs/article.txt"
PROMPT_FILE="$PROJ/work/user_prompt.txt"
BODY_FILE="$PROJ/work/raw_body.txt"

mkdir -p "$PROJ/work" "$PROJ/inputs"

# 1) 读取原文：优先 stdin（skill 传入），否则用 RAW 文件
if [ ! -t 0 ]; then
  cat > "$RAW"
fi

sed -i 's/\r$//' "$RAW"

if [ ! -s "$RAW" ] || [ "$(tr -d ' \t\r\n' < "$RAW" | wc -c)" -lt 5 ]; then
  echo "ERROR: raw input is empty" >&2
  exit 2
fi

# 2) 解析 PROMPT + 正文（可选）
rm -f "$PROMPT_FILE" "$BODY_FILE"

user_prompt="$(awk 'BEGIN{p=""} /^PROMPT:[ \t]*/{sub(/^PROMPT:[ \t]*/,""); p=$0} END{print p}' "$RAW")"
awk 'BEGIN{body=0}
     /^---[ \t]*$/{body=1; next}
     { if(body) print }' "$RAW" > "$BODY_FILE"

# 如果存在 --- 分隔，就把 RAW 替换为正文（避免 prompt 干扰改写/后续）
if [ -s "$BODY_FILE" ]; then
  cp -f "$BODY_FILE" "$RAW"
fi

if [ -n "${user_prompt:-}" ]; then
  printf "%s\n" "$user_prompt" > "$PROMPT_FILE"
  export USER_PROMPT="$user_prompt"
else
  export USER_PROMPT=""
fi

# 3) 加载环境变量（注意：不要在这里 activate 其它 venv，直接用指定 python）
if [ -f "$PROJ/.env" ]; then
  set -a; source "$PROJ/.env"; set +a
fi

# 4) OpenAI 改写（把 USER_PROMPT 拼进系统 prompt）
/home/alibaba/venvs/qwen3-tts/bin/python - << 'PY'
import os
from openai import OpenAI

proj = os.path.expanduser("~/texttovideo3")
raw_path = os.path.join(proj, "work/raw_in.txt")
out_path = os.path.join(proj, "inputs/article.txt")

raw = open(raw_path, "r", encoding="utf-8").read().strip()
user_prompt = os.environ.get("USER_PROMPT","").strip()

base_prompt = """你是中文短视频口播文稿编辑。
把用户原文改写为适合TTS朗读的口播稿。

硬性规则：
- 不新增观点，不编造事实
- 保留关键术语与专有名词
- 每段一行（用换行分段）
- 每行尽量 15~35 个汉字，长句拆开
- 语气自然、有节奏，适合讲解
- 可适度加过渡词（比如“第一”“其次”“最后”）
只输出改写后的口播稿正文，不要标题，不要解释。
"""

if user_prompt:
    base_prompt += "\n\n【用户额外要求】\n" + user_prompt + "\n"

client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
r = client.responses.create(
    model="gpt-4o-mini",
    input=base_prompt + "\n\n原文：\n" + raw
)

tts = (r.output_text or "").strip()
if len(tts) < 10:
    raise SystemExit("ERROR: rewritten TTS text too short (maybe failed)")

with open(out_path, "w", encoding="utf-8") as f:
    f.write(tts + "\n")

print("OK: wrote", out_path)
PY

