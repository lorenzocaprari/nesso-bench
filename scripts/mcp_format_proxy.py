#!/usr/bin/env python3
"""A stdio MCP proxy that sets the result format of `grep` and `search` calls. Standard library only.

    python3 scripts/mcp_format_proxy.py --format text|json -- COMMAND [ARGS...]

It is how scripts/eval-agent-llm --nesso-format runs `nesso mcp`: the proxy starts COMMAND, passes every
newline-delimited JSON-RPC line through unchanged in both directions, and only for a `tools/call` request
whose params.name is `grep` or `search` and whose arguments have no `format` key adds `"format": "<value>"`.
tools/list and everything else pass through byte for byte, so the agent sees the server's own tool list.
Standard error of COMMAND is forwarded, lines are flushed as they come, and the proxy exits when either side closes.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading

TOOLS = ("grep", "search")


def rewrite(line: str, value: str) -> str:
    """The line with "format" added to a grep or search tools/call that has none; any other line unchanged."""
    try:
        message = json.loads(line)
    except json.JSONDecodeError:
        return line
    if not isinstance(message, dict) or message.get("method") != "tools/call":
        return line
    params = message.get("params")
    if not isinstance(params, dict) or params.get("name") not in TOOLS:
        return line
    arguments = params.get("arguments")
    if arguments is None:
        arguments = params["arguments"] = {}
    if not isinstance(arguments, dict) or "format" in arguments:
        return line
    arguments["format"] = value
    return json.dumps(message, ensure_ascii=False, separators=(",", ":"))


def pump_responses(proc: subprocess.Popen) -> None:
    """Server stdout to our stdout, byte for byte, until the server closes it."""
    assert proc.stdout is not None
    for raw in proc.stdout:
        sys.stdout.buffer.write(raw)
        sys.stdout.buffer.flush()


def pump_requests(proc: subprocess.Popen, value: str) -> None:
    """Our stdin to the server, rewriting tool calls, until either side closes."""
    assert proc.stdin is not None
    try:
        for raw in sys.stdin.buffer:
            text = raw.decode("utf-8", errors="surrogateescape")
            body = text.rstrip("\r\n")
            out = rewrite(body, value)
            data = raw if out == body else (out + "\n").encode("utf-8")
            proc.stdin.write(data)
            proc.stdin.flush()
    except (BrokenPipeError, OSError):
        pass
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--format", required=True, choices=("text", "json"), help="Value of `format` added to grep and search calls without one")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="-- COMMAND [ARGS...]: the MCP server to run")
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        print("error: no command given (usage: --format json -- COMMAND [ARGS...])", file=sys.stderr)
        return 2
    try:
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=None)
    except OSError as exc:
        print(f"error: cannot start {command[0]}: {exc}", file=sys.stderr)
        return 2
    reader = threading.Thread(target=pump_responses, args=(proc,), daemon=True)
    writer = threading.Thread(target=pump_requests, args=(proc, args.format), daemon=True)
    reader.start()
    writer.start()
    # Either side closing ends the proxy: the server exits (its stdout closes), or our stdin ends and the
    # server is given a moment to finish after its stdin closes.
    reader.join()
    if proc.poll() is None:
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait()
    return proc.returncode or 0


if __name__ == "__main__":
    raise SystemExit(main())
