#!/usr/bin/env python3
"""A one-tool MCP server over stdio: BM25 `match` search over one fixed xerj index. Standard library only.

    python3 scripts/xerj_mcp_server.py --url http://127.0.0.1:PORT --index NAME --file PATH

It is the xerj arm of scripts/eval-agent-llm. It is not the official `xerj mcp` server: the agent gets exactly
one tool, `search`, that posts `{"size": k, "query": {"match": {"text": query}}}` to the Elasticsearch-compatible
`_search` of one index of a local xerj node, the lexical query of the `xerj` engine of scripts/eval-retrieval.
The index and the file are fixed at start-up and are not arguments; a call that names an `index` or a `path`
other than those is refused.

Tool arguments: query (required, one string), size (default 10, at most 1000). The result is one line per hit,
in the node's rank order, as `N:text` (N is the 1-based line number of the file, the document's `line`), each
text cut to 2000 characters, and a last line that says so when more hits exist. Messages are newline-delimited
JSON-RPC 2.0, as the MCP stdio transport defines.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

SERVER_NAME = "xerj-mcp-server"
SERVER_VERSION = "1"
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_SIZE = 10
SIZE_LIMIT = 1000
LINE_CHARS = 2000
QUERY_CHARS = 4096
REQUEST_TIMEOUT = 30.0
ERROR_KEEP = 300

TOOL = {
    "name": "search",
    "description": (
        "Search the log file's prebuilt index with BM25 `match` on the text of each line. Returns the best matching "
        "lines as `N:text`, where N is the line number in the file."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "What to search for, as plain words."},
            "size": {
                "type": "integer",
                "minimum": 1,
                "maximum": SIZE_LIMIT,
                "description": f"Lines to return (default {DEFAULT_SIZE}, at most {SIZE_LIMIT}).",
            },
        },
        "required": ["query"],
        "additionalProperties": False,
    },
}


class ToolError(Exception):
    """A problem with the call or the node that the agent can read: an `isError` result."""


class Target:
    def __init__(self, url: str, index: str, path: str) -> None:
        self.url = url.rstrip("/")
        self.index = index
        self.path = path


def check_arguments(arguments: object, target: Target) -> tuple[str, int]:
    if not isinstance(arguments, dict):
        raise ToolError("arguments must be an object")
    if "index" in arguments and arguments["index"] != target.index:
        raise ToolError("only the prebuilt index of the log file can be searched")
    path = arguments.get("path")
    if "path" in arguments and (not isinstance(path, str) or os.path.realpath(path) != target.path):
        raise ToolError(f"only {os.path.basename(target.path)} can be searched")
    unknown = sorted(set(arguments) - {"query", "size", "index", "path"})
    if unknown:
        raise ToolError(f"unknown argument {unknown[0]!r}")
    query = arguments.get("query")
    if not isinstance(query, str) or not query.strip() or "\x00" in query or len(query) > QUERY_CHARS:
        raise ToolError(f"query must be a non-empty string of at most {QUERY_CHARS} characters")
    size = arguments.get("size", DEFAULT_SIZE)
    if type(size) is not int or not 1 <= size <= SIZE_LIMIT:
        raise ToolError(f"size must be an integer from 1 to {SIZE_LIMIT}")
    return query, size


def search_body(query: str, size: int) -> dict:
    # One hit more than asked for tells whether the result was cut.
    return {"size": size + 1, "query": {"match": {"text": query}}}


def fetch_hits(target: Target, query: str, size: int) -> list[dict]:
    url = f"{target.url}/{urllib.parse.quote(target.index, safe='')}/_search"
    request = urllib.request.Request(
        url, data=json.dumps(search_body(query, size)).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace").strip()
        raise ToolError(f"search failed: HTTP {exc.code}: {detail[:ERROR_KEEP]}") from None
    except (urllib.error.URLError, OSError):
        raise ToolError("search failed: the index node is not reachable") from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ToolError("search failed: the index node answered with something that is not JSON") from None
    hits = payload.get("hits", {}).get("hits") if isinstance(payload, dict) and isinstance(payload.get("hits"), dict) else None
    if not isinstance(hits, list):
        raise ToolError("search failed: the answer has no hits list")
    return [hit for hit in hits if isinstance(hit, dict)]


def hit_row(hit: dict) -> str:
    source = hit.get("_source") if isinstance(hit.get("_source"), dict) else {}
    number = source.get("line")
    if type(number) is not int:
        try:
            number = int(hit.get("_id"))
        except (TypeError, ValueError):
            raise ToolError("search failed: a hit has no line number") from None
    text = source.get("text")
    text = text if isinstance(text, str) else ""
    text = text.replace("\r", " ").replace("\n", " ")
    return f"{number}:" + (text if len(text) <= LINE_CHARS else text[:LINE_CHARS] + "…")


def run_search(target: Target, query: str, size: int) -> str:
    hits = fetch_hits(target, query, size)
    if not hits:
        return "no line matched"
    rows = [hit_row(hit) for hit in hits[:size]]
    if len(hits) > size:
        rows.append(f"[more lines match; showing the first {size}]")
    return "\n".join(rows)


def call_tool(params: object, target: Target) -> dict:
    if not isinstance(params, dict) or params.get("name") != "search":
        raise ValueError("unknown tool")
    try:
        query, size = check_arguments(params.get("arguments", {}), target)
        text, is_error = run_search(target, query, size), False
    except ToolError as exc:
        text, is_error = str(exc), True
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def answer(message: dict, target: Target) -> dict | None:
    """The response to one request, or None for a notification."""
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
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [TOOL]}
    elif method == "tools/call":
        try:
            result = call_tool(params, target)
        except ValueError as exc:
            return {"jsonrpc": "2.0", "id": identifier, "error": {"code": -32602, "message": str(exc)}}
    else:
        return {"jsonrpc": "2.0", "id": identifier, "error": {"code": -32601, "message": "method not found"}}
    return {"jsonrpc": "2.0", "id": identifier, "result": result}


def send(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def serve(target: Target) -> None:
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
        response = answer(message, target)
        if response is not None:
            send(response)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True, help="Base URL of the xerj node (loopback)")
    parser.add_argument("--index", required=True, help="The one index the search tool may query")
    parser.add_argument("--file", required=True, help="The log file the index was built from (its line numbers are cited)")
    args = parser.parse_args(argv)
    host = (urllib.parse.urlparse(args.url).hostname or "").lower()
    if urllib.parse.urlparse(args.url).scheme not in ("http", "https") or host not in ("127.0.0.1", "localhost", "::1"):
        print(f"error: --url must be a loopback http(s) URL, got {args.url!r}", file=sys.stderr)
        return 2
    path = os.path.realpath(args.file)
    if not os.path.isfile(path):
        print(f"error: {args.file} is not a file", file=sys.stderr)
        return 2
    serve(Target(args.url, args.index, path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
