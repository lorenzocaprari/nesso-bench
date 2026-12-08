import contextlib
import importlib.machinery
import importlib.util
import io
import json
import pathlib
import re
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev-scorecard-render"

loader = importlib.machinery.SourceFileLoader("dev_scorecard_render", str(SCRIPT))
spec = importlib.util.spec_from_loader(loader.name, loader)
assert spec is not None
renderer = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = renderer
loader.exec_module(renderer)

# What the guard compares scored query counts with; the tests never read the committed query files.
DEV_COUNTS = {"needle-a": 10, "hdfs-2k": 10, "bgl-2k": 10, "otel-demo-otlp": 10}


def metrics(value: float) -> dict[str, float]:
    return {"mrr": value, "ndcg_at_10": value, "recall_at_10": value, "precision_at_10": value}


def bucket(scores: list[float], found: float | None) -> dict:
    mean = sum(scores) / len(scores)
    overall = {"metrics": metrics(mean), "n": len(scores)}
    by_class = {"class": "symptom", "metrics": metrics(mean), "n": len(scores)}
    if found is not None:
        overall["found_at_depth"] = by_class["found_at_depth"] = found
    queries = [{"class": "symptom", "id": f"q{i}", "metrics": metrics(score)} for i, score in enumerate(scores)]
    return {"by_class": [by_class], "overall": overall, "queries": queries}


def engines(nesso: list[float], xerj: list[float], ripgrep: list[float], found: float | None = None) -> list[dict]:
    return [
        {"engine": "nesso", "modes": [{"mode": "auto", **bucket(nesso, found)}], "status": "ok"},
        {"engine": "xerj", "status": "ok", **bucket(xerj, found)},
        {"engine": "ripgrep", "status": "ok", **bucket(ripgrep, found)},
    ]


def measured(name: str, wall: float | None, index_bytes: int | None) -> dict:
    return {
        "engine": name,
        "indexBytes": index_bytes,
        "indexPeakRssBytes": None if wall is None else 300 * 2**20,
        "indexToLogRatio": None if wall is None else 2.0,
        "indexWallSeconds": wall,
        "queryLatencyMedianSeconds": 0.01,
        "queryLatencyP95Seconds": 0.02,
        "queryPeakRssBytes": 100 * 2**20,
        "range": {},
        "status": "ok",
        "timeToFirstResultSeconds": 1.5,
    }


def needle_report() -> dict:
    # nesso wins every query against ripgrep and loses every one against xerj.
    nesso, xerj, ripgrep = [0.5] * 10, [1.0] * 10, [0.0] * 10
    return {
        "datasets": [{"dataset": "needle-a", "engines": engines(nesso, xerj, ripgrep, 0.8), "query_count": 10}],
        "kind": "needle",
        "overall": {"engines": engines(nesso, xerj, ripgrep, 0.8), "query_count": 10},
        "measure": {
            "datasets": [
                {
                    "engines": [
                        {**measured("nesso", 2.0, 20 * 2**20), "modes": [{"mode": "auto", **measured("nesso", 2.0, 20 * 2**20)}]},
                        measured("xerj", 4.0, 40 * 2**20),
                        measured("ripgrep", None, None),
                    ],
                    "logBytes": 10 * 2**20,
                    "logLines": 100_000,
                    "name": "needle-a",
                },
                {"engines": [], "logBytes": 2**20, "logLines": 2000, "name": "tiny"},
            ],
            "tool": {"ripgrep": "ripgrep 15.2.0", "xerj": "1.0.0-rc.104"},
        },
        "schema_version": 1,
    }


def retrieval_report() -> dict:
    datasets = [
        {"dataset": "hdfs-2k", "engines": engines([0.6] * 10, [0.6] * 10, [0.1] * 10), "query_count": 10},
        {"dataset": "bgl-2k", "engines": engines([0.6] * 10, [0.6] * 10, [0.1] * 10), "query_count": 10},
    ]
    return {
        "datasets": datasets,
        "k": 10,
        "overall": {"engines": engines([0.6] * 20, [0.6] * 20, [0.1] * 20), "query_count": 20},
        "schema_version": 4,
    }


