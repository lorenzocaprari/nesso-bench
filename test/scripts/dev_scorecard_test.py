import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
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
REAL_MISSING_INPUTS = ds.missing_inputs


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

    def test_builtin_phases_keep_build_corpora_when_the_corpora_are_current(self) -> None:
        # corpora_current says every set was built by this binary, so only the built-in phases keep the flag:
        # their sandbox copies are written by nothing else.
        self.run_main(GATE)
        llm = [call for call in self.fakes.calls if call[1].endswith("eval-agent-llm")]
        builtin = [call for call in llm if "builtin" in call]
        self.assertTrue(builtin)
        for call in builtin:
            self.assertIn("--build-corpora", call)
        for call in llm:
            if "builtin" not in call:
                self.assertNotIn("--build-corpora", call)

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


LEAN_LLM = ["agent-llm.standard.sonnet.mcp", "agent-llm.hard.sonnet.mcp", "agent-llm.standard.sonnet.builtin"]
DROPPED_BY_LEAN = ["agent-llm.long-log.sonnet.mcp", "agent-llm.hard.opus.mcp", "agent-llm.hard.sonnet.builtin"]


def llm_names(calls):
    return [pathlib.Path(value_after(call, "--out")).stem for call in calls if call[1].endswith("eval-agent-llm")]


