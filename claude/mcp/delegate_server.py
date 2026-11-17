#!/usr/bin/env python3
"""Minimal stdio MCP server (stdlib only) that lets Claude delegate work to DeepSeek.

Keys are read from the environment, falling back to ~/.claude/mcp/keys.env
(KEY=value lines). Never hardcode keys in this file.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

KEYS_FILE = Path.home() / ".claude" / "mcp" / "keys.env"
PROTOCOL_VERSION = "2024-11-05"


def load_key(name: str) -> str | None:
    if os.environ.get(name):
        return os.environ[name]
    if KEYS_FILE.exists():
        for line in KEYS_FILE.read_text().splitlines():
            k, _, v = line.strip().partition("=")
            if k == name and v:
                return v.strip().strip('"').strip("'")
    return None


def deepseek_run(args: dict) -> str:
    key = load_key("DEEPSEEK_API_KEY")
    if not key:
        raise RuntimeError(f"DEEPSEEK_API_KEY not set (env or {KEYS_FILE})")
    model = "deepseek-reasoner" if args.get("reasoning") else "deepseek-chat"
    messages = []
    if args.get("system"):
        messages.append({"role": "system", "content": args["system"]})
    user = args["prompt"]
    if args.get("context"):
        user = f"{user}\n\n<context>\n{args['context']}\n</context>"
    messages.append({"role": "user", "content": user})
    body = json.dumps({"model": model, "messages": messages, "stream": False}).encode()
    req = urllib.request.Request(
        "https://api.deepseek.com/chat/completions",
        data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"DeepSeek HTTP {e.code}: {e.read().decode(errors='replace')[:500]}")
    text = data["choices"][0]["message"]["content"]
    u = data.get("usage", {})
    return f"{text}\n\n[deepseek {model} · in {u.get('prompt_tokens')} / out {u.get('completion_tokens')} tokens]"


DEFAULT_JUDGE_QUESTIONS = {
    "correct": {
        "type": "noul",
        "instructions": "The response correctly and completely accomplishes the task, with no factual or logical errors.",
    },
    "quality": {
        "type": "score",
        "instructions": "Rate the overall quality of the response for the given task.",
        "criteria": ["Wrong or unusable", "Partly right, needs significant fixes", "Mostly right, minor fixes", "Correct and ready to use"],
    },
}


MAX_FILE_CHARS = 12000
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".cache", "target", ".next"}


def jev_call(state, questions, model=None) -> dict:
    key = load_key("TYPESAFE_API_KEY")
    if not key:
        raise RuntimeError(f"TYPESAFE_API_KEY not set (env or {KEYS_FILE})")
    body = json.dumps({"model": model or "jev-latest", "state": state, "questions": questions}).encode()
    base = os.environ.get("TYPESAFE_BASE_URL", "https://api.typesafe.ai")
    req = urllib.request.Request(
        f"{base}/v1/systemone",
        data=body,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Jev HTTP {e.code}: {e.read().decode(errors='replace')[:500]}")


def read_text(path: Path) -> str | None:
    try:
        raw = path.read_bytes()[: MAX_FILE_CHARS * 4]
    except OSError:
        return None
    if b"\0" in raw[:4096]:
        return None  # binary
    text = raw.decode(errors="replace")
    return text if len(text) <= MAX_FILE_CHARS else text[:MAX_FILE_CHARS] + "\n...[truncated]"


def format_answers(data: dict) -> str:
    lines = []
    for name, a in data["answers"].items():
        if a["type"] == "noul":
            lines.append(f"{name}: P(yes)={a['noul']:.2f}")
        elif a["type"] == "score":
            lines.append(f"{name}: score={a['score']:.2f} (confidence {a['confidence']:.2f}) legend={json.dumps(a['legend'])}")
        else:
            lines.append(f"{name}: {json.dumps(a)}")
    u = data.get("usage", {})
    lines.append(f"[jev {data.get('model')} · in {u.get('input_tokens')} / out {u.get('output_tokens')} tokens]")
    return "\n".join(lines)


def jev_judge(args: dict) -> str:
    state = {"task": args["task"], "response": args["response"]}
    if args.get("context"):
        state["context"] = args["context"]
    return format_answers(jev_call(state, args.get("questions") or DEFAULT_JUDGE_QUESTIONS, args.get("model")))


def jev_ask(args: dict) -> str:
    state = {}
    if args.get("text"):
        state["text"] = args["text"]
    for p in args.get("files") or []:
        content = read_text(Path(p).expanduser())
        state[f"file:{p}"] = content if content is not None else "[unreadable or binary]"
    if not state:
        raise RuntimeError("Provide `text` and/or `files`.")
    return format_answers(jev_call(state, args["questions"], args.get("model")))


def jev_find_files(args: dict) -> str:
    from concurrent.futures import ThreadPoolExecutor

    root = Path(args.get("root") or ".").expanduser().resolve()
    pattern = args.get("glob") or "**/*"
    limit = int(args.get("max_files") or 60)
    candidates = []
    for p in root.glob(pattern):
        if len(candidates) >= limit:
            break
        if p.is_file() and not (SKIP_DIRS & set(p.relative_to(root).parts)):
            candidates.append(p)
    if not candidates:
        return f"No files matched {pattern!r} under {root}"
    question = {"relevant": {
        "type": "noul",
        "instructions": f"This file is relevant to the following need: {args['query']}",
    }}

    def score(p: Path):
        content = read_text(p)
        if content is None:
            return None
        try:
            data = jev_call({"path": str(p.relative_to(root)), "content": content}, question, args.get("model"))
            return data["answers"]["relevant"]["noul"], p, data.get("usage", {}).get("input_tokens", 0)
        except Exception as e:
            return -1.0, p, f"error: {e}"

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = [r for r in ex.map(score, candidates) if r is not None]
    results.sort(key=lambda r: r[0], reverse=True)
    top = int(args.get("top") or 10)
    lines = [f"{prob:.2f}  {p.relative_to(root)}" + (f"  ({tok})" if isinstance(tok, str) else "") for prob, p, tok in results[:top]]
    total = sum(t for _, _, t in results if isinstance(t, int))
    lines.append(f"[jev scored {len(results)} files under {root} · {total} input tokens on Jev, none in your context]")
    if len(candidates) >= limit:
        lines.append(f"[stopped at max_files={limit}; narrow `glob` or raise max_files]")
    return "\n".join(lines)


TOOLS = {
    "jev_ask": {
        "fn": jev_ask,
        "description": (
            "Fast, cheap judge for any yes/no or rating decision (Jev). Use instead of reading content yourself when "
            "you only need a verdict: 'does this file handle auth?', 'is this log an error?', 'rate how relevant'. "
            "Pass `files` (paths; the server reads them so the content never enters your context) and/or `text`. "
            "questions: {name: {type:'noul', instructions:'statement to test'}} -> P(yes) in [0,1], or "
            "{name: {type:'score', instructions, criteria:[level0, level1, ...]}} -> expected level."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "questions": {"type": "object", "description": "Named TypeSafe questions (noul or score)."},
                "files": {"type": "array", "items": {"type": "string"}, "description": "Paths read server-side (truncated to 12k chars each)."},
                "text": {"type": "string", "description": "Inline content to judge."},
                "model": {"type": "string", "description": "Jev model, default jev-latest."},
            },
            "required": ["questions"],
        },
    },
    "jev_find_files": {
        "fn": jev_find_files,
        "description": (
            "Find files relevant to a need by having Jev score each candidate file's content in parallel. Returns a "
            "ranked list of paths with relevance probabilities; file contents never enter your context. Use when "
            "grep/filename search isn't enough (concept-level search). Narrow with `glob` to keep it fast."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "What you're looking for, in plain language."},
                "root": {"type": "string", "description": "Directory to search (default: cwd)."},
                "glob": {"type": "string", "description": "Glob relative to root, e.g. 'src/**/*.py' (default '**/*')."},
                "max_files": {"type": "integer", "description": "Max candidates to score (default 60)."},
                "top": {"type": "integer", "description": "How many results to return (default 10)."},
                "model": {"type": "string"},
            },
            "required": ["query"],
        },
    },
    "jev_judge": {
        "fn": jev_judge,
        "description": (
            "Have Jev (TypeSafe AI judge model) evaluate a response, e.g. DeepSeek output, before you use it. "
            "Default questions return `correct` (probability the response is correct) and `quality` (0-3 score). "
            "Pass custom `questions` in TypeSafe format for other checks: {name: {type: 'noul', instructions}} or "
            "{name: {type: 'score', instructions, criteria: [level0, level1, ...]}}."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "The task the response was meant to do."},
                "response": {"type": "string", "description": "The response to judge."},
                "context": {"type": "string", "description": "Optional input code/text the task referred to."},
                "questions": {"type": "object", "description": "Optional custom TypeSafe questions."},
                "model": {"type": "string", "description": "Jev model, default jev-latest."},
            },
            "required": ["task", "response"],
        },
    },

    "deepseek_run": {
        "fn": deepseek_run,
        "description": (
            "Delegate a self-contained, low-risk task to DeepSeek (cheaper model). Good for boilerplate, "
            "simple refactors, docstrings, summaries, test scaffolding, log triage. DeepSeek cannot see files "
            "or run tools: include all needed code/text in `context`. Always review the output before using it."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "The task instruction."},
                "context": {"type": "string", "description": "Code or text DeepSeek needs."},
                "system": {"type": "string", "description": "Optional system prompt."},
                "reasoning": {"type": "boolean", "description": "Use deepseek-reasoner for harder tasks."},
            },
            "required": ["prompt"],
        },
    },
}


def respond(id_, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": id_}
    if error:
        msg["error"] = error
    else:
        msg["result"] = result
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        req = json.loads(line)
        method, id_ = req.get("method"), req.get("id")
        if id_ is None:  # notification
            continue
        if method == "initialize":
            respond(id_, {
                "protocolVersion": req.get("params", {}).get("protocolVersion", PROTOCOL_VERSION),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "delegate", "version": "0.1.0"},
            })
        elif method == "tools/list":
            respond(id_, {"tools": [
                {"name": n, "description": t["description"], "inputSchema": t["inputSchema"]}
                for n, t in TOOLS.items()
            ]})
        elif method == "tools/call":
            p = req["params"]
            tool = TOOLS.get(p["name"])
            if not tool:
                respond(id_, error={"code": -32602, "message": f"unknown tool {p['name']}"})
                continue
            try:
                out = tool["fn"](p.get("arguments", {}))
                respond(id_, {"content": [{"type": "text", "text": out}]})
            except Exception as e:
                respond(id_, {"content": [{"type": "text", "text": f"Error: {e}"}], "isError": True})
        elif method == "ping":
            respond(id_, {})
        else:
            respond(id_, error={"code": -32601, "message": f"method not found: {method}"})


if __name__ == "__main__":
    main()
