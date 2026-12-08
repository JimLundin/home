# Home

Home manages projects and issues from a Git checkout containing a `home.toml` file. It reads and writes issues, canvases and milestones through each project's configured GitHub tracker. Home does not commit to the checkout.

See the [glossary](GLOSSARY.md) and [architecture decisions](docs/adr/README.md).

## History

Home was extracted from Conductor as a Rust workspace and rewritten in Python, as [decision 2](docs/adr/0002-home-is-written-in-python.md) records. [Decision 3](docs/adr/0003-what-home-leaves-behind.md) lists what the rewrite left behind. The Rust source is in the Git history before its removal.

## Install

Install [uv](https://docs.astral.sh/uv/) and run:

```sh
uv tool install git+https://github.com/JimLundin/home.git
```

Run the installed `home` from your home checkout or any directory below it.

```sh
home check
home repos
home issue list --status active
home issue show my-project 12 --web
home issue start my-project 12
home project access my-project
```

Run `home init` in the folder that becomes the home. It writes `home.toml` with a [starter flow](src/home/starter.toml) and a project for each repository below the folder, and gives each GitHub repository its tracker, and its board when a GitHub token is set. `home repos scan` does the same for repositories added later. `home issue list` shows the issues of every project as a table, `home issue show` reads one, `home issue assign` assigns it, and `home issue start` creates its GitHub branch, assigns you and moves it to the flow's active status. Running `home` without arguments prints the command list from a home checkout.

## Stats

`home stats collect` adds workflow metrics to one DuckDB store, `~/.local/share/home/stats.duckdb`, and `home stats query "<sql>"` prints a query's result as a table. Both work from any folder. Each collector reads on from where its last run stopped. The agent collector reads this machine's Claude Code transcripts into `agent_sessions`: one row per session and sub-agent with its project, task description, first and last timestamps, tool calls and token counts, and none of the messages. Run from inside a home, the GitHub collector reads every GitHub project's workflow runs into `runs`, the jobs of each newly completed run into `jobs`, its changed pull requests into `pulls`, and each one's merge-queue entries, exits and merge into `queue_events`. Its first run starts at the beginning of the current UTC day; later runs re-read each run still in progress until it completes. A merge-queue run's `pr` comes from its `gh-readonly-queue/<base>/pr-<n>-<sha>` branch. GitHub's REST timeline gives no reason for leaving the queue, so `reason` stays empty.

## GitHub token

Home reads one token from `GH_TOKEN`, else `GITHUB_TOKEN`, the variables the `gh` CLI also reads. Without it, commands that reach GitHub refuse with `no GitHub token`; `home project access my-project` reports what the token can reach.

## Checks

The Python package follows the Python profile of [Standards](https://github.com/JimLundin/standards). From a Standards checkout, run:

```sh
python/check.sh commit /path/to/home
```
