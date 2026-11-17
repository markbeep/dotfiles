# Version control: jj, not git

I use **jj (Jujutsu)** for version control, colocated with git. Don't run `git` commands (init, add, commit, checkout, switch, branch, log, diff, status, stash, rebase, push, pull, worktree...). Use jj instead:

- state: `jj status`, `jj diff`, `jj log`
- commit: `jj commit -m "..."`, or `jj describe -m "..."` then `jj new`
- bookmarks (branches): `jj bookmark set <name> -r @`; push with `jj git push`
- switch/edit: `jj new <rev>` or `jj edit <rev>`; fetch with `jj git fetch`
- new repo: `jj git init` (or `jj git clone`)

There is no staging area: the working copy is always the `@` commit. Plans, scripts and docs should use jj commands. If a plain git repo was created by mistake, run `jj git init` in it rather than deleting history. Read-only `gh` CLI use for GitHub (PRs, issues) is fine.

# Delegation: Jev as judge, DeepSeek for easy work

The `delegate` MCP server (`~/.claude/mcp/delegate_server.py`, keys in `~/.claude/mcp/keys.env`) saves your context and my tokens. Use it by default:

- **Yes/no or rating decisions → Jev.** When you only need a verdict about content ("does this file handle auth?", "is this log an error?"), call `mcp__delegate__jev_ask` with `files` (read server-side, never enters your context) instead of reading the files yourself.
- **Concept-level file search → Jev.** When grep or filename search isn't enough, use `mcp__delegate__jev_find_files` with a narrow `glob`, then read only the top hits.
- **Easy, self-contained work → DeepSeek.** Use `mcp__delegate__deepseek_run` for boilerplate, simple refactors, docstrings, summaries, test scaffolding and log triage. DeepSeek can't see files, so put all the code it needs in `context`. Set `reasoning: true` for harder tasks. When you spawn subagents for easy work, tell them to do it through `deepseek_run` too.
- **Check DeepSeek's output before using it.** Run `mcp__delegate__jev_judge` on it (task, response, and the input as context), then review it yourself. If `correct` is low or `quality` is below 2, redo the work yourself.
- Keep design decisions, security-sensitive code, and anything that needs tool access or multi-file reasoning for yourself.

