#!/usr/bin/env python3
"""A stand-in for `claude`, for the tests of scripts/eval-agent-llm. It never calls a model.

`--version` prints one line. Otherwise it checks the restrictions the benchmark promises (no built-in tools,
one strict MCP config naming exactly one server, allowedTools of that server only, no setting sources, an
empty working directory, no flag that skips permissions; for the built-in arms, --tools "Read,Grep,Glob",
allowedTools of those and at most one server's tools, and a working directory holding exactly the neutrally
named log and corpus; the builtin arm has no MCP config at all), appends one JSON line to FAKE_CLAUDE_LOG (the
argv, the working directory's entries, and any violations), then starts the configured MCP server, makes
one tools/call from the prompt (an overview call first when the prompt says to call overview first), and prints a canned stream-json session.

FAKE_CLAUDE_MODE: ok (default), wrong (cites a line that is not relevant), nojson (no final object), error
(an is_error result), hang (never answers), flood (assistant turns without end), crash (exit 3, no result),
late_outside (five thinking turns, then a Read of /etc/hostname in a sixth, all written at once, then hangs),
extra_tool (init lists a built-in tool), long (cites 12 lines), miss (every tool result is "No matches.").
FAKE_CLAUDE_DELAY is a number of seconds slept before each tool result. FAKE_CLAUDE_CITE is a JSON list that overrides
the cited lines of mode ok. FAKE_CLAUDE_BUILTIN is a comma list of extra built-in tool calls the session makes
after its first call (`Read`, `Grep`, `Glob`, each optionally `Tool=ARG` to name a path); the builtin arm
always makes one Grep over the file.
"""

import json
import os
import re
import subprocess
import sys
import time

MODE = os.environ.get("FAKE_CLAUDE_MODE", "ok")
LOG = os.environ.get("FAKE_CLAUDE_LOG")


def emit(event):
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def option_values(argv, flag):
    """The values after `flag` up to the next option (the CLI's variadic options)."""
    values = []
    index = argv.index(flag) + 1
    while index < len(argv) and not argv[index].startswith("--"):
        values.append(argv[index])
        index += 1
    return values


def value_after(argv, flag):
    index = argv.index(flag) + 1 if flag in argv else None
    return argv[index] if index is not None and index < len(argv) else None


BUILTIN = ("Read", "Grep", "Glob")


def violations_of(argv):
    found = []
    builtin = value_after(argv, "--tools") not in (None, "")
    for flag in ("--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"):
        if flag not in argv:
            found.append("missing " + flag)
    for flag in ("--dangerously-skip-permissions", "--allow-dangerously-skip-permissions", "--add-dir", "--bare"):
        if flag in argv:
            found.append("forbidden " + flag)
    if builtin:
        if value_after(argv, "--tools") != ",".join(BUILTIN):
            found.append("--tools is not the built-in file tools")
        if argv.count("--mcp-config") > 1:
            found.append("more than one --mcp-config")
        entries = os.listdir(".")
        if len(entries) != 2 or sorted(entries)[1] != "app.nesso" or not re.fullmatch(r"app\.(log|jsonl)", sorted(entries)[0]):
            found.append("the working directory is not exactly the neutral log and its corpus")
        if "--disallowedTools" not in argv:
            found.append("missing --disallowedTools")
    else:
        if value_after(argv, "--tools") != "":
            found.append('--tools is not ""')
        if argv.count("--mcp-config") != 1:
            found.append("not exactly one --mcp-config")
        if os.listdir("."):
            found.append("the working directory is not empty")
    if value_after(argv, "--setting-sources") != "":
        found.append('--setting-sources is not ""')
    return found


