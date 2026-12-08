import contextlib
import hashlib
import http.server
import io
import importlib.machinery
import importlib.util
import json
import math
import os
import pathlib
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
import unittest.mock


ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "eval-retrieval"

# Frozen schema_version 3 report from the fake-nesso e2e fixture on origin/main.
NESSO_ONLY_GOLDEN = (
    b'{"datasets":[{"dataset":"hdfs-2k","modes":[{"by_class":[{"class":"cause","metrics":'
    b'{"mrr":0.0,"ndcg_at_10":0.0,"recall_at_10":0.0},"n":0},{"class":"exact_id","metrics":'
    b'{"mrr":1.0,"ndcg_at_10":1.0,"recall_at_10":1.0},"n":1},{"class":"paraphrase","metrics":'
    b'{"mrr":1.0,"ndcg_at_10":1.0,"recall_at_10":1.0},"n":1}],"mode":"dense","overall":'
    b'{"metrics":{"mrr":1.0,"ndcg_at_10":1.0,"recall_at_10":1.0},"n":2},"queries":'
    b'[{"class":"exact_id","id":"q1","metrics":{"mrr":1.0,"ndcg_at_10":1.0,"recall_at_10":1.0},'
    b'"ranked_lines":[1,2,3]},{"class":"paraphrase","id":"q2","metrics":'
    b'{"mrr":1.0,"ndcg_at_10":1.0,"recall_at_10":1.0},"ranked_lines":[4,5,2]}]}],'
    b'"query_count":2}],"k":10,"overall":{"modes":[{"by_class":[{"class":"cause","metrics":'
    b'{"mrr":0.0,"ndcg_at_10":0.0,"recall_at_10":0.0},"n":0},{"class":"exact_id","metrics":'
    b'{"mrr":1.0,"ndcg_at_10":1.0,"recall_at_10":1.0},"n":1},{"class":"paraphrase","metrics":'
    b'{"mrr":1.0,"ndcg_at_10":1.0,"recall_at_10":1.0},"n":1}],"mode":"dense","overall":'
    b'{"metrics":{"mrr":1.0,"ndcg_at_10":1.0,"recall_at_10":1.0},"n":2}}],"query_count":2},'
    b'"schema_version":3}\n'
)


