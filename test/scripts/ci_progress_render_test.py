import json
import pathlib
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
RENDER = ROOT / "scripts" / "ci-progress-render"
PROGRESS = ROOT / "docs" / "progress"
MIB = 2**20
CPU = "Test CPU"


def metrics(value: float) -> dict[str, float]:
    return {"mrr": value, "ndcg_at_10": value, "recall_at_10": value}


def entry(scores: list[float], prefix: str) -> dict:
    queries = [{"class": "cause", "id": f"{prefix}{i}", "metrics": metrics(score)} for i, score in enumerate(scores)]
    mean = sum(scores) / len(scores)
    bucket = {"class": "cause", "metrics": metrics(mean), "n": len(scores)}
    return {"by_class": [bucket], "overall": {"metrics": metrics(mean), "n": len(scores)}, "queries": queries}


def nesso(scores: list[float], prefix: str = "q") -> dict:
    return {"engine": "nesso", "modes": [{"mode": "auto", **entry(scores, prefix)}], "status": "ok"}


def other(name: str, scores: list[float], prefix: str = "q") -> dict:
    return {"engine": name, "status": "ok", **entry(scores, prefix)}


def quality(engines: list[dict], measure: dict | None = None) -> dict:
    report = {
        "datasets": [{"dataset": "hdfs-2k", "engines": engines, "query_count": 4}],
        "k": 10,
        "overall": {"engines": engines, "query_count": 4},
        "schema_version": 4,
    }
    if measure is not None:
        report["measure"] = measure
    return report


def timing(engines: list[dict], cpu: str = CPU) -> dict:
    return {"cpuModel": cpu, "nproc": 4, "repeat": 1, "datasets": [{"name": "hdfs-2k", "engines": engines}]}


def write(path: pathlib.Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def real_log() -> dict:
    command = {"ok": True, "exitCode": 0, "lines": 1000}
    return {
        "cpuModel": CPU,
        "nproc": 4,
        "cases": [
            {
                "corpus": "hdfs",
                "threads": "1",
                "query": "block replication",
                "lines": 1000,
                "inputBytes": MIB,
                "corpusBytes": 3 * MIB,
                "commands": [
                    {**command, "name": "index", "mode": None, "wallSeconds": 2.5, "peakRssBytes": 100 * MIB, "linesPerSecond": 400.0},
                    {**command, "name": "search", "mode": "auto", "wallSeconds": 0.75, "peakRssBytes": 50 * MIB, "linesPerSecond": 1333.3},
                ],
            }
        ],
    }


def measure_report() -> dict:
    return {
        "datasets": [],
        "kind": "needle",
        "measure": {
            "cpuModel": "Measure CPU",
            "nproc": 4,
            "repeat": 3,
            "threads": "1",
            "tool": {"nesso": "0.3.1"},
            "datasets": [
                {
                    "name": "window",
                    "logLines": 1000,
                    "logBytes": 2 * MIB,
                    "engines": [
                        {
                            "engine": "nesso",
                            "status": "ok",
                            "indexWallSeconds": 30.0,
                            "indexPeakRssBytes": 300 * MIB,
                            "timeToFirstResultSeconds": 31.0,
                            "modes": [{"mode": "auto", "queryWallSeconds": 4.0, "queryLatencyMedianSeconds": 0.5, "queryPeakRssBytes": 200 * MIB}],
                        },
                        {
                            "engine": "bm25",
                            "status": "ok",
                            "indexWallSeconds": 3.0,
                            "indexPeakRssBytes": 100 * MIB,
                            "timeToFirstResultSeconds": 3.1,
                            "queryWallSeconds": 2.0,
                            "queryLatencyMedianSeconds": 0.25,
                            "queryPeakRssBytes": 100 * MIB,
                        },
                        {
                            "engine": "grep",
                            "status": "ok",
                            "indexWallSeconds": None,
                            "indexPeakRssBytes": None,
                            "timeToFirstResultSeconds": 0.31,
                            "queryWallSeconds": 1.0,
                            "queryLatencyMedianSeconds": 0.1,
                            "queryPeakRssBytes": 50 * MIB,
                        },
                    ],
                }
            ],
        },
    }


def release_dir(base: pathlib.Path, rival_cpu: str = CPU) -> pathlib.Path:
    """A release folder with every report the renderer reads."""
    base.mkdir(parents=True, exist_ok=True)
    (base / "README.md").write_text("# test release\n", encoding="utf-8")
    write(base / "real-log-bench" / "real-log.json", real_log())
    write(base / "eval-retrieval" / "all_2k.json", quality([nesso([1.0] * 4), other("grep", [0.0] * 4), other("bm25", [0.5] * 4)]))
    write(base / "eval-retrieval-measure" / "measure-needle.json", measure_report())
    scorecard = base / "scorecard-smoke-nesso-baseline"
    write(scorecard / "machine.json", {"cpuModel": CPU, "nproc": 4, "nessoVersion": "0.3.1", "nessoSource": "release", "nessoBinarySha256": "ab" * 32})
    write(scorecard / "status.json", {"runs": []})
    nesso_timing = [
        {"engine": "nesso", "status": "ok", "indexWallSeconds": 10.0, "modes": [{"mode": "auto", "queryLatencyMedianSeconds": 0.2}]},
        {"engine": "grep", "status": "ok", "queryLatencyMedianSeconds": 0.01},
    ]
    write(scorecard / "raw" / "2k" / "nesso.json", quality([nesso([1.0] * 4), other("grep", [0.0] * 4)], timing(nesso_timing)))
    bm25_timing = [{"engine": "bm25", "status": "ok", "indexWallSeconds": 2.0, "queryLatencyMedianSeconds": 0.05}]
    write(scorecard / "raw" / "2k" / "bm25.json", quality([other("bm25", [0.75] * 4)], timing(bm25_timing)))
    ripgrep_timing = [{"engine": "ripgrep", "status": "ok", "queryLatencyMedianSeconds": 0.02}]
    write(scorecard / "raw" / "2k" / "ripgrep.json", quality([other("ripgrep", [0.0] * 4)], timing(ripgrep_timing, rival_cpu)))
    return base


def run(args: list[str], cwd: pathlib.Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(RENDER), *args], capture_output=True, text=True, check=False, cwd=cwd)


