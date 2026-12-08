#!/usr/bin/env python3
"""A tiny stand-in for `nesso mcp`, for the tests of scripts/eval-agent-tasks.

It speaks newline-delimited JSON-RPC on stdio and answers `overview`, `grep`, and `search` from the
file in the call: `grep` and `search` return the lines that contain the query (case-insensitive), in
file order, and `overview` the first distinct lines. Rows are `--json`-shaped.

Like the real server, `overview` and `grep` read a `.jsonl` file as JSON Lines whose text is in the field
`json_field` (default "message"); a file with no such field in any line is a tool error ("no indexable
lines"), a healthy server's `isError` result. `search` takes no `json_field` and, unlike the real server,
accepts any text file as its index.

`index` stands in for `nesso index` (see index_main). FAKE_MCP_MODE picks a fault to inject. The mode `error_result` makes the FAKE_MCP_ERROR_CALL-th tools/call
(default 1) an `isError` result and leaves the server healthy. FAKE_MCP_LOG names a file that gets one JSON
line per received message, and FAKE_MCP_PID names a file that gets the process id.
"""

import json
import os
import signal
import sys
import time

MODE = os.environ.get("FAKE_MCP_MODE", "ok")
LOG = os.environ.get("FAKE_MCP_LOG")
PID = os.environ.get("FAKE_MCP_PID")



def index_main(arguments):
    """`index [--quiet] [--model-dir D] [--json-field F] -o OUT FILE`: copy FILE to OUT, so `search` can read it.

    FAKE_INDEX_LOG gets one JSON line with the arguments, and FAKE_INDEX_STATUS makes the command fail.
    """
    if os.environ.get("FAKE_INDEX_LOG"):
        with open(os.environ["FAKE_INDEX_LOG"], "a", encoding="utf-8") as handle:
            handle.write(json.dumps(arguments) + "\n")
    status = int(os.environ.get("FAKE_INDEX_STATUS", "0"))
    if status:
        print("fake index: failing on request", file=sys.stderr)
        raise SystemExit(status)
    output = arguments[arguments.index("-o") + 1]
    with open(arguments[-1], "rb") as source, open(output, "wb") as target:
        target.write(source.read())
    raise SystemExit(0)


if len(sys.argv) >= 2 and sys.argv[1] == "index":
    index_main(sys.argv[2:])
if len(sys.argv) < 2 or sys.argv[1] != "mcp":
    print("usage: fake_mcp_server.py mcp | index ...", file=sys.stderr)
    raise SystemExit(2)
if PID:
    with open(PID, "w", encoding="utf-8") as handle:
        handle.write(str(os.getpid()))
if MODE == "no_exit":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)


def send(payload):
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


class ToolError(Exception):
    pass


def rows_for(name, arguments):
    path = arguments["index"] if name == "search" else arguments["files"][0]
    with open(path, encoding="utf-8") as handle:
        lines = handle.read().split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if name != "search" and path.endswith(".jsonl"):
        field = arguments.get("json_field", "message")
        texts = []
        for line in lines:
            value = json.loads(line).get(field)
            texts.append(value if isinstance(value, str) else "")
        if not any(texts):
            raise ToolError("nothing to search in '" + os.path.basename(path) + "': no indexable lines")
        lines = texts
    top_k = arguments["top_k"]
    if name == "overview":
        picked, seen = [], set()
        for number, text in enumerate(lines, start=1):
            if text not in seen:
                seen.add(text)
                picked.append((number, text))
        record = "event_type"
    else:
        needle = arguments["query"].lower()
        picked = [(number, text) for number, text in enumerate(lines, start=1) if needle in text.lower()]
        record = "match"
    if not picked:
        return ["no line matched the query"]
    # The file name keeps the byte counts the same wherever the tests run; full_source gives the path.
    source = path if MODE == "full_source" else os.path.basename(path)
    return [
        json.dumps(
            {"schema_version": 2, "record": record, "rank": rank, "source": source, "line": number, "text": text},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        for rank, (number, text) in enumerate(picked[:top_k], start=1)
    ]


def main():
    initialized = False
    calls = 0
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        message = json.loads(raw)
        if LOG:
            with open(LOG, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(message, sort_keys=True) + "\n")
        method = message.get("method")
        if "id" not in message:
            continue
        reply_id = message["id"]
        if MODE == "stderr_noise":
            print("fake server: handling " + str(method), file=sys.stderr, flush=True)
        if method == "initialize":
            capabilities = {} if MODE == "no_tools_capability" else {"tools": {}}
            initialized = True
            send(
                {
                    "jsonrpc": "2.0",
                    "id": reply_id,
                    "result": {
                        "protocolVersion": "2025-11-25",
                        "capabilities": capabilities,
                        "serverInfo": {"name": "fake-nesso", "version": "0.0.0"},
                    },
                }
            )
        elif method == "tools/list" and initialized and os.environ.get("FAKE_MCP_LIST") != "none":
            # FAKE_MCP_LIST=format: grep and search declare a "format" argument, as nesso main does.
            properties = {"format": {"type": "string", "enum": ["text", "json"]}} if os.environ.get("FAKE_MCP_LIST") == "format" else {}
            send({"jsonrpc": "2.0", "id": reply_id, "result": {"tools": [
                {"name": name, "inputSchema": {"type": "object", "properties": properties if name != "overview" else {}}}
                for name in ("overview", "grep", "search")
            ]}})
        elif method == "tools/call" and initialized:
            params = message["params"]
            calls += 1
            if MODE == "hang":
                time.sleep(60)
            if MODE == "crash":
                print("fake server: crashing", file=sys.stderr, flush=True)
                raise SystemExit(3)
            if MODE == "bad_json":
                sys.stdout.write("not json{\n")
                sys.stdout.flush()
                continue
            if MODE == "not_object":
                sys.stdout.write("[1]\n")
                sys.stdout.flush()
                continue
            if MODE == "wrong_id":
                reply_id += 100
            if MODE == "rpc_error":
                send({"jsonrpc": "2.0", "id": reply_id, "error": {"code": -32602, "message": "bad params"}})
                continue
            if MODE == "no_result":
                send({"jsonrpc": "2.0", "id": reply_id})
                continue
            if MODE == "bad_content":
                send({"jsonrpc": "2.0", "id": reply_id, "result": {"content": [{"type": "image"}]}})
                continue
            if MODE == "error_result" and calls == int(os.environ.get("FAKE_MCP_ERROR_CALL", "1")):
                send({"jsonrpc": "2.0", "id": reply_id, "result": {"content": [{"type": "text", "text": "boom"}], "isError": True}})
                continue
            if MODE == "blank_lines":
                sys.stdout.write("\n\n")
            try:
                blocks = rows_for(params["name"], params["arguments"])
            except ToolError as exc:
                send({"jsonrpc": "2.0", "id": reply_id, "result": {"content": [{"type": "text", "text": str(exc)}], "isError": True}})
                continue
            send({"jsonrpc": "2.0", "id": reply_id, "result": {"content": [{"type": "text", "text": text} for text in blocks]}})
        else:
            send({"jsonrpc": "2.0", "id": reply_id, "error": {"code": -32601, "message": "unknown method or not initialized"}})
    if MODE == "no_exit":
        time.sleep(60)


main()
