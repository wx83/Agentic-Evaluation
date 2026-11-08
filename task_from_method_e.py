#!/usr/bin/env python3
"""Method E 的 merged.json + 一个官方 step -> scope planner(planner.py)的 task input。

task = 这个官方 step 的全部 Method E sub-goal(按开始时间排序),task_id = <video>__<step>(与 pyramid2 1023t 相同)。
goal:默认用 Method E 对这一段写的 overall_goal(模型自己的短祈使句,比官方 step 原文抽象,不含用量 / 时长);
--official-goal 改用官方 step 原文(pyramid2 task_segment 的做法)。官方原文总是留在 official_step。
--annot 给出时,顺带标出每个 sub-goal 时间段内的声音 cue(beep / sizzling / appliance,排除本人按按钮触发的),只用于查看,不进 planner。

用法:
  python3 task_from_method_e.py out/P05-20240426-085333/merged.json P05_R02_S02 --annot <HD-EPIC>/annotations/data -o tasks/P05-20240426-085333__P05_R02_S02.input.json
"""
import argparse, collections, csv, json, re, sys
from pathlib import Path

CUE_CLASSES = {"beep", "sizzling / boiling", "kettle / mixer / appliance"}
SELF = re.compile(r"press|button|setting|adjust|switch (on|off)|turn (on|off)|knob|dial|set the|start the|plug", re.I)


def _ts(t):
    h, m, s = t.split(":"); return int(h) * 3600 + int(m) * 60 + float(s)


def sound_cues(annot, vid, narr):
    """外部声音 cue:类别属于 CUE_CLASSES,且开始前 2.5 s 内没有「按按钮 / 拧旋钮」的 narration。"""
    out = []
    for i, r in enumerate(csv.DictReader(open(Path(annot) / "audio-annotations/HD_EPIC_Sounds.csv"))):
        if r["video_id"] != vid or r["class"] not in CUE_CLASSES: continue
        a, b = _ts(r["start_timestamp"]), _ts(r["stop_timestamp"])
        if any(SELF.search(n["narration"]) for n in narr if n["start_s"] < b and n["end_s"] > a - 2.5): continue
        out.append({"id": f"snd{i}", "class": r["class"], "t0": round(a, 2), "t1": round(b, 2)})
    return out


def build(merged_path, step, annot=None, official_goal=False):
    m = json.load(open(merged_path)); vid = m["video_id"]
    gs = sorted([g for g in m["goals"] if g["segment"] == step], key=lambda g: g["start_s"])
    if not gs: raise SystemExit(f"no Method E sub-goals for {step} in {merged_path}")
    summary = gs[0]["segment_summary"]; official = re.sub(r"^Recipe step S?\d+:\s*", "", summary)
    goal = official if official_goal else (gs[0].get("segment_overall_goal") or official)
    sgs = [{"idx": k + 1, "text": g["description"], "t0": g["start_s"], "t1": g["end_s"], "action_ids": g["action_ids"],
            "n_interruptions_gt60s": g.get("n_interruptions_gt60s", 0), "method_e_goal_id": g["goal_id"]} for k, g in enumerate(gs)]
    task = {"task_id": f"{vid}__{step}", "goal": goal, "official_step": official, "goal_source": "official_step" if official_goal else "method_e.overall_goal",
            "video_id": vid, "recipe": m.get("recipe"), "sub_goals": sgs, "source": {"method": "E", "model": m.get("model"), "merged": str(merged_path)}}
    if annot:
        acts = json.load(open(Path(merged_path).parent / "input_actions.json"))["actions"]
        cues = sound_cues(annot, vid, acts)
        for s in sgs:
            s["sound_cues"] = [c["id"] for c in cues if s["t0"] - 3 <= c["t0"] <= s["t1"]]
        lo, hi = sgs[0]["t0"], sgs[-1]["t1"]
        task["sound_cues"] = [{**c, "in_sub_goal": any(c["id"] in s["sound_cues"] for s in sgs)} for c in cues if lo - 3 <= c["t0"] <= hi]
    return task


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("merged"); ap.add_argument("step")
    ap.add_argument("--annot", help="HD-EPIC annotations/data(可选:标注声音 cue)"); ap.add_argument("--official-goal", action="store_true"); ap.add_argument("-o", "--out")
    a = ap.parse_args()
    t = build(a.merged, a.step, a.annot, a.official_goal)
    s = json.dumps(t, indent=1, ensure_ascii=False)
    (Path(a.out).parent.mkdir(parents=True, exist_ok=True), Path(a.out).write_text(s)) if a.out else print(s)
    c = t.get("sound_cues") or []
    print(f"[task] {t['task_id']}: {len(t['sub_goals'])} sub-goals; goal ({t['goal_source']}): {t['goal']}; sound cues {sum(x['in_sub_goal'] for x in c)}/{len(c)} inside sub-goals", file=sys.stderr)
