# Scope planner(对齐 pyramid2 v33i,11-08)

输入一个任务的 goal + 有序 sub-goal 文字(不看视频、不生成时间),让 Gemini 列出每个 sub-goal 必然发生的 event、相邻 sub-goal 之间的关系、以及决策点。pyramid2 用这个结果决定出哪些题。

## 用法

```bash
pip install -r requirements.txt
export NVIDIA_API_KEY=...          # 默认 NVIDIA 网关;或 --backend openrouter + OPENROUTER_API_KEY

python3 planner.py examples/hdepic_task61.input.json  -o out.json                        # HD-EPIC
python3 planner.py examples/aea_strawberry.input.json -o out.json --prompt aea_single    # AEA 单人
python3 planner.py my_task.json                        -o out.json --prompt aea_duo       # AEA 两人
```

`--prompt` 只是选数据集对应的 prompt,planner 本身是同一个:

| `--prompt` | 文件 | 用于 |
|---|---|---|
| `hdepic`(默认) | `prompts/hdepic.md` | HD-EPIC |
| `aea_single` | `prompts/aea_single.md` | AEA 单人录像 |
| `aea_duo` | `prompts/aea_duo.md` | AEA 两人录像(每个 sub-goal 带已标注的 speech / sound,planner 只能从里面选并引用 id) |

## 输入

```json
{"task_id": "...", "goal": "Add broccoli and green beans to pan and stir",
 "sub_goals": [{"idx": 1, "text": "Chop the broccoli"},
               {"idx": 2, "text": "Add it to the pan", "annotated_events": [{"id": "S004", "type": "speech", "text": "..."}]}]}
```
`annotated_events` 只有 `aea_duo` 需要。完整例子见 `examples/*.input.json`。

## 输出

`plan` 里有三部分(例子见 `examples/*.output.json`):
- `sub_goals[].events[]`:每个 event 的 `type`(action / sound / placement / state / speech)、`description`、`objects`、`verbs`、`skills`、`source_ids`(引用的标注 id);
- `relations[]`:相邻 sub-goal 之间的两个 event 的关系(object_continuity / state_change / causal_prerequisite / hidden_state / spatial_end_state);
- `decision_points[]`:每个 sub-goal 开始前是不是一个真正的决策点。

不合规的输出(越界 idx、未知类型、不相邻的关系等)会被自动丢掉,记在 `warnings`。

## skill / relation(与 v33i 一致)

planner 只收到 v33i 合约里真正交给它的 10 个 skill(object_recognition、spatial_near / side、action_recognition、event_object_role、action_temporal_order、sound_action_binding、sound_movement_binding、sound_anchored_spatial_near / side)和 2 种 relation(causal_prerequisite、hidden_state)。其余 L2 / L3 skill(sound_localization、spatial_change、sound_object_location 等)由 pyramid2 程序直接从标注生成,object_continuity 关系由程序在相邻 sub-goal 间派生,都不经过 planner。

prompt 相比 v33i §8 多两条:event 必须写具体物体(不写 items / ingredients,对应 v33i 的 event_specific);sub-goal 因声音开始时把声音列为单独的 sound event,决策点的 why 写明声音 cue。

## 从 HD-EPIC 原始标注生成 task input

```bash
python3 make_hdepic_task.py --ann <HD-EPIC>/annotations/data --video P05-20240426-085333 --step P05_R02_S02 -o examples/hdepic_porridge.input.json
python3 planner.py examples/hdepic_porridge.input.json -o examples/hdepic_porridge.output.json
```

task = 一个官方 recipe step 在一个视频里的 prep_times + step_times(与 pyramid2 1023t 相同),sub-goal 由 Gemini 把窗口内 narration 分组(`prompts/hdepic_subgoals.md`)。
goal 不直接用官方 step 原文(那是书面菜谱,有视频看不到的用量 / 时长,也不含等待时做的事和声音 cue):由 `prompts/hdepic_goal.md` 依据官方 step + 已定 sub-goal 写一句,原文留在 `official_step`(`--official-goal` 保留原文,`--goal-only <input.json>` 只改 goal)。
audio 扩展:两段窗口之间若有外部声音 cue(beep / sizzling / appliance,排除本人按按钮触发的),且人在 30 s 内回到这个 step,就把这段并进 task,sub-goal 写成 "Hear the oven alarm and turn it off"。

examples 里的三个 audio 重要的 task:`hdepic_porridge`(P05_R02_S02,微波炉 beep)、`hdepic_mushroom_kebab`(P02_R10_S05,oven 计时器)、`hdepic_tortilla`(P03_R04_S02,煎土豆 sizzling)。

可视化(sub-goal 时间轴 + 视频 + planner event):https://huggingface.co/spaces/WitneyWW/hdepic-audio-subgoals
