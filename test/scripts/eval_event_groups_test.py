import importlib.machinery
import importlib.util
import json
import os
import pathlib
import re
import stat
import sys
import tempfile
import unittest
from unittest import mock


ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "eval-event-groups"
METHOD = ROOT / "docs" / "method.md"


def load_script():
    loader = importlib.machinery.SourceFileLoader("eval_event_groups", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None:
        raise AssertionError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


eg = load_script()

# A stand-in for the nesso binary: groups lines by their digit-masked text, like a dedup key.
FAKE_NESSO = r'''#!/usr/bin/env python3
import json
import re
import sys
from collections import Counter

argv = sys.argv[1:]
if argv[0] == "-V":
    print("fake-nesso 0.0.0")
elif argv[0] == "index":
    out = argv[argv.index("-o") + 1]
    log = argv[-1]
    open(out, "w").write(open(log).read())
elif argv[0] == "search":
    lines = open(argv[argv.index("-i") + 1]).read().split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    keys = [re.sub(r"[0-9]+", "#", line) for line in lines]
    size = Counter(keys)
    if "--group" in argv:
        seen = set()
        for number, key in enumerate(keys, start=1):
            if key not in seen:
                seen.add(key)
                print(json.dumps({"line": number, "occurrences": size[key]}))
    else:
        for number, key in enumerate(keys, start=1):
            print(json.dumps({"line": number, "occurrences": size[key]}))
'''


def small_consts(**overrides):
    consts = json.loads(json.dumps(eg.CONSTANTS))
    consts.update(overrides)
    return consts


def max_children_seen(tree):
    """Largest child count of any node below the token-count layer, which has no cap."""
    largest = 0
    stack = [child for length_node in tree.root.values() for child in [length_node]]
    while stack:
        node = stack.pop()
        largest = max(largest, len(node))
        stack.extend(node.values())
    return largest


class MaskAndGroupTest(unittest.TestCase):
    def test_digit_tokens_are_masked(self):
        self.assertEqual(eg.mask_tokens("open file12 now 7"), ["open", "<*>", "now", "<*>"])

    def test_same_event_shares_a_group(self):
        lines = ["open file 1 ok", "open file 22 ok", "close sock 5 failed"]
        self.assertEqual(eg.group_lines(lines), [0, 0, 1])

    def test_dissimilar_lines_of_equal_shape_split(self):
        lines = ["alpha beta gamma 1", "alpha delta epsilon 1"]
        self.assertEqual(eg.group_lines(lines), [0, 1])

    def test_only_wildcard_lines_do_not_join(self):
        self.assertEqual(eg.group_lines(["1 2", "3 4"]), [0, 1])

    def test_empty_lines_share_one_group(self):
        self.assertEqual(eg.group_lines(["", "", "x"]), [0, 0, 1])

    def test_child_cap_sends_new_keys_to_the_wildcard_branch(self):
        tree = eg.PrefixTree(small_consts(drain_max_children=2))
        first = tree.add(["aa", "x", "same", "tail"])
        second = tree.add(["bb", "x", "same", "tail"])
        third = tree.add(["cc", "x", "same", "tail"])
        fourth = tree.add(["dd", "x", "same", "tail"])
        self.assertEqual(first, 0)
        # one slot is kept for the wildcard branch, so "bb" already uses it
        self.assertEqual({second, third, fourth}, {1})
        self.assertIn((4, "<*>", "x"), tree.leaves)
        self.assertLessEqual(max_children_seen(tree), 2)

    def test_cap_literals_then_new_tokens_never_exceed_the_cap(self):
        cap = 3
        tree = eg.PrefixTree(small_consts(drain_max_children=cap))
        literals = {}
        for name in ("aa", "bb"):
            literals[name] = tree.add([name, "x", "same", "tail"])
            self.assertLessEqual(max_children_seen(tree), cap)
        node = tree.root[4]
        self.assertEqual(sorted(node), ["aa", "bb"])
        # the node holds cap - 1 literals; the next new token takes the last slot as the wildcard
        wild = tree.add(["cc", "x", "same", "tail"])
        self.assertEqual(sorted(node), ["<*>", "aa", "bb"])
        self.assertEqual(len(node), cap)
        for name in ("dd", "ee", "ff"):
            self.assertEqual(tree.add([name, "x", "same", "tail"]), wild)
            self.assertEqual(len(node), cap)
            self.assertLessEqual(max_children_seen(tree), cap)
        # existing literal children are still found after the node is full
        for name, cluster in literals.items():
            self.assertEqual(tree.add([name, "x", "same", "tail"]), cluster)
        self.assertEqual(len(node), cap)

    def test_masked_token_first_reuses_its_wildcard_child(self):
        tree = eg.PrefixTree(small_consts(drain_max_children=3))
        wild = tree.add(["<*>", "x", "same", "tail"])
        tree.add(["aa", "x", "same", "tail"])
        tree.add(["bb", "x", "same", "tail"])
        node = tree.root[4]
        self.assertEqual(sorted(node), ["<*>", "aa", "bb"])
        self.assertEqual(tree.add(["cc", "x", "same", "tail"]), wild)
        self.assertEqual(tree.add(["<*>", "x", "same", "tail"]), wild)
        self.assertLessEqual(max_children_seen(tree), 3)

    def test_cap_of_one_keeps_only_the_wildcard_branch(self):
        tree = eg.PrefixTree(small_consts(drain_max_children=1))
        for name in ("aa", "bb", "cc"):
            tree.add([name, "x", "same", "tail"])
        self.assertEqual(sorted(tree.root[4]), ["<*>"])
        self.assertLessEqual(max_children_seen(tree), 1)

    def test_no_node_exceeds_the_frozen_cap(self):
        cap = eg.CONSTANTS["drain_max_children"]
        tree = eg.PrefixTree(eg.CONSTANTS)
        for i in range(cap * 2 + 50):
            tree.add([f"tok{'a' * (i % 7)}{chr(97 + i % 26)}{i // 26}x", f"w{i}z", "same", "tail"])
        for i in range(cap * 2 + 50):
            tree.add([f"w{i}z", "x", "same", "tail"])
        self.assertEqual(len(tree.root[4]), cap)
        self.assertLessEqual(max_children_seen(tree), cap)


class AccuracyTest(unittest.TestCase):
    def test_exact_lines(self):
        groups = [0, 0, 1, 1, 2]
        truth = ["A", "A", "B", "C", "D"]
        # group 0 is exactly template A; group 1 mixes B and C; group 2 is exactly D
        self.assertEqual(eg.exact_group_lines(groups, truth), 3)

    def test_group_lacking_a_template_line_is_not_exact(self):
        self.assertEqual(eg.exact_group_lines([0, 1, 1], ["A", "A", "A"]), 0)


class NessoBoundsTest(unittest.TestCase):
    def test_bounds_agree_when_sizes_are_unique(self):
        truth = ["A", "A", "A", "B"]
        lower, upper = eg.nesso_bounds([3, 3, 3, 1], [3, 1], truth)
        self.assertEqual((lower, upper), (4, 4))

    def test_bounds_differ_when_two_groups_share_a_size(self):
        # Two groups of size 2 could be {A,A},{B,B} (exact) or {A,B},{A,B} (not): the sizes cannot tell.
        truth = ["A", "A", "B", "B"]
        lower, upper = eg.nesso_bounds([2, 2, 2, 2], [2, 2], truth)
        self.assertEqual((lower, upper), (0, 4))

    def test_template_with_a_differently_sized_group_counts_in_neither(self):
        truth = ["A", "A", "B", "B"]
        lower, upper = eg.nesso_bounds([3, 3, 3, 1], [3, 1], truth)
        self.assertEqual((lower, upper), (0, 0))

    def test_inconsistent_sizes_stop_the_run(self):
        with self.assertRaises(SystemExit):
            eg.nesso_bounds([2, 2, 1], [2, 2], ["A", "A", "B"])
        with self.assertRaises(SystemExit):
            eg.nesso_bounds([1, 1], [1, 1, 1], ["A", "B"])
        with self.assertRaises(SystemExit):
            eg.nesso_bounds([1], [1], ["A", "B"])


class RankingTest(unittest.TestCase):
    def test_severity_tiers(self):
        self.assertEqual(eg.severity_tier("kernel panic now"), 0)
        self.assertEqual(eg.severity_tier("Connection FAILED: retry"), 1)
        self.assertEqual(eg.severity_tier("a warning appeared"), 2)
        self.assertEqual(eg.severity_tier("all fine"), 3)
        self.assertEqual(eg.severity_tier("errors are not err"), 1)
        self.assertEqual(eg.severity_tier("terror"), 3)

    def test_expected_random_hit(self):
        self.assertAlmostEqual(eg.expected_random_hit(5, 1, 2), 0.4)
        self.assertEqual(eg.expected_random_hit(2, 1, 10), 1.0)
        self.assertEqual(eg.expected_random_hit(5, 4, 2), 1.0)

    def window(self, alert_text, alert_count):
        lines = ["INFO common event %d" % i for i in range(20)]
        lines += ["INFO other thing %d" % i for i in range(10)]
        lines += [alert_text] * alert_count
        labels = ["-"] * 30 + ["KERN"] * alert_count
        return lines, labels

    def test_rare_error_alert_is_a_hit(self):
        lines, labels = self.window("ERROR disk failure", 1)
        record = eg.rank_sub_window(lines, labels, small_consts(leading_groups_k=1))
        self.assertTrue(record["hit"]["prototype"])
        self.assertTrue(record["hit"]["severity_only"])
        self.assertEqual(record["alert_groups"], 1)

    def test_quiet_alert_group_is_a_miss_at_k_one(self):
        lines, labels = self.window("INFO routine chatter", 40)
        record = eg.rank_sub_window(lines, labels, small_consts(leading_groups_k=1))
        self.assertFalse(record["hit"]["prototype"])

    def test_ties_break_by_first_line(self):
        lines = ["INFO aa", "INFO bb", "INFO cc"]
        labels = ["-", "-", "T"]
        consts = small_consts(leading_groups_k=2)
        record = eg.rank_sub_window(lines, labels, consts)
        self.assertFalse(record["hit"]["prototype"])  # alert group is third in file order
        consts["leading_groups_k"] = 3
        self.assertTrue(eg.rank_sub_window(lines, labels, consts)["hit"]["prototype"])

    def test_window_without_alert_is_skipped(self):
        self.assertIsNone(eg.rank_sub_window(["INFO a", "INFO b"], ["-", "-"], eg.CONSTANTS))


def write_fixture(bench: pathlib.Path):
    templates = ["open file %d ok", "close sock %d failed", "ERROR disk %d failure"]
    for name, log in eg.GROUPING_LOGS.items():
        lines, rows = [], ["LineId,EventId"]
        for i in range(30):
            lines.append(templates[i % 3] % i)
            rows.append(f"{i + 1},E{i % 3}")
        (bench / log).write_text("\n".join(lines) + "\n")
        (bench / f"{log}_structured.csv").write_text("\n".join(rows) + "\n")
    for name in eg.CONSTANTS["ranking_windows"]:
        width = eg.CONSTANTS["sub_window_lines"]
        lines = [f"INFO event {i % 7} item {i}" if i % 5 else f"WARN slow {i}" for i in range(width + 5)]
        labels = ["-"] * (width + 5)
        lines[100] = "ERROR kernel fault 9"
        labels[100] = "KERNDTLB"
        (bench / f"{name}.log").write_text("\n".join(lines) + "\n")
        (bench / f"{name}.labels").write_text("\n".join(labels) + "\n")


def run_main(*argv: str) -> int:
    return eg.main(list(argv))


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.bench = self.dir / "bench"
        self.bench.mkdir()
        write_fixture(self.bench)
        self.fake = self.dir / "fake-nesso"
        self.fake.write_text(FAKE_NESSO)
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IEXEC)

    def run_report(self, name, *extra):
        out = self.dir / name
        status = run_main("--out", str(out), "--bench-dir", str(self.bench), *extra)
        self.assertEqual(status, 0)
        return out

    def test_report_has_both_bounds_and_no_pooled_figure(self):
        out = self.run_report("r.json", "--binary", str(self.fake))
        report = json.loads(out.read_text())
        self.assertTrue(report["development_only"])
        self.assertEqual(report["tool"]["nesso"], "fake-nesso 0.0.0")
        for name, entry in report["grouping"].items():
            keys = entry["nesso_masked_keys"]
            self.assertIn("lower_bound", keys, name)
            self.assertIn("upper_bound", keys, name)
            self.assertLessEqual(keys["lower_bound"]["exact_lines"], keys["upper_bound"]["exact_lines"])
            self.assertEqual(entry["lines"], 30)
        for name, entry in report["ranking"].items():
            self.assertEqual(entry["sub_windows"], 1, name)
            self.assertEqual(entry["dropped_partial_lines"], 5, name)
            self.assertEqual(entry["alert_sub_windows"], 1, name)
        self.assertEqual(set(report["ranking"]), set(eg.CONSTANTS["ranking_windows"]))
        text = out.read_text().lower()
        self.assertNotIn("pooled", text)
        self.assertNotIn("overall", text)
        self.assertEqual(set(report), {
            "schema_version", "development_only", "method_section_sha256",
            "constants", "tool", "grouping", "ranking",
        })

    def test_second_run_is_byte_identical(self):
        first = self.run_report("a.json", "--binary", str(self.fake))
        second = self.run_report("b.json", "--binary", str(self.fake))
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_skip_nesso_omits_the_bounds(self):
        out = self.run_report("s.json", "--skip-nesso", "--task", "grouping")
        report = json.loads(out.read_text())
        self.assertIsNone(report["ranking"])
        self.assertIsNone(report["tool"]["nesso"])
        for entry in report["grouping"].values():
            self.assertIsNone(entry["nesso_masked_keys"])
            self.assertIsNone(entry["prototype_exceeds_nesso_upper_bound"])

    def test_missing_binary_is_an_error(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("NESSO_BINARY", None)
            with self.assertRaises(SystemExit):
                run_main("--out", str(self.dir / "x.json"), "--bench-dir", str(self.bench), "--task", "grouping")

    def test_label_count_mismatch_is_an_error(self):
        name = eg.CONSTANTS["ranking_windows"][0]
        (self.bench / f"{name}.labels").write_text("-\n-\n")
        with self.assertRaises(SystemExit):
            run_main("--out", str(self.dir / "x.json"), "--bench-dir", str(self.bench), "--task", "ranking")

    def test_missing_input_names_the_fetch_command(self):
        (self.bench / "BGL_2k.log").unlink()
        with self.assertRaises(SystemExit) as raised:
            run_main("--out", str(self.dir / "x.json"), "--bench-dir", str(self.bench),
                     "--task", "grouping", "--skip-nesso")
        self.assertIn("fetch-loghub", str(raised.exception))


class MethodDocTest(unittest.TestCase):
    def section(self) -> str:
        text = METHOD.read_text(encoding="utf-8")
        start = text.index(eg.SECTION_START)
        end = text.index(eg.SECTION_END)
        return text[start:end]

    def test_constants_in_the_doc_match_the_script(self):
        match = re.search(r"```json\n(.*?)\n```", self.section(), re.S)
        self.assertIsNotNone(match)
        self.assertEqual(json.loads(match.group(1)), eg.CONSTANTS)

    def test_doc_states_the_cutoff_and_both_bounds(self):
        section = self.section()
        self.assertIn("K = 10", section)
        self.assertIn("Upper bound", section)
        self.assertIn("Lower bound", section)
        self.assertIsNotNone(eg.method_section_sha256())

    def test_ranking_windows_are_the_windows_fetch_loghub_writes(self):
        for name in eg.CONSTANTS["ranking_windows"]:
            self.assertIn(name, METHOD.read_text(encoding="utf-8"))


if __name__ == "__main__":
    sys.exit(unittest.main())
