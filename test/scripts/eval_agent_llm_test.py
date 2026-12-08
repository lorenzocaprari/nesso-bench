import importlib.machinery
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "test" / "scripts" / "fixtures" / "agent-llm"))
from fake_es import FakeES  # noqa: E402

SCRIPT = ROOT / "scripts" / "eval-agent-llm"
FIXTURES = ROOT / "test" / "scripts" / "fixtures"
LLM = FIXTURES / "agent-llm"
TASKS_FIXTURE = FIXTURES / "agent-tasks"
FAKE_CLAUDE = LLM / "fake_claude.py"
FAKE_XERJ = LLM / "fake_xerj.py"
FAKE_NESSO = TASKS_FIXTURE / "fake_mcp_server.py"
EVAL_DOC = ROOT / "docs" / "eval.md"
METHOD_DOC = ROOT / "docs" / "method.md"
GATE = "--i-know-this-calls-a-model"
PRIVATE_NAMES = ("payment-failure", "ad-manual-gc")


def load_script():
    loader = importlib.machinery.SourceFileLoader("eval_agent_llm", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None:
        raise AssertionError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


eal = load_script()


class Workspace(unittest.TestCase):
    """A copy of the fixture data in a temporary directory, so corpora and edits stay out of the tree."""

    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="eval-agent-llm-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.data = self.tmp / "data"
        shutil.copytree(TASKS_FIXTURE / "data", self.data)
        self.log = self.tmp / "claude.log"
        self.tasks = LLM / "tasks.jsonl"

    def base(self, arms: tuple[str, ...] = ()) -> list[str]:
        arguments = [
            GATE,
            "--claude", str(FAKE_CLAUDE),
            "--binary", str(FAKE_NESSO),
            "--tasks", str(self.tasks),
            "--queries", str(LLM / "queries.jsonl"),
            "--manifest", str(TASKS_FIXTURE / "manifest.json"),
            "--faults", str(TASKS_FIXTURE / "faults.json"),
            "--data-dir", str(self.data),
            "--build-corpora",
        ]
        for arm in arms:
            arguments += ["--arm", arm]
        return arguments

    def run_cli(self, *extra: str, mode: str = "ok", env: dict | None = None, arms: tuple[str, ...] = (), gate: bool = True):
        environment = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_BINARY", "NESSO_BINARY")}
        environment.update({"FAKE_CLAUDE_MODE": mode, "FAKE_CLAUDE_LOG": str(self.log)})
        environment.update(env or {})
        arguments = self.base(arms)
        if not gate:
            arguments.remove(GATE)
        return subprocess.run(
            [sys.executable, str(SCRIPT), *arguments, *extra],
            capture_output=True, text=True, check=False, env=environment, cwd=self.tmp,
        )

    def report_of(self, completed) -> dict:
        self.assertIn(completed.returncode, (0, 1), completed.stderr)
        return json.loads(completed.stdout)

    @staticmethod
    def untimed(repeats: list[dict]) -> list[dict]:
        """The per-repeat rows without the measured first-hit median (its count stays)."""
        return [{key: value for key, value in row.items() if key != "median_first_hit_seconds"} for row in repeats]

    def log_entries(self) -> list[dict]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]


class GateAndRestrictions(Workspace):
    def test_gate_refuses_before_anything_runs(self) -> None:
        completed = self.run_cli(gate=False)
        self.assertEqual(completed.returncode, 2)
        self.assertIn(GATE, completed.stderr)
        self.assertEqual(completed.stdout, "")
        self.assertFalse(self.log.exists())
        self.assertFalse(any(self.data.glob("*.nesso")))

    def test_every_session_keeps_the_restrictions(self) -> None:
        report = self.report_of(self.run_cli())
        entries = [entry for entry in self.log_entries() if "violations" in entry]
        self.assertEqual(len(entries), 6)  # three dev tasks, two arms
        for entry in entries:
            self.assertEqual(entry["violations"], [])
            self.assertEqual(entry["entries"], [])
            argv = entry["argv"]
            self.assertEqual(argv[argv.index("--tools") + 1], "")
            self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")
            self.assertIn("--verbose", argv)
            self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
            self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
        servers = {entry["argv"][entry["argv"].index("--allowedTools") + 1].split("__")[1] for entry in entries}
        self.assertEqual(servers, {"nesso", "grep"})
        self.assertEqual(report["agent"], {"client": "Claude Code", "model_requested": "sonnet", "version": "9.9.9 (Claude Code)"})

    def test_prompts_do_not_leak_and_differ_only_in_the_tool_line(self) -> None:
        self.run_cli("--task", "pay-01-otlp", "--task", "gc-01-containers")
        prompts: dict[str, list[str]] = {}
        for entry in self.log_entries():
            if "violations" not in entry:
                continue
            argv = entry["argv"]
            arm = argv[argv.index("--allowedTools") + 1].split("__")[1]
            prompt = argv[argv.index("-p") + 1]
            for name in PRIVATE_NAMES + ("pay-01", "gc-01", "labels", "relevant", "split"):
                self.assertNotIn(name, prompt)
            prompts.setdefault(arm, []).append(prompt)
        self.assertEqual(len(prompts["nesso"]), 2)
        for nesso, grep in zip(prompts["nesso"], prompts["grep"]):
            differing = [(a, b) for a, b in zip(nesso.split("\n"), grep.split("\n")) if a != b]
            self.assertEqual(len(differing), 1)
            self.assertTrue(differing[0][0].startswith("Tools: the overview, grep, and search tools of the nesso server."))
            self.assertIn("otel_demo_otlp.jsonl", prompts["grep"][0])
            self.assertIn('JSON field "body"', prompts["grep"][0])
            self.assertIn("at most 10", nesso)
        self.assertIn("otel_demo_otlp.nesso", prompts["nesso"][0])  # the corpus is named in the nesso arm only
        self.assertNotIn(".nesso", prompts["grep"][0])
        self.assertIn('Pass json_field "body"', prompts["nesso"][0])
        self.assertNotIn("json_field", prompts["nesso"][1])  # the container log is plain text

    def test_the_grep_arm_needs_no_nesso_binary(self) -> None:
        arguments = [a for a in self.base(("grep",)) if a not in ("--build-corpora",)]
        index = arguments.index("--binary")
        del arguments[index : index + 2]
        environment = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_BINARY", "NESSO_BINARY")}
        completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], capture_output=True, text=True, check=False, env=environment, cwd=self.tmp)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["arms"], ["grep"])


class Scoring(Workspace):
    def test_hits_positions_and_measures(self) -> None:
        report = self.report_of(self.run_cli())
        self.assertEqual([task["id"] for task in report["tasks"]], ["pay-01-containers", "pay-01-otlp", "gc-01-containers"])
        for task in report["tasks"]:
            for arm in ("nesso", "grep"):
                (run,) = task["arms"][arm]["runs"]
                self.assertTrue(run["cited_hit"], (task["id"], arm))
                self.assertEqual(run["cited_first_hit_position"], 1)
                self.assertTrue(run["returned_hit"], (task["id"], arm))
                self.assertEqual(run["stop"], "end_turn")
                self.assertEqual(run["tool_calls"], 1)
                self.assertEqual(run["num_turns"], 2)
                self.assertEqual(run["models"], ["fake-model-1"])
                self.assertEqual(run["tokens"], {"input": 120, "output": 45, "cache_creation": 1000, "cache_read": 2000, "input_total": 3120})
                self.assertGreater(run["tool_result_bytes"], 0)
                self.assertEqual(run["unexpected_tools"], [])
                self.assertEqual(run["repeat"], 1)
        containers = report["tasks"][0]["arms"]
        self.assertEqual(containers["grep"]["runs"][0]["cited_lines"], [2, 5, 7])
        self.assertEqual(containers["grep"]["runs"][0]["tool_result_bytes"], len("2:payment\t2026-12-03T10:00:01.000000000Z\tPayment request failed. Invalid token.\n5:payment\t2026-12-03T10:00:04.000000000Z\tPayment request failed. Invalid token.\n7:checkout\t2026-12-03T10:00:06.000000000Z\tpayment REQUEST failed upstream (timeout)".encode()))
        self.assertEqual(report["summary"]["nesso"]["runs"], 3)
        self.assertEqual(report["summary"]["nesso"]["cited_hit_runs"], 3)
        self.assertEqual(report["summary"]["grep"]["median_input_tokens"], 120)
        self.assertEqual(report["summary"]["grep"]["median_input_total_tokens"], 3120)
        self.assertEqual(report["tasks"][0]["arms"]["grep"]["summary"]["median_input_total_tokens"], 3120)
        for arm in ("nesso", "grep"):
            walls = [run["wall_seconds"] for task in report["tasks"] for run in task["arms"][arm]["runs"]]
            self.assertEqual(report["summary"][arm]["median_wall_seconds"], round(sorted(walls)[1], 1))

    def test_wrong_citation_with_a_returned_hit(self) -> None:
        run = self.report_of(self.run_cli("--task", "pay-01-containers", mode="wrong"))["tasks"][0]["arms"]["nesso"]["runs"][0]
        self.assertFalse(run["cited_hit"])
        self.assertIsNone(run["cited_first_hit_position"])
        self.assertTrue(run["returned_hit"])

    def test_missing_final_object(self) -> None:
        run = self.report_of(self.run_cli("--task", "pay-01-containers", mode="nojson"))["tasks"][0]["arms"]["grep"]["runs"][0]
        self.assertFalse(run["cited_parsed"])
        self.assertEqual(run["cited_lines"], [])
        self.assertFalse(run["cited_hit"])

    def test_more_than_ten_lines_cited(self) -> None:
        run = self.report_of(self.run_cli("--task", "pay-01-containers", mode="long"))["tasks"][0]["arms"]["grep"]["runs"][0]
        self.assertEqual(run["cited_lines"], list(range(100, 110)))
        self.assertTrue(run["cited_over_limit"])

    def test_relevance_is_the_shared_rule_with_a_token(self) -> None:
        # Line 5 differs from line 2 in the data, so the token "token" keeps only line 2 of the labelled 2 and 5.
        log = self.data / "otel_demo_containers.log"
        log.write_text(log.read_text(encoding="utf-8").replace("Invalid token.", "Invalid card.", 2).replace("Invalid card.", "Invalid token.", 1), encoding="utf-8")
        self.tasks = self.tmp / "tasks.jsonl"
        text = (LLM / "tasks.jsonl").read_text(encoding="utf-8").replace(
            '"split":"dev","grep":{"pattern":"Payment request failed"', '"split":"dev","relevant_token":"token","grep":{"pattern":"Payment request failed"', 1
        )
        self.tasks.write_text(text, encoding="utf-8")
        hit = self.report_of(self.run_cli("--task", "pay-01-containers", env={"FAKE_CLAUDE_CITE": "[2]"}))["tasks"][0]
        miss = self.report_of(self.run_cli("--task", "pay-01-containers", env={"FAKE_CLAUDE_CITE": "[5]"}))["tasks"][0]
        self.assertEqual(hit["relevant_lines"], 1)
        self.assertTrue(hit["arms"]["grep"]["runs"][0]["cited_hit"])
        self.assertFalse(miss["arms"]["grep"]["runs"][0]["cited_hit"])
        self.assertTrue(miss["arms"]["grep"]["runs"][0]["returned_hit"])  # line 2 was returned too

    def test_unexpected_tool_is_recorded(self) -> None:
        run = self.report_of(self.run_cli("--task", "pay-01-containers", mode="extra_tool"))["tasks"][0]["arms"]["grep"]["runs"][0]
        self.assertEqual(run["unexpected_tools"], ["Bash"])

    def test_repeat(self) -> None:
        report = self.report_of(self.run_cli("--task", "pay-01-containers", "--repeat", "2"))
        runs = report["tasks"][0]["arms"]["nesso"]["runs"]
        self.assertEqual([run["repeat"] for run in runs], [1, 2])
        self.assertEqual(report["settings"]["repeat"], 2)
        self.assertEqual(report["tasks"][0]["arms"]["nesso"]["summary"]["runs"], 2)
        # The per-task summary stays the existing shape; repeat totals live on the top-level summary.
        self.assertNotIn("repeats", report["tasks"][0]["arms"]["nesso"]["summary"])
        summary = report["summary"]["nesso"]
        self.assertEqual(self.untimed(summary["repeats"]), [
            {"repeat": 1, "found": 1, "calls": 1, "input_total_tokens": 3120, "output_tokens": 45, "first_hit_runs": 1},
            {"repeat": 2, "found": 1, "calls": 1, "input_total_tokens": 3120, "output_tokens": 45, "first_hit_runs": 1},
        ])
        self.assertEqual((summary["mean_found"], summary["min_found"], summary["max_found"]), (1, 1, 1))
        self.assertEqual((summary["mean_calls"], summary["min_calls"], summary["max_calls"]), (1, 1, 1))
        self.assertEqual((summary["mean_input_total_tokens"], summary["min_input_total_tokens"], summary["max_input_total_tokens"]), (3120, 3120, 3120))
        self.assertEqual((summary["mean_output_tokens"], summary["min_output_tokens"], summary["max_output_tokens"]), (45, 45, 45))

    def test_repeats_is_a_synonym_and_summarises_across_tasks(self) -> None:
        via_repeat = self.report_of(self.run_cli("--repeats", "2"))
        self.assertEqual(via_repeat["settings"]["repeat"], 2)
        # Three dev tasks, two arms, two independent sessions each.
        self.assertEqual(len(self.log_entries()), 12)
        via_alias_flag = self.report_of(self.run_cli("--repeat", "2"))
        self.assertEqual(via_alias_flag["settings"]["repeat"], 2)
        for report in (via_repeat, via_alias_flag):
            for arm in ("nesso", "grep"):
                summary = report["summary"][arm]
                self.assertEqual([run["repeat"] for task in report["tasks"] for run in task["arms"][arm]["runs"]], [1, 2] * 3)
                self.assertEqual(summary["runs"], 6)
                self.assertEqual(summary["cited_hit_runs"], 6)
                self.assertEqual(self.untimed(summary["repeats"]), [
                    {"repeat": 1, "found": 3, "calls": 3, "input_total_tokens": 9360, "output_tokens": 135, "first_hit_runs": 3},
                    {"repeat": 2, "found": 3, "calls": 3, "input_total_tokens": 9360, "output_tokens": 135, "first_hit_runs": 3},
                ])
                self.assertEqual((summary["mean_found"], summary["min_found"], summary["max_found"]), (3, 3, 3))
                self.assertEqual((summary["mean_calls"], summary["min_calls"], summary["max_calls"]), (3, 3, 3))
                self.assertEqual(summary["mean_input_total_tokens"], 9360)
                self.assertEqual(summary["mean_output_tokens"], 135)
        # Default remains one session per task and arm, with the same additive summary fields.
        default = self.report_of(self.run_cli())
        self.assertEqual(default["settings"]["repeat"], 1)
        self.assertEqual(self.untimed(default["summary"]["nesso"]["repeats"]), [
            {"repeat": 1, "found": 3, "calls": 3, "input_total_tokens": 9360, "output_tokens": 135, "first_hit_runs": 3},
        ])


