# 3. What Home leaves behind in Rust

## Context

The Rust workspace carried everything Home did inside Conductor. Moving to Python is the moment to keep only what a standalone Home needs.

## Decision

The Python build does not take these over. They stay in `rust/` until it is deleted, and then they are gone.

- **Session workspaces.** Preparing, capturing, installing, comparing and releasing Git worktrees for agent sessions, the version-control backend registry, branch ownership and `home project capabilities`. Only Conductor drives these.
- **Fleet bridge.** Handing a command to `orchestrator home` on a host that has joined a Conductor fleet, and the fleet credential resolver. Conductor runs `home`; Home does not run Conductor.
- **Operation journal.** Durable records of multi-step operations and `home project operation-status`.
- **Host issue cache.** The on-disk cache of tracker issues behind `--offline`, with its freshness and coverage reporting. A GitHub-tracked project is read from GitHub each time.
- **Windows credential store.** Project credentials are read from `project-credentials.toml` only.
- **Markdown tracker.** Issues, canvases and milestones kept as files in the home checkout, with their local ids, and the commits Home made for them. A project's issues live in its GitHub tracker.

The Python build keeps issues, flows, milestones, canvases, the GitHub tracker, GitHub board setup, the repos commands, skills, and the warnings about files that `home.toml` retired.

Code ported ahead of its command carries an `unused` exception. When the last command has moved, any module still needing that exception is deleted, not excused.

## Consequences

- `--offline` and `--data-dir` leave the issue commands.
- `home project capabilities` and `home project operation-status` leave the command list.
- A GitHub-tracked project needs the network for every read.
- A project without a GitHub tracker has no issues, canvases or milestones.
- The home checkout holds `home.toml`, skills and `AGENTS.md`; Home no longer commits to it.
