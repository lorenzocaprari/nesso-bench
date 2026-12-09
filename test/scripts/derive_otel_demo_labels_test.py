import hashlib
import importlib.machinery
import importlib.util
import io
import json
import pathlib
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
DERIVE = ROOT / "scripts" / "derive-otel-demo-labels"
CAPTURE = ROOT / "scripts" / "otel-demo-capture"
FIXTURE = ROOT / "test" / "scripts" / "fixtures" / "otel-demo"
DATA = ROOT / "test" / "eval" / "otel-demo"


def load(path: pathlib.Path, name: str):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


def window(window_id: str, flag, variant, start: str, end: str) -> dict:
    return {"id": window_id, "flag": flag, "variant": variant, "start": start, "end": end}


WINDOWS = [
    window("baseline", None, None, "2026-12-03T10:00:00.000000Z", "2026-12-03T10:05:00.000000Z"),
    window("payment-failure", "paymentFailure", "100%", "2026-12-03T10:05:00.000000Z", "2026-12-03T10:07:00.000000Z"),
    window("ad-manual-gc", "adManualGc", "on", "2026-12-03T10:07:00.000000Z", "2026-12-03T10:09:00.000000Z"),
]


def fixture_text(relative: str) -> str:
    return (FIXTURE / relative).read_text(encoding="utf-8")


def fixture_containers() -> dict[str, str]:
    return {"payment": fixture_text("containers/payment.log"), "ad": fixture_text("containers/ad.log")}


class ParseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load(DERIVE, "derive_otel_demo_labels_parse")

    def test_otlp_records(self) -> None:
        records = self.mod.parse_otlp(fixture_text("logs.jsonl"))
        self.assertEqual(len(records), 9)
        payment = records[1]
        self.assertEqual(payment["service"], "payment")
        self.assertEqual(payment["severity"], "WARN")
        self.assertEqual(payment["trace_id"], "0af7651916cd43dd8448eb211c80319c")
        self.assertEqual(payment["attrs"], {"app.attempt": 3})
        self.assertEqual(payment["body"], "Payment request failed. Invalid token. demo.user_context.loyalty_level=gold")
        # severityNumber 0: the text decides, WARNING is WARN. A map body becomes sorted JSON.
        ad = [record for record in records if record["service"] == "ad"]
        self.assertEqual([record["severity"] for record in ad], ["WARN", "INFO", "DEBUG"])
        self.assertEqual(ad[2]["body"], '{"k":"v"}')
        self.assertEqual(records[3]["ns"] % 1_000_000_000, 999_999_999)

    def test_severity_numbers_cover_the_otlp_ranges(self) -> None:
        names = {1: "TRACE", 4: "TRACE", 5: "DEBUG", 9: "INFO", 12: "INFO", 13: "WARN", 17: "ERROR", 21: "FATAL", 24: "FATAL"}
        for number, name in names.items():
            self.assertEqual(self.mod.severity_name(number, ""), name, number)
        self.assertEqual(self.mod.severity_name(0, "error"), "ERROR")
        self.assertIsNone(self.mod.severity_name(0, "weird"))
        self.assertIsNone(self.mod.severity_name(None, None))

    def test_observed_time_is_the_fallback_and_missing_time_fails(self) -> None:
        body = {"stringValue": "x"}
        record = {"observedTimeUnixNano": "1780000000000000000", "body": body}
        payload = {"resourceLogs": [{"resource": {}, "scopeLogs": [{"logRecords": [record]}]}]}
        parsed = self.mod.parse_otlp(json.dumps(payload))
        self.assertEqual(parsed[0]["ns"], 1780000000000000000)
        self.assertEqual(parsed[0]["service"], "")
        payload["resourceLogs"][0]["scopeLogs"][0]["logRecords"] = [{"body": body}]
        with self.assertRaises(SystemExit) as raised:
            self.mod.parse_otlp(json.dumps(payload))
        self.assertIn("no timestamp", str(raised.exception))

    def test_bad_json_names_the_line(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            self.mod.parse_otlp('{"resourceLogs":[]}\n{oops\n', "logs.jsonl")
        self.assertIn("logs.jsonl:2", str(raised.exception))

    def test_container_lines_in_both_docker_forms(self) -> None:
        payment = self.mod.parse_container(fixture_text("containers/payment.log"), "payment")
        self.assertEqual(len(payment), 4)
        self.assertEqual(payment[1]["message"], '{"level":40,"msg":"Payment request failed. Invalid token."}')
        self.assertEqual(payment[2]["ns"] % 1_000_000_000, 500_000_000)  # a short fraction is padded
        ad = self.mod.parse_container(fixture_text("containers/ad.log"), "ad")
        self.assertEqual(ad[0]["message"], "Feature Flag adManualGc enabled, performing a manual gc now")  # newline stripped
        self.assertEqual(ad[0]["ns"] % 1_000_000_000, 1)
        # A last line without a newline is still a line.
        partial = self.mod.parse_container("2026-12-03T10:00:00Z one\n2026-12-03T10:00:01Z two", "x")
        self.assertEqual([record["message"] for record in partial], ["one", "two"])

    def test_bad_container_lines_name_the_line(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            self.mod.parse_container("2026-12-03T10:00:00Z ok\nnot a time stamp\n", "x", "containers/x.log")
        self.assertIn("containers/x.log:2", str(raised.exception))
        with self.assertRaises(SystemExit):
            self.mod.parse_container('{"log":"no time"}\n', "x")

    def test_time_formatting_round_trips(self) -> None:
        stamp = "2026-12-03T10:06:59.999999999Z"
        self.assertEqual(self.mod.format_ns(self.mod.parse_ns(stamp, "t")), stamp)
        self.assertEqual(self.mod.format_ns(self.mod.parse_ns("2026-12-03T10:00:00Z", "t")), "2026-12-03T10:00:00.000000000Z")
        with self.assertRaises(SystemExit):
            self.mod.parse_ns("2026-12-03T10:00:00+01:00", "t")


class RuleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load(DERIVE, "derive_otel_demo_labels_rules")
        cls.faults = json.loads((DATA / "faults.json").read_text(encoding="utf-8"))["faults"]
        cls.manifest = {"windows": WINDOWS}

    def labels(self, otlp: str | None = None, containers: dict[str, str] | None = None):
        return self.mod.derive(self.manifest, self.faults, otlp or fixture_text("logs.jsonl"), containers or fixture_containers())

    def test_relevant_lines_follow_window_and_rule(self) -> None:
        otlp, containers, labels = self.labels()
        self.assertEqual(len(otlp), 9)
        self.assertEqual(len(containers), 6)
        payment = labels["faults"]["payment-failure"]
        # Records 2 and 5: inside [10:05:00, 10:07:00) and WARN or above and the text. Not the INFO line, not the same
        # text from checkout, not the baseline line, and not the line at 10:07:00 exactly (the end is exclusive).
        self.assertEqual(payment["otlp_lines"], [2, 5])
        self.assertEqual([otlp[number - 1]["service"] for number in payment["otlp_lines"]], ["payment", "payment"])
        self.assertEqual(payment["container_lines"], [2])
        # The baseline holds one line each that the rule would label, so a rule's false-label rate is visible.
        self.assertEqual(payment["baseline_matches"], {"otlp": 1, "container": 1})
        gc = labels["faults"]["ad-manual-gc"]
        self.assertEqual(gc["otlp_lines"], [7])
        self.assertEqual(gc["container_lines"], [5])
        self.assertEqual(gc["baseline_matches"], {"otlp": 0, "container": 0})
        self.assertEqual(payment["window"], {"start": WINDOWS[1]["start"], "end": WINDOWS[1]["end"]})

    def test_faults_without_a_window_are_not_captured(self) -> None:
        _, _, labels = self.labels()
        others = [fault for fault in labels["faults"].values() if fault["status"] != "captured"]
        self.assertEqual(len(others), len(self.faults) - 2)
        for entry in others:
            self.assertNotIn("otlp_lines", entry)

    def test_a_line_in_the_wrong_service_or_severity_is_not_relevant(self) -> None:
        rule = {"service": "payment", "min_severity": "ERROR", "body_regex": "Payment request failed"}
        warn = {"service": "payment", "severity": "WARN", "body": "Payment request failed"}
        self.assertFalse(self.mod.otlp_matches(rule, warn))
        self.assertTrue(self.mod.otlp_matches(rule, dict(warn, severity="FATAL")))
        self.assertFalse(self.mod.otlp_matches(rule, dict(warn, severity=None)))
        self.assertFalse(self.mod.otlp_matches(rule, dict(warn, severity="ERROR", service="checkout")))
        # Container lines carry no severity: only a rule with a body regex can match them.
        self.assertFalse(self.mod.container_matches({"service": "payment", "min_severity": "ERROR"}, {"service": "payment", "message": "x"}))
        self.assertTrue(self.mod.container_matches(rule, {"service": "payment", "message": "Payment request failed!"}))

    def test_output_does_not_depend_on_input_order(self) -> None:
        lines = fixture_text("logs.jsonl").splitlines()
        shuffled = "\n".join(reversed(lines)) + "\n"
        reversed_containers = {name: "\n".join(reversed(text.splitlines())) + "\n" for name, text in fixture_containers().items()}
        first = self.labels()
        second = self.labels(shuffled, reversed_containers)
        self.assertEqual(self.mod.render_otlp(first[0]), self.mod.render_otlp(second[0]))
        self.assertEqual(self.mod.render_containers(first[1]), self.mod.render_containers(second[1]))
        self.assertEqual(first[2], second[2])

    def test_rendered_lines(self) -> None:
        otlp, containers, _ = self.labels()
        first = json.loads(self.mod.render_otlp(otlp).splitlines()[1])
        self.assertEqual(list(first), ["ts", "service", "severity", "body", "trace_id", "attrs"])
        self.assertEqual(first["ts"], "2026-12-03T10:05:00.000000000Z")
        self.assertEqual(self.mod.render_containers(containers).splitlines()[1], "payment\t2026-12-03T10:05:00.000000200Z\t" + '{"level":40,"msg":"Payment request failed. Invalid token."}')


class EndToEndTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load(DERIVE, "derive_otel_demo_labels_run")
        cls.capture = load(CAPTURE, "otel_demo_capture_for_derive")
        cls.pins = json.loads((DATA / "pins.json").read_text(encoding="utf-8"))

    def make_export(self, directory: pathlib.Path, extra: dict[str, bytes] | None = None) -> tuple[pathlib.Path, pathlib.Path]:
        manifest = self.capture.build_manifest(self.pins, WINDOWS, {"LOCUST_USERS": "5", "LOCUST_SPAWN_RATE": None}, {"development_only": True}, False)
        members = {
            "manifest.json": (json.dumps(manifest, indent=2) + "\n").encode("utf-8"),
            "otlp/logs.jsonl": fixture_text("logs.jsonl").encode("utf-8"),
            "containers/payment.log": fixture_text("containers/payment.log").encode("utf-8"),
            "containers/ad.log": fixture_text("containers/ad.log").encode("utf-8"),
        }
        members.update(extra or {})
        archive = directory / "otel-demo-faults-v1.tar.gz"
        sha256, size = self.capture.pack(members, archive)
        committed = self.capture.committed_manifest(manifest, sha256, size, "example/repo")
        # The fixture is tiny, so the helper would pick "repo"; the test uses a release URL, which needs no file in the tree.
        committed["storage"] = "release"
        committed["archive"] = {"name": archive.name, "path": None, "url": "https://example.invalid/x.tar.gz", "sha256": sha256, "bytes": size}
        path = directory / "manifest.json"
        path.write_text(json.dumps(committed), encoding="utf-8")
        return archive, path

    def test_end_to_end_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            archive, manifest = self.make_export(directory)
            result = self.mod.run(archive, directory / "one", manifest, DATA / "faults.json")
            self.assertEqual((result["otlp"], result["containers"]), (9, 6))
            self.mod.run(archive, directory / "two", manifest, DATA / "faults.json")
            for name in ("otel_demo_otlp.jsonl", "otel_demo_containers.log", "labels.json"):
                self.assertEqual((directory / "one" / name).read_bytes(), (directory / "two" / name).read_bytes(), name)
            labels = json.loads((directory / "one" / "labels.json").read_text(encoding="utf-8"))
            self.assertEqual(labels["faults"]["payment-failure"]["otlp_lines"], [2, 5])
            self.assertEqual(labels["source_sha256"], hashlib.sha256(archive.read_bytes()).hexdigest())

    def test_a_changed_archive_fails_the_sha256_check(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            archive, manifest = self.make_export(directory)
            archive.write_bytes(archive.read_bytes() + b"\0")
            with self.assertRaises(SystemExit) as raised:
                self.mod.run(archive, directory / "out", manifest, DATA / "faults.json")
            self.assertIn("archive.sha256", str(raised.exception))
            self.assertFalse((directory / "out").exists())

    def test_an_export_that_disagrees_with_the_committed_manifest_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            archive, manifest = self.make_export(directory)
            committed = json.loads(manifest.read_text(encoding="utf-8"))
            committed["windows"][1]["end"] = "2026-12-03T10:06:00.000000Z"
            manifest.write_text(json.dumps(committed), encoding="utf-8")
            with self.assertRaises(SystemExit) as raised:
                self.mod.run(archive, directory / "out", manifest, DATA / "faults.json")
            self.assertIn("windows", str(raised.exception))

    def test_an_unsafe_archive_member_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "bad.tar.gz"
            with tarfile.open(path, "w:gz") as archive:
                info = tarfile.TarInfo("../escape.txt")
                info.size = 1
                archive.addfile(info, io.BytesIO(b"x"))
            with self.assertRaises(SystemExit) as raised:
                self.mod.read_archive(path)
            self.assertIn("unsafe", str(raised.exception))

    def test_a_placeholder_manifest_is_refused(self) -> None:
        # The committed manifest is a capture, so the placeholder is built here.
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            placeholder = {
                "schema": 1,
                "status": "placeholder",
                "note": "PLACEHOLDER: nothing has been captured yet.",
                "demo": {key: self.pins["demo"][key] for key in ("repo", "tag", "commit")},
                "storage": None,
                "archive": {"name": None, "path": None, "url": None, "sha256": None, "bytes": None},
                "windows": [],
                "load": {"LOCUST_USERS": None, "LOCUST_SPAWN_RATE": None},
                "runner": None,
                "probe": False,
            }
            path = directory / "manifest.json"
            path.write_text(json.dumps(placeholder), encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(DERIVE), "--manifest", str(path), "--out-dir", str(directory / "out")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("placeholder", completed.stderr)
            self.assertFalse((directory / "out").exists())

    def test_the_committed_manifest_is_a_capture(self) -> None:
        manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["status"], "captured")
        self.mod.load_fetch_module().require_captured(manifest)  # does not raise


SEVERITY_NUMBER = {"INFO": 9, "WARN": 13, "ERROR": 17}
TRACE = "5846466e5f94d171aae7074e1a44a3d7"
OTHER_TRACE = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

EVENT_WINDOWS = [
    window("baseline", None, None, "2026-12-03T10:00:00.000000000Z", "2026-12-03T10:05:00.000000000Z"),
    window("payment-failure", "paymentFailure", "100%", "2026-12-03T10:05:00.000000000Z", "2026-12-03T10:07:00.000000000Z"),
    window("ad-manual-gc", "adManualGc", "on", "2026-12-03T10:07:00.000000000Z", "2026-12-03T10:09:00.000000000Z"),
    window("recommendation-cache-failure", "recommendationCacheFailure", "on", "2026-12-03T10:09:00.000000000Z", "2026-12-03T10:11:00.000000000Z"),
]

EVENT_FAULTS = [
    {
        "id": "payment-failure",
        "flag": "paymentFailure",
        "variant": "100%",
        "service": "payment",
        "rule": {
            "service": "payment",
            "min_severity": "WARN",
            "body_regex": "Payment request failed",
            "symptoms": [{"service": "frontend", "min_severity": "INFO", "body_regex": "Checkout payment declined"}],
        },
    },
    {
        "id": "ad-manual-gc",
        "flag": "adManualGc",
        "variant": "on",
        "service": "ad",
        "rule": {
            "service": "ad",
            "min_severity": "INFO",
            "body_regex": "adManualGc enabled|Triggering a manual garbage collection|artificially triggered GCs took",
        },
    },
    {
        "id": "recommendation-cache-failure",
        "flag": "recommendationCacheFailure",
        "variant": "on",
        "service": "recommendation",
        "rule": {"service": "recommendation", "body_regex": "get_product_list: cache (miss|hit)"},
    },
]


def otlp_export(records: list[dict]) -> str:
    lines = []
    for record in records:
        payload = {
            "resourceLogs": [
                {
                    "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": record["service"]}}]},
                    "scopeLogs": [
                        {
                            "logRecords": [
                                {
                                    "timeUnixNano": str(record["ns"]),
                                    "severityNumber": SEVERITY_NUMBER[record["severity"]],
                                    "severityText": record["severity"],
                                    "body": {"stringValue": record["body"]},
                                    "traceId": record.get("trace", ""),
                                }
                            ]
                        }
                    ],
                }
            ]
        }
        lines.append(json.dumps(payload))
    return "\n".join(lines) + "\n"


