import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check-otel-demo-split"
TEST_SPLIT_DIGESTS = ("test/eval/test-split.sha256", "test/eval/heldout-split.sha256")


def check(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), "--root", str(root), *args], capture_output=True, text=True, check=False)


def copy_data(directory: pathlib.Path) -> pathlib.Path:
    target = directory / "test" / "eval"
    target.mkdir(parents=True)
    shutil.copytree(ROOT / "test" / "eval" / "otel-demo", target / "otel-demo")
    shutil.copyfile(ROOT / "test" / "eval" / "otel-demo-split.sha256", target / "otel-demo-split.sha256")
    return directory


def query(number: int, kind: str = "cause", split: str = "dev", fault: str = "payment-failure") -> str:
    row = {"id": f"q-{kind}-{number}", "class": kind, "query": f"query {number}", "fault": fault, "split": split}
    return json.dumps(row)


def five(kind: str = "cause") -> list[str]:
    return [query(number, kind, "test" if number == 5 else "dev") for number in range(1, 6)]


class CheckOtelDemoSplitTest(unittest.TestCase):
    def test_committed_digest_matches(self) -> None:
        # The check CI relies on: the committed fault rules and test queries are the frozen ones.
        completed = check(ROOT)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertRegex(completed.stdout, r"ok: 3 test queries, 7 faults match test/eval/otel-demo-split.sha256")

    def test_committed_queries_are_the_captured_ones(self) -> None:
        rows = [
            json.loads(line)
            for line in (ROOT / "test" / "eval" / "otel-demo" / "queries" / "otel_demo.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")
        ]
        self.assertEqual(len(rows), 15)
        for kind in ("exact_id", "paraphrase", "cause"):
            splits = [row["split"] for row in rows if row["class"] == kind]
            self.assertEqual(splits, ["dev", "dev", "dev", "dev", "test"], kind)
        faults = json.loads((ROOT / "test" / "eval" / "otel-demo" / "faults.json").read_text(encoding="utf-8"))["faults"]
        self.assertEqual(len(faults), 7)
        # The query set is still the three faults that had lines in the first capture.
        # ad-manual-gc, payment-unreachable and cart-failure now have lines but no queries yet;
        # intl-shipping-slowdown (rare) left no line in this capture.
        without = {"ad-manual-gc", "payment-unreachable", "cart-failure", "intl-shipping-slowdown"}
        self.assertEqual({row["fault"] for row in rows}, {fault["id"] for fault in faults} - without)

    def test_zero_queries_is_valid(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = copy_data(pathlib.Path(temp))
            (root / "test" / "eval" / "otel-demo" / "queries" / "otel_demo.jsonl").write_text("# no queries yet\n", encoding="utf-8")
            # The committed digest covers the committed test queries, so dropping them is a change until --update.
            self.assertEqual(check(root).returncode, 1)
            self.assertEqual(check(root, "--update").returncode, 0)
            self.assertIn("0 test queries", (root / "test" / "eval" / "otel-demo-split.sha256").read_text(encoding="utf-8"))
            self.assertEqual(check(root).returncode, 0)
            shutil.rmtree(root / "test" / "eval" / "otel-demo" / "queries")
            self.assertEqual(check(root).returncode, 0)

    def test_a_missing_digest_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = copy_data(pathlib.Path(temp))
            (root / "test" / "eval" / "otel-demo-split.sha256").unlink()
            failed = check(root)
            self.assertEqual(failed.returncode, 1)
            self.assertIn("--update", failed.stderr)

    def test_changing_a_fault_rule_fails_until_updated(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = copy_data(pathlib.Path(temp))
            path = root / "test" / "eval" / "otel-demo" / "faults.json"
            original = path.read_text(encoding="utf-8")
            path.write_text(original.replace("Payment request failed", "Payment request failed!", 1), encoding="utf-8")
            failed = check(root)
            self.assertEqual(failed.returncode, 1)
            self.assertIn("fault rules changed", failed.stderr)
            self.assertEqual(check(root, "--update").returncode, 0)
            self.assertEqual(check(root).returncode, 0)

    def test_test_queries_are_frozen_and_dev_queries_are_not(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = copy_data(pathlib.Path(temp))
            path = root / "test" / "eval" / "otel-demo" / "queries" / "otel_demo.jsonl"
            lines = five()
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assertEqual(check(root).returncode, 1)  # a new test query changes the digest
            self.assertEqual(check(root, "--update").returncode, 0)
            self.assertIn("1 test queries", (root / "test" / "eval" / "otel-demo-split.sha256").read_text(encoding="utf-8"))
            self.assertEqual(check(root).returncode, 0)
            # A dev query may be tuned freely.
            path.write_text("\n".join([lines[0].replace("query 1", "query one")] + lines[1:]) + "\n", encoding="utf-8")
            self.assertEqual(check(root).returncode, 0)
            # Editing the test query is a change.
            path.write_text("\n".join(lines[:4] + [lines[4].replace("query 5", "edited")]) + "\n", encoding="utf-8")
            self.assertEqual(check(root).returncode, 1)
            # So is dropping it.
            path.write_text("\n".join(lines[:4]) + "\n", encoding="utf-8")
            self.assertEqual(check(root).returncode, 1)

    def test_the_every_fifth_rule_is_enforced_per_class(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = copy_data(pathlib.Path(temp))
            path = root / "test" / "eval" / "otel-demo" / "queries" / "otel_demo.jsonl"
            # The second class is counted apart: its fifth is test even though the file's tenth line is.
            path.write_text("\n".join(five("cause") + five("exact_id")) + "\n", encoding="utf-8")
            self.assertEqual(check(root, "--update").returncode, 0)
            self.assertIn("2 test queries", (root / "test" / "eval" / "otel-demo-split.sha256").read_text(encoding="utf-8"))
            wrong = five()
            wrong[1] = query(2, "cause", "test")
            path.write_text("\n".join(wrong) + "\n", encoding="utf-8")
            failed = check(root, "--update")
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("must be split 'dev'", failed.stderr)

    def test_bad_queries_are_refused(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = copy_data(pathlib.Path(temp))
            path = root / "test" / "eval" / "otel-demo" / "queries" / "otel_demo.jsonl"
            cases = {
                "not json": "invalid JSON",
                json.dumps({"id": "a", "class": "cause", "query": "q", "split": "dev"}): "missing fault",
                query(1, "cause", "dev", "no-such-fault"): "not in",
                query(1, "recall"): "class must be",
            }
            for text, message in cases.items():
                path.write_text(text + "\n", encoding="utf-8")
                failed = check(root, "--update")
                self.assertNotEqual(failed.returncode, 0, text)
                self.assertIn(message, failed.stderr)
            path.write_text(query(1) + "\n" + query(1) + "\n", encoding="utf-8")
            self.assertIn("duplicate id", check(root, "--update").stderr)

    def test_it_does_not_touch_the_loghub_digests(self) -> None:
        before = {name: (ROOT / name).read_bytes() for name in TEST_SPLIT_DIGESTS}
        with tempfile.TemporaryDirectory() as temp:
            check(copy_data(pathlib.Path(temp)), "--update")
        self.assertEqual(before, {name: (ROOT / name).read_bytes() for name in TEST_SPLIT_DIGESTS})
        # And the existing checker still passes on this tree.
        completed = subprocess.run([sys.executable, str(ROOT / "scripts" / "check-test-split")], capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()
