# Architecture decisions

This workspace was extracted from [Conductor at commit `4188c6577`](https://github.com/JimLundin/conductor/tree/4188c6577fa40e6c68d2ba0d3ab3b8141d5b7940). The decisions below are recorded in Conductor's published ADRs.

- [Domain ownership and client link composition](https://github.com/JimLundin/conductor/blob/4188c6577fa40e6c68d2ba0d3ab3b8141d5b7940/docs/adr/0003-domains-own-their-types-and-the-link-composes-them.md)
- [Version control, issue tracking and repository hosting backends](https://github.com/JimLundin/conductor/blob/4188c6577fa40e6c68d2ba0d3ab3b8141d5b7940/docs/adr/0005-project-operations-use-git-and-hosting-backends.md)
- [Canvas store](https://github.com/JimLundin/conductor/blob/4188c6577fa40e6c68d2ba0d3ab3b8141d5b7940/docs/adr/0006-canvases-are-kept-behind-a-store.md)
- [Tracker ownership of issue canvases](https://github.com/JimLundin/conductor/blob/4188c6577fa40e6c68d2ba0d3ab3b8141d5b7940/docs/adr/0007-an-issue-s-tracker-keeps-its-canvases.md)

Record new decisions about the standalone Home CLI, its domain model, and its backend contracts in this directory. Record decisions about Conductor's host, client link, and browser app in Conductor's ADRs.

- [1. Git and GitHub are reached through libraries](0001-git-and-github-are-reached-through-libraries.md)
- [2. Home is written in Python](0002-home-is-written-in-python.md)
- [3. What Home leaves behind](0003-what-home-leaves-behind.md)
- [4. Home is a thin, opinionated layer over GitHub](0004-home-is-a-thin-opinionated-layer-over-github.md)
