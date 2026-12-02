import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check-multiline-split"
FILES = ("java_traces", "python_traces")


def check(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), "--root", str(root), *args], capture_output=True, text=True, check=False)


def copy_queries(directory: pathlib.Path) -> pathlib.Path:
    shutil.copytree(ROOT / "test" / "eval", directory / "test" / "eval")
    return directory


def rows(path: pathlib.Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("{")]


class CheckMultilineSplitTest(unittest.TestCase):
    def test_committed_digest_matches(self) -> None:
        # The check CI relies on: the repository's multiline queries are the frozen ones.
        completed = check(ROOT)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertRegex(completed.stdout, r"ok: 64 multiline queries match test/eval/multiline-split.sha256")

    def test_only_the_trace_files_carry_the_multiline_split(self) -> None:
        for path in sorted((ROOT / "test" / "eval" / "queries").glob("*.jsonl")):
            splits = {row.get("split", "dev") for row in rows(path)}
            if path.stem in FILES:
                self.assertEqual(splits, {"multiline"}, path.name)
                self.assertEqual({row["class"] for row in rows(path)}, {"exact_id", "paraphrase", "cause"}, path.name)
            else:
                self.assertNotIn("multiline", splits, path.name)

    def test_changes_fail_until_updated(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = copy_queries(pathlib.Path(temp))
            path = root / "test" / "eval" / "queries" / "java_traces.jsonl"
            original = path.read_text(encoding="utf-8")
            target = next(line for line in original.splitlines() if line.startswith("{") and '"paraphrase"' in line)
            # Editing a query's text.
            path.write_text(original.replace(target, target.replace('"query":"', '"query":"edited ')), encoding="utf-8")
            failed = check(root)
            self.assertEqual(failed.returncode, 1)
            self.assertIn("multiline queries changed", failed.stderr)
            # Relabelling, dropping, and moving to dev are changes too.
            path.write_text(original.replace('"relevant_events":["T0003"', '"relevant_events":["T0004"', 1), encoding="utf-8")
            self.assertEqual(check(root).returncode, 1)
            path.write_text(original.replace(target + "\n", ""), encoding="utf-8")
            self.assertEqual(check(root).returncode, 1)
            path.write_text(original.replace(',"split":"multiline"', "", 1), encoding="utf-8")
            self.assertEqual(check(root).returncode, 1)
            # A reviewed change is made visible by --update.
            self.assertEqual(check(root, "--update").returncode, 0)
            self.assertEqual(check(root).returncode, 0)

    def test_other_splits_are_not_part_of_the_digest(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = copy_queries(pathlib.Path(temp))
            path = root / "test" / "eval" / "queries" / "hdfs_2k.jsonl"
            text = path.read_text(encoding="utf-8")
            dev = next(line for line in text.splitlines() if line.startswith("{") and '"split"' not in line)
            path.write_text(text.replace(dev, dev.replace('"query":"', '"query":"edited ')), encoding="utf-8")
            self.assertEqual(check(root).returncode, 0)

    def test_missing_digest_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = copy_queries(pathlib.Path(temp))
            (root / "test" / "eval" / "multiline-split.sha256").unlink()
            failed = check(root)
        self.assertEqual(failed.returncode, 1)
        self.assertIn("multiline-split.sha256", failed.stderr)

    def test_the_other_split_checks_are_untouched_by_multiline_queries(self) -> None:
        completed = subprocess.run([sys.executable, str(ROOT / "scripts" / "check-test-split")], capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()
