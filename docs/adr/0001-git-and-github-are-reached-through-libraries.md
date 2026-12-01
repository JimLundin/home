# 1. Git and GitHub are reached through libraries

## Context

Home reads and writes Git repositories and GitHub trackers. After the extraction from Conductor, most of that work already went through `git2` and `octocrab`, but `home status`, `home verify`, `home sync` and `home scan` still ran the `git` executable and parsed its output. `home-files` also carried Conductor's whole table of Git command lines, of which Home used three.

## Decision

Home reaches Git through `git2` and GitHub through `octocrab`. All Git access lives in `vcs-git2`; no other crate links a Git library or starts `git`. `home-files` only reads and writes files.

Home starts another program only where that program is the boundary itself:

- `orchestrator home`, to hand a fleet command to Conductor.
- `bash <profile>/check.sh`, to run a project's own verification profile.

Tests may still run `git` to build fixtures and to check Home's results against Git's own.

## Consequences

- Home runs without a `git` executable on `PATH`.
- `home sync` clones with the user's Git configuration: credential helpers for HTTPS and the SSH agent for SSH. It does not prompt for a password or passphrase, and it does not read `~/.ssh/config`.
- A checkout's state is computed from the repository rather than parsed from `git status --porcelain=v2`, so it does not depend on the installed Git's output format.