def run_record(arm: str, found: bool, calls: int, models: list[str], **extra) -> dict:
    return {
        "cited_hit": found,
        "first_hit_seconds": 3.0,
        "models": models,
        "returned_hit": True,
        "tokens": {"input": 10, "output": 50, "cache_creation": 0, "cache_read": 100, "input_total": 110},
        "tool_calls": calls,
        "wall_seconds": 12.0,
        **extra,
    }


def agent_report(arms: list[str], repeats: int, split: str | None = "dev", tasks_file: str = "agent_tasks.jsonl", **extra) -> dict:
    summary = {}
    tasks = []
    for arm in arms:
        rows = [
            {"calls": 6, "found": 2 - (number % 2), "input_total_tokens": 2200, "output_tokens": 1000, "repeat": number,
             **({"fallback_share": 0.5, "fell_back_sessions": 1, "sessions": 2} if arm == "nesso-builtin" else {})}
            for number in range(1, repeats + 1)
        ]
        found = [row["found"] for row in rows]
        summary[arm] = {
            "builtin_calls": 3 if arm in ("nesso-builtin", "builtin") else 0,
            "max_calls": 6, "max_found": max(found), "max_input_total_tokens": 2200, "max_output_tokens": 1000,
            "mcp_calls": 5, "mean_calls": 6, "mean_found": sum(found) / len(found), "mean_input_total_tokens": 2200,
            "mean_output_tokens": 1000, "median_first_hit_seconds": 3.0, "median_wall_seconds": 12.0,
            "min_calls": 6, "min_found": min(found), "min_input_total_tokens": 2200, "min_output_tokens": 1000,
            "outside_sandbox_runs": 1 if arm in ("nesso-builtin", "builtin") else 0,
            "repeats": rows, "returned_hit_runs": 2 * repeats, "runs": 2 * repeats,
            **({"fell_back_sessions": repeats, "sessions": 2 * repeats, "fallback_share": 0.5} if arm == "nesso-builtin" else {}),
        }
        runs = [run_record(arm, True, 3, ["claude-test-1"], repeat=n) for n in range(1, repeats + 1) for _ in range(2)]
        tasks.append({"id": f"t-{arm}", "arms": {arm: {"runs": runs, "summary": {}}}, "split": "dev"})
    report = {
        "agent": {"client": "Claude Code", "version": "9.9.9 (Claude Code)", "model_requested": "sonnet"},
        "arms": arms,
        "development_only": True,
        "index_build_seconds": {"nesso": {"otel": 1.5}},
        "inputs": {"tasks": [{"name": tasks_file, "sha256": "0" * 64}]},
        "report_only": True,
        "schema_version": 1,
        "summary": summary,
        "tasks": tasks,
        **extra,
    }
    if split is not None:
        report["split"] = split
    return report


def checks_report() -> dict:
    ok = {"loopback_listener": False, "method": "strace", "outbound_connection": False}
    return {
        "dataset": {"id": "hdfs-2k", "queries_used": 3, "split": "dev"},
        "engines": {
            "nesso": {
                "determinism": {"differing_queries": 0, "identical_bytes": True, "identical_rankings": True, "queries": 3},
                "install": {"download_bytes": 12345, "installed_bytes": 9, "seconds_to_first_answer": 1.0, "steps": 2},
                "network": ok,
            },
            "ripgrep": {
                "determinism": {"identical_rankings": "not measured", "reason": "worker crashed"},
                "install": {"download_bytes": "not measured", "reason": "no container runtime", "steps": "not measured"},
                "network": {"loopback_listener": "not measured", "method": "not measured", "outbound_connection": "not measured",
                            "reason": "strace not usable"},
            },
            "xerj": {
                "determinism": {"differing_queries": 0, "identical_rankings": True, "queries": 3},
                "install": {"download_bytes": 777, "installed_bytes": 9, "seconds_to_first_answer": 1.0, "steps": 3},
                "network": {**ok, "loopback_listener": True},
            },
        },
        "schema_version": 1,
    }


