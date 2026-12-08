import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "mcp-session-probe"
FAKE = ROOT / "test" / "scripts" / "fixtures" / "mcp-session-probe" / "fake_mcp_server.py"
EVAL_DOC = ROOT / "docs" / "eval.md"

SIZE_FILES = {"100k": "BGL_loghub2_4100001_100000.log", "1m": "BGL_loghub2_3200001_1000000.log"}
Q1_TEXT = "alpha beta symptom"
Q2_TEXT = "gamma delta cause"
TEST_TEXT = "SECRET TEST QUERY TEXT"


def load_script():
    loader = importlib.machinery.SourceFileLoader("mcp_session_probe", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


probe = load_script()


def write_json_lines(path: pathlib.Path, rows: list) -> None:
    path.write_text("# fixture\n" + "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


class Workspace:
    """A temp dir with fake windows, query files and an executable wrapper around the fake server."""

    def __init__(self) -> None:
        self.dir = pathlib.Path(tempfile.mkdtemp(prefix="mcp-session-probe-test-"))
        self.data = self.dir / "data"
        self.data.mkdir()
        for name in SIZE_FILES.values():
            (self.data / name).write_text("line one\nline two\n", encoding="utf-8")
        self.binary = self.dir / "nesso"
        self.binary.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n', encoding="utf-8")
        self.binary.chmod(self.binary.stat().st_mode | stat.S_IXUSR)
        self.needles = self.dir / "needles.jsonl"
        write_json_lines(self.needles, [{"id": "n_sym", "class": "symptom", "query": Q1_TEXT}, {"id": "n_test", "class": "symptom", "query": TEST_TEXT, "split": "test"}])
        self.hard = self.dir / "hard.jsonl"
        write_json_lines(self.hard, [{"id": "h_dev", "class": "paraphrase", "query": Q2_TEXT, "split": "dev"}])
        self.out = self.dir / "out"

    def args(self, *extra: str) -> list[str]:
        return [
            "--binary", str(self.binary), "--data-dir", str(self.data), "--needles", str(self.needles),
            "--hard-queries", str(self.hard), "--q1", "n_sym", "--q2", "h_dev", "--no-pin-check", "--out", str(self.out), *extra,
        ]  # fmt: skip

    def report(self) -> dict:
        return json.loads((self.out / "report.json").read_text(encoding="utf-8"))

    def cleanup(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)


def run_cli(workspace: Workspace, *extra: str, env: dict | None = None, direct: bool = False):
    environment = {key: value for key, value in os.environ.items() if not key.startswith("FAKE_") and key not in ("NESSO_BINARY", "NESSO_MODEL_DIR")}
    environment.update(env or {})
    return subprocess.run([sys.executable, str(SCRIPT), *workspace.args(*extra)], capture_output=True, text=True, check=False, env=environment)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)


class SequenceTests(unittest.TestCase):
    queries = {
        "q1": {"id": "a_q", "query": "x", "source": "s", "split": "dev"},
        "q2": {"id": "b_q", "query": "y", "source": "s", "split": "dev"},
    }

    def kinds(self, steps):
        return {step["id"]: (step.get("kind"), step.get("changed")) for step in steps}

    def test_the_sequence_is_built_and_classified_from_the_arguments(self) -> None:
        steps = probe.build_sequence(self.queries, True)
        self.assertEqual([step["id"] for step in steps], list("abcdefghijk"))
        kinds = self.kinds(steps)
        self.assertEqual(kinds["a"], ("first", []))
        self.assertEqual(kinds["b"], ("exact_repeat", []))
        self.assertEqual(kinds["c"], ("near_repeat", ["query"]))
        self.assertEqual(kinds["d"], ("near_repeat", ["top_k"]))
        self.assertEqual(kinds["e"], ("near_repeat", ["mode"]))
        self.assertEqual(kinds["f"], ("near_repeat", ["mode"]))
        self.assertEqual(kinds["h"], ("exact_repeat", []))
        self.assertEqual(kinds["i"], ("near_repeat", ["tool"]))
        self.assertEqual(kinds["j"], ("exact_repeat", []))
        self.assertEqual(kinds["k"], ("near_repeat", ["query"]))

    def test_the_identifier_step_is_skipped_with_a_reason_when_there_is_no_such_query(self) -> None:
        steps = probe.build_sequence(self.queries, True)
        step = steps[6]
        self.assertEqual(step["id"], "g")
        self.assertIn("digit or an underscore", step["skipped"])
        self.assertNotIn("kind", step)

    def test_the_identifier_step_uses_an_identifier_like_dev_query(self) -> None:
        queries = dict(self.queries, ident={"id": "i_q", "query": "blk_123", "source": "s", "split": "dev"})
        steps = probe.build_sequence(queries, False)
        self.assertEqual([step["id"] for step in steps], list("abcdefgh"))
        self.assertEqual(steps[6]["kind"], "near_repeat")
        self.assertEqual(steps[6]["changed"], ["query"])

    def test_identifier_candidates_are_dev_single_tokens_with_a_digit_or_underscore(self) -> None:
        rows = [
            {"id": "t", "query": "blk_9", "split": "test"},
            {"id": "w", "query": "two words_1"},
            {"id": "plain", "query": "word"},
            {"id": "ok", "query": "node7"},
        ]
        self.assertEqual(probe.identifier_candidate(rows, pathlib.Path("f.jsonl"))["id"], "ok")
        self.assertIsNone(probe.identifier_candidate(rows[:3], pathlib.Path("f.jsonl")))

    def test_call_arguments_use_the_tool_schema_names(self) -> None:
        queries = {"q1": {"id": "a_q", "query": "text one", "source": "s", "split": "dev"}}
        steps = {step["id"]: step for step in probe.build_sequence(dict(queries, q2=queries["q1"]), True)}
        grep = probe.call_arguments(steps["e"], queries, pathlib.Path("/w/log"), None)
        self.assertEqual(grep, {"query": "text one", "files": ["/w/log"], "top_k": 10, "mode": "lexical"})
        search = probe.call_arguments(steps["i"], queries, pathlib.Path("/w/log"), pathlib.Path("/t/x.nesso"))
        self.assertEqual(search, {"query": "text one", "index": "/t/x.nesso", "top_k": 10})
        self.assertNotIn("mode", probe.call_arguments(steps["a"], queries, pathlib.Path("/w/log"), None))


class ParserTests(unittest.TestCase):
    def test_vmhwm_and_vmrss_are_parsed_from_proc_status_text(self) -> None:
        text = "Name:\tnesso\nVmPeak:\t  900 kB\nVmHWM:\t  2048 kB\nVmRSS:\t  1024 kB\nThreads:\t3\n"
        self.assertEqual(probe.parse_proc_status(text), {"vm_hwm_kb": 2048, "vm_rss_kb": 1024})
        self.assertEqual(probe.parse_proc_status("Name:\tx\n"), {"vm_hwm_kb": None, "vm_rss_kb": None})

    def test_an_unreadable_proc_entry_is_null_with_a_reason(self) -> None:
        found = probe.read_proc_memory(2**30)
        self.assertIsNone(found["vm_hwm_kb"])
        self.assertTrue(found["reason"])

    def test_a_result_is_summarised_by_bytes_hash_rows_and_mode(self) -> None:
        texts = [json.dumps({"source": "f", "line": 3, "mode": "lexical"}), "not json", json.dumps({"source": "f", "line": 4})]
        summary = probe.summarize_result(texts, False)
        self.assertEqual((summary["rows"], summary["effective_mode"], summary["is_error"]), (2, "lexical", False))
        self.assertEqual(summary["result_bytes"], sum(len(text.encode()) for text in texts))
        self.assertEqual(summary["result_sha256"], probe.summarize_result(list(texts), False)["result_sha256"])
        self.assertIsNone(probe.summarize_result(["x"], True)["effective_mode"])


class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ws = Workspace()
        try:
            completed = run_cli(ws, "--sizes", "100k")
            assert completed.returncode == 0, completed.stderr
            cls.report = ws.report()
            cls.markdown = (ws.out / "report.md").read_text(encoding="utf-8")
        finally:
            ws.cleanup()

    def test_the_same_measurements_render_to_the_same_bytes(self) -> None:
        reordered = json.loads(json.dumps(self.report))
        reordered = dict(reversed(list(reordered.items())))
        self.assertEqual(probe.render_json(self.report), probe.render_json(reordered))
        self.assertEqual(probe.render_json(self.report), probe.render_json(json.loads(probe.render_json(self.report))))
        self.assertEqual(probe.render_markdown(self.report), probe.render_markdown(reordered))
        self.assertEqual(probe.render_markdown(self.report), self.markdown)

    def test_json_has_sorted_keys_indent_two_and_a_trailing_newline(self) -> None:
        text = probe.render_json(self.report)
        self.assertTrue(text.endswith("}\n"))
        self.assertEqual(text, json.dumps(self.report, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        keys = list(json.loads(text).keys())
        self.assertEqual(keys, sorted(keys))

    def test_the_report_states_its_status_and_leaks_no_path_or_time(self) -> None:
        report = self.report
        self.assertEqual((report["schema_version"], report["development_only"], report["report_only"], report["split"]), (1, True, True, "dev"))
        self.assertEqual(report["binary"], {"name": "nesso", "server_version": "9.9.9"})
        text = probe.render_json(report) + self.markdown
        self.assertNotIn("/tmp", text)
        self.assertNotIn(tempfile.gettempdir(), text)
        self.assertNotIn(Q1_TEXT, text)
        self.assertEqual([q["id"] for q in report["queries"]], ["n_sym", "h_dev"])
        self.assertEqual([q["source"] for q in report["queries"]], ["needles.jsonl", "hard.jsonl"])
        self.assertEqual(set(report["machine"]), {"cpu_count", "cpu_model", "os"})

    def test_the_markdown_has_the_banner_the_table_and_the_reading_note(self) -> None:
        self.assertIn("Development only, not a published result", self.markdown)
        self.assertIn("| step | tool | kind | resident s | fresh s | ratio | identical | peak RSS resident MB | peak RSS fresh MB |", self.markdown)
        self.assertIn("## How to read", self.markdown)
        self.assertIn("a shared machine's timings are noisy", self.markdown)
        self.assertIn("| g | grep | skipped |", self.markdown)


class RunTests(Base):
    def test_both_sizes_run_with_search_and_resident_equals_fresh(self) -> None:
        completed = run_cli(self.ws)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = self.ws.report()
        self.assertEqual(report["settings"]["sizes"], ["100k", "1m"])
        for size in ("100k", "1m"):
            data = report["sizes"][size]
            self.assertEqual([row["step"] for row in data["steps"]], list("abcdefhijk"))
            self.assertTrue(all(row["identical"] for row in data["steps"]))
            self.assertTrue(data["totals"]["identical"])
            self.assertIsNotNone(data["index_build_seconds"])
            self.assertEqual(len(data["passes"][0]["resident"]["calls"]), 10)
            self.assertEqual(len(data["passes"][0]["fresh"]["calls"]), 10)
            modes = {call["step"]: call["effective_mode"] for call in data["passes"][0]["resident"]["calls"]}
            self.assertEqual((modes["a"], modes["e"], modes["f"]), ("hybrid", "lexical", "dense"))
            self.assertIsNotNone(data["totals"]["resident_session_seconds"])
        self.assertEqual(sorted(path.name for path in self.ws.out.iterdir()), ["report.json", "report.md"])

    def test_proc_peak_rss_is_recorded_when_proc_exists(self) -> None:
        self.assertEqual(run_cli(self.ws, "--sizes", "100k", "--no-search").returncode, 0)
        calls = self.ws.report()["sizes"]["100k"]["passes"][0]["resident"]["calls"]
        if pathlib.Path("/proc/self/status").exists():
            self.assertTrue(all(call["vm_hwm_kb"] and call["vm_hwm_kb"] >= call["vm_rss_kb"] for call in calls))
        else:
            self.assertTrue(all(call["vm_hwm_kb"] is None and call["memory_reason"] for call in calls))

    def test_no_search_skips_the_index_and_the_search_steps(self) -> None:
        log = self.ws.dir / "argv.log"
        completed = run_cli(self.ws, "--sizes", "100k", "--no-search", env={"FAKE_LOG": str(log)})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        data = self.ws.report()["sizes"]["100k"]
        self.assertEqual([row["step"] for row in data["steps"]], list("abcdefh"))
        self.assertIsNone(data["index_build_seconds"])
        self.assertFalse(self.ws.report()["settings"]["search"])
        self.assertTrue(all(call["tool"] == "grep" for call in data["passes"][0]["resident"]["calls"]))

    def test_the_sizes_option_selects_the_windows(self) -> None:
        self.assertEqual(run_cli(self.ws, "--sizes", "1m", "--no-search").returncode, 0)
        self.assertEqual(list(self.ws.report()["sizes"]), ["1m"])
        self.assertEqual(run_cli(self.ws, "--sizes", "100k", "--no-search").returncode, 0)
        self.assertEqual(list(self.ws.report()["sizes"]), ["100k"])
        bad = run_cli(self.ws, "--sizes", "10m")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("--sizes", bad.stderr)

    def test_a_server_that_changes_its_bytes_on_the_second_call_is_reported_not_fatal(self) -> None:
        completed = run_cli(self.ws, "--sizes", "100k", "--no-search", env={"FAKE_DIFFER": "1"})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        data = self.ws.report()["sizes"]["100k"]
        flags = {row["step"]: row["identical"] for row in data["steps"]}
        self.assertTrue(flags["a"])
        self.assertFalse(flags["b"])
        self.assertFalse(data["totals"]["identical"])

    def test_first_calls_cost_more_than_repeats_only_in_the_resident_ordering(self) -> None:
        completed = run_cli(self.ws, "--sizes", "100k", "--no-search", env={"FAKE_SLEEP_FIRST": "0.2", "FAKE_SLEEP_REPEAT": "0"})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        rows = {row["step"]: row for row in self.ws.report()["sizes"]["100k"]["steps"]}
        self.assertEqual((rows["a"]["kind"], rows["b"]["kind"]), ("first", "exact_repeat"))
        self.assertGreaterEqual(rows["a"]["resident_seconds"]["median"], 0.2)
        self.assertLess(rows["b"]["resident_seconds"]["median"], 0.2)
        self.assertGreaterEqual(rows["b"]["fresh_seconds"]["median"], 0.2)
        self.assertLess(rows["b"]["ratio"], 1)
        self.assertLess(rows["b"]["difference_seconds"], 0)
        totals = self.ws.report()["sizes"]["100k"]["totals"]
        self.assertLess(totals["resident_call_seconds"]["median"], totals["fresh_call_seconds"]["median"])

    def test_repeats_give_median_min_and_max_over_passes(self) -> None:
        completed = run_cli(self.ws, "--sizes", "100k", "--no-search", "--repeats", "3")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        data = self.ws.report()["sizes"]["100k"]
        self.assertEqual(len(data["passes"]), 3)
        stat_row = data["steps"][0]["resident_seconds"]
        self.assertEqual(stat_row["n"], 3)
        self.assertLessEqual(stat_row["min"], stat_row["median"])
        self.assertLessEqual(stat_row["median"], stat_row["max"])
        values = sorted(pass_["resident"]["calls"][0]["call_seconds"] for pass_ in data["passes"])
        self.assertEqual((stat_row["min"], stat_row["median"], stat_row["max"]), (values[0], values[1], values[2]))

    def test_an_error_result_is_recorded_and_the_run_continues(self) -> None:
        completed = run_cli(self.ws, "--sizes", "100k", "--no-search", env={"FAKE_ERROR_QUERY": Q2_TEXT})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        calls = {call["step"]: call for call in self.ws.report()["sizes"]["100k"]["passes"][0]["resident"]["calls"]}
        self.assertTrue(calls["c"]["is_error"])
        self.assertTrue(calls["h"]["is_error"])
        self.assertFalse(calls["d"]["is_error"])
        self.assertEqual(len(calls), 7)

    def test_a_crash_is_recorded_and_the_other_size_still_runs(self) -> None:
        completed = run_cli(self.ws, "--no-search", env={"FAKE_CRASH_MATCH": "3200001"})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = self.ws.report()
        crashed, fine = report["sizes"]["1m"], report["sizes"]["100k"]
        self.assertTrue(crashed["failures"])
        self.assertEqual(crashed["passes"][0]["resident"]["status"], "failed")
        self.assertEqual(crashed["passes"][0]["resident"]["calls"], [])
        self.assertEqual(fine["failures"], [])
        self.assertEqual(len(fine["steps"]), 7)
        self.assertIn("Failure, resident", (self.ws.out / "report.md").read_text(encoding="utf-8"))

    def test_a_timeout_ends_that_mode_and_size_without_failing_the_run(self) -> None:
        completed = run_cli(self.ws, "--no-search", "--call-timeout", "0.5", env={"FAKE_HANG_MATCH": "3200001"})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = self.ws.report()
        self.assertTrue(any("timeout" in failure for failure in report["sizes"]["1m"]["failures"]))
        self.assertEqual(report["sizes"]["100k"]["failures"], [])

    def test_no_usable_measurement_exits_1(self) -> None:
        completed = run_cli(self.ws, "--no-search", "--sizes", "100k", env={"FAKE_CRASH_MATCH": "4100001"})
        self.assertEqual(completed.returncode, 1)
        self.assertIn("no call could be measured", completed.stderr)

    def test_a_failed_index_skips_the_search_steps_and_records_why(self) -> None:
        completed = run_cli(self.ws, "--sizes", "100k", env={"FAKE_INDEX_STATUS": "3"})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        data = self.ws.report()["sizes"]["100k"]
        self.assertIn("status 3", data["index_failure"])
        self.assertEqual([row["step"] for row in data["steps"]], list("abcdefh"))
        self.assertIn("| i | search | not run |", (self.ws.out / "report.md").read_text(encoding="utf-8"))

    def test_the_data_dir_is_not_written_and_no_temp_dir_is_left(self) -> None:
        before = sorted(path.name for path in self.ws.data.iterdir())
        existing = {path.name for path in pathlib.Path(tempfile.gettempdir()).glob("mcp-session-probe-[!t]*")}
        self.assertEqual(run_cli(self.ws, "--sizes", "100k").returncode, 0)
        self.assertEqual(before, sorted(path.name for path in self.ws.data.iterdir()))
        after = {path.name for path in pathlib.Path(tempfile.gettempdir()).glob("mcp-session-probe-[!t]*")}
        self.assertEqual(existing, after)


class InputTests(Base):
    def test_a_missing_window_names_the_fetch_command(self) -> None:
        (self.ws.data / SIZE_FILES["1m"]).unlink()
        completed = run_cli(self.ws, "--no-search")
        self.assertEqual(completed.returncode, 1)
        self.assertIn("scripts/fetch-loghub --dataset bgl-loghub2 --window 3200001:1000000", completed.stderr)
        self.assertFalse(self.ws.out.exists())

    def test_a_window_that_does_not_match_its_pin_is_refused(self) -> None:
        args = [arg for arg in self.ws.args("--sizes", "100k", "--no-search") if arg != "--no-pin-check"]
        completed = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 1)
        self.assertIn("does not match its pin", completed.stderr)

    def test_a_test_split_query_is_refused_without_echoing_its_text(self) -> None:
        completed = run_cli(self.ws, "--q1", "n_test", "--no-search")
        self.assertEqual(completed.returncode, 1)
        self.assertIn("n_test", completed.stderr)
        self.assertIn("test split", completed.stderr)
        self.assertIn("dev-split queries only", completed.stderr)
        self.assertNotIn(TEST_TEXT, completed.stdout + completed.stderr)
        self.assertFalse(self.ws.out.exists())

    def test_a_test_split_query_in_the_second_file_is_refused_too(self) -> None:
        write_json_lines(self.ws.hard, [{"id": "h_dev", "query": TEST_TEXT, "split": "test"}])
        completed = run_cli(self.ws, "--no-search")
        self.assertEqual(completed.returncode, 1)
        self.assertNotIn(TEST_TEXT, completed.stdout + completed.stderr)

    def test_a_server_is_never_started_for_a_refused_query(self) -> None:
        log = self.ws.dir / "started.log"
        run_cli(self.ws, "--q1", "n_test", env={"FAKE_LOG": str(log)})
        self.assertFalse(log.exists())

    def test_an_unknown_query_id_and_bad_options_exit_1(self) -> None:
        self.assertEqual(run_cli(self.ws, "--q1", "nope").returncode, 1)
        self.assertEqual(run_cli(self.ws, "--repeats", "0").returncode, 1)
        self.assertEqual(run_cli(self.ws, "--call-timeout", "0").returncode, 1)
        self.assertEqual(run_cli(self.ws, "--no-such-option").returncode, 1)

    def test_the_binary_comes_from_the_environment_and_must_exist(self) -> None:
        args = [arg for arg in self.ws.args("--no-search", "--sizes", "100k")]
        index = args.index("--binary")
        del args[index : index + 2]
        environment = {key: value for key, value in os.environ.items() if not key.startswith("FAKE_") and key != "NESSO_BINARY"}
        none = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False, env=environment)
        self.assertEqual(none.returncode, 1)
        self.assertIn("NESSO_BINARY", none.stderr)
        environment["NESSO_BINARY"] = str(self.ws.binary)
        ok = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False, env=environment)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        environment["NESSO_BINARY"] = str(self.ws.dir / "missing")
        self.assertEqual(subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False, env=environment).returncode, 1)

    def test_the_model_dir_comes_from_the_environment(self) -> None:
        log = self.ws.dir / "argv.log"
        completed = run_cli(self.ws, "--sizes", "100k", "--no-search", env={"NESSO_MODEL_DIR": "/models", "FAKE_LOG": str(log)})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn(["mcp", "--model-dir", "/models"], [json.loads(line) for line in log.read_text().splitlines()])
        self.assertNotIn("/models", (self.ws.out / "report.json").read_text())

    def test_help_prints_and_exits_0(self) -> None:
        completed = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0)
        self.assertIn("--no-search", completed.stdout)

    def test_main_returns_the_exit_code_in_process(self) -> None:
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(probe.main(self.ws.args("--sizes", "100k", "--no-search", "--q1", "n_test")), 1)


class RealQueryTests(unittest.TestCase):
    def test_the_committed_default_queries_are_dev(self) -> None:
        args = type("Args", (), {})()
        args.needles, args.hard_queries = probe.DEFAULT_NEEDLES, probe.DEFAULT_HARD
        args.q1, args.q2 = probe.DEFAULT_Q1, probe.DEFAULT_Q2
        queries = probe.load_queries(args)
        self.assertEqual({q["split"] for q in queries.values()}, {"dev"})
        self.assertEqual(queries["q1"]["source"], "bgl.jsonl")
        self.assertEqual(queries["q2"]["source"], "hard.jsonl")

    def test_the_script_is_documented_in_the_eval_doc(self) -> None:
        text = EVAL_DOC.read_text(encoding="utf-8")
        self.assertIn("### MCP session probe", text)
        self.assertIn("scripts/mcp-session-probe", text)


if __name__ == "__main__":
    unittest.main()
