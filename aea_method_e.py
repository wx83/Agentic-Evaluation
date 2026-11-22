#!/usr/bin/env python3
"""Method E 的 AEA 版:给 AEA subset_solo20 的每个 task clip 拆 sub-goal。

与 method_e.py(HD-EPIC)同一结构:一段 = 一个 summary + 段内按时间排好的 narration,Gemini 给 overall goal、sub-goal(引用 narration id)、无关 narration;
模型只引用 id,不写时间,sub-goal 起止时间由程序抄。差别:
  - summary = clip 的 goal(选 clip 时 Gemini 写的,未人工核验;AEA 没有官方 step);
  - narration = legacy/narration.json 的自动 caption(稀疏,约每 1–3 s 一条),所以每个 sub-goal 2–8 条为宜;
  - --audio-gaps:外部声音 cue(音乐 / 吸尘器 / 洗衣机 / 提示音……,开始前 2.5 s 内没有本人按开关的 caption)
    在 clip 开始前 GAP_LEAD 秒内、且 clip 在 cue 结束后 GAP_RESP 秒内开始 → 把 [cue − GAP_PRE, clip 开始] 的 caption 并进来;
    并把段内外部 cue(带 SRP-PHAT 方向:front / side / behind)列给模型;
  - --enabling-actions:开冰箱门、拉开拉链、插电 / 开开关这类 enabling 动作留在它服务的 sub-goal。
时间一律是 clip 视频秒(index.json 的 clip_start_sec 同一时间基);device 秒 = 视频秒 + offset。

用法:
  source /home/ubuntu/av_eval/p2env.sh; export METHOD_E_BACKEND=nvidia
  python3 aea_method_e.py --root <AEA-annotations>/subset_solo20 --audio-gaps --enabling-actions -o out_aea_gap_en          # 全部 20 个 clip
  python3 aea_method_e.py --root ... --seg loc3_script1_seq3_rec1__s0 --audio-gaps --enabling-actions -o out_aea_gap_en
"""
import argparse, csv, json, os, re, sys
import method_e as ME

SYS = """You extract task goals from one clip of an egocentric household video (Aria Everyday Activities), in the way EgoPlan-Bench2 built goals from Ego4D segment summaries.

You receive a SUMMARY of the clip (the task the clip was cut for) and the timestamped narrations inside the clip. The narrations are automatic short captions, roughly one per second where something changes; they can be terse, repeated or noisy (e.g. "Tilting camera", "standing").

Extract:
1. overall_goal: what this clip accomplishes, in your own short imperative phrase (do not just copy the summary).
2. goals: the subgoals, each a short imperative phrase for one clear purpose, each with its action_ids in chronological order. Prefer 2 to 8 narrations per goal; avoid single-narration goals unless that one narration is a whole purpose (e.g. pressing the start button), and do not merge different purposes to reach a count.
3. unrelated_action_ids: narrations that do not serve the summary's purpose (camera movement, standing or looking around, an unrelated activity before or after the task). Do not force them into a goal.

Rules: use only the given narrations; never invent actions, objects or steps; refer to narrations only by action_id; NEVER write times, durations or frame numbers in any output field. Every input action_id must appear exactly once, in a goal or in unrelated_action_ids. Return only JSON."""
USR = """Recording: {REC}
Clip {SEG}
Summary: {SUMMARY}

Narrations in this clip ({N}):
{ACTIONS}

Return JSON: {{"overall_goal": "...", "goals": [{{"goal_id": "e1", "description": "...", "action_ids": ["..."], "rationale": "<one sentence, no times>"}}], "unrelated_action_ids": ["..."]}}"""
ENABLING_NOTE = """

Enabling and safety actions (opening the fridge door or a drawer before taking something out, unzipping the suitcase, plugging in or switching on an appliance, unplugging the vacuum before winding its cord) serve the purpose they make possible or safe: keep them in that subgoal, not in unrelated_action_ids, and name them in its description, e.g. "Open the fridge and take out two soda cans"."""
GAP_NOTE = """

Sound cues heard in this clip that the person's hands did not make at that moment (dataset sound annotations; direction from the 7-microphone array relative to where the wearer faces):
{CUES}
If a subgoal starts because of one of these sounds (music starting, an appliance running or stopping, a beep), say so in its description, e.g. "Hear the washing machine stop and open its door"."""

