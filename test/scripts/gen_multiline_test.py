"""Tests for scripts/gen-multiline and the multi-line trace query sets.

The query files test/eval/queries/java_traces.jsonl and python_traces.jsonl are
written from the tables below and the generator's own truth, never by hand:
every label is looked up in the regenerated log. `python3 test/scripts/gen_multiline_test.py
--write-queries` rewrites the two files after a deliberate change (then run
scripts/check-multiline-split --update).
"""

import csv
import functools
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
GEN = ROOT / "scripts" / "gen-multiline"
EVAL = ROOT / "scripts" / "eval-retrieval"
QUERIES = ROOT / "test" / "eval" / "queries"


def load(path: pathlib.Path, name: str):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


gen = load(GEN, "gen_multiline")
ev = load(EVAL, "eval_retrieval_for_multiline")

# What each query asks and how its label is found. Token queries (root, trace,
# method) are labelled with every record that has a line holding the token;
# "noise" queries are single-line controls labelled with the lines holding the
# token; paraphrase and cause queries are labelled with every record of the
# listed kinds, or with the listed cause.
SETS = {
    "java_traces": {
        "log": "JavaTraces_2k.log",
        "title": "Java stack traces",
        "exact_id": [
            ("root", "storage-timeout", 0), ("root", "missing-settings", 0), ("root", "retry-exhausted", 0),
            ("root", "rejected-task", 0), ("root", "report-denied", 0),
            ("method", "updateOrder"), ("method", "readBlock"), ("method", "buildAddress"),
            ("trace", "null-address", 0), ("trace", "bad-quantity", 1),
            ("noise", 3), ("noise", 40),
        ],
        "paraphrase": [
            ("the order change could not be stored", ["storage-timeout"]),
            ("stale prices were used because the lookup did not work", ["cache-timeout"]),
            ("the service failed to read its configuration at startup", ["missing-settings"]),
            ("a customer profile page did not render", ["null-address"]),
            ("an invoice file was ignored during import", ["bad-invoice-file"]),
            ("the overnight synchronisation stopped trying", ["retry-exhausted"]),
            ("the worker pool refused new work", ["rejected-task"]),
            ("an order line carried an unusable amount", ["bad-quantity"]),
            ("an incoming event was not processed", ["wrong-message-type"]),
            ("a generated report was not saved", ["report-denied"]),
        ],
        "cause": [
            ("a remote server did not respond within the time limit", ["network-timeout"]),
            ("a file that should exist was not found on disk", ["missing-file"]),
            ("a value that should have been set was empty", ["null-reference"]),
            ("a data file contained syntax that could not be parsed", ["bad-json"]),
            ("the other side hung up in the middle of a transfer", ["connection-closed"]),
            ("all workers were busy and the waiting list was full", ["queue-full"]),
            ("text that is not a whole number was given as a quantity", ["invalid-number"]),
            ("a message had a different type than the handler expected", ["wrong-type"]),
            ("the process lacked the rights to write the file", ["permission-denied"]),
            ("the connection attempt timed out", ["network-timeout"]),
        ],
    },
    "python_traces": {
        "log": "PythonTraces_2k.log",
        "title": "Python tracebacks",
        "exact_id": [
            ("root", "cache-refused", 0), ("root", "batch-missing", 0), ("root", "bad-settings-file", 0),
            ("root", "worker-silent", 0), ("root", "missing-price", 0),
            ("method", "price_line"), ("method", "read_rows"), ("method", "unit_price"),
            ("trace", "bad-quantity", 0), ("trace", "zero-quantity", 1),
            ("noise", 3), ("noise", 40),
        ],
        "paraphrase": [
            ("the invoice could not be put together", ["missing-price"]),
            ("an order line was turned down", ["bad-quantity"]),
            ("the price cache could not be read", ["cache-refused"]),
            ("a request for a customer organisation failed", ["unknown-tenant"]),
            ("the data import was stopped", ["batch-missing"]),
            ("the settings file was not accepted", ["bad-settings-file"]),
            ("a price could not be calculated", ["zero-quantity"]),
            ("counting the stock did not work", ["stock-none"]),
            ("the answer to a background job never came", ["worker-silent"]),
            ("the report could not be stored", ["report-denied"]),
        ],
        "cause": [
            ("a lookup used a key that is not in the table", ["missing-key"]),
            ("a number was zero or negative where it must be positive", ["invalid-value"]),
            ("nothing was listening on the port of the server", ["connection-refused"]),
            ("the requested organisation is not registered", ["unknown-record"]),
            ("the input file does not exist", ["missing-file"]),
            ("the settings text is not valid JSON", ["bad-json"]),
            ("a number was divided by zero", ["division-by-zero"]),
            ("a missing value was added to a number", ["type-error"]),
            ("a worker did not reply within thirty seconds", ["timeout"]),
            ("the account may not write to that folder", ["permission-denied"]),
        ],
    },
}
HEADERS = {
    "java_traces": "Java stack traces mixed into service log lines (scripts/gen-multiline, JavaTraces_2k.log).",
    "python_traces": "Python tracebacks mixed into service log lines (scripts/gen-multiline, PythonTraces_2k.log).",
}


