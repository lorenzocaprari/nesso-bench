#!/usr/bin/env python3
"""A one-tool MCP server over stdio: `grep` over one fixed file. Standard library only.

    python3 scripts/grep_mcp_server.py --file PATH

It is the grep arm of scripts/eval-agent-llm. The agent gets exactly one tool, `grep`, that runs
`grep -n -a` (with LC_ALL=C, no shell) over the file named at start-up and nothing else. The file is not
an argument of the tool; a call that names a `path` is refused unless the path is that same file.

Tool arguments: pattern (required), fixed_string (default false), ignore_case (default false),
max_lines (default 10, at most 1000). The result is the first max_lines matching lines as `N:text`
(N is the 1-based line number), each text cut to 2000 characters, and a last line that says so when more
lines match. Messages are newline-delimited JSON-RPC 2.0, as the MCP stdio transport defines.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

SERVER_NAME = "grep-mcp-server"
SERVER_VERSION = "1"
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_MAX_LINES = 10
MAX_LINES_LIMIT = 1000
LINE_CHARS = 2000
PATTERN_CHARS = 4096
GREP_TIMEOUT = 30.0
ERROR_KEEP = 300

TOOL = {
    "name": "grep",
    "description": (
        "Search the log file with grep. Returns the first matching lines as `N:text`, where N is the line number "
        "in the file. The pattern is a basic regular expression unless fixed_string is true."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "pattern": {"type": "string", "description": "What to search for (one line)."},
            "fixed_string": {"type": "boolean", "description": "Treat the pattern as a fixed string (grep -F)."},
            "ignore_case": {"type": "boolean", "description": "Ignore case (grep -i)."},
            "max_lines": {
                "type": "integer",
                "minimum": 1,
                "maximum": MAX_LINES_LIMIT,
                "description": f"Matching lines to return (default {DEFAULT_MAX_LINES}, at most {MAX_LINES_LIMIT}).",
            },
        },
        "required": ["pattern"],
        "additionalProperties": False,
    },
}


class ToolError(Exception):
    """A problem with the call that the agent can read and act on: an `isError` result."""


def check_arguments(arguments: object, allowed: str) -> tuple[str, bool, bool, int]:
    if not isinstance(arguments, dict):
        raise ToolError("arguments must be an object")
    path = arguments.get("path")
    if "path" in arguments and (not isinstance(path, str) or os.path.realpath(path) != allowed):
        raise ToolError(f"only {os.path.basename(allowed)} can be searched")
    unknown = sorted(set(arguments) - {"pattern", "fixed_string", "ignore_case", "max_lines", "path"})
    if unknown:
        raise ToolError(f"unknown argument {unknown[0]!r}")
    pattern = arguments.get("pattern")
    if not isinstance(pattern, str) or not pattern or "\n" in pattern or "\x00" in pattern or len(pattern) > PATTERN_CHARS:
        raise ToolError(f"pattern must be a non-empty single-line string of at most {PATTERN_CHARS} characters")
    flags = []
    for key in ("fixed_string", "ignore_case"):
        value = arguments.get(key, False)
        if not isinstance(value, bool):
            raise ToolError(f"{key} must be true or false")
        flags.append(value)
    max_lines = arguments.get("max_lines", DEFAULT_MAX_LINES)
    if type(max_lines) is not int or not 1 <= max_lines <= MAX_LINES_LIMIT:
        raise ToolError(f"max_lines must be an integer from 1 to {MAX_LINES_LIMIT}")
    return pattern, flags[0], flags[1], max_lines


def run_grep(path: str, pattern: str, fixed: bool, ignore_case: bool, max_lines: int) -> str:
    # One match more than asked for tells whether the result was cut.
    command = ["grep", "-n", "-a", "-m", str(max_lines + 1)]
    if fixed:
        command.append("-F")
    if ignore_case:
        command.append("-i")
    command += ["-e", pattern, "--", path]
    env = {"LC_ALL": "C", "PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    try:
        completed = subprocess.run(command, capture_output=True, env=env, timeout=GREP_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        raise ToolError(f"grep did not finish in {GREP_TIMEOUT:g} seconds") from None
    except OSError:
        raise ToolError("cannot run grep") from None
    if completed.returncode not in (0, 1):
        detail = completed.stderr.decode("utf-8", errors="replace").strip().replace(path, os.path.basename(path))
        raise ToolError(f"grep failed: {detail[:ERROR_KEEP]}")
    matches = completed.stdout.split(b"\n")
    if matches and matches[-1] == b"":
        matches.pop()
    if not matches:
        return "no line matched"
    shown = []
    for raw in matches[:max_lines]:
        text = raw.decode("utf-8", errors="replace")
        shown.append(text if len(text) <= LINE_CHARS else text[:LINE_CHARS] + "…")
    if len(matches) > max_lines:
        shown.append(f"[more lines match; showing the first {max_lines}]")
    return "\n".join(shown)


def call_tool(params: object, allowed: str) -> dict:
    if not isinstance(params, dict) or params.get("name") != "grep":
        raise ValueError("unknown tool")
    try:
        pattern, fixed, ignore_case, max_lines = check_arguments(params.get("arguments", {}), allowed)
        text, is_error = run_grep(allowed, pattern, fixed, ignore_case, max_lines), False
    except ToolError as exc:
        text, is_error = str(exc), True
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def answer(
    message: dict,
    allowed: object,
    tool: dict = TOOL,
    call=None,
    server_name: str = SERVER_NAME,
    server_version: str = SERVER_VERSION,
) -> dict | None:
    """The response to one request, or None for a notification.

    The tool, its call function, and the server's name default to this server's; scripts/xerj_mcp_server.py
    reuses the protocol handling with its own.
    """
    call = call or call_tool
    if "id" not in message:
        return None
    identifier = message["id"]
    method = message.get("method")
    params = message.get("params")
    if method == "initialize":
        asked = params.get("protocolVersion") if isinstance(params, dict) else None
        version = asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        result: dict = {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": server_name, "version": server_version},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [tool]}
    elif method == "tools/call":
        try:
            result = call(params, allowed)
        except ValueError as exc:
            return {"jsonrpc": "2.0", "id": identifier, "error": {"code": -32602, "message": str(exc)}}
    else:
        return {"jsonrpc": "2.0", "id": identifier, "error": {"code": -32601, "message": "method not found"}}
    return {"jsonrpc": "2.0", "id": identifier, "result": result}


def send(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def serve(allowed: object, handler=None) -> None:
    handler = handler or answer
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        if not isinstance(message, dict) or not isinstance(message.get("method"), str):
            identifier = message.get("id") if isinstance(message, dict) else None
            send({"jsonrpc": "2.0", "id": identifier, "error": {"code": -32600, "message": "invalid request"}})
            continue
        response = handler(message, allowed)
        if response is not None:
            send(response)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", required=True, help="The one file the grep tool may read")
    args = parser.parse_args(argv)
    path = os.path.realpath(args.file)
    if not os.path.isfile(path):
        print(f"error: {args.file} is not a file", file=sys.stderr)
        return 2
    serve(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
