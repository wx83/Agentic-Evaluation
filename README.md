# Scope planner(最新版):Method E → expected-event planner

把 HD-EPIC 一段录像拆成 **goal → sub-goal**:段 = 官方 recipe step(数据集自带的 ground truth),sub-goal = Gemini 在这个 step 里拆出来的小目标;然后 expected-event planner 给每个 sub-goal 写出必然发生的 event。pyramid2 只对这些 event 出题。

## 怎么做

1. 每个官方 recipe step 当成一段,把这个 step 时间段里的官方 narration 按时间排好。
2. 交给 Gemini 3.1 Pro(temperature 0),让它给出:这段的 overall goal、若干 sub-goal(每个引用自己的 narration id,4–20 条为宜)、和这个 step 无关的 narration。
3. 不在任何 step 里的 narration(加上第 2 步判成无关的)按时间每 120 条一组,用同一个 prompt 再分组。
4. 模型只引用 narration id,不写时间;sub-goal 的起止时间由程序从官方 narration 抄。

prompt 原文在 `method_e.py` 开头。做法参照 EgoPlan-Bench2(用 Ego4D 的段落 summary 分段,再在段内提 goal),这里用 HD-EPIC 的 recipe step 代替 summary。

## 用法

```bash
pip install -r requirements.txt
export OPENROUTER_API_KEY=sk-or-...        # 或 export METHOD_E_BACKEND=nvidia NVIDIA_API_KEY=...
python3 method_e.py --annot /path/to/hd-epic/annotations/data --video P08-20240617-184909 -o out/P08-20240617-184909
python3 method_e.py --stats out/          # 对一批输出算 metrics
```

输出 `out/<video>/merged.json`:`goals[]` 里每个 sub-goal 有 `description`、`action_ids`、`segment`(官方 step id,或 `nostep_xx`)、`start_s` / `end_s`、`n_actions`、`n_interruptions_gt60s`。

## 完整流程(11-08 最新)

```bash
pip install -r requirements.txt
export METHOD_E_BACKEND=nvidia NVIDIA_API_KEY=...       # 或 OPENROUTER_API_KEY(默认 backend);planner 用 --backend 选
ANN=<HD-EPIC>/annotations/data; V=P02-20240211-182630; STEP=P02_R10_S05
python3 method_e.py --annot $ANN --video $V --audio-gaps --enabling-actions --only-steps $STEP -o out_gap_en/$V   # 1. sub-goal
python3 task_from_method_e.py out_gap_en/$V/merged.json $STEP --annot $ANN -o tasks_gap_en/${V}__$STEP.input.json   # 2. task
python3 planner.py tasks_gap_en/${V}__$STEP.input.json -o tasks_gap_en/${V}__$STEP.plan.json                         # 3. expected event
python3 ground_events.py tasks_gap_en/${V}__$STEP.input.json tasks_gap_en/${V}__$STEP.plan.json --annot $ANN -o tasks_gap_en/${V}__$STEP.grounded.json   # 4. 对到标注
```

1. **`method_e.py`**:Method E(上文),prompt 与 pyramid2 相同。两个可选项只往 user message 追加说明,system prompt 不变:
   - `--audio-gaps`:Method E 只取 step 时间窗里的 narration,「在做别的事时听到 alarm → 回来处理」那段常落进 no-step 窗口。打开后,外部声音 cue(beep / sizzling / appliance,开始前 2.5 s 内没有按按钮 / 拧旋钮的 narration)落在这个 step 的两段窗口之间(或第一段前 30 s 内)、且人在 cue 结束后 30 s 内回到这个 step 时,把 [cue − 5 s, 下一段开始] 里还没归入任何 step 的 narration 并进这个 step;并把这一段的外部 cue 列给模型,sub-goal 因声音开始时在描述里写出来("Hear the oven alarm and take the trays out")。
   - `--enabling-actions`:戴手套、开烤箱门、掀盖子、开火这类 enabling / safety 动作归它服务的 sub-goal,不判成 unrelated;防烫 / 防割的写进描述("put on oven gloves, and take the hot trays out")。
   - `--only-steps S1 S2`:只跑指定 step(不跑 no-step 窗口),用于快速测试。
