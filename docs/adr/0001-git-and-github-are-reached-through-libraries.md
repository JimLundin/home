# 1. Git and GitHub are reached through libraries

## Context

Home reads and writes Git repositories and GitHub trackers. After the extraction from Conductor, `home status`, `home verify`, `home sync` and `home scan` still ran the `git` executable and parsed its output.

## Decision

Home reaches Git and GitHub through libraries. It does not start `git` or `gh`, and it does not parse their output.

- In Python, Git goes through `pygit2`.
- In the Rust workspace under `rust/`, Git goes through `git2` and GitHub through `octocrab`.

Tests build their Git fixtures with the same library.

## Consequences

- Home runs without a `git` executable on `PATH`.
- A checkout's state is computed from the repository, so it does not depend on the installed Git's output format.
- Cloning uses the credentials the library can reach. [Decision 2](0002-home-is-written-in-python.md) lists what that leaves out in Python.
- Two commands in the Rust build still start a program: `orchestrator home` hands a fleet command to Conductor, and `bash <profile>/check.sh` runs a project's verification profile. Neither has moved to Python.