def write(path: pathlib.Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


MACHINE = {
    "cpuModel": "Test CPU",
    "developmentOnly": True,
    "developmentReasons": ["a laptop, not the benchmark machine"],
    "kernel": "6.1",
    "memTotalBytes": 64 * 2**30,
    "nessoBenchCommit": "abc1234",
    "nessoBenchDirty": False,
    "nessoBinarySha256": "f" * 64,
    "nessoSource": "binary",
    "nessoVersionOutput": "nesso 9.8.7 (deadbeef)",
    "nproc": 16,
    "platform": "Linux-test",
    "startedAt": "2030-01-02T03:04:05Z",
    "tools": {"python": "3.12"},
}
NOT_IN_PROFILE = "not in profile"


def phase(name: str, outcome: str = "ok", reason: str | None = None, **extra) -> dict:
    return {"group": name.split(".")[0], "name": name, "outcome": outcome, "reason": reason, "development_only": True, **extra}


STATUS = {
    "development_only": True,
    "phases": [
        phase("retrieval"),
        phase("retrieval-otel-demo"),
        phase("engine-checks"),
        phase("agent-tasks.hard"),
        phase("agent-tasks.standard", "skipped", "not selected"),
        phase("agent-llm.standard.sonnet.mcp", usage_limit_sessions=2),
        phase("agent-llm.long-log.sonnet.builtin", "usage_limit", "1 session(s) stopped on a usage limit; rerun the phase", usage_limit_sessions=3),
        phase("agent-llm.hard.opus.mcp", "skipped", "skipped (no model flag)", usage_limit_sessions=0),
    ],
}
RETRIEVAL_STATUS = {
    "runs": [{"group": "vecgrep", "outcome": "out-of-memory (48G)", "suite": "needle-a", "wallSeconds": 7200}],
}


def scripted_report() -> dict:
    return {
        "development_only": True,
        "inputs": {"tasks": [{"name": "hard_tasks.jsonl", "sha256": "0" * 64}]},
        "schema_version": 1,
        "split": "dev",
        "summary": {
            "grep": {"errors": 0, "median_bytes": 900, "tasks_with_fault_line": 3, "total_bytes": 4000},
            "nesso": {"errors": 1, "median_bytes": 300, "tasks_with_fault_line": 4, "total_bytes": 1500},
            "paired_nesso_vs_grep": {"loss": 0, "tie": 1, "win": 3},
            "tasks": 4,
        },
        "tasks": [],
    }


def otel_report() -> dict:
    return {
        "datasets": [{"dataset": "otel-demo-otlp", "engines": engines([0.6] * 10, [0.6] * 10, [0.1] * 10), "query_count": 10}],
        "k": 10,
        "overall": {"engines": engines([0.6] * 10, [0.6] * 10, [0.1] * 10), "query_count": 10},
        "schema_version": 4,
    }


def make_folder(root: pathlib.Path, order: int = 0, with_optional: bool = True) -> pathlib.Path:
    """The folder scripts/dev-scorecard writes; `order` reverses the order in which files are created."""
    folder = root / "nesso-9.8.7"
    files: list[tuple[str, object]] = [
        ("machine.json", MACHINE),
        ("status.json", STATUS if with_optional else {"phases": [phase("retrieval")]}),
        ("report.json", {"development_only": True, "phases": [], "usage_limit_sessions": 5}),
        ("retrieval/machine.json", MACHINE),
        ("retrieval/status.json", RETRIEVAL_STATUS),
        ("retrieval/merged/needle-a.json", needle_report()),
        ("retrieval/merged/2k.json", retrieval_report()),
        ("retrieval/raw/2k/nesso.json", {"datasets": [{"dataset": "hdfs-2k", "query_count": 10}]}),
    ]
    if with_optional:
        files += [
            ("retrieval-otel-demo/report.json", otel_report()),
            ("engine-checks/engine-checks.json", checks_report()),
            ("agent-tasks/hard.json", scripted_report()),
            ("agent-llm/standard.sonnet.mcp.json", agent_report(["nesso", "grep"], 3)),
            ("agent-llm/long-log.sonnet.builtin.json", agent_report(["nesso-builtin", "builtin"], 1, tasks_file="long_log_tasks.jsonl")),
        ]
    for name, value in reversed(files) if order else files:
        write(folder / name, value)
    return folder


def run(folder: pathlib.Path, out: pathlib.Path | None = None) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    argv = [str(folder)] + (["--out", str(out)] if out else [])
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = renderer.main(argv, dev_counts=DEV_COUNTS)
    return code, stdout.getvalue(), stderr.getvalue()


class DevScorecardRenderTest(unittest.TestCase):
    def render(self, folder: pathlib.Path) -> str:
        code, page, error = run(folder)
        self.assertEqual(code, 0, error)
        return page

    def test_full_page(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            page = self.render(make_folder(pathlib.Path(temp)))
        self.assertTrue(page.startswith("# Dev-split scorecard: nesso 9.8.7 (deadbeef)\n"))
        self.assertIn("development-only and report-only", page)
        self.assertIn("scores the dev split only", page)
        self.assertIn("a laptop, not the benchmark machine", page)
        self.assertIn("| CPU | Test CPU (16 logical CPUs) |", page)
        self.assertIn("| nesso binary sha256 | " + "f" * 64 + " |", page)
        self.assertIn("| Agent CLI | Claude Code 9.9.9 (Claude Code) |", page)
        self.assertIn("| Resolved model ids | claude-test-1 |", page)
        self.assertIn("| Tool: ripgrep | ripgrep 15.2.0 |", page)
        # Losses first: xerj is ahead of nesso on needle-a; ripgrep is behind and does not appear.
        order = [page.index(title) for title in ("### Where nesso loses", "### 2k", "### needle-a")]
        self.assertEqual(order, sorted(order))
        losses = page.split("### Where nesso loses")[1].split("### 2k")[0]
        self.assertIn("| needle-a | overall | overall | xerj | 1.000 | -0.500 |", losses)
        self.assertNotIn("ripgrep", losses)
        self.assertIn("| overall | nesso/auto | 10 | 0.500 | 0.500 | 0.500 | 0.500 | 0.800 | headline | — |", page)
        self.assertIn("| overall | ripgrep | 10 | 0.000 | 0.000 | 0.000 | 0.000 | 0.800 | +0.500 [+0.500, +0.500] | win |", page)
        self.assertIn("| overall | xerj | 20 | 0.600 | 0.600 | 0.600 | 0.600 | — | +0.000 [+0.000, +0.000] | tie |", page)
        # Speed: only the 100,000-line window; no index is "none", not 0; xerj RSS note.
        self.assertIn("### needle-a: needle-a (100,000 lines, 10 MiB)", page)
        self.assertNotIn("tiny", page)
        self.assertIn("| ripgrep | none | none | none | 10.0 | 20.0 | 100 | 1.50 |", page)
        self.assertIn("| xerj | 4.00 | 300 | 40 (2.00×) | 10.0 | 20.0 | 100 | 1.50 |", page)
        self.assertIn("includes its server", page)
        self.assertIn("| needle-a | vecgrep | out-of-memory (48G) | 2.00 h |", page)
        # Agent rows: found mean with min-max and per-repeat counts, tokens, phase outcome and reruns.
        self.assertIn("| long-log | builtin | claude-test-1 | 1 (indicative, 1 repeat) |", page)
        self.assertIn("| usage_limit | 3 |", page)
        self.assertIn("Sessions rerun after a usage limit, summed over the agent-llm phases: 5.", page)
        # Phases without a report are "not run", with the recorded outcome and reason.
        self.assertIn("| agent-llm.hard.opus.mcp | not run | skipped | skipped (no model flag) |", page)
        self.assertIn("| agent-tasks.standard | not run | skipped | not selected |", page)
        self.assertIn("| agent-llm.hard.opus.mcp | skipped | skipped (no model flag) | 0 |", page)
        # Scripted section: nesso against capped grep, bytes as the proxy, no scripted xerj arm.
        scripted = page.split("## Scripted agent tasks")[1].split("## Agent sessions")[0]
        self.assertIn("| hard | 4 | 4 | 1,500 | 300 | 1 | 3 | 4,000 | 900 | 0 | 3/1/0 |", scripted)
        self.assertIn("There is no scripted xerj arm.", scripted)
        # OpenTelemetry demo: quality only.
        otel = page.split("### otel-demo")[1].split("## Speed and memory")[0]
        self.assertIn("Quality only", otel)
        self.assertIn("| overall | xerj | 10 | 0.600 |", otel)
        self.assertNotIn("otel-demo (", page.split("## Speed and memory")[1].split("## Scripted")[0])
        self.assertIn("| standard | nesso | claude-test-1 | 3 | 1.3 (1–2) of 2 tasks; per repeat: 1, 2, 1 | 6 | 2,200 | 1,000 | 12.0 | 3.00 | 1.5 | 2.0 of 2 tasks | ok | 2 |", page)
        self.assertIn("| standard | grep | claude-test-1 | 3 | 1.3 (1–2) of 2 tasks; per repeat: 1, 2, 1 | 6 | 2,200 | 1,000 | 12.0 | 3.00 | none | 2.0 of 2 tasks | ok | 2 |", page)
        # Fallback: share inside the built-ins-plus-nesso arm and the outside-sandbox count.
        fallback = page.split("## Fallback rate")[1].split("## Zero network")[0]
        self.assertIn("| long-log | nesso-builtin | claude-test-1 | 1 of 2 (50.0%) | 0.5 | 3 | 5 | 1 |", fallback)
        self.assertIn("| long-log | builtin | claude-test-1 | — | — | 3 | 5 | 1 |", fallback)
        # Engine checks.
        self.assertIn("| nesso | no | no | yes | yes | 2 | 12,345 |", page)
        self.assertIn("| xerj | yes | no | yes | — | 3 | 777 |", page)
        self.assertIn("| ripgrep | not measured (strace not usable) | not measured (strace not usable) | not measured (worker crashed) | — | not measured (no container runtime) | not measured |", page)
        self.assertIn("## What is not claimed", page)

    def test_deterministic_and_order_independent(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            first = self.render(make_folder(root / "a"))
            again = self.render(root / "a" / "nesso-9.8.7")
            reversed_order = self.render(make_folder(root / "b", order=1))
        self.assertEqual(first, again)
        self.assertEqual(first, reversed_order)
        self.assertNotIn(temp, first)

    def test_out_file_matches_stdout(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            folder = make_folder(root)
            out = root / "docs" / "dev-scorecard" / "page.md"
            code, stdout, _ = run(folder, out)
            self.assertEqual((code, stdout), (0, ""))
            self.assertEqual(out.read_text(encoding="utf-8"), self.render(folder))

    def test_missing_optional_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            page = self.render(make_folder(pathlib.Path(temp), with_optional=False))
        self.assertIn("Engine checks: not run (no phase recorded)", page)
        self.assertIn("Agent sessions: not run (no phase recorded)", page)
        self.assertIn("Scripted agent tasks: not run (no phase recorded)", page)
        self.assertIn("Fallback rate: not run (no phase recorded)", page)
        self.assertIn("OpenTelemetry demo quality: not run (no phase recorded)", page)
        self.assertIn("| Agent CLI | not measured |", page)

    def test_phase_that_ran_without_output_is_not_measured(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            folder = make_folder(pathlib.Path(temp), with_optional=False)
            write(folder / "status.json", {"phases": [phase("retrieval"), phase("engine-checks")]})
            page = self.render(folder)
        self.assertIn("Engine checks: not measured", page)

    def test_phase_that_did_not_run_says_why(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            folder = make_folder(pathlib.Path(temp), with_optional=False)
            write(folder / "status.json", {"phases": [phase("retrieval"), phase("engine-checks", "failed", "exit 2"),
                                                        phase("agent-llm.standard.sonnet.mcp", "skipped", "skipped (no model flag)",
                                                              usage_limit_sessions=0)]})
            page = self.render(folder)
        self.assertIn("Engine checks: not run (engine-checks: failed, exit 2)", page)
        self.assertIn("Agent sessions: not run (agent-llm.standard.sonnet.mcp: skipped, skipped (no model flag))", page)

    def test_report_json_supplies_outcomes_when_status_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            folder = make_folder(pathlib.Path(temp), with_optional=False)
            (folder / "status.json").unlink()
            write(folder / "report.json", {"phases": [phase("retrieval"), phase("engine-checks", "timeout")]})
            page = self.render(folder)
        self.assertIn("Engine checks: not run (engine-checks: timeout)", page)

    def test_missing_agent_fields_and_one_repeat_label(self) -> None:
        bare = agent_report(["nesso"], 1)
        for key in ("index_build_seconds", "inputs"):
            del bare[key]
        del bare["summary"]["nesso"]["median_first_hit_seconds"]
        with tempfile.TemporaryDirectory() as temp:
            folder = make_folder(pathlib.Path(temp), with_optional=False)
            write(folder / "agent-llm" / "only.json", bare)
            page = self.render(folder)
        row = next(line for line in page.splitlines() if line.startswith("| not yet measured | nesso |"))
        cells = [part.strip() for part in row.strip("|").split(" | ")]
        # set, then found/calls/input/output carry the label; first hit and index build were removed from the report.
        self.assertEqual(cells[0], "not yet measured")
        self.assertEqual(cells[3], "1 (indicative, 1 repeat)")
        for index in (4, 5, 6, 7):
            self.assertIn("indicative, 1 repeat", cells[index])
        self.assertEqual(cells[9:11], ["not yet measured", "not yet measured"])

    def test_refuses_non_dev_inputs(self) -> None:
        def test_row_in_merged(folder: pathlib.Path) -> None:
            report = json.loads((folder / "retrieval" / "merged" / "2k.json").read_text(encoding="utf-8"))
            report["datasets"][0]["engines"][1]["queries"][0]["split"] = "test"
            write(folder / "retrieval" / "merged" / "2k.json", report)

        def too_many_queries(folder: pathlib.Path) -> None:
            report = json.loads((folder / "retrieval" / "merged" / "2k.json").read_text(encoding="utf-8"))
            report["datasets"][0]["query_count"] = 11
            write(folder / "retrieval" / "merged" / "2k.json", report)

        def bad_agent_split(folder: pathlib.Path) -> None:
            write(folder / "agent-llm" / "standard.sonnet.mcp.json", agent_report(["nesso"], 1, split="test"))

        def bad_checks_split(folder: pathlib.Path) -> None:
            report = checks_report()
            report["dataset"]["split"] = "heldout"
            write(folder / "engine-checks" / "engine-checks.json", report)

        def bad_raw(folder: pathlib.Path) -> None:
            write(folder / "retrieval" / "raw" / "2k" / "xerj.json", {"datasets": [], "split": "multiline"})

        def bad_scripted(folder: pathlib.Path) -> None:
            write(folder / "agent-tasks" / "hard.json", {**scripted_report(), "split": "test"})

        def bad_otel(folder: pathlib.Path) -> None:
            report = otel_report()
            report["datasets"][0]["engines"][1]["queries"][0]["split"] = "test"
            write(folder / "retrieval-otel-demo" / "report.json", report)

        def scripted_without_split(folder: pathlib.Path) -> None:
            report = scripted_report()
            del report["split"]
            write(folder / "agent-tasks" / "hard.json", report)

        def agent_without_split(folder: pathlib.Path) -> None:
            write(folder / "agent-llm" / "standard.sonnet.mcp.json", agent_report(["nesso"], 3, split=None))

        for name, change in (
            ("a scripted agent report on the test split", bad_scripted),
            ("a test row in the otel demo report", bad_otel),
            ("a scripted agent report without a split", scripted_without_split),
            ("an agent report without a split", agent_without_split),
            ("a test row in merged", test_row_in_merged),
            ("more scored queries than dev queries", too_many_queries),
            ("an agent report on the test split", bad_agent_split),
            ("engine checks on another split", bad_checks_split),
            ("a raw report of another split", bad_raw),
        ):
            with self.subTest(name), tempfile.TemporaryDirectory() as temp:
                root = pathlib.Path(temp)
                folder = make_folder(root)
                change(folder)
                out = root / "out" / "page.md"
                code, stdout, error = run(folder, out)
                self.assertEqual(code, 1)
                self.assertEqual(stdout, "")
                self.assertIn("dev-split guard", error)
                self.assertFalse(out.exists())
                self.assertFalse(out.parent.exists())

    def test_refuses_missing_machine_and_unreadable_input(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            folder = make_folder(root)
            (folder / "machine.json").unlink()
            out = root / "page.md"
            code, _, error = run(folder, out)
            self.assertEqual(code, 1)
            self.assertIn("machine.json is missing", error)
            self.assertFalse(out.exists())
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            folder = make_folder(root)
            (folder / "retrieval" / "merged" / "2k.json").write_text("{not json", encoding="utf-8")
            code, _, error = run(folder, root / "page.md")
            self.assertEqual(code, 1)
            self.assertFalse((root / "page.md").exists())
            self.assertIn("2k.json", error)

    def lean_folder(self, root: pathlib.Path) -> pathlib.Path:
        """A folder that ran full, then lean: three agent reports belong to the lean plan, two are leftovers."""
        folder = make_folder(root)
        phases = [item for item in STATUS["phases"] if not item["name"].startswith("agent-llm")]
        phases += [
            phase("agent-llm.standard.sonnet.mcp"),
            phase("agent-llm.long-log.sonnet.builtin", NOT_IN_PROFILE, "not in the lean profile plan of this run", usage_limit_sessions=3),
            phase("agent-llm.hard.opus.mcp", NOT_IN_PROFILE, "not in the lean profile plan of this run", usage_limit_sessions=0),
        ]
        groups = {
            "fallback": {"arms": ["nesso-builtin", "builtin"], "repeats": 1, "sets": ["standard"]},
            "opus": {"arms": [], "repeats": 0, "sets": []},
            "sonnet": {"arms": ["nesso", "grep", "xerj"], "repeats": 1, "sets": ["standard", "hard"]},
        }
        write(folder / "status.json", {**STATUS, "phases": phases, "profile": "lean", "model_phases": groups})
        write(folder / "agent-llm" / "hard.opus.mcp.json", agent_report(["nesso", "grep"], 1, tasks_file="hard_tasks.jsonl"))
        return folder

    def test_profile_and_repeats_in_the_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            page = self.render(self.lean_folder(pathlib.Path(temp)))
        self.assertIn("| Profile | lean |", page)
        self.assertIn("| Sonnet repeats | 1 (sets: standard, hard; arms: nesso, grep, xerj) |", page)
        self.assertIn("| Opus repeats | none (no sessions) |", page)
        self.assertIn("| Fallback repeats | 1 (sets: standard; arms: nesso-builtin, builtin) |", page)
        self.assertLess(page.index("| Profile | lean |"), page.index("## Phases"))

    def test_a_folder_without_a_profile_says_not_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            page = self.render(make_folder(pathlib.Path(temp)))
        for label in ("Profile", "Sonnet repeats", "Opus repeats", "Fallback repeats"):
            self.assertIn(f"| {label} | not recorded |", page)
        self.assertNotIn("| Profile | full |", page)

    def test_profile_is_read_from_report_json_when_status_json_has_none(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            folder = make_folder(pathlib.Path(temp))
            write(folder / "report.json", {"development_only": True, "phases": [], "profile": "full",
                                           "model_phases": {"sonnet": {"arms": ["nesso"], "repeats": 3, "sets": ["hard"]}}})
            page = self.render(folder)
        self.assertIn("| Profile | full |", page)
        self.assertIn("| Sonnet repeats | 3 (sets: hard; arms: nesso) |", page)
        self.assertIn("| Opus repeats | not recorded |", page)

    def test_leftover_reports_are_not_part_of_the_profile(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            page = self.render(self.lean_folder(pathlib.Path(temp)))
        tables = page.split("## Agent sessions")[1].split("### From an earlier run with another profile")[0]
        self.assertIn("| standard | nesso |", tables)
        self.assertNotIn("long-log", tables)
        self.assertNotIn("| hard | nesso |", tables)  # the opus report
        fallback = page.split("## Fallback rate")[1].split("## Zero network")[0]
        self.assertNotIn("long-log", fallback)
        self.assertIn("Fallback rate:", fallback)
        left = page.split("### From an earlier run with another profile")[1].split("## Fallback rate")[0]
        self.assertIn("| agent-llm/hard.opus.mcp.json | agent-llm.hard.opus.mcp |", left)
        self.assertIn("| agent-llm/long-log.sonnet.builtin.json | agent-llm.long-log.sonnet.builtin |", left)
        self.assertIn("| agent-llm.hard.opus.mcp | not in profile |", page)  # the phases table keeps the marker
        self.assertNotIn("| agent-llm.hard.opus.mcp | not run |", page)
        self.assertIn("summed over the agent-llm phases: 0.", page)  # leftovers add no reruns
        self.assertNotIn("Resolved model ids | claude-test-1, ", page)

    def test_lean_page_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            first = self.render(self.lean_folder(pathlib.Path(temp)))
            second = self.render(pathlib.Path(temp) / "nesso-9.8.7")
        self.assertEqual(first, second)
        self.assertNotIn(temp, first)

    def test_no_verdict_words(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            page = self.render(make_folder(pathlib.Path(temp)))
        self.assertIsNone(re.search(r"verdict|winner|pass/fail|threshold|\bfail|\bpass(?!\s+bar)|\bbest\b|\bbeats?\b", page, re.I))
        self.assertIn("no pass bar", page)


if __name__ == "__main__":
    unittest.main()