2. **`task_from_method_e.py`**:取 Method E 在这个 step 上的全部 sub-goal(按开始时间排序)。goal 默认用 Method E 的 overall_goal(比官方原文抽象,不含用量 / 时长),`--official-goal` 改用官方原文;官方原文总是留在 `official_step`。`--annot` 时标出每个 sub-goal 里的外部声音 cue(只用于查看)。
3. **`planner.py` + `prompts/hdepic.md`**:expected-event planner(pyramid2 第二步),只看 goal + sub-goal 文字,写每个 sub-goal 必然发生的 event、相邻 sub-goal 之间的 L3 关系、L4 决策点。
   - 输入与 v33i 一致:10 个 skill(object_recognition、spatial_near / side、action_recognition、event_object_role、action_temporal_order、sound_action_binding、sound_movement_binding、sound_anchored_spatial_near / side)+ 2 种关系(causal_prerequisite、hidden_state);其余 skill 由程序从标注生成,object_continuity 由程序派生。
   - event 分两类:改变食物 / 推进 goal 的,和 **ENABLING** event(不改变食物,但没有它做不成或不安全),后者带 `enabling_kind`(safety:戴手套、捏碗边端热碗 / access:开烤箱门、掀盖子 / setup:开火、设计时器)和 `enables`(它准备的同 sub-goal event);sub-goal 涉及这种危险 / 前提时即使文字没写也要列。pyramid2 合约 `l2_enabling_pairs: true` 时,safety 对在 L2 action_temporal_order 里优先出,问「What did the wearer do just before taking the hot trays out of the oven?」;access 对不优先(太简单、重复)。
   - 其它规则:event 写具体物体(不写 items / ingredients);因声音开始的 sub-goal 把声音列成 sound event,决策点 why 写明声音 cue。
4. **`ground_events.py`**(pyramid2 sg.match_events 的简化版):action / placement / state → 同 sub-goal 内物体和动词类(put / place / insert / wear,take / remove / pick / lift ……)都对得上的 narration,反义类(put / take、open / close)不算;sound → sub-goal 时间段内类别对得上的声音标注。对不上的 event 在 pyramid2 里不出题。

## 三个 audio 重要的 task(11-08)

| 目录 | 做法 |
|---|---|
| `out/` + `tasks/` | Method E(整段录像) |
| `out_gap/` + `tasks_gap/` | + `--audio-gaps` |
| `out_gap_en/` + `tasks_gap_en/` | + `--audio-gaps --enabling-actions`(推荐) |
| `tasks_gap_p/` | 对照:audio gap 的 sub-goal + 新 planner prompt,Method E 不加 enabling |

对上标注的 event / planner event(sound 对上 / sound event):

| task | Method E | + audio gap | + audio gap + enabling |
|---|---|---|---|
| `P05-20240426-085333__P05_R02_S02` porridge(微波炉 beep) | 9/11(1/2) | 9/9(2/2) | 11/12(2/2) |
| `P02-20240211-182630__P02_R10_S05` mushroom kebab(oven 计时器) | 8/10(0/0) | 11/12(2/3) | 13/14(2/2),safety 对 3(每次碰热烤盘前戴手套) |
| `P03-20240216-185832__P03_R04_S02` tortilla(sizzling) | 17/20(1/1) | 18/20(5/5) | 31/33(0/0) |

Method E 和 planner 每个版本各自重跑(temperature 0,但调用之间仍有差异),所以版本间的差别不全来自选项本身(如 tortilla 第三版的 sub-goal 没写 sizzling)。

可视化(三种做法并排,event 落在视频时间轴上,safety 对显示会出的 L2 题):Space `WitneyWW/hdepic-audio-subgoals`(私有)。

## 例子(`examples/`)

每个文件 = 真实发给 Gemini 的输入 + 它的原始返回 + 最终带时间的 sub-goal。

| 文件 | 官方 step | narration → sub-goal |
|---|---|---|
| `P08-20240617-184909__P08_R07_S06.json` | Slice onion, chili pepper, and bell pepper and place to side | 30 → 3(切洋葱 / 切辣椒 / 去籽切甜椒) |
| `P06-20240510-090328__P06_R01_S01.json` | Mix the uttapam pancake mix into water in a bowl until a smooth batter is prepared and set it aside for 10-15 minutes. | 92 → 8 |
| `P03-20240218-190556__P03_R02_S01.json` | Wash potatoes, peel and cut them into small cubes | 107 → 9 |

## Metrics(50 段录像的输出,`metrics.json`)

| | 官方 step 内 | 不在 step 里 |
|---|---|---|
| sub-goal 数 | 1281 | 1999 |
| 每个 sub-goal 的 narration 数(中位 / p10–p90) | 10 / 4–17 | 10 / 5–18 |
| 每个 sub-goal 时长(中位 / p10–p90) | 29.5 s / 10–122 s | 24.1 s / 8–96 s |
| narration 数在 4–20 内 | 94% | 96% |
| 中间被打断 > 60 s | 9.8% | 8.5% |

259 个官方 step,每个拆成的 sub-goal 数中位 4(1–21)。sub-goal 是模型候选,未人工核验。

## 为什么选 E(10-21 / 10-22 和 A–D 的对比)

同 3 段录像(P08 / P06 / P03)上比了 5 种做法:

| 方法 | 做法 | goal 怎么来 |
|---|---|---|
| A | EgoPlan 式层级 prompt,每 120 条 narration 一窗 | 全部由 Gemini 分 |
| B | A 的分窗 + 12 个官方 EgoPlan 例子做 few-shot | 全部由 Gemini 分 |
| C | task 级 few-shot,出整道菜级的 goal | 全部由 Gemini 分 |
| D | A 的 prompt + 12 个 EgoPlan-Bench2 例子 | 全部由 Gemini 分 |
| **E** | 按官方 recipe step 分段,step 内再拆 | **goal = 官方 step,只有 sub-goal 由 Gemini 分** |

