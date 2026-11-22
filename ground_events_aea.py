#!/usr/bin/env python3
"""把 planner 的 expected event 对到 AEA 标注上拿时间(ground_events.py 的 AEA 版,只用于统计 / 可视化)。

- sound / speech event:先用 planner 写的 source_ids(必须是这个 sub-goal 的 annotated_events);没有时在 sub-goal 时间段(± 3 s)的声音标注里找
  label / object 与 event 描述、objects 有词交集的;
- action / placement / state event:在本 sub-goal 的 caption(action_ids)里找,物体与动词(同义类,caption 是 -ing / -s 形式,先还原)都要对上,
  反义类(put / take、open / close)不算;对不上时若 source_ids 指向一个声音标注,用这个声音的时间(record = sound_via_source)。

用法:python3 ground_events_aea.py tasks_aea_gap_en/<seg>.input.json tasks_aea_gap_en/<seg>.plan.json [-o grounded.json]
"""
import argparse, json, re, sys
from pathlib import Path
from ground_events import VCLASS, CONFLICT, toks


def norm(w):
    w = w.lower()
    for suf in ("ing", "ed", "es", "s"):
        if len(w) >= 4 and w.endswith(suf) and not w.endswith("ss"): w = w[: -len(suf)]; break      # puts -> put, opens -> open
    if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "ls": w = w[:-1]        # putting -> put, dropping -> drop
    return w[:-1] if len(w) > 3 and w.endswith("e") else w                      # place / placing -> plac


AEA_VCLASS = {**{v: "take" for v in ("gather", "collect", "grab", "pick")}, "carry": "carry",          # 11-11:AEA caption 常见同义词
              **{v: "pour" for v in ("pour", "add", "empty", "dump", "sprinkle", "fill", "season")}}
NV = {norm(k): v for k, v in {**VCLASS, **AEA_VCLASS}.items()}


def vcl(w):
    n = norm(w.split()[0]) if w else w
    return NV.get(n, n)


def ground(task, plan):
    ann = json.load(open(Path(task["source"]["merged"]).parent / "input_annotations.json"))
    C = {c["action_id"]: c for c in ann["captions"]}; S = {s["id"]: s for s in ann["sounds"]}; U = {u["id"]: u for u in ann["speech"]}
    sg = {s["idx"]: s for s in task["sub_goals"]}; out = []
    for p in plan["sub_goals"]:
        s = sg.get(p["idx"]); own = {x["id"] for x in (s or {}).get("annotated_events", [])}
        for e in p["events"]:
            g = {"event_id": e["event_id"], "sub_goal": p["idx"], "type": e["type"], "description": e["description"], "skills": e.get("skills", []),
                 "source_ids": e.get("source_ids", []), "matched": False}
            if s is None: out.append(g); continue
            src = [i for i in e.get("source_ids", []) if i in own]
            want = {t for o in e.get("objects", []) for t in toks(o)} | toks(e["description"])
            if e["type"] in ("sound", "speech"):
                hit = next(((i, S.get(i) or U.get(i)) for i in src if (S if e["type"] == "sound" else U).get(i)), None)
                if hit: g.update(matched=True, t0=hit[1]["t0"], t1=hit[1]["t1"], record=f"{e['type']}:{hit[0]}", via="source_ids")
                elif e["type"] == "sound":
                    c = [x for x in ann["sounds"] if s["t0"] - 3 <= x["t0"] <= s["t1"] + 3 and want & toks(f"{x['label']} {x['object']}")]
                    if c: g.update(matched=True, t0=c[0]["t0"], t1=c[0]["t1"], record=f"sound:{c[0]['id']}", via="label")
            else:
                ev = {vcl(v) for v in e.get("verbs", [])}; best = None
                for i in s["action_ids"]:
                    r = C[i]; nar = r["narration"].lower(); words = re.findall(r"[a-z]+", nar); rv = {vcl(w) for w in words}; rt = toks(r["narration"])
                    if re.search(r"\bwalk\w* with\b", nar): rv.add("carry")                 # "walking with broom" ≈ carry
                    if "pour" in rv and "put" in ev: rv.add("put")                          # "adding glasses to bed" 在放置事件里 = put
                    ov, vv = ({t for o in e.get("objects", []) for t in toks(o)}) & rt, ev & rv
                    bare = bool(vv) and not {w for w in rt if vcl(w) not in vv and w not in ("down", "up")}   # caption 只有这个动词("Sits down")
                    if not vv or not (ov or bare) or any((x, y) in CONFLICT for x in ev for y in rv if y in ("put", "take", "open", "close")): continue
                    sc = 2 * len(ov) + len(vv) + 0.5 * len(toks(e["description"]) & rt) - (0.5 if bare and not ov else 0)
                    if best is None or sc > best[0]: best = (sc, i, r)
                if best: g.update(matched=True, t0=best[2]["start_s"], t1=best[2]["end_s"], record=f"caption:{best[1]}", record_text=best[2]["narration"], score=best[0], via="caption")
                elif any(i in S for i in src):
                    x = S[next(i for i in src if i in S)]; g.update(matched=True, t0=x["t0"], t1=x["t1"], record=f"sound:{x['id']}", via="sound_via_source")
            if not g["matched"]:                                                   # 11-11:没对上的分两类 —— 本 sub-goal 的 caption / 声音都不提这个物体 = planner 推断、标注里没有
                objs = {t for o in e.get("objects", []) for t in toks(o)}
                said = any(objs & toks(C[i]["narration"]) for i in s["action_ids"]) or any(objs & toks(f"{x['label']} {x['object']}") for x in ann["sounds"] if s["t0"] - 3 <= x["t0"] <= s["t1"] + 3)
                g["miss_kind"] = "unmatched_wording" if said and not e.get("enabling_kind") else "inferred_no_annotation"
            out.append(g)
    n = len(out); m = sum(g["matched"] for g in out)
    ns = sum(g["type"] in ("sound", "speech") for g in out); ms = sum(g["matched"] and g["type"] in ("sound", "speech") for g in out)
    return {"task_id": task["task_id"], "events": out, "n_events": n, "n_matched": m, "n_sound_speech": ns, "n_sound_speech_matched": ms,
            "n_enabling": sum(1 for p in plan["sub_goals"] for e in p["events"] if e.get("enabling_kind"))}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("task"); ap.add_argument("plan"); ap.add_argument("-o", "--out")
    a = ap.parse_args()
    r = ground(json.load(open(a.task)), json.load(open(a.plan))["plan"])
    s = json.dumps(r, indent=1, ensure_ascii=False)
    (Path(a.out).write_text(s) if a.out else print(s))
    print(f"[ground] {r['task_id']}: {r['n_matched']}/{r['n_events']} events matched (sound/speech {r['n_sound_speech_matched']}/{r['n_sound_speech']}), enabling {r['n_enabling']}", file=sys.stderr)