@functools.cache
def generated() -> dict[str, bytes]:
    return gen.generate()


def log_lines(name: str) -> list[str]:
    return generated()[SETS[name]["log"]].decode("ascii").splitlines()


def truth(name: str) -> dict:
    return json.loads(generated()[SETS[name]["log"].removesuffix(".log") + ".truth.json"])


def holding(lines: list[str], token: str) -> list[int]:
    return [number for number, line in enumerate(lines, start=1) if ev.contains_whole_token(line, token)]


def record_events(name: str, line_numbers: list[int]) -> list[str]:
    """Ids of the records that own the given lines."""
    events = {
        record["id"]
        for record in truth(name)["records"]
        for number in line_numbers
        if record["first_line"] <= number <= record["last_line"]
    }
    return sorted(events)


def build_queries(name: str) -> list[dict]:
    spec = SETS[name]
    lines = log_lines(name)
    records = truth(name)["records"]
    rows: list[dict] = []
    for index, entry in enumerate(spec["exact_id"], start=1):
        kind = entry[0]
        if kind in ("root", "trace"):
            record = [r for r in records if r["kind"] == entry[1]][entry[2]]
            token = record[kind]
        elif kind == "method":
            token = entry[1]
        else:
            token = truth(name)["request_lines"][entry[1]]["req"]
        found = holding(lines, token)
        if kind == "noise":
            label = {"relevant_lines": found}
        else:
            label = {"relevant_events": record_events(name, found)}
        rows.append({"id": "exact_%02d" % index, "class": "exact_id", "query": token, **label})
    for class_name, key in (("paraphrase", "kind"), ("cause", "cause")):
        for index, (text, wanted) in enumerate(spec[class_name], start=1):
            events = sorted(r["id"] for r in records if r[key] in wanted)
            rows.append({"id": "%s_%02d" % (class_name, index), "class": class_name, "query": text, "relevant_events": events})
    for row in rows:
        row["split"] = "multiline"
    return rows


def render_queries(name: str) -> str:
    head = (
        f"# Queries for scripts/eval-retrieval on {HEADERS[name]}\n"
        "# Every query is \"split\":\"multiline\": scored only at release with --split multiline, never while tuning.\n"
        "# exact_id and the other classes use relevant_events (every line of a matching record) except the two\n"
        "# single-line controls, which use relevant_lines. Labels come from the generator's truth.\n"
        "# Frozen by scripts/check-multiline-split. Not the published benchmark.\n"
    )
    body = "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in build_queries(name))
    return head + body