- 选 E 是因为结构:上层 goal 直接是数据集的 ground truth,不用模型猜;下层 sub-goal 颗粒度和 EgoPlan 一致(中位 10 条 narration、约 30 s)。
- Gemini 盲评(每次比两种分法哪个更好,46 段)里 E 输给 A(5 : 41)、B(3 : 43)、D(3 : 43)。主要原因是盲评按时间窗口比,而 E 按 recipe step 分组,一个 step 的时间本来就散在录像各处,所以被判「不连续 / 交错」;盲评也在各方法里都抓到描述里的幻觉。盲评结果只说明 E 的分组不按时间连续,不说明 goal 结构更差。

对比页:Space `WitneyWW/hdepic-goal-gen-ab-1021`(私有,五种方法逐视频并排);E 的说明页:Space `WitneyWW/hdepic-method-e-1022`(私有)。

## AEA 版(11-09):subset_solo20

同一结构(sub-goal → task → planner → grounding)搬到 AEA(`WitneyWW/AEA-annotations` 的 `subset_solo20/`,20 个单人 task clip):

```bash
source /home/ubuntu/av_eval/p2env.sh; export METHOD_E_BACKEND=nvidia
R=<AEA-annotations>/subset_solo20; S=loc1_script5_seq3_rec1__s0
python3 aea_method_e.py --root $R --seg $S --audio-gaps --enabling-actions -o out_aea_gap_en                    # 1. sub-goal(不给 --seg 跑全部 20 个)
python3 task_from_aea.py out_aea_gap_en/$S/merged.json -o tasks_aea_gap_en/$S.input.json                         # 2. task
python3 planner.py tasks_aea_gap_en/$S.input.json -o tasks_aea_gap_en/$S.plan.json --backend nvidia --prompt aea  # 3. expected event
python3 ground_events_aea.py tasks_aea_gap_en/$S.input.json tasks_aea_gap_en/$S.plan.json -o tasks_aea_gap_en/$S.grounded.json   # 4. 对到标注
```

和 HD-EPIC 的差别:

| | HD-EPIC | AEA |
|---|---|---|
| 段 / summary | 官方 recipe step | 一个 task clip,summary = clip goal(选 clip 时 Gemini 写的,未核验) |
| narration | 官方 narration | `legacy/narration.json` 自动 caption(稀疏,clip 内 3–28 条),每个 sub-goal 2–8 条为宜 |
| `--audio-gaps` | step 窗口之间的外部 cue → 人回到这个 step | clip 开始前 30 s 内的外部 cue(音乐 / 吸尘器 / 家电 / 提示音,排除本人开关和开关门)→ 并进 [cue − 5 s, clip 开始] 的 caption;段内 cue 带 SRP-PHAT 方向(front / side / behind)列给模型 |
| `--enabling-actions` | 戴手套、开烤箱门、开火 | 开冰箱门 / 抽屉、拉开拉链、插电 / 开开关、拔掉吸尘器再绕线 |
| planner prompt | `prompts/hdepic.md` | `prompts/aea.md`:同一规则,家居例子;sub-goal 带 `annotated_events`(声音:类别 / 发声物体 / 方向;speech,去掉口头禅),planner 选中时写进 `source_ids`(pyramid2 sg.py 对 AEA 的做法) |
| grounding | narration + HD-EPIC Sounds | caption(-ing 形式先还原)+ `source_ids` 指向的声音 / speech;action 对不上 caption 时用它引用的声音时间 |

时间一律是 clip 视频秒(`index.json` 的 `clip_start_sec` 同一时间基)。examples:`examples/aea_*.json`(真实 Gemini 输入 + 原始返回 + 带时间的 sub-goal)。

结果(20 个 clip,`--audio-gaps --enabling-actions`,Gemini 3.1 Pro,未人工核验):60 个 sub-goal(每 clip 1–5),257 条 caption 中 32 条判无关;135 个 event(action 117 / placement 16 / sound 1 / speech 1),其中 37 个 enabling;对上标注 109/135(caption 76,经 source_ids 的声音 33)。

- 外部 cue 很少:20 个 clip 只有 2 个有(clip 1 开始前的音乐触发 audio gap 并进 2 条 caption;clip 2 侧面的音乐 / 吸尘器),planner 都判成背景、没写成 cue —— 单人录像里声音大多是本人手上发出的。
- 声音主要通过 action event 的 `source_ids` 引用(80 个 event 引用了 147 条 annotated event 里的一部分),很少单独写 sound event。
- 对不上的 26 个多是 caption 太稀疏(拔插头、坐下、关洗衣机门没有对应 caption)。
