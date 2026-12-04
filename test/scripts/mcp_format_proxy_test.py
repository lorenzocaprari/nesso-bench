import importlib.util
import json
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
PROXY = ROOT / "scripts" / "mcp_format_proxy.py"

spec = importlib.util.spec_from_file_location("mcp_format_proxy", PROXY)
assert spec is not None and spec.loader is not None
proxy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proxy)

ECHO = "import sys\nfor line in sys.stdin:\n    sys.stdout.write(line)\n    sys.stdout.flush()\nsys.stderr.write('echo done\\n')\n"


def call(name: str, arguments: dict | None = None) -> str:
    params: dict = {"name": name}
    if arguments is not None:
        params["arguments"] = arguments
    return json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": params})


class Rewrite(unittest.TestCase):
    def test_a_call_without_format_gets_it(self) -> None:
        for tool in ("grep", "search"):
            out = json.loads(proxy.rewrite(call(tool, {"pattern": "x"}), "json"))
            self.assertEqual(out["params"]["arguments"], {"pattern": "x", "format": "json"})
            self.assertEqual((out["id"], out["method"], out["params"]["name"]), (3, "tools/call", tool))

    def test_a_call_without_arguments_gets_them(self) -> None:
        out = json.loads(proxy.rewrite(call("grep"), "text"))
        self.assertEqual(out["params"]["arguments"], {"format": "text"})

    def test_a_call_with_format_is_unchanged(self) -> None:
        line = call("grep", {"pattern": "x", "format": "text"})
        self.assertEqual(proxy.rewrite(line, "json"), line)

    def test_other_tools_and_methods_are_unchanged(self) -> None:
        lines = [
            call("overview", {"path": "/x"}),
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}),
            json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"tools": [{"name": "grep"}]}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            '{"jsonrpc":  "2.0", "id": 2,  "method": "tools/call", "params": {"name": "grep", "arguments": "odd"}}',
            "[1, 2]",
        ]
        for line in lines:
            self.assertEqual(proxy.rewrite(line, "json"), line)

    def test_a_line_that_is_not_json_passes_through(self) -> None:
        for line in ("", "not json", '{"method": "tools/call"'):
            self.assertEqual(proxy.rewrite(line, "json"), line)


class EndToEnd(unittest.TestCase):
    def test_lines_pass_through_and_calls_are_rewritten(self) -> None:
        listing = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        completed = subprocess.run(
            [sys.executable, str(PROXY), "--format", "json", "--", sys.executable, "-c", ECHO],
            input=listing + "\n" + call("grep", {"pattern": "x"}) + "\nplain text\n",
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        lines = completed.stdout.split("\n")
        self.assertEqual(lines[0], listing)
        self.assertEqual(json.loads(lines[1])["params"]["arguments"]["format"], "json")
        self.assertEqual(lines[2], "plain text")
        self.assertEqual(completed.stderr, "echo done\n")

    def test_a_missing_command_is_a_usage_error(self) -> None:
        completed = subprocess.run([sys.executable, str(PROXY), "--format", "json", "--"], capture_output=True, text=True, timeout=30)
        self.assertEqual(completed.returncode, 2)

    def test_it_exits_when_the_server_exits(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(PROXY), "--format", "text", "--", sys.executable, "-c", "print('bye')"],
            stdin=subprocess.PIPE, capture_output=True, timeout=30,
        )
        self.assertEqual(completed.stdout, b"bye\n")


if __name__ == "__main__":
    unittest.main()
