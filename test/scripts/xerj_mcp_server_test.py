import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
SERVER = ROOT / "scripts" / "xerj_mcp_server.py"
FIXTURES = ROOT / "test" / "scripts" / "fixtures" / "agent-llm"
FAKE_XERJ = FIXTURES / "fake_xerj.py"
INDEX = "nesso-eval-test"

sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(FIXTURES))
import xerj_eval  # noqa: E402
from fake_es import FakeES  # noqa: E402


class Client:
    def __init__(self, url: str, index: str, path: pathlib.Path) -> None:
        self.proc = subprocess.Popen(
            [sys.executable, str(SERVER), "--url", url, "--index", index, "--file", str(path)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
        )
        self.next_id = 1

    def raw(self, text: str) -> dict:
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(text + "\n")
        self.proc.stdin.flush()
        return json.loads(self.proc.stdout.readline())

    def request(self, method: str, params: dict | None = None) -> dict:
        self.next_id += 1
        return self.raw(json.dumps({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params or {}}))

    def search(self, **arguments) -> dict:
        return self.request("tools/call", {"name": "search", "arguments": arguments})["result"]

    def close(self) -> int:
        assert self.proc.stdin is not None
        self.proc.stdin.close()
        code = self.proc.wait(timeout=10)
        self.proc.stdout.close()
        self.proc.stderr.close()
        return code


class ServerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="xerj-mcp-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.file = self.tmp / "data.log"
        rows = ["alpha one", "Beta two", "alpha three", "x" * 3000 + " alpha"]
        rows += [f"many alpha {number}" for number in range(40)]
        self.file.write_text("\n".join(rows) + "\n", encoding="utf-8")
        self.es = FakeES().start()
        self.addCleanup(self.es.stop)
        xerj_eval.index_lines(self.es.url, INDEX, rows)
        self.es.requests.clear()
        self.client = Client(self.es.url, INDEX, self.file)
        self.addCleanup(self.client.close)

    def text(self, result: dict) -> str:
        self.assertEqual(len(result["content"]), 1)
        return result["content"][0]["text"]

    def test_handshake_and_tool_list(self) -> None:
        reply = self.client.raw(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}}))
        self.assertEqual(reply["result"]["protocolVersion"], "2025-11-25")
        self.assertEqual(reply["result"]["serverInfo"]["name"], "xerj-mcp-server")
        tools = self.client.request("tools/list")["result"]["tools"]
        self.assertEqual([tool["name"] for tool in tools], ["search"])
        schema = tools[0]["inputSchema"]
        self.assertEqual(schema["required"], ["query"])
        self.assertEqual(sorted(schema["properties"]), ["query", "size"])
        self.assertEqual(schema["properties"]["size"]["maximum"], 1000)
        self.assertEqual(self.client.request("ping")["result"], {})
        self.assertEqual(self.client.request("nope")["error"]["code"], -32601)
        self.assertEqual(self.client.raw("not json")["error"]["code"], -32700)
        self.assertIn("error", self.client.request("tools/call", {"name": "grep", "arguments": {}}))

    def test_default_size_is_ten_and_the_body_is_a_match_on_text(self) -> None:
        result = self.client.search(query="alpha")
        self.assertFalse(result["isError"])
        rows = self.text(result).split("\n")
        self.assertEqual(len(rows), 11)
        self.assertTrue(all(row.split(":", 1)[0].isdigit() for row in rows[:10]))
        self.assertEqual(rows[10], "[more lines match; showing the first 10]")
        calls = [call for call in self.es.requests if call[1].endswith("/_search")]
        self.assertEqual(len(calls), 1)
        method, path, body = calls[0]
        self.assertEqual((method, path), ("POST", f"/{INDEX}/_search"))
        self.assertEqual(body["query"], {"match": {"text": "alpha"}})
        self.assertEqual(body["size"], 11)  # one more than asked for tells whether the result was cut

    def test_size_and_line_numbers(self) -> None:
        text = self.text(self.client.search(query="beta", size=3))
        self.assertEqual(text, "2:Beta two")  # N is the 1-based line, no note when nothing more matches
        text = self.text(self.client.search(query="alpha", size=2))
        self.assertEqual(text.split("\n")[:2], ["1:alpha one", "3:alpha three"])
        self.assertEqual(text.split("\n")[2], "[more lines match; showing the first 2]")

    def test_long_text_is_cut(self) -> None:
        text = self.text(self.client.search(query="x" * 3000, size=1))
        row = text.split("\n")[0]
        self.assertTrue(row.startswith("4:xxx"))
        self.assertEqual(len(row), len("4:") + 2000 + 1)
        self.assertTrue(row.endswith("…"))

    def test_empty_hits(self) -> None:
        result = self.client.search(query="zzzzzz")
        self.assertFalse(result["isError"])
        self.assertEqual(self.text(result), "no line matched")

    def test_refuses_another_index_or_path(self) -> None:
        other = self.tmp / "other.log"
        other.write_text("secret alpha\n", encoding="utf-8")
        for arguments in ({"query": "alpha", "index": "other"}, {"query": "alpha", "path": str(other)}, {"query": "alpha", "path": 3}):
            result = self.client.search(**arguments)
            self.assertTrue(result["isError"], arguments)
        self.assertEqual([call for call in self.es.requests if call[1].endswith("/_search")], [])
        # naming the fixed index or file is accepted
        self.assertFalse(self.client.search(query="beta", index=INDEX, path=str(self.file))["isError"])

    def test_bad_arguments_are_errors_not_crashes(self) -> None:
        for arguments in ({}, {"query": ""}, {"query": 5}, {"query": "a", "size": 0}, {"query": "a", "size": 1001}, {"query": "a", "size": "3"}, {"query": "a", "size": True}, {"query": "a", "mode": "dense"}):
            self.assertTrue(self.client.search(**arguments)["isError"], arguments)
        self.assertTrue(self.client.request("tools/call", {"name": "search", "arguments": []})["result"]["isError"])
        self.assertFalse(self.client.search(query="alpha", size=1000)["isError"])

    def test_http_errors_are_error_results(self) -> None:
        self.es.fail_search = 500
        result = self.client.search(query="alpha")
        self.assertTrue(result["isError"])
        self.assertIn("HTTP 500", self.text(result))
        self.es.fail_search = None
        self.assertFalse(self.client.search(query="alpha")["isError"])

    def test_unreachable_node_is_an_error_result(self) -> None:
        client = Client("http://127.0.0.1:9", INDEX, self.file)
        self.addCleanup(client.close)
        result = client.search(query="alpha")
        self.assertTrue(result["isError"])
        self.assertIn("not reachable", self.text(result))

    def test_start_up_checks(self) -> None:
        def run(*arguments: str) -> subprocess.CompletedProcess:
            return subprocess.run([sys.executable, str(SERVER), *arguments], capture_output=True, text=True, input="", check=False)

        self.assertEqual(run("--url", "http://example.com:9200", "--index", "i", "--file", str(self.file)).returncode, 2)
        self.assertEqual(run("--url", self.es.url, "--index", "i", "--file", str(self.tmp / "absent")).returncode, 2)
        self.assertEqual(run("--url", self.es.url, "--index", "i", "--file", str(self.file)).returncode, 0)


class IndexHelpersTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="xerj-eval-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.es = FakeES().start()
        self.addCleanup(self.es.stop)

    def test_otlp_text_is_the_body_field_and_other_text_is_the_physical_line(self) -> None:
        otlp = self.tmp / "otlp.jsonl"
        otlp.write_text('{"body":"order placed","service":"a"}\n{"body":"two\\nlines"}\nnot json\n{"service":"x"}\n', encoding="utf-8")
        self.assertEqual(xerj_eval.line_texts(otlp, "body"), ["order placed", "two\nlines", "", ""])
        plain = self.tmp / "plain.log"
        plain.write_bytes(b'{"body":"kept"}\n\nlast \xff line')
        self.assertEqual(xerj_eval.line_texts(plain, None), ['{"body":"kept"}', "", "last � line"])

    def test_documents_have_id_and_line_equal_and_the_lexical_mappings(self) -> None:
        texts = [f"row {number}" for number in range(1, 4501)]  # more than one bulk batch
        xerj_eval.index_lines(self.es.url, "nesso-eval-bgl", texts)
        docs = self.es.indices["nesso-eval-bgl"]
        self.assertEqual(len(docs), 4500)
        for identifier in ("1", "2000", "2001", "4500"):
            self.assertEqual(docs[identifier], {"line": int(identifier), "text": f"row {identifier}"})
        self.assertEqual(
            self.es.mappings["nesso-eval-bgl"],
            {"mappings": {"properties": {"line": {"type": "integer"}, "text": {"type": "text"}}}},
        )
        paths = [path for _, path in ((m, p) for m, p, _ in self.es.requests)]
        self.assertEqual(paths[-1], "/nesso-eval-bgl/_refresh")  # refreshed after the last bulk
        self.assertEqual(xerj_eval.match_query("q", 5), {"size": 5, "query": {"match": {"text": "q"}}})
        self.assertEqual(xerj_eval.INDEX_NAMES, {"otlp": "nesso-eval-otlp", "bgl": "nesso-eval-bgl", "bgl1m": "nesso-eval-bgl1m", "containers": "nesso-eval-containers"})

    def test_reindexing_replaces_the_index(self) -> None:
        xerj_eval.index_lines(self.es.url, "i", ["a", "b"])
        xerj_eval.index_lines(self.es.url, "i", ["c"])
        self.assertEqual(list(self.es.indices["i"]), ["1"])

    def test_loopback_only(self) -> None:
        self.assertEqual(xerj_eval.assert_loopback_url("http://127.0.0.1:9200/"), "http://127.0.0.1:9200")
        for url in ("http://example.com:9200", "ftp://127.0.0.1", "http://10.0.0.1:1"):
            with self.assertRaises(xerj_eval.XerjError):
                xerj_eval.assert_loopback_url(url)
        with self.assertRaises(xerj_eval.XerjError):
            xerj_eval.XerjNode(url="http://example.com:9200")
        with self.assertRaises(xerj_eval.XerjError):
            xerj_eval.XerjNode()

    def test_spawned_node_is_stopped_also_on_error(self) -> None:
        node = xerj_eval.XerjNode(binary=str(FAKE_XERJ))
        self.assertEqual(node.version, "xerj 0.0.0-fake")
        with self.assertRaises(RuntimeError):
            with node:
                self.assertTrue(node.url.startswith("http://127.0.0.1:"))
                xerj_eval.index_lines(node.url, "i", ["a"])
                proc, url, data = node._proc, node.url, node._tmp.name
                raise RuntimeError("boom")
        self.assertIsNotNone(proc.poll())
        self.assertFalse(os.path.exists(data))
        with self.assertRaises(xerj_eval.XerjError):
            xerj_eval.es_request("GET", f"{url}/_cluster/health", timeout=2.0)

    def test_a_node_that_exits_early_is_a_clear_error(self) -> None:
        script = self.tmp / "bad-xerj"
        script.write_text("#!/bin/sh\nexit 4\n", encoding="utf-8")
        script.chmod(0o755)
        with self.assertRaises(xerj_eval.XerjError) as caught:
            xerj_eval.XerjNode(binary=str(script)).start()
        self.assertIn("exited with code 4", str(caught.exception))


