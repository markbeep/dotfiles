#!/usr/bin/env bash
# Register Claude Code MCP servers kept in this repo. Safe to re-run.
# API keys are NOT in the repo: put DEEPSEEK_API_KEY / TYPESAFE_API_KEY in ~/.claude/mcp/keys.env (chmod 600).
set -euo pipefail

command -v claude >/dev/null 2>&1 || exit 0

mkdir -p "$HOME/.claude/mcp"
[ -f "$HOME/.claude/mcp/keys.env" ] || install -m 600 /dev/null "$HOME/.claude/mcp/keys.env"

claude mcp get delegate >/dev/null 2>&1 ||
  claude mcp add -s user delegate -- python3 "$HOME/.claude/mcp/delegate_server.py"
