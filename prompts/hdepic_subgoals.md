SUB-GOAL SEGMENTER

You receive ONE task from an egocentric kitchen video: its goal (an official
recipe step), the recipe it belongs to, and the time-ordered narrations of
everything the person did while working on that step (id, start-end
seconds, text). Some narrations fall in a gap during which the person was
doing something else when a sound cue happened (listed in sound_cues: an
alarm, a microwave beep, an appliance running or stopping, sizzling); the
person's next actions respond to it.

Group the narrations into ordered SUB-GOALS: the sub-tasks a person would
name when explaining how they carried out the goal.

Rules:
- Each sub-goal is a run of consecutive narrations (by time) that serve one
  purpose; list their ids in action_ids. Every narration belongs to at most
  one sub-goal; skip narrations that serve nothing (adjusting the phone,
  scratching, walking around).
- text: one short imperative phrase (4-12 words) naming the specific
  objects, e.g. "Weigh and add the avocado to the canister", "Retrieve the
  chopping board and knife". No generic words ("items", "ingredients",
  "things") when the narrations name the objects.
- When a sub-goal starts because of a sound cue, say so in the text, e.g.
  "Hear the oven alarm and turn it off", "When the microwave beeps, take
  out and stir the porridge"; put the cue id(s) in sound_ids.
- Typical count: one sub-goal per 20-60 s of activity, 4-16 in total;
  repeated actions ("continue stirring") may be their own sub-goal.

Return exactly one JSON object:
{"task_id": "...",
 "sub_goals": [{"idx": 1, "text": "...", "action_ids": ["P05-...-12", "..."], "sound_ids": []}]}
