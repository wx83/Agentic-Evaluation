#!/usr/bin/env python3
"""HD-EPIC 原始标注 -> scope planner 的 task input(与 pyramid2 1023t task 相同:goal = 官方 recipe step,sub-goal = Gemini 把 narration 分组)。

task 窗口 = 这个 step 在一个视频里的 prep_times + step_times。
audio 扩展(--audio-gaps,默认开):两段窗口之间若有「外部」声音 cue(beep / sizzling / appliance,且不是本人按按钮触发的),
而人在 cue 结束后 RESP_SEC 秒内回到这个 step,就把 [cue 开始 - PRE_SEC, 下一段窗口开始] 并进 task,
这样「在做别的事时听到声音、回来处理」这一段会出现在 sub-goal 里(否则 L4 决策点看不到这个 cue)。

用法:
  export NVIDIA_API_KEY=...
  python3 make_hdepic_task.py --ann /path/HD-EPIC/annotations/data --video P05-20240426-085333 --step P05_R02_S02 -o examples/x.input.json
需要 pandas(读 HD_EPIC_Narrations.pkl)。
"""
import argparse, collections, csv, json, re, sys
from pathlib import Path
import planner as PL

HERE = Path(__file__).resolve().parent
CUE_CLASSES = {"beep", "sizzling / boiling", "kettle / mixer / appliance"}
SELF = re.compile(r"press|button|setting|adjust|switch (on|off)|turn (on|off)|knob|dial|set the|start the|plug", re.I)
PRE_SEC, RESP_SEC, SELF_SEC = 5.0, 30.0, 2.5


def _ts(t):
    h, m, s = t.split(":"); return int(h) * 3600 + int(m) * 60 + float(s)


def load(ann):
    import pandas as pd
    ann = Path(ann)
    R = json.load(open(ann / "high-level/complete_recipes.json"))
    N = pd.read_pickle(ann / "narrations-and-action-segments/HD_EPIC_Narrations.pkl")
    S = collections.defaultdict(list)
    for r in csv.DictReader(open(ann / "audio-annotations/HD_EPIC_Sounds.csv")):
        S[r["video_id"]].append({"t0": _ts(r["start_timestamp"]), "t1": _ts(r["stop_timestamp"]), "class": r["class"]})
    return R, N, S


def windows(rec, video, step):
    W = []
    for c in rec["captures"]:
        for k in ("prep_times", "step_times"):
            W += [(s["start"], s["end"]) for s in (c.get(k) or {}).get(step, []) if s["video"] == video]
    return sorted(W)


def build(ann, video, step, audio_gaps=True, model=None, backend=PL.DEFAULT_BACKEND):
    R, N, S = load(ann)
    rid = step.rsplit("_", 1)[0]; rec = R[rid]
    W = windows(rec, video, step)
    if not W: raise SystemExit(f"{step} has no prep/step time in {video}")
    n = N[N.video_id == video].sort_values("start_timestamp")
    narr = [{"id": r.unique_narration_id, "t0": round(float(r.start_timestamp), 2), "t1": round(float(r.end_timestamp), 2), "text": r.narration.strip()} for r in n.itertuples()]
    inw = lambda a, b, WW: any(x - 0.5 <= a and b <= y + 0.5 for x, y in WW)
    cues = []
    for i, c in enumerate(sorted(S[video], key=lambda c: c["t0"])):
        if c["class"] not in CUE_CLASSES or not (W[0][0] <= c["t0"] <= W[-1][1]): continue
        if any(SELF.search(x["text"]) for x in narr if x["t0"] < c["t1"] and x["t1"] > c["t0"] - SELF_SEC): continue     # 本人按按钮触发的反馈音
        cues.append({**c, "id": f"snd{i}"})
    ext = []
    if audio_gaps:
        for c in cues:
            if inw(c["t0"], c["t1"], W): continue
            nxt = [x for x, y in W if x >= c["t0"]]
            if nxt and nxt[0] - c["t1"] <= RESP_SEC: ext.append((max(0.0, c["t0"] - PRE_SEC), nxt[0]))
    WW = sorted(W + ext)
    sel = [x for x in narr if inw(x["t0"], x["t1"], WW) or any(x["t0"] < b and x["t1"] > a for a, b in ext)]
    cues_out = [{"id": c["id"], "class": c["class"], "t0": round(c["t0"], 2), "t1": round(c["t1"], 2), "in_gap": not inw(c["t0"], c["t1"], W)} for c in cues if inw(c["t0"], c["t1"], WW)]
    task_id = f"{video}__{step}"
    user = {"task_id": task_id, "recipe": rec["name"], "goal": rec["steps"][step], "other_steps": {k: v for k, v in rec["steps"].items() if k != step},
            "narrations": [{"id": x["id"], "t": f"{x['t0']:.1f}-{x['t1']:.1f}", "text": x["text"]} for x in sel],
            "sound_cues": [{"id": c["id"], "class": c["class"], "t": f"{c['t0']:.1f}-{c['t1']:.1f}"} for c in cues_out]}
    sys_p = (HERE / "prompts" / "hdepic_subgoals.md").read_text()
    model = model or PL.BACKENDS[backend][2]
    for attempt in range(2):
        text, usage = PL.call_llm(sys_p, json.dumps(user, ensure_ascii=False), model, max_tokens=32768, backend=backend)
        try: out = PL.jparse(text); break
        except Exception as e:
            if attempt: raise
            print(f"[task] unparsable segmenter output ({e}); retry", file=sys.stderr)
    by = {x["id"]: x for x in sel}; cue_ids = {c["id"] for c in cues_out}; used = set(); sgs = []
    for s in out.get("sub_goals") or []:
        ids = [i for i in s.get("action_ids") or [] if i in by and i not in used]
        if not ids or not s.get("text"): continue
        used |= set(ids)
        sgs.append({"idx": len(sgs) + 1, "text": str(s["text"]).strip(), "t0": min(by[i]["t0"] for i in ids), "t1": max(by[i]["t1"] for i in ids),
                    "action_ids": ids, **({"sound_ids": [c for c in s.get("sound_ids") or [] if c in cue_ids]} if s.get("sound_ids") else {})})
    sgs.sort(key=lambda s: s["t0"])
    for i, s in enumerate(sgs): s["idx"] = i + 1
    return {"task_id": task_id, "goal": rec["steps"][step], "recipe_id": rid, "recipe_name": rec["name"], "video_id": video,
            "windows": [list(w) for w in W], "audio_gap_windows": [list(w) for w in ext], "sound_cues": cues_out,
            "sub_goals": sgs, "n_narrations": len(sel), "n_unassigned": len(sel) - len(used),
            "segmenter": {"model": model, "usage": usage}}


