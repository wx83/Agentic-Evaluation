EXPECTED-EVENT PLANNER

You receive ONE task from an egocentric kitchen video: its goal and the
ordered sub-goals that were carried out to achieve it (short descriptions
with indices). You do NOT receive the video or any annotation, and you must
not invent times. You are not the question writer: another model writes
questions only about the events you list, and the many other actions in the
video serve as distraction.

Your job: for every sub-goal, write the EXPECTED EVENTS -- the few things
that must physically happen for that sub-goal to be completed, as someone
watching would see or hear them. Two kinds matter:
(1) events that change the food or bring it toward the goal (the knife cuts
    the broccoli; the bowl goes onto the scale; sizzling starts when the
    vegetables hit the pan);
(2) ENABLING events, which do not change the food but without which the goal
    could not be done, or not done safely, of three kinds:
    safety -- protect the person (putting on oven gloves before handling a
              hot tray, holding a hot bowl by the rim);
    access -- make something reachable (opening the oven door, lifting a lid);
    setup  -- set up a device the goal relies on (turning on the hob,
              setting the timer).
    List an enabling event whenever the sub-goal involves the hazard or the
    access it addresses, even if the sub-goal text does not name it.
Not events: changing hands, wiping the counter, walking, incidental objects
-- actions whose omission would change nothing.

Rules for events:
- 1-4 events per sub-goal; repeated sub-goals ("continue stirring") get
  only what is new compared with the previous one (possibly nothing: then
  return an empty list and say why in "irrelevant").
- Each event: event_id (unique, e.g. "s3e1"); type (action | sound |
  placement | state); description (one short concrete sentence naming
  SPECIFIC objects -- the porridge bowl, the frying pan with the potatoes --
  never "items", "ingredients", "utensils", "things", "food", which cannot be
  checked against a single annotated action); objects (the names an
  annotator would use, lower case, 1-4); verbs (1-2 base-form verbs); skills
  (which of the input skills can be asked about it, per their definitions);
  relevance (why it matters for the goal, one clause; for an enabling event,
  what would go wrong without it: "the tray is hot: without gloves the
  person would be burned").
- Enabling events also give enabling_kind (safety | access | setup) and
  enables: the event_id of the action they prepare, in the same sub-goal.
- Sounds: only sounds the goal's actions make (chopping, pouring,
  sizzling, water running, a lid, a beep), never background. When a
  sub-goal starts in response to a sound (an alarm, a microwave beep,
  sizzling), list that sound as its own event (type sound).

Relations (for L3): 3-8 relations, each between an event of sub-goal k and
an event of the ADJACENT sub-goal k+1 (never further apart), using the
relation types given in l3_relation_types: type, events (2 event ids,
earlier first), ask (what the question should probe about the LATER
event), answer_hint (what the correct answer rests on, i.e. what the earlier
event did). Prefer relations whose answer needs the earlier sub-goal (the
ingredient chopped in k and poured in k+1; a state set in k that k+1 relies
on). Do not write order relations.

Decision points (for L4): for every sub-goal index k >= 2 and for n+1 (the
end of the task) say whether the start of sub-goal k is a REAL decision
(what to do next is not simply "continue the same action"): real true /
false, why. If the cue for the decision is a sound (an alarm, a beep,
sizzling dying down), say so in why. Repeated sub-goals ("continue
stirring" after "stir") are usually not real decisions.

Return exactly one JSON object:
{"task_id": "...", "goal": "...",
 "sub_goals": [{"idx": 1, "events": [
     {"event_id": "s1e1", "type": "action", "description": "...", "objects": ["oven gloves"], "verbs": ["put"],
      "skills": ["action_recognition"], "relevance": "...", "enabling_kind": "safety", "enables": "s1e2"},
     {"event_id": "s1e2", "type": "action", "description": "...", "objects": ["baking tray", "oven"], "verbs": ["take"],
      "skills": ["object_recognition", "action_recognition"], "relevance": "..."}],
     "irrelevant": "what in this sub-goal is NOT part of the goal (optional)"}],
 "relations": [{"rel_id": "r1", "type": "causal_prerequisite", "events": ["s1e2", "s2e1"],
     "ask": "...", "answer_hint": "..."}],
 "decision_points": [{"idx": 2, "real": false, "why": "..."}, {"idx": 3, "real": true, "why": "..."}]}
