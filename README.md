# Home

Home manages projects and issues from a Git checkout containing a `home.toml` file. It can keep issues as Markdown in the checkout or read and write issues through a configured GitHub tracker. Home commits changes it makes to the checkout.

See the [glossary](GLOSSARY.md) and [architecture decisions](docs/adr/README.md).

## Python and Rust

Home is moving from Rust to Python, as [decision 2](docs/adr/0002-home-is-written-in-python.md) records. The Python package at the repository root runs `home repos`, `home repos sync`, `home repos scan` and `home skills`. The Rust workspace under `rust/` runs every command and stays until the Python package does too.

## Install

For the Python build, install [uv](https://docs.astral.sh/uv/) and run:

```sh
uv tool install git+https://github.com/JimLundin/home.git
```

For the Rust build, install [rustup](https://rustup.rs/). On Ubuntu, install `build-essential`, `pkg-config` and `libssl-dev` for the native Git dependencies. From a checkout of this repository, run:

```sh
cargo install --locked --path rust/crates/home-cli
```

Run the installed `home` from your home checkout or any directory below it.

```sh
home check
home repos
home issue list my-project --offline
home project capabilities my-project
```

Running `home` without arguments prints the command list from a home checkout. The [flow fixture](rust/crates/home/src/flow/test-flow.toml) shows the tables a home can use to define its issue flow.

## GitHub credentials

Home uses the host data directory already used by Conductor. On Linux this defaults to `${XDG_DATA_HOME:-$HOME/.local/share}/conductor`. Some commands accept an explicit directory. Use `home project access my-project [data-dir]` to check access.

On a standalone Unix host, store credentials in `project-credentials.toml` in that directory. The process user must own the file and limit its permissions to that user. On Windows, use Windows Credential Manager under the service `Conductor project credential`. The account is the canonical host data directory, a vertical bar and the credential reference.

On a Conductor fleet member, Home uses the `orchestrator` executable on `PATH` for commands that use the fleet data directory. Install or update Conductor to a version that provides `orchestrator home`. Conductor resolves the project credentials while running the command.

## Checks

The Python package follows the Python profile of [Standards](https://github.com/JimLundin/standards). From a Standards checkout, run:

```sh
python/check.sh commit /path/to/home
```

For the Rust workspace, run from `rust/`:

```sh
cargo fmt --all --check
cargo clippy --locked --workspace --all-targets
cargo test --locked --workspace
```
