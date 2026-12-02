# 4. Home is a thin, opinionated layer over GitHub

## Context

After the move to Python, Home talks only to GitHub. Anything Home does that GitHub or the `gh` CLI already does is code to keep that adds nothing.

## Decision

Home is a thin, clearly opinionated wrapper over GitHub that developers reach for instead of `gh` for everyday issue work. It earns its place only through what plain `gh` lacks:

- one home that names every project and finds their checkouts;
- a declared flow (kinds, stages, statuses, relations and rules) that every write is checked against;
- canvases: diagrams and prose attached to issues;
- checks across all projects at once.

Everything else uses GitHub's own features and data where they exist (issue types, sub-issues, dependencies, milestones, project boards, labels, comments), rather than Home keeping its own copy or format of the same information.

## Consequences

- A feature is kept only if it adds information or opinion that `gh` does not give.
- Where Home stores data GitHub could hold natively, Home moves to the native feature.