class ProfileTest(RunnerTest):
    def dry(self, *extra):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(ds.main(self.args("--dry-run", *extra)), 0)
        return stdout.getvalue().splitlines()

    def test_lean_plan_has_exactly_the_lean_model_phases(self) -> None:
        lines = {line.split(":", 1)[0]: line for line in self.dry("--profile", "lean")}
        model = [name for name in lines if name.startswith("agent-llm.")]
        self.assertEqual(model, LEAN_LLM)
        for name in LEAN_LLM[:2]:
            self.assertIn("--model sonnet --split dev --repeat 1 --arm nesso --arm grep --arm xerj --tasks", lines[name])
        self.assertIn("--repeat 1 --arm nesso-builtin --arm builtin --tasks test/eval/otel-demo", lines[LEAN_LLM[2]])
        self.assertNotIn("opus", " ".join(lines[name] for name in model))
        self.assertFalse(any("long-log" in name for name in model))
        for name in ("retrieval", "retrieval-otel-demo", "engine-checks", "agent-tasks.standard", "agent-tasks.hard", "agent-tasks.long-log"):
            self.assertIn(name, lines)

    def test_no_model_phase_is_different_between_profiles(self) -> None:
        full = {line.split(":", 1)[0]: line for line in self.dry("--profile", "full")}
        default = {line.split(":", 1)[0]: line for line in self.dry()}
        lean = {line.split(":", 1)[0]: line for line in self.dry("--profile", "lean")}
        self.assertEqual(full, default)
        for name, line in lean.items():
            if not name.startswith(("agent-llm.", "total")):
                self.assertEqual(line, full[name])
        for name in LEAN_LLM:
            self.assertNotEqual(lean[name], full[name])
        self.assertEqual(lean["agent-llm.hard.sonnet.mcp"].replace("--repeat 1", "--repeat 3").replace("[sessions 84]", "[sessions 252]"),
                         full["agent-llm.hard.sonnet.mcp"])

    def test_lean_refuses_options_that_shape_the_model_phases(self) -> None:
        for flag, value in (("--sets", "standard"), ("--repeats", "2"), ("--opus-repeats", "1"), ("--opus-sets", "hard"),
                            ("--fallback-sets", "standard"), ("--mcp-arms", "nesso"), ("--opus-arms", "nesso"),
                            ("--fallback-arms", "builtin")):
            with self.subTest(flag=flag), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    ds.main(self.args("--dry-run", "--profile", "lean", flag, value))
                self.assertIn(flag, str(caught.exception))
                self.assertIn("lean", str(caught.exception))
            self.dry("--profile", "full", flag, value)  # full still takes them

    def test_dry_run_session_counts_and_totals(self) -> None:
        std, hard, long_log = (ds.dev_task_count(name) for name in ("standard", "hard", "long-log"))
        lines = self.dry()
        by_name = {line.split(":", 1)[0]: line for line in lines}
        self.assertIn(f"[sessions {std * 9}]", by_name["agent-llm.standard.sonnet.mcp"])
        self.assertIn(f"[sessions {hard * 9}]", by_name["agent-llm.hard.sonnet.mcp"])
        self.assertIn(f"[sessions {long_log * 9}]", by_name["agent-llm.long-log.sonnet.mcp"])
        self.assertIn(f"[sessions {hard * 2}]", by_name["agent-llm.hard.opus.mcp"])
        self.assertIn(f"[sessions {std * 6}]", by_name["agent-llm.standard.sonnet.builtin"])
        self.assertIn(f"[sessions {hard * 6}]", by_name["agent-llm.hard.sonnet.builtin"])
        self.assertIn("[sessions 0]", by_name["agent-tasks.hard"])
        full_total = (std + hard + long_log) * 9 + hard * 2 + (std + hard) * 6
        self.assertEqual(lines[-2], f"total language-model sessions, whole plan (full profile): {full_total}")
        self.assertTrue(lines[-1].startswith(f"total language-model sessions, selected phases: {full_total}"))
        lean = self.dry("--profile", "lean", GATE)
        lean_total = (std + hard) * 3 + std * 2
        self.assertEqual(lean[-2], f"total language-model sessions, whole plan (lean profile): {lean_total}")
        self.assertEqual(lean[-1], f"total language-model sessions, selected phases: {lean_total}")
        self.assertEqual(self.dry("--profile", "lean", "--no-model")[-1], "total language-model sessions, selected phases: 0")
        picked = self.dry("--profile", "lean", GATE, "--phases", "agent-llm.hard.sonnet.mcp,engine-checks")
        self.assertEqual(picked[-2].rsplit(" ", 1)[1], str(lean_total))
        self.assertEqual(picked[-1], f"total language-model sessions, selected phases: {hard * 3}")
        self.assertEqual(self.fakes.calls, [])
        self.assertFalse(self.out.exists())

    def test_profile_is_recorded_in_report_and_status(self) -> None:
        self.run_main("--profile", "lean", GATE)
        report = json.loads((self.out / "report.json").read_text(encoding="utf-8"))
        status = json.loads((self.out / "status.json").read_text(encoding="utf-8"))
        expected = {
            "fallback": {"arms": ["nesso-builtin", "builtin"], "repeats": 1, "sets": ["standard"]},
            "opus": {"arms": [], "repeats": 0, "sets": []},
            "sonnet": {"arms": ["nesso", "grep", "xerj"], "repeats": 1, "sets": ["standard", "hard"]},
        }
        for data in (report, status):
            self.assertEqual(data["profile"], "lean")
            self.assertEqual(data["model_phases"], expected)
        self.assertEqual(sorted(name for name in self.status() if name.startswith("agent-llm.")), sorted(LEAN_LLM))
        self.assertEqual(llm_names(self.fakes.calls), ["standard.sonnet.mcp", "hard.sonnet.mcp", "standard.sonnet.builtin"])
        full = self.tmp / "results" / "full"
        self.run_main(GATE, out=full)
        report = json.loads((full / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["profile"], "full")
        self.assertEqual(report["model_phases"]["sonnet"], {"arms": ["nesso", "grep", "xerj"], "repeats": 3, "sets": ["standard", "hard", "long-log"]})
        self.assertEqual(report["model_phases"]["opus"], {"arms": ["nesso", "grep"], "repeats": 1, "sets": ["hard"]})
        self.assertEqual(report["model_phases"]["fallback"]["sets"], ["standard", "hard"])
        text = (self.out / "report.json").read_text(encoding="utf-8")
        self.assertEqual(text, json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n")
        self.assertNotIn(str(self.tmp), text)

    def test_full_to_lean_reruns_changed_phases_and_marks_the_dropped_ones(self) -> None:
        self.run_main(GATE)
        self.fakes.calls.clear()
        code, _ = self.run_main("--profile", "lean", GATE)
        self.assertEqual(code, 0)
        self.assertEqual(sorted(llm_names(self.fakes.calls)), sorted(name.removeprefix("agent-llm.") for name in LEAN_LLM))
        self.assertEqual(len(self.fakes.calls), 3)  # no-model phases are reused
        status = self.status()
        for name in DROPPED_BY_LEAN:
            self.assertEqual(status[name]["outcome"], "not in profile", name)
            self.assertIn("lean", status[name]["reason"])
            self.assertTrue((self.out / "agent-llm" / (name.removeprefix("agent-llm.") + ".json")).is_file())
        for name in LEAN_LLM:
            self.assertEqual(status[name]["outcome"], "ok")
            self.assertIn("1", value_after(status[name]["argv"], "--repeat"))
        report = {item["name"]: item for item in json.loads((self.out / "report.json").read_text(encoding="utf-8"))["phases"]}
        for name in DROPPED_BY_LEAN:
            self.assertEqual(report[name]["outcome"], "not in profile")
        self.assertEqual(self.run_main("--profile", "lean", GATE)[0], 0)  # not-in-profile phases are not failures
        self.fakes.calls.clear()
        self.run_main("--profile", "lean", GATE)
        self.assertEqual(self.fakes.calls, [])

    def test_lean_to_full_runs_the_restored_phases(self) -> None:
        self.run_main("--profile", "lean", GATE)
        self.fakes.calls.clear()
        self.run_main(GATE)  # the three dropped phases are new, the three lean ones differ by --repeat
        self.assertEqual(sorted(llm_names(self.fakes.calls)), sorted(name.removeprefix("agent-llm.") for name in (*DROPPED_BY_LEAN, *LEAN_LLM)))
        self.run_main("--profile", "lean", GATE)  # full -> lean: dropped phases are marked, lean ones rerun
        self.assertEqual(self.status()["agent-llm.hard.opus.mcp"]["outcome"], "not in profile")
        self.fakes.calls.clear()
        code, _ = self.run_main(GATE)  # lean -> full: marked phases are not reused although their files exist
        self.assertEqual(code, 0)
        self.assertEqual(sorted(llm_names(self.fakes.calls)), sorted(name.removeprefix("agent-llm.") for name in (*DROPPED_BY_LEAN, *LEAN_LLM)))
        status = self.status()
        for name in (*DROPPED_BY_LEAN, *LEAN_LLM):
            self.assertEqual(status[name]["outcome"], "ok", name)
        self.assertEqual(value_after(status["agent-llm.hard.sonnet.mcp"]["argv"], "--repeat"), "3")
        self.assertEqual(json.loads((self.out / "status.json").read_text(encoding="utf-8"))["profile"], "full")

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


class LoudFailureTest(RunnerTest):
    def test_the_hard_set_requires_only_the_datasets_its_tasks_use(self) -> None:
        self.assertEqual(ds.SETS["hard"]["datasets"], ("otlp", "bgl"))
        self.assertEqual(ds.SETS["standard"]["datasets"], ("otlp", "containers"))


    """GNU time preflight, the retrieval outcome when scorecard runs fail, and nessoSource."""

    def phase(self, name: str):
        cfg = ds.Config(
            out=self.out, binary=str(self.binary), model_dir=str(self.models), sets=["standard"],
            suites=list(ds.RETRIEVAL_SUITES), dev=False, gate=False, claude=None, xerj_bin=None,
            container_image=None, memory_max=None, retrieval_repeat=None, sonnet_model="sonnet", opus_model="opus",
            repeats=3, opus_repeats=1, opus_sets=[], fallback_sets=[], mcp_arms=[], opus_arms=[], fallback_arms=[],
            max_turns=12, session_timeout=300.0, index_timeout=None, timeout_hours=None,
        )
        return next(p for p in ds.build_plan(cfg) if p.name == name), cfg

    def test_gnu_time_preflight_names_the_missing_binary(self) -> None:
        phase, _ = self.phase("retrieval")
        missing = str(self.tmp / "no-such-time")
        problems = REAL_MISSING_INPUTS(phase, None, {ds.GNU_TIME_ENV: missing})
        self.assertTrue(any("GNU time not found" in p and missing in p for p in problems), problems)
        present = self.tmp / "time"
        present.write_text("#!/bin/sh\n", encoding="utf-8")
        present.chmod(0o755)
        self.assertFalse(any("GNU time" in p for p in REAL_MISSING_INPUTS(phase, None, {ds.GNU_TIME_ENV: str(present)})))

    def test_gnu_time_preflight_only_for_retrieval(self) -> None:
        phase, _ = self.phase("engine-checks")
        self.assertFalse(any("GNU time" in p for p in REAL_MISSING_INPUTS(phase, None, {ds.GNU_TIME_ENV: "/nonexistent/time"})))

    def test_nesso_bench_time_reaches_the_children(self) -> None:
        _, cfg = self.phase("retrieval")
        old = os.environ.get(ds.GNU_TIME_ENV)
        os.environ[ds.GNU_TIME_ENV] = "/opt/time"
        os.environ["NESSO_OTHER"] = "x"
        try:
            env = ds.child_env(cfg)
        finally:
            if old is None:
                os.environ.pop(ds.GNU_TIME_ENV, None)
            else:
                os.environ[ds.GNU_TIME_ENV] = old
            os.environ.pop("NESSO_OTHER", None)
        self.assertEqual(env[ds.GNU_TIME_ENV], "/opt/time")
        self.assertNotIn("NESSO_OTHER", env)

    def write_runs(self, outcomes: list[str]) -> None:
        directory = self.out / "retrieval"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "status.json").write_text(json.dumps({"runs": [{"outcome": o} for o in outcomes]}), encoding="utf-8")

    def test_failed_retrieval_runs_counts(self) -> None:
        self.write_runs(["ok", "failed (exit 1)", "timeout"])
        self.assertEqual(ds.failed_retrieval_runs(self.out / "retrieval" / "status.json"), (2, 3))
        self.assertIsNone(ds.failed_retrieval_runs(self.out / "retrieval" / "absent.json"))

    def test_retrieval_phase_fails_when_every_scorecard_run_fails(self) -> None:
        original = self.fakes.run_child

        def failing(argv, env, cwd, log_path, timeout_seconds):
            result = original(argv, env, cwd, log_path, timeout_seconds)
            if pathlib.Path(argv[1]).name == "scorecard":
                self.write_runs(["failed (exit 1)", "failed (exit 1)"])
            return result

        ds.run_child = failing
        self.addCleanup(setattr, ds, "run_child", original)
        code, _ = self.run_main("--no-model", "--phases", "retrieval")
        entry = self.status()["retrieval"]
        self.assertEqual(entry["outcome"], "failed")
        self.assertEqual(entry["reason"], "2 of 2 scorecard runs failed")
        self.assertEqual(code, 1)

    def test_retrieval_phase_stays_ok_when_some_scorecard_runs_fail_but_says_so(self) -> None:
        original = self.fakes.run_child

        def partial(argv, env, cwd, log_path, timeout_seconds):
            result = original(argv, env, cwd, log_path, timeout_seconds)
            if pathlib.Path(argv[1]).name == "scorecard":
                self.write_runs(["ok", "failed (exit 1)"])
            return result

        ds.run_child = partial
        self.addCleanup(setattr, ds, "run_child", original)
        self.run_main("--no-model", "--phases", "retrieval")
        entry = self.status()["retrieval"]
        self.assertEqual(entry["outcome"], "ok")
        self.assertEqual(entry["reason"], "1 of 2 scorecard runs failed")

    def test_nesso_source_is_binary_for_a_nesso_binary(self) -> None:
        self.run_main("--no-model", "--phases", "engine-checks")
        machine = json.loads((self.out / "machine.json").read_text(encoding="utf-8"))
        self.assertEqual(machine["nessoSource"], "binary")

if __name__ == "__main__":
    unittest.main()