def labelled_bodies(records: list[dict], numbers: list[int], key: str) -> list[str]:
    return [records[number - 1][key] for number in numbers]


class EventEvidenceTest(unittest.TestCase):
    """A fault label is the whole event: every line the faulting component emits for it, plus the
    direct downstream symptom of the same trace, inside the recorded window extended by one flagd poll."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load(DERIVE, "derive_otel_demo_labels_events")
        cls.capture = load(CAPTURE, "otel_demo_capture_for_events")
        cls.manifest = {"windows": EVENT_WINDOWS}
        start = cls.mod.parse_ns("2026-12-03T10:05:00.000000000Z", "payment start")
        ad = cls.mod.parse_ns("2026-12-03T10:07:00.000000000Z", "ad start")
        cache = cls.mod.parse_ns("2026-12-03T10:09:00.000000000Z", "cache start")
        baseline = cls.mod.parse_ns("2026-12-03T10:00:00.000000000Z", "baseline start")
        cls.otlp_records = [
            {"ns": baseline + 2_000_000_000, "service": "payment", "severity": "WARN", "body": "Payment request failed. baseline", "trace": TRACE},
            {"ns": start - 2_000_000_000, "service": "payment", "severity": "WARN", "body": "Payment request failed. too early", "trace": TRACE},
            {"ns": start - 100_000_000, "service": "payment", "severity": "WARN", "body": "Payment request failed. in the poll", "trace": TRACE},
            {"ns": start - 50_000_000, "service": "frontend", "severity": "INFO", "body": "Checkout payment declined", "trace": TRACE},
            {"ns": start + 1_000_000, "service": "payment", "severity": "WARN", "body": "Payment request failed. inside", "trace": TRACE},
            {"ns": start + 2_000_000, "service": "frontend", "severity": "INFO", "body": "Checkout payment declined", "trace": TRACE},
            {"ns": start + 3_000_000, "service": "frontend", "severity": "INFO", "body": "API request completed", "trace": TRACE},
            {"ns": start + 4_000_000, "service": "frontend", "severity": "INFO", "body": "Checkout payment declined", "trace": OTHER_TRACE},
            {"ns": start + 5_000_000, "service": "payment", "severity": "WARN", "body": "Payment request failed. no trace", "trace": ""},
            {"ns": start + 6_000_000, "service": "frontend", "severity": "INFO", "body": "Checkout payment declined", "trace": ""},
            {"ns": start + 120_000_000_000, "service": "payment", "severity": "WARN", "body": "Payment request failed. at the end", "trace": TRACE},
            {"ns": ad + 1_000_000, "service": "ad", "severity": "WARN", "body": "Feature Flag adManualGc enabled, performing a manual gc now", "trace": TRACE},
            {"ns": ad + 2_000_000, "service": "ad", "severity": "INFO", "body": "Targeted ad request received for [assembly]", "trace": TRACE},
            {"ns": ad + 3_000_000, "service": "ad", "severity": "INFO", "body": "Triggering a manual garbage collection, next one in 10 seconds.", "trace": TRACE},
            {"ns": ad + 800_000_000, "service": "ad", "severity": "INFO", "body": "The artificially triggered GCs took: 865 ms", "trace": TRACE},
            {"ns": cache - 1_000_000_000, "service": "recommendation", "severity": "INFO", "body": "get_product_list: cache miss", "trace": ""},
            {"ns": cache - 1_000_000_000 - 1, "service": "recommendation", "severity": "INFO", "body": "get_product_list: cache hit", "trace": ""},
            {"ns": cache + 1_000_000, "service": "recommendation", "severity": "INFO", "body": "get_product_list: cache hit", "trace": ""},
            {"ns": baseline - 300_000_000, "service": "recommendation", "severity": "INFO", "body": "get_product_list: cache miss", "trace": ""},
        ]
        cls.containers = {
            "payment": (
                "2026-12-03T10:05:00.001000000Z "
                + json.dumps({"trace_id": TRACE, "msg": "Payment request failed. inside"})
                + "\n"
            ),
            "frontend": (
                "2026-12-03T10:05:00.002000000Z "
                + json.dumps({"trace_id": TRACE, "msg": "Checkout payment declined"})
                + "\n"
                "2026-12-03T10:05:00.003000000Z "
                + json.dumps({"trace_id": TRACE, "msg": "API request completed"})
                + "\n"
                "2026-12-03T10:05:00.004000000Z "
                + "trace_id=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb Checkout payment declined\n"
            ),
            "ad": (
                "2026-12-03T10:07:00.001000000Z Feature Flag adManualGc enabled, performing a manual gc now "
                + f"trace_id={TRACE}\n"
                "2026-12-03T10:07:00.003000000Z Triggering a manual garbage collection, next one in 10 seconds. "
                + f"trace_id={TRACE}\n"
                "2026-12-03T10:07:00.800000000Z The artificially triggered GCs took: 865 ms "
                + f"trace_id={TRACE}\n"
                "2026-12-03T10:07:00.002000000Z Targeted ad request received for [assembly]\n"
            ),
            "recommendation": (
                "2026-12-03T10:08:59.000000000Z get_product_list: cache miss\n"
                "2026-12-03T10:08:58.999999999Z get_product_list: cache hit\n"
            ),
        }

    def labels(self):
        return self.mod.derive(self.manifest, EVENT_FAULTS, otlp_export(self.otlp_records), self.containers)

    def test_component_event_lines_are_labelled_and_ordinary_lines_are_not(self) -> None:
        otlp, containers, labels = self.labels()
        bodies = labelled_bodies(otlp, labels["faults"]["ad-manual-gc"]["otlp_lines"], "body")
        self.assertEqual(
            bodies,
            [
                "Feature Flag adManualGc enabled, performing a manual gc now",
                "Triggering a manual garbage collection, next one in 10 seconds.",
                "The artificially triggered GCs took: 865 ms",
            ],
        )
        messages = labelled_bodies(containers, labels["faults"]["ad-manual-gc"]["container_lines"], "message")
        self.assertEqual(len(messages), 3)
        self.assertTrue(all("Targeted ad request" not in message for message in messages))
        self.assertTrue(any("artificially triggered GCs took" in message for message in messages))

    def test_downstream_symptom_requires_the_same_nonempty_trace(self) -> None:
        otlp, containers, labels = self.labels()
        bodies = labelled_bodies(otlp, labels["faults"]["payment-failure"]["otlp_lines"], "body")
        self.assertEqual(
            bodies,
            [
                "Payment request failed. in the poll",
                "Checkout payment declined",
                "Payment request failed. inside",
                "Checkout payment declined",
                "Payment request failed. no trace",
            ],
        )
        messages = labelled_bodies(containers, labels["faults"]["payment-failure"]["container_lines"], "message")
        self.assertEqual(len(messages), 2)
        self.assertTrue(all("API request completed" not in message for message in messages))
        self.assertTrue(any("Checkout payment declined" in message for message in messages))
        self.assertNotIn("bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", " ".join(messages))

    def test_lines_in_the_flagd_poll_before_the_window_are_labelled(self) -> None:
        otlp, containers, labels = self.labels()
        cache = labels["faults"]["recommendation-cache-failure"]
        bodies = labelled_bodies(otlp, cache["otlp_lines"], "body")
        self.assertEqual(bodies, ["get_product_list: cache miss", "get_product_list: cache hit"])
        messages = labelled_bodies(containers, cache["container_lines"], "message")
        self.assertEqual(messages, ["get_product_list: cache miss"])
        # The lead is the capture's flagd poll, not a gap fitted to one incident.
        self.assertEqual(getattr(self.mod, "WINDOW_LEAD_NS", None), 1_000_000_000)
        self.assertEqual(getattr(self.capture, "FLAGD_POLL_SECONDS", None), 1)

    def test_the_baseline_window_has_no_lead(self) -> None:
        _, _, labels = self.labels()
        # The cache miss before the baseline start is the same phrase, and it stays out. The payment
        # lines that fall inside the baseline are counted, including the decline that shares their trace.
        self.assertEqual(labels["faults"]["recommendation-cache-failure"]["baseline_matches"], {"otlp": 0, "container": 0})
        self.assertEqual(labels["faults"]["payment-failure"]["baseline_matches"], {"otlp": 4, "container": 0})

    def test_committed_rules_name_the_whole_event(self) -> None:
        faults = {fault["id"]: fault for fault in json.loads((DATA / "faults.json").read_text(encoding="utf-8"))["faults"]}
        ad = faults["ad-manual-gc"]["rule"]
        self.assertLessEqual(self.mod.RANK[ad["min_severity"]], self.mod.RANK["INFO"])
        for text in (
            "Feature Flag adManualGc enabled, performing a manual gc now",
            "Triggering a manual garbage collection, next one in 10 seconds.",
            "The artificially triggered GCs took: 865 ms",
        ):
            self.assertTrue(self.mod.otlp_matches(ad, {"service": "ad", "severity": "INFO", "body": text}), text)
        self.assertFalse(
            self.mod.otlp_matches(ad, {"service": "ad", "severity": "INFO", "body": "Targeted ad request received for [assembly]"})
        )
        payment = faults["payment-failure"]["rule"]
        symptoms = payment.get("symptoms") or []
        self.assertTrue(
            any(
                symptom.get("service") == "frontend" and "Checkout payment declined" in symptom.get("body_regex", "")
                for symptom in symptoms
            )
        )
        cache = faults["recommendation-cache-failure"]["rule"]
        early = {"service": "recommendation", "severity": "INFO", "body": "get_product_list: cache miss"}
        self.assertTrue(self.mod.otlp_matches(cache, early))


if __name__ == "__main__":
    unittest.main()
