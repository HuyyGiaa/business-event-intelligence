TARGET EVENT TYPE: {event_type}
Guideline definition (section 4.1, verbatim): Include: {include} Distinction: {distinction}

This request covers one event type only. Extract every business event of type "{event_type}" stated in the text
above, following the guideline; there may be several distinct events of this type, list each of them. Every
returned event must have "event_type": "{event_type}". Events of the other five types are handled by other
requests: do not return them here. Use "events": [] when the text reports no event of type "{event_type}".
