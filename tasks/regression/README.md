# Regression tasks

One task per failure seen before (production incident, client report, earlier eval run).
Every regression task must pass every attempt, or the gate fails.

Create one with:

    evalkit new-task regression/<short-name> --origin "<ticket / incident / trial path>"

See docs/WRITING_TASKS.md and docs/RUNBOOK.md.
