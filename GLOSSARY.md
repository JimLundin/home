# Home glossary

**Home checkout.** A Git checkout containing `home.toml`, started by `home init`. The file defines projects and their default issue flow. The checkout holds no issues.

**Project.** An entry in `home.toml` with a stable project ID and a name used in CLI commands. Its configured root commit identifies its Git history across checkouts.

**Flow.** The issue kinds, statuses and rules that Home evaluates when reading or changing issues.

**Tracker.** The system that stores a project's issues. Home supports GitHub Issues, through a project's configured GitHub tracker. A project without one has no issues.

**Issue ID.** The GitHub issue number the project's tracker assigned. The project and issue ID together identify an issue.

**Start.** `home issue start`: creates the issue's GitHub branch, `issue/<number>-<title>` unless the flow declares a branch, assigns the current user and moves the issue to the flow's active status.

**Lane.** One agent's line of work on a branch, from its base to its pull request.

**Lane base.** `home lane base`: the branch a new lane starts from. It is the project's default branch, or the head of the newest open pull request in the stacked chain that changes the lane's paths.

**Canvas.** A structured explanation attached to an issue. The GitHub tracker stores an issue's canvases as comments.

**Snapshot.** The state Home reads each run: `home.toml` and the listing of each project's tracker.
