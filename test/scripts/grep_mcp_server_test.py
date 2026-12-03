import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SERVER = ROOT / "scripts" / "grep_mcp_server.py"


class Client:
    def __init__(self, path: pathlib.Path) -> None:
        self.proc = subprocess.Popen(
            [sys.executable, str(SERVER), "--file", str(path)],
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

    def grep(self, **arguments) -> dict:
        return self.request("tools/call", {"name": "grep", "arguments": arguments})["result"]

    def close(self) -> int:
        assert self.proc.stdin is not None
        self.proc.stdin.close()
        code = self.proc.wait(timeout=10)
        self.proc.stdout.close()
        self.proc.stderr.close()
        return code


class GrepServerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="grep-mcp-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.file = self.tmp / "data.log"
        rows = [b"alpha one", b"Beta two", b"alpha three", b"bin \xff\xfe alpha", b"x" * 3000 + b" alpha"]
        rows += [b"many alpha %d" % number for number in range(1500)]
        self.file.write_bytes(b"\n".join(rows) + b"\n")
        self.other = self.tmp / "other.log"
        self.other.write_text("secret alpha\n", encoding="utf-8")
        self.client = Client(self.file)
        self.addCleanup(self.client.close)

    def text(self, result: dict) -> str:
        self.assertEqual(len(result["content"]), 1)
        return result["content"][0]["text"]

    def test_handshake_and_tool_list(self) -> None:
        initialized = self.client.request("initialize", {"protocolVersion": "2025-06-18"})["result"]
        self.assertEqual(initialized["protocolVersion"], "2025-06-18")
        self.assertIn("tools", initialized["capabilities"])
        self.assertEqual(self.client.request("initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"], "2025-11-25")
        assert self.client.proc.stdin is not None
        self.client.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")  # no reply
        tools = self.client.request("tools/list")["result"]["tools"]
        self.assertEqual([tool["name"] for tool in tools], ["grep"])
        schema = tools[0]["inputSchema"]
        self.assertEqual(schema["required"], ["pattern"])
        self.assertEqual(sorted(schema["properties"]), ["fixed_string", "ignore_case", "max_lines", "pattern"])
        self.assertEqual(self.client.request("ping")["result"], {})

    def test_numbered_matches_in_file_order(self) -> None:
        result = self.client.grep(pattern="alpha (one|three)")
        self.assertFalse(result["isError"])
        self.assertEqual(self.text(result), "no line matched")  # basic regex: the parentheses are literal
        result = self.client.grep(pattern="alpha \\(one\\|three\\)")
        self.assertEqual(self.text(result), "1:alpha one\n3:alpha three")
        result = self.client.grep(pattern="alpha one\\|alpha three")
        self.assertEqual(self.text(result), "1:alpha one\n3:alpha three")

    def test_fixed_and_ignore_case(self) -> None:
        self.assertEqual(self.text(self.client.grep(pattern="beta", fixed_string=True)), "no line matched")
        self.assertEqual(self.text(self.client.grep(pattern="beta", fixed_string=True, ignore_case=True)), "2:Beta two")
        self.assertEqual(self.text(self.client.grep(pattern="a.pha one", fixed_string=True)), "no line matched")
        self.assertEqual(self.text(self.client.grep(pattern="a.pha one")), "1:alpha one")

    def test_max_lines_default_and_cap(self) -> None:
        default = self.text(self.client.grep(pattern="alpha", fixed_string=True)).split("\n")
        self.assertEqual(len(default), 11)
        self.assertTrue(default[-1].startswith("[more lines match"))
        self.assertEqual(len(self.text(self.client.grep(pattern="alpha", fixed_string=True, max_lines=3)).split("\n")), 4)
        top = self.text(self.client.grep(pattern="alpha", fixed_string=True, max_lines=1000)).split("\n")
        self.assertEqual(len(top), 1001)
        for bad in (0, 1001, -1, "5", 2.5, True):
            result = self.client.grep(pattern="alpha", max_lines=bad)
            self.assertTrue(result["isError"], bad)
        exact = self.text(self.client.grep(pattern="Beta", max_lines=1))
        self.assertEqual(exact, "2:Beta two")  # nothing more matches, so no note

    def test_binary_and_long_lines(self) -> None:
        rows = self.text(self.client.grep(pattern="bin", fixed_string=True))
        self.assertTrue(rows.startswith("4:bin "))
        self.assertIn("alpha", rows)
        long = self.text(self.client.grep(pattern="xxxx", fixed_string=True))
        self.assertTrue(long.startswith("5:xxx"))
        self.assertTrue(long.endswith("…"))
        self.assertLess(len(long), 2100)

    def test_other_paths_are_refused(self) -> None:
        refused = self.client.grep(pattern="secret", path=str(self.other))
        self.assertTrue(refused["isError"])
        self.assertNotIn("secret alpha", self.text(refused))
        self.assertTrue(self.client.grep(pattern="alpha", path="/etc/passwd")["isError"])
        self.assertTrue(self.client.grep(pattern="alpha", path=5)["isError"])
        link = self.tmp / "link.log"
        link.symlink_to(self.other)
        self.assertTrue(self.client.grep(pattern="secret", path=str(link))["isError"])
        self.assertEqual(self.text(self.client.grep(pattern="alpha one", path=str(self.file))), "1:alpha one")
        self.assertTrue(self.client.grep(pattern="alpha", files=[str(self.other)])["isError"])

    def test_bad_arguments(self) -> None:
        for arguments in ({}, {"pattern": ""}, {"pattern": "a\nb"}, {"pattern": 3}, {"pattern": "a", "ignore_case": "yes"}, {"pattern": "[unclosed"}):
            self.assertTrue(self.client.grep(**arguments)["isError"], arguments)
        self.assertNotIn(str(self.tmp), self.text(self.client.grep(pattern="[unclosed")))

    def test_protocol_errors(self) -> None:
        self.assertEqual(self.client.request("nope")["error"]["code"], -32601)
        self.assertEqual(self.client.request("tools/call", {"name": "other", "arguments": {}})["error"]["code"], -32602)
        self.assertEqual(self.client.raw("{not json")["error"]["code"], -32700)
        self.assertEqual(self.client.raw("[1]")["error"]["code"], -32600)
        self.assertEqual(self.client.grep(pattern="alpha one")["isError"], False)  # still serving

    def test_exit_at_eof_and_missing_file(self) -> None:
        self.assertEqual(self.client.close(), 0)
        completed = subprocess.run([sys.executable, str(SERVER), "--file", str(self.tmp / "absent")], capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 2)


if __name__ == "__main__":
    unittest.main()