class GeneratorTest(unittest.TestCase):
    def test_output_is_reproducible_and_matches_the_committed_checksums(self) -> None:
        first = gen.generate()
        self.assertEqual(first, gen.generate())
        committed = gen.read_checksums()
        self.assertEqual(sorted(first), sorted(committed))
        for name, data in first.items():
            self.assertEqual(hashlib.sha256(data).hexdigest(), committed[name], name)

    def test_output_does_not_depend_on_the_hash_seed(self) -> None:
        for seed in ("0", "1", "12345"):
            with tempfile.TemporaryDirectory() as temp:
                done = subprocess.run(
                    [sys.executable, str(GEN), "--check"],
                    env={**os.environ, "PYTHONHASHSEED": seed},
                    capture_output=True,
                    text=True,
                    check=False,
                    cwd=temp,
                )
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_writes_files_to_a_directory_and_check_does_not(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            done = subprocess.run([sys.executable, str(GEN), "--check", "--out-dir", str(directory / "a")], capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertFalse((directory / "a").exists())
            done = subprocess.run([sys.executable, str(GEN), "--out-dir", str(directory / "b")], capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            for name, data in generated().items():
                self.assertEqual((directory / "b" / name).read_bytes(), data)

    def test_generation_is_fast(self) -> None:
        started = time.monotonic()
        gen.generate()
        self.assertLess(time.monotonic() - started, 2.0)

    def test_shape_of_each_log(self) -> None:
        stamp = re.compile(r"^2023-03-14 \d\d:\d\d:\d\d,\d{3} (INFO|DEBUG|WARN|ERROR) ")
        for name in SETS:
            data = generated()[SETS[name]["log"]]
            text = data.decode("ascii")
            self.assertTrue(text.endswith("\n"))
            lines = text.splitlines()
            self.assertEqual(len(lines), 2000, name)
            self.assertNotIn("", lines)
            self.assertFalse(any(line != line.rstrip() for line in lines))
            records = truth(name)["records"]
            self.assertEqual(len(records), 100, name)
            kinds = [r["kind"] for r in records]
            self.assertEqual({kinds.count(kind) for kind in kinds}, {10}, name)
            rows = list(csv.DictReader(io.StringIO(generated()[SETS[name]["log"] + "_structured.csv"].decode("ascii"))))
            self.assertEqual([int(row["LineId"]) for row in rows], list(range(1, 2001)))
            owned = set()
            for record in records:
                span = range(record["first_line"], record["last_line"] + 1)
                self.assertGreater(len(span), 1)
                self.assertEqual({rows[n - 1]["EventId"] for n in span}, {record["id"]})
                self.assertRegex(lines[record["first_line"] - 1], stamp)
                self.assertIn("trace=" + record["trace"], lines[record["first_line"] - 1])
                # No timestamp on the lines after the header: they are the rest of the record.
                self.assertFalse(any(stamp.match(lines[n - 1]) for n in span[1:]))
                owned.update(span)
            for number, line in enumerate(lines, start=1):
                if number not in owned:
                    self.assertRegex(line, stamp)
                    self.assertRegex(rows[number - 1]["EventId"], r"^N\d\d$")

    def test_records_use_the_documented_formats(self) -> None:
        java = log_lines("java_traces")
        self.assertTrue(any(line.startswith("Caused by: ") for line in java))
        self.assertTrue(any(re.match(r"^\t\.\.\. \d+ more$", line) for line in java))
        self.assertTrue(any(re.match(r"^\tat [\w.$/<>]+\([A-Za-z]+\.java:\d+\)$", line) for line in java))
        python = log_lines("python_traces")
        self.assertIn("Traceback (most recent call last):", python)
        self.assertIn("The above exception was the direct cause of the following exception:", python)
        self.assertIn("During handling of the above exception, another exception occurred:", python)
        self.assertTrue(any(re.match(r'^  File "/[\w/.]+\.py", line \d+, in \w+$', line) for line in python))

    def test_java_stacks_are_consistent(self) -> None:
        lines = log_lines("java_traces")
        for record in truth("java_traces")["records"]:
            body = lines[record["first_line"] : record["last_line"]]
            segments: list[list[str]] = []
            for line in body:
                if not line.startswith("\t"):
                    segments.append([])
                segments[-1].append(line)
            self.assertTrue(segments[0][0] and not segments[0][0].startswith("Caused by"))
            stack: list[str] = []
            for index, segment in enumerate(segments):
                frames = [line for line in segment if line.startswith("\tat ")]
                more = [int(m.group(1)) for line in segment if (m := re.match(r"^\t\.\.\. (\d+) more$", line))]
                if index == 0:
                    self.assertEqual(more, [])
                    full = frames
                else:
                    self.assertTrue(segment[0].startswith("Caused by: "))
                    self.assertEqual(len(more), 1)
                    shared = stack[len(stack) - more[0] :]
                    # The cause is wrapped by the frame just above the shared ones: same method, earlier line.
                    caught = stack[len(stack) - more[0] - 1]
                    self.assertEqual(frames[-1].split("(")[0], caught.split("(")[0])
                    self.assertNotEqual(frames[-1], caught)
                    self.assertFalse(any("Thread.run(" in frame for frame in frames))
                    full = frames + shared
                self.assertEqual(segment[-1].startswith("\t... "), index > 0)
                # Thread.run is the bottom frame of every full stack and appears once.
                self.assertTrue(full[-1].startswith("\tat java.base/java.lang.Thread.run("), record["id"])
                self.assertEqual(sum("Thread.run(" in frame for frame in full), 1)
                stack = full

    def test_python_chains_are_in_order_with_plausible_lines(self) -> None:
        direct = "The above exception was the direct cause of the following exception:"
        implicit = "During handling of the above exception, another exception occurred:"
        lines = log_lines("python_traces")
        chained = 0
        for record in truth("python_traces")["records"]:
            body = lines[record["first_line"] : record["last_line"]]
            blocks: list[list[str]] = [[]]
            links: list[str] = []
            for line in body:
                if line in (direct, implicit):
                    links.append(line)
                    blocks.append([])
                else:
                    blocks[-1].append(line)
            self.assertEqual(len(blocks), len(links) + 1)
            chained += len(links)
            seen: dict[tuple[str, str], tuple[str, int]] = {}
            for index, block in enumerate(blocks):
                self.assertEqual(block[0], "Traceback (most recent call last):")
                self.assertFalse(block[-1].startswith((" ", "Traceback")))
                code_lines = [line for line in block if line.startswith("    ")]
                # `raise X from exc` is how a direct cause is written; a plain raise in an except
                # block is how an implicit context arises.
                if index > 0:
                    self.assertEqual("from exc" in code_lines[-1], links[index - 1] == direct, record["id"])
                for number, line in enumerate(block):
                    found = re.match(r'^  File "(.+)", line (\d+), in (\w+)$', line)
                    if not found:
                        continue
                    path, func, line_number, code = found.group(1), found.group(3), int(found.group(2)), block[number + 1]
                    if path.startswith("/usr/lib/"):
                        continue
                    if (path, func) in seen:
                        before_code, before = seen[(path, func)]
                        if before_code == code:
                            self.assertEqual(line_number, before, record["id"])
                        else:
                            self.assertIn(line_number - before, range(1, 7), record["id"])
                    seen[(path, func)] = (code, line_number)
        self.assertEqual(chained, 90)

    def test_content_is_neutral(self) -> None:
        allowed = re.compile(r"^(10\.\d+\.\d+\.\d+|192\.0\.2\.\d+|198\.51\.100\.\d+|203\.0\.113\.\d+)$")
        for name in SETS:
            text = "\n".join(log_lines(name))
            for address in re.findall(r"(?<![\w.])\d+\.\d+\.\d+\.\d+(?![\w.])", text):
                self.assertRegex(address, allowed)
            for host in re.findall(r"\b[a-z]+-\d{3}\.(\w+)\b", text):
                self.assertIn(host, ("example", "internal"))
        for line in log_lines("java_traces"):
            if line.startswith("\tat "):
                self.assertRegex(line, r"^\tat (com\.example\.|org\.example\.|java\.base/)")
        for line in log_lines("python_traces"):
            if line.startswith("  File "):
                self.assertRegex(line, r'^  File "(/srv/app/|/usr/lib/python3\.11/)')

    def test_each_record_has_a_root_value_away_from_its_header(self) -> None:
        for name in SETS:
            lines = log_lines(name)
            for record in truth(name)["records"]:
                found = holding(lines, record["root"])
                self.assertTrue(found, record["root"])
                self.assertTrue(all(record["first_line"] < n <= record["last_line"] for n in found))
                self.assertEqual(holding(lines, record["trace"]), [record["first_line"]])


class QueryTest(unittest.TestCase):
    def test_committed_query_files_are_what_the_truth_gives(self) -> None:
        for name in SETS:
            committed = (QUERIES / f"{name}.jsonl").read_text(encoding="utf-8")
            self.assertEqual(committed, render_queries(name), name)

    def test_counts_split_and_loading(self) -> None:
        for name in SETS:
            queries = ev.load_queries(QUERIES / f"{name}.jsonl")
            counts = {c: sum(q.class_name == c for q in queries) for c in ("exact_id", "paraphrase", "cause")}
            self.assertEqual(counts, {"exact_id": 12, "paraphrase": 10, "cause": 10}, name)
            self.assertEqual({q.split for q in queries}, {"multiline"}, name)
            self.assertEqual(sum(q.relevant_lines is not None for q in queries), 2, name)

    def test_labels_validate_against_the_generated_logs(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            for filename, data in generated().items():
                (directory / filename).write_bytes(data)
            for name in SETS:
                log = directory / SETS[name]["log"]
                queries = ev.load_queries(QUERIES / f"{name}.jsonl")
                lines = ev.read_log_lines(log)
                events = ev.load_event_ids(directory / (SETS[name]["log"] + "_structured.csv"))
                ev.assert_line_id_alignment(log, events, lines)
                ev.validate_relevant_lines(queries, log, lines)
                ev.validate_relevant_events(queries, events, directory / "x.csv")
                for query in queries:
                    if query.relevant_lines is not None:
                        self.assertEqual(sorted(query.relevant_lines), holding(lines, query.query), query.id)
                        continue
                    relevant = {n for n, event in events.items() if event in query.relevant_events}
                    if query.class_name == "exact_id":
                        # Every line holding the token is inside a labelled record, and
                        # the record has more lines than the token does.
                        self.assertTrue(set(holding(lines, query.query)) <= relevant, query.id)
                        self.assertGreater(len(relevant), len(holding(lines, query.query)), query.id)


if __name__ == "__main__":
    if "--write-queries" in sys.argv:
        for set_name in SETS:
            (QUERIES / f"{set_name}.jsonl").write_text(render_queries(set_name), encoding="utf-8")
            print(f"wrote {set_name}.jsonl")
        raise SystemExit(0)
    unittest.main()
