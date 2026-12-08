#!/usr/bin/env python3
"""A stand-in for `nesso mcp` and `nesso index`, for the tests of scripts/mcp-session-probe.

It answers initialize, tools/list and tools/call for `grep` and `search` with JSON row text blocks whose
bytes depend only on the arguments. Environment switches:

  FAKE_SLEEP_FIRST   seconds the first tools/call of a process takes (default 0)
  FAKE_SLEEP_REPEAT  seconds every later tools/call of a process takes (default 0)
  FAKE_ERROR_QUERY   a query text whose calls return an isError result
  FAKE_DIFFER        when set, the second and later calls of a process return other bytes
  FAKE_CRASH_MATCH   exit 3 on a call whose files or index path contains this text
  FAKE_HANG_MATCH    never answer a call whose files or index path contains this text
  FAKE_LOG           a file that gets one line per started process, with the arguments
  FAKE_INDEX_STATUS  makes `index` fail with this status
"""

import json
import os
import sys
import time


def send(payload):
    sys.stdout.write(json.dumps(payload, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def index_main(arguments):
    status = int(os.environ.get("FAKE_INDEX_STATUS", "0"))
    if status:
        print("fake index: failing on request", file=sys.stderr)
        raise SystemExit(status)
    with open(arguments[arguments.index("-o") + 1], "w", encoding="utf-8") as handle:
        handle.write("fake index of " + os.path.basename(arguments[-1]) + "\n")
    raise SystemExit(0)


def rows_for(arguments, ordinal):
    target = arguments["index"] if "index" in arguments else arguments["files"][0]
    mode = arguments.get("mode", "hybrid")
    blocks = []
    for rank in range(1, min(arguments["top_k"], 5) + 1):
        row = {"rank": rank, "source": os.path.basename(target), "line": rank * 7, "mode": mode, "text": arguments["query"] + " " + str(rank)}
        if os.environ.get("FAKE_DIFFER") and ordinal > 1:
            row["text"] += " (call " + str(ordinal) + ")"
        blocks.append(json.dumps(row, sort_keys=True, separators=(",", ":")))
    return blocks


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "index":
        index_main(sys.argv[2:])
    if len(sys.argv) < 2 or sys.argv[1] != "mcp":
        raise SystemExit(2)
    if os.environ.get("FAKE_LOG"):
        with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as handle:
            handle.write(json.dumps(sys.argv[1:]) + "\n")
    calls = 0
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        message = json.loads(raw)
        if "id" not in message:
            continue
        reply_id, method = message["id"], message.get("method")
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": reply_id, "result": {"protocolVersion": "2025-11-25", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake-nesso", "version": "9.9.9"}}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": reply_id, "result": {"tools": [{"name": "grep"}, {"name": "search"}]}})
        elif method == "tools/call":
            calls += 1
            arguments = message["params"]["arguments"]
            target = arguments.get("index") or arguments["files"][0]
            if os.environ.get("FAKE_CRASH_MATCH") and os.environ["FAKE_CRASH_MATCH"] in target:
                print("fake server: crashing", file=sys.stderr, flush=True)
                os._exit(3)
            if os.environ.get("FAKE_HANG_MATCH") and os.environ["FAKE_HANG_MATCH"] in target:
                time.sleep(60)
            time.sleep(float(os.environ.get("FAKE_SLEEP_FIRST", "0")) if calls == 1 else float(os.environ.get("FAKE_SLEEP_REPEAT", "0")))
            if os.environ.get("FAKE_ERROR_QUERY") == arguments["query"]:
                send({"jsonrpc": "2.0", "id": reply_id, "result": {"content": [{"type": "text", "text": "boom"}], "isError": True}})
                continue
            send({"jsonrpc": "2.0", "id": reply_id, "result": {"content": [{"type": "text", "text": text} for text in rows_for(arguments, calls)]}})
        else:
            send({"jsonrpc": "2.0", "id": reply_id, "error": {"code": -32601, "message": "unknown method"}})


main()
