import importlib.machinery
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "eval-agent-tasks"
FIXTURE = ROOT / "test" / "scripts" / "fixtures" / "agent-tasks"
SHIPPED_TASKS = ROOT / "test" / "eval" / "otel-demo" / "tasks" / "agent_tasks.jsonl"
EVAL_DOC = ROOT / "docs" / "eval.md"
METHOD_DOC = ROOT / "docs" / "method.md"


def load_script():
    loader = importlib.machinery.SourceFileLoader("eval_agent_tasks", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None:
        raise AssertionError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


eat = load_script()


def fixture_args(fixture: pathlib.Path = FIXTURE, tasks: pathlib.Path | None = None) -> list[str]:
    return [
        "--binary",
        str(fixture / "fake_mcp_server.py"),
        "--tasks",
        str(tasks or fixture / "tasks.jsonl"),
        "--manifest",
        str(fixture / "manifest.json"),
        "--faults",
        str(fixture / "faults.json"),
        "--data-dir",
        str(fixture / "data"),
    ]


def run_script(*extra: str, mode: str = "ok", env: dict | None = None, cwd: pathlib.Path | None = None, base: list[str] | None = None):
    environment = {key: value for key, value in os.environ.items() if key not in ("NESSO_BINARY", "FAKE_MCP_MODE")}
    environment["FAKE_MCP_MODE"] = mode
    environment.update(env or {})
    arguments = fixture_args() if base is None else base
    return subprocess.run(
        [sys.executable, str(SCRIPT), *arguments, *extra],
        capture_output=True,
        text=True,
        check=False,
        env=environment,
        cwd=cwd,
    )


def report_of(completed: subprocess.CompletedProcess[str]) -> dict:
    return json.loads(completed.stdout)


def by_id(report: dict) -> dict[str, dict]:
    return {task["id"]: task for task in report["tasks"]}


def row_json(record: str, rank: int, line: int, text: str, source: str = "otel_demo_containers.log") -> str:
    row = {"schema_version": 2, "record": record, "rank": rank, "source": source, "line": line, "text": text}
    return json.dumps(row, ensure_ascii=False, separators=(",", ":"))


CONTAINER_LINES = (FIXTURE / "data" / "otel_demo_containers.log").read_text(encoding="utf-8").split("\n")[:-1]


class RunTest(unittest.TestCase):
    """The fixture tasks against the fake server, with the numbers worked out by hand."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.completed = run_script()
        cls.report = report_of(cls.completed)
        cls.tasks = by_id(cls.report)

    def test_exit_and_shape(self) -> None:
        self.assertEqual(self.completed.returncode, 0, self.completed.stderr)
        self.assertEqual(self.report["schema_version"], 1)
        self.assertEqual([task["id"] for task in self.report["tasks"]], ["pay-containers", "gc-containers", "pay-otlp", "pay-case", "gc-otlp", "gc-search-raw-log"])
        self.assertEqual(self.report["server"], {"exit_code": 0, "info": {"name": "fake-nesso", "version": "0.0.0"}, "shutdown": "exited"})
        self.assertNotIn("stderr_tail", self.report["server"])
        self.assertIn("6 tasks", self.completed.stderr)

    def test_fault_line_hits_misses_and_positions(self) -> None:
        expected = {
            # id: (nesso hit, nesso position, grep hit, grep position)
            "pay-containers": (True, 2, True, 1),  # overview rows 1..3 hold line 2 at position 2
            "gc-containers": (True, 1, True, 1),
            "pay-otlp": (False, None, True, 1),  # "timeout" matches line 3 only, the fault is line 2
            "pay-case": (True, 1, False, None),  # grep -F is case-sensitive: "Payment" is not "payment"
            "gc-otlp": (False, None, False, None),  # no label lines, no match
            "gc-search-raw-log": (True, 1, True, 1),
        }
        for task_id, (nesso_hit, nesso_at, grep_hit, grep_at) in expected.items():
            task = self.tasks[task_id]
            self.assertEqual(task["nesso"]["fault_line_returned"], nesso_hit, task_id)
            self.assertEqual(task["nesso"]["first_fault_line_position"], nesso_at, task_id)
            self.assertEqual(task["grep"]["fault_line_returned"], grep_hit, task_id)
            self.assertEqual(task["grep"]["first_fault_line_position"], grep_at, task_id)
            self.assertEqual(task["nesso"]["status"], "ok", task_id)
            self.assertEqual(task["grep"]["status"], "ok", task_id)

    def test_bytes_and_rows(self) -> None:
        # grep: "2:payment<TAB>ts<TAB>Payment request failed. Invalid token.\n" is 80 bytes, and lines 2 and 5 match.
        self.assertEqual(self.tasks["pay-containers"]["grep"]["bytes"], 160)
        self.assertEqual(self.tasks["pay-containers"]["grep"]["rows_returned"], 2)
        # "3:ad<TAB>ts<TAB>Feature Flag adManualGc enabled, performing a manual gc now\n" is 96 bytes.
        self.assertEqual(self.tasks["gc-containers"]["grep"]["bytes"], 96)
        self.assertEqual(self.tasks["pay-case"]["grep"]["bytes"], 0)
        self.assertEqual(self.tasks["gc-search-raw-log"]["grep"]["bytes"], 96)  # two patterns, -i, one matching line
        # nesso: the text blocks of a call joined by one newline, summed over the steps.
        overview = [row_json("event_type", rank, rank, CONTAINER_LINES[rank - 1]) for rank in (1, 2, 3)]
        grep_one = [row_json("match", 1, 2, CONTAINER_LINES[1])]
        expected = len("\n".join(overview).encode()) + len("\n".join(grep_one).encode())
        self.assertEqual(self.tasks["pay-containers"]["nesso"]["bytes"], expected)
        self.assertEqual(self.tasks["pay-containers"]["nesso"]["bytes"], 736)
        self.assertEqual(self.tasks["pay-containers"]["nesso"]["rows_returned"], 3)  # line 2 came twice
        # A reply that is not a row ("no match") yields no row, and its bytes still count.
        self.assertEqual(self.tasks["gc-otlp"]["nesso"]["bytes"], len("no line matched the query"))
        self.assertEqual(self.tasks["gc-otlp"]["nesso"]["rows_returned"], 0)

    def test_summary_and_pairs(self) -> None:
        self.assertEqual([self.tasks[name]["paired"] for name in self.tasks], ["loss", "loss", "loss", "win", "tie", "loss"])
        self.assertEqual(
            self.report["summary"],
            {
                "tasks": 6,
                "nesso": {"tasks_with_fault_line": 4, "errors": 0, "total_bytes": 1812, "median_bytes": 196},
                "grep": {"tasks_with_fault_line": 4, "errors": 0, "total_bytes": 505, "median_bytes": 96},
                "paired_nesso_vs_grep": {"win": 1, "tie": 1, "loss": 4},
            },
        )

    def test_inputs_are_hashed_without_paths(self) -> None:
        inputs = self.report["inputs"]
        self.assertEqual(inputs["tasks"][0]["name"], "tasks.jsonl")
        self.assertEqual(len(inputs["tasks"][0]["sha256"]), 64)
        self.assertEqual(inputs["datasets"]["containers"]["name"], "otel_demo_containers.log")
        self.assertEqual(inputs["labels_source_sha256"], "0" * 64)
        self.assertNotIn(str(ROOT), self.completed.stdout)


class ProtocolTest(unittest.TestCase):
    def test_handshake_and_scripted_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            log = pathlib.Path(temp) / "messages.log"
            completed = run_script(env={"FAKE_MCP_LOG": str(log)})
            self.assertEqual(completed.returncode, 0, completed.stderr)
            messages = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        methods = [message["method"] for message in messages]
        self.assertEqual(methods, ["initialize", "notifications/initialized", "tools/list"] + ["tools/call"] * 7)
        self.assertEqual(messages[0]["params"]["protocolVersion"], "2025-11-25")
        self.assertEqual(messages[0]["params"]["clientInfo"]["name"], "eval-agent-tasks")
        self.assertNotIn("id", messages[1])  # a notification has no id
        calls = [m for m in messages[2:] if m["method"] == "tools/call"]
        self.assertEqual([message["id"] for message in messages if "id" in message], list(range(1, 10)))
        self.assertTrue(all(message["jsonrpc"] == "2.0" for message in messages))
        self.assertEqual([call["params"]["name"] for call in calls], ["overview", "grep", "grep", "grep", "grep", "grep", "search"])
        containers = str((FIXTURE / "data" / "otel_demo_containers.log").resolve())
        otlp = str((FIXTURE / "data" / "otel_demo_otlp.jsonl").resolve())
        self.assertEqual(calls[0]["params"]["arguments"], {"files": [containers], "top_k": 3})
        self.assertEqual(calls[1]["params"]["arguments"], {"query": "request failed", "files": [containers], "top_k": 1})
        self.assertEqual(calls[2]["params"]["arguments"], {"query": "manual gc", "files": [containers], "top_k": 1, "mode": "lexical"})
        # The derived OTLP file keeps its text in "body"; the containers log has no JSON field to name.
        self.assertEqual(calls[3]["params"]["arguments"], {"query": "timeout", "files": [otlp], "json_field": "body", "top_k": 2})
        self.assertEqual(calls[5]["params"]["arguments"]["json_field"], "body")
        self.assertEqual(eat.DERIVED_OTLP_TEXT_FIELD, "body")
        self.assertEqual(eat.DATASET_JSON_FIELD, {"otlp": "body"})
        self.assertEqual([call["params"]["arguments"].get("json_field") for call in calls], [None, None, None, "body", None, "body", None])
        self.assertEqual(calls[6]["params"]["arguments"], {"query": "manual gc", "index": containers, "top_k": 5, "privacy": False})

    def test_server_started_as_nesso_mcp_with_model_dir(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            wrapper = pathlib.Path(temp) / "nesso"
            argv_log = pathlib.Path(temp) / "argv.txt"
            wrapper.write_text(
                f'#!/bin/sh\nprintf "%s\\n" "$@" > "{argv_log}"\nexec "{sys.executable}" "{FIXTURE / "fake_mcp_server.py"}" "$@"\n',
                encoding="utf-8",
            )
            wrapper.chmod(0o755)
            base = fixture_args()
            base[1] = str(wrapper)
            completed = run_script("--model-dir", "/models", base=base)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(argv_log.read_text(encoding="utf-8").split(), ["mcp", "--model-dir", "/models"])

    def test_binary_from_the_environment(self) -> None:
        base = fixture_args()
        index = base.index("--binary")
        binary = base[index + 1]
        del base[index : index + 2]
        completed = run_script(base=base, env={"NESSO_BINARY": binary})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        missing = run_script(base=base)
        self.assertEqual(missing.returncode, 2)
        self.assertIn("NESSO_BINARY", missing.stderr)

    def test_binary_must_be_executable(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            plain = pathlib.Path(temp) / "nesso"
            plain.write_text("x", encoding="utf-8")
            base = fixture_args()
            base[1] = str(plain)
            failed = run_script(base=base)
            self.assertEqual(failed.returncode, 2)
            self.assertIn("not an executable file", failed.stderr)
            plain.chmod(0o755)  # executable, but not a program: the exec fails
            failed = run_script(base=base)
            self.assertEqual(failed.returncode, 1)
            self.assertEqual(report_of(failed)["tasks"][0]["nesso"]["error"], "initialize: cannot start the server")

    def test_blank_lines_and_full_paths_do_not_change_the_result(self) -> None:
        plain = report_of(run_script())
        blank = report_of(run_script(mode="blank_lines"))
        self.assertEqual(plain, blank)
        full = report_of(run_script(mode="full_source"))
        for task in full["tasks"]:
            reference = by_id(plain)[task["id"]]
            self.assertEqual(task["nesso"]["fault_line_returned"], reference["nesso"]["fault_line_returned"], task["id"])
            self.assertEqual(task["nesso"]["first_fault_line_position"], reference["nesso"]["first_fault_line_position"], task["id"])
        # The source is the whole path now, so a row is longer.
        self.assertGreater(by_id(full)["gc-containers"]["nesso"]["bytes"], by_id(plain)["gc-containers"]["nesso"]["bytes"])


class FailureTest(unittest.TestCase):
    def check_failure(self, mode: str, message: str, first_bytes: int = 0) -> dict:
        completed = run_script("--timeout", "5", "--shutdown-timeout", "1", mode=mode)
        self.assertEqual(completed.returncode, 1, (mode, completed.stderr))
        report = report_of(completed)
        first = report["tasks"][0]["nesso"]
        self.assertEqual(first["status"], "error", mode)
        self.assertEqual(first["error"], message, mode)
        self.assertFalse(first["fault_line_returned"], mode)
        self.assertEqual(first["bytes"], first_bytes, mode)
        # The grep arm does not depend on the server.
        self.assertTrue(all(task["grep"]["status"] == "ok" for task in report["tasks"]), mode)
        self.assertEqual(report["summary"]["grep"]["tasks_with_fault_line"], 4, mode)
        return report

    def test_malformed_responses(self) -> None:
        cases = {
            "bad_json": "step 1: the response is not valid JSON",
            "not_object": "step 1: the response is not a JSON object",
            "wrong_id": "step 1: the response id does not match the request",
            "rpc_error": "step 1: JSON-RPC error -32602: bad params",
            "no_result": "step 1: the response has no result object",
            "bad_content": "step 1: a content block is not a text block",
            "crash": "step 1: the server exited before it answered",
        }
        for mode, message in cases.items():
            with self.subTest(mode=mode):
                report = self.check_failure(mode, message)
                # After the first failure the other tasks do not call the server again.
                for task in report["tasks"][1:]:
                    self.assertEqual(task["nesso"]["error"], "server unavailable after an earlier failure")
                    self.assertEqual(task["nesso"]["bytes"], 0)

    def test_error_result_is_a_task_result_and_the_session_continues(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            log = pathlib.Path(temp) / "messages.log"
            completed = run_script("--timeout", "5", "--shutdown-timeout", "1", mode="error_result", env={"FAKE_MCP_LOG": str(log)})
            calls = [m for m in [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()][2:] if m["method"] == "tools/call"]
        self.assertEqual(completed.returncode, 1, completed.stderr)  # an arm errored
        report = report_of(completed)
        first = report["tasks"][0]["nesso"]
        self.assertEqual(first["status"], "error")
        self.assertEqual(first["error"], "step 1: the tool returned an error result: boom")
        self.assertEqual(first["bytes"], len("boom"))
        self.assertEqual((first["fault_line_returned"], first["rows_returned"]), (False, 0))
        # The second step of the failed task was not called; every later task ran on the same, healthy server.
        self.assertEqual(len(calls), 6)
        for task in report["tasks"][1:]:
            self.assertEqual(task["nesso"]["status"], "ok", task["id"])
        self.assertEqual(report["summary"]["nesso"]["errors"], 1)
        self.assertEqual(report["summary"]["nesso"]["tasks_with_fault_line"], 4 - 1)
        self.assertEqual(report["server"]["shutdown"], "exited")
        self.assertIn("stderr_tail", report["server"])

    def test_error_in_a_later_step_keeps_the_rows_of_the_earlier_steps(self) -> None:
        completed = run_script("--timeout", "5", "--shutdown-timeout", "1", mode="error_result", env={"FAKE_MCP_ERROR_CALL": "2"})
        task = by_id(report_of(completed))["pay-containers"]["nesso"]
        self.assertEqual(task["error"], "step 2: the tool returned an error result: boom")
        self.assertEqual((task["fault_line_returned"], task["first_fault_line_position"], task["rows_returned"]), (True, 2, 3))
        overview = "\n".join(row_json("event_type", rank, rank, CONTAINER_LINES[rank - 1]) for rank in (1, 2, 3))
        self.assertEqual(task["bytes"], len(overview.encode()) + len("boom"))

    def test_run_nesso_task_separates_tool_errors_from_transport_errors(self) -> None:
        class Stub:
            def __init__(self, outcomes: list) -> None:
                self.outcomes = outcomes
                self.calls = 0

            def call_tool(self, name: str, arguments: dict):
                outcome = self.outcomes[self.calls]
                self.calls += 1
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome

        task = {"dataset": "containers", "steps": [{"tool": "grep", "query": "x", "top_k": 1}] * 3}
        path = pathlib.Path("log")
        stub = Stub([(["ab"], False), (["é", "tool said no"], True), ([], False)])
        self.assertEqual(eat.run_nesso_task(stub, task, path, path), ([], 2 + len("é\ntool said no".encode()), "step 2: the tool returned an error result: é\ntool said no", False))
        self.assertEqual(stub.calls, 2)
        stub = Stub([(["ab"], False), eat.McpError("timeout")])
        self.assertEqual(eat.run_nesso_task(stub, task, path, path), ([], 2, "step 2: timeout", True))

    def test_error_text_is_cut_at_a_fixed_length(self) -> None:
        self.assertEqual(eat.clip_text(["a", "b"]), "a\nb")
        self.assertEqual(eat.clip_text(["x" * eat.ERROR_TEXT_KEEP]), "x" * eat.ERROR_TEXT_KEEP)
        self.assertEqual(eat.clip_text(["x" * (eat.ERROR_TEXT_KEEP + 5)]), "x" * eat.ERROR_TEXT_KEEP + "…")

    def test_the_fake_rejects_a_jsonl_file_without_the_field_like_the_real_server(self) -> None:
        otlp = str(FIXTURE / "data" / "otel_demo_otlp.jsonl")

        def ask(arguments: dict) -> dict:
            requests = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "grep", "arguments": arguments}},
            ]
            stdin = "".join(json.dumps(request) + "\n" for request in requests)
            completed = subprocess.run([sys.executable, str(FIXTURE / "fake_mcp_server.py"), "mcp"], input=stdin, capture_output=True, text=True, check=True)
            return json.loads(completed.stdout.splitlines()[1])["result"]

        base = {"query": "timeout", "files": [otlp], "top_k": 2}
        failed = ask(base)
        self.assertTrue(failed["isError"])
        self.assertEqual(failed["content"][0]["text"], "nothing to search in 'otel_demo_otlp.jsonl': no indexable lines")
        self.assertNotIn("isError", ask({**base, "json_field": "body"}))

    def test_missing_tools_capability(self) -> None:
        completed = run_script("--timeout", "5", "--shutdown-timeout", "1", mode="no_tools_capability")
        self.assertEqual(completed.returncode, 1)
        report = report_of(completed)
        errors = {task["nesso"]["error"] for task in report["tasks"]}
        self.assertEqual(errors, {"initialize: the server does not declare the tools capability"})

    def test_crash_stderr_is_in_the_report_and_the_log(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            log = pathlib.Path(temp) / "nested" / "stderr.log"
            completed = run_script("--timeout", "5", "--stderr-log", str(log), mode="crash")
            self.assertEqual(completed.returncode, 1)
            self.assertIn("fake server: crashing", report_of(completed)["server"]["stderr_tail"])
            self.assertIn("fake server: crashing", log.read_text(encoding="utf-8"))
            self.assertEqual(report_of(completed)["server"]["exit_code"], 3)

    def test_healthy_stderr_stays_out_of_the_report(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            log = pathlib.Path(temp) / "stderr.log"
            completed = run_script("--stderr-log", str(log), mode="stderr_noise")
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertNotIn("stderr_tail", report_of(completed)["server"])
            self.assertIn("fake server: handling initialize", log.read_text(encoding="utf-8"))
            self.assertEqual(report_of(completed), report_of(run_script()))

    def test_a_hung_call_times_out_and_the_server_is_stopped(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            pid_file = pathlib.Path(temp) / "pid"
            completed = run_script("--timeout", "1", "--shutdown-timeout", "1", mode="hang", env={"FAKE_MCP_PID": str(pid_file)})
            self.assertEqual(completed.returncode, 1)
            report = report_of(completed)
            self.assertEqual(report["tasks"][0]["nesso"]["error"], "step 1: timeout")
            self.assertEqual(report["server"]["shutdown"], "terminated")
            self.assertTrue(all(task["grep"]["status"] == "ok" for task in report["tasks"]))
            pid = int(pid_file.read_text(encoding="utf-8"))
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def test_a_server_that_ignores_end_of_input_and_terminate_is_killed(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            pid_file = pathlib.Path(temp) / "pid"
            completed = run_script("--timeout", "5", "--shutdown-timeout", "1", mode="no_exit", env={"FAKE_MCP_PID": str(pid_file)})
            self.assertEqual(completed.returncode, 0, completed.stderr)  # every call was answered
            self.assertEqual(report_of(completed)["server"]["shutdown"], "killed")
            with self.assertRaises(ProcessLookupError):
                os.kill(int(pid_file.read_text(encoding="utf-8")), 0)

    def test_grep_errors_are_reported_not_hidden(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            tasks = pathlib.Path(temp) / "tasks.jsonl"
            task = {
                "id": "bad-regex",
                "fault": "payment-failure",
                "dataset": "containers",
                "grep": {"pattern": "[unclosed"},
                "steps": [{"tool": "grep", "query": "request failed", "top_k": 1}],
            }
            tasks.write_text(json.dumps(task) + "\n", encoding="utf-8")
            completed = run_script(base=fixture_args(tasks=tasks))
            self.assertEqual(completed.returncode, 1)
            grep = report_of(completed)["tasks"][0]["grep"]
            self.assertEqual(grep["status"], "error")
            self.assertEqual(grep["error"], "grep exited with status 2")


class GrepArmTest(unittest.TestCase):
    def one_task(self, grep: dict, query: str) -> dict:
        task = {
            "id": "unicode",
            "fault": "payment-failure",
            "dataset": "containers",
            "grep": grep,
            "steps": [{"tool": "grep", "query": query, "top_k": 1}],
        }
        with tempfile.TemporaryDirectory() as temp:
            tasks = pathlib.Path(temp) / "tasks.jsonl"
            tasks.write_text(json.dumps(task) + "\n", encoding="utf-8")
            # A UTF-8 locale in the caller must not leak into the grep run.
            completed = run_script(base=fixture_args(tasks=tasks), env={"LC_ALL": "en_US.UTF-8", "LANG": "en_US.UTF-8"})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return report_of(completed)["tasks"][0]

    def test_utf8_bytes_on_both_arms(self) -> None:
        task = self.one_task({"pattern": "Zürich", "fixed": True}, "zürich")
        line = CONTAINER_LINES[5]
        self.assertEqual(task["grep"]["bytes"], len(f"6:{line}\n".encode()))
        self.assertGreater(len(f"6:{line}\n".encode()), len(f"6:{line}\n"))  # the u-umlaut is two bytes
        self.assertEqual(task["nesso"]["bytes"], len(row_json("match", 1, 6, line).encode()))
        self.assertGreater(task["nesso"]["bytes"], len(row_json("match", 1, 6, line)))

    def test_ignore_case_is_ascii_only_under_the_c_locale(self) -> None:
        self.assertEqual(self.one_task({"pattern": "ZURICH WAREHOUSE", "fixed": True, "ignore_case": True}, "zürich")["grep"]["bytes"], 0)
        self.assertEqual(self.one_task({"pattern": "cart EMPTIED", "fixed": True, "ignore_case": True}, "zürich")["grep"]["rows_returned"], 1)

    def test_max_lines_keeps_the_first_matching_lines_in_file_order(self) -> None:
        # "failed" is on lines 2, 5 and 7 of the fixture file.
        full = self.one_task({"pattern": "failed", "fixed": True}, "q")["grep"]
        self.assertEqual(full["rows_returned"], 3)
        one = self.one_task({"pattern": "failed", "fixed": True, "max_lines": 1}, "q")["grep"]
        self.assertEqual((one["rows_returned"], one["bytes"]), (1, len(f"2:{CONTAINER_LINES[1]}\n".encode())))
        self.assertLess(one["bytes"], full["bytes"])
        two = self.one_task({"pattern": "failed", "fixed": True, "max_lines": 2}, "q")["grep"]
        self.assertEqual((two["rows_returned"], two["bytes"]), (2, len(f"2:{CONTAINER_LINES[1]}\n5:{CONTAINER_LINES[4]}\n".encode())))
        self.assertEqual(self.one_task({"pattern": "failed", "fixed": True, "max_lines": 3}, "q")["grep"], full)
        many = self.one_task({"pattern": "failed", "fixed": True, "max_lines": 1000}, "q")["grep"]
        self.assertEqual(many, full)

    def test_a_relevant_line_past_the_cap_is_not_a_hit(self) -> None:
        # Every line of the fixture matches; the labelled lines of payment-failure are 2 and 5.
        stamp = "2026-12-03T10:00:0"
        first = self.one_task({"pattern": stamp, "fixed": True, "max_lines": 1}, "q")["grep"]
        self.assertEqual((first["fault_line_returned"], first["rows_returned"]), (False, 1))
        second = self.one_task({"pattern": stamp, "fixed": True, "max_lines": 2}, "q")["grep"]
        self.assertEqual((second["fault_line_returned"], second["first_fault_line_position"], second["rows_returned"]), (True, 2, 2))
        self.assertEqual(second["bytes"], sum(len(f"{n}:{CONTAINER_LINES[n - 1]}\n".encode()) for n in (1, 2)))
        unlimited = self.one_task({"pattern": stamp, "fixed": True}, "q")["grep"]
        self.assertEqual(unlimited["rows_returned"], 7)

    def test_regex_and_fixed_patterns(self) -> None:
        # Without -F the dot is a regex dot and matches the "." and any other character.
        self.assertEqual(self.one_task({"pattern": "failed. Invalid"}, "zürich")["grep"]["rows_returned"], 2)
        self.assertEqual(self.one_task({"pattern": "order placed id 100[0-9]"}, "zürich")["grep"]["rows_returned"], 1)
        self.assertEqual(self.one_task({"pattern": "order placed id 100[0-9]", "fixed": True}, "zürich")["grep"]["rows_returned"], 0)
        # A pattern that starts with a dash is a pattern, and a list is an OR.
        self.assertEqual(self.one_task({"pattern": "-x-"}, "zürich")["grep"]["rows_returned"], 0)
        self.assertEqual(self.one_task({"pattern": ["card charged", "cart emptied"]}, "zürich")["grep"]["rows_returned"], 2)


class DeterminismTest(unittest.TestCase):
    def test_two_runs_are_byte_identical(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            outputs = []
            for name in ("one", "two"):
                directory = pathlib.Path(temp) / name
                completed = run_script("--out", str(directory / "report.json"), "--markdown", str(directory / "report.md"))
                self.assertEqual(completed.returncode, 0, completed.stderr)
                outputs.append(((directory / "report.json").read_bytes(), (directory / "report.md").read_bytes(), completed.stdout))
            self.assertEqual(outputs[0], outputs[1])
            self.assertEqual(outputs[0][2], "")  # --out keeps stdout empty

    def test_stdout_report_equals_the_file_and_ignores_cwd_and_location(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            moved = pathlib.Path(temp) / "elsewhere" / "fixtures"
            shutil.copytree(FIXTURE, moved)
            first = run_script("--out", "-")
            second = run_script(cwd=pathlib.Path(temp), base=fixture_args(moved))
            self.assertEqual(first.returncode, 0)
            self.assertEqual(first.stdout, second.stdout)
            self.assertTrue(first.stdout.endswith("}\n"))
            self.assertEqual(first.stdout, eat.render_json(json.loads(first.stdout)))  # sorted keys, two-space indent

    def test_markdown_table(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "deep" / "report.md"
            self.assertEqual(run_script("--markdown", str(path)).returncode, 0)
            lines = path.read_text(encoding="utf-8").split("\n")
        self.assertEqual(lines[2], "| pay-containers | payment-failure | containers | yes | 2 | 736 | yes | 1 | 160 | loss |")
        self.assertEqual(lines[5], "| pay-case | payment-failure | containers | yes | 1 | 546 | no | - | 0 | win |")
        self.assertIn("| nesso | 4 / 6 | 0 | 1812 | 196 |", lines)
        self.assertIn("Paired per task, nesso against grep: 1 win, 1 tie, 4 loss.", lines)
        self.assertEqual(lines[-1], "")


class RefusalTest(unittest.TestCase):
    def test_placeholder_manifest_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            manifest = pathlib.Path(temp) / "manifest.json"
            manifest.write_text(json.dumps({"schema": 1, "status": "placeholder", "windows": [], "storage": None}), encoding="utf-8")
            base = [*fixture_args()]
            base[base.index("--manifest") + 1] = str(manifest)
            refused = run_script(base=base)
        self.assertEqual(refused.returncode, 2)
        self.assertIn("placeholder", refused.stderr)
        self.assertEqual(refused.stdout, "")
        # With the committed defaults and an empty data directory nothing can be scored, whatever build/ holds.
        with tempfile.TemporaryDirectory() as temp:
            empty = run_script(base=["--binary", str(FIXTURE / "fake_mcp_server.py"), "--data-dir", temp])
        self.assertEqual(empty.returncode, 2)
        self.assertIn("labels file", empty.stderr)

    def test_the_committed_task_file_validates_against_the_committed_faults(self) -> None:
        faults = {fault["id"] for fault in json.loads((ROOT / "test" / "eval" / "otel-demo" / "faults.json").read_text(encoding="utf-8"))["faults"]}
        tasks = eat.parse_tasks(SHIPPED_TASKS.read_text(encoding="utf-8"), SHIPPED_TASKS.name, faults, set())
        self.assertTrue(tasks)

    def test_an_empty_task_file_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            empty = pathlib.Path(temp) / "empty.jsonl"
            empty.write_text("# no tasks\n", encoding="utf-8")
            refused = run_script(base=fixture_args(tasks=empty))
        self.assertEqual(refused.returncode, 2)
        self.assertIn("no tasks", refused.stderr)

    def test_tasks_of_uncaptured_faults_are_refused(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            tasks = pathlib.Path(temp) / "tasks.jsonl"
            task = {"id": "x", "fault": "payment-unreachable", "dataset": "containers", "grep": {"pattern": "x"}, "steps": [{"tool": "overview", "top_k": 1}]}
            tasks.write_text(json.dumps(task) + "\n", encoding="utf-8")
            refused = run_script(base=fixture_args(tasks=tasks))
        self.assertEqual(refused.returncode, 2)
        self.assertIn("not captured", refused.stderr)

    def test_missing_data_and_index_files_are_refused(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            moved = pathlib.Path(temp) / "fixtures"
            shutil.copytree(FIXTURE, moved)
            (moved / "data" / "otel_demo_otlp.jsonl").unlink()
            refused = run_script(base=fixture_args(moved))
            self.assertEqual(refused.returncode, 2)
            self.assertIn("missing data file", refused.stderr)
            shutil.copyfile(FIXTURE / "data" / "otel_demo_otlp.jsonl", moved / "data" / "otel_demo_otlp.jsonl")
            task = {"id": "s", "fault": "ad-manual-gc", "dataset": "containers", "grep": {"pattern": "x"}, "steps": [{"tool": "search", "query": "q", "index": "none.nesso", "top_k": 1}]}
            tasks = moved / "search.jsonl"
            tasks.write_text(json.dumps(task) + "\n", encoding="utf-8")
            refused = run_script(base=fixture_args(moved, tasks))
            self.assertEqual(refused.returncode, 2)
            self.assertIn("missing index", refused.stderr)

    def test_a_duplicate_id_across_files_and_bad_timeouts(self) -> None:
        tasks = str(FIXTURE / "tasks.jsonl")
        refused = run_script("--tasks", tasks)
        self.assertEqual(refused.returncode, 2)
        self.assertIn("duplicate id", refused.stderr)
        self.assertEqual(run_script("--timeout", "0").returncode, 2)

    def test_a_task_file_error_names_file_and_line(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            tasks = pathlib.Path(temp) / "broken.jsonl"
            tasks.write_text("# comment\n\n{oops\n", encoding="utf-8")
            refused = run_script(base=fixture_args(tasks=tasks))
        self.assertEqual(refused.returncode, 2)
        self.assertIn("broken.jsonl:3: invalid JSON", refused.stderr)


def good_task(**changes: object) -> dict:
    task: dict = {
        "id": "t1",
        "fault": "payment-failure",
        "dataset": "containers",
        "grep": {"pattern": "failed"},
        "steps": [{"tool": "overview", "top_k": 5}, {"tool": "grep", "query": "failed", "top_k": 5}],
    }
    task.update(changes)
    return task


def parse(*tasks: object, text: str | None = None) -> list[dict]:
    body = text if text is not None else "\n".join(task if isinstance(task, str) else json.dumps(task) for task in tasks)
    return eat.parse_tasks(body, "tasks.jsonl", {"payment-failure", "ad-manual-gc"}, set())


class ValidationTest(unittest.TestCase):
    def assert_rejected(self, message: str, *tasks: object, text: str | None = None) -> None:
        with self.assertRaises(eat.UsageError) as raised:
            parse(*tasks, text=text)
        self.assertIn(message, str(raised.exception))
        self.assertTrue(str(raised.exception).startswith("tasks.jsonl:"), str(raised.exception))

    def step_task(self, *steps: dict) -> dict:
        return good_task(steps=list(steps))

    def test_a_good_task_and_the_limits(self) -> None:
        parsed = parse(good_task(), text="# comment\n\n" + json.dumps(good_task(id="t2")))
        self.assertEqual([task["id"] for task in parsed], ["t2"])
        self.assertEqual(parse(good_task())[0]["grep"], {"patterns": ["failed"], "ignore_case": False, "fixed": False})
        self.assertEqual(parse(good_task(grep={"pattern": "a", "max_lines": 10}))[0]["grep"]["max_lines"], 10)
        for max_lines in (1, 1000):
            parse(good_task(grep={"pattern": "a", "max_lines": max_lines}))
        for top_k in (1, 1000):
            parse(self.step_task({"tool": "overview", "top_k": top_k}))
        parse(good_task(steps=[{"tool": "overview", "top_k": 1}] * 8))
        parse(good_task(grep={"pattern": ["a"] * 16, "fixed": True, "ignore_case": True}))
        parse(good_task(split="test", relevant_token="abc"), good_task(id="t2", split="dev"))
        parse(self.step_task({"tool": "search", "query": "q", "index": "sub/c.nesso", "top_k": 3, "mode": "dense", "privacy": True}))

    def test_task_level_errors(self) -> None:
        self.assert_rejected("unknown key 'extra'", {**good_task(), "extra": 1})
        self.assert_rejected("missing steps", {key: value for key, value in good_task().items() if key != "steps"})
        self.assert_rejected("missing id", {key: value for key, value in good_task().items() if key != "id"})
        self.assert_rejected("id must match", good_task(id="Bad Id"))
        self.assert_rejected("id must match", good_task(id=5))
        self.assert_rejected("duplicate id 't1'", good_task(), good_task())
        self.assert_rejected("fault 'nope' is not in faults.json", good_task(fault="nope"))
        self.assert_rejected("dataset must be one of", good_task(dataset="syslog"))
        for split in ("all", "Dev", "heldout", None, 1):
            with self.subTest(split=split):
                self.assert_rejected("split must be one of dev, test", good_task(split=split))
        for token in ("", "a\nb", 5, None):
            with self.subTest(token=token):
                self.assert_rejected("relevant_token must be a non-empty single-line string", good_task(relevant_token=token))
        self.assert_rejected("steps must be a list of 1 to 8", good_task(steps=[]))
        self.assert_rejected("steps must be a list of 1 to 8", good_task(steps=[{"tool": "overview", "top_k": 1}] * 9))
        self.assert_rejected("steps must be a list of 1 to 8", good_task(steps="overview"))
        self.assert_rejected("expected a JSON object", text="[1]")
        self.assert_rejected("tasks.jsonl:2: invalid JSON", text="# first\n{oops")

    def test_step_errors(self) -> None:
        self.assert_rejected("tool must be one of overview, grep, search", self.step_task({"tool": "index", "top_k": 1}))
        self.assert_rejected("tool must be one of", self.step_task({"tool": "Grep", "query": "a", "top_k": 1}))
        for top_k in (0, 1001, -1, True, "5", 5.0, None):
            with self.subTest(top_k=top_k):
                self.assert_rejected("top_k must be an integer from 1 to 1000", self.step_task({"tool": "overview", "top_k": top_k}))
        self.assert_rejected("missing top_k", self.step_task({"tool": "overview"}))
        self.assert_rejected("missing tool", self.step_task({"top_k": 1}))
        self.assert_rejected("unknown key 'files'", self.step_task({"tool": "overview", "top_k": 1, "files": ["a"]}))
        self.assert_rejected("query is not an argument of overview", self.step_task({"tool": "overview", "top_k": 1, "query": "a"}))
        self.assert_rejected("mode is not an argument of overview", self.step_task({"tool": "overview", "top_k": 1, "mode": "dense"}))
        self.assert_rejected("grep needs a non-empty query", self.step_task({"tool": "grep", "top_k": 1}))
        self.assert_rejected("grep needs a non-empty query", self.step_task({"tool": "grep", "query": "", "top_k": 1}))
        self.assert_rejected("mode must be one of", self.step_task({"tool": "grep", "query": "a", "top_k": 1, "mode": "fuzzy"}))
        self.assert_rejected("privacy must be true or false", self.step_task({"tool": "grep", "query": "a", "top_k": 1, "privacy": "no"}))
        self.assert_rejected("search needs index", self.step_task({"tool": "search", "query": "a", "top_k": 1}))
        self.assert_rejected("index must be a relative path", self.step_task({"tool": "search", "query": "a", "index": "/etc/x", "top_k": 1}))
        self.assert_rejected("index must be a relative path", self.step_task({"tool": "search", "query": "a", "index": "a/../../x", "top_k": 1}))
        self.assert_rejected("index is an argument of search only", self.step_task({"tool": "grep", "query": "a", "index": "x", "top_k": 1}))
        self.assert_rejected("a step must be an object", good_task(steps=["overview"]))

    def test_step_errors_name_the_step(self) -> None:
        with self.assertRaises(eat.UsageError) as raised:
            parse(self.step_task({"tool": "overview", "top_k": 1}, {"tool": "overview", "top_k": 0}))
        self.assertIn("tasks.jsonl:1: step 2:", str(raised.exception))

    def test_grep_errors(self) -> None:
        self.assert_rejected("grep must be an object", good_task(grep="failed"))
        self.assert_rejected("missing pattern", good_task(grep={}))
        self.assert_rejected("unknown key 'regex'", good_task(grep={"pattern": "a", "regex": True}))
        self.assert_rejected("grep.pattern must be a string or a list of 1 to 16", good_task(grep={"pattern": []}))
        self.assert_rejected("grep.pattern must be a string or a list of 1 to 16", good_task(grep={"pattern": ["a"] * 17}))
        self.assert_rejected("non-empty single-line", good_task(grep={"pattern": ""}))
        self.assert_rejected("non-empty single-line", good_task(grep={"pattern": "a\nb"}))
        self.assert_rejected("non-empty single-line", good_task(grep={"pattern": ["a", 3]}))
        for bad in (0, 1001, -1, True, "10", 1.5, None):
            self.assert_rejected("grep.max_lines must be an integer from 1 to 1000", good_task(grep={"pattern": "a", "max_lines": bad}))
        self.assert_rejected("grep.fixed must be true or false", good_task(grep={"pattern": "a", "fixed": 1}))
        self.assert_rejected("grep.ignore_case must be true or false", good_task(grep={"pattern": "a", "ignore_case": "yes"}))


class ArithmeticTest(unittest.TestCase):
    @staticmethod
    def arm(hit: bool, size: int, status: str = "ok") -> dict:
        return {"fault_line_returned": hit, "bytes": size, "status": status}

    def test_pairing_rule(self) -> None:
        cases = [
            ((True, 500), (False, 0), "win"),  # a hit beats any saving in bytes
            ((False, 0), (True, 500), "loss"),
            ((True, 10), (True, 20), "win"),
            ((True, 20), (True, 10), "loss"),
            ((True, 10), (True, 10), "tie"),
            ((False, 10), (False, 20), "tie"),  # two misses tie whatever the bytes
        ]
        for nesso, grep, expected in cases:
            self.assertEqual(eat.compare(self.arm(*nesso), self.arm(*grep)), expected, (nesso, grep))

    def test_median_and_summary(self) -> None:
        self.assertEqual(eat.median_value([]), 0)
        self.assertEqual(eat.median_value([3]), 3)
        self.assertEqual(eat.median_value([5, 1, 3]), 3)
        self.assertEqual(eat.median_value([4, 1, 2, 9]), 3)
        self.assertIsInstance(eat.median_value([4, 1, 2, 9]), int)
        self.assertEqual(eat.median_value([1, 2]), 1.5)
        tasks = [
            {"nesso": self.arm(True, 10), "grep": self.arm(True, 30), "paired": "win"},
            {"nesso": self.arm(False, 40, "error"), "grep": self.arm(True, 20), "paired": "loss"},
            {"nesso": self.arm(True, 50), "grep": self.arm(False, 0), "paired": "win"},
            {"nesso": self.arm(False, 0), "grep": self.arm(False, 0), "paired": "tie"},
        ]
        self.assertEqual(
            eat.summarize(tasks),
            {
                "tasks": 4,
                "nesso": {"tasks_with_fault_line": 2, "errors": 1, "total_bytes": 100, "median_bytes": 25},
                "grep": {"tasks_with_fault_line": 2, "errors": 0, "total_bytes": 50, "median_bytes": 10},
                "paired_nesso_vs_grep": {"win": 2, "tie": 1, "loss": 1},
            },
        )

    def test_rows_and_scoring(self) -> None:
        texts = [row_json("match", 1, 7, "x", "/a/b/log.txt"), "no match", "[1]", '{"source":"a","line":"3"}', '{"source":"log.txt","line":true}']
        self.assertEqual(eat.rows_of(texts), [("log.txt", 7)])
        self.assertEqual(eat.text_bytes(["é", "ab"]), 2 + 1 + 2)
        self.assertEqual(eat.text_bytes([]), 0)
        rows = [("other.log", 3), ("log.txt", 2), ("log.txt", 3), ("log.txt", 3)]
        scored = eat.score_arm(rows, 9, None, "log.txt", {3})
        # The same line number in another file does not count, and a repeated row keeps its first position.
        self.assertEqual((scored["fault_line_returned"], scored["first_fault_line_position"], scored["rows_returned"]), (True, 3, 3))
        self.assertFalse(eat.score_arm(rows, 9, None, "log.txt", {4})["fault_line_returned"])
        self.assertEqual(eat.score_arm([], 0, "timeout", "log.txt", {3})["error"], "timeout")


@unittest.skipUnless(os.environ.get("NESSO_BINARY"), "set NESSO_BINARY (and optionally NESSO_MODEL_DIR) to run against a real `nesso mcp`")
class RealBinaryTest(unittest.TestCase):
    """The fixture tasks against a real server. It checks what a real server must do, not exact bytes or ranks."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.data = pathlib.Path(cls.temp.name) / "data"
        shutil.copytree(FIXTURE / "data", cls.data)
        cls.binary = str(pathlib.Path(os.environ["NESSO_BINARY"]).resolve())
        cls.model_dir = os.environ.get("NESSO_MODEL_DIR")
        model = ["--model-dir", cls.model_dir] if cls.model_dir else []
        # A `search` corpus of the containers log; a corpus of the otlp file would need `--json-field body`.
        subprocess.run(
            [cls.binary, "index", "--quiet", *model, "-o", str(cls.data / "containers.nesso"), str(cls.data / "otel_demo_containers.log")],
            check=True,
            capture_output=True,
        )

    def run_real(self, out: pathlib.Path):
        arguments = [
            "--binary", self.binary,
            "--tasks", str(FIXTURE / "tasks_real.jsonl"),
            "--manifest", str(FIXTURE / "manifest.json"),
            "--faults", str(FIXTURE / "faults.json"),
            "--data-dir", str(self.data),
            "--out", str(out),
        ]  # fmt: skip
        if self.model_dir:
            arguments += ["--model-dir", self.model_dir]
        environment = {key: value for key, value in os.environ.items() if key != "FAKE_MCP_MODE"}
        return subprocess.run([sys.executable, str(SCRIPT), *arguments], capture_output=True, text=True, check=False, env=environment)

    def test_every_task_runs_and_otlp_returns_rows(self) -> None:
        out = pathlib.Path(self.temp.name) / "report.json"
        completed = self.run_real(out)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(out.read_text(encoding="utf-8"))
        tasks = by_id(report)
        self.assertEqual(list(tasks), ["pay-containers", "gc-containers", "pay-otlp", "pay-case", "gc-otlp", "gc-search-real"])
        for task in report["tasks"]:
            self.assertEqual(task["nesso"]["status"], "ok", (task["id"], task["nesso"].get("error")))
            self.assertNotIn("server unavailable", task["nesso"].get("error", ""))
        self.assertGreaterEqual(tasks["pay-otlp"]["nesso"]["rows_returned"], 1)
        self.assertGreaterEqual(tasks["gc-search-real"]["nesso"]["rows_returned"], 1)
        # Same inputs, same server: the same bytes.
        again = pathlib.Path(self.temp.name) / "again.json"
        self.assertEqual(self.run_real(again).returncode, 0)
        self.assertEqual(out.read_bytes(), again.read_bytes())

    def test_generated_tasks_with_build_corpora(self) -> None:
        data = pathlib.Path(self.temp.name) / "gen-data"
        shutil.copytree(GEN / "data", data)
        arguments = [*gen_args(data), "--build-corpora", "--binary", self.binary]
        if self.model_dir:
            arguments += ["--model-dir", self.model_dir]
        environment = {key: value for key, value in os.environ.items() if key != "FAKE_MCP_MODE"}
        completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], capture_output=True, text=True, check=False, env=environment)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(completed.stdout)
        self.assertEqual([task["id"] for task in report["tasks"]], ["exact-01-otlp", "exact-01-containers", "para-02-otlp", "para-02-containers", "cause-01-otlp"])
        for task in report["tasks"]:
            self.assertEqual(task["nesso"]["status"], "ok", (task["id"], task["nesso"].get("error")))
            self.assertGreaterEqual(task["nesso"]["rows_returned"], 1, task["id"])