class CiProgressRenderTest(unittest.TestCase):
    def render(self, args: list[str], out: pathlib.Path, cwd: pathlib.Path | None = None) -> str:
        completed = run([*args, "--out", str(out)], cwd)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return out.read_bytes().decode("utf-8")

    def test_page(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            release = release_dir(directory / "0.3.1")
            page = self.render([f"0.3.1={release}"], directory / "page.md")
        lines = page.splitlines()
        self.assertEqual(lines[0], "# nesso 0.3.1 CI progress (development-only)")
        self.assertTrue(lines[2].startswith("**Development-only. Do not publish or quote as a benchmark result.**"), lines[2])
        for heading in (
            "## Sources",
            "## Real-log bench",
            "## Retrieval quality",
            "## Competitor quality margins",
            "## In-job speed ratios",
            "## Not yet measured",
            "## How this page is made",
        ):
            self.assertIn(f"\n{heading}\n", page)
        # Real-log: corpus over raw log is corpusBytes / inputBytes.
        self.assertIn("| corpus ÷ raw log | 3.00x |", page)
        self.assertIn("| index wall time (s) | 2.50 |", page)
        self.assertIn("| index lines/s | 400 |", page)
        self.assertIn("| index peak RSS (MiB) | 100.0 |", page)
        self.assertIn("| `search` dense wall time (s) | — |", page)
        # Quality, overall per ranker and nesso per class.
        self.assertIn("| nesso/auto | overall | 4 | 1.000 | 1.000 | 1.000 |", page)
        self.assertIn("| bm25 | overall | 4 | 0.500 | 0.500 | 0.500 |", page)
        self.assertIn("| nesso/auto | cause | 4 | 1.000 | 1.000 | 1.000 |", page)
        # Margins: the best rival in the eval report, and in the scorecard job.
        self.assertIn("| overall | overall | 4 | 1.000 | bm25 | 0.500 | +0.500 | +0.500 to +0.500 | win |", page)
        self.assertIn("| overall | overall | 4 | 1.000 | bm25 | 0.750 | +0.250 | +0.250 to +0.250 | win |", page)
        self.assertIn("Rivals in the same job: bm25, grep, ripgrep.", page)
        self.assertIn("Not in 0.3.1's CI snapshot, so not rivals here: diy-faiss,", page)
        # In-job ratios, measure: 30 / 3 and 0.5 / 0.1; grep has no index.
        self.assertIn("| Index wall time (s) | 30.00 | 3.00 | — | 10.00x | — |", page)
        self.assertIn("| Query latency, median (s) | 0.50 | 0.25 | 0.10 | 2.00x | 5.00x |", page)
        self.assertIn("| Query peak RSS (MiB) | 200.0 | 100.0 | 50.0 | 2.00x | 4.00x |", page)
        # In-job ratios, scorecard: 10 / 2, 0.2 / 0.01, 0.2 / 0.02; no opensearch or xerj report.
        self.assertIn("| 2k | 5.00x | 20.00x | 10.00x | — | — |", page)
        self.assertIn("One job on Test CPU, one sample per figure.", page)
        self.assertIn("| 0.3.1 | none |", page)
        self.assertIn(f"scripts/ci-progress-render 0.3.1={release}", page)

    def test_ratios_withheld_when_cpus_differ(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            release = release_dir(directory / "0.3.1", rival_cpu="Other CPU")
            page = self.render([f"0.3.1={release}"], directory / "page.md")
        self.assertIn("| 2k | withheld: CPUs differ | withheld: CPUs differ |", page)
        self.assertIn("recorded different CPUs (or none), so no ratio is shown: Other CPU, Test CPU.", page)
        self.assertNotIn("| 2k | 5.00x |", page)

    def test_two_releases_with_missing_reports(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            old = release_dir(directory / "old")
            new = directory / "new"
            # The newer release has quality only; the same query ids, nesso lower on every query.
            write(new / "eval-retrieval" / "all_2k.json", quality([nesso([0.5] * 4), other("grep", [0.0] * 4), other("bm25", [0.5] * 4)]))
            completed = run([f"0.4.0={new}", f"0.3.1={old}", "--out", str(directory / "page.md")])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            page = (directory / "page.md").read_text(encoding="utf-8")
            # Changed query ids: no paired interval.
            write(new / "eval-retrieval" / "all_2k.json", quality([nesso([0.5] * 4, "z"), other("bm25", [0.5] * 4, "z")]))
            changed = self.render([f"0.4.0={new}", f"0.3.1={old}"], directory / "changed.md")
        self.assertTrue(page.startswith("# nesso 0.4.0 CI progress (development-only)\n"))
        self.assertIn("This page shows nesso 0.4.0 beside 0.3.1,", page)
        self.assertIn("| measure | 0.4.0, 1 thread | 0.3.1, 1 thread |", page)
        self.assertIn("| index wall time (s) | not yet measured | 2.50 |", page)
        self.assertIn("| nesso/auto | overall | 4 | 0.500 | 0.500 | 0.500 | 1.000 | 1.000 | 1.000 | -0.500 | -0.500 to -0.500 | loss |", page)
        self.assertIn("| bm25 | overall | 4 | 0.500 | 0.500 | 0.500 | 0.500 | 0.500 | 0.500 | +0.000 | +0.000 to +0.000 | tie |", page)
        self.assertIn("Not yet measured: no eval-retrieval measure or Scorecard smoke report for 0.4.0.", page)
        self.assertIn(
            "| 0.4.0 | `real-log-bench/real-log.json`, `eval-retrieval-measure/measure-needle.json`, `scorecard-smoke-*/` |", page
        )
        self.assertIn("| 0.3.1 | none |", page)
        # No timing is divided across releases.
        self.assertNotIn("0.4.0 ÷", page)
        self.assertNotIn("÷ 0.3.1", page)
        self.assertIn("| nesso/auto | overall | 4 | 0.500 | 0.500 | 0.500 | 1.000 | 1.000 | 1.000 | -0.500 | query set changed | — |", changed)

    def test_deterministic_and_relative(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            release_dir(directory / "rel")
            first = self.render(["0.3.1=rel"], directory / "a.md", cwd=directory)
            second = self.render(["0.3.1=rel"], directory / "b.md", cwd=directory)
        self.assertEqual(first, second)
        self.assertNotIn(temp, first)
        self.assertIn("[0.3.1](../../rel/README.md)", first)
        self.assertIn("- `rel/real-log-bench/real-log.json`", first)

    def test_hygiene(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            release = release_dir(directory / "0.3.1")
            page = self.render([f"0.3.1={release}"], directory / "page.md")
        self.assertNotIn("\r", page)
        self.assertTrue(page.endswith("\n"))
        self.assertFalse(page.endswith("\n\n"))
        for number, line in enumerate(page.split("\n"), 1):
            self.assertEqual(line, line.rstrip(), f"trailing whitespace on line {number}")

    def test_check(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            release = release_dir(directory / "0.3.1")
            out = directory / "page.md"
            self.render([f"0.3.1={release}"], out)
            fresh = run([f"0.3.1={release}", "--out", str(out), "--check"])
            out.write_text(out.read_text(encoding="utf-8") + "stale\n", encoding="utf-8")
            stale = run([f"0.3.1={release}", "--out", str(out), "--check"])
            missing = run([f"0.3.1={release}", "--out", str(directory / "absent.md"), "--check"])
            self.assertFalse((directory / "absent.md").exists())
        self.assertEqual(fresh.returncode, 0, fresh.stderr)
        self.assertEqual(stale.returncode, 1)
        self.assertIn("stale", stale.stderr)
        self.assertEqual(missing.returncode, 1)

    def test_refuses_reserved_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            release = release_dir(pathlib.Path(temp) / "0.3.1")
            for out in (ROOT / "docs" / "results" / "ci-progress-test.md", ROOT / "results" / "ci-progress-test.md"):
                completed = run([f"0.3.1={release}", "--out", str(out)])
                self.assertEqual(completed.returncode, 2)
                self.assertIn("reserved", completed.stderr)
                self.assertFalse(out.exists())

    def test_bad_input(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            release = release_dir(directory / "0.3.1")
            (release / "eval-retrieval" / "all_2k.json").write_text("{not json", encoding="utf-8")
            malformed = run([f"0.3.1={release}", "--out", str(directory / "page.md")])
            bad_pair = run(["0.3.1", "--out", str(directory / "page.md")])
            absent = run([f"0.3.1={directory / 'absent'}", "--out", str(directory / "page.md")])
            twice = run([f"0.3.1={release}", f"0.3.1={release}", "--out", str(directory / "page.md")])
            (release / "scorecard-smoke-nesso-main").mkdir()
            (release / "scorecard-smoke-nesso-main" / "status.json").write_text("{}", encoding="utf-8")
            (release / "eval-retrieval" / "all_2k.json").unlink()
            two_scorecards = run([f"0.3.1={release}", "--out", str(directory / "page.md")])
            self.assertFalse((directory / "page.md").exists())
        self.assertEqual(malformed.returncode, 2)
        self.assertIn("malformed JSON", malformed.stderr)
        self.assertEqual(bad_pair.returncode, 2)
        self.assertEqual(absent.returncode, 2)
        self.assertIn("not a directory", absent.stderr)
        self.assertEqual(twice.returncode, 2)
        self.assertEqual(two_scorecards.returncode, 2)
        self.assertIn("more than one scorecard-smoke-*", two_scorecards.stderr)

    def test_committed_pages_are_fresh(self) -> None:
        pages = sorted(path for path in PROGRESS.glob("*.md") if path.name != "README.md")
        self.assertTrue(pages, "no page in docs/progress/")
        for page in pages:
            commands = [line for line in page.read_text(encoding="utf-8").splitlines() if line.startswith("scripts/ci-progress-render ")]
            self.assertEqual(len(commands), 1, f"{page.name}: expected one render command")
            args = shlex.split(commands[0])[1:]
            with tempfile.TemporaryDirectory() as temp:
                out = pathlib.Path(temp) / page.name
                completed = run([*args, "--out", str(out)], cwd=ROOT)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                self.assertEqual(
                    out.read_bytes(), page.read_bytes(), f"{page.relative_to(ROOT)} is stale: run {commands[0]}"
                )


if __name__ == "__main__":
    unittest.main()
