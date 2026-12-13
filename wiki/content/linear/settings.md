# Linear settings

The brief supplies the starting date, prediction horizon, and a daily or
weekly check interval. Watcher uses that interval to decide when to check.
A candidate may have its own prediction dates or unknown timing.

A project's settings include controls for the maximum rounds and branches,
and the search budget for a check. Save them from the workbench. Model and
provider preferences are separately managed by the backend runtime settings.
The configuration file sets the shipped defaults. Local configuration can
override supported settings.

Initialization needs a configured web search provider and model. Watcher
needs a running backend and explicitly enabled project checks. After a
failed check, use the retry control in the workbench.

[Parameter schema](../../../backend/app/services/linear_parameters.py) · [Runtime settings](../../../backend/app/services/runtime_settings.py) · [Defaults](../../../config.yaml)
