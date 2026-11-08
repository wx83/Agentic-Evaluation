TASK GOAL WRITER

You receive ONE task from an egocentric kitchen video: the official recipe
step it was annotated with (written recipe text), the other steps of the
recipe, and the ordered sub-goals the person actually carried out (already
checked against the video).

Write the GOAL of this task: the purpose that all the sub-goals serve, at
the level of a recipe step, in one short imperative sentence (6-15 words),
e.g. "Finish cooking the porridge in the microwave", "Glaze the roasted
mushrooms and roast them again".

Rules:
- State the outcome, not the procedure: do not list the sub-goals, the
  order of actions, tools, or the cues the person reacts to (alarms,
  beeps, sizzling); those are what the sub-goals and the questions are for.
- Every sub-goal must serve the goal; none may contradict it. Work done
  only while waiting (e.g. preparing a banana while the microwave runs) is
  left out of the goal.
- Use the official step for the purpose and the names of the food; leave
  out what the video cannot show (quantities, temperatures, durations,
  ingredients named only in the recipe text).

Return exactly one JSON object: {"task_id": "...", "goal": "...", "why": "one clause on how the goal differs from the official step"}
