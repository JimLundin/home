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
home lane base my-project
home project access my-project
```

Run `home init` in the folder that becomes the home. It writes `home.toml` with a [starter flow](src/home/starter.toml) and a project for each repository below the folder, and gives each GitHub repository its tracker, and its board when a GitHub token is set. `home repos scan` does the same for repositories added later. `home issue list` shows the issues of every project as a table, `home issue show` reads one, `home issue assign` assigns it, and `home issue start` creates its GitHub branch, assigns you and moves it to the flow's active status. `home lane base` prints the branch a new lane starts from: the tip of the project's merge queue, or the default branch when the queue is empty. Running `home` without arguments prints the command list from a home checkout.

## Stats

```sh
home stats collect
home stats query "select repo, event, count(*) from runs group by 1, 2"
```

`collect` reads Claude Code transcripts and, run from inside a home, each GitHub project's runs, jobs, pull requests, queue events and issue changes into `~/.local/share/home/stats.duckdb`. Each run reads on from where the last one stopped. `query` prints the result of any SQL query against that store.

## GitHub token

Home reads one token from `GH_TOKEN`, else `GITHUB_TOKEN`, the variables the `gh` CLI also reads. Without it, commands that reach GitHub refuse with `no GitHub token`; `home project access my-project` reports what the token can reach.

## Checks

The Python package follows the Python profile of [Standards](https://github.com/JimLundin/standards). From a Standards checkout, run:

```sh
python/check.sh commit /path/to/home
```