class Failures(Workspace):
    def test_error_result_is_recorded_and_the_report_written(self) -> None:
        completed = self.run_cli("--task", "pay-01-containers", mode="error")
        self.assertEqual(completed.returncode, 1)
        run = json.loads(completed.stdout)["tasks"][0]["arms"]["nesso"]["runs"][0]
        self.assertEqual(run["stop"], "error")
        self.assertTrue(run["is_error"])

    def test_crash(self) -> None:
        completed = self.run_cli("--task", "pay-01-containers", mode="crash")
        self.assertEqual(completed.returncode, 1)
        run = json.loads(completed.stdout)["tasks"][0]["arms"]["grep"]["runs"][0]
        self.assertEqual((run["stop"], run["exit_code"], run["tokens"]), ("crash", 3, None))

    def test_timeout(self) -> None:
        completed = self.run_cli("--task", "pay-01-containers", "--session-timeout", "1", mode="hang", arms=("grep",))
        self.assertEqual(completed.returncode, 1)
        run = json.loads(completed.stdout)["tasks"][0]["arms"]["grep"]["runs"][0]
        self.assertEqual(run["stop"], "timeout")
        self.assertFalse(run["cited_hit"])

    def test_turn_budget(self) -> None:
        completed = self.run_cli("--task", "pay-01-containers", "--max-turns", "3", mode="flood", arms=("grep",))
        self.assertEqual(completed.returncode, 0, completed.stderr)
        run = json.loads(completed.stdout)["tasks"][0]["arms"]["grep"]["runs"][0]
        self.assertEqual(run["stop"], "turn_budget")

    def test_placeholder_manifest_is_refused(self) -> None:
        manifest = self.tmp / "manifest.json"
        manifest.write_text(json.dumps({"schema": 1, "status": "placeholder"}), encoding="utf-8")
        completed = self.run_cli("--manifest", str(manifest))
        self.assertEqual(completed.returncode, 2)
        self.assertIn("placeholder", completed.stderr)
        self.assertFalse(self.log.exists())

    def test_task_without_a_query(self) -> None:
        self.tasks = self.tmp / "tasks.jsonl"
        text = (LLM / "tasks.jsonl").read_text(encoding="utf-8").replace("pay-01-containers", "nope-01-containers")
        self.tasks.write_text(text, encoding="utf-8")
        completed = self.run_cli()
        self.assertEqual(completed.returncode, 2)
        self.assertIn("no query nope_01", completed.stderr)

    def test_unknown_task_and_bad_numbers(self) -> None:
        self.assertEqual(self.run_cli("--task", "nope").returncode, 2)
        self.assertEqual(self.run_cli("--repeat", "0").returncode, 2)
        self.assertEqual(self.run_cli("--repeats", "0").returncode, 2)
        self.assertEqual(self.run_cli("--max-turns", "0").returncode, 2)

    def test_missing_claude_binary(self) -> None:
        completed = self.run_cli("--claude", str(self.tmp / "absent"))
        self.assertEqual(completed.returncode, 2)


