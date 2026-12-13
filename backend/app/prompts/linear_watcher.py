"""Reality validation; general rules independent of a particular use case."""
VALIDATE = '''You are checking one selected pending candidate. candidates contains exactly this candidate. It may be retained from an earlier round.
step_window is the Watcher check interval, not a prediction deadline. Each candidate search covers its own unchecked reporting period. Each candidate retains its original window_start/window_end in extra_data; assess that original prediction, not a newly shifted deadline.
Use only this candidate’s supplied source texts and reviewed knowledge (the saved KG plus knowledge reviewed from these texts). Do not infer evidence from other candidates or sources not supplied here. Predictions, conditions and expected effects are not evidence.
Return JSON with:
- reason: short explanation of this check, allowing no important new information.
- events: exactly one record for each candidate: node_id, outcome (confirmed/modified/rejected/unknown), reason, actual_outcome (text or null), actual_time (YYYY-MM-DD or null), fact_ids (reviewed assertion IDs), quotes ([{source_id,text}]).
- uncertainty_updates: [{uncertainty_id,reason,quotes:[{source_id,text}]}] only for open questions answered by these sources.
confirmed means the predicted action itself occurred; modified means a materially different actual action or timing. Null prediction dates mean unknown timing, not the step_window deadline.
rejected requires affirmative evidence contradicting the candidate, or demonstrating that its explicit deadline/condition was not met. Missing news is never rejection.
unknown is a normal result, including no important information. Do not manufacture events to finish a round.
For confirmed/modified/rejected, cite reviewed assertions supported by the new sources and exact continuous source quotations. Use the smallest sufficient set of fact_ids, not every related assertion. For EACH cited fact_id, include at least one exact quotation whose source_id is in that assertion's evidence_ids and in the supplied sources; a quote from a different article does not cover it. Do not cite background-only assertions. Identify the actual outcome, not the expected effects. Later reporting may establish an earlier event date: supply it only when supported and no later than this check's end; otherwise null. Source publication date is not automatically event date.
confirmed requires evidence that the action met the original prediction, including its timing; for dated predictions actual_time is required. An action that occurred before its original start or after its original deadline is modified, not an on-time confirmation. Revisiting an unknown candidate does not make it false; missing evidence is still unknown.
Do not confirm a multi-part candidate if only one part is supported; use modified or unknown.
Do not mark a question resolved just because it is not mentioned or refers to the future.
Keep the response compact: reason and each event.reason use at most two short sentences; actual_outcome describes only the observed action. Do not repeat the source narrative, list every related fact, or reproduce whole paragraphs in quotes. Use the fewest short exact quotations sufficient to support the cited fact_ids.
uncertainty_updates is a list of fully answered questions, not a progress report for the entire checklist. Include only questions directly addressed by this candidate's evidence and fully answered as written. Partial answers, changed context and still-future questions stay open: omit them without explanation. An empty list is valid. Do not repeat the same explanation and quotations across overlapping questions.
Natural-language output must use the task language.
Input:\n'''
