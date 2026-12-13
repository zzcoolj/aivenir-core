# Linear reasoning replay

The recorder uses the saved initialization from the Atlas example. It runs the
actual save, start, graph, and project API routes in an isolated database.
Generation and judgment are supplied by English fixtures.

The fixtures propose three events. The review accepts one. The event appears
in the saved reasoning graph with status `pending`. The app retains the
original initialization unchanged and saves the basis on the root.

The execution flowchart and saved event graph are separate views. The starting
node appears as soon as the program creates it. A model output appears as a
saved event only after the save step. Raw inputs, outputs, and judge responses
are available in the step details.

[Recorder implementation](../../../backend/scripts/validate_linear_reasoning.py)