class SplitsAndReport(Workspace):
    def test_dev_by_default_and_test_only_when_asked(self) -> None:
        dev = self.report_of(self.run_cli())
        self.assertNotIn("pay-02-containers", [task["id"] for task in dev["tasks"]])
        self.assertEqual(dev["split"], "dev")
        test = self.report_of(self.run_cli("--split", "test"))
        self.assertEqual([task["id"] for task in test["tasks"]], ["pay-02-containers"])

    def test_report_shape(self) -> None:
        completed = self.run_cli("--markdown", str(self.tmp / "report.md"))
        report = self.report_of(completed)
        self.assertIs(report["development_only"], True)
        self.assertIs(report["report_only"], True)
        self.assertIn("vary from run to run", report["nondeterminism"])
        text = completed.stdout
        self.assertNotIn("total_cost", text)
        self.assertNotIn("cost", text.lower())
        self.assertEqual(text, json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        for forbidden in (str(self.tmp), str(ROOT)):
            self.assertNotIn(forbidden, text)
        markdown = (self.tmp / "report.md").read_text(encoding="utf-8")
        self.assertIn("| pay-01-containers | nesso |", markdown)
        self.assertIn("median input tokens (incl. cache)", markdown)
        self.assertEqual(markdown.count("median input tokens (incl. cache)"), 2)
        self.assertEqual(markdown.count("median wall s"), 2)
        self.assertNotIn("median input tokens |", markdown)
        self.assertIn("| 3120 |", markdown)
        self.assertIn("found by repeat", markdown)
        self.assertIn("input tokens incl. cache mean (min-max)", markdown)
        self.assertRegex(markdown, r"\| nesso \| 3 \| 3 \| [0-9.]+ \| 3 \(3-3\) \| 3 \(3-3\) \| 9360 \(9360-9360\) \| 135 \(135-135\) \|")
        self.assertIn("first hit runs by repeat", markdown)
        self.assertEqual(markdown.count("median first hit s"), 3)
        self.assertIn("vary from run to run", markdown)

    def test_nesso_format_is_recorded_only_when_set(self) -> None:
        default = self.report_of(self.run_cli("--task", "pay-01-containers"))
        self.assertNotIn("nesso_format", default["settings"])
        self.assertEqual(default["tasks"][0]["arms"]["nesso"]["runs"][0]["tokens_source"], "result")
        proxied = self.report_of(self.run_cli("--task", "pay-01-containers", "--nesso-format", "json"))
        self.assertEqual(proxied["settings"]["nesso_format"], "json")
        run = proxied["tasks"][0]["arms"]["nesso"]["runs"][0]
        self.assertEqual(run["tool_counts"], default["tasks"][0]["arms"]["nesso"]["runs"][0]["tool_counts"])

    def test_same_inputs_same_bytes(self) -> None:
        outputs = []
        for _ in range(2):
            completed = self.run_cli()
            report = self.report_of(completed)
            for task in report["tasks"]:
                for arm in task["arms"].values():
                    for run in arm["runs"]:
                        run["wall_seconds"] = 0  # the measured, non-deterministic fields ...
                        run["first_hit_seconds"] = 0
                    arm["summary"]["median_wall_seconds"] = 0  # ... and their medians
                    arm["summary"]["median_first_hit_seconds"] = 0
            for arm in report["summary"].values():
                arm["median_wall_seconds"] = 0
                arm["median_first_hit_seconds"] = 0
                for repeat in arm["repeats"]:
                    repeat["median_first_hit_seconds"] = 0
            report["index_build_seconds"] = 0
            outputs.append(json.dumps(report, sort_keys=True))
        self.assertEqual(outputs[0], outputs[1])

    def test_same_bytes_with_a_fixed_clock(self) -> None:
        outputs = []
        original = eal.CLOCK
        eal.CLOCK = lambda: 0.0
        self.addCleanup(setattr, eal, "CLOCK", original)
        environment = {"FAKE_CLAUDE_MODE": "ok"}
        for index in range(2):
            out = self.tmp / f"report{index}.json"
            previous = {key: os.environ.get(key) for key in environment}
            os.environ.update(environment)
            try:
                status = eal.main([*self.base(), "--out", str(out)])
            finally:
                for key, value in previous.items():
                    if value is None:
                        os.environ.pop(key, None)
            self.assertEqual(status, 0)
            outputs.append(out.read_bytes())
        self.assertEqual(outputs[0], outputs[1])


class FirstHit(Workspace):
    """Seconds to the first tool result that holds a relevant line, with the fake claude's delay."""

    def test_the_first_hit_is_after_the_delay_and_within_the_session(self) -> None:
        report = self.report_of(self.run_cli("--task", "pay-01-containers", env={"FAKE_CLAUDE_DELAY": "0.05"}))
        for arm in ("nesso", "grep"):
            run = report["tasks"][0]["arms"][arm]["runs"][0]
            self.assertGreaterEqual(run["first_hit_seconds"], 0.05, arm)
            self.assertLessEqual(run["first_hit_seconds"], run["wall_seconds"] + 0.05, arm)
            summary = report["tasks"][0]["arms"][arm]["summary"]
            self.assertEqual((summary["first_hit_runs"], summary["median_first_hit_seconds"]), (1, run["first_hit_seconds"]))
            self.assertEqual(report["summary"][arm]["repeats"][0]["first_hit_runs"], 1)

    def test_a_later_result_gives_a_later_first_hit(self) -> None:
        quick = self.report_of(self.run_cli("--task", "pay-01-containers", arms=("grep",)))
        slow = self.report_of(self.run_cli("--task", "pay-01-containers", arms=("grep",), env={"FAKE_CLAUDE_DELAY": "0.3"}))
        fast = quick["tasks"][0]["arms"]["grep"]["runs"][0]["first_hit_seconds"]
        late = slow["tasks"][0]["arms"]["grep"]["runs"][0]["first_hit_seconds"]
        self.assertGreater(late, fast)

    def test_no_relevant_result_is_null_though_the_answer_may_cite(self) -> None:
        report = self.report_of(self.run_cli("--task", "pay-01-containers", mode="miss"))
        for arm in ("nesso", "grep"):
            run = report["tasks"][0]["arms"][arm]["runs"][0]
            self.assertIsNone(run["first_hit_seconds"])
            self.assertFalse(run["returned_hit"])
            summary = report["tasks"][0]["arms"][arm]["summary"]
            self.assertEqual((summary["first_hit_runs"], summary["median_first_hit_seconds"]), (0, None))
            self.assertIsNone(report["summary"][arm]["repeats"][0]["median_first_hit_seconds"])

    def test_a_session_without_events_has_no_first_hit(self) -> None:
        run = eal.run_record("grep", eal.StreamState(), "crash", 1.0, {1}, "data.log", 3)
        self.assertIsNone(run["first_hit_seconds"])

    def test_the_stamps_are_the_reading_times_and_the_first_relevant_result_wins(self) -> None:
        def result(identifier: str, text: str) -> dict:
            return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": identifier, "content": text}]}}

        state = eal.StreamState()
        for number, (event, at) in enumerate(
            [
                ({"type": "assistant", "message": {"id": "a", "content": [{"type": "tool_use", "id": "t1", "name": "mcp__grep__grep"}]}}, 0.5),
                (result("t1", "9:not it"), 1.25),
                ({"type": "assistant", "message": {"id": "b", "content": [{"type": "tool_use", "id": "t2", "name": "mcp__grep__grep"}]}}, 2.0),
                (result("t2", "4:it"), 3.5),
                (result("t2", "4:again"), 9.0),
            ]
        ):
            state.feed(event, at)
        self.assertEqual(state.result_times, [1.25, 3.5, 9.0])
        self.assertEqual(eal.first_hit_seconds("grep", "data.log", state, {4}), 3.5)
        self.assertIsNone(eal.first_hit_seconds("grep", "data.log", state, {5}))
        self.assertEqual(eal.run_record("grep", state, "end_turn", 10.0, {4}, "data.log", 0)["first_hit_seconds"], 3.5)

    def test_summaries_use_the_sessions_that_had_a_first_hit(self) -> None:
        def session(repeat: int, seconds: float | None) -> dict:
            return {"repeat": repeat, "cited_hit": False, "tool_calls": 1, "tokens": None, "first_hit_seconds": seconds}

        runs = [session(1, 2.0), session(1, None), session(1, 4.0), session(2, None), session(2, 1.0)]
        stats = eal.arm_repeat_stats(runs)
        self.assertEqual([(row["first_hit_runs"], row["median_first_hit_seconds"]) for row in stats["repeats"]], [(2, 3.0), (1, 1.0)])
        self.assertEqual(eal.median_first_hit(runs), 2.0)
        self.assertEqual(eal.arm_summary([{**session(1, None), "stop": "end_turn", "is_error": False, "returned_hit": False, "tool_result_bytes": 0, "wall_seconds": 1.0}])["first_hit_runs"], 0)
        old = {"repeat": 1, "cited_hit": False, "tool_calls": 1, "tokens": None}  # a report from before the field
        self.assertEqual(eal.arm_repeat_stats([old])["repeats"][0]["first_hit_runs"], 0)

    def test_rows_of_each_arm_are_a_first_hit(self) -> None:
        def hit(arm: str, name: str, *texts: str) -> float | None:
            state = eal.StreamState()
            state.tool_uses["t"] = name
            state.feed({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": list_of(texts)}]}}, 0.75)
            return eal.first_hit_seconds(arm, "data.log", state, {12})

        def list_of(texts: tuple[str, ...]) -> list[dict]:
            return [{"type": "text", "text": text} for text in texts]

        # nesso main's text rows: <line>:<score>:<text>, the leading integer is the line
        self.assertEqual(hit("nesso", "mcp__nesso__search", "== /x/data.log\n3:0.91:a\n12:0.87:ERROR db: down x2"), 0.75)
        self.assertIsNone(hit("nesso", "mcp__nesso__search", "== /x/data.log\n3:0.91:a\n13:12:b"))
        self.assertEqual(hit("nesso", "mcp__nesso__grep", "== /x/data.log\n12:ERROR db"), 0.75)  # <line>:<text>
        self.assertEqual(hit("nesso", "mcp__nesso__grep", '{"source":"/x/data.log","line":12,"text":"a"}'), 0.75)  # JSON rows
        self.assertIsNone(hit("nesso", "mcp__nesso__grep", '{"source":"/x/other.log","line":12}'))
        self.assertEqual(hit("grep", "mcp__grep__grep", "7:a\n12:b: c"), 0.75)  # the grep arm: <line>:<text>
        self.assertIsNone(hit("grep", "mcp__grep__grep", "No matches."))
        self.assertEqual(hit("xerj", "mcp__xerj__search", "12:b\n[more lines match; showing the first 10]"), 0.75)
        self.assertIsNone(hit("xerj", "mcp__xerj__search", "13:b"))


class IndexSeconds(Workspace):
    def test_corpus_build_seconds_are_per_dataset_and_not_in_the_first_hit(self) -> None:
        report = self.report_of(self.run_cli())
        built = report["index_build_seconds"]
        self.assertEqual(list(built), ["nesso"])
        self.assertEqual(set(built["nesso"]), {"containers", "otlp"})
        for seconds in built["nesso"].values():
            self.assertIsInstance(seconds, float)
            self.assertGreaterEqual(seconds, 0)

    def test_no_build_no_field(self) -> None:
        arguments = [argument for argument in self.base(("grep",)) if argument != "--build-corpora"]
        completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], capture_output=True, text=True, check=False, cwd=self.tmp, env={**os.environ, "FAKE_CLAUDE_MODE": "ok"})
        self.assertNotIn("index_build_seconds", json.loads(completed.stdout))

    def test_build_corpora_returns_seconds_from_the_clock_it_is_given(self) -> None:
        eat = eal.eat
        ticks = iter([10.0, 12.5, 20.0, 20.5])
        seconds = eat.build_corpora(str(FAKE_NESSO), self.data, {"otel_demo_otlp.nesso": "otlp", "otel_demo_containers.nesso": "containers"}, None, 60.0, lambda: next(ticks))
        self.assertEqual(seconds, {"containers": 2.5, "otlp": 0.5})


class Parsing(unittest.TestCase):
    def test_cited_lines(self) -> None:
        self.assertEqual(eal.cited_lines('x {"lines": [3, 3, 1]} y'), ([3, 1], True, False))
        self.assertEqual(eal.cited_lines('```json\n{"lines":[2]}\n```'), ([2], True, False))
        self.assertEqual(eal.cited_lines('{"lines":[1]} then {"lines":[4]}'), ([4], True, False))
        self.assertEqual(eal.cited_lines('{"lines":[1,2,3,4,5,6,7,8,9,10,11]}'), (list(range(1, 11)), True, True))
        for bad in (None, "", "no object", '{"lines": "3"}', '{"lines": [0]}', '{"lines": [true]}', '{"lines": [1.5]}', '{"line": [1]}'):
            self.assertEqual(eal.cited_lines(bad), ([], False, False), bad)

    def test_stream_state(self) -> None:
        state = eal.StreamState()
        for event in (
            "not an object",
            {"type": "system", "subtype": "init", "model": "m", "tools": ["mcp__nesso__grep"]},
            {"type": "assistant", "message": {"id": "a", "content": [{"type": "tool_use", "id": "t", "name": "mcp__nesso__grep"}]}},
            {"type": "assistant", "message": {"id": "a", "content": [{"type": "text", "text": "same turn"}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": "plain"}]}},
            {"type": "result", "num_turns": 2, "usage": {"input_tokens": 1, "output_tokens": True}},
        ):
            state.feed(event)
        self.assertEqual((state.turns, len(state.tool_uses)), (1, 1))
        self.assertEqual(state.results, [("mcp__nesso__grep", ["plain"])])
        self.assertEqual(eal.usage_of(state.result), {"input": 1, "output": 0, "cache_creation": 0, "cache_read": 0, "input_total": 1})
        total = eal.usage_of({"usage": {"input_tokens": 4, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 1000}})
        self.assertEqual(total["input_total"], 1104)
        self.assertEqual(eal.models_of(state), ["m"])
        self.assertIsNone(eal.usage_of(None))

    def test_returned_lines(self) -> None:
        rows = ['{"source":"/x/data.log","line":4,"text":"a"}', '{"source":"/x/other.log","line":9}', "no match"]
        both_blocks = [("mcp__nesso__grep", ["\n".join(rows)]), ("mcp__nesso__search", [rows[0]])]
        self.assertEqual(eal.returned_lines("nesso", "data.log", both_blocks), {4})
        grep = [("mcp__grep__grep", ["3:a\n12:b:c\n[more lines match]"]), ("other", ["99:x"])]
        self.assertEqual(eal.returned_lines("grep", "data.log", grep), {3, 12})

    def test_returned_lines_reads_the_compact_text_block(self) -> None:
        def nesso(*texts: str) -> set[int]:
            return eal.returned_lines("nesso", "data.log", [("mcp__nesso__grep", list(texts))])

        self.assertEqual(nesso("== /x/data.log\n12:ERROR db\n40:ERROR db x3"), {12, 40})
        two = "== /srv/other.log\n7:a\n8:b\n== /x/data.log\n3:c\n== /srv/other.log\n9:d"
        self.assertEqual(nesso(two), {3})
        self.assertEqual(nesso("== /x/data.log\n5:x x3"), {5})
        self.assertEqual(nesso("No matches."), set())
        self.assertEqual(nesso("== /x/data.log\n5:== not a header\n6:ok"), {5, 6})
        self.assertEqual(nesso("== /x/data.log\nabc:1\n0:x\nplain"), set())
        self.assertEqual(nesso("7:no header yet"), set())
        self.assertEqual(nesso("== /x/data.log\n1:a", "== /y/other.log\n2:b"), {1})
        json_rows = ['{"source":"/x/data.log","line":4,"text":"a"}', '{"source":"/x/other.log","line":9}']
        self.assertEqual(nesso(*json_rows), {4})

    def test_tokens_come_from_the_result_or_the_stream(self) -> None:
        def usage(i: int, o: int, cc: int, cr: int) -> dict:
            return {"input_tokens": i, "output_tokens": o, "cache_creation_input_tokens": cc, "cache_read_input_tokens": cr}

        def assistant(identifier: str, **counts: int) -> dict:
            return {"type": "assistant", "message": {"id": identifier, "content": [], "usage": usage(**counts)}}

        state = eal.StreamState()
        for event in (
            assistant("a", i=3, o=5, cc=100, cr=1000),
            assistant("a", i=3, o=5, cc=100, cr=1000),
            assistant("b", i=1, o=7, cc=10, cr=2000),
            {"type": "assistant", "message": {"id": "c", "content": []}},
        ):
            state.feed(event)
        self.assertEqual(
            eal.tokens_of(state),
            ({"input": 4, "output": 12, "cache_creation": 110, "cache_read": 3000, "input_total": 3114}, "stream"),
        )
        state.feed({"type": "result", "usage": usage(i=4, o=40, cc=110, cr=3000)})
        tokens, source = eal.tokens_of(state)
        self.assertEqual((source, tokens["input_total"], tokens["output"]), ("result", 3114, 40))
        self.assertEqual(eal.tokens_of(eal.StreamState()), (None, None))
        bare = eal.StreamState()
        bare.feed({"type": "assistant", "message": {"id": "x", "content": []}})
        self.assertEqual(eal.tokens_of(bare), (None, None))

    def test_run_records_carry_tokens_source(self) -> None:
        state = eal.StreamState()
        state.feed({"type": "assistant", "message": {"id": "a", "content": [], "usage": {"input_tokens": 2, "output_tokens": 3}}})
        cut = eal.run_record("grep", state, "turn_budget", 1.0, set(), "data.log", None)
        self.assertEqual((cut["tokens_source"], cut["tokens"]["input_total"], cut["tokens"]["output"]), ("stream", 2, 3))
        state.feed({"type": "result", "usage": {"input_tokens": 9}})
        done = eal.run_record("grep", state, "end", 1.0, set(), "data.log", 0)
        self.assertEqual((done["tokens_source"], done["tokens"]["input"]), ("result", 9))
        none = eal.run_record("grep", eal.StreamState(), "crash", 1.0, set(), "data.log", 3)
        self.assertEqual((none["tokens_source"], none["tokens"]), (None, None))

    def test_stream_tokens_count_in_the_repeat_sums(self) -> None:
        tokens = {"input": 1, "output": 2, "cache_creation": 0, "cache_read": 0, "input_total": 50}
        runs = [{"repeat": 1, "cited_hit": False, "tool_calls": 1, "tokens": tokens, "tokens_source": "stream"}]
        self.assertEqual(eal.arm_repeat_stats(runs)["repeats"][0]["input_total_tokens"], 50)

    def test_config_with_and_without_the_nesso_format(self) -> None:
        plain = eal.mcp_config("nesso", "/bin/nesso", "/m", pathlib.Path("/d.log"), nesso_format=None)
        self.assertEqual(plain["mcpServers"]["nesso"], {"command": "/bin/nesso", "args": ["mcp", "--model-dir", "/m"]})
        proxied = eal.mcp_config("nesso", "/bin/nesso", None, pathlib.Path("/d.log"), nesso_format="json")["mcpServers"]["nesso"]
        self.assertEqual(proxied["command"], sys.executable)
        self.assertEqual(proxied["args"], [str(ROOT / "scripts" / "mcp_format_proxy.py"), "--format", "json", "--", "/bin/nesso", "mcp"])
        with_dir = eal.mcp_config("nesso-overview", "/bin/nesso", "/m", pathlib.Path("/d.log"), nesso_format="text")
        self.assertEqual(with_dir["mcpServers"]["nesso"]["args"][-3:], ["mcp", "--model-dir", "/m"])
        grep = eal.mcp_config("grep", None, None, pathlib.Path("/d.log"), nesso_format="json")
        self.assertEqual(grep, eal.mcp_config("grep", None, None, pathlib.Path("/d.log")))

    def test_query_for_task(self) -> None:
        queries = {"exact_01": {"id": "exact_01", "query": "q", "fault": "f"}}
        task = {"id": "exact-01-otlp", "dataset": "otlp", "fault": "f"}
        self.assertEqual(eal.query_for_task(task, queries), "q")
        with self.assertRaises(eal.UsageError):
            eal.query_for_task({**task, "fault": "g"}, queries)

    def test_config_and_tools(self) -> None:
        nesso = eal.mcp_config("nesso", "/bin/nesso", "/m", pathlib.Path("/d.log"))
        self.assertEqual(nesso, {"mcpServers": {"nesso": {"command": "/bin/nesso", "args": ["mcp", "--model-dir", "/m"]}}})
        grep = eal.mcp_config("grep", None, None, pathlib.Path("/d.log"))
        self.assertEqual(list(grep["mcpServers"]), ["grep"])
        self.assertEqual(eal.allowed_tools("grep"), ["mcp__grep__grep"])
        self.assertEqual(eal.allowed_tools("nesso"), ["mcp__nesso__overview", "mcp__nesso__grep", "mcp__nesso__search"])

    def test_arm_repeat_stats(self) -> None:
        def session(repeat: int, hit: bool, calls: int, inp: int, out: int, tokens: bool = True) -> dict:
            usage = None if not tokens else {"input": 0, "output": out, "cache_creation": 0, "cache_read": 0, "input_total": inp}
            return {"repeat": repeat, "cited_hit": hit, "tool_calls": calls, "tokens": usage}

        runs = [
            session(1, True, 2, 100, 10),
            session(1, False, 3, 200, 20),
            session(2, True, 4, 300, 30),
            session(2, True, 5, 500, 50),
        ]
        stats = eal.arm_repeat_stats(runs)
        self.assertEqual(
            stats["repeats"],
            [
                {"repeat": 1, "found": 1, "calls": 5, "input_total_tokens": 300, "output_tokens": 30, "first_hit_runs": 0, "median_first_hit_seconds": None},
                {"repeat": 2, "found": 2, "calls": 9, "input_total_tokens": 800, "output_tokens": 80, "first_hit_runs": 0, "median_first_hit_seconds": None},
            ],
        )
        self.assertEqual((stats["mean_found"], stats["min_found"], stats["max_found"]), (1.5, 1, 2))
        self.assertEqual((stats["mean_calls"], stats["min_calls"], stats["max_calls"]), (7, 5, 9))
        self.assertEqual((stats["mean_input_total_tokens"], stats["min_input_total_tokens"], stats["max_input_total_tokens"]), (550, 300, 800))
        self.assertEqual((stats["mean_output_tokens"], stats["min_output_tokens"], stats["max_output_tokens"]), (55, 30, 80))
        missing = eal.arm_repeat_stats([session(1, False, 1, 0, 0, tokens=False), session(2, True, 2, 40, 8)])
        self.assertEqual(missing["repeats"][0]["input_total_tokens"], 0)
        self.assertEqual(missing["min_found"], 0)
        self.assertEqual(missing["max_found"], 1)
        self.assertEqual(eal.arm_repeat_stats([]), {
            "repeats": [],
            "max_calls": 0, "mean_calls": 0, "min_calls": 0,
            "max_found": 0, "mean_found": 0, "min_found": 0,
            "max_input_total_tokens": 0, "mean_input_total_tokens": 0, "min_input_total_tokens": 0,
            "max_output_tokens": 0, "mean_output_tokens": 0, "min_output_tokens": 0,
        })


class OverviewArm(Workspace):
    ARMS = ("nesso", "nesso-overview", "grep")

    def prompts_by_arm(self) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for entry in self.log_entries():
            if "violations" not in entry:
                continue
            prompt = entry["argv"][entry["argv"].index("-p") + 1]
            arm = "nesso-overview" if "Call the overview tool first" in prompt else (
                "nesso" if entry["argv"][entry["argv"].index("--allowedTools") + 1].startswith("mcp__nesso__") else "grep"
            )
            found.setdefault(arm, []).append(prompt)
        return found

    def test_the_arm_is_opt_in(self) -> None:
        report = self.report_of(self.run_cli())
        self.assertEqual(report["arms"], ["nesso", "grep"])
        self.assertFalse(any("Call the overview tool first" in str(entry) for entry in self.log_entries()))

    def test_three_arms_share_the_tools_and_differ_in_one_sentence(self) -> None:
        report = self.report_of(self.run_cli("--task", "pay-01-otlp", "--task", "gc-01-containers", arms=self.ARMS))
        self.assertEqual(report["arms"], ["nesso", "grep", "nesso-overview"])
        entries = [entry for entry in self.log_entries() if "violations" in entry]
        self.assertEqual(len(entries), 6)
        for entry in entries:
            self.assertEqual(entry["violations"], [])
        allowed = {}
        for entry in entries:
            argv = entry["argv"]
            prompt = argv[argv.index("-p") + 1]
            arm = "nesso-overview" if "Call the overview tool first" in prompt else None
            if arm:
                allowed["nesso-overview"] = argv[argv.index("--allowedTools") + 1]
            elif argv[argv.index("--allowedTools") + 1].startswith("mcp__nesso__"):
                allowed["nesso"] = argv[argv.index("--allowedTools") + 1]
        self.assertEqual(allowed["nesso"], allowed["nesso-overview"])  # the same three tools of the same server
        prompts = self.prompts_by_arm()
        for plain, told in zip(prompts["nesso"], prompts["nesso-overview"]):
            differing = [(a, b) for a, b in zip(plain.split("\n"), told.split("\n")) if a != b]
            self.assertEqual(len(differing), 1)
            self.assertEqual(differing[0][1], differing[0][0] + " Call the overview tool first, before any other tool.")
            self.assertEqual(len(plain.split("\n")), len(told.split("\n")))
        for prompt in prompts["grep"]:
            self.assertNotIn("overview", prompt)

    def test_overview_calls_are_counted_per_arm(self) -> None:
        report = self.report_of(self.run_cli("--task", "pay-01-otlp", arms=self.ARMS))
        runs = {arm: report["tasks"][0]["arms"][arm]["runs"][0] for arm in self.ARMS}
        self.assertEqual(runs["nesso"]["tool_counts"], {"grep": 1})
        self.assertEqual(runs["nesso"]["first_tool"], "grep")
        self.assertEqual(runs["nesso-overview"]["tool_counts"], {"grep": 1, "overview": 1})
        self.assertEqual(runs["nesso-overview"]["first_tool"], "overview")
        self.assertEqual(runs["nesso-overview"]["tool_calls"], 2)
        self.assertEqual(runs["grep"]["tool_counts"], {"grep": 1})
        summary = report["summary"]
        self.assertEqual((summary["nesso"]["overview_calls"], summary["nesso"]["overview_first_runs"], summary["nesso"]["overview_runs"]), (0, 0, 0))
        self.assertEqual(
            (summary["nesso-overview"]["overview_calls"], summary["nesso-overview"]["overview_first_runs"], summary["nesso-overview"]["overview_runs"]),
            (1, 1, 1),
        )
        self.assertTrue(runs["nesso-overview"]["cited_hit"])

    def test_the_nesso_binary_is_needed_by_the_overview_arm(self) -> None:
        completed = self.run_cli("--claude", str(FAKE_CLAUDE), "--binary", str(self.tmp / "absent"), arms=("nesso-overview",))
        self.assertEqual(completed.returncode, 2)

    def test_the_markdown_has_an_overview_column(self) -> None:
        self.report_of(self.run_cli("--task", "pay-01-otlp", "--markdown", str(self.tmp / "r.md"), arms=self.ARMS))
        text = (self.tmp / "r.md").read_text(encoding="utf-8")
        self.assertIn("| overview calls |", text)
        self.assertIn("| nesso-overview |", text)

    def test_reports_without_tool_counts_still_summarise(self) -> None:
        run = {
            "cited_hit": True, "stop": "end_turn", "is_error": False, "returned_hit": True, "tool_calls": 2,
            "tool_result_bytes": 10, "wall_seconds": 1.0,
            "tokens": {"input": 1, "output": 1, "cache_creation": 1, "cache_read": 1, "input_total": 3},
        }
        summary = eal.arm_summary([run])
        self.assertEqual((summary["overview_calls"], summary["overview_first_runs"], summary["overview_runs"]), (0, 0, 0))


class XerjArm(Workspace):
    def setUp(self) -> None:
        super().setUp()
        self.es = FakeES().start()
        self.addCleanup(self.es.stop)

    def run_xerj(self, *extra: str, nesso: bool = False, mode: str = "ok", arms: tuple[str, ...] = ("xerj",)):
        """A run that names the fake node; without `nesso` the run has no nesso binary and builds no corpora."""
        environment = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_BINARY", "NESSO_BINARY", "PATH")}
        environment.update({"FAKE_CLAUDE_MODE": mode, "FAKE_CLAUDE_LOG": str(self.log), "PATH": os.path.dirname(sys.executable)})
        arguments = self.base(arms)
        if not nesso:
            index = arguments.index("--binary")
            del arguments[index : index + 2]
            arguments.remove("--build-corpora")
        return subprocess.run([sys.executable, str(SCRIPT), *arguments, *extra], capture_output=True, text=True, check=False, env=environment, cwd=self.tmp)

    def entries(self) -> list[dict]:
        return [entry for entry in self.log_entries() if "violations" in entry]

    def test_the_arm_is_opt_in(self) -> None:
        report = self.report_of(self.run_cli())
        self.assertEqual(report["arms"], ["nesso", "grep"])
        self.assertNotIn("xerj_version", report["agent"])
        self.assertEqual(eal.DEFAULT_ARMS, ("nesso", "grep"))
        self.assertIn("xerj", eal.ARMS)
        self.assertFalse(any("mcp__xerj__" in str(entry) for entry in self.log_entries()))

    def test_a_xerj_only_run_needs_no_nesso_binary_and_indexes_the_files(self) -> None:
        completed = self.run_xerj("--xerj-url", self.es.url)
        report = self.report_of(completed)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(report["arms"], ["xerj"])
        self.assertEqual(report["agent"]["xerj_version"], "unknown")  # an external node and no binary: no version to read
        self.assertFalse(any(self.data.glob("*.nesso")))
        self.assertEqual(sorted(self.es.indices), ["nesso-eval-containers", "nesso-eval-otlp"])
        otlp = self.es.indices["nesso-eval-otlp"]
        self.assertEqual(otlp["2"], {"line": 2, "text": "Payment request failed. Invalid token."})  # the body, with _id = line
        containers = self.es.indices["nesso-eval-containers"]
        raw = (self.data / "otel_demo_containers.log").read_text(encoding="utf-8").split("\n")
        self.assertEqual(containers["1"], {"line": 1, "text": raw[0]})
        for run in (item for task in report["tasks"] for item in task["arms"]["xerj"]["runs"]):
            self.assertEqual(run["tool_counts"], {"search": 1})
            self.assertEqual(run["unexpected_tools"], [])
        pay = next(task for task in report["tasks"] if task["id"] == "pay-01-otlp")["arms"]["xerj"]["runs"][0]
        self.assertTrue(pay["returned_hit"])
        self.assertTrue(pay["cited_hit"])

    def test_allowed_tools_are_only_the_search_tool_and_the_server_is_configured(self) -> None:
        self.report_of(self.run_xerj("--xerj-url", self.es.url))
        entries = self.entries()
        self.assertEqual(len(entries), 3)
        for entry in entries:
            self.assertEqual(entry["violations"], [])
            argv = entry["argv"]
            self.assertEqual(argv[argv.index("--allowedTools") + 1], "mcp__xerj__search")
        self.assertEqual(eal.allowed_tools("xerj"), ["mcp__xerj__search"])
        config = eal.mcp_config("xerj", None, None, pathlib.Path("/d.log"), "http://127.0.0.1:9", "nesso-eval-bgl")
        self.assertEqual(
            config,
            {"mcpServers": {"xerj": {"command": sys.executable, "args": [str(eal.XERJ_SERVER), "--url", "http://127.0.0.1:9", "--index", "nesso-eval-bgl", "--file", "/d.log"]}}},
        )

    def test_the_search_calls_reach_the_node_with_the_lexical_match(self) -> None:
        self.report_of(self.run_xerj("--xerj-url", self.es.url, "--task", "pay-01-otlp"))
        searches = [body for method, path, body in self.es.requests if path.endswith("/_search")]
        self.assertEqual(len(searches), 1)
        self.assertEqual(set(searches[0]), {"size", "query"})
        self.assertEqual(list(searches[0]["query"]), ["match"])
        self.assertEqual(list(searches[0]["query"]["match"]), ["text"])

    def test_prompts_differ_only_in_the_tool_line_and_name_the_index(self) -> None:
        self.report_of(self.run_cli("--task", "pay-01-otlp", "--task", "gc-01-containers", "--xerj-url", self.es.url, arms=("nesso", "grep", "xerj")))
        prompts: dict[str, list[str]] = {}
        for entry in self.entries():
            argv = entry["argv"]
            arm = argv[argv.index("--allowedTools") + 1].split("__")[1]
            prompt = argv[argv.index("-p") + 1]
            for name in PRIVATE_NAMES + ("pay-01", "gc-01", "labels", "relevant", "split", "fault"):
                self.assertNotIn(name, prompt)
            prompts.setdefault(arm, []).append(prompt)
        self.assertEqual(len(prompts["xerj"]), 2)
        for grep, xerj in zip(prompts["grep"], prompts["xerj"]):
            differing = [(a, b) for a, b in zip(grep.split("\n"), xerj.split("\n")) if a != b]
            self.assertEqual(len(differing), 1)
            self.assertEqual(len(grep.split("\n")), len(xerj.split("\n")))
            self.assertTrue(differing[0][1].startswith("Tools: a search tool over this file."))
            self.assertNotIn("first", differing[0][1])
            self.assertNotIn("json_field", xerj)
            self.assertNotIn("official", xerj)
        self.assertIn("nesso-eval-otlp", prompts["xerj"][0])
        self.assertIn("nesso-eval-containers", prompts["xerj"][1])
        self.assertIn("BM25", prompts["xerj"][0])
        self.assertIn('JSON field "body"', prompts["xerj"][0])  # the shared file note stays
        self.assertNotIn("nesso-eval", prompts["grep"][0])

    def test_missing_binary_and_url_is_a_usage_error(self) -> None:
        completed = self.run_xerj()
        self.assertEqual(completed.returncode, 2)
        self.assertIn("--xerj-bin", completed.stderr)
        self.assertEqual(completed.stdout, "")
        self.assertFalse(self.log.exists())
        self.assertEqual(self.run_xerj("--xerj-bin", str(self.tmp / "absent")).returncode, 2)
        self.assertEqual(self.run_xerj("--xerj-bin", str(FAKE_XERJ), "--xerj-url", self.es.url).returncode, 2)

    def test_the_url_must_be_loopback(self) -> None:
        completed = self.run_xerj("--xerj-url", "http://example.com:9200")
        self.assertEqual(completed.returncode, 2)
        self.assertIn("localhost", completed.stderr)
        self.assertFalse(self.log.exists())

    def test_an_unreachable_node_is_a_usage_error(self) -> None:
        self.assertEqual(self.run_xerj("--xerj-url", "http://127.0.0.1:9").returncode, 2)
        self.assertFalse(self.log.exists())

    def test_a_spawned_node_is_used_and_its_version_recorded(self) -> None:
        completed = self.run_xerj("--xerj-bin", str(FAKE_XERJ))
        report = self.report_of(completed)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(report["agent"]["xerj_version"], "xerj 0.0.0-fake")
        self.assertTrue(all(run["cited_hit"] or run["returned_hit"] for task in report["tasks"] for run in task["arms"]["xerj"]["runs"]))

    def test_the_node_index_seconds_are_per_dataset(self) -> None:
        report = self.report_of(self.run_xerj("--xerj-url", self.es.url, arms=("xerj", "nesso"), nesso=True))
        self.assertEqual(set(report["index_build_seconds"]), {"nesso", "xerj"})
        self.assertEqual(set(report["index_build_seconds"]["xerj"]), {"containers", "otlp"})
        for run in (run for task in report["tasks"] for run in task["arms"]["xerj"]["runs"]):
            self.assertNotIn("index", " ".join(run))  # index time is beside first_hit_seconds, not inside a run

    def test_the_xerj_binary_on_path_is_found(self) -> None:
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "xerj").symlink_to(FAKE_XERJ)
        environment = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_BINARY", "NESSO_BINARY")}
        environment.update({"PATH": f"{bin_dir}:{os.environ.get('PATH', '')}", "FAKE_CLAUDE_LOG": str(self.log)})
        arguments = self.base(("xerj",))
        index = arguments.index("--binary")
        del arguments[index : index + 2]
        arguments.remove("--build-corpora")
        completed = subprocess.run([sys.executable, str(SCRIPT), *arguments, "--task", "pay-01-otlp"], capture_output=True, text=True, check=False, env=environment, cwd=self.tmp)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["agent"]["xerj_version"], "xerj 0.0.0-fake")

    def test_four_arms_in_one_run(self) -> None:
        report = self.report_of(self.run_cli("--xerj-url", self.es.url, "--task", "pay-01-otlp", arms=("nesso", "grep", "nesso-overview", "xerj")))
        self.assertEqual(report["arms"], ["nesso", "grep", "nesso-overview", "xerj"])
        self.assertEqual(set(report["summary"]), {"nesso", "grep", "nesso-overview", "xerj"})

    def test_returned_lines_accepts_n_colon_text(self) -> None:
        results = [("mcp__xerj__search", ["3:a\n12:b: c\n[more lines match; showing the first 10]\nno line matched"]), ("other", ["99:x"])]
        self.assertEqual(eal.returned_lines("xerj", "data.log", results), {3, 12})
        self.assertEqual(eal.returned_lines("xerj", "data.log", [("mcp__xerj__search", ["0:x\nabc:1"])]), set())

    def test_the_markdown_lists_the_arm(self) -> None:
        self.report_of(self.run_xerj("--xerj-url", self.es.url, "--task", "pay-01-otlp", "--markdown", str(self.tmp / "r.md")))
        self.assertIn("| xerj |", (self.tmp / "r.md").read_text(encoding="utf-8"))


class BuiltinArms(Workspace):
    """nesso-builtin and builtin: Read, Grep, and Glob, in a sandbox of one neutrally named copy of the data file."""

    ARMS = ("nesso", "nesso-builtin", "builtin")

    def sessions(self) -> dict[str, list[dict]]:
        found: dict[str, list[dict]] = {}
        for entry in self.log_entries():
            argv = entry["argv"]
            allowed = argv[argv.index("--allowedTools") + 1]
            arm = "builtin" if argv[argv.index("--tools") + 1] and "--mcp-config" not in argv else (
                "nesso-builtin" if argv[argv.index("--tools") + 1] else allowed.split("__")[1]
            )
            found.setdefault(arm, []).append(entry)
        return found

    def run_three(self, *extra: str, **kwargs):
        return self.run_cli("--task", "pay-01-containers", *extra, arms=self.ARMS, **kwargs)

    def test_command_lines(self) -> None:
        self.report_of(self.run_three())
        sessions = self.sessions()
        for entry in sessions["nesso-builtin"] + sessions["builtin"]:
            self.assertEqual(entry["violations"], [])
            argv = entry["argv"]
            self.assertEqual(argv[argv.index("--tools") + 1], "Read,Grep,Glob")
            self.assertIn("--strict-mcp-config", argv)
            self.assertEqual(argv[argv.index("--setting-sources") + 1], "")
            self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
            allowed = argv[argv.index("--allowedTools") + 1].split(",")
            for banned in ("Bash", "Write", "Edit", "WebFetch", "WebSearch"):
                self.assertNotIn(banned, allowed)
                self.assertNotIn(banned, argv[argv.index("--tools") + 1])
            denied = argv[argv.index("--disallowedTools") + 1].split(",")
            self.assertIn(f"Read(/{self.data.resolve().as_posix()}/**)", denied)
            self.assertIn(f"Grep(/{ROOT.as_posix()}/**)", denied)
        (both,) = sessions["nesso-builtin"]
        argv = both["argv"]
        self.assertEqual(argv.count("--mcp-config"), 1)
        self.assertEqual(
            argv[argv.index("--allowedTools") + 1].split(","),
            ["mcp__nesso__overview", "mcp__nesso__grep", "mcp__nesso__search", "Read", "Grep", "Glob"],
        )
        (alone,) = sessions["builtin"]
        self.assertNotIn("--mcp-config", alone["argv"])
        self.assertEqual(alone["argv"][alone["argv"].index("--allowedTools") + 1], "Read,Grep,Glob")
        (plain,) = sessions["nesso"]
        self.assertEqual(plain["argv"][plain["argv"].index("--tools") + 1], "")
        self.assertNotIn("--disallowedTools", plain["argv"])

    def test_prompts_are_neutral_and_equal_to_the_nesso_prompt_but_for_the_tool_part(self) -> None:
        self.report_of(self.run_three())
        sessions = self.sessions()
        prompts = {arm: entries[0]["argv"][entries[0]["argv"].index("-p") + 1] for arm, entries in sessions.items()}
        path_of = lambda prompt: re.search(r"The log file is (.+?)\. ", prompt).group(1)  # noqa: E731
        built = prompts["builtin"]
        self.assertEqual(prompts["nesso-builtin"].replace(path_of(prompts["nesso-builtin"]), path_of(built)), built)
        for text in ("nesso", "Nesso", "MCP", "mcp", "server", "Tools:", "overview", "index", "json_field", "tool"):
            self.assertNotIn(text, built)
        for name in PRIVATE_NAMES + ("pay-01", "labels", "label", "relevant", "split", "fault", "query", "result"):
            self.assertNotIn(name, built)
        self.assertIn("app.log. Each line is a log line.", built)
        self.assertNotIn("app.nesso", built)
        self.assertNotIn("corpus", built)
        lines = prompts["nesso"].split("\n")
        tool_at = next(number for number, line in enumerate(lines) if line.startswith("Tools: "))
        without_tools = "\n".join(lines[:tool_at] + lines[tool_at + 2 :])
        path = re.search(r"The log file is (.+?)\. ", built).group(1)
        original = re.search(r"The log file is (.+?)\. ", without_tools).group(1)
        self.assertEqual(without_tools.replace(original, path), built)

    def test_the_prompt_text(self) -> None:
        path = pathlib.Path("/sandbox/app.log")
        self.assertEqual(
            eal.prompt_for("builtin", "the query", path, "containers", None),
            "You are investigating a log file. A report of the problem says:\n\nthe query\n\n"
            "The log file is /sandbox/app.log. Each line is a log line.\n\n"
            'Find the log lines that show this problem. When you are done, end your reply with a final JSON object and nothing after it: {"lines": [<line numbers>]}. Cite at most 10 lines, numbered from 1 as in the file.\n',
        )
        otlp = eal.prompt_for("nesso-builtin", "q", pathlib.Path("/s/app.jsonl"), "otlp", pathlib.Path("/c.nesso"))
        self.assertEqual(otlp, eal.prompt_for("builtin", "q", pathlib.Path("/s/app.jsonl"), "otlp", None))
        self.assertIn('the text of each log line is in the JSON field "body"', otlp)
        self.assertNotIn("c.nesso", otlp)

    def test_the_sandbox_holds_exactly_the_log_and_its_corpus(self) -> None:
        self.report_of(self.run_three("--task", "pay-01-otlp", "--task", "pay-01-containers"))
        sessions = self.sessions()
        for arm in ("nesso-builtin", "builtin"):
            for entry in sessions[arm]:
                self.assertEqual(entry["violations"], [])
        listings = {arm: sorted(tuple(sorted(entry["entries"])) for entry in sessions[arm]) for arm in ("nesso-builtin", "builtin")}
        self.assertEqual(listings["nesso-builtin"], [("app.jsonl", "app.nesso"), ("app.log", "app.nesso")])
        self.assertEqual(listings["nesso-builtin"], listings["builtin"])  # both arms see identical directories

    def test_the_stage_is_an_index_of_the_neutral_copy_and_holds_no_answers(self) -> None:
        self.report_of(self.run_three("--task", "pay-01-containers"))
        stage = eal.sandbox_stage(self.data, "containers")
        self.assertEqual(sorted(path.name for path in stage.iterdir()), ["app.log", "app.nesso"])
        self.assertEqual((stage / "app.log").read_bytes(), (self.data / "otel_demo_containers.log").read_bytes())
        # The fake `nesso index` copies the file it is given, which is the relative neutral copy, not the original.
        self.assertEqual((stage / "app.nesso").read_bytes(), (stage / "app.log").read_bytes())

    def test_without_build_corpora_the_stage_is_required(self) -> None:
        environment = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_BINARY", "NESSO_BINARY")}

        def without_build(arm: str):
            arguments = [a for a in self.base((arm,)) if a != "--build-corpora"]
            return subprocess.run([sys.executable, str(SCRIPT), *arguments, "--task", "pay-01-containers"], capture_output=True, text=True, check=False, env=environment, cwd=self.tmp)

        missing = without_build("builtin")
        self.assertEqual(missing.returncode, 2)
        self.assertIn("--build-corpora", missing.stderr)
        self.assertFalse(self.log.exists())
        self.report_of(self.run_cli("--task", "pay-01-containers", arms=("nesso-builtin",)))  # builds the stage
        again = without_build("nesso-builtin")
        self.assertEqual(again.returncode, 0, again.stderr)

    def test_make_sandbox(self) -> None:
        source = self.data / "otel_demo_containers.log"
        work = self.tmp / "work"
        work.mkdir()
        stage = self.tmp / "stage"
        stage.mkdir()
        (stage / "app.log").write_bytes(source.read_bytes())
        (stage / "app.nesso").write_bytes(b"corpus")
        copies = eal.make_sandbox(work, [stage / "app.log", stage / "app.nesso"])
        copy = copies[0]
        self.assertEqual(sorted(item.name for item in work.iterdir()), ["app.log", "app.nesso"])
        self.assertEqual(copies, [work / "app.log", work / "app.nesso"])
        (self.tmp / "only").mkdir()
        self.assertEqual(eal.make_sandbox(self.tmp / "only", [stage / "app.log"]), [self.tmp / "only" / "app.log"])
        self.assertEqual([item.name for item in (self.tmp / "only").iterdir()], ["app.log"])  # no corpus wanted: only the log
        self.assertEqual(copy.read_bytes(), source.read_bytes())
        self.assertTrue(any("label" in path.name for path in self.data.iterdir()))  # the data directory does hold them
        for name in os.listdir(work):
            for bad in ("label", "quer", "result", "pay", "gc", "otel", "task"):
                self.assertNotIn(bad, name)
        # A hard link or a copy: never a path back into the data directory.
        self.assertNotIn(str(self.data), str(copy.resolve()))

    def test_make_sandbox_copies_when_a_link_is_impossible(self) -> None:
        original = os.link
        os.link = lambda *_: (_ for _ in ()).throw(OSError("cross-device"))
        self.addCleanup(setattr, os, "link", original)
        work = self.tmp / "work2"
        work.mkdir()
        (self.tmp / "app.log").write_bytes((self.data / "otel_demo_containers.log").read_bytes())
        (copy,) = eal.make_sandbox(work, [self.tmp / "app.log"])
        self.assertEqual(copy.read_bytes(), (self.data / "otel_demo_containers.log").read_bytes())
        self.assertEqual(copy.stat().st_nlink, 1)

    def test_fell_back_and_call_accounting(self) -> None:
        report = self.report_of(self.run_three())
        arms = report["tasks"][0]["arms"]
        (clean,) = arms["nesso-builtin"]["runs"]
        self.assertIs(clean["fell_back"], False)
        self.assertEqual((clean["tool_calls"], clean["mcp_calls"], clean["builtin_calls"], clean["builtin_counts"]), (1, 1, 0, {}))
        (alone,) = arms["builtin"]["runs"]
        self.assertIsNone(alone["fell_back"])
        self.assertEqual((alone["tool_calls"], alone["mcp_calls"], alone["builtin_calls"], alone["builtin_counts"]), (1, 0, 1, {"Grep": 1}))
        self.assertEqual(alone["tool_counts"], {"Grep": 1})
        self.assertTrue(alone["returned_hit"] and alone["cited_hit"])
        self.assertEqual(alone["unexpected_tools"], [])
        self.assertEqual(clean["unexpected_tools"], [])
        (plain,) = arms["nesso"]["runs"]
        self.assertIsNone(plain["fell_back"])
        self.assertIsNone(plain["outside_sandbox"])
        self.assertEqual(plain["builtin_calls"], 0)
        for run in (clean, alone):
            self.assertIs(run["outside_sandbox"], False)
            self.assertEqual(run["outside_sandbox_calls"], 0)

    def test_a_fallback_is_counted_with_the_other_calls(self) -> None:
        report = self.report_of(self.run_three(env={"FAKE_CLAUDE_BUILTIN": "Read,Grep"}))
        arms = report["tasks"][0]["arms"]
        (run,) = arms["nesso-builtin"]["runs"]
        self.assertIs(run["fell_back"], True)
        self.assertEqual((run["tool_calls"], run["mcp_calls"], run["builtin_calls"]), (3, 1, 2))
        self.assertEqual(run["builtin_counts"], {"Grep": 1, "Read": 1})
        self.assertEqual(run["tool_counts"], {"Grep": 1, "grep": 1, "Read": 1})
        self.assertIs(run["outside_sandbox"], False)
        self.assertGreater(run["tool_result_bytes"], 0)
        self.assertEqual(run["tokens"]["input_total"], 3120)
        summary = report["summary"]["nesso-builtin"]
        self.assertEqual((summary["fell_back_sessions"], summary["sessions"], summary["fallback_share"]), (1, 1, 1.0))
        self.assertEqual((summary["builtin_calls"], summary["mcp_calls"]), (2, 1))
        self.assertEqual(summary["repeats"][0]["fallback_share"], 1.0)
        self.assertEqual(summary["repeats"][0]["calls"], 3)
        self.assertNotIn("fell_back_sessions", report["summary"]["builtin"])
        self.assertNotIn("fell_back_sessions", report["summary"]["nesso"])
        self.assertNotIn("fallback_share", report["summary"]["builtin"]["repeats"][0])

    def test_no_fallback_share_per_repeat(self) -> None:
        report = self.report_of(self.run_three("--repeat", "2"))
        summary = report["summary"]["nesso-builtin"]
        self.assertEqual((summary["fell_back_sessions"], summary["sessions"], summary["fallback_share"]), (0, 2, 0.0))
        self.assertEqual([(row["fell_back_sessions"], row["sessions"], row["fallback_share"]) for row in summary["repeats"]], [(0, 1, 0.0), (0, 1, 0.0)])

    def test_fallback_share_arithmetic(self) -> None:
        def session(repeat: int, fell: bool | None) -> dict:
            return {"repeat": repeat, "cited_hit": True, "tool_calls": 1, "tokens": None, "fell_back": fell}

        runs = [session(1, True), session(1, False), session(1, False), session(2, False), session(2, False), session(2, False)]
        stats = eal.arm_repeat_stats(runs)
        self.assertEqual(
            [(row["fell_back_sessions"], row["sessions"], row["fallback_share"]) for row in stats["repeats"]],
            [(1, 3, 0.333), (0, 3, 0.0)],
        )
        self.assertEqual((stats["fell_back_sessions"], stats["sessions"], stats["fallback_share"]), (1, 6, 0.167))
        self.assertEqual(eal.fallback_fields([session(1, None)]), {})

    def test_outside_sandbox_is_flagged_in_the_session_record(self) -> None:
        report = self.report_of(self.run_three(env={"FAKE_CLAUDE_BUILTIN": "Read=/etc/hostname,Glob=../*,Read=app.log,Glob=**/*.log"}))
        (run,) = report["tasks"][0]["arms"]["nesso-builtin"]["runs"]
        self.assertIs(run["outside_sandbox"], True)
        self.assertEqual(run["outside_sandbox_calls"], 2)
        self.assertEqual(report["summary"]["nesso-builtin"]["outside_sandbox_runs"], 1)
        self.assertEqual(report["summary"]["builtin"]["outside_sandbox_runs"], 1)  # the fake makes the same calls in every arm
        self.assertEqual(report["summary"]["nesso"]["outside_sandbox_runs"], 0)
        alone = self.report_of(self.run_cli("--task", "pay-01-containers", arms=("builtin",), env={"FAKE_CLAUDE_BUILTIN": "Grep=/tmp/elsewhere.log"}))
        self.assertIs(alone["tasks"][0]["arms"]["builtin"]["runs"][0]["outside_sandbox"], True)
        text = json.dumps(report)
        self.assertNotIn("/etc/hostname", text)  # the report holds no paths, only the count

    def test_outside_calls_are_counted_once_per_call(self) -> None:
        state = eal.StreamState()
        state.tool_use_order = ["a", "b", "c"]
        state.tool_uses = {"a": "mcp__nesso__grep", "b": "Read", "c": "Read"}
        state.tool_inputs = {
            "a": {"pattern": "x", "files": ["/data/a.log", "/data/b.log"]},
            "b": {"file_path": "/etc/hostname"},
            "c": {"file_path": "app.log"},
        }
        self.assertEqual(eal.outside_call_count(state, pathlib.Path("/tmp/box")), 2)

    def test_outside_paths_index(self) -> None:
        box = pathlib.Path("/tmp/box")
        self.assertEqual(eal.outside_paths("mcp__nesso__search", {"query": "x", "index": "/data/other.nesso"}, box), ["/data/other.nesso"])
        self.assertEqual(eal.outside_paths("mcp__nesso__search", {"query": "x", "index": "app.nesso"}, box), [])

    def test_stage_files_checks_content_and_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            source = root / "src.log"
            source.write_bytes(b"aaaa\n")
            stage = eal.sandbox_stage(root, "d")
            stage.mkdir()
            log = stage / f"{eal.SANDBOX_STEM}.log"
            corpus = stage / eal.SANDBOX_CORPUS
            log.write_bytes(b"aaaa\n")
            corpus.write_bytes(b"x")
            self.assertEqual(eal.stage_files(root, "d", source), [log, corpus])
            source.write_bytes(b"bbbb\n")  # same size, different content
            with self.assertRaises(eal.UsageError):
                eal.stage_files(root, "d", source)
            source.write_bytes(b"aaaa\n")
            log.unlink()
            elsewhere = root / "elsewhere.log"
            elsewhere.write_bytes(b"aaaa\n")
            log.symlink_to(elsewhere)
            with self.assertRaises(eal.UsageError):
                eal.stage_files(root, "d", source)

    def test_outside_paths(self) -> None:
        box = pathlib.Path("/tmp/box")
        self.assertEqual(eal.outside_paths("Read", {"file_path": "/tmp/box/app.log"}, box), [])
        self.assertEqual(eal.outside_paths("Read", {"file_path": "app.log"}, box), [])
        self.assertEqual(eal.outside_paths("Read", {"file_path": "/tmp/box2/app.log"}, box), ["/tmp/box2/app.log"])
        self.assertEqual(eal.outside_paths("Read", {"file_path": "/tmp/box/../other"}, box), ["/tmp/box/../other"])
        self.assertEqual(eal.outside_paths("Read", {"file_path": "~/x"}, box), ["~/x"])
        self.assertEqual(eal.outside_paths("Grep", {"pattern": "/etc/passwd", "path": "/etc"}, box), ["/etc"])
        self.assertEqual(eal.outside_paths("Grep", {"pattern": "x", "path": "/tmp/box", "glob": "*.log"}, box), [])
        self.assertEqual(eal.outside_paths("Grep", {"pattern": "x", "glob": "../*.log"}, box), ["../*.log"])
        self.assertEqual(eal.outside_paths("Glob", {"pattern": "/**/labels*"}, box), ["/**/labels*"])
        self.assertEqual(eal.outside_paths("Glob", {"pattern": "**/*", "path": "/tmp/box"}, box), [])
        self.assertEqual(eal.outside_paths("Glob", {"pattern": "/tmp/box/*.log"}, box), [])
        self.assertEqual(eal.outside_paths("mcp__nesso__grep", {"query": "/etc", "files": ["/tmp/box/app.log", "/data/x.log"]}, box), ["/data/x.log"])
        self.assertEqual(eal.outside_paths("Read", None, box), [])
        self.assertEqual(eal.outside_paths("Read", {"file_path": 3}, box), [])

    def test_literal_paths_are_not_parsed_as_globs(self) -> None:
        for name in ("eval[1]-cwd", "eval*-cwd", "eval?-cwd", "eval{a,b}-cwd"):
            box = pathlib.Path("/tmp") / name / "box"
            log = f"{box}/app.log"
            self.assertEqual(eal.outside_paths("Read", {"file_path": log}, box), [], name)
            self.assertEqual(eal.outside_paths("Read", {"file_path": "app.log"}, box), [], name)
            self.assertEqual(eal.outside_paths("Grep", {"pattern": "x", "path": log}, box), [], name)
            self.assertEqual(eal.outside_paths("Glob", {"pattern": "*.log", "path": str(box)}, box), [], name)
            self.assertEqual(eal.outside_paths("mcp__nesso__grep", {"query": "x", "files": [log]}, box), [], name)
            self.assertEqual(eal.outside_paths("Read", {"file_path": "/etc/hostname"}, box), ["/etc/hostname"], name)
            self.assertEqual(eal.outside_paths("Read", {"file_path": f"{box}/../x"}, box), [f"{box}/../x"], name)
            self.assertEqual(eal.outside_paths("Read", {"file_path": "~/app.log"}, box), ["~/app.log"], name)
            # A literal path that merely starts like the sandbox is outside, glob characters or not.
            self.assertEqual(eal.outside_paths("Read", {"file_path": f"{box}2/app.log"}, box), [f"{box}2/app.log"], name)
        # Only glob arguments are cut at the first glob character: a glob spelling out a sandbox whose own name has a
        # glob character is reported as outside (conservative), while a glob after a plain sandbox path is inside.
        box = pathlib.Path("/tmp/eval[1]-cwd/box")
        self.assertEqual(eal.outside_paths("Glob", {"pattern": "/tmp/eval[1]-cwd/box/*.log"}, box), ["/tmp/eval[1]-cwd/box/*.log"])
        self.assertEqual(eal.outside_paths("Glob", {"pattern": "*.log"}, box), [])
        self.assertEqual(eal.outside_paths("Glob", {"pattern": "/tmp/box/*.log"}, pathlib.Path("/tmp/box")), [])

    def test_a_sandbox_with_a_glob_character_in_its_name_is_not_outside(self) -> None:
        temp = self.tmp / "eval[1]-tmp"
        temp.mkdir()
        report = self.report_of(self.run_three(env={"TMPDIR": str(temp), "FAKE_CLAUDE_BUILTIN": "Read"}))
        for arm in ("nesso-builtin", "builtin"):
            (run,) = report["tasks"][0]["arms"][arm]["runs"]
            self.assertIs(run["outside_sandbox"], False, arm)
            self.assertEqual(run["outside_sandbox_calls"], 0, arm)
        self.assertGreater(report["tasks"][0]["arms"]["builtin"]["runs"][0]["builtin_calls"], 1)

    def test_a_late_outside_call_is_audited_after_the_turn_budget(self) -> None:
        completed = self.run_cli(
            "--task", "pay-01-containers", "--max-turns", "1", "--transcripts", str(self.tmp / "tr"),
            mode="late_outside", arms=("nesso", "builtin", "nesso-builtin"),
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(completed.stdout)
        arms = report["tasks"][0]["arms"]
        for arm in ("builtin", "nesso-builtin"):
            (run,) = arms[arm]["runs"]
            self.assertEqual(run["stop"], "turn_budget", arm)
            self.assertIs(run["outside_sandbox"], True, arm)
            self.assertEqual(run["outside_sandbox_calls"], 1, arm)
            self.assertIs(run["outside_sandbox_audit_complete"], False, arm)
            self.assertEqual(run["tool_calls"], 0, arm)  # the turn budget counted only what the loop consumed
            self.assertEqual(report["summary"][arm]["outside_sandbox_audit_incomplete_runs"], 1, arm)
            transcript = (self.tmp / "tr" / f"pay-01-containers.{arm}.1.jsonl").read_text(encoding="utf-8")
            self.assertIn('"id": "m6"', transcript)  # the lines after the cut are in the transcript
            self.assertIn("/etc/hostname", transcript)
        (plain,) = arms["nesso"]["runs"]
        self.assertIsNone(plain["outside_sandbox"])
        self.assertIsNone(plain["outside_sandbox_audit_complete"])
        self.assertEqual(report["summary"]["nesso"]["outside_sandbox_audit_incomplete_runs"], 0)

    def test_a_late_outside_call_is_audited_after_the_timeout(self) -> None:
        completed = self.run_cli(
            "--task", "pay-01-containers", "--session-timeout", "2", mode="late_outside", arms=("builtin",),
        )
        self.assertEqual(completed.returncode, 1)
        (run,) = json.loads(completed.stdout)["tasks"][0]["arms"]["builtin"]["runs"]
        self.assertEqual(run["stop"], "timeout")
        self.assertIs(run["outside_sandbox"], True)
        self.assertIs(run["outside_sandbox_audit_complete"], False)

    def test_a_finished_session_has_a_complete_audit(self) -> None:
        report = self.report_of(self.run_three())
        arms = report["tasks"][0]["arms"]
        for arm in ("nesso-builtin", "builtin"):
            self.assertIs(arms[arm]["runs"][0]["outside_sandbox_audit_complete"], True, arm)
            self.assertEqual(report["summary"][arm]["outside_sandbox_audit_incomplete_runs"], 0, arm)
        self.assertIsNone(arms["nesso"]["runs"][0]["outside_sandbox_audit_complete"])

    def test_a_session_that_cannot_start_has_an_incomplete_audit(self) -> None:
        *_, audit, complete = eal.run_session(["/nonexistent/claude"], self.tmp, 5.0, 3)
        self.assertIs(complete, False)
        self.assertEqual(audit.tool_use_order, [])

    def test_a_fake_tool_call_outside_the_sandbox_is_flagged(self) -> None:
        state = eal.StreamState()
        box = pathlib.Path("/tmp/box")
        for number, arguments in enumerate(({"file_path": "/tmp/box/app.log"}, {"file_path": "/home/x/labels.json"})):
            state.feed({"type": "assistant", "message": {"id": f"m{number}", "content": [{"type": "tool_use", "id": f"t{number}", "name": "Read", "input": arguments}]}})
        record = eal.run_record("builtin", state, "end_turn", 1.0, set(), "app.log", 0, box)
        self.assertEqual((record["outside_sandbox"], record["outside_sandbox_calls"], record["builtin_calls"]), (True, 1, 2))
        other = eal.run_record("grep", state, "end_turn", 1.0, set(), "app.log", 0, box)
        self.assertIsNone(other["outside_sandbox"])

    def test_returned_lines_of_builtin_results(self) -> None:
        results = [("Grep", ["2:payment failed\n5:again"]), ("Read", ["     3\u2192line\n     4\u2192line"]), ("Glob", ["/x/app.log"])]
        self.assertEqual(eal.returned_lines("builtin", "app.log", results), {2, 3, 4, 5})
        both = results + [("mcp__nesso__grep", ["== /x/app.log\n9:x"])]
        self.assertEqual(eal.returned_lines("nesso-builtin", "app.log", both), {2, 3, 4, 5, 9})
        self.assertEqual(eal.returned_lines("nesso", "app.log", results), set())

    def test_unexpected_tools(self) -> None:
        run = self.report_of(self.run_cli("--task", "pay-01-containers", arms=("builtin",), mode="extra_tool"))["tasks"][0]["arms"]["builtin"]["runs"][0]
        self.assertEqual(run["unexpected_tools"], ["Bash"])

    def test_markdown_lists_the_fallback_table_only_for_builtin_arms(self) -> None:
        self.report_of(self.run_three("--markdown", str(self.tmp / "r.md"), env={"FAKE_CLAUDE_BUILTIN": "Read"}))
        markdown = (self.tmp / "r.md").read_text(encoding="utf-8")
        self.assertIn("fallback share by repeat", markdown)
        self.assertIn("| nesso-builtin | 1 | 1 | 1.0 | 1 | 1 | 0 |", markdown)
        self.assertIn("| builtin | 1 | n/a | n/a | 2 | 0 | 0 |", markdown)
        self.assertNotIn("| nesso | 1 | 1 | 1.0", markdown)
        self.report_of(self.run_cli("--markdown", str(self.tmp / "plain.md")))
        self.assertNotIn("fallback", (self.tmp / "plain.md").read_text(encoding="utf-8"))

    def test_build_corpora_covers_the_builtin_arms(self) -> None:
        self.report_of(self.run_cli("--task", "pay-01-containers", arms=("builtin",)))
        self.assertTrue((eal.sandbox_stage(self.data, "containers") / "app.nesso").is_file())
        self.assertFalse((self.data / "otel_demo_containers.nesso").exists())  # the nesso arms' corpus is not built for them

    def test_sandbox_corpus_build_seconds_are_reported(self) -> None:
        report = self.report_of(self.run_cli("--task", "pay-01-containers", arms=("builtin",)))
        built = report["index_build_seconds"]
        self.assertEqual(list(built), ["nesso-builtin"])
        self.assertEqual(set(built["nesso-builtin"]), {"containers"})
        self.assertGreaterEqual(built["nesso-builtin"]["containers"], 0)

    def test_builtin_rows_of_another_file_are_not_counted(self) -> None:
        rows = ["1:root:x:0:0", "2:daemon:x:1:1"]
        self.assertEqual(eal.result_lines("builtin", "app.log", "Read", rows, {"file_path": "/etc/hostname"}), set())
        self.assertEqual(eal.result_lines("builtin", "app.log", "Read", rows, {"file_path": "/tmp/box/app.log"}), {1, 2})
        self.assertEqual(eal.result_lines("builtin", "app.log", "Grep", rows, {"pattern": "x"}), {1, 2})
        self.assertEqual(eal.result_lines("builtin", "app.log", "Grep", rows, {"pattern": "x", "path": "app.nesso"}), set())

    def test_the_default_arms_are_unchanged(self) -> None:
        self.assertEqual(eal.DEFAULT_ARMS, ("nesso", "grep"))
        self.assertEqual(eal.ARMS[-2:], ("nesso-builtin", "builtin"))
        self.assertEqual(eal.allowed_tools("builtin"), ["Read", "Grep", "Glob"])
        self.assertIsNone(eal.mcp_config("builtin", None, None, pathlib.Path("/d.log")))

    def test_the_docs_describe_the_arms_and_their_limits(self) -> None:
        text = EVAL_DOC.read_text(encoding="utf-8")
        body = text[text.index("### Agent benchmark with a language model") :]
        for needle in ("nesso-builtin", "`builtin`", "outside_sandbox", "fell_back", "fallback share", "not comparable", "`Read`, `Grep`, and `Glob`"):
            self.assertTrue(needle in body, needle)


class HardTasks(unittest.TestCase):
    """The hard task set (test/eval/hard) runs through the same script: every dev task finds its query."""

    def test_every_hard_task_has_a_query_and_a_prompt(self) -> None:
        hard = ROOT / "test" / "eval" / "hard"
        faults = json.loads((hard / "faults.json").read_text(encoding="utf-8"))["faults"]
        tasks, _ = eal.eat.collect_tasks([hard / "tasks" / "hard_tasks.jsonl"], {item["id"] for item in faults})
        queries = {query["id"]: query for query in eal.eat.read_queries(hard / "queries" / "hard.jsonl")}
        self.assertEqual(len(tasks), 34)
        dev = [task for task in tasks if task["split"] == "dev"]
        self.assertEqual(len(dev), 28)
        for task in tasks:
            text = eal.query_for_task(task, queries)
            self.assertEqual(text, queries[task["id"].rsplit("-", 1)[0].replace("-", "_")]["query"])
        bgl = next(task for task in dev if task["dataset"] == "bgl")
        prompt = eal.prompt_for("nesso-overview", "q", pathlib.Path("/x/BGL.log"), "bgl", pathlib.Path("/x/bgl.nesso"))
        self.assertIn("Each line is a log line.", prompt)
        self.assertNotIn("json_field", prompt)
        self.assertIn("/x/bgl.nesso", prompt)
        self.assertTrue(bgl["id"].endswith("-bgl"))


class LongLogTasks(unittest.TestCase):
    """The long-log task set (test/eval/long-log) runs through the same script as the hard set."""

    def test_every_long_log_task_has_a_query_a_corpus_and_a_prompt(self) -> None:
        long_log = ROOT / "test" / "eval" / "long-log"
        faults = json.loads((long_log / "faults.json").read_text(encoding="utf-8"))["faults"]
        tasks, _ = eal.eat.collect_tasks([long_log / "tasks" / "long_log_tasks.jsonl"], {item["id"] for item in faults})
        queries = {query["id"]: query for query in eal.eat.read_queries(long_log / "queries" / "long_log.jsonl")}
        self.assertEqual({task["split"] for task in tasks}, {"dev"})
        for task in tasks:
            self.assertEqual(task["dataset"], "bgl1m")
            self.assertEqual(eal.query_for_task(task, queries), queries[task["id"].rsplit("-", 1)[0].replace("-", "_")]["query"])
            self.assertEqual(task["steps"][0]["index"], eal.eat.CORPUS_NAMES["bgl1m"])
        prompt = eal.prompt_for("nesso", "q", pathlib.Path("/x/BGL.log"), "bgl1m", pathlib.Path("/x/" + eal.eat.CORPUS_NAMES["bgl1m"]))
        self.assertIn("Each line is a log line.", prompt)
        self.assertNotIn("json_field", prompt)
        self.assertEqual(eal.xe.INDEX_NAMES["bgl1m"], "nesso-eval-bgl1m")


class NotInCi(unittest.TestCase):
    def test_never_wired_into_the_test_runner_or_a_workflow(self) -> None:
        runner = (ROOT / "scripts" / "test").read_text(encoding="utf-8")
        self.assertNotIn("eval-agent-llm", runner)
        self.assertNotIn("xerj_mcp_server", runner)
        for path in sorted((ROOT / ".github").rglob("*")) if (ROOT / ".github").exists() else []:
            if path.is_file():
                text = path.read_text(encoding="utf-8", errors="replace")
                self.assertNotIn("eval-agent-llm", text, path)
                self.assertNotIn("grep_mcp_server", text, path)
                self.assertNotIn("xerj_mcp_server", text, path)
                self.assertNotIn("xerj_eval", text, path)

    def test_docs_place_the_section_after_agent_tasks(self) -> None:
        text = EVAL_DOC.read_text(encoding="utf-8")
        agent = text.index("### Agent tasks")
        section = text.index("### Agent benchmark with a language model")
        self.assertLess(agent, section)
        self.assertEqual(len(re.findall(r"^### ", text[agent + 1 : section], re.M)), 0)
        body = text[section:]
        self.assertIn("--i-know-this-calls-a-model", body)
        self.assertIn("vary from run to run", body)
        self.assertIn("Claude Code", body)
        self.assertIn("--repeats", body)
        self.assertIn("schema_version` stays 1", body)
        self.assertIn("scripts/eval-agent-llm", METHOD_DOC.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
