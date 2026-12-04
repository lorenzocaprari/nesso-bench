"""A stand-in for a xerj node's Elasticsearch-compatible API, for the tests of the xerj arm. Standard library only.

It keeps indices in memory and answers the calls scripts/xerj_eval.py and scripts/xerj_mcp_server.py make:
GET /_cluster/health, PUT/DELETE /<index>, POST /<index>/_bulk, /_refresh, and /_search with a `match` query on
`text` (a document matches when it holds any query word, case-insensitively; more shared words rank higher).
`requests` records (method, path, body) of every call.
"""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeES:
    def __init__(self, port: int = 0) -> None:
        self.indices: dict[str, dict] = {}
        self.mappings: dict[str, dict] = {}
        self.requests: list[tuple[str, str, object]] = []
        self.fail_search: int | None = None  # an HTTP status for every _search
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def reply(self, status: int, payload: dict) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def handle_any(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length).decode("utf-8") if length else ""
                path = self.path.split("?")[0]
                body: object = raw
                if "ndjson" not in (self.headers.get("Content-Type") or "") and raw:
                    body = json.loads(raw)
                outer.requests.append((self.command, path, body))
                status, payload = outer.answer(self.command, path, body)
                self.reply(status, payload)

            do_GET = do_PUT = do_POST = do_DELETE = handle_any

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def start(self) -> "FakeES":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def answer(self, method: str, path: str, body: object) -> tuple[int, dict]:
        parts = [part for part in path.split("/") if part]
        if parts == ["_cluster", "health"]:
            return 200, {"status": "green"}
        index = parts[0] if parts else ""
        action = parts[1] if len(parts) > 1 else ""
        if not action and method == "PUT":
            self.indices[index] = {}
            self.mappings[index] = body if isinstance(body, dict) else {}
            return 200, {"acknowledged": True}
        if not action and method == "DELETE":
            if index not in self.indices:
                return 404, {"error": "index_not_found_exception"}
            del self.indices[index]
            return 200, {"acknowledged": True}
        if index not in self.indices:
            return 404, {"error": "index_not_found_exception"}
        if action == "_bulk":
            rows = [json.loads(row) for row in str(body).split("\n") if row]
            for meta, doc in zip(rows[0::2], rows[1::2]):
                self.indices[index][meta["index"]["_id"]] = doc
            return 200, {"errors": False, "items": []}
        if action == "_refresh":
            return 200, {}
        if action == "_search":
            if self.fail_search is not None:
                return self.fail_search, {"error": "boom"}
            return 200, self.search(index, body)
        return 400, {"error": "unsupported"}

    def search(self, index: str, body: object) -> dict:
        assert isinstance(body, dict)
        size = body["size"]
        words = set(re.findall(r"\w+", body["query"]["match"]["text"].lower()))
        scored = []
        for identifier, doc in self.indices[index].items():
            shared = len(words & set(re.findall(r"\w+", doc["text"].lower())))
            if shared:
                scored.append((-shared, int(identifier), identifier, doc))
        scored.sort(key=lambda item: item[:2])
        hits = [{"_id": identifier, "_score": float(-negative), "_source": doc} for negative, _, identifier, doc in scored[:size]]
        return {"hits": {"total": {"value": len(scored)}, "hits": hits}}
