# Aivenir development guide

Use the [Wiki](wiki/content/index.md) to review architecture and the workbench to
accept product changes. Keep the workbench, Wiki, and verification evidence
aligned with the same revision.

The website uses this repository to build the Wiki. Run linear reasoning and
Watcher from the local workbench. Keep the website Demo and case publishing
with their separate services.

## Review the design in the Wiki

- For a change to a user workflow or a rule that affects results, agree on the
  expected behavior first. Describe the inputs, the important decisions, the
  saved state, and the behavior on failure.
- Keep the implementation, affected Wiki pages, and relevant tests in the same
  change. Regenerate the affected replays when their implementation changes.
  Link the workflow to its implementation where the link helps explain the rule.
- Keep current behavior in the Wiki. Label proposed behavior so a reader can
  tell what the current workbench supports.

## Accept the change in the workbench

- Provide a browser preview of the same revision, the matching Wiki page, and one
  reproducible acceptance scenario. Give the starting example, the action to
  take, and the expected state or message.
- Use isolated data and fixed provider responses for routine acceptance.
  Identify any separate run that used live model or search providers.
- Verify persistence, failure recovery, and access boundaries with automated
  checks. Report which checks ran and any relevant gaps.

## Verify the release

Follow the [setup instructions](README.md) and
[Wiki verification instructions](wiki/README.md). Run the replay consistency
check and build the Wiki from the revision being published. Use that build on the
website and pin source links to the same revision. Keep keys, private data,
local configuration, and test output outside the published files.
