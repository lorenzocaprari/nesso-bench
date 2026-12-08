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
LONG = ROOT / "test" / "eval" / "long-log"
NEEDLES = ROOT / "test" / "eval" / "needles" / "bgl.jsonl"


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


def line(message: str) -> str:
    return f"1 2005.01.01 R00-M0-N0 2005-01-01-00.00.00.000000 R00-M0-N0 RAS KERNEL FATAL {message}"


def write_needles(path: pathlib.Path, *categories: str) -> None:
    out = ["# fixture"]
    for tag in categories:
        for kind, text in (("kw", f"{tag} terse terms"), ("sym", f"{tag} an operator's description")):
            out.append(json.dumps({"id": f"{tag.lower()}_{kind}", "class": "keyword" if kind == "kw" else "symptom", "alert": tag, "meaning": f"{tag} means", "query": text}))
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


class ShippedFilesTest(unittest.TestCase):
    def test_the_queries_are_the_symptom_queries_of_the_needle_file(self) -> None:
        derive = load("derive-hard-labels")
        self.assertEqual(derive.main(["--check-long-log-inputs"]), 0)
        needles = [row for row in rows(NEEDLES) if row["class"] == "symptom"]
        queries = rows(LONG / "queries" / "long_log.jsonl")
        self.assertEqual(len(queries), 27)
        self.assertEqual([(q["id"], q["query"], q["fault"]) for q in queries], [(n["id"], n["query"], n["alert"]) for n in needles])
        self.assertEqual({q["class"] for q in queries}, {"symptom"})
        self.assertEqual({q["split"] for q in queries}, {"dev"})
        self.assertEqual({tuple(q["datasets"]) for q in queries}, {("bgl1m",)})
        faults = json.loads((LONG / "faults.json").read_text(encoding="utf-8"))["faults"]
        self.assertEqual([fault["id"] for fault in faults], [q["fault"] for q in queries])

    def test_the_manifest_pins_are_the_ones_of_fetch_loghub(self) -> None:
        derive = load("derive-hard-labels")
        manifest = json.loads((LONG / "manifest.json").read_text(encoding="utf-8"))
        bgl = manifest["sources"]["bgl"]
        self.assertEqual(manifest["status"], "captured")
        self.assertEqual(bgl["window"], "3200001:1000000")
        self.assertEqual((bgl["log_sha256"], bgl["labels_sha256"]), derive.window_pins(derive.LONG_WINDOW))
        self.assertIn("CC-BY-4.0", bgl["license"])

    def test_the_task_file_holds_one_dev_task_per_symptom_query(self) -> None:
        queries = rows(LONG / "queries" / "long_log.jsonl")
        tasks = rows(LONG / "tasks" / "long_log_tasks.jsonl")
        skipped = [text for text in (LONG / "tasks" / "long_log_tasks.jsonl").read_text(encoding="utf-8").splitlines() if text.startswith("# skipped")]
        self.assertEqual(skipped, [])
        self.assertEqual([task["id"] for task in tasks], [q["id"].replace("_", "-") + "-bgl1m" for q in queries])
        for task in tasks:
            self.assertEqual((task["dataset"], task["split"]), ("bgl1m", "dev"))
            self.assertNotIn("relevant_token", task)
            self.assertEqual(task["grep"]["max_lines"], 10)
        self.assertFalse(any(task["id"].split("-")[-2] == "kw" for task in tasks))