GEN = FIXTURE / "gen"
GEN_TASKS = GEN / "expected_tasks.jsonl"
QUERIES = ROOT / "test" / "eval" / "otel-demo" / "queries" / "otel_demo.jsonl"
BUILT_DATA = ROOT / "build" / "bench" / "otel-demo"
FAKE = FIXTURE / "fake_mcp_server.py"


def gen_args(data: pathlib.Path, tasks: pathlib.Path = GEN_TASKS) -> list[str]:
    return [
        "--binary", str(FAKE),
        "--tasks", str(tasks),
        "--manifest", str(FIXTURE / "manifest.json"),
        "--faults", str(FIXTURE / "faults.json"),
        "--data-dir", str(data),
    ]  # fmt: skip


def task_line(**changes: object) -> str:
    task: dict = {
        "id": "x",
        "fault": "payment-failure",
        "dataset": "otlp",
        "grep": {"pattern": "def4567", "fixed": True},
        "steps": [{"tool": "overview", "top_k": 1}],
    }
    task.update(changes)
    return json.dumps(task)


class PatternChoiceTest(unittest.TestCase):
    LINES = [b"alpha beta", b"alpha gamma", b"beta delta", b"Alpha beta GAMMA", b"alpha"]

    def lowered(self) -> list[bytes]:
        return [line.lower() for line in self.LINES]

    def choose(self, query: str, klass: str = "paraphrase", lines: list[bytes] | None = None) -> str:
        return eat.grep_pattern({"class": klass, "query": query}, self.lowered() if lines is None else lines, "q")

    def test_tokens(self) -> None:
        self.assertEqual(eat.query_tokens("Why, did the (ad) service pause?"), ["did", "pause", "service", "the", "why"])
        self.assertEqual(eat.query_tokens("a.b is order-id, ORDER-ID. xy"), ["a.b", "order-id"])
        self.assertEqual(eat.query_tokens("  \t "), [])
        self.assertEqual(eat.query_tokens("go to it"), [])
        self.assertEqual(eat.query_tokens("abc abc ABC"), ["abc"])

    def test_frequency_counts_lines_not_occurrences_and_ignores_ascii_case(self) -> None:
        self.assertEqual(eat.token_frequency(self.lowered(), "alpha"), 4)
        self.assertEqual(eat.token_frequency(self.lowered(), "gamma"), 2)
        self.assertEqual(eat.token_frequency([b"alpha alpha alpha"], "alpha"), 1)
        self.assertEqual(eat.token_frequency(self.lowered(), "epsilon"), 0)

    def test_the_lowest_non_zero_frequency_wins(self) -> None:
        self.assertEqual(self.choose("alpha beta delta"), "delta")
        self.assertEqual(self.choose("Alpha, beta."), "beta")
        # A token that is absent is not eligible while another is present.
        self.assertEqual(self.choose("epsilon alpha"), "alpha")

    def test_a_tie_goes_to_the_lexically_first_token(self) -> None:
        self.assertEqual(self.choose("gamma delta"), "delta")  # gamma 2 lines, delta 1 line
        self.assertEqual(self.choose("gamma beta", lines=[b"beta", b"gamma"]), "beta")
        self.assertEqual(self.choose("beta gamma", lines=[b"beta", b"gamma"]), "beta")
        self.assertEqual(self.choose("zulu alpha mike", lines=[b"zulu alpha mike"]), "alpha")

    def test_all_zero_falls_back_to_the_lexically_first_token(self) -> None:
        self.assertEqual(self.choose("zeta epsilon kappa"), "epsilon")
        self.assertEqual(self.choose("zeta epsilon", lines=[]), "epsilon")

    def test_short_tokens_are_dropped_before_counting(self) -> None:
        self.assertEqual(self.choose("al beta"), "beta")
        with self.assertRaises(eat.UsageError):
            self.choose("al be")

    def test_exact_id_is_the_query_itself(self) -> None:
        self.assertEqual(self.choose("Ab", klass="exact_id"), "Ab")
        self.assertEqual(self.choose("catalog.products", klass="exact_id"), "catalog.products")

    def test_the_count_is_what_grep_counts(self) -> None:
        data = b"Alpha beta\nalpha ALPHA\nbeta\n\xc3\x84lpha\nALPHA"
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "f.log"
            path.write_bytes(data)
            lowered = [line.lower() for line in eat.physical_lines(path)]
            for token in ("alpha", "beta", "pha", "lpha", "nothing"):
                completed = subprocess.run(
                    ["grep", "-c", "-F", "-i", "-a", "-e", token, "--", str(path)],
                    capture_output=True, env={"LC_ALL": "C", "PATH": os.environ.get("PATH", "/usr/bin:/bin")}, check=False,
                )  # fmt: skip
                self.assertEqual(int(completed.stdout), eat.token_frequency(lowered, token), token)


