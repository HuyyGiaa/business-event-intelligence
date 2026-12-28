ARTICLE
Title: {title}
Content:
{content}

EVENTS ALREADY EXTRACTED BY THE MAIN SYSTEM (kept as they are):
{events}

CANDIDATE EVENT PROPOSED BY A SECOND SYSTEM:
{candidate}

Decide whether the candidate should be added to the event list. ACCEPT only if all of the following hold:
1. it is a business event under the guideline (a concrete occurrence, decision, change, announcement or
   specific plan stated in the article; not background, an opinion, a forecast or a figure that only describes
   a state);
2. its event_type is the correct type for its central action under the guideline;
3. its evidence states that event;
4. it is not the same event as one of the already extracted events (same action reported again, rephrased or
   retyped); a different occurrence of the same type is a different event.
Otherwise REJECT. Participants are not part of the decision.
Answer with one JSON object: {{"reason": "<one or two short sentences>", "decision": "ACCEPT" | "REJECT"}}.
