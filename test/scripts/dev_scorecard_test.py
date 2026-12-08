import contextlib
import importlib.machinery
import importlib.util
import io
import json
import pathlib
import re
import shutil
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev-scorecard"
GATE = "--i-know-this-calls-a-model"


def load_script():
    loader = importlib.machinery.SourceFileLoader("dev_scorecard", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


ds = load_script()


def value_after(argv, flag):
    return argv[argv.index(flag) + 1]


class Fakes:
    """Replaces every function that would start a process, read the machine, or download something."""

    def __init__(self, test: unittest.TestCase, tmp: pathlib.Path) -> None:
        self.calls: list[list[str]] = []
        self.usage_limit = False
        self.tasks_extra = 0
        self.tmp = tmp
        for name, fake in (
            ("run_child", self.run_child),
            ("tool_version", lambda argv, env=None: "fake 1.0"),
            ("collect_machine", self.machine),
            ("identity", self.identity),
            ("install_competitors", lambda names, env: None),
            ("missing_inputs", lambda phase, claude, env: []),
            ("corpora_current", lambda stamp: {name: True for name in ds.SETS}),
        ):
            original = getattr(ds, name)
            setattr(ds, name, fake)
            test.addCleanup(setattr, ds, name, original)
        original_root = ds.BUILD_ROOT
        ds.BUILD_ROOT = tmp / "build"
        test.addCleanup(setattr, ds, "BUILD_ROOT", original_root)

    @staticmethod
    def machine(out, dev):
        return {"nessoBenchCommit": "0123abc", "nessoBenchDirty": False, "wsl": False, "loadAverage1m": 0.1, "startedAt": "now"}

    def identity(self, binary, model_dir):
        return {
            "nessoBinary": str(binary),
            "nessoBinarySha256": "aa" * 32,
            "nessoVersionOutput": "0.0.0+gtest",
            "nessoModel": {"dir": model_dir.name, "model_onnx_sha256": "bb" * 32},
        }

    def run_child(self, argv, env, cwd, log_path, timeout_seconds):
        self.calls.append(list(argv))
        assert env["PYTHONHASHSEED"] == "0"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text("fake\n", encoding="utf-8")
        script = pathlib.Path(argv[1]).name
        if script == "scorecard":
            out = pathlib.Path(value_after(argv, "--out"))
            (out / "raw" / "2k").mkdir(parents=True, exist_ok=True)
            (out / "raw" / "2k" / "nesso.json").write_text(json.dumps({"datasets": [{"dataset": "hdfs-2k", "query_count": 3}]}), encoding="utf-8")
            (out / "status.json").write_text(json.dumps({"runs": []}), encoding="utf-8")
            return 0, False
        out = pathlib.Path(value_after(argv, "--out"))
        out.parent.mkdir(parents=True, exist_ok=True)
        if script == "eval-retrieval":
            out.write_text(json.dumps({"datasets": [{"dataset": "otel-demo-otlp", "query_count": 2}]}), encoding="utf-8")
        elif script == "engine-checks":
            out.mkdir(parents=True, exist_ok=True)
            report = {"dataset": {"id": "hdfs-2k", "split": "dev", "queries_used": 5}, "development_only": True}
            (out / "engine-checks.json").write_text(json.dumps(report), encoding="utf-8")
        else:
            set_name = out.name.split(".")[0]
            count = ds.dev_task_count(set_name) + self.tasks_extra
            report = {"split": "dev", "tasks": [{"id": f"t{i}", "split": "dev"} for i in range(count)]}
            out.write_text(json.dumps(report), encoding="utf-8")
            pathlib.Path(value_after(argv, "--markdown")).write_text("table\n", encoding="utf-8")
            if "--transcripts" in argv and self.usage_limit:
                directory = pathlib.Path(value_after(argv, "--transcripts"))
                directory.mkdir(parents=True, exist_ok=True)
                event = {"type": "result", "is_error": True, "result": "Claude usage limit reached"}
                (directory / "t1.nesso.1.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")
        return 0, False


class RunnerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="dev-scorecard-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.fakes = Fakes(self, self.tmp)
        self.binary = self.tmp / "bin" / "nesso"
        self.binary.parent.mkdir()
        self.binary.write_text("#!/bin/sh\necho 0.0.0+gtest\n", encoding="utf-8")
        self.binary.chmod(0o755)
        self.models = self.tmp / "models"
        self.models.mkdir()
        (self.models / "model.onnx").write_bytes(b"x")
        self.claude = self.tmp / "claude"
        self.claude.write_text("#!/bin/sh\n", encoding="utf-8")
        self.out = self.tmp / "results" / "build-a"

    def args(self, *extra, out=None):
        return [
            "--nesso-binary", str(self.binary), "--nesso-model-dir", str(self.models),
            "--out", str(out or self.out), "--claude", str(self.claude), *extra,
        ]

    def run_main(self, *extra, out=None):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = ds.main(self.args(*extra, out=out))
        return code, stderr.getvalue()

    def status(self, out=None):
        data = json.loads(((out or self.out) / "status.json").read_text(encoding="utf-8"))
        return {entry["name"]: entry for entry in data["phases"]}


class DryRunTest(RunnerTest):
    def test_dry_run_lists_every_phase_and_touches_nothing(self) -> None:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(ds.main(self.args("--dry-run")), 0)
        lines = stdout.getvalue().splitlines()
        names = [line.split(":", 1)[0] for line in lines]
        self.assertEqual(names[:3], ["retrieval", "retrieval-otel-demo", "engine-checks"])
        for name in (
            "agent-tasks.standard", "agent-tasks.hard", "agent-tasks.long-log",
            "agent-llm.standard.sonnet.mcp", "agent-llm.hard.sonnet.mcp", "agent-llm.long-log.sonnet.mcp",
            "agent-llm.hard.opus.mcp", "agent-llm.standard.sonnet.builtin", "agent-llm.hard.sonnet.builtin",
        ):
            self.assertIn(name, names)
        self.assertNotIn("agent-llm.long-log.sonnet.builtin", names)
        self.assertNotIn("agent-llm.standard.opus.mcp", names)
        self.assertEqual(self.fakes.calls, [])
        self.assertFalse(self.out.exists())
        body = stdout.getvalue()
        self.assertNotIn("--split test", body)
        self.assertNotIn("--split all", body)
        self.assertNotIn(GATE, body)
        by_name = dict(zip(names, lines, strict=True))
        self.assertIn("scripts/scorecard --split dev", by_name["retrieval"])
        self.assertIn("--suites 2k,formats,json,bundle,bgl-needle-100k,bgl-needle-1m", by_name["retrieval"])
        self.assertIn("--groups nesso,ripgrep,xerj", by_name["retrieval"])
        self.assertNotIn("--dev", by_name["retrieval"].split())
        self.assertIn("--dataset all-otel-demo --split dev", by_name["retrieval-otel-demo"])
        self.assertIn("--split dev", by_name["engine-checks"])
        for name, line in by_name.items():
            if name.startswith("agent-"):
                self.assertIn("--split dev", line)
        self.assertIn("skipped: no model flag", by_name["agent-llm.hard.opus.mcp"])
        self.assertIn("--repeat 3 --arm nesso --arm grep --arm xerj", by_name["agent-llm.hard.sonnet.mcp"])
        self.assertIn("--repeat 1 --arm nesso --arm grep --tasks", by_name["agent-llm.hard.opus.mcp"])
        self.assertIn("--arm nesso-builtin --arm builtin", by_name["agent-llm.hard.sonnet.builtin"])

    def test_dry_run_with_the_model_flag_and_dev_passthrough(self) -> None:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            ds.main(self.args("--dry-run", GATE, "--dev"))
        lines = {line.split(":", 1)[0]: line for line in stdout.getvalue().splitlines()}
        self.assertIn(f"{GATE} --claude", lines["agent-llm.standard.sonnet.mcp"])
        self.assertNotIn("skipped", lines["agent-llm.standard.sonnet.mcp"])
        self.assertIn("--dev", lines["retrieval"].split())

    def test_no_other_split_is_accepted(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ds.main(self.args("--dry-run", "--split", "test"))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ds.main(self.args("--dry-run", "--split", "all"))


class RunTest(RunnerTest):
    def test_model_phases_are_skipped_without_the_flag(self) -> None:
        code, _ = self.run_main()
        self.assertEqual(code, 0)
        status = self.status()
        for name, entry in status.items():
            if name.startswith("agent-llm"):
                self.assertEqual(entry["outcome"], "skipped")
                self.assertEqual(entry["reason"], "skipped (no model flag)")
            else:
                self.assertEqual(entry["outcome"], "ok", name)
        self.assertFalse(any("eval-agent-llm" in call[1] for call in self.fakes.calls))
        self.assertTrue((self.out / "agent-tasks" / "standard.json").is_file())

    def test_model_phases_run_with_the_flag_and_forward_it(self) -> None:
        code, _ = self.run_main(GATE)
        self.assertEqual(code, 0)
        llm = [call for call in self.fakes.calls if call[1].endswith("eval-agent-llm")]
        self.assertEqual(len(llm), 6)
        for call in llm:
            self.assertIn(GATE, call)
            self.assertEqual(value_after(call, "--split"), "dev")
        for name in ("agent-llm/standard.sonnet.mcp.json", "agent-llm/hard.opus.mcp.json", "agent-llm/hard.sonnet.builtin.md"):
            self.assertTrue((self.out / name).is_file(), name)

    def test_no_model_and_phase_selection(self) -> None:
        self.run_main("--no-model")
        self.assertFalse(any(call[1].endswith("eval-agent-llm") for call in self.fakes.calls))
        self.fakes.calls.clear()
        out = self.tmp / "other"
        self.run_main("--phases", "engine-checks,agent-tasks.hard", out=out)
        self.assertEqual([pathlib.Path(call[1]).name for call in self.fakes.calls], ["engine-checks", "eval-agent-tasks"])
        self.assertEqual(self.status(out)["retrieval"]["reason"], "not selected")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ds.main(self.args("--no-model", GATE))

    def test_resume_skips_an_ok_phase_and_redo_reruns_it(self) -> None:
        self.run_main()
        first = len(self.fakes.calls)
        self.assertGreater(first, 0)
        self.run_main()
        self.assertEqual(len(self.fakes.calls), first)
        self.run_main("--redo", "agent-tasks.hard,engine-checks")
        self.assertEqual([pathlib.Path(call[1]).name for call in self.fakes.calls[first:]], ["engine-checks", "eval-agent-tasks"])
        (self.out / "agent-tasks" / "standard.json").unlink()
        before = len(self.fakes.calls)
        self.run_main()
        self.assertEqual(len(self.fakes.calls) - before, 1)

    def test_a_different_nesso_binary_is_refused_in_the_same_folder(self) -> None:
        self.run_main()
        self.fakes.identity = lambda binary, model_dir: {"nessoBinarySha256": "cc" * 32}
        original = ds.identity
        ds.identity = self.fakes.identity
        self.addCleanup(setattr, ds, "identity", original)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ds.main(self.args())

    def test_usage_limit_is_not_ok_and_is_rerun(self) -> None:
        self.fakes.usage_limit = True
        code, _ = self.run_main(GATE, "--phases", "agent-llm.hard.opus.mcp")
        self.assertEqual(code, 1)
        entry = self.status()["agent-llm.hard.opus.mcp"]
        self.assertEqual(entry["outcome"], "usage_limit")
        self.assertEqual(entry["usage_limit_sessions"], 1)
        self.assertEqual(json.loads((self.out / "report.json").read_text(encoding="utf-8"))["usage_limit_sessions"], 1)
        self.fakes.usage_limit = False
        self.fakes.calls.clear()
        code, _ = self.run_main(GATE, "--phases", "agent-llm.hard.opus.mcp")
        self.assertEqual(code, 0)
        self.assertEqual(len(self.fakes.calls), 1)
        entry = self.status()["agent-llm.hard.opus.mcp"]
        self.assertEqual(entry["outcome"], "ok")
        self.assertEqual(entry["usage_limit_sessions"], 1)

    def test_a_missing_input_fails_the_phase_with_the_command(self) -> None:
        def missing(phase, claude, env):
            return [f"missing x; prepare it with: {phase.name} prep"] if phase.name == "engine-checks" else []

        original = ds.missing_inputs
        ds.missing_inputs = missing
        self.addCleanup(setattr, ds, "missing_inputs", original)
        code, _ = self.run_main()
        self.assertEqual(code, 1)
        entry = self.status()["engine-checks"]
        self.assertEqual(entry["outcome"], "failed")
        self.assertIn("prepare it with", entry["reason"])
        self.assertEqual(self.status()["agent-tasks.hard"]["outcome"], "ok")

    def test_report_is_deterministic_and_has_no_paths_or_timestamps(self) -> None:
        self.run_main(GATE)
        self.run_main(GATE, out=self.tmp / "results" / "build-b")
        text_a = (self.out / "report.json").read_text(encoding="utf-8")
        text_b = (self.tmp / "results" / "build-b" / "report.json").read_text(encoding="utf-8")
        self.assertEqual(text_a, text_b)
        report = json.loads(text_a)
        self.assertEqual(text_a, json.dumps(report, indent=2, sort_keys=True) + "\n")
        self.assertEqual(report["schema_version"], 1)
        self.assertTrue(report["development_only"])
        self.assertEqual(report["settings"]["pythonhashseed"], "0")
        self.assertIn("no seed or temperature", report["settings"]["model_sampling"])
        self.assertEqual(report["nesso"]["version_output"], "0.0.0+gtest")
        self.assertEqual(report["nesso_bench"]["commit"], "0123abc")
        self.assertTrue(report["devSplitGuard"]["ok"])
        for forbidden in (str(self.tmp), str(ROOT)):
            self.assertNotIn(forbidden, text_a)
        self.assertIsNone(re.search(r"\d{4}-\d\d-\d\dT", text_a))
        for name in ("status.json", "machine.json"):
            text = (self.out / name).read_text(encoding="utf-8")
            self.assertTrue(json.loads(text)["development_only"])
            self.assertNotIn(str(self.tmp), text, name)
        for entry in self.status().values():
            for token in entry["argv"]:
                self.assertFalse(token.startswith("/"), token)
        phases = {phase["name"]: phase for phase in report["phases"]}
        self.assertEqual(phases["agent-tasks.hard"]["sub_reports"], ["agent-tasks/hard.json", "agent-tasks/hard.md"])


class GuardTest(RunnerTest):
    def write(self, relative: str, report: object) -> None:
        path = self.out / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report), encoding="utf-8")

    def test_clean_folder_has_no_findings(self) -> None:
        self.write("retrieval/raw/2k/nesso.json", {"datasets": [{"dataset": "hdfs-2k", "query_count": 3}], "rows": [{"id": "a"}]})
        self.write("agent-llm/hard.sonnet.mcp.json", {"split": "dev", "tasks": [{"split": "dev"}]})
        self.write("engine-checks/engine-checks.json", {"dataset": {"id": "hdfs-2k", "split": "dev", "queries_used": 3}})
        self.assertEqual(ds.check_folder(self.out), {})

    def test_a_test_row_in_a_retrieval_report(self) -> None:
        self.write("retrieval/raw/2k/nesso.json", {"queries": [{"id": "q1"}, {"id": "q2", "split": "test"}]})
        findings = ds.check_folder(self.out)
        self.assertEqual(list(findings), ["retrieval/raw/2k/nesso.json"])
        self.assertIn("test", findings["retrieval/raw/2k/nesso.json"][0])

    def test_too_many_retrieval_queries(self) -> None:
        self.write("retrieval-otel-demo/report.json", {"datasets": [{"dataset": "otel-demo-otlp", "query_count": 10_000}]})
        self.assertIn("retrieval-otel-demo/report.json", ds.check_folder(self.out))

    def test_a_test_split_in_an_agent_report(self) -> None:
        self.write("agent-llm/hard.sonnet.mcp.json", {"split": "test", "tasks": [{"split": "test"}]})
        findings = ds.check_folder(self.out)
        self.assertEqual(list(findings), ["agent-llm/hard.sonnet.mcp.json"])
        self.assertEqual(len(findings["agent-llm/hard.sonnet.mcp.json"]), 2)

    def test_a_test_task_inside_a_dev_agent_report(self) -> None:
        self.write("agent-tasks/hard.json", {"split": "dev", "tasks": [{"split": "dev"}, {"split": "test"}]})
        self.assertIn("agent-tasks/hard.json", ds.check_folder(self.out))

    def test_too_high_a_task_count(self) -> None:
        limit = ds.dev_task_count("hard")
        self.assertGreater(limit, 0)
        self.write("agent-llm/hard.sonnet.mcp.json", {"split": "dev", "tasks": [{"split": "dev"}] * (limit + 1)})
        findings = ds.check_folder(self.out)
        self.assertIn("agent-llm/hard.sonnet.mcp.json", findings)
        self.assertIn("dev tasks", findings["agent-llm/hard.sonnet.mcp.json"][0])
        self.write("agent-llm/hard.sonnet.mcp.json", {"split": "dev", "tasks": [{"split": "dev"}] * limit})
        self.assertEqual(ds.check_folder(self.out), {})

    def test_agent_report_without_a_split_and_engine_checks(self) -> None:
        self.write("agent-tasks/standard.json", {"tasks": []})
        self.write("engine-checks/engine-checks.json", {"dataset": {"id": "hdfs-2k", "split": "test"}})
        self.assertEqual(sorted(ds.check_folder(self.out)), ["agent-tasks/standard.json", "engine-checks/engine-checks.json"])

    def test_run_exits_1_and_records_the_guard(self) -> None:
        self.fakes.tasks_extra = 1
        code, stderr = self.run_main("--phases", "agent-tasks.hard")
        self.assertEqual(code, 1)
        self.assertIn("dev-split guard: agent-tasks/hard.json", stderr)
        guard = json.loads((self.out / "status.json").read_text(encoding="utf-8"))["devSplitGuard"]
        self.assertFalse(guard["ok"])
        report = json.loads((self.out / "report.json").read_text(encoding="utf-8"))
        self.assertIn("agent-tasks/hard.json", report["devSplitGuard"]["findings"])

    def test_check_dev_split_mode(self) -> None:
        self.write("agent-llm/standard.sonnet.mcp.json", {"split": "test", "tasks": []})
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.assertEqual(ds.main(["--check-dev-split", str(self.out)]), 1)
        self.assertIn("agent-llm/standard.sonnet.mcp.json", stderr.getvalue())
        clean = self.tmp / "clean"
        clean.mkdir()
        self.assertEqual(ds.main(["--check-dev-split", str(clean)]), 0)


