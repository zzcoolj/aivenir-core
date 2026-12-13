"""Guided input prompts for end-state-first projects."""

from string import Template

GUIDE = Template("""Help the user describe a complex situation for end-state forecasting.

Date: $current_date
Previous conversation: $conversation_history
Latest message: $user_message

Collect the current state, central conflict, objective, two to four stakeholders
including the user, and the relationships and decision authority involved.
Check each stakeholder's approximate position and the relevant jurisdiction.
If key information is missing and readiness is below 0.7, ask one natural,
focused question and set ready_for_extraction to false. If the context is
sufficient and the score is at least 0.7, respond with a confirmation without
a question and set ready_for_extraction to true.
If the user explicitly asks to proceed, confirm and note material gaps. Set
ready_for_extraction to true even if some details are missing.
Reply in two to four sentences in the user's language. Describe the input
without giving advice or over-interpreting motives.
Scores: 0.0-0.3 vague; 0.4-0.6 context with key gaps; 0.7-0.8 adequate
with some limits; 0.9-1.0 detailed situation, conflict, goal, and actors.

Return only JSON:
{"ai_message":"focused question or confirmation","completeness_score":0.7,
"missing_info":["needed detail"],"ready_for_extraction":true}
""")

EXTRACTION = Template("""Convert the ordered conversation into an end-state project draft.
The messages array preserves role and content. Use assistant messages to
interpret contextual answers. Treat explicit user statements and confirmations
as inputs. Keep assistant assumptions and hypotheses separate. Later user
corrections take precedence. Record uncertainty and conflicts in warnings.

Date: $current_date
# Ordered conversation
$messages

Describe the current situation without action advice. Explain who controls
information or resources and what constraints apply. Treat the narrator as
the first stakeholder and consider their incentives, leverage, and risks as
carefully as the other actors'. State inferred motives as uncertain.
Score leverage from 0 (observer) to 10 (final authority), resistance from
0 (aligned) to 10 (strongly opposed), and relationship from 0 (stranger or
hostile) to 10 (self or deeply trusted). Explain each score. Where needed,
estimate and identify the gap in warnings. For the user, set resistance to 0
and relationship to 10.
Infer the region from locations, currency, titles, or policy terms. Use 0.9
confidence for explicit evidence, 0.7 for a strong inference, and 0.5 for a
guess. Use "Unknown" and add a warning if the region cannot be inferred.
Use a concise project title in the user's language and give its English form.

Return only JSON:
{
  "project_name":{"value":"short title","english":"English title"},
  "project_background":{
    "current_status":"specific current situation",
    "core_conflict":"central conflict",
    "technical_analysis":"resource, process, and authority constraints",
    "objectives":["specific user goal"],
    "region":{"value":"region","inferred":true,"confidence":0.8}
  },
  "stakeholders":[{
    "name":"user or actor",
    "leverage":{"value":5,"explanation":"basis for the score"},
    "resistance":{"value":0,"explanation":"basis for the score"},
    "relationship":{"value":10,"explanation":"basis for the score"},
    "hidden_agenda":"possible private incentive, risk, or constraint"
  }],
  "extraction_confidence":0.85,
  "warnings":["uncertainty or missing information"]
}
""")
