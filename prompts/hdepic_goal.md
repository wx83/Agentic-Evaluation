TASK GOAL WRITER

You receive ONE task from an egocentric kitchen video: the official recipe
step it was annotated with (written recipe text), the other steps of the
recipe, and the ordered sub-goals the person actually carried out (already
checked against the video), some of which start because of a sound cue.

Write the GOAL of this task: one sentence (12-30 words) saying what the
person accomplishes across ALL the sub-goals, as someone watching the video
would put it.

Rules:
- Cover what the sub-goals do, from the first to the last; do not add
  anything the sub-goals do not show (quantities, temperatures, durations,
  ingredients named only in the recipe text).
- Use the official step for the purpose and the names of the food (the
  porridge, the roasted mushrooms), not for details.
- When a sound cue starts part of the work (an oven alarm, a microwave
  beep, sizzling), name it in the goal ("when the oven alarm goes off, ...").
- Work that belongs to another recipe step but is done while waiting (e.g.
  preparing a banana while the microwave runs) is mentioned only as what
  the person does while waiting.
- Imperative mood, like a recipe instruction ("Take the mushrooms out when
  the oven alarm sounds, ...").

Return exactly one JSON object: {"task_id": "...", "goal": "...", "why": "one clause on how the goal differs from the official step"}