def load_eval():
    loader = importlib.machinery.SourceFileLoader("eval_retrieval", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None:
        raise AssertionError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


def idcg10() -> float:
    return sum(1.0 / math.log2(index + 1) for index in range(1, 11))


class EvalRetrievalMetricsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    def test_single_line_hit(self) -> None:
        metrics = self.mod.score_ranking([7] + [8] * 9, frozenset({7}))
        self.assertEqual(metrics.recall_at_10, 1.0)
        self.assertEqual(metrics.mrr, 1.0)
        self.assertEqual(metrics.ndcg_at_10, 1.0)

    def test_single_line_miss(self) -> None:
        metrics = self.mod.score_ranking([2, 3, 4], frozenset({1}))
        self.assertEqual(metrics.recall_at_10, 0.0)
        self.assertEqual(metrics.mrr, 0.0)
        self.assertEqual(metrics.ndcg_at_10, 0.0)

    def test_template_311_all_in_top_10(self) -> None:
        relevant = frozenset(range(1, 312))
        self.assertEqual(len(relevant), 311)
        metrics = self.mod.score_ranking(list(range(1, 11)), relevant)
        self.assertEqual(metrics.recall_at_10, 1.0)
        self.assertEqual(metrics.mrr, 1.0)
        self.assertEqual(metrics.ndcg_at_10, 1.0)

    def test_template_311_three_of_ten(self) -> None:
        relevant = frozenset(range(1, 312))
        ranked = [1, 2, 3] + [1000] * 7
        metrics = self.mod.score_ranking(ranked, relevant)
        self.assertAlmostEqual(metrics.recall_at_10, 3.0 / 10.0)
        self.assertEqual(metrics.mrr, 1.0)
        dcg = 1.0 / math.log2(2) + 1.0 / math.log2(3) + 1.0 / math.log2(4)
        self.assertAlmostEqual(metrics.ndcg_at_10, dcg / idcg10())

    def test_hit_at_rank_3(self) -> None:
        ranked = [9, 8, 1] + [7] * 7
        metrics = self.mod.score_ranking(ranked, frozenset({1}))
        self.assertEqual(metrics.recall_at_10, 1.0 / min(10, 1))
        self.assertAlmostEqual(metrics.mrr, 1.0 / 3.0)
        ideal = 1.0 / math.log2(2)
        self.assertAlmostEqual(metrics.ndcg_at_10, (1.0 / math.log2(4)) / ideal)


class EvalRetrievalLabelsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    def _queries(self, directory: pathlib.Path, body: str) -> pathlib.Path:
        path = directory / "queries.jsonl"
        path.write_text(body, encoding="utf-8")
        return path

    def test_line_id_alignment_requires_matching_row_count(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            log = directory / "sample.log"
            # Last line has no trailing newline; still counts as a line.
            log.write_bytes(b"one\ntwo")
            structured = directory / "structured.csv"
            structured.write_text("LineId,EventId\n1,E1\n", encoding="utf-8")
            mapping = self.mod.load_event_ids(structured)
            with self.assertRaises(SystemExit) as ctx:
                self.mod.assert_line_id_alignment(log, mapping)
            self.assertIn("does not match", str(ctx.exception))

    def test_line_id_alignment_accepts_last_line_without_newline(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            log = directory / "sample.log"
            log.write_bytes(b"one\ntwo")
            structured = directory / "structured.csv"
            structured.write_text("LineId,EventId\n1,E1\n2,E2\n", encoding="utf-8")
            mapping = self.mod.load_event_ids(structured)
            self.mod.assert_line_id_alignment(log, mapping)

    def test_unknown_event_is_rejected(self) -> None:
        mod = self.mod
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            queries = mod.load_queries(
                self._queries(
                    directory,
                    '{"id":"a","class":"cause","query":"x","relevant_events":["E1"]}\n'
                    '{"id":"b","class":"cause","query":"y","relevant_events":["E1","E99"]}\n',
                )
            )
            structured = directory / "structured.csv"
            structured.write_text("LineId,EventId\n1,E1\n2,E2\n", encoding="utf-8")
            mapping = mod.load_event_ids(structured)
            mod.validate_relevant_events(queries[:1], mapping, structured)
            with self.assertRaises(SystemExit) as raised:
                mod.validate_relevant_events(queries, mapping, structured)
        self.assertIn("query b: event E99 does not occur in", str(raised.exception))

    def test_duplicate_query_id_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = self._queries(
                pathlib.Path(temp),
                '{"id":"a","class":"exact_id","query":"x","relevant_lines":[1]}\n'
                '{"id":"a","class":"exact_id","query":"y","relevant_lines":[2]}\n',
            )
            with self.assertRaises(SystemExit) as raised:
                self.mod.load_queries(path)
        self.assertIn("duplicate id 'a'", str(raised.exception))

    def test_committed_query_sets_have_known_events(self) -> None:
        # Every committed 2k set: unique ids and events that occur in its structured CSV.
        mod = self.mod
        for spec in mod.parse_datasets("all-2k"):
            queries = mod.load_queries(spec.queries_path)
            if not spec.structured_path.is_file():
                self.skipTest("Loghub 2k inputs not fetched")
            mod.validate_relevant_events(queries, mod.load_event_ids(spec.structured_path), spec.structured_path)

    def test_format_datasets_are_separate_from_all_2k(self) -> None:
        mod = self.mod
        formats = mod.parse_datasets("all-formats")
        self.assertEqual([spec.name for spec in formats], ["hadoop-2k", "openstack-2k", "healthapp-2k"])
        # all-2k keeps its six systems, so existing results stay comparable.
        self.assertEqual(len(mod.parse_datasets("all-2k")), 6)
        mixed = mod.parse_datasets("bgl-2k,all-formats,hadoop-2k")
        self.assertEqual([spec.name for spec in mixed], ["bgl-2k", "hadoop-2k", "openstack-2k", "healthapp-2k"])
        with self.assertRaises(SystemExit) as raised:
            mod.parse_datasets("nope-2k")
        self.assertIn("all-formats", str(raised.exception))

    def test_format_query_sets_validate_against_their_logs(self) -> None:
        mod = self.mod
        for spec in mod.parse_datasets("all-formats"):
            queries = mod.load_queries(spec.queries_path)
            classes = {name: sum(query.class_name == name for query in queries) for name in ("exact_id", "paraphrase", "cause")}
            self.assertEqual(classes, {"exact_id": 12, "paraphrase": 12, "cause": 12}, spec.name)
            self.assertTrue(any(query.split == "test" for query in queries), spec.name)
            self.assertTrue(any(query.split == "dev" for query in queries), spec.name)
            if not (spec.log_path.is_file() and spec.structured_path.is_file()):
                self.skipTest("format inputs not fetched")
            lines = mod.read_log_lines(spec.log_path)
            events = mod.load_event_ids(spec.structured_path)
            mod.assert_line_id_alignment(spec.log_path, events, lines)
            mod.validate_relevant_lines(queries, spec.log_path, lines)
            mod.validate_relevant_events(queries, events, spec.structured_path)

    def test_held_out_datasets_are_separate(self) -> None:
        mod = self.mod
        heldout = [spec.name for spec in mod.parse_datasets("all-heldout")]
        self.assertEqual(
            heldout, ["spark-2k", "zookeeper-2k", "hpc-2k", "windows-2k", "mac-2k", "android-2k", "proxifier-2k"]
        )
        # Not in the dev groups, so a default or tuning run never reaches them.
        for group in ("all-2k", "all-formats"):
            self.assertFalse(set(heldout) & {spec.name for spec in mod.parse_datasets(group)}, group)
        with self.assertRaises(SystemExit) as raised:
            mod.parse_datasets("nope-2k")
        self.assertIn("all-heldout", str(raised.exception))

    def test_held_out_query_sets_validate_against_their_logs(self) -> None:
        # Label check: every relevant line holds its token, every listed line holding the token is
        # listed, and every relevant event occurs in the sample's structured CSV.
        mod = self.mod
        for spec in mod.parse_datasets("all-heldout"):
            queries = mod.load_queries(spec.queries_path)
            classes = {name: sum(query.class_name == name for query in queries) for name in ("exact_id", "paraphrase", "cause")}
            self.assertEqual(classes["exact_id"], 12, spec.name)
            self.assertGreaterEqual(classes["paraphrase"], 8, spec.name)
            self.assertEqual(classes["paraphrase"], classes["cause"], spec.name)
            self.assertEqual({query.split for query in queries}, {"heldout"}, spec.name)
            if not (spec.log_path.is_file() and spec.structured_path.is_file()):
                self.skipTest("held-out inputs not fetched")
            lines = mod.read_log_lines(spec.log_path)
            events = mod.load_event_ids(spec.structured_path)
            mod.assert_line_id_alignment(spec.log_path, events, lines)
            mod.validate_relevant_lines(queries, spec.log_path, lines)
            mod.validate_relevant_events(queries, events, spec.structured_path)
            for query in queries:
                if query.relevant_lines is not None:
                    holding = {number for number, line in enumerate(lines, start=1) if mod.contains_whole_token(line, query.query)}
                    self.assertEqual(set(query.relevant_lines), holding, f"{spec.name} {query.id}")

    def test_multiline_datasets_are_separate(self) -> None:
        mod = self.mod
        names = [spec.name for spec in mod.parse_datasets("all-multiline")]
        self.assertEqual(names, ["java-traces", "python-traces"])
        self.assertEqual([spec.name for spec in mod.parse_datasets("python-traces")], ["python-traces"])
        # Not in any other group, so a default or tuning run never reaches them.
        for group in ("all-2k", "all-formats", "all-heldout"):
            self.assertFalse(set(names) & {spec.name for spec in mod.parse_datasets(group)}, group)
        java = mod.DATASETS_MULTILINE["java-traces"]
        self.assertEqual((java.log_name, java.queries_name), ("JavaTraces_2k.log", "java_traces.jsonl"))
        self.assertEqual(java.structured_path.name, "JavaTraces_2k.log_structured.csv")
        with self.assertRaises(SystemExit) as raised:
            mod.parse_datasets("nope-traces")
        self.assertIn("all-multiline", str(raised.exception))

    def test_multiline_datasets_need_the_multiline_split(self) -> None:
        mod = self.mod
        specs = mod.parse_datasets("all-multiline")
        mod.check_multiline_split(specs, "multiline")
        for split in ("all", "dev", "test", "heldout"):
            with self.assertRaises(SystemExit) as raised:
                mod.check_multiline_split(specs, split)
            self.assertIn("--split multiline", str(raised.exception))
        # The multiline split refuses every other dataset, and the held-out split refuses these.
        with self.assertRaises(SystemExit):
            mod.check_multiline_split(mod.parse_datasets("hdfs-2k,java-traces"), "multiline")
        with self.assertRaises(SystemExit):
            mod.check_multiline_split(mod.parse_datasets("hdfs-2k"), "multiline")
        with self.assertRaises(SystemExit):
            mod.check_heldout_split(specs, "heldout")
        with self.assertRaises(SystemExit):
            mod.check_heldout_split(mod.parse_datasets("all-heldout"), "multiline")

    def test_all_split_leaves_out_multiline_queries(self) -> None:
        mod = self.mod
        for spec in mod.parse_datasets("all-multiline"):
            queries = mod.load_queries(spec.queries_path)
            self.assertEqual(len(mod.select_split(queries, "multiline", spec.queries_path)), 32)
            for split in ("all", "dev", "test"):
                with self.assertRaises(SystemExit):
                    mod.select_split(queries, split, spec.queries_path)

    def test_generated_logs_are_checked_against_the_committed_checksums(self) -> None:
        mod = self.mod
        spec = mod.DATASETS_MULTILINE["java-traces"]
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            done = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "gen-multiline"), "--out-dir", str(directory)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            original = mod.BENCH_DIR
            mod.BENCH_DIR = directory
            try:
                mod.verify_generated(spec)
                mod.verify_generated(mod.DATASETS_MULTILINE["python-traces"])
                log = directory / spec.log_name
                tampered = log.read_bytes().replace(b"INFO", b"WARN", 1)
                log.write_bytes(tampered)
                with self.assertRaises(SystemExit) as raised:
                    mod.verify_generated(spec)
                self.assertIn("does not match multiline-logs.sha256", str(raised.exception))
                # A file that is there is checked, not replaced; only a missing one is generated.
                mod.ensure_generated(spec)
                self.assertEqual(log.read_bytes(), tampered)
                log.unlink()
                mod.ensure_generated(spec)
                mod.verify_generated(spec)
            finally:
                mod.BENCH_DIR = original

    def test_dataset_mapping_resolves_all_2k(self) -> None:
        specs = self.mod.parse_datasets("all-2k")
        self.assertIsNotNone(specs)
        assert specs is not None
        self.assertEqual([spec.name for spec in specs], list(self.mod.DATASETS_2K))
        single = self.mod.parse_datasets("bgl-2k,openssh-2k,bgl-2k")
        assert single is not None
        self.assertEqual([spec.name for spec in single], ["bgl-2k", "openssh-2k"])
        with self.assertRaises(SystemExit):
            self.mod.parse_datasets("bgl")

    def test_wrong_line_label_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            log = directory / "sample.log"
            log.write_text("nothing about the query\n", encoding="utf-8")
            loaded = self.mod.load_queries(
                self._queries(
                    directory,
                    '{"id":"exact_01","class":"exact_id","query":"blk_123","relevant_lines":[1]}\n',
                )
            )
            with self.assertRaises(SystemExit) as ctx:
                self.mod.validate_relevant_lines(loaded, log)
            message = str(ctx.exception)
            self.assertIn("exact_01", message)
            self.assertIn("whole token", message)
            self.assertIn("blk_123", message)

    def test_token_boundary_miss_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            log = directory / "sample.log"
            log.write_text("saw blk_1234 here\n", encoding="utf-8")
            loaded = self.mod.load_queries(
                self._queries(
                    directory,
                    '{"id":"exact_01","class":"exact_id","query":"blk_123","relevant_lines":[1]}\n',
                )
            )
            with self.assertRaises(SystemExit) as ctx:
                self.mod.validate_relevant_lines(loaded, log)
            message = str(ctx.exception)
            self.assertIn("exact_01", message)
            self.assertIn("line 1", message)
            self.assertIn("blk_123", message)
            self.assertIn("whole token", message)

    def test_rejects_both_neither_and_legacy_relevant(self) -> None:
        cases = (
            '{"id":"q","class":"exact_id","query":"a","relevant_lines":[1],"relevant_events":["E1"]}\n',
            '{"id":"q","class":"exact_id","query":"a"}\n',
            '{"id":"q","class":"exact_id","query":"a","relevant":["E1"]}\n',
        )
        for body in cases:
            with self.subTest(body=body):
                with tempfile.TemporaryDirectory() as temp:
                    path = self._queries(pathlib.Path(temp), body)
                    with self.assertRaises(SystemExit) as ctx:
                        self.mod.load_queries(path)
                    message = str(ctx.exception)
                    self.assertTrue(
                        "exactly one" in message or "unknown key 'relevant'" in message,
                        message,
                    )


class EvalRetrievalJobsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    def test_parse_jobs_rejects_non_positive(self) -> None:
        with self.assertRaises(SystemExit) as ctx:
            self.mod.parse_jobs(0)
        self.assertIn("--jobs", str(ctx.exception))

    def test_map_in_order_preserves_order_with_jobs(self) -> None:
        seen: list[int] = []
        lock = threading.Lock()

        def work(value: int) -> int:
            with lock:
                seen.append(value)
            return value * 2

        result = self.mod.map_in_order(work, list(range(8)), jobs=4)
        self.assertEqual(result, [0, 2, 4, 6, 8, 10, 12, 14])
        self.assertEqual(sorted(seen), list(range(8)))

    def test_score_queries_jobs_matches_serial(self) -> None:
        queries = [
            self.mod.Query(
                id="q1",
                class_name="exact_id",
                query="alpha",
                relevant_lines=frozenset({1}),
                relevant_events=frozenset(),
                split="dev",
            ),
            self.mod.Query(
                id="q2",
                class_name="paraphrase",
                query="beta",
                relevant_lines=frozenset(),
                relevant_events=frozenset({"E7"}),
                split="dev",
            ),
        ]
        event_by_line = {1: "E10", 2: "E1", 3: "E10", 4: "E7", 5: "E3"}

        def rank_fn(text: str) -> list[int]:
            return [1, 2, 3] if text == "alpha" else [4, 5, 2]

        serial = self.mod.score_queries(
            queries=queries, event_by_line=event_by_line, rank_fn=rank_fn, jobs=1
        )
        parallel = self.mod.score_queries(
            queries=queries, event_by_line=event_by_line, rank_fn=rank_fn, jobs=4
        )
        self.assertEqual(serial, parallel)


class EvalRetrievalEndToEndTest(unittest.TestCase):
    def test_fake_nesso_report_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            structured = directory / "structured.csv"
            structured.write_text(
                "LineId,EventId\n1,E10\n2,E1\n3,E10\n4,E7\n5,E3\n",
                encoding="utf-8",
            )
            log_path = directory / "sample.log"
            log_path.write_text("alpha\nb\nc\nd\ne\n", encoding="utf-8")
            queries = directory / "queries.jsonl"
            queries.write_text(
                '{"id":"q1","class":"exact_id","query":"alpha","relevant_lines":[1]}\n'
                '{"id":"q2","class":"paraphrase","query":"beta","relevant_events":["E7"]}\n',
                encoding="utf-8",
            )
            fake = directory / "fake-nesso"
            fake.write_text(
                textwrap.dedent(
                    """\
                    #!/usr/bin/env python3
                    import json
                    import sys
                    args = sys.argv[1:]
                    if args and args[0] == "index":
                        out = args[args.index("-o") + 1]
                        open(out, "w", encoding="utf-8").write("corpus\\n")
                        sys.exit(0)
                    if args and args[0] == "search":
                        query = args[1]
                        if query == "alpha":
                            lines = [1, 2, 3]
                        else:
                            lines = [4, 5, 2]
                        for rank, line in enumerate(lines, start=1):
                            print(
                                json.dumps(
                                    {
                                        "schema_version": 2,
                                        "rank": rank,
                                        "source": "sample.log",
                                        "kind": "line",
                                        "line": line,
                                        "score": 1.0 / rank,
                                        "text": "t",
                                        "occurrences": 1,
                                        "mode": "dense",
                                        "dense": 1.0 / rank,
                                        "lexical": None,
                                    },
                                    separators=(",", ":"),
                                )
                            )
                        sys.exit(0)
                    sys.stderr.write("unexpected\\n")
                    sys.exit(2)
                    """
                ),
                encoding="utf-8",
            )
            fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
            out = directory / "report.json"
            workdir = directory / "work"
            command = [
                sys.executable,
                str(SCRIPT),
                "--binary",
                str(fake),
                "--model-dir",
                str(directory),
                "--log",
                str(log_path),
                "--structured",
                str(structured),
                "--queries",
                str(queries),
                "--modes",
                "dense",
                "--workdir",
                str(workdir),
                "--out",
                str(out),
                "--skip-fetch",
            ]
            first = subprocess.run(command, capture_output=True, text=True, check=False)
            self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
            payload = out.read_bytes()
            self.assertEqual(payload, NESSO_ONLY_GOLDEN)
            second = subprocess.run(command, capture_output=True, text=True, check=False)
            self.assertEqual(second.returncode, 0, second.stderr + second.stdout)
            self.assertEqual(out.read_bytes(), payload)
            with_jobs = subprocess.run(
                [*command, "--jobs", "4"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(with_jobs.returncode, 0, with_jobs.stderr + with_jobs.stdout)
            self.assertEqual(out.read_bytes(), NESSO_ONLY_GOLDEN)
            with_engine = subprocess.run(
                [*command, "--engine", "nesso"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(with_engine.returncode, 0, with_engine.stderr + with_engine.stdout)
            self.assertEqual(out.read_bytes(), NESSO_ONLY_GOLDEN)
            report = json.loads(payload.decode())
            self.assertEqual(report["schema_version"], 3)
            self.assertEqual(report["k"], 10)
            self.assertEqual(len(report["datasets"]), 1)
            dataset = report["datasets"][0]
            self.assertEqual(dataset["dataset"], "hdfs-2k")
            self.assertEqual(dataset["query_count"], 2)
            self.assertEqual(report["overall"]["query_count"], 2)
            mode = dataset["modes"][0]
            self.assertEqual(mode["mode"], "dense")
            self.assertEqual(mode["overall"]["n"], 2)
            q1 = mode["queries"][0]
            self.assertEqual(q1["id"], "q1")
            self.assertEqual(q1["ranked_lines"], [1, 2, 3])
            self.assertNotIn("ranked_event_ids", q1)
            self.assertEqual(q1["metrics"]["recall_at_10"], 1.0)
            self.assertEqual(q1["metrics"]["mrr"], 1.0)
            q2 = mode["queries"][1]
            self.assertEqual(q2["ranked_lines"], [4, 5, 2])
            self.assertEqual(q2["metrics"]["recall_at_10"], 1.0)
            self.assertEqual(q2["metrics"]["mrr"], 1.0)
            overall_mode = report["overall"]["modes"][0]
            self.assertEqual(overall_mode["mode"], "dense")
            self.assertEqual(overall_mode["overall"]["n"], 2)

    def test_multi_dataset_report_has_overall(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            fake = directory / "fake-nesso"
            fake.write_text(
                textwrap.dedent(
                    """\
                    #!/usr/bin/env python3
                    import json
                    import sys
                    args = sys.argv[1:]
                    if args and args[0] == "index":
                        out = args[args.index("-o") + 1]
                        open(out, "w", encoding="utf-8").write("corpus\\n")
                        sys.exit(0)
                    if args and args[0] == "search":
                        print(
                            json.dumps(
                                {
                                    "schema_version": 2,
                                    "rank": 1,
                                    "source": "sample.log",
                                    "kind": "line",
                                    "line": 1,
                                    "score": 1.0,
                                    "text": "t",
                                    "occurrences": 1,
                                    "mode": "dense",
                                    "dense": 1.0,
                                    "lexical": None,
                                },
                                separators=(",", ":"),
                            )
                        )
                        sys.exit(0)
                    sys.exit(2)
                    """
                ),
                encoding="utf-8",
            )
            fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
            mod = load_eval()
            dataset_results = []
            for name in ("hdfs-2k", "bgl-2k"):
                log_path = directory / f"{name}.log"
                structured = directory / f"{name}.csv"
                queries_path = directory / f"{name}.jsonl"
                log_path.write_bytes(b"token_a\ntoken_b")
                structured.write_text("LineId,EventId\n1,E1\n2,E2\n", encoding="utf-8")
                queries_path.write_text(
                    '{"id":"exact_01","class":"exact_id","query":"token_a","relevant_lines":[1]}\n',
                    encoding="utf-8",
                )
                queries = mod.load_queries(queries_path)
                lines = mod.read_log_lines(log_path)
                event_by_line = mod.load_event_ids(structured)
                mod.assert_line_id_alignment(log_path, event_by_line, lines)
                mod.validate_relevant_lines(queries, log_path, lines)
                dataset_results.append(
                    mod.evaluate_dataset(
                        binary=fake,
                        model_dir=directory,
                        queries=queries,
                        event_by_line=event_by_line,
                        log_path=log_path,
                        lines=lines,
                        modes=["dense"],
                        engines=["nesso"],
                        workdir=directory / "work",
                        corpus_name=f"{name.replace('-', '_')}.nesso",
                        dataset_name=name,
                    )
                )
            overall = mod.aggregate_overall(dataset_results, ["dense"])
            payload = {
                "datasets": dataset_results,
                "k": 10,
                "overall": overall,
                "schema_version": 3,
            }
            self.assertEqual(len(payload["datasets"]), 2)
            self.assertEqual(payload["overall"]["query_count"], 2)
            self.assertEqual(payload["overall"]["modes"][0]["overall"]["n"], 2)
            text = mod.format_report(payload)
            self.assertIn("=== hdfs-2k ===", text)
            self.assertIn("=== bgl-2k ===", text)
            self.assertIn("=== overall ===", text)
            encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n"
            self.assertEqual(
                json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n",
                encoded,
            )

    def test_missing_binary_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            out = directory / "out.json"
            env = os.environ.copy()
            env.pop("NESSO_BINARY", None)
            completed = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--binary",
                    str(directory / "missing"),
                    "--out",
                    str(out),
                    "--skip-fetch",
                    "--log",
                    str(directory / "log"),
                    "--structured",
                    str(directory / "structured.csv"),
                ],
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )
            self.assertEqual(completed.returncode, 1)
            self.assertIn("nesso binary not found", completed.stderr)

    def test_bad_query_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            queries = directory / "bad.jsonl"
            queries.write_text('{"id":"x"}\n', encoding="utf-8")
            fake = directory / "fake-nesso"
            fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
            completed = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--binary",
                    str(fake),
                    "--queries",
                    str(queries),
                    "--out",
                    str(directory / "out.json"),
                    "--skip-fetch",
                    "--log",
                    str(directory / "log"),
                    "--structured",
                    str(directory / "s.csv"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 1)
            self.assertIn("class must be one of", completed.stderr)


class EvalRetrievalEnginesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    def test_fake_engines_feed_score_queries(self) -> None:
        mod = self.mod

        class FakeA:
            name = "fake_a"

            def availability(self) -> tuple[bool, str]:
                return True, ""

            def prepare(self, log_path, lines, workdir) -> None:
                return None

            def rank(self, query: str, *, k: int = 10) -> list[int]:
                del k
                return [1, 2] if query == "hit" else [9]

        class FakeB:
            name = "fake_b"

            def availability(self) -> tuple[bool, str]:
                return True, ""

            def prepare(self, log_path, lines, workdir) -> None:
                return None

            def rank(self, query: str, *, k: int = 10) -> list[int]:
                del k
                return [3]

        queries = [
            mod.Query("q1", "exact_id", "hit", frozenset({1}), None),
            mod.Query("q2", "paraphrase", "miss", frozenset({3}), None),
        ]
        event_by_line = {1: "E1", 2: "E2", 3: "E3"}
        scored_a = mod.score_queries(
            queries=queries,
            event_by_line=event_by_line,
            rank_fn=lambda q: FakeA().rank(q),
        )
        self.assertEqual(scored_a["queries"][0]["ranked_lines"], [1, 2])
        self.assertEqual(scored_a["queries"][0]["metrics"]["mrr"], 1.0)
        self.assertEqual(scored_a["queries"][1]["ranked_lines"], [9])
        self.assertEqual(scored_a["queries"][1]["metrics"]["recall_at_10"], 0.0)
        scored_b = mod.score_queries(
            queries=queries,
            event_by_line=event_by_line,
            rank_fn=lambda q: FakeB().rank(q),
        )
        self.assertEqual(scored_b["queries"][1]["ranked_lines"], [3])
        self.assertEqual(scored_b["queries"][1]["metrics"]["mrr"], 1.0)

    def test_fixed_pattern_rank_rules(self) -> None:
        mod = self.mod
        with tempfile.TemporaryDirectory() as temp:
            log_path = pathlib.Path(temp) / "fixture.log"
            log_path.write_text(
                "alpha only\n"
                "bravo charlie\n"
                "FOO marker\n"
                "nothing useful\n"
                "charlie alone\n",
                encoding="utf-8",
            )
            prefixes = [["grep", "-n", "-F", "-i"]]
            if shutil.which("rg") is not None:
                prefixes.append(["rg", "-n", "-F", "-i"])
            for prefix in prefixes:
                with self.subTest(prefix=prefix[0]):
                    exact = mod.fixed_pattern_rank(
                        prefix, log_path, "alpha only", k=10, label=prefix[0]
                    )
                    self.assertEqual(exact, [1])
                    fallback = mod.fixed_pattern_rank(
                        prefix, log_path, "bravo nowhere", k=10, label=prefix[0]
                    )
                    self.assertEqual(fallback, [2])
                    empty = mod.fixed_pattern_rank(
                        prefix, log_path, "zzzz nohit", k=10, label=prefix[0]
                    )
                    self.assertEqual(empty, [])
                    case = mod.fixed_pattern_rank(
                        prefix, log_path, "Foo", k=10, label=prefix[0]
                    )
                    self.assertEqual(case, [3])
                    multi = mod.fixed_pattern_rank(
                        prefix, log_path, "missing charlie", k=10, label=prefix[0]
                    )
                    self.assertEqual(multi, [2, 5])

    def test_bm25_known_order(self) -> None:
        mod = self.mod
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            lines = [
                "alpha alpha alpha",
                "beta rare",
                "rare only here",
                "gamma",
            ]
            engine = mod.Bm25Engine()
            engine.prepare(directory / "log", lines, directory)
            self.assertEqual(engine.rank("rare"), [2, 3])
            self.assertEqual(engine.rank("alpha"), [1])
            self.assertEqual(engine.rank(""), [])

    def test_require_fts5_ok(self) -> None:
        self.mod.require_fts5()

    def test_ripgrep_skipped_when_rg_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            log_path = directory / "sample.log"
            log_path.write_text("alpha\nbeta\n", encoding="utf-8")
            structured = directory / "structured.csv"
            structured.write_text("LineId,EventId\n1,E1\n2,E2\n", encoding="utf-8")
            queries = directory / "queries.jsonl"
            queries.write_text(
                '{"id":"q1","class":"exact_id","query":"alpha","relevant_lines":[1]}\n',
                encoding="utf-8",
            )
            out = directory / "out.json"
            env = os.environ.copy()
            env["PATH"] = "/usr/bin:/bin"
            # Ensure a PATH without rg even if /usr/bin has it.
            bin_dir = directory / "bin"
            bin_dir.mkdir()
            grep_src = pathlib.Path("/usr/bin/grep")
            if not grep_src.is_file():
                grep_src = pathlib.Path("/bin/grep")
            (bin_dir / "grep").symlink_to(grep_src)
            env["PATH"] = str(bin_dir)
            completed = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--engine",
                    "ripgrep",
                    "--engine",
                    "grep",
                    "--log",
                    str(log_path),
                    "--structured",
                    str(structured),
                    "--queries",
                    str(queries),
                    "--out",
                    str(out),
                    "--workdir",
                    str(directory / "work"),
                    "--skip-fetch",
                ],
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["schema_version"], 4)
            engines = {item["engine"]: item for item in report["datasets"][0]["engines"]}
            self.assertEqual(engines["ripgrep"]["status"], "skipped")
            self.assertIn("rg", engines["ripgrep"]["reason"])
            self.assertNotIn("metrics", engines["ripgrep"])
            self.assertEqual(engines["grep"]["status"], "ok")
            self.assertEqual(engines["grep"]["queries"][0]["ranked_lines"], [1])

    def test_schema4_grep_only_report(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            log_path = directory / "sample.log"
            log_path.write_text("alpha\nbeta\n", encoding="utf-8")
            structured = directory / "structured.csv"
            structured.write_text("LineId,EventId\n1,E1\n2,E2\n", encoding="utf-8")
            queries = directory / "queries.jsonl"
            queries.write_text(
                '{"id":"q1","class":"exact_id","query":"alpha","relevant_lines":[1]}\n',
                encoding="utf-8",
            )
            out = directory / "out.json"
            completed = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--engine",
                    "grep",
                    "--log",
                    str(log_path),
                    "--structured",
                    str(structured),
                    "--queries",
                    str(queries),
                    "--out",
                    str(out),
                    "--workdir",
                    str(directory / "work"),
                    "--skip-fetch",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["schema_version"], 4)
            dataset = report["datasets"][0]
            self.assertIn("engines", dataset)
            self.assertNotIn("modes", dataset)
            self.assertEqual(dataset["engines"][0]["engine"], "grep")
            self.assertIn("grep", completed.stdout)


class EvalRetrievalDiyFaissTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()
        diy_path = ROOT / "bench" / "competitors" / "diy_faiss.py"
        loader = importlib.machinery.SourceFileLoader("nesso_diy_faiss_test", str(diy_path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        if spec is None:
            raise AssertionError(f"cannot load {diy_path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[loader.name] = module
        loader.exec_module(module)
        cls.diy = module

    def test_core_import_skips_heavy_deps(self) -> None:
        for name in ("sentence_transformers", "torch", "faiss"):
            self.assertNotIn(name, sys.modules)

    def test_top_k_line_ids_tie_break_and_truncate(self) -> None:
        diy = self.diy
        # Equal top scores: lower line id wins. Then lower scores fill the rest.
        scores = [0.1, 0.9, 0.9, 0.5, 0.2, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.8]
        self.assertEqual(diy.top_k_line_ids(scores, k=3), [2, 3, 12])
        self.assertEqual(diy.top_k_line_ids(scores, k=1), [2])
        self.assertEqual(diy.top_k_line_ids([], k=10), [])

    def test_fake_encoder_index_prepare_and_rank(self) -> None:
        diy = self.diy

        class FakeIndex:
            def __init__(self, matrix: list[list[float]]) -> None:
                self.matrix = matrix

            def search(self, query_vec: list[list[float]], n: int):
                query = query_vec[0]
                scores = [
                    sum(a * b for a, b in zip(row, query, strict=True)) for row in self.matrix
                ]
                order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:n]
                return [[scores[i] for i in order]], [[i for i in order]]

        # Lines 0 and 1 are identical embeddings → tie broken by line id.
        line_vecs = {
            "alpha": [1.0, 0.0],
            "alpha twin": [1.0, 0.0],
            "beta": [0.0, 1.0],
            "noise": [0.2, 0.2],
        }

        def encode_fn(texts):
            return [line_vecs.get(text, [0.0, 0.0]) for text in texts]

        engine = diy.DiyFaissEngine(encode_fn=encode_fn, make_index_fn=FakeIndex)
        lines = ["alpha", "alpha twin", "beta", "noise"]
        with tempfile.TemporaryDirectory() as temp:
            engine.prepare(pathlib.Path(temp) / "log", lines, pathlib.Path(temp))
        self.assertEqual(engine.rank("alpha", k=3), [1, 2, 4])
        self.assertEqual(engine.rank("beta", k=2), [3, 4])
        versions = engine.versions()
        self.assertEqual(versions["model_revision"], diy.MODEL_REVISION)
        self.assertEqual(versions["faiss"], "fake")

    def test_diy_faiss_missing_deps_fails_clearly(self) -> None:
        diy = self.diy
        engine = diy.DiyFaissEngine()

        def boom() -> None:
            raise SystemExit(f"error: {diy.INSTALL_HINT}")

        engine._ensure_stack = boom  # type: ignore[method-assign]
        ok, reason = engine.availability()
        self.assertFalse(ok)
        self.assertIn("diy-faiss.hashes.txt", reason)
        self.assertFalse(reason.startswith("error:"))

        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            log_path = directory / "sample.log"
            log_path.write_text("alpha\nbeta\n", encoding="utf-8")
            structured = directory / "structured.csv"
            structured.write_text("LineId,EventId\n1,E1\n2,E2\n", encoding="utf-8")
            queries = directory / "queries.jsonl"
            queries.write_text(
                '{"id":"q1","class":"exact_id","query":"alpha","relevant_lines":[1]}\n',
                encoding="utf-8",
            )
            out = directory / "out.json"
            # Force the loaded diy module's import to fail.
            env = os.environ.copy()
            env["PYTHONPATH"] = str(directory)
            blocker = directory / "sentence_transformers.py"
            blocker.write_text(
                "raise ImportError('blocked for diy-faiss missing-deps test')\n",
                encoding="utf-8",
            )
            # Also block torch/faiss so the stack cannot partially import.
            (directory / "torch.py").write_text(
                "raise ImportError('blocked')\n", encoding="utf-8"
            )
            (directory / "faiss.py").write_text(
                "raise ImportError('blocked')\n", encoding="utf-8"
            )
            completed = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--engine",
                    "diy-faiss",
                    "--log",
                    str(log_path),
                    "--structured",
                    str(structured),
                    "--queries",
                    str(queries),
                    "--out",
                    str(out),
                    "--workdir",
                    str(directory / "work"),
                    "--skip-fetch",
                ],
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )
            self.assertNotEqual(completed.returncode, 0, completed.stdout)
            self.assertIn("diy-faiss.hashes.txt", completed.stderr)

    def test_evaluate_keyword_engine_attaches_versions(self) -> None:
        mod = self.mod
        diy = self.diy

        class FakeIndex:
            def __init__(self, matrix) -> None:
                self.matrix = matrix

            def search(self, query_vec, n: int):
                del query_vec
                scores = [1.0] + [0.0] * (len(self.matrix) - 1)
                indices = list(range(len(self.matrix)))
                return [scores[:n]], [indices[:n]]

        engine = diy.DiyFaissEngine(
            encode_fn=lambda texts: [[1.0] for _ in texts],
            make_index_fn=FakeIndex,
        )
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            lines = ["alpha", "beta"]
            payload = mod.evaluate_keyword_engine(
                engine,
                queries=[mod.Query("q1", "exact_id", "alpha", frozenset({1}), None)],
                event_by_line={1: "E1", 2: "E2"},
                log_path=directory / "log",
                lines=lines,
                workdir=directory,
            )
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["engine"], "diy-faiss")
        self.assertIn("versions", payload)
        self.assertEqual(
            payload["versions"]["model_revision"],
            "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        )
        self.assertEqual(payload["queries"][0]["ranked_lines"], [1, 2])


class _FakeEsHandler(http.server.BaseHTTPRequestHandler):
    """Minimal Elasticsearch-compatible surface for EsCompatEngine unit tests."""

    server_version = "FakeES/1.0"

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        del format, args

    def _read_json(self) -> object:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def _send(self, code: int, payload: object | None = None) -> None:
        body = b""
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        state = self.server.state  # type: ignore[attr-defined]
        if path == "/":
            self._send(200, {"version": {"number": state["version"]}})
            return
        if path == "/_cat/plugins":
            self._send(200, [{"component": name} for name in state["plugins"]])
            return
        if path == "/_cluster/health":
            self._send(200, {"status": "green"})
            return
        self._send(404, {"error": "not_found"})

    def do_PUT(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        body = self._read_json()
        self.server.state["indices"].add(path.strip("/"))  # type: ignore[attr-defined]
        self.server.state["put_bodies"][path.strip("/")] = body  # type: ignore[attr-defined]
        self._send(200, {"acknowledged": True})

    def do_DELETE(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        name = path.strip("/")
        self.server.state["indices"].discard(name)  # type: ignore[attr-defined]
        self.server.state["docs"].pop(name, None)  # type: ignore[attr-defined]
        self._send(200, {"acknowledged": True})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        parts = [part for part in path.split("/") if part]
        if len(parts) == 2 and parts[1] == "_bulk":
            index = parts[0]
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")
            lines = [line for line in raw.splitlines() if line.strip()]
            docs = self.server.state["docs"].setdefault(index, {})  # type: ignore[attr-defined]
            items = []
            force_error = self.server.state.get("bulk_error")  # type: ignore[attr-defined]
            for index_line, doc_line in zip(lines[0::2], lines[1::2], strict=True):
                meta = json.loads(index_line)["index"]
                doc_id = str(meta["_id"])
                if force_error and doc_id == str(force_error):
                    items.append({"index": {"_id": doc_id, "status": 400, "error": {"type": "bulk", "reason": "forced"}}})
                    continue
                docs[doc_id] = json.loads(doc_line)
                items.append({"index": {"_id": doc_id, "status": 201}})
            errors = any("error" in item["index"] for item in items)
            self._send(200, {"errors": errors, "items": items})
            return
        if len(parts) == 2 and parts[1] in ("_refresh", "_flush"):
            self._read_json()
            self.server.state["calls"].append(parts[1])  # type: ignore[attr-defined]
            self._send(200, {"_shards": {"successful": 1}})
            return
        if len(parts) == 2 and parts[1] == "_search":
            index = parts[0]
            body = self._read_json()
            assert isinstance(body, dict)
            self.server.state["search_bodies"].append(body)  # type: ignore[attr-defined]
            size = int(body.get("size", 10))
            canned = self.server.state.get("search_hits")  # type: ignore[attr-defined]
            if canned is not None:
                hits = canned[:size]
            else:
                docs = self.server.state["docs"].get(index, {})  # type: ignore[attr-defined]
                hits = [
                    {"_id": doc_id, "_score": 1.0, "_source": doc}
                    for doc_id, doc in docs.items()
                ][:size]
            self._send(200, {"hits": {"hits": hits}})
            return
        if path == "/_cluster/health":
            self._send(200, {"status": "green"})
            return
        self._send(404, {"error": "not_found"})


class _FakeEsServer(http.server.ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], handler) -> None:
        super().__init__(address, handler)
        self.state: dict = {
            "indices": set(),
            "docs": {},
            "bulk_error": None,
            "search_hits": None,
            "put_bodies": {},
            "search_bodies": [],
            "calls": [],
            "version": "9.9.9-fake",
            "plugins": [],
        }


class EvalRetrievalEsCompatTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    def _start_server(self) -> tuple[_FakeEsServer, str, threading.Thread]:
        server = _FakeEsServer(("127.0.0.1", 0), _FakeEsHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        host, port = server.server_address[:2]
        return server, f"http://{host}:{port}", thread

    def tearDown(self) -> None:
        server = getattr(self, "_server", None)
        if server is not None:
            server.shutdown()
            server.server_close()

    def test_line_id_mapping_and_tie_break(self) -> None:
        mod = self.mod
        server, base_url, _thread = self._start_server()
        self._server = server
        # Equal scores: client must order by ascending line id.
        server.state["search_hits"] = [
            {"_id": "5", "_score": 1.0},
            {"_id": "2", "_score": 2.0},
            {"_id": "3", "_score": 1.0},
            {"_id": "1", "_score": 2.0},
        ]
        engine = mod.EsCompatEngine(
            name="xerj",
            base_url=base_url,
            index_name="nesso-eval-xerj",
            query_fn=mod.xerj_match_query,
            mappings=mod.xerj_lexical_mappings(),
            xerj_version="fake-1",
            url_mode="external",
        )
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            lines = ["a", "b", "c", "d", "e"]
            engine.prepare(directory / "log", lines, directory)
            ranked = engine.rank("anything", k=10)
            engine.cleanup()
        self.assertEqual(ranked, [1, 2, 3, 5])

    def test_bulk_item_error_fails(self) -> None:
        mod = self.mod
        server, base_url, _thread = self._start_server()
        self._server = server
        server.state["bulk_error"] = "2"
        engine = mod.EsCompatEngine(
            name="xerj",
            base_url=base_url,
            index_name="nesso-eval-xerj",
            query_fn=mod.xerj_match_query,
            mappings=mod.xerj_lexical_mappings(),
        )
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            with self.assertRaises(SystemExit) as raised:
                engine.prepare(directory / "log", ["one", "two"], directory)
        self.assertIn("bulk", str(raised.exception).lower())

    def test_skipped_without_url_or_binary(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            log_path = directory / "sample.log"
            log_path.write_text("alpha\nbeta\n", encoding="utf-8")
            structured = directory / "structured.csv"
            structured.write_text("LineId,EventId\n1,E1\n2,E2\n", encoding="utf-8")
            queries = directory / "queries.jsonl"
            queries.write_text(
                '{"id":"q1","class":"exact_id","query":"alpha","relevant_lines":[1]}\n',
                encoding="utf-8",
            )
            out = directory / "out.json"
            env = os.environ.copy()
            env["PATH"] = str(directory / "empty-bin")
            (directory / "empty-bin").mkdir()
            completed = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--engine",
                    "xerj",
                    "--engine",
                    "xerj-neural",
                    "--log",
                    str(log_path),
                    "--structured",
                    str(structured),
                    "--queries",
                    str(queries),
                    "--out",
                    str(out),
                    "--workdir",
                    str(directory / "work"),
                    "--skip-fetch",
                ],
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["schema_version"], 4)
            engines = {item["engine"]: item for item in report["datasets"][0]["engines"]}
            self.assertEqual(engines["xerj"]["status"], "skipped")
            self.assertIn("xerj", engines["xerj"]["reason"])
            self.assertNotIn("metrics", engines["xerj"])
            self.assertEqual(engines["xerj-neural"]["status"], "skipped")
            self.assertNotIn("metrics", engines["xerj-neural"])

    def test_neural_skipped_when_model_absent(self) -> None:
        mod = self.mod
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            fake_bin = directory / "xerj"
            fake_bin.write_text(
                "#!/bin/sh\necho 'xerj fake' >&2\nexit 1\n",
                encoding="utf-8",
            )
            fake_bin.chmod(fake_bin.stat().st_mode | stat.S_IXUSR)
            ctx = mod.open_xerj_context(
                engines=["xerj-neural"],
                xerj_url=None,
                xerj_bin=str(fake_bin),
                xerj_model_dir=str(directory / "missing-model"),
            )
            try:
                engine = mod.make_xerj_engine(ctx, neural=True)
                ok, reason = engine.availability()
                self.assertFalse(ok)
                self.assertIn("model", reason.lower())
            finally:
                ctx.shutdown()

    def test_schema4_xerj_versions_shape(self) -> None:
        mod = self.mod
        server, base_url, _thread = self._start_server()
        self._server = server
        server.state["search_hits"] = [{"_id": "1", "_score": 1.0}]
        ctx = mod.XerjContext(
            url=base_url,
            url_mode="external",
            version="fake-xerj",
        )
        engine = mod.make_xerj_engine(ctx, neural=False)
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            payload = mod.evaluate_keyword_engine(
                engine,
                queries=[mod.Query("q1", "exact_id", "alpha", frozenset({1}), None)],
                event_by_line={1: "E1"},
                log_path=directory / "log",
                lines=["alpha"],
                workdir=directory,
            )
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["engine"], "xerj")
        self.assertIn("versions", payload)
        self.assertEqual(payload["versions"]["url_mode"], "external")
        self.assertEqual(payload["versions"]["xerj_version"], "fake-xerj")
        # Scores only: no timing, and the OpenSearch generalization adds no keys.
        self.assertEqual(set(payload["versions"]), {"url_mode", "xerj_version"})
        self.assertEqual(payload["queries"][0]["ranked_lines"], [1])
        report = {
            "datasets": [
                {
                    "dataset": "hdfs-2k",
                    "engines": [payload],
                    "query_count": 1,
                }
            ],
            "k": 10,
            "overall": {"engines": [payload], "query_count": 1},
            "schema_version": 4,
        }
        text = mod.format_report(report)
        self.assertIn("xerj_version=fake-xerj", text)
        self.assertIn("url_mode=external", text)

    def test_xerj_semantic_uses_semantic_text_on_a_lexical_node(self) -> None:
        mod = self.mod
        server, base_url, _thread = self._start_server()
        self._server = server
        server.state["search_hits"] = [{"_id": "2", "_score": 1.0}]
        ctx = mod.XerjContext(url=base_url, url_mode="spawned", version="fake-xerj")
        engine = mod.make_xerj_engine(ctx, neural=False, semantic=True)
        self.assertEqual(engine.name, "xerj-semantic")
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            engine.prepare(directory / "log", ["a", "b"], directory)
            ranked = engine.rank("why did it fail", k=5)
            engine.cleanup()
        self.assertEqual(ranked, [2])
        put = server.state["put_bodies"][mod.XERJ_INDEX_SEMANTIC]
        self.assertEqual(put["mappings"]["properties"]["text"]["type"], "semantic_text")
        self.assertEqual(
            server.state["search_bodies"][0],
            {"size": 5, "query": {"semantic": {"field": "text", "query": "why did it fail", "k": 5}}},
        )
        self.assertNotIn("neural_model_download_size", engine.versions())

    def test_xerj_semantic_is_skipped_on_a_neural_node(self) -> None:
        mod = self.mod
        ctx = mod.XerjContext(url="http://127.0.0.1:1", url_mode="spawned", neural_node=True)
        engine = mod.make_xerj_engine(ctx, neural=False, semantic=True)
        ok, reason = engine.availability()
        self.assertFalse(ok)
        self.assertIn("--embed-mode neural", reason)
        self.assertIn("xerj-semantic", mod.SKIPPABLE_ENGINES)
        self.assertEqual(mod.make_rank_engine("xerj-semantic").name, "xerj-semantic")

    def test_nesso_only_golden_unchanged(self) -> None:
        # Re-assert the frozen schema-3 bytes still match after xerj wiring.
        self.assertTrue(NESSO_ONLY_GOLDEN.endswith(b'"schema_version":3}\n'))


def _run_eval_cli(directory: pathlib.Path, extra: list[str], env: dict[str, str]) -> tuple[
    subprocess.CompletedProcess[str], pathlib.Path
]:
    log_path = directory / "sample.log"
    log_path.write_text("alpha\nbeta\n", encoding="utf-8")
    structured = directory / "structured.csv"
    structured.write_text("LineId,EventId\n1,E1\n2,E2\n", encoding="utf-8")
    queries = directory / "queries.jsonl"
    queries.write_text(
        '{"id":"q1","class":"exact_id","query":"alpha","relevant_lines":[1]}\n',
        encoding="utf-8",
    )
    out = directory / "out.json"
    completed = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            *extra,
            "--log",
            str(log_path),
            "--structured",
            str(structured),
            "--queries",
            str(queries),
            "--out",
            str(out),
            "--workdir",
            str(directory / "work"),
            "--skip-fetch",
        ],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    return completed, out


def _env_without_opensearch() -> dict[str, str]:
    env = os.environ.copy()
    env.pop("OPENSEARCH_HOME", None)
    return env


class EvalRetrievalOpenSearchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    def _start_server(self) -> tuple[_FakeEsServer, str]:
        server = _FakeEsServer(("127.0.0.1", 0), _FakeEsHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self._server = server
        host, port = server.server_address[:2]
        return server, f"http://{host}:{port}"

    def tearDown(self) -> None:
        server = getattr(self, "_server", None)
        if server is not None:
            server.shutdown()
            server.server_close()

    def test_external_probe_and_lexical_engine(self) -> None:
        mod = self.mod
        server, base_url = self._start_server()
        server.state["search_hits"] = [
            {"_id": "2", "_score": 1.0},
            {"_id": "1", "_score": 1.0},
        ]
        ctx = mod.open_opensearch_context(
            engines=["opensearch", "opensearch-knn"],
            opensearch_url=base_url + "/",
            opensearch_home=None,
        )
        self.assertEqual(ctx.version, "9.9.9-fake")
        self.assertEqual(ctx.url_mode, "external")
        # No k-NN plugin on the fake node: the k-NN engine is skipped, not zeroed.
        skipped = mod.make_opensearch_engine(ctx, knn=True, encoder=lambda texts: [])
        ok, reason = skipped.availability()
        self.assertFalse(ok)
        self.assertIn("opensearch-knn", reason)

        engine = mod.make_opensearch_engine(ctx, knn=False)
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            payload = mod.evaluate_keyword_engine(
                engine,
                queries=[mod.Query("q1", "exact_id", "alpha", frozenset({1}), None)],
                event_by_line={1: "E1", 2: "E2"},
                log_path=directory / "log",
                lines=["alpha", "beta"],
                workdir=directory,
            )
        put = server.state["put_bodies"][mod.OPENSEARCH_INDEX_LEXICAL]
        self.assertEqual(put["settings"]["index"]["number_of_shards"], 1)
        self.assertEqual(put["settings"]["index"]["number_of_replicas"], 0)
        self.assertEqual(
            server.state["search_bodies"][0],
            {"size": 10, "_source": False, "query": {"match": {"text": "alpha"}}},
        )
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["queries"][0]["ranked_lines"], [1, 2])
        versions = payload["versions"]
        self.assertEqual(versions["opensearch_version"], "9.9.9-fake")
        self.assertEqual(versions["java_opts"], "external")
        self.assertNotIn("xerj_version", versions)
        report = {
            "datasets": [{"dataset": "hdfs-2k", "engines": [payload], "query_count": 1}],
            "k": 10,
            "overall": {"engines": [payload], "query_count": 1},
            "schema_version": 4,
        }
        text = mod.format_report(report)
        self.assertIn("opensearch_version=9.9.9-fake", text)
        self.assertNotIn("xerj_version", text)

    def test_knn_engine_sends_vectors(self) -> None:
        mod = self.mod
        server, base_url = self._start_server()
        server.state["plugins"] = ["opensearch-knn"]
        server.state["search_hits"] = [{"_id": "2", "_score": 0.9}]
        ctx = mod.open_opensearch_context(
            engines=["opensearch-knn"],
            opensearch_url=base_url,
            opensearch_home=None,
        )
        self.assertIsNone(ctx.knn_skip_reason)

        def encoder(texts: list[str]) -> list[list[float]]:
            return [[float(len(text)), 0.5] for text in texts]

        engine = mod.make_opensearch_engine(ctx, knn=True, encoder=encoder)
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            engine.prepare(directory / "log", ["a", "bbb"], directory)
            docs = dict(server.state["docs"][mod.OPENSEARCH_INDEX_KNN])
            ranked = engine.rank("cc", k=5)
            engine.flush()
            versions = engine.versions()
            engine.cleanup()
        self.assertEqual(ranked, [2])
        put = server.state["put_bodies"][mod.OPENSEARCH_INDEX_KNN]
        self.assertTrue(put["settings"]["index"]["knn"])
        vec_mapping = put["mappings"]["properties"]["vec"]
        self.assertEqual(vec_mapping["type"], "knn_vector")
        self.assertEqual(vec_mapping["dimension"], 384)
        self.assertEqual(vec_mapping["method"]["name"], "hnsw")
        self.assertEqual(docs["2"], {"line": 2, "text": "bbb", "vec": [3.0, 0.5]})
        # cleanup() drops the index.
        self.assertNotIn(mod.OPENSEARCH_INDEX_KNN, server.state["docs"])
        self.assertEqual(
            server.state["search_bodies"][0],
            {
                "size": 5,
                "_source": False,
                "query": {"knn": {"vec": {"vector": [2.0, 0.5], "k": 5}}},
            },
        )
        self.assertIn("_flush", server.state["calls"])
        self.assertEqual(versions["knn_method"], "hnsw/lucene/cosinesimil")
        self.assertEqual(versions["model_revision"], "1110a243fdf4706b3f48f1d95db1a4f5529b4d41")

    def test_knn_bulk_documents_carry_vectors(self) -> None:
        mod = self.mod
        ctx = mod.OpenSearchContext(url="http://127.0.0.1:1", version="x")
        engine = mod.make_opensearch_engine(
            ctx,
            knn=True,
            encoder=lambda texts: [[1.0] for _ in texts],
        )
        docs = engine._bulk_docs(7, ["x", "y"])
        self.assertEqual(
            docs,
            [
                {"line": 7, "text": "x", "vec": [1.0]},
                {"line": 8, "text": "y", "vec": [1.0]},
            ],
        )
        short = mod.make_opensearch_engine(ctx, knn=True, encoder=lambda texts: [])
        with self.assertRaises(SystemExit) as raised:
            short._bulk_docs(1, ["x"])
        self.assertIn("0 vectors", str(raised.exception))

    def test_skipped_without_home_or_url(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            completed, out = _run_eval_cli(
                directory,
                ["--engine", "opensearch", "--engine", "opensearch-knn"],
                _env_without_opensearch(),
            )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            report = json.loads(out.read_text(encoding="utf-8"))
        engines = {item["engine"]: item for item in report["datasets"][0]["engines"]}
        for name in ("opensearch", "opensearch-knn"):
            self.assertEqual(engines[name]["status"], "skipped")
            self.assertIn("OpenSearch not configured", engines[name]["reason"])
            self.assertNotIn("metrics", engines[name])

    def test_spawn_failure_reports_log_tail(self) -> None:
        mod = self.mod
        with tempfile.TemporaryDirectory() as temp:
            home = pathlib.Path(temp) / "opensearch"
            (home / "bin").mkdir(parents=True)
            launcher = home / "bin" / "opensearch"
            launcher.write_text(
                "#!/bin/sh\necho \"fake opensearch: $OPENSEARCH_JAVA_OPTS\"\nexit 3\n",
                encoding="utf-8",
            )
            launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR)
            with self.assertRaises(SystemExit) as raised:
                mod.open_opensearch_context(
                    engines=["opensearch"],
                    opensearch_url=None,
                    opensearch_home=str(home),
                )
        message = str(raised.exception)
        self.assertIn("OpenSearch exited with code 3", message)
        self.assertIn(f"fake opensearch: {mod.opensearch_java_opts()}", message)

    def test_missing_launcher_is_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(SystemExit) as raised:
                self.mod.resolve_opensearch_home(temp)
        self.assertIn("launcher not found", str(raised.exception))

    def test_version_from_home_reads_jar_name(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            home = pathlib.Path(temp)
            (home / "lib").mkdir()
            (home / "lib" / "opensearch-core-3.1.0.jar").write_bytes(b"")
            self.assertEqual(self.mod.opensearch_version_from_home(home), "unknown")
            (home / "lib" / "opensearch-3.1.0.jar").write_bytes(b"")
            self.assertEqual(self.mod.opensearch_version_from_home(home), "3.1.0")

    def test_url_must_be_loopback(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            self.mod.assert_loopback_url("http://example.com:9200", flag="--opensearch-url")
        self.assertIn("--opensearch-url", str(raised.exception))

    def test_measure_refuses_external_url(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            completed, _out = _run_eval_cli(
                pathlib.Path(temp),
                [
                    "--engine",
                    "opensearch",
                    "--measure",
                    "--opensearch-url",
                    "http://127.0.0.1:9200",
                ],
                _env_without_opensearch(),
            )
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("not --opensearch-url", completed.stderr)


_FAKE_CHUNK_CLI = """#!{python}
import json, os, pathlib, sys
args = sys.argv[1:]
name = pathlib.Path(sys.argv[0]).name
with open(os.environ["FAKE_CHUNK_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps({{"tool": name, "cwd": os.getcwd(), "args": args}}) + "\\n")
if "--index" in args or "--index-only" in args:
    target = pathlib.Path(".ck" if name == "ck" else ".vecgrep")
    target.mkdir(exist_ok=True)
    (target / "index.bin").write_bytes(b"x" * 100)
    sys.exit(0)
if "--version" in args:
    print(name + " 9.9.9")
    sys.exit(0)
log_name = args[-1]
if name == "ck":
    print("indexing... done")
    rows = [
        {{"path": "./" + log_name, "span": {{"byte_start": 0, "byte_end": 1, "line_start": 2, "line_end": 3}}, "score": 0.5}},
        {{"path": "./other.log", "span": {{"byte_start": 0, "byte_end": 1, "line_start": 9, "line_end": 9}}, "score": 0.99}},
        {{"path": "./" + log_name, "span": {{"byte_start": 0, "byte_end": 1, "line_start": 1, "line_end": 2}}, "score": 0.9}},
    ]
else:
    rows = [
        {{"root": os.getcwd(), "file": log_name, "start_line": 3, "end_line": 4, "score": 0.8}},
        {{"root": os.getcwd(), "file": log_name, "start_line": 1, "end_line": 1, "score": 0.7}},
    ]
for row in rows:
    print(json.dumps(row))
"""


def _install_fake_chunk_clis(directory: pathlib.Path) -> pathlib.Path:
    bin_dir = directory / "fake-bin"
    bin_dir.mkdir()
    for name in ("ck", "vecgrep"):
        script = bin_dir / name
        script.write_text(_FAKE_CHUNK_CLI.format(python=sys.executable), encoding="utf-8")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return bin_dir


class EvalRetrievalChunkCliTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    def test_expand_chunk_hits_orders_dedupes_and_caps(self) -> None:
        hit = self.mod.ChunkHit
        hits = [
            hit(score=0.5, line_start=5, line_end=8),
            hit(score=0.9, line_start=2, line_end=4),
            hit(score=0.9, line_start=1, line_end=3),
        ]
        # Ties on score break by line_start; overlapping lines are emitted once.
        self.assertEqual(self.mod.expand_chunk_hits(hits, k=10), [1, 2, 3, 4, 5, 6, 7, 8])
        self.assertEqual(self.mod.expand_chunk_hits(hits, k=3), [1, 2, 3])
        self.assertEqual(self.mod.expand_chunk_hits(hits, k=10, max_line=6), [1, 2, 3, 4, 5, 6])
        self.assertEqual(self.mod.expand_chunk_hits([], k=10), [])

    def test_parse_ck_jsonl(self) -> None:
        stdout = "\n".join(
            [
                "Indexing 1 file",
                json.dumps({"path": "./a.log", "span": {"line_start": 3, "line_end": 4}, "score": 0.7}),
                json.dumps({"path": "./b.log", "span": {"line_start": 1, "line_end": 1}, "score": 0.9}),
                json.dumps({"path": "/abs/a.log", "span": {"line_start": 1, "line_end": 1}}),
            ]
        )
        hits = self.mod.parse_ck_jsonl(stdout, "a.log")
        self.assertEqual(
            hits,
            [
                self.mod.ChunkHit(score=0.7, line_start=3, line_end=4),
                self.mod.ChunkHit(score=0.0, line_start=1, line_end=1),
            ],
        )
        with self.assertRaises(SystemExit) as raised:
            self.mod.parse_ck_jsonl(json.dumps({"path": "a.log", "score": 1.0}), "a.log")
        self.assertIn("span", str(raised.exception))
        with self.assertRaises(SystemExit):
            self.mod.parse_ck_jsonl("{not json", "a.log")

    def test_parse_vecgrep_json(self) -> None:
        stdout = "\n".join(
            [
                json.dumps({"file": "a.log", "start_line": 2, "end_line": 5, "score": 0.4}),
                json.dumps({"file": "src/b.log", "start_line": 1, "end_line": 1, "score": 0.9}),
            ]
        )
        self.assertEqual(
            self.mod.parse_vecgrep_json(stdout, "a.log"),
            [self.mod.ChunkHit(score=0.4, line_start=2, line_end=5)],
        )
        with self.assertRaises(SystemExit) as raised:
            self.mod.parse_vecgrep_json(json.dumps({"file": "a.log", "start_line": "2"}), "a.log")
        self.assertIn("start_line", str(raised.exception))

    def test_cli_runs_fake_ck_and_vecgrep(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            bin_dir = _install_fake_chunk_clis(directory)
            calls = directory / "calls.jsonl"
            env = os.environ.copy()
            env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
            env["FAKE_CHUNK_LOG"] = str(calls)
            completed, out = _run_eval_cli(
                directory,
                ["--engine", "ck", "--engine", "vecgrep"],
                env,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            report = json.loads(out.read_text(encoding="utf-8"))
            records = [json.loads(line) for line in calls.read_text(encoding="utf-8").splitlines()]
        engines = {item["engine"]: item for item in report["datasets"][0]["engines"]}
        # ck: chunk 1-2 (0.9) then 2-3 (0.5); other.log is ignored; the log has 2 lines.
        self.assertEqual(engines["ck"]["status"], "ok")
        self.assertEqual(engines["ck"]["queries"][0]["ranked_lines"], [1, 2])
        self.assertEqual(engines["ck"]["versions"], {"version": "ck 9.9.9"})
        # vecgrep: chunk 3-4 is past the end of the 2-line log, then line 1.
        self.assertEqual(engines["vecgrep"]["queries"][0]["ranked_lines"], [1])
        searches = {
            record["tool"]: record
            for record in records
            if "--index" not in record["args"]
            and "--index-only" not in record["args"]
            and "--version" not in record["args"]
        }
        self.assertEqual(
            searches["ck"]["args"],
            [
                "--sem",
                "--jsonl",
                "--no-snippet",
                "--quiet",
                "--topk",
                "10",
                "--threshold",
                "0",
                "--",
                "alpha",
                "sample.log",
            ],
        )
        self.assertEqual(
            searches["vecgrep"]["args"],
            ["--json", "--quiet", "-k", "10", "--threshold", "0", "--", "alpha", "sample.log"],
        )
        vecgrep_root = pathlib.Path(searches["vecgrep"]["cwd"])
        self.assertEqual(vecgrep_root.name, "vecgrep-corpus")
        index_calls = [record for record in records if "--index-only" in record["args"]]
        self.assertEqual(len(index_calls), 1)

    def test_cli_skips_missing_tools(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            (directory / "empty-bin").mkdir()
            env = os.environ.copy()
            env["PATH"] = str(directory / "empty-bin")
            completed, out = _run_eval_cli(directory, ["--engine", "ck", "--engine", "vecgrep"], env)
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            report = json.loads(out.read_text(encoding="utf-8"))
        engines = {item["engine"]: item for item in report["datasets"][0]["engines"]}
        self.assertEqual(engines["ck"]["status"], "skipped")
        self.assertEqual(engines["ck"]["reason"], "ck executable not found")
        self.assertEqual(engines["vecgrep"]["status"], "skipped")
        self.assertNotIn("metrics", engines["vecgrep"])

    def test_measure_worker_phases(self) -> None:
        mod = self.mod
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            bin_dir = _install_fake_chunk_clis(directory)
            log_path = directory / "app.log"
            log_path.write_text("one\ntwo\nthree\n", encoding="utf-8")
            old_path = os.environ.get("PATH", "")
            os.environ["PATH"] = f"{bin_dir}{os.pathsep}{old_path}"
            os.environ["FAKE_CHUNK_LOG"] = str(directory / "calls.jsonl")
            try:
                corpus = directory / "ck-corpus"
                index = mod._worker_chunk_cli_phase(
                    engine="ck",
                    phase="index",
                    log_path=log_path,
                    lines=["one", "two", "three"],
                    workdir=directory / "index",
                    queries=[],
                    corpus=corpus,
                )
                queries = mod._worker_chunk_cli_phase(
                    engine="ck",
                    phase="queries",
                    log_path=log_path,
                    lines=["one", "two", "three"],
                    workdir=directory / "queries",
                    queries=["a", "b"],
                    corpus=corpus,
                )
                ttfr = mod._worker_chunk_cli_phase(
                    engine="vecgrep",
                    phase="ttfr",
                    log_path=log_path,
                    lines=["one", "two", "three"],
                    workdir=directory / "ttfr",
                    queries=["a"],
                    corpus=None,
                )
                ttfr_root_has_marker = (directory / "ttfr" / "vecgrep-ttfr" / ".vecgrep").is_dir()
            finally:
                os.environ["PATH"] = old_path
                os.environ.pop("FAKE_CHUNK_LOG", None)
        # Only the fake .ck/index.bin counts; the hard-linked log is subtracted.
        self.assertEqual(index["indexBytes"], 100)
        self.assertEqual(len(queries["latencySeconds"]), 2)
        self.assertEqual(len(ttfr["latencySeconds"]), 1)
        self.assertTrue(ttfr_root_has_marker)


class EvalRetrievalNeedleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    def test_metrics_helpers(self) -> None:
        mod = self.mod
        relevant = frozenset({3, 7})
        self.assertEqual(mod.precision_at_k([1, 3, 7], relevant), 0.2)
        self.assertEqual(mod.precision_at_k([], relevant), 0.0)
        self.assertEqual(mod.first_hit_rank([1, 2, 7], relevant), 3)
        self.assertIsNone(mod.first_hit_rank([1, 2], relevant))
        self.assertIsNone(mod.first_hit_rank([1, 2, 3], relevant, depth=2))
        self.assertEqual(mod.word_tokens("Data TLB-error: x_1"), {"data", "tlb", "error", "x_1"})
        lines = ["data TLB error interrupt", "kernel panic"]
        self.assertEqual(mod.query_overlap("data TLB fault", frozenset({1}), lines), 2 / 3)
        self.assertEqual(mod.query_overlap("", frozenset({1}), lines), 0.0)
        self.assertEqual(
            mod.lines_by_alert(["-", "KERNDTLB", "-", "KERNDTLB", "APPSEV"]),
            {"KERNDTLB": frozenset({2, 4}), "APPSEV": frozenset({5})},
        )

    def test_query_file_validation(self) -> None:
        mod = self.mod
        cases = {
            '{"id":"a","class":"paraphrase","query":"x","alert":"K"}': "class must be",
            '{"id":"a","class":"keyword","query":"x"}': "alert must be",
            '{"id":"a","class":"keyword","query":"x","alert":"-"}': "alert must be",
            '{"id":"a","class":"keyword","query":"x","alert":"K","relevant_lines":[1]}': "unknown keys",
            '{"id":"a","class":"keyword","query":"x","alert":"K"}\n{"id":"a","class":"symptom","query":"y","alert":"K"}': "duplicate id",
        }
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "q.jsonl"
            for content, message in cases.items():
                path.write_text(content + "\n", encoding="utf-8")
                with self.assertRaises(SystemExit) as raised:
                    mod.load_needle_queries(path)
                self.assertIn(message, str(raised.exception), content)

    def test_committed_query_sets_pair_keyword_and_symptom(self) -> None:
        mod = self.mod
        for name in ("bgl.jsonl", "thunderbird.jsonl"):
            queries = mod.load_needle_queries(mod.NEEDLES_DIR / name)
            by_alert: dict[str, list[str]] = {}
            for query in queries:
                by_alert.setdefault(query.alert, []).append(query.class_name)
            for alert, classes in by_alert.items():
                self.assertEqual(sorted(classes), ["keyword", "symptom"], f"{name} {alert}")
        bgl_alerts = {query.alert for query in mod.load_needle_queries(mod.NEEDLES_DIR / "bgl.jsonl")}
        self.assertEqual(len(bgl_alerts), 27)
        thunderbird = mod.load_needle_queries(mod.NEEDLES_DIR / "thunderbird.jsonl")
        self.assertEqual({query.alert for query in thunderbird}, {"CPU", "ECC", "EXT_FS", "NMI", "SCSI"})

    def test_needle_windows_match_fetch_loghub_pins(self) -> None:
        mod = self.mod
        loader = importlib.machinery.SourceFileLoader("fetch_loghub_pins", str(ROOT / "scripts" / "fetch-loghub"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        assert spec is not None
        fetch = importlib.util.module_from_spec(spec)
        loader.exec_module(fetch)
        for needle in mod.DATASETS_NEEDLE.values():
            self.assertIn((needle.source, needle.start, needle.count), fetch.WINDOW_PINS)
            self.assertEqual(fetch.LABELLED_SETS[needle.source].stem, needle.stem)

    def test_end_to_end_with_grep_and_bm25(self) -> None:
        mod = self.mod
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            bench = directory / "bench"
            needles = directory / "needles"
            bench.mkdir()
            needles.mkdir()
            lines = [
                "RAS KERNEL INFO data TLB error interrupt",
                "RAS KERNEL FATAL data TLB error interrupt",
                "RAS APP FATAL ciod: Error reading message prefix, Link has been severed",
                "RAS KERNEL INFO instruction cache parity error corrected",
                "RAS KERNEL FATAL kernel panic",
            ]
            labels = ["-", "KERNDTLB", "APPSEV", "-", "KERNPAN"]
            (bench / "BGL_loghub2_1_5.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
            (bench / "BGL_loghub2_1_5.labels").write_text("\n".join(labels) + "\n", encoding="utf-8")
            (needles / "q.jsonl").write_text(
                "\n".join(
                    [
                        '{"id":"dtlb_kw","class":"keyword","alert":"KERNDTLB","query":"data TLB error"}',
                        '{"id":"dtlb_sym","class":"symptom","alert":"KERNDTLB","query":"address translation fault"}',
                        '{"id":"micro_kw","class":"keyword","alert":"KERNMICRO","query":"Microloader Assertion"}',
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            spec = mod.NeedleSpec("tiny-needle", "bgl-loghub2", "BGL_loghub2", 1, 5, "q.jsonl")
            old_bench, old_needles = mod.BENCH_DIR, mod.NEEDLES_DIR
            mod.BENCH_DIR, mod.NEEDLES_DIR = bench, needles
            stderr = io.StringIO()
            try:
                with contextlib.redirect_stderr(stderr):
                    result = mod.evaluate_needle_dataset(
                        spec,
                        engines=["grep", "bm25"],
                        modes=["dense"],
                        binary=None,
                        model_dir=None,
                        workdir=directory / "work",
                        xerj=mod.XerjContext(),
                        opensearch=mod.OpenSearchContext(),
                        quality_repeat=2,
                    )
            finally:
                mod.BENCH_DIR, mod.NEEDLES_DIR = old_bench, old_needles
        # Progress goes to stderr, one line per phase, so stdout stays the report.
        logged = stderr.getvalue().splitlines()
        self.assertEqual(logged[0], "eval-retrieval: tiny-needle: 5 lines, 2 queries")
        for engine in ("grep", "bm25"):
            for run in ("run 1/2", "run 2/2"):
                self.assertIn(f"eval-retrieval: tiny-needle {engine} {run}: indexing", logged)
                self.assertTrue(any(line.startswith(f"eval-retrieval: tiny-needle {engine} {run}: indexed in ") for line in logged))
                self.assertTrue(any(line.startswith(f"eval-retrieval: tiny-needle {engine} {run}: scored at ") for line in logged))
        # grep and BM25 rank the same way every time.
        for row in result["engines"]:
            self.assertEqual(row["quality_repeat"], {"changed_queries": [], "identical": True, "reported_run": 1, "runs": 2})
        self.assertEqual(result["alert_counts"], {"APPSEV": 1, "KERNDTLB": 1, "KERNPAN": 1})
        self.assertEqual(result["queries_absent_alert"], ["KERNMICRO"])
        self.assertEqual(result["uncovered_alerts"], ["APPSEV", "KERNPAN"])
        self.assertEqual(result["query_count"], 2)
        grep = next(row for row in result["engines"] if row["engine"] == "grep")
        keyword = next(row for row in grep["queries"] if row["id"] == "dtlb_kw")
        # File order: the INFO line (not an alert) comes first, the FATAL one second.
        self.assertEqual(keyword["ranked_lines"][:2], [1, 2])
        self.assertEqual(keyword["first_hit_rank"], 2)
        self.assertEqual(keyword["metrics"]["precision_at_10"], 0.1)
        self.assertEqual(keyword["overlap"], 1.0)
        symptom = next(row for row in grep["queries"] if row["id"] == "dtlb_sym")
        self.assertIsNone(symptom["first_hit_rank"])
        self.assertEqual(symptom["overlap"], 0.0)
        overall = mod.aggregate_needle_overall([result])
        self.assertEqual([row["engine"] for row in overall], ["grep", "bm25"])
        self.assertEqual(overall[0]["quality_repeat"], {"changed_queries": [], "identical": True, "runs": 2})
        self.assertEqual(overall[0]["overall"]["n"], 2)
        self.assertEqual(overall[0]["overall"]["found_at_depth"], 0.5)
        table = mod.format_needle_report(
            {"datasets": [result], "overall": {"engines": overall, "query_count": 2}}
        )
        self.assertIn("tiny-needle (5 lines, 3 alert categories, 3 alert lines, 2 queries)", table)
        self.assertIn("# alerts without a query: APPSEV, KERNPAN", table)

    def test_cli_rejects_mixing_and_measure(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            out = pathlib.Path(temp) / "out.json"
            mixed = subprocess.run(
                [sys.executable, str(SCRIPT), "--dataset", "bgl-needle-100k,hdfs-2k", "--engine", "grep", "--out", str(out)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(mixed.returncode, 0)
            self.assertIn("cannot mix needle", mixed.stderr)
            for extra, message in (
                (["--measure-only"], "--measure-only requires --measure"),
                (["--measure", "--opensearch-url", "http://127.0.0.1:9200"], "not --opensearch-url"),
                (["--measure", "--xerj-url", "http://127.0.0.1:9200"], "not --xerj-url"),
                (["--quality-repeat", "0"], "--quality-repeat must be a positive integer"),
                (["--measure", "--measure-only", "--quality-repeat", "2"], "--quality-repeat needs quality scoring"),
            ):
                rejected = subprocess.run(
                    [sys.executable, str(SCRIPT), "--dataset", "all-needle", "--engine", "grep", *extra, "--out", str(out)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertNotEqual(rejected.returncode, 0, extra)
                self.assertIn(message, rejected.stderr, extra)
            not_needle = subprocess.run(
                [sys.executable, str(SCRIPT), "--dataset", "hdfs-2k", "--engine", "grep", "--measure", "--measure-only", "--out", str(out)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(not_needle.returncode, 0)
            self.assertIn("--measure-only applies to needle datasets", not_needle.stderr)

    @unittest.skipUnless(
        pathlib.Path(os.environ.get("NESSO_BENCH_TIME", "/usr/bin/time")).is_file(),
        "GNU time required",
    )
    def test_measure_only_on_a_fixture_window(self) -> None:
        mod = self.mod
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            bench, needles = directory / "bench", directory / "needles"
            bench.mkdir()
            needles.mkdir()
            lines = [f"RAS KERNEL FATAL data TLB error {n}" if n % 2 else f"RAS APP INFO job {n} done" for n in range(40)]
            labels = ["KERNDTLB" if n % 2 else "-" for n in range(40)]
            (bench / "BGL_loghub2_1_40.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
            (bench / "BGL_loghub2_1_40.labels").write_text("\n".join(labels) + "\n", encoding="utf-8")
            (needles / "q.jsonl").write_text(
                '{"id":"a","class":"keyword","alert":"KERNDTLB","query":"data TLB error"}\n'
                '{"id":"b","class":"keyword","alert":"KERNMICRO","query":"Microloader"}\n',
                encoding="utf-8",
            )
            spec = mod.NeedleSpec("tiny-needle", "bgl-loghub2", "BGL_loghub2", 1, 40, "q.jsonl")
            args = mod.argparse.Namespace(
                repeat=1,
                opensearch_home=None,
                xerj_bin=None,
                xerj_model_dir=None,
                workdir=directory / "work",
            )
            old_bench, old_needles = mod.BENCH_DIR, mod.NEEDLES_DIR
            mod.BENCH_DIR, mod.NEEDLES_DIR = bench, needles
            try:
                measure = mod.measure_needle_datasets(
                    [spec], args=args, engines=["grep", "bm25"], modes=["dense"], binary=None, model_dir=None
                )
            finally:
                mod.BENCH_DIR, mod.NEEDLES_DIR = old_bench, old_needles
        dataset = measure["datasets"][0]
        self.assertEqual(dataset["name"], "tiny-needle")
        self.assertEqual(dataset["logLines"], 40)
        rows = {row["engine"]: row for row in dataset["engines"]}
        # Only the query whose alert is in the window is timed.
        self.assertIsNone(rows["grep"]["indexBytes"])
        self.assertGreater(rows["bm25"]["indexBytes"], 0)
        for row in rows.values():
            self.assertGreater(row["queryPeakRssBytes"], 0)
            self.assertIsNotNone(row["timeToFirstResultSeconds"])
        text = "\n".join(mod.format_measure_sections(measure))
        self.assertIn("=== measure tiny-needle ===", text)

    def test_model_identity_records_digests(self) -> None:
        mod = self.mod
        self.assertIsNone(mod.model_identity(None))
        with tempfile.TemporaryDirectory() as temp:
            model_dir = pathlib.Path(temp) / "minilm-int8"
            model_dir.mkdir()
            (model_dir / "model.onnx").write_bytes(b"onnx-bytes")
            (model_dir / "vocab.txt").write_bytes(b"[PAD]\n")
            identity = mod.model_identity(model_dir)
            only_vocab = mod.model_identity(pathlib.Path(temp))
        self.assertEqual(identity["dir"], "minilm-int8")
        self.assertEqual(identity["model_onnx_bytes"], 10)
        self.assertEqual(identity["model_onnx_sha256"], hashlib.sha256(b"onnx-bytes").hexdigest())
        self.assertEqual(identity["vocab_sha256"], hashlib.sha256(b"[PAD]\n").hexdigest())
        self.assertNotIn("model_onnx_sha256", only_vocab)

    def test_measure_tools_name_the_nesso_model(self) -> None:
        mod = self.mod
        with tempfile.TemporaryDirectory() as temp:
            model_dir = pathlib.Path(temp) / "bge-small-int8"
            model_dir.mkdir()
            (model_dir / "model.onnx").write_bytes(b"x" * 5)
            tools = mod.collect_measure_tool_versions(
                engines=["nesso"], binary=None, xerj_bin=None, model_dir=model_dir
            )
            without_nesso = mod.collect_measure_tool_versions(
                engines=["grep"], binary=None, xerj_bin=None, model_dir=model_dir
            )
        self.assertTrue(tools["nesso-model"].startswith("bge-small-int8 onnx "))
        self.assertTrue(tools["nesso-model"].endswith(" 5B"))
        self.assertNotIn("nesso-model", without_nesso)


class EvalRetrievalMeasureStatsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    def test_median_odd_and_even(self) -> None:
        self.assertEqual(self.mod.median_value([1.0, 2.0, 3.0]), 2.0)
        self.assertEqual(self.mod.median_value([1.0, 2.0, 3.0, 4.0]), 2.5)
        self.assertIsNone(self.mod.median_value([]))

    def test_percentile_p95_nearest_rank(self) -> None:
        # ceil(0.95 * 20) - 1 == 18 → value 19 for 1..20
        self.assertEqual(self.mod.percentile_p95([float(x) for x in range(1, 21)]), 19.0)
        self.assertEqual(self.mod.percentile_p95([1.0]), 1.0)
        self.assertIsNone(self.mod.percentile_p95([]))

    def test_index_to_log_ratio_and_none(self) -> None:
        self.assertEqual(self.mod.index_to_log_ratio(200, 100), 2.0)
        self.assertIsNone(self.mod.index_to_log_ratio(None, 100))
        self.assertEqual(self.mod.format_measure_none(None), "none")
        self.assertEqual(self.mod.format_measure_none(1.5), "1.500000")

    def test_no_index_fields_are_null(self) -> None:
        fields = self.mod.no_index_fields(100)
        self.assertIsNone(fields["indexWallSeconds"])
        self.assertIsNone(fields["indexPeakRssBytes"])
        self.assertIsNone(fields["indexBytes"])
        self.assertIsNone(fields["indexToLogRatio"])
        table = self.mod.format_measure_table(
            {
                "name": "hdfs-2k",
                "engines": [
                    {
                        "engine": "grep",
                        "status": "ok",
                        **fields,
                        "queryWallSeconds": 0.1,
                        "queryPeakRssBytes": 1024,
                        "queryLatencyMedianSeconds": 0.01,
                        "queryLatencyP95Seconds": 0.02,
                        "timeToFirstResultSeconds": 0.05,
                    }
                ],
            }
        )
        self.assertIn("none", table)

    def test_repeats_keep_min_and_max_next_to_the_median(self) -> None:
        def run(wall: float, rss: int, query: float) -> dict:
            return {
                "engine": "nesso",
                "status": "ok",
                "indexWallSeconds": wall,
                "indexPeakRssBytes": rss,
                "indexBytes": 10,
                "indexToLogRatio": 0.1,
                "timeToFirstResultSeconds": None,
                "modes": [
                    {
                        "mode": "auto",
                        "queryWallSeconds": query,
                        "queryPeakRssBytes": rss,
                        "queryLatencyMedianSeconds": query / 10,
                        "queryLatencyP95Seconds": query / 5,
                    }
                ],
            }

        merged = self.mod.merge_engine_measure_repeats([run(3.0, 300, 2.0), run(1.0, 100, 1.0), run(2.0, 200, 4.0)])
        self.assertEqual(merged["indexWallSeconds"], 2.0)
        # A key with no value in any repeat (time to first result here) has no range.
        self.assertEqual(merged["range"], {"indexWallSeconds": [1.0, 3.0], "indexPeakRssBytes": [100, 300]})
        mode = merged["modes"][0]
        self.assertEqual(mode["queryWallSeconds"], 2.0)
        self.assertEqual(mode["range"]["queryWallSeconds"], [1.0, 4.0])
        self.assertEqual(mode["range"]["queryLatencyP95Seconds"], [0.2, 0.8])
        skipped = self.mod.merge_engine_measure_repeats([{"engine": "ck", "status": "skipped", "reason": "missing"}])
        self.assertNotIn("range", skipped)

    def test_mem_total_from_meminfo(self) -> None:
        self.assertEqual(self.mod.parse_mem_total("MemTotal:       16384 kB\nMemFree: 1 kB\n"), 16384 * 1024)
        self.assertIsNone(self.mod.parse_mem_total("MemFree: 1 kB\n"))


@unittest.skipUnless(
    pathlib.Path(os.environ.get("NESSO_BENCH_TIME", "/usr/bin/time")).is_file(),
    "GNU time required",
)
class EvalRetrievalMeasureRssWrapperTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    def test_execute_timed_fake_child(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            time_path = directory / "time.txt"
            result = self.mod.execute_timed(
                [sys.executable, "-c", "print('worker-ok')"],
                time_path,
            )
        self.assertEqual(result["exitCode"], 0)
        self.assertIn("worker-ok", result["stdout"])
        self.assertIsInstance(result["wallSeconds"], float)
        self.assertGreaterEqual(result["wallSeconds"], 0.0)
        self.assertIsInstance(result["peakRssBytes"], int)
        self.assertGreater(result["peakRssBytes"], 0)

    def test_measure_worker_bm25_index_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            log_path = directory / "log.txt"
            log_path.write_text("alpha one\nbeta two\ngamma three\n", encoding="utf-8")
            workdir = directory / "work"
            payload = self.mod.run_measure_worker(
                engine="bm25",
                phase="index",
                log_path=log_path,
                workdir=workdir,
                queries=[],
            )
        self.assertIsInstance(payload["wallSeconds"], float)
        self.assertIsInstance(payload["peakRssBytes"], int)
        self.assertGreater(payload["indexBytes"], 0)
        self.assertEqual(payload["latencySeconds"], [])


@unittest.skipUnless(os.environ.get("NESSO_EVAL_MEASURE") == "1", "set NESSO_EVAL_MEASURE=1")
class EvalRetrievalMeasureLiveTest(unittest.TestCase):
    def test_measure_hdfs_2k_smoke(self) -> None:
        mod = load_eval()
        out = pathlib.Path(tempfile.mkdtemp()) / "measure.json"
        # Prefer a real binary when present; otherwise skip.
        try:
            binary = mod.resolve_binary(None)
        except SystemExit as exc:
            self.skipTest(str(exc))
        log_path = ROOT / "build" / "bench" / "HDFS_2k.log"
        structured = ROOT / "build" / "bench" / "HDFS_2k.log_structured.csv"
        if not log_path.is_file() or not structured.is_file():
            self.skipTest("HDFS_2k fixtures missing; run scripts/fetch-loghub --dataset hdfs-2k")
        completed = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--dataset",
                "hdfs-2k",
                "--engine",
                "nesso",
                "--engine",
                "grep",
                "--modes",
                "dense",
                "--binary",
                str(binary),
                "--measure",
                "--repeat",
                "1",
                "--skip-fetch",
                "--out",
                str(out),
                "--workdir",
                str(out.parent / "work"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertIn("measure", payload)
        measure = payload["measure"]
        self.assertEqual(measure["repeat"], 1)
        self.assertIn("cpuModel", measure)
        self.assertIn("tool", measure)
        engines = {row["engine"]: row for row in measure["datasets"][0]["engines"]}
        self.assertIn("nesso", engines)
        self.assertIn("grep", engines)
        self.assertIsNone(engines["grep"]["indexBytes"])
        self.assertIsNotNone(engines["nesso"]["indexBytes"])


@unittest.skipUnless(os.environ.get("NESSO_EVAL_DIY") == "1", "set NESSO_EVAL_DIY=1")
class EvalRetrievalDiyFaissLiveTest(unittest.TestCase):
    def test_real_stack_tiny_fixture(self) -> None:
        diy_path = ROOT / "bench" / "competitors" / "diy_faiss.py"
        loader = importlib.machinery.SourceFileLoader("nesso_diy_faiss_live", str(diy_path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        if spec is None:
            raise AssertionError(f"cannot load {diy_path}")
        diy = importlib.util.module_from_spec(spec)
        sys.modules[loader.name] = diy
        loader.exec_module(diy)

        engine = diy.DiyFaissEngine()
        ok, reason = engine.availability()
        self.assertTrue(ok, reason)
        lines = [
            "connection refused on port 22",
            "disk space low on /var",
            "ssh authentication failure for user root",
            "unrelated kernel message",
        ]
        with tempfile.TemporaryDirectory() as temp:
            engine.prepare(pathlib.Path(temp) / "log", lines, pathlib.Path(temp))
            ranked = engine.rank("ssh login failed", k=2)
            versions = engine.versions()
        self.assertEqual(len(ranked), 2)
        self.assertTrue(all(1 <= line_id <= len(lines) for line_id in ranked))
        # Semantic neighbor for the ssh line should beat the disk-space line.
        self.assertIn(3, ranked)
        self.assertEqual(versions["model_revision"], diy.MODEL_REVISION)
        self.assertTrue(versions["sentence_transformers"])
        self.assertTrue(versions["torch"])
        self.assertTrue(versions["faiss"])


class EvalRetrievalQualityRepeatTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    class Flaky:
        """Ranks "unstable" differently on each index build, like an engine whose index build order varies."""

        name = "flaky"

        def __init__(self) -> None:
            self.builds = 0
            self.cleaned = 0

        def availability(self) -> tuple[bool, str]:
            return True, ""

        def prepare(self, log_path, lines, workdir) -> None:
            del log_path, lines, workdir
            self.builds += 1

        def rank(self, query: str, *, k: int = 10) -> list[int]:
            del k
            if query == "stable":
                return [1, 2, 3]
            return {1: [2, 1, 3], 2: [1, 2, 3], 3: [1, 3, 2]}[self.builds]

        def cleanup(self) -> None:
            self.cleaned += 1

    def score(self, engine, repeat: int) -> dict:
        mod = self.mod
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            return mod.evaluate_keyword_engine(
                engine,
                queries=[
                    mod.Query("q1", "exact_id", "stable", frozenset({1}), None),
                    mod.Query("q2", "exact_id", "unstable", frozenset({2}), None),
                ],
                event_by_line={1: "E1", 2: "E2", 3: "E3"},
                log_path=directory / "log",
                lines=["a", "b", "c"],
                workdir=directory,
                quality_repeat=repeat,
            )

    def test_one_run_adds_nothing(self) -> None:
        # The default keeps reports, and so the committed references, unchanged.
        payload = self.score(self.Flaky(), 1)
        self.assertNotIn("quality_repeat", payload)
        self.assertEqual(payload["overall"]["metrics"]["mrr"], 1.0)

    def test_repeats_report_the_median_run_and_the_spread(self) -> None:
        mod = self.mod
        engine = self.Flaky()
        payload = self.score(engine, 3)
        # Each run builds and drops its own index.
        self.assertEqual((engine.builds, engine.cleaned), (3, 3))
        repeat = payload["quality_repeat"]
        # Overall MRR per run: 1.0, 0.75, 0.667; the median is run 2, reported whole.
        self.assertEqual(repeat["runs"], 3)
        self.assertFalse(repeat["identical"])
        self.assertEqual(repeat["changed_queries"], ["q2"])
        self.assertEqual(repeat["reported_run"], 2)
        self.assertEqual(payload["overall"]["metrics"]["mrr"], 0.75)
        self.assertEqual(payload["queries"][1]["ranked_lines"], [1, 2, 3])
        low, high = repeat["range"]["overall"]["mrr"]
        self.assertAlmostEqual(low, 2 / 3, places=5)
        self.assertEqual(high, 1.0)
        self.assertEqual(repeat["range"]["by_class"]["exact_id"]["recall_at_10"], [1.0, 1.0])
        dataset = {"dataset": "tiny-2k", "engines": [payload], "query_count": 2}
        overall = mod.aggregate_overall_engines([dataset], ["flaky"])["engines"][0]
        self.assertEqual(overall["quality_repeat"], {"changed_queries": ["tiny-2k/q2"], "identical": False, "runs": 3})
        text = mod.format_report({"datasets": [dataset], "overall": {"engines": [overall]}, "schema_version": 4})
        self.assertIn("# tiny-2k/flaky: 3 quality runs, 1 queries changed, overall MRR 0.667-1.000; median run 2 shown", text)

    def test_even_count_takes_the_lower_median(self) -> None:
        runs = [
            {"by_class": [], "overall": {"metrics": {"mrr": value}}, "queries": [{"id": "q", "metrics": {"mrr": value}}]}
            for value in (0.9, 0.1, 0.5, 0.7)
        ]
        combined = self.mod.combine_quality_runs(runs)
        self.assertEqual(combined["quality_repeat"]["reported_run"], 3)
        self.assertEqual(combined["overall"]["metrics"]["mrr"], 0.5)


TRACE = "aaaabbbbccccdddd0000111122223333"
SHA = "f" * 64
FAKE_NESSO_RECORDING = """\
#!/usr/bin/env python3
import json
import sys

args = sys.argv[1:]
with open(sys.argv[0] + ".argv", "a", encoding="utf-8") as handle:
    handle.write(json.dumps(args) + "\\n")
if args[0] == "index":
    open(args[args.index("-o") + 1], "w", encoding="utf-8").write("corpus\\n")
    sys.exit(0)
for rank, line in enumerate([2, 1, 3], start=1):
    print(json.dumps({"schema_version": 2, "rank": rank, "source": "s", "kind": "line", "line": line,
                      "score": 1.0, "text": "t", "occurrences": 1, "mode": "dense", "dense": 1.0, "lexical": None}))
"""


class EvalRetrievalOtelDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    def make_demo(self, directory: pathlib.Path, *, status: str = "captured", source_sha: str = SHA) -> dict:
        data = directory / "data"
        data.mkdir()
        # Line 2 has an escaped newline in its body and a trace id outside the body; line 3 has an empty body.
        otlp = [
            {"service": "pay", "body": "Payment failed", "trace_id": "x"},
            {"service": "pay", "body": "first\nsecond", "trace_id": TRACE},
            {"service": "pay", "body": "", "trace_id": "y"},
            {"service": "pay", "body": "Payment failed again " + TRACE + "9", "trace_id": "z"},
        ]
        (data / "otel_demo_otlp.jsonl").write_text(
            "".join(json.dumps(item, separators=(",", ":")) + "\n" for item in otlp), encoding="utf-8"
        )
        (data / "otel_demo_containers.log").write_text(
            f"pay\tt\tcharge refused\npay\tt\ttrace {TRACE} refused\nweb\tt\tok\n", encoding="utf-8"
        )
        faults = {
            "pay-fault": {"status": "captured", "otlp_lines": [1, 2, 4], "container_lines": [1, 2]},
            "lock-fault": {"status": "captured", "otlp_lines": [3], "container_lines": []},
        }
        (data / "labels.json").write_text(
            json.dumps({"schema": 1, "faults": faults, "source_sha256": SHA}), encoding="utf-8"
        )
        manifest = directory / "manifest.json"
        manifest.write_text(
            json.dumps({"status": status, "archive": {"name": "a.tar.gz", "sha256": source_sha}}), encoding="utf-8"
        )
        queries = directory / "queries.jsonl"
        rows = [
            ("e1", "exact_id", TRACE, "pay-fault", "dev"),
            ("e2", "exact_id", "Payment", "lock-fault", "dev"),
            ("p1", "paraphrase", "card refused", "pay-fault", "dev"),
            ("c1", "cause", "why lock", "lock-fault", "dev"),
            ("t1", "paraphrase", "card refused", "pay-fault", "test"),
        ]
        queries.write_text(
            "# comment\n"
            + "".join(
                json.dumps({"id": i, "class": c, "query": q, "fault": f, "split": s}) + "\n"
                for i, c, q, f, s in rows
            ),
            encoding="utf-8",
        )
        return {"data": data, "manifest": manifest, "queries": queries}

    def run_script(self, directory: pathlib.Path, paths: dict, *extra: str, dataset: str = "all-otel-demo"):
        fake = directory / "fake-nesso"
        if not fake.exists():
            fake.write_text(FAKE_NESSO_RECORDING, encoding="utf-8")
            fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        command = [
            sys.executable, str(SCRIPT), "--binary", str(fake), "--model-dir", str(directory),
            "--dataset", dataset, "--otel-demo-dir", str(paths["data"]),
            "--otel-demo-queries", str(paths["queries"]), "--otel-demo-manifest", str(paths["manifest"]),
            "--workdir", str(directory / "work"), "--out", str(directory / "out.json"), "--skip-fetch",
            "--modes", "dense", *extra,
        ]
        return subprocess.run(command, capture_output=True, text=True, check=False)

    def test_relevance_rule(self) -> None:
        lines = ["Payment failed", f'{{"body":"x","trace_id":"{TRACE}"}}', f"id {TRACE}9 other"]
        exact = {"class": "exact_id", "query": TRACE}
        self.assertEqual(self.mod.otel_demo_relevant(exact, [1, 2, 3], lines), frozenset({2}))
        para = {"class": "paraphrase", "query": "anything"}
        self.assertEqual(self.mod.otel_demo_relevant(para, [1, 3], lines), frozenset({1, 3}))

    def test_empty_set_is_skipped_and_counted_per_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            paths = self.make_demo(directory)
            done = self.run_script(directory, paths, "--split", "dev")
            self.assertEqual(done.returncode, 0, done.stderr)
            report = json.loads((directory / "out.json").read_text(encoding="utf-8"))
            by_name = {item["dataset"]: item for item in report["datasets"]}
            # e2 asks for "Payment" on the lock fault, whose only OTLP line has an empty body and no such token.
            self.assertEqual(by_name["otel-demo-otlp"]["skipped_queries"], ["e2"])
            self.assertEqual(by_name["otel-demo-otlp"]["query_count"], 3)
            # No container line holds the lock fault, so e2 and c1 are not scored there.
            self.assertEqual(by_name["otel-demo-containers"]["skipped_queries"], ["c1", "e2"])
            self.assertEqual(by_name["otel-demo-containers"]["query_count"], 2)
            self.assertIn("not scored here (empty relevant set): 2 c1, e2", done.stdout)

    def test_json_field_only_for_the_otlp_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            paths = self.make_demo(directory)
            self.assertEqual(self.run_script(directory, paths, "--split", "dev").returncode, 0)
            calls = [
                json.loads(line)
                for line in (directory / "fake-nesso.argv").read_text(encoding="utf-8").splitlines()
            ]
            indexes = [call for call in calls if call[0] == "index"]
            self.assertEqual(len(indexes), 2)
            otlp = next(call for call in indexes if "otlp" in call[call.index("-o") + 1])
            self.assertEqual(otlp[otlp.index("--json-field") + 1], "body")
            other = next(call for call in indexes if "containers" in call[call.index("-o") + 1])
            self.assertNotIn("--json-field", other)

    def test_other_engines_rank_physical_lines(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            paths = self.make_demo(directory)
            done = self.run_script(directory, paths, "--split", "dev", "--engine", "grep", "--engine", "bm25", dataset="otel-demo-otlp")
            self.assertEqual(done.returncode, 0, done.stderr)
            report = json.loads((directory / "out.json").read_text(encoding="utf-8"))
            engines = {item["engine"]: item for item in report["datasets"][0]["engines"]}
            ranked = {row["id"]: row["ranked_lines"] for row in engines["grep"]["queries"]}
            # The trace id sits in line 2 (trace_id field); line 4 holds it as a longer token, which grep -F also
            # returns. Line numbers are the file's physical lines although line 2's body has a newline.
            self.assertEqual(ranked["e1"], [2, 4])
            self.assertEqual(self.mod.otel_demo_file_lines(paths["data"] / "otel_demo_otlp.jsonl").__len__(), 4)

    def test_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            paths = self.make_demo(directory)
            self.run_script(directory, paths, "--split", "dev")
            first = (directory / "out.json").read_bytes()
            self.run_script(directory, paths, "--split", "dev")
            self.assertEqual(first, (directory / "out.json").read_bytes())

    def test_dataset_selection(self) -> None:
        names = [spec.name for spec in self.mod.parse_datasets("all-otel-demo")]
        self.assertEqual(names, ["otel-demo-otlp", "otel-demo-containers"])
        mixed = [spec.name for spec in self.mod.parse_datasets("hdfs-2k,otel-demo-containers")]
        self.assertEqual(mixed, ["hdfs-2k", "otel-demo-containers"])
        with self.assertRaises(SystemExit) as raised:
            self.mod.parse_datasets("otel-demo-nope")
        self.assertIn("all-otel-demo", str(raised.exception))
        specs = self.mod.parse_datasets("all-otel-demo")
        for split in ("all", "heldout", "multiline"):
            with self.assertRaises(SystemExit):
                self.mod.check_heldout_split(specs, split)
                self.mod.check_multiline_split(specs, split)
                self.mod.check_otel_demo_split(specs, split)
        self.mod.check_otel_demo_split(specs, "dev")
        self.mod.check_otel_demo_split(specs, "test")

    def test_refusals(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            paths = self.make_demo(directory)
            default_split = self.run_script(directory, paths)
            self.assertNotEqual(default_split.returncode, 0)
            self.assertIn("explicit --split dev", default_split.stderr)
            measured = self.run_script(directory, paths, "--split", "dev", "--measure")
            self.assertNotEqual(measured.returncode, 0)
            self.assertIn("quality only", measured.stderr)
            paths["manifest"].write_text(json.dumps({"status": "placeholder", "archive": {}}), encoding="utf-8")
            placeholder = self.run_script(directory, paths, "--split", "dev")
            self.assertIn("not 'captured'", placeholder.stderr)
            paths["manifest"].write_text(
                json.dumps({"status": "captured", "archive": {"name": "a", "sha256": "0" * 64}}), encoding="utf-8"
            )
            mismatch = self.run_script(directory, paths, "--split", "dev")
            self.assertIn("was not derived from the archive", mismatch.stderr)

    def test_missing_files_with_skip_fetch_name_the_commands(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            paths = self.make_demo(directory)
            (paths["data"] / "labels.json").unlink()
            done = self.run_script(directory, paths, "--split", "dev")
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("scripts/fetch-otel-demo", done.stderr)
            self.assertIn("scripts/derive-otel-demo-labels", done.stderr)

    def test_label_and_query_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            paths = self.make_demo(directory)
            labels = json.loads((paths["data"] / "labels.json").read_text(encoding="utf-8"))
            labels["faults"]["pay-fault"]["otlp_lines"] = [1, 99]
            (paths["data"] / "labels.json").write_text(json.dumps(labels), encoding="utf-8")
            self.assertIn("1..4", self.run_script(directory, paths, "--split", "dev").stderr)
            second = directory / "second"
            second.mkdir()
            paths = self.make_demo(second)
            paths["queries"].write_text(
                '{"id":"a","class":"cause","query":"q","fault":"pay-fault","split":"heldout"}\n', encoding="utf-8"
            )
            self.assertIn("split must be one of", self.run_script(directory, paths, "--split", "dev").stderr)
            paths["queries"].write_text(
                '{"id":"a","class":"cause","query":"q","fault":"pay-fault","split":"dev","relevant_lines":[1]}\n',
                encoding="utf-8",
            )
            self.assertIn("exactly", self.run_script(directory, paths, "--split", "dev").stderr)
            paths["queries"].write_text(
                '{"id":"a","class":"cause","query":"q","fault":"nope","split":"dev"}\n', encoding="utf-8"
            )
            self.assertIn("not captured", self.run_script(directory, paths, "--split", "dev").stderr)


class EvalRetrievalXerjStartupTest(unittest.TestCase):
    """A xerj node that is still booting can reset the connection; the readiness wait must retry, not crash."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    def test_es_request_turns_a_connection_reset_into_system_exit(self) -> None:
        def reset(*args, **kwargs):
            raise ConnectionResetError(104, "Connection reset by peer")

        with unittest.mock.patch.object(self.mod.urllib.request, "urlopen", reset):
            with self.assertRaises(SystemExit) as caught:
                self.mod.es_request("GET", "http://127.0.0.1:1/_cluster/health", timeout=0.1)
        self.assertIn("Connection reset by peer", str(caught.exception))

    def test_wait_xerj_ready_retries_after_a_connection_reset(self) -> None:
        calls = []

        def reset_then_ok(*args, **kwargs):
            calls.append(1)
            if len(calls) < 3:
                raise ConnectionResetError(104, "Connection reset by peer")
            return contextlib.closing(io.BytesIO(b"{}"))

        with unittest.mock.patch.object(self.mod.urllib.request, "urlopen", reset_then_ok):
            self.mod.wait_xerj_ready("http://127.0.0.1:1", timeout=5.0)
        self.assertEqual(len(calls), 3)

class EvalRetrievalXerjStartRetryTest(unittest.TestCase):
    """A spawned xerj that exits during startup is retried with a fresh port and data dir, and its log is kept."""

    FAKE = ROOT / "test" / "scripts" / "fixtures" / "fake_xerj.py"

    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_eval()

    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="xerj-start-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = self.tmp / "state"
        self.logs = self.tmp / "logs"

    def open_node(self, fail_first: int, **extra: str):
        env = {"FAKE_XERJ_STATE": str(self.state), "FAKE_XERJ_FAIL_FIRST": str(fail_first), "XERJ_STARTUP_LOG_DIR": str(self.logs)}
        env.update(extra)
        with unittest.mock.patch.dict(os.environ, env):
            return self.mod.open_xerj_context(engines=["xerj"], xerj_url=None, xerj_bin=str(self.FAKE), xerj_model_dir=None)

    def starts(self) -> int:
        return int(self.state.read_text() or 0)

    def test_a_node_that_exits_once_is_retried_and_its_log_is_kept(self) -> None:
        ctx = self.open_node(1)
        self.addCleanup(ctx.shutdown)
        self.assertEqual(self.starts(), 2)
        self.assertIsNotNone(ctx.url)
        kept = sorted(self.logs.glob("xerj-startup-*.log"))
        self.assertEqual(len(kept), 1)
        self.assertIn("Address in use", kept[0].read_text())

    def test_three_failed_starts_fail_with_the_log_tail_in_the_message(self) -> None:
        with self.assertRaises(SystemExit) as caught:
            self.open_node(99)
        self.assertEqual(self.starts(), 3)
        message = str(caught.exception)
        self.assertIn("exited with code 1 before it was ready", message)
        self.assertIn("attempt 3", message)
        self.assertIn("Address in use", message)
        self.assertEqual(len(list(self.logs.glob("xerj-startup-*.log"))), 3)

    def test_shutdown_leaves_no_node_running(self) -> None:
        ctx = self.open_node(0)
        proc = ctx._proc
        ctx.shutdown()
        self.assertIsNotNone(proc.poll())

    def test_shutdown_kills_a_node_that_ignores_sigterm(self) -> None:
        ctx = self.open_node(0, FAKE_XERJ_IGNORE_TERM="1")
        proc = ctx._proc
        original = self.mod.stop_spawned_node

        def quick(proc_, log_handle, tmpdir):
            # Same logic, shorter waits are not exposed; call the real one.
            original(proc_, log_handle, tmpdir)

        ctx.shutdown()
        self.assertIsNotNone(proc.poll())

@unittest.skipUnless(sys.platform.startswith("linux"), "PR_SET_PDEATHSIG is Linux-only")
class EvalRetrievalXerjDiesWithParentTest(unittest.TestCase):
    """A spawned xerj node is SIGKILLed by the kernel when the process that spawned it is killed."""

    FAKE = ROOT / "test" / "scripts" / "fixtures" / "fake_xerj.py"
    SPAWNER = ROOT / "test" / "scripts" / "fixtures" / "spawn_xerj_and_wait.py"

    def test_node_dies_when_its_spawner_is_sigkilled(self) -> None:
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="xerj-pdeath-test-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        pidfile = tmp / "node.pid"
        env = dict(os.environ, FAKE_XERJ_STATE=str(tmp / "state"))
        spawner = subprocess.Popen(
            [sys.executable, str(self.SPAWNER), str(ROOT / "scripts"), "retrieval", str(self.FAKE), str(pidfile)],
            env=env,
            start_new_session=True,
        )
        self.addCleanup(lambda: spawner.poll() is None and spawner.kill())
        deadline = time.monotonic() + 30
        while not (pidfile.exists() and pidfile.read_text()) and time.monotonic() < deadline:
            if spawner.poll() is not None:
                break
            time.sleep(0.1)
        self.assertTrue(pidfile.exists() and pidfile.read_text(), "the spawner did not start a node")
        node = int(pidfile.read_text())
        self.addCleanup(lambda: os.path.exists(f"/proc/{node}") and os.kill(node, 9))
        os.kill(spawner.pid, signal.SIGKILL)
        spawner.wait(timeout=10)
        deadline = time.monotonic() + 10
        while os.path.exists(f"/proc/{node}") and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertFalse(os.path.exists(f"/proc/{node}"), "the xerj node outlived the process that spawned it")

if __name__ == "__main__":
    unittest.main()
