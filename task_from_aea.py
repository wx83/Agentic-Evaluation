#!/usr/bin/env python3
"""aea_method_e.py 的 merged.json -> planner.py 的 task input(task_from_method_e.py 的 AEA 版)。

task = 这个 clip 的全部 sub-goal(按开始时间排序),task_id = seg_id。goal 默认用 overall_goal,--clip-goal 改用 index.json 的 clip goal(总是留在 clip_goal)。
每个 sub-goal 带 annotated_events(pyramid2 sg.py 对 AEA 的做法):时间窗 ±1 s 内的声音标注和 speech,只给 id / 类别 / 发声物体 / 方向 / 文字,不给时间,
planner 选中时把 id 写进 source_ids。外部声音 cue 标 cue: true。

用法:python3 task_from_aea.py out_aea_gap_en/<seg>/merged.json -o tasks_aea_gap_en/<seg>.input.json [--clip-goal]
"""
import argparse, json, re, sys
from pathlib import Path

FILLER = {"alright", "all", "right", "okay", "ok", "hmm", "mm", "hmm", "oh", "yeah", "yes", "um", "uh", "so", "well", "good", "it's", "damn", "it", "come", "on", "maybe"}


def build(merged_path, clip_goal=False):
    m = json.load(open(merged_path)); ann = json.load(open(Path(merged_path).parent / "input_annotations.json"))
    gs = sorted(m["goals"], key=lambda g: g["start_s"])
    if not gs: raise SystemExit(f"no sub-goals in {merged_path}")
    cues = set(m.get("cues_shown") or []) | {c["id"] for c in m.get("audio_gaps") or []}
    sgs = []
    for k, g in enumerate(gs):
        lo, hi = g["start_s"] - 1, g["end_s"] + 1
        ev = [{"id": s["id"], "type": "sound", "label": s["label"], **({"object": s["object"]} if s["object"] else {}), **({"direction": s["direction"]} if s["direction"] else {}),
               **({"cue": True} if s["id"] in cues else {})} for s in ann["sounds"] if lo <= s["t0"] <= hi]
        ev += [{"id": u["id"], "type": "speech", "text": u["text"]} for u in ann["speech"] if lo <= u["t0"] <= hi and u["confidence"] >= 0.5
               and not set(re.findall(r"[a-z']+", u["text"].lower())) <= FILLER]
        sgs.append({"idx": k + 1, "text": g["description"], "t0": g["start_s"], "t1": g["end_s"], "action_ids": g["action_ids"], "method_e_goal_id": g["goal_id"],
                    **({"annotated_events": ev} if ev else {})})
    c = m["clip"]
    return {"task_id": m["seg_id"], "goal": c["goal"] if clip_goal else (gs[0].get("segment_overall_goal") or c["goal"]), "clip_goal": c["goal"],
            "goal_source": "clip_goal" if clip_goal else "method_e.overall_goal", "video_id": m["video_id"], "draft_steps": c["steps"],
            "clip_start_sec": c["clip_start_sec"], "clip_end_sec": c["clip_end_sec"], "sub_goals": sgs,
            "sound_cues": [{"id": s["id"], "label": s["label"], "t0": s["t0"], "direction": s["direction"], "in_sub_goal": any(s["id"] in [x["id"] for x in sg.get("annotated_events", [])] for sg in sgs)}
                           for s in ann["sounds"] if s["id"] in cues],
            "source": {"method": m["method"], "model": m.get("model"), "merged": str(merged_path)}}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("merged"); ap.add_argument("--clip-goal", action="store_true"); ap.add_argument("-o", "--out")
    a = ap.parse_args()
    t = build(a.merged, a.clip_goal)
    s = json.dumps(t, indent=1, ensure_ascii=False)
    (Path(a.out).parent.mkdir(parents=True, exist_ok=True), Path(a.out).write_text(s)) if a.out else print(s)
    n = sum(len(x.get("annotated_events", [])) for x in t["sub_goals"])
    print(f"[task] {t['task_id']}: {len(t['sub_goals'])} sub-goals, {n} annotated events, cues {sum(x['in_sub_goal'] for x in t['sound_cues'])}/{len(t['sound_cues'])} inside; goal: {t['goal']}", file=sys.stderr)
