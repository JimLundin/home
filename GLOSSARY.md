# Home glossary

**Home checkout.** A Git checkout containing `home.toml`. The file defines projects and their default issue flow. The checkout also holds the issues for projects that use the Markdown tracker.

**Project.** An entry in `home.toml` with a stable project ID and a name used in CLI commands. Its configured root commit identifies its Git history across checkouts.

**Flow.** The issue kinds, statuses and rules that Home evaluates when reading or changing issues.

**Tracker.** The system that stores a project's issues. Home uses the Markdown tracker by default and can use GitHub Issues for a project with a configured GitHub tracker.

**Issue ID.** A value assigned by the project's tracker, such as a Markdown slug or a GitHub issue number. The project and issue ID together identify an issue.

**Canvas.** A structured explanation attached to an issue. The issue's tracker stores its canvases as files or GitHub comments.

**Snapshot.** A captured state of project files used by version control operations such as comparison and installation.
