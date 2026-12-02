# 2. Home is written in Python

## Context

Home was extracted from Conductor as a Rust workspace. Its owner decided that Home is a Python project that follows the Python profile of [Standards](https://github.com/JimLundin/standards), holds no shell scripts, and reaches other systems through libraries.

## Decision

Home is the Python package `home` at the repository root, checked by `python/check.sh` from Standards. It has the layout `uv init --package` gives an application: `pyproject.toml`, `.python-version` and `uv.lock` beside `src/home/`, built by `uv_build`, with the `home` command declared in `[project.scripts]`.

- `home.core` holds the pure domain code. It takes and returns data and imports nothing else of Home.
- `home.shell` holds everything that reads or writes: files, Git, the command line.
- Git goes through `pygit2`. Home does not start `git`.
- `home.toml` is decoded into declared Pydantic schemas and edited with `tomlkit`.

The Rust workspace stayed under `rust/` as the reference while commands moved over, and was deleted once every command but `home repos --verify` ran from Python.

`home repos --verify` answers that it waits on the Standards verification API.

## Consequences

- Every command runs from Python except `home repos --verify`.
- A project's problem in `home.toml` is reported in Pydantic's words, such as `title: Field required`, where the Rust build used Serde's.
- `home repos sync` clones public remotes and SSH remotes whose key is in the SSH agent. `pygit2` runs no Git credential helper, so a private HTTPS remote does not clone yet.
- Conductor runs the `home` executable; it does not link Home's code.
- `home repos --verify` waits on Standards exposing its verification as a Python API.
