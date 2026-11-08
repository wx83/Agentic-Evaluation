#!/usr/bin/env python3
"""把 planner 的 expected event 对到 HD-EPIC 标注上拿时间(pyramid2 sg.match_events 的简化版,只用于统计 / 可视化)。

- action / placement / state event:在本 sub-goal 的 narration(action_ids)里找,物体与动词(按同义类:put / place / insert / wear,take / remove / pick / lift ……)都要有交集,反义类(put / take、open / close)不算,取分数 = 物体交集 × 2 + 动词交集 + 描述词交集 × 0.5 最高的一条;
- sound event:在本 sub-goal 时间段(± 3 s)的声音标注里找类别对得上的(beep / alarm -> beep;sizzle / fry -> sizzling;microwave / oven / blender -> appliance;……)。
对不上的 event 在 pyramid2 里不出题。

用法:python3 ground_events.py tasks/<id>.input.json tasks/<id>.plan.json --annot <HD-EPIC>/annotations/data [-o grounded.json]
"""
import argparse, csv, json, re, sys
from pathlib import Path

STOP = {"the", "a", "an", "and", "of", "for", "to", "on", "in", "with", "up", "out", "by", "from", "at", "its", "his", "her", "their", "some", "into", "onto",
        "my", "it", "is", "be", "or", "as", "then", "so", "that", "this", "while", "using", "use", "hand", "hands", "left", "right", "both", "person", "again"}
SOUND_MAP = [(r"beep|alarm|timer|ding", {"beep"}), (r"sizzl|fry|frying|boil", {"sizzling / boiling"}),
             (r"microwave|oven|blender|mixer|kettle|appliance|fan|hum", {"kettle / mixer / appliance"}),
             (r"pour", {"pour"}), (r"chop|cut|slice", {"cut / chop"}), (r"stir|mix|whisk", {"stir / mix / whisk"}),
             (r"water|tap|rinse", {"water"}), (r"open|close|door|lid", {"open / close"}), (r"scrape|scrub|wipe", {"scrub / scrape / scour / wipe"})]


VCLASS = {**{v: "put" for v in ("put", "place", "set", "insert", "wear", "don", "return", "lay")},
          **{v: "take" for v in ("take", "remove", "pull", "grab", "pick", "retrieve", "lift", "get", "fetch")},
          **{v: "open" for v in ("open", "uncover", "unwrap")}, **{v: "close" for v in ("close", "shut", "cover")},
          **{v: "stir" for v in ("stir", "mix", "whisk", "toss")}, **{v: "cut" for v in ("cut", "chop", "slice", "dice", "split")}}
CONFLICT = {("put", "take"), ("take", "put"), ("open", "close"), ("close", "open")}


def vclass(w):
    w = stem(w.split()[0]) if w else w
    return VCLASS.get(w, w)


def stem(w):
    w = w.lower()
    for suf in ("ing", "es", "ed", "s"):
        if len(w) > 4 and w.endswith(suf): return w[: -len(suf)]
    return w


def toks(text):
    return {stem(w) for w in re.findall(r"[a-z]+", (text or "").lower()) if w not in STOP and len(w) > 2}


def _ts(t):
    h, m, s = t.split(":"); return int(h) * 3600 + int(m) * 60 + float(s)


def ground(task, plan, annot):
    import pandas as pd
    N = pd.read_pickle(Path(annot) / "narrations-and-action-segments/HD_EPIC_Narrations.pkl").set_index("unique_narration_id")
    vid = task["video_id"]
    snd = [{"t0": _ts(r["start_timestamp"]), "t1": _ts(r["stop_timestamp"]), "class": r["class"]}
           for r in csv.DictReader(open(Path(annot) / "audio-annotations/HD_EPIC_Sounds.csv")) if r["video_id"] == vid]
    sg = {s["idx"]: s for s in task["sub_goals"]}
    out = []
    for p in plan["sub_goals"]:
        s = sg.get(p["idx"])
        for e in p["events"]:
            g = {"event_id": e["event_id"], "sub_goal": p["idx"], "type": e["type"], "description": e["description"], "skills": e.get("skills", []), "matched": False}
            if s is None: out.append(g); continue
            if e["type"] == "sound":
                want = set().union(*[cls for pat, cls in SOUND_MAP if re.search(pat, e["description"].lower())] or [set()])
                cands = [x for x in snd if s["t0"] - 3 <= x["t0"] <= s["t1"] + 1 and x["class"] in want]
                if cands:
                    x = cands[0]; g.update(matched=True, t0=round(x["t0"], 2), t1=round(x["t1"], 2), record=f"sound:{x['class']}")
            else:
                eo = {t for o in e.get("objects", []) for t in toks(o)}; ev = {vclass(v) for v in e.get("verbs", [])}; ed = toks(e["description"])
                best = None
                for i in s["action_ids"]:
                    if i not in N.index: continue
                    r = N.loc[i]
                    rn = {t for n in r.nouns for t in toks(n)}; rv = {vclass(v) for v in r.verbs}; rt = toks(r.narration)
                    ov, vv = eo & (rn | rt), ev & (rv | {vclass(w) for w in rt})
                    if not ov or not vv or any((x, y) in CONFLICT for x in ev for y in rv): continue      # 物体、动词(同义类)都要对上;反义类(put / take、open / close)不算
                    sc = 2 * len(ov) + len(vv) + len(ed & rt) * 0.5
                    if best is None or sc > best[0]: best = (sc, i, r)
                if best:
                    sc, i, r = best
                    g.update(matched=True, t0=round(float(r.start_timestamp), 2), t1=round(float(r.end_timestamp), 2), record=f"narration:{i}", record_text=r.narration.strip(), score=sc)
            out.append(g)
    n = len(out); m = sum(g["matched"] for g in out); ns = sum(g["type"] == "sound" for g in out); ms = sum(g["matched"] and g["type"] == "sound" for g in out)
    return {"task_id": task["task_id"], "events": out, "n_events": n, "n_matched": m, "n_sound": ns, "n_sound_matched": ms}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("task"); ap.add_argument("plan"); ap.add_argument("--annot", required=True); ap.add_argument("-o", "--out")
    a = ap.parse_args()
    r = ground(json.load(open(a.task)), json.load(open(a.plan))["plan"], a.annot)
    s = json.dumps(r, indent=1, ensure_ascii=False)
    (Path(a.out).write_text(s) if a.out else print(s))
    print(f"[ground] {r['task_id']}: {r['n_matched']}/{r['n_events']} events matched (sound {r['n_sound_matched']}/{r['n_sound']})", file=sys.stderr)
