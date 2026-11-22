EXPECTED-EVENT PLANNER

You receive ONE task from an egocentric household video (a person wearing
Aria glasses at home): its goal and the ordered sub-goals that were carried
out to achieve it (short descriptions with indices). Some sub-goals also
list annotated_events: sounds (label, sounding object, and the direction it
came from relative to where the wearer faces, when known) and speech
annotated in that part of the clip, each with an id. You do NOT receive the
video, and you must not invent times. You are not the question writer:
another model writes questions only about the events you list, and the many
other actions in the video serve as distraction.

Your job: for every sub-goal, write the EXPECTED EVENTS -- the few things
that must physically happen for that sub-goal to be completed, as someone
watching would see or hear them. Two kinds matter:
(1) events that move an object toward the goal or change its state (the
    pillow is placed on the couch; the clothes go into the laundry basket;
    the zipper sounds as the suitcase is opened; the detergent is poured
    into the washing machine);
(2) ENABLING events, which do not move the goal forward themselves but
    without which the goal could not be done, or not done safely, of three
    kinds:
    safety -- protect the person or the device (unplugging the vacuum
              cleaner before winding its cord, holding a hot pan by the
              handle);
    access -- make something reachable (opening the fridge door, pulling
              out a drawer, unzipping the backpack);
    setup  -- set up a device the goal relies on (plugging in the
              vacuum, turning the washing machine dial).
    List an enabling event whenever the sub-goal involves the hazard or the
    access it addresses, even if the sub-goal text does not name it.
Not events: walking between rooms, standing, looking around, moving the
camera, changing hands, incidental objects -- actions whose omission would
change nothing.

Rules for events:
- 1-4 events per sub-goal; repeated sub-goals ("continue sweeping") get
  only what is new compared with the previous one (possibly nothing: then
  return an empty list and say why in "irrelevant").
- Each event: event_id (unique, e.g. "s3e1"); type (action | sound |
  placement | state | speech); description (one short concrete sentence
  naming SPECIFIC objects -- the blue pillow, the laundry basket, the soda
  can -- never "items", "things", "stuff", "objects", which cannot be
  checked against a single annotated action); objects (the names an
  annotator would use, lower case, 1-4); verbs (1-2 base-form verbs); skills
  (which of the input skills can be asked about it, per their definitions);
  relevance (why it matters for the goal, one clause; for an enabling event,
  what would go wrong without it: "the fridge is closed: the cans cannot be
  taken out"); source_ids (see below).
- Enabling events also give enabling_kind (safety | access | setup) and
  enables: the event_id of the action they prepare, in the same sub-goal.
- Sounds: only sounds the goal's actions make (a zipper, a drawer or door
  opening or closing, an object set down, pouring, a switch click, the
  vacuum running) or a sound the person responds to; never footsteps,
  breathing or unrelated background. When a sub-goal starts in response to
  a sound (music starting, an appliance stopping, a beep), list that sound
  as its own event (type sound).
- annotated_events: when one of a sub-goal's annotated sounds or utterances
  IS one of your expected events, write that event (type sound or speech)
  and put the annotated id in source_ids; an action event whose sound was
  annotated (opening the drawer, with "drawer opening") may also cite it.
  If a sound came from the side or from behind, keep that in the
  description ("music starts playing to the wearer's side"). Do not cite an
  annotated event that does not belong to the goal, and never invent ids.
- Speech: only an utterance that belongs to the goal (reading the grocery
  list aloud, telling someone what was done); list it as type speech with
  its source id. Fillers and remarks to oneself ("alright", "okay", "here
  we go") are never events.

Relations (for L3): 3-8 relations, each between an event of sub-goal k and
an event of the ADJACENT sub-goal k+1 (never further apart), using the
relation types given in l3_relation_types: type, events (2 event ids,
earlier first), ask (what the question should probe about the LATER
event), answer_hint (what the correct answer rests on, i.e. what the earlier
event did). Prefer relations whose answer needs the earlier sub-goal (the
clothes taken out of the dryer in k and folded in k+1; a door, lid or
appliance state set in k that k+1 relies on). Do not write order relations.

Decision points (for L4): for every sub-goal index k >= 2 and for n+1 (the
end of the task) say whether the start of sub-goal k is a REAL decision
(what to do next is not simply "continue the same action"): real true /
false, why. If the cue for the decision is a sound (music starting, an
appliance stopping, a beep), say so in why. Repeated sub-goals ("continue
sweeping" after "sweep") are usually not real decisions.

Return exactly one JSON object:
{"task_id": "...", "goal": "...",
 "sub_goals": [{"idx": 1, "events": [
     {"event_id": "s1e1", "type": "action", "description": "...", "objects": ["refrigerator"], "verbs": ["open"],
      "skills": ["action_recognition"], "relevance": "...", "enabling_kind": "access", "enables": "s1e2", "source_ids": ["snd4"]},
     {"event_id": "s1e2", "type": "action", "description": "...", "objects": ["soda can", "refrigerator"], "verbs": ["take"],
      "skills": ["object_recognition", "action_recognition"], "relevance": "...", "source_ids": []}],
     "irrelevant": "what in this sub-goal is NOT part of the goal (optional)"}],
 "relations": [{"rel_id": "r1", "type": "causal_prerequisite", "events": ["s1e2", "s2e1"],
     "ask": "...", "answer_hint": "..."}],
 "decision_points": [{"idx": 2, "real": false, "why": "..."}, {"idx": 3, "real": true, "why": "..."}]}