class DeriveTest(unittest.TestCase):
    def test_only_the_symptom_queries_are_read_and_a_category_has_one(self) -> None:
        derive = load("derive-hard-labels")
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "n.jsonl"
            write_needles(path, "APPTO", "KERNMC")
            symptoms = derive.needle_symptoms(path)
            self.assertEqual([row["id"] for row in symptoms], ["appto_sym", "kernmc_sym"])
            query_text, fault_text = derive.long_log_inputs(path)
            queries = [json.loads(text) for text in query_text.splitlines() if not text.startswith("#")]
            self.assertEqual([q["fault"] for q in queries], ["APPTO", "KERNMC"])
            self.assertEqual({(q["class"], q["split"]) for q in queries}, {("symptom", "dev")})
            self.assertNotIn("terse terms", query_text)
            self.assertEqual([f["meaning"] for f in json.loads(fault_text)["faults"]], ["APPTO means", "KERNMC means"])
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({"id": "again_sym", "class": "symptom", "alert": "APPTO", "meaning": "m", "query": "q"}) + "\n")
            with self.assertRaisesRegex(derive.DeriveError, "more than one symptom"):
                derive.needle_symptoms(path)

    def test_the_inputs_check_finds_drift(self) -> None:
        derive = load("derive-hard-labels")
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            write_needles(directory / "n.jsonl", "APPTO")
            paths = {"needles": directory / "n.jsonl", "queries": directory / "q.jsonl", "faults": directory / "f.json"}
            self.assertEqual(derive.long_log_inputs_command(write=False, **paths), 1)  # nothing written yet
            self.assertEqual(derive.long_log_inputs_command(write=True, **paths), 0)
            self.assertEqual(derive.long_log_inputs_command(write=False, **paths), 0)
            paths["queries"].write_text(paths["queries"].read_text(encoding="utf-8").replace("operator", "edited"), encoding="utf-8")
            self.assertEqual(derive.long_log_inputs_command(write=False, **paths), 1)
            write_needles(paths["needles"], "APPTO", "KERNMC")  # a needle added after the files were written
            self.assertEqual(derive.long_log_inputs_command(write=True, **paths), 0)
            self.assertEqual(derive.long_log_inputs_command(write=False, **paths), 0)
            write_needles(paths["needles"], "APPTO")
            self.assertEqual(derive.long_log_inputs_command(write=False, **paths), 1)

    def fixture(self, derive, directory: pathlib.Path, tags: list[str]) -> pathlib.Path:
        bench = directory / "bench"
        bench.mkdir()
        (bench / derive.LONG_LOG).write_text("\n".join(line(f"message {n}") for n in range(len(tags))) + "\n", encoding="utf-8")
        (bench / derive.LONG_LABELS).write_text("\n".join(tags) + "\n", encoding="ascii")
        pins = (derive.sha256_of(bench / derive.LONG_LOG), derive.sha256_of(bench / derive.LONG_LABELS))
        derive.WINDOW_LINES = len(tags)  # the fixture stands in for the pinned window
        derive.window_pins = lambda window=derive.BGL_WINDOW: pins
        return bench

    def test_labels_are_the_tagged_lines_and_an_absent_category_is_empty(self) -> None:
        derive = load("derive-hard-labels")
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            write_needles(directory / "n.jsonl", "APPTO", "KERNMC", "MMCS")
            bench = self.fixture(derive, directory, ["-", "KERNMC", "-", "KERNMC", "APPTO"])
            labels = derive.derive_long_log(bench, directory / "out", directory / "n.jsonl")
            faults = labels["faults"]
            self.assertEqual(sorted(faults), ["APPTO", "KERNMC", "MMCS"])
            self.assertEqual(faults["KERNMC"]["bgl1m_lines"], [2, 4])
            self.assertEqual(faults["APPTO"]["bgl1m_lines"], [5])
            self.assertEqual((faults["MMCS"]["status"], faults["MMCS"]["bgl1m_lines"]), ("captured", []))
            self.assertEqual(json.loads((directory / "out" / "labels.json").read_text(encoding="utf-8")), labels)
            self.assertEqual((directory / "out" / derive.LONG_LOG).read_bytes(), (bench / derive.LONG_LOG).read_bytes())
            again = derive.derive_long_log(bench, directory / "again", directory / "n.jsonl")
            self.assertEqual(again, labels)

    def test_a_window_of_the_wrong_length_or_off_its_pin_is_refused(self) -> None:
        derive = load("derive-hard-labels")
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            write_needles(directory / "n.jsonl", "APPTO")
            bench = self.fixture(derive, directory, ["-", "APPTO", "-"])
            derive.WINDOW_LINES = 2
            with self.assertRaisesRegex(derive.DeriveError, "window mismatch: .* has 3 lines, the window has 2"):
                derive.derive_long_log(bench, directory / "out", directory / "n.jsonl")
            derive.WINDOW_LINES = 3
            derive.derive_long_log(bench, directory / "out", directory / "n.jsonl")
            (bench / derive.LONG_LABELS).write_text("-\nAPPTO\nAPPTO\n", encoding="ascii")
            with self.assertRaisesRegex(derive.DeriveError, "sha256 pin"):
                derive.derive_long_log(bench, directory / "out", directory / "n.jsonl")
            with self.assertRaisesRegex(derive.DeriveError, "missing"):
                derive.derive_long_log(directory / "nowhere", directory / "out", directory / "n.jsonl")

    def test_the_real_pins_are_known_to_fetch_loghub(self) -> None:
        derive = load("derive-hard-labels")
        log_pin, labels_pin = derive.window_pins(derive.LONG_WINDOW)
        self.assertEqual((len(log_pin), len(labels_pin)), (64, 64))
        self.assertEqual(derive.WINDOW_LINES, 1_000_000)


class GeneratorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="long-log-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.eat = load("eval-agent-tasks")
        derive = load("derive-hard-labels")
        write_needles(self.tmp / "n.jsonl", "APPTO", "KERNMC", "MMCS")
        query_text, _ = derive.long_log_inputs(self.tmp / "n.jsonl")
        self.queries = self.tmp / "queries.jsonl"
        self.queries.write_text(query_text, encoding="utf-8")
        self.data = self.tmp / "data"
        self.data.mkdir()
        messages = ["machine check interrupt", "link training failed", "machine check interrupt", "waiting for the job", "all fine"]
        (self.data / derive.LONG_LOG).write_text("\n".join(line(m) for m in messages) + "\n", encoding="utf-8")
        faults = {
            "KERNMC": {"status": "captured", "bgl1m_lines": [1, 3]},
            "APPTO": {"status": "captured", "bgl1m_lines": [4]},
            "MMCS": {"status": "captured", "bgl1m_lines": []},  # the category is absent from the window
        }
        (self.data / "labels.json").write_text(json.dumps({"source_sha256": "0" * 64, "faults": faults}), encoding="utf-8")
        self.out = self.tmp / "tasks.jsonl"

    def run_cli(self, *flags: str) -> subprocess.CompletedProcess[str]:
        argv = [sys.executable, str(ROOT / "scripts" / "eval-agent-tasks"), *flags, "--queries", str(self.queries), "--tasks-out", str(self.out), "--data-dir", str(self.data)]
        return subprocess.run(argv, capture_output=True, text=True, check=False)

    def test_a_task_per_symptom_query_and_none_for_an_empty_category(self) -> None:
        completed = self.run_cli("--write-tasks")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("wrote 2 tasks", completed.stderr)
        text = self.out.read_text(encoding="utf-8")
        self.assertIn("# Agent tasks on a labelled 1,000,000-line window of the BGL log.", text)
        self.assertIn("# skipped (empty relevant set): mmcs-sym-bgl1m", text)
        tasks = rows(self.out)
        self.assertEqual([task["id"] for task in tasks], ["appto-sym-bgl1m", "kernmc-sym-bgl1m"])
        for task in tasks:
            self.assertEqual((task["dataset"], task["split"]), ("bgl1m", "dev"))
            self.assertEqual(task["steps"], [{"tool": "search", "query": next(q["query"] for q in rows(self.queries) if q["id"] == task["id"][:-6].replace("-", "_")), "top_k": 10, "index": "bgl_loghub2_1m.nesso"}])
        self.assertEqual(tasks[0]["grep"], {"pattern": "appto", "fixed": True, "ignore_case": True, "max_lines": 10})

    def test_check_tasks_passes_then_finds_drift(self) -> None:
        self.assertEqual(self.run_cli("--write-tasks").returncode, 0)
        self.assertEqual(self.run_cli("--check-tasks").returncode, 0)
        self.out.write_text(self.out.read_text(encoding="utf-8").replace('"max_lines":10', '"max_lines":11', 1), encoding="utf-8")
        drift = self.run_cli("--check-tasks")
        self.assertEqual(drift.returncode, 1)
        self.assertIn("is not what --write-tasks writes", drift.stderr)
        self.assertEqual(self.run_cli("--write-tasks").returncode, 0)
        labels = json.loads((self.data / "labels.json").read_text(encoding="utf-8"))
        labels["faults"]["MMCS"]["bgl1m_lines"] = [2]  # a category that now has a line makes a task, so the file drifts
        (self.data / "labels.json").write_text(json.dumps(labels), encoding="utf-8")
        self.assertEqual(self.run_cli("--check-tasks").returncode, 1)

    def test_a_category_missing_from_the_labels_is_an_error_not_a_silent_skip(self) -> None:
        labels = json.loads((self.data / "labels.json").read_text(encoding="utf-8"))
        del labels["faults"]["MMCS"]
        (self.data / "labels.json").write_text(json.dumps(labels), encoding="utf-8")
        completed = self.run_cli("--write-tasks")
        self.assertEqual(completed.returncode, 2)
        self.assertIn("not captured", completed.stderr)

    def test_the_symptom_class_and_dataset_are_accepted_by_the_reader(self) -> None:
        self.assertEqual(len(self.eat.read_queries(self.queries)), 3)
        self.assertIn("bgl1m", self.eat.DATASETS)


if __name__ == "__main__":
    unittest.main()