class XerjEvalStartRetryTest(unittest.TestCase):
    """The agent-side node (scripts/xerj_eval.py) retries a start that exits and keeps the node's log."""

    FAKE = pathlib.Path(__file__).resolve().parent / "fixtures" / "fake_xerj.py"

    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="xerj-eval-start-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = self.tmp / "state"
        self.logs = self.tmp / "logs"

    def node(self, fail_first: int):
        env = {"FAKE_XERJ_STATE": str(self.state), "FAKE_XERJ_FAIL_FIRST": str(fail_first), "XERJ_STARTUP_LOG_DIR": str(self.logs)}
        patcher = unittest.mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        node = xerj_eval.XerjNode(binary=str(self.FAKE))
        self.addCleanup(node.stop)
        return node

    def starts(self) -> int:
        return int(self.state.read_text() or 0)

    def test_a_node_that_exits_once_is_retried_and_its_log_is_kept(self) -> None:
        node = self.node(1)
        url = node.start()
        self.assertTrue(url.startswith("http://127.0.0.1:"))
        self.assertEqual(self.starts(), 2)
        kept = list(self.logs.glob("xerj-startup-*.log"))
        self.assertEqual(len(kept), 1)
        self.assertIn("Address in use", kept[0].read_text())

    def test_three_failed_starts_raise_with_the_log_tail(self) -> None:
        node = self.node(99)
        with self.assertRaises(xerj_eval.XerjError) as caught:
            node.start()
        self.assertEqual(self.starts(), 3)
        self.assertIn("attempt 3", str(caught.exception))
        self.assertIn("Address in use", str(caught.exception))

    def test_stop_leaves_no_node_running(self) -> None:
        node = self.node(0)
        node.start()
        proc = node._proc
        node.stop()
        self.assertIsNotNone(proc.poll())

@unittest.skipUnless(sys.platform.startswith("linux"), "PR_SET_PDEATHSIG is Linux-only")
class XerjEvalDiesWithParentTest(unittest.TestCase):
    """The agent-side node (scripts/xerj_eval.py) is SIGKILLed by the kernel when its spawner is killed."""

    FAKE = pathlib.Path(__file__).resolve().parent / "fixtures" / "fake_xerj.py"
    SPAWNER = pathlib.Path(__file__).resolve().parent / "fixtures" / "spawn_xerj_and_wait.py"

    def test_node_dies_when_its_spawner_is_sigkilled(self) -> None:
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="xerj-eval-pdeath-test-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        pidfile = tmp / "node.pid"
        env = dict(os.environ, FAKE_XERJ_STATE=str(tmp / "state"))
        spawner = subprocess.Popen(
            [sys.executable, str(self.SPAWNER), str(ROOT / "scripts"), "agent", str(self.FAKE), str(pidfile)],
            env=env,
            start_new_session=True,
        )
        self.addCleanup(lambda: spawner.poll() is None and spawner.kill())
        deadline = time.monotonic() + 30
        while not (pidfile.exists() and pidfile.read_text()) and time.monotonic() < deadline:
            if spawner.poll() is not None:
                break
            time.sleep(0.1)
        self.assertTrue(pidfile.exists() and pidfile.read_text(), "the spawner did not start a node")
        node = int(pidfile.read_text())
        self.addCleanup(lambda: os.path.exists(f"/proc/{node}") and os.kill(node, 9))
        os.kill(spawner.pid, signal.SIGKILL)
        spawner.wait(timeout=10)
        deadline = time.monotonic() + 10
        while os.path.exists(f"/proc/{node}") and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertFalse(os.path.exists(f"/proc/{node}"), "the xerj node outlived the process that spawned it")

if __name__ == "__main__":
    unittest.main()