class UsageLimitTest(unittest.TestCase):
    def test_detects_only_usage_limit_stops(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            directory = pathlib.Path(raw)
            lines = {
                "a": {"type": "result", "is_error": True, "result": "You've hit your limit"},
                "b": {"type": "result", "is_error": True, "result": "some other error"},
                "c": {"type": "result", "is_error": False, "result": "usage limit mentioned in an answer"},
                "d": {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected"}},
                "e": {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}},
            }
            for name, event in lines.items():
                (directory / f"{name}.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")
            self.assertEqual(ds.usage_limit_sessions(directory), 2)
            self.assertEqual(ds.usage_limit_sessions(directory / "missing"), 0)


class DocsTest(unittest.TestCase):
    def test_the_documented_layout_names_every_output(self) -> None:
        method = (ROOT / "docs" / "method.md").read_text(encoding="utf-8")
        doc = ds.__doc__
        for name in ("report.json", "machine.json", "status.json", "retrieval-otel-demo/report.json", "engine-checks/engine-checks.json",
                     "agent-tasks/<set>.json", "agent-llm/<set>.<model>.<group>.json"):
            self.assertIn(name, doc)
            self.assertIn(name, method)

    def test_script_is_public_hygiene_clean(self) -> None:
        text = SCRIPT.read_text(encoding="utf-8").lower()
        self.assertNotIn("winner", text)


if __name__ == "__main__":
    unittest.main()
