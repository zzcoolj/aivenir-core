# Initialization replay

The example asks whether a fictional open-source project, Atlas, will publish
version 0.4 this month. One fictional release plan supplies the authority to
publish, a review requirement, and a submission record.

The fixture supplies search results and model responses. The actual
initialization route receives the form, validates it, reads the source, reviews
the extraction, and returns a draft. The save route stores the draft in an
in-memory database, and a read confirms that the saved `linear_input` matches it.

Click a diagram node or select a specific execution to inspect its input and
output. Clicking an underlined variable opens its exact field path. The graph
viewer shows the knowledge nodes and supporting evidence. The review question
stays open and the initialization does not create any predicted events.

The original input, provider fixtures, and generator are in
[record_public_wiki.py](../../../backend/scripts/record_public_wiki.py).
