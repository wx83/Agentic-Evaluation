#!/usr/bin/env python3
"""Expected-event planner(pyramid2 scope planner,对齐 v33i 11-08)— 独立可运行版。

输入:一个 task 的 goal + 有序 sub-goal 文字(不给视频、不给标注、不生成时间)。
输出:每个 sub-goal 必然发生的 event(action / sound / placement / state / speech)、相邻 sub-goal 之间的 L3 关系、L4 决策点。
build_input / validate 与 pyramid2 `sg.py` 一致;skill 与 relation 类型 = v33i 合约实际传给 planner 的那些
(其余 L3 / L2 skill 由程序从标注生成,不经过 planner;object_continuity 关系由程序在相邻 sub-goal 间派生)。

用法:
  export NVIDIA_API_KEY=...        # 默认走 NVIDIA 网关(与 pyramid2 相同);或 --backend openrouter + OPENROUTER_API_KEY
  python3 planner.py tasks/<task_id>.input.json -o tasks/<task_id>.plan.json
  python3 planner.py --validate-only tasks/<task_id>.plan.json tasks/<task_id>.input.json      # 只跑 validate
输入 JSON 最少要有 {"task_id", "goal", "sub_goals": [{"idx": 1, "text": "..."}]};可选 "annotated_events"(AEA 用)。
HD-EPIC 的 task input 由 method_e.py 的 merged.json 经 task_from_method_e.py 生成。
"""
import json, hashlib, time, re, sys, os, argparse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROMPTS = {"hdepic": HERE / "prompts" / "hdepic.md", "aea": HERE / "prompts" / "aea.md"}   # --prompt 也可以给一个 prompt 文件路径
PROMPT = PROMPTS["hdepic"]
BACKENDS = {"nvidia": ("https://inference-api.nvidia.com/v1", "NVIDIA_API_KEY", "gcp/google/gemini-3.1-pro-preview"),
            "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "google/gemini-3.1-pro-preview")}
DEFAULT_BACKEND = "nvidia"
DEFAULT_MODEL = BACKENDS[DEFAULT_BACKEND][2]
EVENT_TYPES = ("action", "sound", "placement", "state", "speech")
L3_REL_SKILL = {"object_continuity": "cross_event_integration", "state_change": "cross_event_integration",
                "causal_prerequisite": "causal_prerequisite_reasoning", "hidden_state": "hidden_state_inference", "spatial_end_state": "spatial_state_integration"}
SKILL_DEFS = {      # v33i:planner 收到的 10 个 skill(合约 include_skills ∩ sg.SKILL_DEFS)
    "object_recognition": "L1: which object is in hand / being handled at the moment of the event",
    "spatial_near": "L3: at the moment of the event, which of the listed objects is nearest to a reference object (3D positions from the dataset)",
    "spatial_side": "L3: at the moment of the event, which listed object is leftmost / rightmost from the wearer's viewpoint",
    "action_recognition": "L2: what action (verb + object) the event is",
    "event_object_role": "L2: which object is acted on, with which tool, to which destination in the event",
    "action_temporal_order": "L2: the order of two actions shown close together inside one sub-goal",
    "sound_action_binding": "L2: which action / object produced the sound heard",
    "sound_movement_binding": "L2: which object movement coincides with the sound",
    "sound_anchored_spatial_near": "L3: at the moment of a sound, which listed object is nearest to a reference object",
    "sound_anchored_spatial_side": "L3: at the moment of a sound, which listed object is leftmost / rightmost for the wearer",
}
REL_DEFS = {        # v33i:planner 只写这两类;object_continuity 由程序派生
    "causal_prerequisite": "the earlier event is a physical prerequisite of the later one (could not be done without it)",
    "hidden_state": "an appliance / container state was set in the earlier event and is not visible in the later segment; what is its state at the end of the later segment",
}
DEFAULT_SKILLS = list(SKILL_DEFS) + ["causal_prerequisite_reasoning", "hidden_state_inference"]


def build_input(task, skills=None):
    """task = {task_id, goal, sub_goals:[{idx,text,annotated_events?}]} -> planner 的 user JSON(与 sg.build_input 相同字段)。"""
    skills = [s for s in (skills or DEFAULT_SKILLS)]
    sgs = []
    for s in sorted(task["sub_goals"], key=lambda s: int(s["idx"])):
        d = {"idx": int(s["idx"]), "text": s["text"]}
        if s.get("annotated_events"): d["annotated_events"] = s["annotated_events"]
        sgs.append(d)
    return {"task_id": task["task_id"], "goal": task["goal"], "sub_goals": sgs,
            "skills": {s: SKILL_DEFS[s] for s in skills if s in SKILL_DEFS},
            "l3_relation_types": {k: v for k, v in REL_DEFS.items() if L3_REL_SKILL[k] in skills},
            "n_sub_goals": len(sgs)}


def validate(out, inp):
    """与 sg.validate 相同:裁掉越界 idx、未知 type / skill、非相邻 sub-goal 的 relation、越界 decision point;返回 (clean, warnings)。"""
    warn = []
    if not isinstance(out, dict) or not isinstance(out.get("sub_goals"), list):
        return None, ["no sub_goals list"]
    n = inp["n_sub_goals"]; allowed_sk = set(inp["skills"]); seen = set()
    clean = {"task_id": inp["task_id"], "goal": inp["goal"], "sub_goals": [], "relations": [], "decision_points": []}
    by_idx = {}
    for sg_ in out["sub_goals"]:
        if not isinstance(sg_, dict): continue
        try: idx = int(sg_.get("idx"))
        except Exception: continue
        if not (1 <= idx <= n): warn.append(f"sub_goal idx {idx} out of range"); continue
        evs = []
        for e in sg_.get("events") or []:
            if not isinstance(e, dict) or not e.get("description"): continue
            eid = str(e.get("event_id") or f"s{idx}e{len(evs) + 1}")
            if eid in seen: eid = f"s{idx}e{len(evs) + 1}_{len(seen)}"
            seen.add(eid)
            typ = str(e.get("type") or "action").lower()
            if typ not in EVENT_TYPES: typ = "action"
            sks = [s for s in (e.get("skills") or []) if s in allowed_sk]
            evs.append({"event_id": eid, "sub_goal": idx, "type": typ, "description": str(e["description"])[:200],
                        "objects": [str(x).lower()[:40] for x in (e.get("objects") or [])][:6], "verbs": [str(x).lower()[:30] for x in (e.get("verbs") or [])][:4],
                        "skills": sks, "relevance": str(e.get("relevance") or "")[:200],
                        "source_ids": [str(x) for x in (e.get("source_ids") or []) if isinstance(x, (str, int))][:6],
                        **({"enables": str(e["enables"]).split()[0],
                            "enabling_kind": (str(e.get("enabling_kind") or "").split() or ["access"])[0].lower()} if isinstance(e.get("enables"), str) and e["enables"].strip() else {})})
        ids_here = {x["event_id"] for x in evs}
        for x in evs:                                   # 11-08:enabling event 的 enables 只保留同一 sub-goal 内、不是自己的 event
            if x.get("enables") and (x["enables"] not in ids_here or x["enables"] == x["event_id"]): warn.append(f"{x['event_id']}: enables {x.pop('enables')!r} dropped"); x.pop("enabling_kind", None)
            if x.get("enabling_kind") not in (None, "safety", "access", "setup"): x["enabling_kind"] = "access"
        by_idx[idx] = {"idx": idx, "events": evs, "irrelevant": str(sg_.get("irrelevant") or "")[:200]}
    for s in inp["sub_goals"]:
        clean["sub_goals"].append(by_idx.get(s["idx"], {"idx": s["idx"], "events": [], "irrelevant": ""}))
        if s["idx"] not in by_idx: warn.append(f"sub_goal {s['idx']}: no events")
    ev_sg = {e["event_id"]: e["sub_goal"] for sg_ in clean["sub_goals"] for e in sg_["events"]}
    for r in out.get("relations") or []:
        if not isinstance(r, dict): continue
        typ = str(r.get("type") or "")
        evs = [str(x) for x in (r.get("events") or []) if str(x) in ev_sg]
        if typ not in L3_REL_SKILL: warn.append(f"relation type {typ!r} dropped"); continue
        if len(evs) < 2 or len({ev_sg[x] for x in evs}) < 2: warn.append(f"relation {r.get('rel_id')}: needs >= 2 events from different sub-goals"); continue
        if max(ev_sg[x] for x in evs) - min(ev_sg[x] for x in evs) != 1: warn.append(f"relation {r.get('rel_id')}: events must come from ADJACENT sub-goals (v16)"); continue
        clean["relations"].append({"rel_id": str(r.get("rel_id") or f"r{len(clean['relations']) + 1}"), "type": typ, "skill": L3_REL_SKILL[typ], "events": evs[:3],
                                   "ask": str(r.get("ask") or "")[:300], "answer_hint": str(r.get("answer_hint") or "")[:200]})
    for d in out.get("decision_points") or []:
        if not isinstance(d, dict): continue
        try: idx = int(d.get("idx"))
        except Exception: continue
        if 2 <= idx <= n + 1:
            clean["decision_points"].append({"idx": idx, "real": bool(d.get("real", True)), "why": str(d.get("why") or "")[:200]})
    return clean, warn


def jparse(text):
    t = (text or "").strip()
    if t.startswith("```"): t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    try: return json.loads(t)
    except Exception:
        i, j = t.find("{"), t.rfind("}")
        if i >= 0 and j > i: return json.loads(t[i:j + 1])
        raise


def call_llm(system, user_json, model, max_tokens=16384, api_key=None, backend=DEFAULT_BACKEND, base_url=None):
    """OpenAI 协议(NVIDIA 网关 / OpenRouter);temperature 0、JSON 输出。返回 (text, usage)。key 只从环境变量读。"""
    url, env, _ = BACKENDS[backend]
    key = api_key or os.environ.get(env) or (Path(os.environ.get(env + "_FILE", "")).read_text().strip() if os.environ.get(env + "_FILE") else None)
    if not key: raise SystemExit(f"set {env} (or {env}_FILE)")
    body = {"model": model, "temperature": 0.0, "max_tokens": max_tokens, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user_json}]}
    req = urllib.request.Request((base_url or url).rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    err = None
    for attempt in range(5):
        try:
            r = json.loads(urllib.request.urlopen(req, timeout=600).read())
            ch = r["choices"][0]; u = r.get("usage") or {}
            return ch["message"]["content"], {"tok_in": u.get("prompt_tokens"), "tok_out": u.get("completion_tokens"), "finish_reason": ch.get("finish_reason"), "model": r.get("model")}
        except Exception as e:
            err = f"{type(e).__name__}: {str(e)[:300]}"; time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"planner call failed: {err}")