class GeneratorTest(unittest.TestCase):
    def generate(self, data: pathlib.Path = GEN / "data", queries: pathlib.Path = GEN / "queries.jsonl") -> str:
        return eat.generate_tasks(queries, data)

    def test_output_equals_the_golden_file_and_is_deterministic(self) -> None:
        golden = GEN_TASKS.read_text(encoding="utf-8")
        self.assertEqual(self.generate(), golden)
        self.assertEqual(self.generate(), golden)
        with tempfile.TemporaryDirectory() as temp:
            out = pathlib.Path(temp) / "deep" / "tasks.jsonl"
            args = ["--write-tasks", "--queries", str(GEN / "queries.jsonl"), "--data-dir", str(GEN / "data"), "--tasks-out", str(out)]
            completed = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False, cwd=temp)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("wrote 7 tasks", completed.stderr)
            self.assertEqual(out.read_text(encoding="utf-8"), golden)

    def test_the_rule(self) -> None:
        tasks = eat.parse_tasks(GEN_TASKS.read_text(encoding="utf-8"), "g.jsonl", {"payment-failure", "ad-manual-gc"}, set())
        self.assertEqual(
            [(task["id"], task["split"], task["relevant_token"]) for task in tasks],
            [
                ("exact-01-otlp", "dev", "abc123def456"),
                ("exact-01-containers", "dev", "abc123def456"),
                ("para-01-otlp", "test", None),
                ("para-01-containers", "test", None),
                ("para-02-otlp", "dev", None),
                ("para-02-containers", "dev", None),
                ("cause-01-otlp", "dev", None),
            ],
        )
        capped = {"ignore_case": True, "fixed": True, "max_lines": 10}
        # exact_id: the id. All tokens absent from the file: the lexically first one. "payment" and "request" tie at two
        # lines: the lexically first. "is" and "ok" are under three characters. "service" is the only token in the file.
        self.assertEqual(tasks[0]["grep"], {"patterns": ["abc123def456"], **capped})
        self.assertEqual(tasks[2]["grep"], {"patterns": ["card"], **capped})
        self.assertEqual(tasks[4]["grep"], {"patterns": ["payment"], **capped})
        self.assertEqual(tasks[5]["grep"], {"patterns": ["payment"], **capped})
        self.assertEqual(tasks[6]["grep"], {"patterns": ["service"], **capped})
        self.assertEqual(eat.GREP_MAX_LINES, eat.SEARCH_TOP_K)
        step = tasks[1]["steps"][0]
        self.assertEqual((step["tool"], step["top_k"], step["index"], "privacy" in step), ("search", 10, "otel_demo_containers.nesso", False))
        text = GEN_TASKS.read_text(encoding="utf-8")
        # An exact_id query with no labelled line holding it, and a fault with no container lines, are skipped and named.
        for task_id in ("exact-02-otlp", "exact-02-containers", "cause-01-containers"):
            self.assertIn(eat.SKIPPED_PREFIX + task_id + "\n", text)

    def test_check_tasks_reports_the_first_differing_line(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            copy = pathlib.Path(temp) / "tasks.jsonl"
            base = ["--check-tasks", "--queries", str(GEN / "queries.jsonl"), "--data-dir", str(GEN / "data"), "--tasks-out", str(copy)]
            copy.write_text(GEN_TASKS.read_text(encoding="utf-8"), encoding="utf-8")
            self.assertEqual(subprocess.run([sys.executable, str(SCRIPT), *base], capture_output=True, text=True, check=False).returncode, 0)
            copy.write_text(GEN_TASKS.read_text(encoding="utf-8").replace('"top_k":10', '"top_k":9', 1), encoding="utf-8")
            completed = subprocess.run([sys.executable, str(SCRIPT), *base], capture_output=True, text=True, check=False)
            self.assertEqual(completed.returncode, 1)
            self.assertIn("tasks.jsonl is not what --write-tasks writes: line 9", completed.stderr)
            both = subprocess.run([sys.executable, str(SCRIPT), "--write-tasks", *base], capture_output=True, text=True, check=False)
            self.assertEqual(both.returncode, 2)

    def test_the_pattern_follows_the_data(self) -> None:
        # Lines that hold "charge" once and "rejected" twice make "charge" the rarest present token of "card charge rejected".
        with tempfile.TemporaryDirectory() as temp:
            data = pathlib.Path(temp) / "data"
            shutil.copytree(GEN / "data", data)
            log = data / "otel_demo_containers.log"
            log.write_text(log.read_text(encoding="utf-8") + "payment\tts\tCharge REJECTED\npayment\tts\trejected again\n", encoding="utf-8")
            patterns = {
                json.loads(line)["id"]: json.loads(line)["grep"]["pattern"]
                for line in self.generate(data).split("\n")
                if line and not line.startswith("#")
            }
        self.assertEqual(patterns["para-01-containers"], "charge")
        self.assertEqual(patterns["para-01-otlp"], "card")  # the OTLP file is unchanged: every token is absent

    def test_a_query_without_a_long_enough_token_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            queries = pathlib.Path(temp) / "q.jsonl"
            query = {"id": "para_01", "class": "paraphrase", "query": "is it ok", "fault": "payment-failure", "split": "dev"}
            queries.write_text(json.dumps(query) + "\n", encoding="utf-8")
            with self.assertRaises(eat.UsageError) as raised:
                self.generate(queries=queries)
        self.assertIn("no token of at least 3 characters", str(raised.exception))

    def test_query_file_errors(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "q.jsonl"
            good = {"id": "exact_01", "class": "exact_id", "query": "a", "fault": "payment-failure", "split": "dev"}
            cases = [
                ({**good, "class": "other"}, "class must be one of"),
                ({**good, "split": "heldout"}, "split must be one of"),
                ({**good, "id": "Exact 1"}, "id must be unique"),
                ({**good, "query": " ".join(["w"] * 17)}, "more than 16 tokens"),
                ({**good, "extra": 1}, "unknown key"),
            ]
            for query, message in cases:
                path.write_text(json.dumps(query) + "\n", encoding="utf-8")
                with self.assertRaises(eat.UsageError, msg=message) as raised:
                    eat.read_queries(path)
                self.assertIn(message, str(raised.exception))
            path.write_text(json.dumps(good) + "\n" + json.dumps(good) + "\n", encoding="utf-8")
            with self.assertRaises(eat.UsageError):
                eat.read_queries(path)


class CommittedTasksTest(unittest.TestCase):
    """The committed task file is what the generator writes: nobody picks tasks by hand."""

    def test_structure_matches_the_queries(self) -> None:
        text = SHIPPED_TASKS.read_text(encoding="utf-8")
        self.assertTrue(text.endswith("\n"))
        lines = text.split("\n")[:-1]
        skipped = [line[len(eat.SKIPPED_PREFIX) :] for line in lines if line.startswith(eat.SKIPPED_PREFIX)]
        body = [line for line in lines if line and not line.startswith("#")]
        expected: dict[str, str] = {}
        candidates: dict[str, list[str]] = {}
        for query in eat.read_queries(QUERIES):
            for dataset in query.get("datasets", eat.DEFAULT_QUERY_DATASETS):
                # The pattern depends on the data: the rest of the task does not, and the pattern is one of the candidates.
                task = eat.task_for(query, dataset, "PATTERN")
                expected[task["id"]] = json.dumps(task, ensure_ascii=False, separators=(",", ":"))
                candidates[task["id"]] = [query["query"]] if query["class"] == "exact_id" else eat.query_tokens(query["query"])
        self.assertEqual([json.loads(line)["id"] for line in body], [task_id for task_id in expected if task_id not in skipped])
        self.assertEqual(sorted(set(skipped) | {json.loads(line)["id"] for line in body}), sorted(expected))
        self.assertEqual(len(skipped), len(set(skipped)))
        for line in body:
            task = json.loads(line)
            self.assertIsInstance(task["grep"]["pattern"], str)
            self.assertIn(task["grep"]["pattern"], candidates[task["id"]])
            self.assertEqual(task["grep"]["max_lines"], 10)
            template = json.loads(expected[task["id"]])
            template["grep"]["pattern"] = task["grep"]["pattern"]
            self.assertEqual(line, json.dumps(template, ensure_ascii=False, separators=(",", ":")))
        faults = {fault["id"] for fault in json.loads((ROOT / "test" / "eval" / "otel-demo" / "faults.json").read_text(encoding="utf-8"))["faults"]}
        tasks = eat.parse_tasks(text, SHIPPED_TASKS.name, faults, set())
        queries = {query["id"].replace("_", "-"): query["split"] for query in eat.read_queries(QUERIES)}
        for task in tasks:
            self.assertEqual(task["split"], queries[task["id"].rsplit("-", 1)[0]])

    @unittest.skipUnless((BUILT_DATA / "labels.json").is_file(), "needs build/bench/otel-demo (scripts/fetch-otel-demo, scripts/derive-otel-demo-labels)")
    def test_equals_the_generator_output_on_the_derived_data(self) -> None:
        self.assertIsNone(eat.check_text(eat.generate_tasks(QUERIES, BUILT_DATA), SHIPPED_TASKS.read_text(encoding="utf-8"), SHIPPED_TASKS.name))


class RelevanceTest(unittest.TestCase):
    def test_whole_token_cases(self) -> None:
        cases = [
            (b"trace abc here", b"abc", True),
            (b"abc", b"abc", True),
            (b'"trace_id":"abc"', b"abc", True),
            (b"abcd", b"abc", False),
            (b"xabc", b"abc", False),
            (b"abc_def", b"abc", False),
            (b"abcd abc", b"abc", True),  # the second occurrence counts
            (b"catalog.products x", b"catalog.products", True),
            (b"mycatalog.products", b"catalog.products", False),
            (b"abc", b"", False),
        ]
        for line, token, expected in cases:
            self.assertEqual(eat.contains_whole_token(line, token), expected, (line, token))

    def test_agrees_with_eval_retrieval(self) -> None:
        loader = importlib.machinery.SourceFileLoader("eval_retrieval_for_relevance", str(ROOT / "scripts" / "eval-retrieval"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        sys.modules[loader.name] = module
        try:
            loader.exec_module(module)
        except Exception as exc:  # the other script is not ours to fix here
            self.skipTest(f"cannot load scripts/eval-retrieval: {exc}")
        lines = ["a abc b", "abcd", "x_abc", "(abc)", "ABC", "abc", "ab abcd abc", "é abc é", "abc-def", "catalog.products"]
        for token in ("abc", "catalog.products", "ab"):
            for line in lines:
                self.assertEqual(eat.contains_whole_token(line.encode(), token.encode()), module.contains_whole_token(line, token), (line, token))

    def test_physical_lines_split_on_newline_only(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "f"
            path.write_bytes(b"a\x0bb\nc\xe2\x80\xa8d\n\nlast")
            self.assertEqual(eat.physical_lines(path), [b"a\x0bb", b"c\xe2\x80\xa8d", b"", b"last"])
            path.write_bytes(b"one\ntwo\n")
            self.assertEqual(eat.physical_lines(path), [b"one", b"two"])

    def test_relevant_token_narrows_the_labelled_lines(self) -> None:
        # Labelled otlp lines of payment-failure are 2 and 3; line 3 holds only "abc123def4567" and line 4 is unlabelled.
        with tempfile.TemporaryDirectory() as temp:
            tasks = pathlib.Path(temp) / "t.jsonl"
            tasks.write_text(
                "\n".join(
                    [
                        task_line(id="plain"),
                        task_line(id="token", relevant_token="abc123def456", grep={"pattern": "def4567", "fixed": True}),
                        task_line(id="both", relevant_token="abc123def456", grep={"pattern": "abc123def456", "fixed": True}),
                        task_line(id="unlabelled", fault="ad-manual-gc", grep={"pattern": "order placed", "fixed": True}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            report = report_of(run_script(base=gen_args(GEN / "data", tasks)))
        found = by_id(report)
        # Line 3 is labelled, so "plain" counts it; with the token it does not.
        self.assertEqual((found["plain"]["grep"]["fault_line_returned"], found["plain"]["relevant_lines"]), (True, 2))
        self.assertEqual((found["token"]["grep"]["fault_line_returned"], found["token"]["relevant_lines"]), (False, 1))
        self.assertEqual((found["token"]["grep"]["rows_returned"], found["token"]["grep"]["first_fault_line_position"]), (1, None))
        # The grep of "both" returns lines 2, 3 and 4; line 2 is the only relevant one and comes first.
        self.assertEqual((found["both"]["grep"]["rows_returned"], found["both"]["grep"]["first_fault_line_position"]), (3, 1))
        # Line 4 holds the trace id too but is not labelled, so it is not relevant.
        self.assertFalse(found["unlabelled"]["grep"]["fault_line_returned"])
        self.assertEqual(found["unlabelled"]["relevant_lines"], 1)

    def test_a_token_no_labelled_line_holds_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            tasks = pathlib.Path(temp) / "t.jsonl"
            tasks.write_text(task_line(id="nothing", relevant_token="nope") + "\n", encoding="utf-8")
            refused = run_script(base=gen_args(GEN / "data", tasks))
        self.assertEqual(refused.returncode, 2)
        self.assertIn("no labelled line holds 'nope'", refused.stderr)
        self.assertEqual(refused.stdout, "")

    def test_the_token_is_tested_on_the_raw_line(self) -> None:
        # The trace id is in the trace_id field, not in the body, and still counts.
        with tempfile.TemporaryDirectory() as temp:
            data = pathlib.Path(temp) / "data"
            shutil.copytree(GEN / "data", data)
            lines = (data / "otel_demo_otlp.jsonl").read_text(encoding="utf-8").split("\n")
            self.assertNotIn("abc123def456", json.loads(lines[1])["body"])
            self.assertIn("abc123def456", lines[1])
            tasks = pathlib.Path(temp) / "t.jsonl"
            tasks.write_text(task_line(id="raw", relevant_token="abc123def456") + "\n", encoding="utf-8")
            report = report_of(run_script(base=gen_args(data, tasks)))
        self.assertEqual(by_id(report)["raw"]["relevant_lines"], 1)


class SplitTest(unittest.TestCase):
    def run_split(self, *extra: str):
        with tempfile.TemporaryDirectory() as temp:
            data = pathlib.Path(temp) / "data"
            shutil.copytree(GEN / "data", data)
            return run_script("--build-corpora", *extra, base=gen_args(data))

    def test_dev_is_the_default_and_test_needs_the_flag(self) -> None:
        default = self.run_split()
        self.assertEqual(default.returncode, 0, default.stderr)
        report = report_of(default)
        self.assertEqual([task["id"] for task in report["tasks"]], ["exact-01-otlp", "exact-01-containers", "para-02-otlp", "para-02-containers", "cause-01-otlp"])
        self.assertEqual((report["split"], report["development_only"]), ("dev", True))
        self.assertEqual({task["split"] for task in report["tasks"]}, {"dev"})
        explicit = report_of(self.run_split("--split", "dev"))
        self.assertEqual(explicit, report)
        test = report_of(self.run_split("--split", "test"))
        self.assertEqual([task["id"] for task in test["tasks"]], ["para-01-otlp", "para-01-containers"])
        self.assertEqual((test["split"], test["summary"]["tasks"]), ("test", 2))
        self.assertEqual([entry["name"] for entry in test["inputs"]["tasks"]], ["expected_tasks.jsonl"])  # the file is hashed whole

    def test_bad_or_empty_splits_are_refused(self) -> None:
        self.assertEqual(self.run_split("--split", "all").returncode, 2)
        self.assertEqual(self.run_split("--split", "heldout").returncode, 2)
        # Every task of the shipped fixtures is dev, so the test split is empty there.
        refused = run_script("--split", "test")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("no tasks in the test split", refused.stderr)

    def test_a_task_of_the_other_split_is_still_validated(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            tasks = pathlib.Path(temp) / "t.jsonl"
            tasks.write_text(task_line(id="a") + "\n" + task_line(id="b", split="test", fault="nope") + "\n", encoding="utf-8")
            refused = run_script(base=gen_args(GEN / "data", tasks))
        self.assertEqual(refused.returncode, 2)
        self.assertIn("t.jsonl:2", refused.stderr)

    def test_markdown_says_development_only(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            data = pathlib.Path(temp) / "data"
            shutil.copytree(GEN / "data", data)
            md = pathlib.Path(temp) / "r.md"
            self.assertEqual(run_script("--build-corpora", "--markdown", str(md), base=gen_args(data)).returncode, 0)
            self.assertIn("Development-only report of the dev split; not a published result.", md.read_text(encoding="utf-8"))


class BuildCorporaTest(unittest.TestCase):
    def test_index_commands_and_names(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            data = pathlib.Path(temp) / "data"
            shutil.copytree(GEN / "data", data)
            log = pathlib.Path(temp) / "index.log"
            completed = run_script("--build-corpora", "--model-dir", "/models", base=gen_args(data), env={"FAKE_INDEX_LOG": str(log)})
            self.assertEqual(completed.returncode, 0, completed.stderr)
            calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(
                calls,
                [
                    ["--quiet", "--model-dir", "/models", "-o", str((data / "otel_demo_containers.nesso").resolve()), str((data / "otel_demo_containers.log").resolve())],
                    ["--quiet", "--model-dir", "/models", "--json-field", "body", "-o", str((data / "otel_demo_otlp.nesso").resolve()), str((data / "otel_demo_otlp.jsonl").resolve())],
                ],
            )
            self.assertEqual(sorted(path.name for path in data.glob("*.nesso")), ["otel_demo_containers.nesso", "otel_demo_otlp.nesso"])
            # Rebuilt, not reused: a second run indexes again, and the report bytes do not change.
            first = completed.stdout
            again = run_script("--build-corpora", "--model-dir", "/models", base=gen_args(data), env={"FAKE_INDEX_LOG": str(log)})
            self.assertEqual(again.stdout, first)
            self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 4)

    def test_without_the_flag_a_missing_corpus_is_refused_and_nothing_is_built(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            data = pathlib.Path(temp) / "data"
            shutil.copytree(GEN / "data", data)
            refused = run_script(base=gen_args(data))
            self.assertEqual(refused.returncode, 2)
            self.assertIn("missing index", refused.stderr)
            self.assertIn("--build-corpora", refused.stderr)
            self.assertEqual(list(data.glob("*.nesso")), [])

    def test_a_failing_index_is_a_usage_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            data = pathlib.Path(temp) / "data"
            shutil.copytree(GEN / "data", data)
            refused = run_script("--build-corpora", base=gen_args(data), env={"FAKE_INDEX_STATUS": "3"})
        self.assertEqual(refused.returncode, 2)
        self.assertIn("exited with status 3", refused.stderr)
        self.assertIn("fake index: failing on request", refused.stderr)
        self.assertEqual(refused.stdout, "")

    def test_one_corpus_cannot_serve_two_datasets(self) -> None:
        step = {"tool": "search", "query": "q", "top_k": 1, "index": "shared.nesso"}
        with tempfile.TemporaryDirectory() as temp:
            data = pathlib.Path(temp) / "data"
            shutil.copytree(GEN / "data", data)
            tasks = pathlib.Path(temp) / "t.jsonl"
            tasks.write_text(task_line(id="a", steps=[step]) + "\n" + task_line(id="b", dataset="containers", steps=[step]) + "\n", encoding="utf-8")
            refused = run_script("--build-corpora", base=gen_args(data, tasks))
        self.assertEqual(refused.returncode, 2)
        self.assertIn("used for two datasets", refused.stderr)


class DocsAndModeTest(unittest.TestCase):
    def test_scripts_are_executable(self) -> None:
        self.assertTrue(os.access(SCRIPT, os.X_OK))
        self.assertTrue(os.access(FIXTURE / "fake_mcp_server.py", os.X_OK))

    def test_the_task_schema_is_documented(self) -> None:
        text = EVAL_DOC.read_text(encoding="utf-8")
        start = text.index("### Agent tasks")
        section = text[start : text.index("<!-- otel-demo-faults:end -->", start)]
        self.assertIn("scripts/eval-agent-tasks", section)
        for key in sorted(eat.TASK_KEYS | eat.GREP_KEYS | eat.STEP_KEYS):
            self.assertIn(f"`{key}`", section, key)
        for name in (*eat.TOOLS, *eat.MODES, "otlp", "containers", "NESSO_BINARY", "placeholder", "win", "tie", "loss", "language model"):
            self.assertIn(name, section, name)
        self.assertIn("**No language model is involved**", section)
        self.assertIn("1 to 1000", section)
        for name in ("--split", "--build-corpora", "--write-tasks", "--check-tasks", "development-only", "whole token", "raw physical line", "`dev`", "`test`"):
            self.assertIn(name, section, name)
        self.assertIn("a language model takes no part", METHOD_DOC.read_text(encoding="utf-8"))


class JsonFormatTest(unittest.TestCase):
    """grep and search ask for "format": "json" only when the server's tools/list declares that argument."""

    def formats_sent(self, list_mode: str) -> list:
        with tempfile.TemporaryDirectory() as temp:
            log = pathlib.Path(temp) / "messages.log"
            completed = run_script(env={"FAKE_MCP_LOG": str(log), "FAKE_MCP_LIST": list_mode})
            self.assertEqual(completed.returncode, 0, completed.stderr)
            messages = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        return [
            (m["params"]["name"], m["params"]["arguments"].get("format"))
            for m in messages
            if m.get("method") == "tools/call"
        ]

    def test_a_server_that_declares_format_is_asked_for_json(self) -> None:
        sent = self.formats_sent("format")
        self.assertTrue(sent)
        for name, fmt in sent:
            self.assertEqual(fmt, "json" if name in ("grep", "search") else None, name)
        self.assertIn("search", [name for name, _ in sent])

    def test_a_server_without_tools_list_is_not_sent_format(self) -> None:
        for _, fmt in self.formats_sent("none"):
            self.assertIsNone(fmt)

    def test_a_server_whose_tools_do_not_declare_format_is_not_sent_format(self) -> None:
        for _, fmt in self.formats_sent("plain"):
            self.assertIsNone(fmt)

if __name__ == "__main__":
    unittest.main()
