#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys, subprocess
from pathlib import Path
from collections import defaultdict, deque

def ffprobe_duration(path: Path) -> float:
    s = subprocess.check_output([
        "ffprobe","-v","error","-show_entries","format=duration",
        "-of","default=nw=1:nk=1", str(path)
    ]).decode().strip()
    return float(s) if s else 0.0

def parse_cues(cues_path: Path):
    # 支持重复事件：name|t
    events=[]
    if not cues_path.exists() or cues_path.stat().st_size==0:
        return events
    for ln in cues_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        ln=ln.strip()
        if not ln:
            continue
        parts=ln.split("|")
        if len(parts) < 2:
            continue
        name=parts[0].strip()
        try:
            t=float(parts[1])
        except:
            continue
        events.append((t, name))
    events.sort(key=lambda x:x[0])
    return events

def build_windows_from_events(events, end_t: float):
    """
    2张滑动窗口 + “重复提及回拉到右侧(最新)”
    输出：[(t0,t1,left,right,mode)]
    """
    windows=[]
    if not events:
        return windows

    left=None; right=None
    for i,(t,name) in enumerate(events):
        t_next = events[i+1][0] if i+1 < len(events) else end_t

        if left is None and right is None:
            left=name
            windows.append((t, t_next, left, None, 1))
            continue

        if right is None:
            # 第二个事件：可能变双图
            if name != left:
                right=name
                windows.append((t, t_next, left, right, 2))
            else:
                windows.append((t, t_next, left, None, 1))
            continue

        # 两张都在
        if name == right:
            # 还是最新，不变
            windows.append((t, t_next, left, right, 2))
        elif name == left:
            # 回拉：左->右
            left, right = right, left
            windows.append((t, t_next, left, right, 2))
        else:
            # 新人：右进左挤
            left, right = right, name
            windows.append((t, t_next, left, right, 2))

    return windows

def main():
    # overlay_names.py <proj_dir> <out_spec.txt> [in_label] [img_start]
    if len(sys.argv) < 3:
        print("Usage: overlay_names.py <proj_dir> <out_spec.txt> [in_label] [img_start]", file=sys.stderr)
        sys.exit(2)

    proj = Path(sys.argv[1]).expanduser().resolve()
    out_spec = Path(sys.argv[2])
    in_label = sys.argv[3] if len(sys.argv) >= 4 else "base"
    img_start = int(sys.argv[4]) if len(sys.argv) >= 5 else 2  # 软字幕模式=3

    cues = proj / "work" / "name_cues.tsv"
    audio = proj / "work" / "audio.mp3"
    names_dir = proj / "inputs" / "names"

    if not audio.exists():
        raise SystemExit(f"ERROR: missing {audio}")
    end_t = ffprobe_duration(audio)

    # 过滤 mac 元数据冒号文件
    name_to_png={}
    if names_dir.exists():
        for p in names_dir.glob("*.png"):
            if ":" in p.name:
                continue
            name_to_png[p.stem]=p.resolve()

    events = [(t,n) for (t,n) in parse_cues(cues) if n in name_to_png]
    if not events:
        out_spec.write_text("", encoding="utf-8")
        print("OK: no name overlays")
        return

    # 生成窗口段
    windows = build_windows_from_events(events, end_t)

    # 关键：按“窗口段数里显示次数”计算 need（不是按事件次数）
    need = defaultdict(int)
    for _,_,l,r,mode in windows:
        if l: need[l] += 1
        if mode == 2 and r: need[r] += 1

    # 确定图片输入顺序：按首次出现顺序（稳定映射到输入流）
    seen=[]
    for _,n in events:
        if n not in seen:
            seen.append(n)

    # 微调参数（可改）
    W,H=1920,1080
    GAP=30
    IMG_H=int(H*0.72)
    FADE=0.35
    left_center_x=(W-GAP)//4
    right_center_x=W-left_center_x

    filters=[]
    pool = {}  # name -> deque([label...])

    # 对每个名字：scale -> split=need[name]
    for idx,name in enumerate(seen):
        in_i = img_start + idx
        src = f"s{in_i}"
        filters.append(
            f"[{in_i}:v]format=rgba,scale=-1:{IMG_H}:force_original_aspect_ratio=decrease,"
            f"setpts=PTS-STARTPTS[{src}]"
        )
        k = max(1, int(need.get(name, 1)))
        outs = [f"p{in_i}_{j}" for j in range(1, k+1)]
        if k == 1:
            filters.append(f"[{src}]null[{outs[0]}]")
        else:
            filters.append(f"[{src}]split={k}" + "".join(f"[{o}]" for o in outs))
        pool[name]=deque(outs)

    def take(name: str) -> str:
        q = pool.get(name)
        if not q:
            raise RuntimeError(f"no label available for {name}")
        return q.popleft()

    def en(a,b):
        a=max(0.0,float(a)); b=max(a,float(b))
        return f"between(t,{a:.3f},{b:.3f})"

    fade_id=0
    def fade_label(lab: str, t0: float, t1: float) -> str:
        nonlocal fade_id
        d=FADE
        if t1-t0 < d*2:
            d=max(0.12,(t1-t0)/3.0)
        st_out=max(t0, t1-d)
        fade_id += 1
        out=f"{lab}_f{fade_id}"
        filters.append(
            f"[{lab}]fade=t=in:st={t0:.3f}:d={d:.3f}:alpha=1,"
            f"fade=t=out:st={st_out:.3f}:d={d:.3f}:alpha=1[{out}]"
        )
        return out

    cur=in_label
    step=1
    for t0,t1,l,r,mode in windows:
        if mode == 1 and l:
            lab = fade_label(take(l), t0, t1)
            out=f"v{step}"; step+=1
            filters.append(
                f"[{cur}][{lab}]overlay=x=(main_w-overlay_w)/2:y=(main_h-overlay_h)/2:"
                f"enable='{en(t0,t1)}'[{out}]"
            )
            cur=out
        else:
            labL = fade_label(take(l), t0, t1)
            labR = fade_label(take(r), t0, t1)
            out1=f"v{step}"; step+=1
            filters.append(
                f"[{cur}][{labL}]overlay=x={left_center_x}-(overlay_w/2):y=(main_h-overlay_h)/2:"
                f"enable='{en(t0,t1)}'[{out1}]"
            )
            cur=out1
            out2=f"v{step}"; step+=1
            filters.append(
                f"[{cur}][{labR}]overlay=x={right_center_x}-(overlay_w/2):y=(main_h-overlay_h)/2:"
                f"enable='{en(t0,t1)}'[{out2}]"
            )
            cur=out2

    out_spec.write_text("\n".join([";".join(filters)] + [str(name_to_png[n]) for n in seen]), encoding="utf-8")
    print("OK:", out_spec, "events=", len(events), "windows=", len(windows), "names=", len(seen))

if __name__ == "__main__":
    main()