def plan(task, model=None, skills=None, attempts=2, prompt="hdepic", **kw):
    model = model or BACKENDS[kw.get("backend", DEFAULT_BACKEND)][2]
    sys_p = Path(PROMPTS.get(prompt, prompt)).read_text()
    inp = build_input(task, skills)
    h = hashlib.sha1((sys_p + json.dumps(inp, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()[:10]
    rec = {"task_id": inp["task_id"], "prompt_hash": h, "model": model, "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "input": inp, "plan": None, "warnings": [], "usage": {}, "status": "failed"}
    last = None
    for attempt in range(attempts):
        try:
            text, u = call_llm(sys_p, json.dumps(inp, ensure_ascii=False), model, **kw)
            clean, warn = validate(jparse(text), inp)
            if clean is None: raise ValueError("; ".join(warn))
            rec.update(plan=clean, warnings=warn, usage=u, status="ok", raw_len=len(text)); break
        except Exception as e:
            last = f"{type(e).__name__}: {str(e)[:200]}"; rec["warnings"].append(f"attempt {attempt + 1}: {last}")
    if rec["plan"] is None: rec["error"] = last
    return rec


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("input"); ap.add_argument("-o", "--out"); ap.add_argument("--model", help="default depends on --backend")
    ap.add_argument("--backend", default=DEFAULT_BACKEND, choices=list(BACKENDS))
    ap.add_argument("--skills", help="comma list; default = all skills in SKILL_DEFS + L3 relation skills"); ap.add_argument("--validate-only", metavar="OUTPUT_JSON")
    ap.add_argument("--prompt", default="hdepic", help="hdepic, or a path to a prompt .md")
    a = ap.parse_args()
    task = json.load(open(a.input))
    if a.validate_only:
        raw = json.load(open(a.validate_only)); raw = raw.get("plan", raw)
        clean, warn = validate(raw, build_input(task, a.skills.split(",") if a.skills else None)); print(json.dumps({"warnings": warn, "plan": clean}, indent=1, ensure_ascii=False)); sys.exit(0)
    rec = plan(task, model=a.model, skills=a.skills.split(",") if a.skills else None, prompt=a.prompt, backend=a.backend)
    rec["prompt_variant"] = a.prompt
    s = json.dumps(rec, indent=1, ensure_ascii=False)
    (Path(a.out).write_text(s) if a.out else print(s))
    p = rec.get("plan") or {}
    print(f"[planner] {rec['status']}: {sum(len(x['events']) for x in p.get('sub_goals', []))} events, {len(p.get('relations', []))} relations, {len(p.get('decision_points', []))} decision points; warnings {len(rec['warnings'])}", file=sys.stderr)