VIDEO_NOTE = """

The video of this clip is attached; narration times are seconds from the start of the attached video. The narrations are automatic captions and can be wrong (wrong object or place, or the wrong direction, e.g. "takes out" when the person puts in). Treat the video as the ground truth:
- write every subgoal description from what the video shows, not from a narration the video contradicts;
- for every narration the video contradicts, add {{"action_id": "...", "corrected": "<what actually happens, in the same short caption style>"}} to "caption_corrections" (an empty list if none);
- still put every action_id exactly once in a goal or in unrelated_action_ids."""
CUE_RE = re.compile(r"\b(music|vacuum|washing machine|dishwasher|dryer|beep\w*|alarm|ring(ing|tone)?|phone|timer|tv|television|knock\w*|doorbell|kettle|microwave)\b", re.I)
SELF_RE = re.compile(r"press|button|switch|turn(s|ing)? (on|off)|plug|start|power|dial|typing|using (a |the )?(mobile )?phone|open|clos|door|putting|placing|load", re.I)
GAP_PRE, GAP_RESP, GAP_LEAD = 5.0, 30.0, 30.0
ENABLING = False


def direction(az):
    if az is None: return None
    a = abs(((az + 180) % 360) - 180)
    return f"{'front' if a <= 45 else 'side' if a <= 135 else 'behind'} ({a:.0f} deg off forward)"


def load_clip(root, seg):
    e = next(x for x in json.load(open(f"{root}/index.json")) if x["seg_id"] == seg)
    r = f"{root}/recordings/{e['recording']}"; off = e["clip_start_device_sec"] - e["clip_start_sec"]
    caps = [{"action_id": f"{e['recording']}-n{i}", "start_s": round(x["start_time"] - off, 2), "end_s": round(x["stop_time"] - off, 2), "narration": x["narration"].strip()}
            for i, x in enumerate(json.load(open(f"{r}/legacy/narration.json")))]
    doa = {round(x["start"], 1): x for x in e.get("sound_events", [])}
    snds = []
    for i, x in enumerate(json.load(open(f"{r}/legacy/sound.json"))):
        t0 = round(x["start_time"] - off, 2); d = doa.get(round(t0, 1)) or {}
        snds.append({"id": f"snd{i}", "t0": t0, "t1": round(x["stop_time"] - off, 2), "label": x["sound_event"].strip(" ."), "object": (x.get("object") or "").strip(" ."),
                     "az_deg": (d.get("doa") or {}).get("az_deg"), "direction": direction((d.get("doa") or {}).get("az_deg"))})
    words = sorted((int(x["startTime_ns"]) / 1e9 - off, int(x["endTime_ns"]) / 1e9 - off, x["written"], float(x["confidence"])) for x in csv.DictReader(open(f"{r}/official/speech.csv")))
    utts = []
    for w in words:                                         # 词间隔 < 0.8 s 并成一句
        if utts and w[0] - utts[-1]["t1"] < 0.8: u = utts[-1]; u["t1"] = round(w[1], 2); u["text"] += " " + w[2]; u["conf"].append(w[3])
        else: utts.append({"id": f"sp{len(utts)}", "t0": round(w[0], 2), "t1": round(w[1], 2), "text": w[2], "conf": [w[3]]})
    for u in utts: c = u.pop("conf"); u["confidence"] = round(sum(c) / len(c), 2)
    return e, caps, snds, utts, off


def external_cues(snds, caps):
    return [s for s in snds if CUE_RE.search(s["label"]) and not SELF_RE.search(s["label"])
            and not any(SELF_RE.search(c["narration"]) for c in caps if c["start_s"] < s["t1"] and c["end_s"] > s["t0"] - 2.5)]


def call_video(system, prompt, video_path, model):
    """google-genai SDK,base_url 指向 NVIDIA 网关(与 pyramid2 solver 相同);视频 inline 发送。"""
    sys.path.insert(0, "/home/ubuntu/av_eval/repo/code/gemini")
    import nv_gemini as NV
    from google.genai import types
    part = types.Part.from_bytes(data=open(video_path, "rb").read(), mime_type="video/mp4")
    cfg = types.GenerateContentConfig(system_instruction=system, temperature=0.0, max_output_tokens=32768, response_mime_type="application/json")
    for attempt in range(4):
        try:
            r = NV.client(timeout_ms=900_000).models.generate_content(model=model.split("/", 1)[-1] if model.startswith("google/") else model, contents=[part, prompt], config=cfg)
            return ME.json.loads(r.text[r.text.find("{"):r.text.rfind("}") + 1])
        except Exception as ex:
            print(f"  video call attempt {attempt + 1} failed: {str(ex)[:160]}", flush=True); ME.time.sleep(30 * (attempt + 1))
    raise RuntimeError("video LLM call failed")