def main():
    argv = sys.argv[1:]
    if argv == ["--version"]:
        print("9.9.9 (Claude Code)")
        return 0
    prompt = argv[argv.index("-p") + 1]
    violations = violations_of(argv)
    server_name = None
    config = None
    if "--mcp-config" in argv:
        with open(value_after(argv, "--mcp-config"), encoding="utf-8") as handle:
            config = json.load(handle)
        servers = config.get("mcpServers", {})
        if len(servers) != 1:
            violations.append("the config does not name exactly one server")
        else:
            server_name = next(iter(servers))
    allowed = value_after(argv, "--allowedTools")
    allowed = allowed.split(",") if allowed else []
    mcp_allowed = [tool for tool in allowed if tool not in BUILTIN]
    if value_after(argv, "--tools") in (None, "") and server_name and (not allowed or mcp_allowed != allowed):
        violations.append("allowedTools are not limited to the server")
    if not all(tool.startswith(f"mcp__{server_name}__") for tool in mcp_allowed):
        violations.append("allowedTools name more than the server and the built-in file tools")
    if LOG:
        with open(LOG, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"argv": argv, "entries": os.listdir("."), "violations": violations}) + "\n")
    if violations or (server_name is None and value_after(argv, "--tools") in (None, "")):
        print("fake claude: " + "; ".join(violations), file=sys.stderr)
        return 97
    if MODE == "crash":
        print("fake claude: crashing", file=sys.stderr)
        return 3

    tools = list(allowed)
    if MODE == "extra_tool":
        tools = ["Bash", *tools]
    emit({"type": "system", "subtype": "init", "model": "fake-model-1", "tools": tools})
    if MODE == "hang":
        time.sleep(60)
    if MODE == "late_outside":
        # Several turns, then a built-in Read outside the sandbox in the last one, all written at once; the process then
        # stays alive, so the harness stops it (turn budget or timeout) with these lines already in the pipe.
        for number in range(1, 6):
            emit({"type": "assistant", "message": {"id": f"m{number}", "content": [{"type": "text", "text": "thinking"}]}})
        call = {"type": "tool_use", "id": "t-late", "name": "Read", "input": {"file_path": "/etc/hostname"}}
        emit({"type": "assistant", "message": {"id": "m6", "content": [call]}})
        time.sleep(60)
        return 0
    if MODE == "flood":
        for number in range(1, 40):
            emit({"type": "assistant", "message": {"id": f"m{number}", "content": [{"type": "text", "text": "thinking"}]}})
            time.sleep(0.01)
        return 0

    query = prompt.split("says:\n\n", 1)[1].split("\n", 1)[0]
    path = re.search(r"The log file is (.+?)\. ", prompt).group(1)
    calls = []  # (full tool name, input, result texts)
    if server_name is not None:
        server = config["mcpServers"][server_name]
        proc = subprocess.Popen(
            [server["command"], *server["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1
        )

        def rpc(identifier, method, params):
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": identifier, "method": method, "params": params}) + "\n")
            proc.stdin.flush()
            return json.loads(proc.stdout.readline()).get("result", {})

        rpc(1, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "fake", "version": "0"}})
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        rpc(2, "tools/list", {})
        if server_name == "nesso":
            name, arguments = "grep", {"query": query, "files": [path], "top_k": 10}
            if '"body"' in prompt:
                arguments["json_field"] = "body"
        elif server_name == "xerj":
            name, arguments = "search", {"query": query}
        else:
            name, arguments = "grep", {"pattern": query, "fixed_string": True, "ignore_case": True}
        planned = []
        if server_name == "nesso" and "Call the overview tool first" in prompt:
            overview = {"files": [path], "top_k": 5}
            if '"body"' in prompt:
                overview["json_field"] = "body"
            planned.append(("overview", overview))
        planned.append((name, arguments))
        for number, (call_name, call_arguments) in enumerate(planned, start=3):
            result = rpc(number, "tools/call", {"name": call_name, "arguments": call_arguments})
            calls.append((f"mcp__{server_name}__{call_name}", call_arguments, [block["text"] for block in result["content"]]))
        proc.stdin.close()
        proc.wait(timeout=10)
    else:
        with open(path, encoding="utf-8") as handle:
            numbered = [(number, text.rstrip("\n")) for number, text in enumerate(handle, start=1)]
        rows = [f"{number}:{text}" for number, text in numbered if query.lower() in text.lower()]
        calls.append(("Grep", {"pattern": query, "path": path, "output_mode": "content", "-n": True}, ["\n".join(rows)]))
    texts = calls[-1][2]  # the answer is built from the first tool's results, not from the extra built-in calls
    for spec in filter(None, os.environ.get("FAKE_CLAUDE_BUILTIN", "").split(",")):
        tool, _, target = spec.partition("=")
        if tool == "Read":
            arguments = {"file_path": target or path}
        elif tool == "Glob":
            arguments = {"pattern": target or "*"}
        else:
            arguments = {"pattern": query, "path": target or path}
        text = "no such file"
        if not target and tool == "Read":
            with open(path, encoding="utf-8") as handle:
                text = "\n".join(f"{number:>6}\u2192{line.rstrip(chr(10))}" for number, line in enumerate(handle, start=1))
        elif not target and tool == "Glob":
            text = path
        calls.append((tool, arguments, [text]))
    for number, (call_name, call_arguments, call_texts) in enumerate(calls, start=1):
        emit({"type": "assistant", "message": {"id": f"m{number}", "content": [{"type": "tool_use", "id": f"t{number}", "name": call_name, "input": call_arguments}]}})
        if MODE == "miss":
            call_texts = ["No matches."]
        time.sleep(float(os.environ.get("FAKE_CLAUDE_DELAY", "0")))
        blocks = [{"type": "text", "text": text} for text in call_texts]
        emit({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{number}", "content": blocks}]}})
    print("not json: a stray line")
    sys.stdout.flush()
    if server_name == "nesso":
        returned = [json.loads(text)["line"] for text in texts if text.startswith("{")]
    else:
        returned = [int(row.split(":", 1)[0]) for text in texts for row in text.split("\n") if row.split(":", 1)[0].isdigit()]
    cited = returned[:10]
    if MODE == "wrong":
        cited = [999]
    if MODE == "long":
        cited = list(range(100, 112))
    if "FAKE_CLAUDE_CITE" in os.environ and MODE == "ok":
        cited = json.loads(os.environ["FAKE_CLAUDE_CITE"])
    final = "These lines show it.\n```json\n" + json.dumps({"lines": cited}) + "\n```"
    if MODE == "nojson":
        final = "I could not tell."
    emit({"type": "assistant", "message": {"id": "m-final", "content": [{"type": "text", "text": final}]}})
    usage = {"input_tokens": 120, "output_tokens": 45, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 2000}
    emit(
        {
            "type": "result",
            "subtype": "error_during_execution" if MODE == "error" else "success",
            "is_error": MODE == "error",
            "num_turns": 2,
            "result": final,
            "stop_reason": "end_turn",
            "total_cost_usd": 0.0123,
            "usage": usage,
            "modelUsage": {"fake-model-1": {"inputTokens": 120, "outputTokens": 45, "costUSD": 0.0123}},
        }
    )
    return 0


raise SystemExit(main())