def rewrite_goal(task, ann, model=None, backend=PL.DEFAULT_BACKEND):
    """goal = 这段视频实际完成的事(Gemini 依据官方 step + 已定的 sub-goal 写);官方原文留在 official_step。sub-goal 不变。"""
    R = json.load(open(Path(ann) / "high-level/complete_recipes.json"))
    step = task["task_id"].split("__", 1)[1]; rec = R[task["recipe_id"]]
    cue_sg = {s["idx"] for s in task["sub_goals"] if s.get("sound_ids")}
    user = {"task_id": task["task_id"], "recipe": rec["name"], "official_step": rec["steps"][step],
            "other_steps": {k: v for k, v in rec["steps"].items() if k != step},
            "sub_goals": [{"idx": s["idx"], "text": s["text"], **({"starts_on_sound_cue": True} if s["idx"] in cue_sg else {})} for s in task["sub_goals"]]}
    model = model or PL.BACKENDS[backend][2]
    text, usage = PL.call_llm((HERE / "prompts" / "hdepic_goal.md").read_text(), json.dumps(user, ensure_ascii=False), model, max_tokens=8192, backend=backend)
    out = PL.jparse(text)
    task["official_step"] = rec["steps"][step]
    task["goal"] = str(out["goal"]).strip(); task["goal_note"] = str(out.get("why") or "")
    task["goal_writer"] = {"model": model, "usage": usage}
    return task


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--ann", required=True, help="HD-EPIC annotations/data directory"); ap.add_argument("--video"); ap.add_argument("--step")
    ap.add_argument("--no-audio-gaps", action="store_true"); ap.add_argument("--model"); ap.add_argument("--backend", default=PL.DEFAULT_BACKEND, choices=list(PL.BACKENDS))
    ap.add_argument("--official-goal", action="store_true", help="keep the official recipe step text as goal (no rewrite)")
    ap.add_argument("--goal-only", metavar="INPUT_JSON", help="only rewrite the goal of an existing task input (sub-goals unchanged)")
    ap.add_argument("-o", "--out")
    a = ap.parse_args()
    if a.goal_only:
        t = rewrite_goal(json.load(open(a.goal_only)), a.ann, model=a.model, backend=a.backend)
    else:
        t = build(a.ann, a.video, a.step, audio_gaps=not a.no_audio_gaps, model=a.model, backend=a.backend)
        if not a.official_goal: t = rewrite_goal(t, a.ann, model=a.model, backend=a.backend)
    s = json.dumps(t, indent=1, ensure_ascii=False)
    (Path(a.out).write_text(s) if a.out else print(s))
    print(f"[task] goal: {t['goal']}", file=sys.stderr)
    print(f"[task] {t['task_id']}: {len(t['sub_goals'])} sub-goals from {t['n_narrations']} narrations ({t['n_unassigned']} unassigned); "
          f"{len(t['sound_cues'])} sound cues, {len(t['audio_gap_windows'])} audio-gap windows", file=sys.stderr)