def cut_video(root, e, lo, hi, path):
    import subprocess
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{lo:.2f}", "-i", f"{root}/recordings/{e['recording']}/video_456px_20fps_stereo.mp4", "-t", f"{hi - lo:.2f}",
                    "-c:v", "libx264", "-crf", "26", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", path], check=True)


MERGE_GAP = 3.0


def run(root, seg, out, model=ME.MODEL, gaps=False, video=False, merge_dup=False):
    e, caps, snds, utts, off = load_clip(root, seg); os.makedirs(out, exist_ok=True)
    a, b = e["clip_start_sec"], e["clip_end_sec"]; T = {c["action_id"]: c for c in caps}
    ids = [c["action_id"] for c in caps if a <= (c["start_s"] + c["end_s"]) / 2 <= b]
    gap_rec = []; cues = external_cues(snds, caps) if gaps else []
    for c in cues:                                          # audio gap:clip 开始前的外部 cue → 人在 GAP_RESP 内开始这个 task
        if a - GAP_LEAD <= c["t0"] < a and a - c["t1"] <= GAP_RESP:
            lo = c["t0"] - GAP_PRE
            add = [x["action_id"] for x in caps if lo <= (x["start_s"] + x["end_s"]) / 2 < a and x["action_id"] not in ids]
            if add: ids = sorted(ids + add, key=lambda i: T[i]["start_s"]); gap_rec.append({**c, "window": [round(lo, 2), a], "added_ids": add})
    lo_t = min([T[i]["start_s"] for i in ids] + [a])
    seg_cues = [c for c in cues if lo_t - 3 <= c["t0"] <= b]
    v0 = max(0.0, lo_t - 2) if video else 0.0                  # --video:caption / cue 时间改成相对附带视频开头的秒数
    fa = lambda c: f'{c["action_id"]} [{c["start_s"] - v0:.2f}-{c["end_s"] - v0:.2f}s] {c["narration"]}'
    usr = USR.format(REC=e["recording"], SEG=seg, SUMMARY=f"Task clip: {e['goal']}", N=len(ids), ACTIONS="\n".join(fa(T[i]) for i in ids))
    if seg_cues: usr += GAP_NOTE.format(CUES="\n".join(f"{c['label']}" + (f" ({c['object']})" if c["object"] and c["object"].lower() not in c["label"].lower() else "")
                                                        + f" [{c['t0'] - v0:.2f}-{c['t1'] - v0:.2f}s]" + (f", from the {c['direction']}" if c["direction"] else "") for c in seg_cues))
    if ENABLING: usr += ENABLING_NOTE
    if video:
        usr += VIDEO_NOTE; vpath = f"{out}/{seg}.video.mp4"
        if not os.path.exists(vpath): cut_video(root, e, v0, b + 2, vpath)
    p = f"{out}/{seg}.window.json"
    if not os.path.exists(p):
        for attempt in range(3):
            r = call_video(SYS, usr, vpath, model) if video else ME.call_llm(SYS, usr, model)
            r.setdefault("unassigned_action_ids", r.pop("unrelated_action_ids", [])); errs, warns = ME.validate_window(r, ids); r["_validation"] = {"errors": errs, "warnings": warns}
            if not errs: break
            print(f"  {seg}: {len(errs)} errors, retry: {errs[:2]}", flush=True)
        json.dump({"system": SYS, "user": usr, "response": r, **({"video": os.path.basename(vpath), "video_start_s": v0} if video else {})}, open(p, "w"), indent=1, ensure_ascii=False)
    r = json.load(open(p))["response"]
    corr = {x["action_id"]: x["corrected"] for x in r.get("caption_corrections") or [] if isinstance(x, dict) and x.get("action_id") in T and x.get("corrected")}
    for i, txt in corr.items(): T[i]["narration_original"] = T[i]["narration"]; T[i]["narration"] = txt
    dup = {}                                                     # --merge-dup:同一 sub-goal 内相邻、caption 相同、间隔 ≤ MERGE_GAP 的动作并成一条(留第一条 id,end 延到最后一条)
    if merge_dup:
        for g in r.get("goals", []):
            gi = sorted([i for i in g["action_ids"] if i in T], key=lambda i: T[i]["start_s"]); lead = None
            for i in gi:
                if lead and T[i]["narration"].strip().lower() == T[lead]["narration"].strip().lower() and T[i]["start_s"] - T[lead]["end_s"] <= MERGE_GAP:
                    dup[i] = lead; T[lead]["end_s"] = max(T[lead]["end_s"], T[i]["end_s"]); T[lead].setdefault("merged_from", [lead]).append(i)
                else: lead = i
        caps = [c for c in caps if c["action_id"] not in dup]; ids = [i for i in ids if i not in dup]
    goals = []
    for g in r.get("goals", []):
        gi = sorted([i for i in g["action_ids"] if i in T and i not in dup], key=lambda i: T[i]["start_s"])
        if not gi: continue
        gaps_ = [T[gi[k + 1]]["start_s"] - T[gi[k]]["end_s"] for k in range(len(gi) - 1)]
        goals.append({"goal_id": f"E_g{len(goals) + 1}", "description": g["description"], "action_ids": gi, "segment": seg, "segment_summary": e["goal"],
                      "segment_overall_goal": r.get("overall_goal"), "model_goal_id": g.get("goal_id"), "start_s": T[gi[0]]["start_s"], "end_s": max(T[i]["end_s"] for i in gi),
                      "n_actions": len(gi), "n_interruptions_gt60s": sum(x > 60 for x in gaps_), "time_source": "copied from legacy/narration.json by code (clip video seconds)"})
    used = {i for g in goals for i in g["action_ids"]}
    merged = {"video_id": e["recording"], "seg_id": seg, "method": "E_aea" + ("+audio_gap" if gaps else "") + ("+enabling" if ENABLING else "") + ("+video" if video else ""), "model": model,
              "caption_corrections": [{"action_id": i, "original": T[i]["narration_original"], "corrected": t} for i, t in corr.items()],
              "merged_duplicates": [{"kept": k, "merged": [x for x, y in dup.items() if y == k], "narration": T[k]["narration"]} for k in sorted(set(dup.values()), key=lambda k: T[k]["start_s"])],
              "clip": {k: e[k] for k in ("goal", "steps", "clip_start_sec", "clip_end_sec", "clip_start_device_sec", "clip_end_device_sec", "spatial_audio_score")}, "device_offset_s": round(off, 3),
              "audio_gaps": gap_rec, "cues_shown": [c["id"] for c in seg_cues], "goals": goals, "unassigned_action_ids": [i for i in ids if i not in used],
              "window_validation": r.get("_validation"), "verification_status": "candidate (provisional, not verified)"}
    json.dump(merged, open(f"{out}/merged.json", "w"), indent=1, ensure_ascii=False)
    json.dump({"recording": e["recording"], "seg_id": seg, "captions": caps, "sounds": snds, "speech": utts, "device_offset_s": off}, open(f"{out}/input_annotations.json", "w"), indent=1, ensure_ascii=False)
    print(f"  {seg}: {len(ids)} captions (+{sum(len(g['added_ids']) for g in gap_rec)} from {len(gap_rec)} gap cues), {len(seg_cues)} cues shown -> {len(goals)} sub-goals, "
          f"{len(merged['unassigned_action_ids'])} unrelated | {r.get('overall_goal')}", flush=True)
    return merged


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--root", required=True, help="AEA-annotations/subset_solo20")
    ap.add_argument("--seg", nargs="*", help="默认全部 index.json 里的 clip"); ap.add_argument("-o", "--out", required=True, help="输出根目录;每个 clip 写到 <out>/<seg_id>/")
    ap.add_argument("--model", default=ME.MODEL); ap.add_argument("--audio-gaps", action="store_true"); ap.add_argument("--enabling-actions", action="store_true")
    ap.add_argument("--video", action="store_true", help="把 clip 视频一起发给 Gemini,以视频为准写 sub-goal,并输出被视频推翻的 caption 的更正(grounding 用更正后的 caption)")
    ap.add_argument("--merge-dup", action="store_true", help="同一 sub-goal 内相邻、caption 相同(常见于 --video 更正后)、间隔 ≤ 3 s 的动作合并成一条")
    a = ap.parse_args(); ENABLING = a.enabling_actions
    segs = a.seg or [x["seg_id"] for x in json.load(open(f"{a.root}/index.json"))]
    for s in segs: run(a.root, s, f"{a.out}/{s}", a.model, a.audio_gaps, a.video, a.merge_dup)
