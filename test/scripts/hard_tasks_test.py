import importlib.machinery
import importlib.util
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
HARD = ROOT / "test" / "eval" / "hard"


def load(name: str):
    path = ROOT / "scripts" / name
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


def rows(path: pathlib.Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]


def split_check(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    script = ROOT / "scripts" / "check-hard-split"
    return subprocess.run([sys.executable, str(script), "--root", str(root), *args], capture_output=True, text=True, check=False)


class ShippedFilesTest(unittest.TestCase):
    def test_digest_matches(self) -> None:
        completed = split_check(ROOT)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertRegex(completed.stdout, r"ok: 6 test queries, 15 faults match test/eval/hard-split.sha256")

    def test_queries_follow_the_split_rule_and_name_known_faults(self) -> None:
        queries = rows(HARD / "queries" / "hard.jsonl")
        faults = {fault["id"] for fault in json.loads((HARD / "faults.json").read_text(encoding="utf-8"))["faults"]}
        self.assertEqual(len({query["id"] for query in queries}), len(queries))
        for kind in ("paraphrase", "cause"):
            of_kind = [query for query in queries if query["class"] == kind]
            self.assertEqual(len(of_kind), 17, kind)
            self.assertEqual([query["split"] for query in of_kind].count("test"), 3, kind)
            for number, query in enumerate(of_kind, start=1):
                self.assertEqual(query["split"], "test" if number % 5 == 0 else "dev", query["id"])
        self.assertEqual({query["class"] for query in queries}, {"paraphrase", "cause"})
        for query in queries:
            self.assertIn(query["fault"], faults)
            self.assertIn(query["datasets"][0], ("otlp", "bgl"))
            self.assertLessEqual(len(query["query"].split()), 16)

    def test_task_file_matches_the_queries(self) -> None:
        queries = rows(HARD / "queries" / "hard.jsonl")
        tasks = rows(HARD / "tasks" / "hard_tasks.jsonl")
        wanted = [(f"{query['id'].replace('_', '-')}-{dataset}", query["fault"], query["split"]) for query in queries for dataset in query["datasets"]]
        self.assertEqual([(task["id"], task["fault"], task["split"]) for task in tasks], wanted)
        self.assertEqual(sum(task["split"] == "dev" for task in tasks), 28)
        for task in tasks:
            self.assertNotIn("relevant_token", task)
            self.assertEqual(task["steps"][0]["tool"], "search")
            self.assertEqual(task["grep"]["max_lines"], 10)

    def test_the_manifest_pins_the_window_of_fetch_loghub(self) -> None:
        derive = load("derive-hard-labels")
        log_pin, labels_pin = derive.window_pins()
        bgl = json.loads((HARD / "manifest.json").read_text(encoding="utf-8"))["sources"]["bgl"]
        self.assertEqual((bgl["log_sha256"], bgl["labels_sha256"]), (log_pin, labels_pin))


class SplitCheckTest(unittest.TestCase):
    def copy(self, directory: pathlib.Path) -> pathlib.Path:
        target = directory / "test" / "eval"
        target.mkdir(parents=True)
        shutil.copytree(HARD, target / "hard")
        shutil.copyfile(ROOT / "test" / "eval" / "hard-split.sha256", target / "hard-split.sha256")
        return directory

    def test_editing_a_test_query_fails_until_updated(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = self.copy(pathlib.Path(temp))
            path = root / "test" / "eval" / "hard" / "queries" / "hard.jsonl"
            lines = path.read_text(encoding="utf-8").splitlines()
            index = next(number for number, line in enumerate(lines) if '"split":"test"' in line)
            lines[index] = lines[index].replace('"query":"', '"query":"edited ', 1)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            failed = split_check(root)
            self.assertEqual(failed.returncode, 1)
            self.assertIn("--update", failed.stderr)
            self.assertEqual(split_check(root, "--update").returncode, 0)
            self.assertEqual(split_check(root).returncode, 0)

    def test_editing_a_dev_query_keeps_the_digest(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = self.copy(pathlib.Path(temp))
            path = root / "test" / "eval" / "hard" / "queries" / "hard.jsonl"
            lines = path.read_text(encoding="utf-8").splitlines()
            index = next(number for number, line in enumerate(lines) if '"split":"dev"' in line)
            lines[index] = lines[index].replace('"query":"', '"query":"edited ', 1)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assertEqual(split_check(root).returncode, 0)

    def test_changing_a_source_pin_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = self.copy(pathlib.Path(temp))
            path = root / "test" / "eval" / "hard" / "manifest.json"
            manifest = json.loads(path.read_text(encoding="utf-8"))
            manifest["sources"]["bgl"]["window"] = "1:100000"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            self.assertEqual(split_check(root).returncode, 1)

    def test_a_wrong_split_marker_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = self.copy(pathlib.Path(temp))
            path = root / "test" / "eval" / "hard" / "queries" / "hard.jsonl"
            path.write_text(path.read_text(encoding="utf-8").replace('"split":"test"', '"split":"dev"', 1), encoding="utf-8")
            failed = split_check(root)
            self.assertEqual(failed.returncode, 1)
            self.assertIn("must be split", failed.stderr)


class DeriveTest(unittest.TestCase):
    def test_bgl_faults_group_the_tagged_lines(self) -> None:
        derive = load("derive-hard-labels")
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "x.labels"
            path.write_text("-\nKERNMC\n-\nKERNMC\nAPPTO\n", encoding="ascii")
            faults = derive.bgl_faults(path, 5)
            self.assertEqual(sorted(faults), ["APPTO", "KERNMC"])
            self.assertEqual(faults["KERNMC"]["bgl_lines"], [2, 4])
            self.assertEqual(faults["KERNMC"]["status"], "captured")
            with self.assertRaises(derive.DeriveError):
                derive.bgl_faults(path, 4)

    def test_a_window_that_misses_its_pin_is_refused(self) -> None:
        derive = load("derive-hard-labels")
        with tempfile.TemporaryDirectory() as temp:
            bench = pathlib.Path(temp)
            (bench / "otel-demo").mkdir()
            (bench / derive.BGL_LOG).write_text("a\n", encoding="utf-8")
            (bench / derive.BGL_LABELS).write_text("-\n", encoding="utf-8")
            (bench / "otel-demo" / derive.OTLP_FILE).write_text("{}\n", encoding="utf-8")
            (bench / "otel-demo" / "labels.json").write_text('{"faults":{}}', encoding="utf-8")
            with self.assertRaisesRegex(derive.DeriveError, "sha256 pin"):
                derive.derive(bench, bench / "out")
            with self.assertRaisesRegex(derive.DeriveError, "missing"):
                derive.derive(bench / "nowhere", bench / "out")


class QueryCheckTest(unittest.TestCase):
    def write_data(self, directory: pathlib.Path, bgl_lines: list[str], tags: list[str]) -> None:
        otlp = [
            {"ts": "t", "service": "payment", "severity": "WARN", "body": "Payment request failed. Invalid token.", "trace_id": "", "attrs": {}},
            {"ts": "t", "service": "ad", "severity": "INFO", "body": "all fine", "trace_id": "", "attrs": {}},
        ]
        (directory / "otel_demo_otlp.jsonl").write_text("\n".join(json.dumps(item) for item in otlp) + "\n", encoding="utf-8")
        (directory / "BGL_loghub2_4100001_100000.log").write_text("\n".join(bgl_lines) + "\n", encoding="utf-8")
        faults: dict = {"payment-failure": {"status": "captured", "otlp_lines": [1], "container_lines": []}}
        for tag in sorted(set(tags) - {"-"}):
            faults[tag] = {"status": "captured", "bgl_lines": [number for number, item in enumerate(tags, start=1) if item == tag]}
        (directory / "labels.json").write_text(json.dumps({"source_sha256": "0" * 64, "faults": faults}), encoding="utf-8")

    def queries(self, directory: pathlib.Path, *rows: dict) -> pathlib.Path:
        path = directory / "queries.jsonl"
        path.write_text("\n".join(json.dumps(item) for item in rows) + "\n", encoding="utf-8")
        return path

    def query(self, number: int, text: str, fault: str, dataset: str) -> dict:
        return {"id": f"q_{number}", "class": "paraphrase", "query": text, "fault": fault, "datasets": [dataset], "split": "dev"}

    def line(self, message: str) -> str:
        return f"1 2005.01.01 R00-M0-N0 2005-01-01-00.00.00.000000 R00-M0-N0 RAS KERNEL FATAL {message}"

    def test_shared_words_and_untagged_twins_are_found(self) -> None:
        check = load("check-hard-queries")
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            self.write_data(
                directory,
                [self.line("machine check interrupt"), self.line("machine check interrupt"), self.line("link training failed")],
                ["KERNMC", "-", "-"],
            )
            queries = self.queries(
                directory,
                self.query(1, "the chip self diagnosis tripped", "KERNMC", "bgl"),
                self.query(2, "cannot reach the interrupts", "KERNMC", "bgl"),
                self.query(3, "a shopper was turned away, the credential was bad", "payment-failure", "otlp"),
                self.query(4, "an invalid credential", "payment-failure", "otlp"),
                self.query(5, "kernel panics", "KERNMC", "bgl"),
            )
            problems, report = check.check(queries, directory)
            self.assertEqual(len(report), 5)
            text = "\n".join(problems)
            self.assertIn("q_2 on bgl: shares interrupts", text)  # "interrupt" begins "interrupts"
            self.assertIn("q_4 on otlp: shares invalid", text)
            self.assertNotIn("q_1 on bgl: shares", text)
            self.assertNotIn("q_3 on otlp: shares", text)
            self.assertNotIn("q_5 on bgl: shares", text)  # the leading fields of a BGL line do not count
            self.assertIn("1 untagged lines have the same message", text)

    def test_a_clean_set_passes(self) -> None:
        check = load("check-hard-queries")
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            self.write_data(directory, [self.line("machine check interrupt"), self.line("link training failed")], ["KERNMC", "-"])
            queries = self.queries(directory, self.query(1, "the chip self diagnosis tripped", "KERNMC", "bgl"))
            problems, report = check.check(queries, directory)
            self.assertEqual(problems, [])
            self.assertEqual(len(report), 1)
            self.assertEqual(check.main(["--queries", str(queries), "--data-dir", str(directory)]), 0)

    def test_word_overlap_rules(self) -> None:
        check = load("check-hard-queries")
        self.assertTrue(check.overlaps("token", "token"))
        self.assertTrue(check.overlaps("list", "listing"))
        self.assertTrue(check.overlaps("communicating", "communication"))
        self.assertFalse(check.overlaps("pay", "payment"))  # under 4 characters does not begin a word
        self.assertFalse(check.overlaps("proxy", "idoproxy"))
        self.assertEqual(check.words("Why is the Chip OK, 1004?"), {"chip", "1004"})


class GeneratorTest(unittest.TestCase):
    def test_the_datasets_key_is_checked(self) -> None:
        eat = load("eval-agent-tasks")
        base = {"id": "q_1", "class": "cause", "query": "why", "fault": "f", "split": "dev"}
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "q.jsonl"
            for datasets, ok in ((["bgl"], True), (["otlp", "bgl"], True), (["nope"], False), ([], False), (["bgl", "bgl"], False), ("bgl", False)):
                path.write_text(json.dumps({**base, "datasets": datasets}) + "\n", encoding="utf-8")
                if ok:
                    self.assertEqual(eat.read_queries(path)[0]["datasets"], datasets)
                else:
                    with self.assertRaises(eat.UsageError):
                        eat.read_queries(path)

    def test_the_header_names_the_datasets_of_the_tasks(self) -> None:
        eat = load("eval-agent-tasks")
        task = {"id": "a", "fault": "f", "dataset": "bgl", "split": "dev", "grep": {}, "steps": []}
        self.assertIn("Agent tasks on a labelled 100,000-line window of the BGL log.", eat.render_tasks([task], [], "x"))
        other = {**task, "dataset": "otlp"}
        self.assertIn("Agent tasks on the OpenTelemetry demo fault logs and a labelled", eat.render_tasks([other, task], [], "x"))


if __name__ == "__main__":
    unittest.main()
