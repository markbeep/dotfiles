---
name: jj-not-git
description: "Version this project with jj, never run git commands"
condition: "\"command\"\\s*:\\s*\"[^\"]*\\bgit\\s+(?:-[^\\s\"]+\\s+)*(?:init|add|commit|checkout|switch|branch|log|diff|status|rev-parse|worktree|config|clone|push|pull|fetch|merge|rebase|reset|restore|stash|tag|remote)\\b"
scope: "tool"
---

This project uses **jj (Jujutsu)** for version control. Never run `git init`, `git add`, `git commit`, `git checkout`, `git branch`, `git log`, `git status`, `git diff`, `git worktree`, or any other `git` command.

Use the jj equivalents:

- init/colocate: `jj git init` (or `jj git clone`)
- state: `jj status`, `jj diff`, `jj log`
- commit: `jj commit -m "..."` (or `jj new` after describing: `jj describe -m "..."`)
- branch/bookmark: `jj bookmark set <name> -r @`
- edit/switch: `jj edit <rev>`

Plans, scripts and docs must specify jj commands, not git. If a git repository was created by mistake, migrate with `jj git init` instead of deleting history.
