import gzip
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
SCRIPT = ROOT / "scripts" / "otel-demo-capture"
DEMO = ROOT / "test" / "scripts" / "fixtures" / "otel-demo" / "demo"
DATA = ROOT / "test" / "eval" / "otel-demo"


def load(path: pathlib.Path, name: str):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


class CaptureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load(SCRIPT, "otel_demo_capture_under_test")
        cls.pins = json.loads((DATA / "pins.json").read_text(encoding="utf-8"))
        cls.faults = json.loads((DATA / "faults.json").read_text(encoding="utf-8"))["faults"]

    def test_the_collector_layer_restates_the_logs_pipeline_and_adds_a_file_exporter(self) -> None:
        base = (DEMO / "src" / "otel-collector" / "otelcol-config.yml").read_text(encoding="utf-8")
        layer = self.mod.collector_layer(base)
        # A list is replaced, not merged, so receivers and processors are restated from the demo's own config.
        self.assertIn("      receivers: [otlp]\n", layer)
        self.assertIn("      processors: [resource_detection, memory_limiter, transform/sanitize_logs]\n", layer)
        self.assertIn("      exporters: [debug, file/capture]\n", layer)
        self.assertIn("    path: /capture/logs.jsonl\n    format: json\n", layer)
        self.assertNotIn("traces", layer)
        with self.assertRaises(SystemExit):
            self.mod.collector_layer("service:\n  pipelines:\n    traces:\n      receivers: [otlp]\n")

    def test_the_override_pins_every_image_by_digest_and_keeps_logs(self) -> None:
        text = self.mod.compose_override(self.pins, pathlib.Path("/work/flagd"), pathlib.Path("/work/capture"))
        images = [line.split(": ", 1)[1] for line in text.splitlines() if line.startswith("    image:")]
        self.assertEqual(len(images), 20)
        for image in images:
            self.assertRegex(image, r'@sha256:[0-9a-f]{64}"$')
        self.assertEqual(text.count("max-file"), 20)
        self.assertIn('"/work/flagd:/etc/flagd"', text)
        self.assertIn('"/work/flagd:/app/data"', text)
        self.assertIn('"/work/capture:/capture"', text)

    def test_write_override_copies_the_flag_file_and_leaves_the_checkout_alone(self) -> None:
        before = (DEMO / "src" / "flagd" / "demo.flagd.json").read_bytes()
        with tempfile.TemporaryDirectory() as temp:
            paths = self.mod.write_override(DEMO, pathlib.Path(temp) / "work", self.pins)
            self.assertEqual(paths["flagd"].read_bytes(), before)
            self.assertTrue(paths["override"].is_file() and paths["layer"].is_file() and paths["capture"].is_dir())
            self.assertIn(str(paths["flagd"].parent.resolve()), paths["override"].read_text(encoding="utf-8"))
        self.assertEqual((DEMO / "src" / "flagd" / "demo.flagd.json").read_bytes(), before)

    def test_flag_file_switches_one_flag_to_an_existing_variant(self) -> None:
        base = json.loads((DEMO / "src" / "flagd" / "demo.flagd.json").read_text(encoding="utf-8"))
        changed = json.loads(self.mod.flag_file(base, "paymentFailure", "100%"))
        self.assertEqual(changed["flags"]["paymentFailure"]["defaultVariant"], "100%")
        self.assertEqual(base["flags"]["paymentFailure"]["defaultVariant"], "off")  # the input is not edited
        with self.assertRaises(SystemExit):
            self.mod.flag_file(base, "paymentFailure", "42%")
        with self.assertRaises(SystemExit):
            self.mod.flag_file(base, "noSuchFlag", "on")

    def test_select_faults(self) -> None:
        self.assertEqual(len(self.mod.select_faults("all", self.faults)), len(self.faults))
        chosen = self.mod.select_faults("paymentFailure, adManualGc,paymentFailure", self.faults)
        self.assertEqual([fault["id"] for fault in chosen], ["payment-failure", "ad-manual-gc"])
        for bad in ("adFailure", "paymentFailure;rm -rf /", "$(x)", ""):
            with self.assertRaises(SystemExit):
                self.mod.select_faults(bad, self.faults)

    def test_pack_is_deterministic_and_normalised(self) -> None:
        members = {"b.txt": b"two", "a/c.txt": b"one", "manifest.json": b"{}"}
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            first = self.mod.pack(members, directory / "one.tar.gz")
            second = self.mod.pack(dict(reversed(list(members.items()))), directory / "two.tar.gz")
            self.assertEqual(first, second)
            self.assertEqual((directory / "one.tar.gz").read_bytes(), (directory / "two.tar.gz").read_bytes())
            data = (directory / "one.tar.gz").read_bytes()
            # gzip -n: no file name and a zero time in the header (flags byte 3, mtime bytes 4 to 7).
            self.assertEqual(data[3], 0)
            self.assertEqual(data[4:8], b"\0\0\0\0")
            with tarfile.open(fileobj=io.BytesIO(gzip.decompress(data))) as archive:
                infos = archive.getmembers()
            self.assertEqual([info.name for info in infos], ["a/c.txt", "b.txt", "manifest.json"])
            for info in infos:
                self.assertEqual((info.mtime, info.uid, info.gid, info.uname, info.gname), (0, 0, 0, "", ""))

    def test_committed_manifest_picks_the_storage_path_by_size(self) -> None:
        manifest = self.mod.build_manifest(self.pins, [], {"LOCUST_USERS": "5", "LOCUST_SPAWN_RATE": None}, {}, False)
        small = self.mod.committed_manifest(manifest, "a" * 64, 100 * 1024, "owner/repo")
        self.assertEqual(small["storage"], "repo")
        self.assertEqual(small["archive"]["path"], "test/eval/otel-demo/data/otel-demo-faults-v1.tar.gz")
        large = self.mod.committed_manifest(manifest, "a" * 64, 600 * 1024, "owner/repo")
        self.assertEqual(large["storage"], "release")
        self.assertEqual(large["archive"]["url"], "https://github.com/owner/repo/releases/download/data-demo-faults-v1/otel-demo-faults-v1.tar.gz")
        self.assertEqual(large["archive"]["name"], "otel-demo-faults-v1.tar.gz")
        v2 = self.mod.committed_manifest(manifest, "a" * 64, 600 * 1024, "owner/repo", "otel-demo-faults-v2.tar.gz")
        self.assertEqual(v2["archive"]["name"], "otel-demo-faults-v2.tar.gz")
        self.assertEqual(v2["archive"]["url"], "https://github.com/owner/repo/releases/download/data-demo-faults-v2/otel-demo-faults-v2.tar.gz")
        self.assertIsNone(manifest["archive"]["sha256"])

    def test_the_archive_name_must_be_a_plain_tar_gz_file_name(self) -> None:
        self.assertEqual(self.mod.release_tag("otel-demo-faults-v2.tar.gz"), "data-demo-faults-v2")
        self.assertEqual(self.mod.archive_filename("otel-demo-faults-v2.tar.gz"), "otel-demo-faults-v2.tar.gz")
        with self.assertRaises(self.mod.argparse.ArgumentTypeError):
            self.mod.archive_filename("../otel-demo-faults-v2.tar.gz")
        with self.assertRaises(self.mod.argparse.ArgumentTypeError):
            self.mod.archive_filename("otel-demo-faults-v2.zip")
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "run", "--demo-dir", str(DEMO), "--archive-name", "not a path"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 2)

    def test_container_logs_lose_terminal_escapes_and_unstamped_lines(self) -> None:
        raw = "2026-12-02T23:00:00.123456789Z first\r\n\x1b[Kad\n\x1b[K2026-12-02T23:00:01Z second\n\n2026-12-02T23:00:02Z\n"
        text, dropped = self.mod.clean_container_log("ad", raw)
        self.assertEqual(text, "2026-12-02T23:00:00.123456789Z first\n2026-12-02T23:00:01Z second\n2026-12-02T23:00:02Z\n")
        self.assertEqual(dropped, ["ad: 'ad'"])

    def test_collect_fails_when_too_many_lines_are_dropped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = pathlib.Path(tmp)
            (work / "capture").mkdir()
            (work / "capture" / "logs.jsonl").write_text("{}\n", encoding="utf-8")
            (work / "containers").mkdir()
            (work / "containers" / "ad.log").write_text("2026-12-02T23:00:00Z ok\nnoise\n", encoding="utf-8")
            with self.assertRaises(SystemExit):
                self.mod.collect(work)
            (work / "containers" / "ad.log").write_text("2026-12-02T23:00:00Z ok\n" * 300 + "noise\n", encoding="utf-8")
            _, containers = self.mod.collect(work)
            self.assertEqual(containers["ad"].count("\n"), 300)

    def test_load_settings_come_from_the_demo_env(self) -> None:
        self.assertEqual(self.mod.load_settings(DEMO), {"LOCUST_USERS": "5", "LOCUST_SPAWN_RATE": None})

    def test_the_override_subcommand_writes_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            work = pathlib.Path(temp) / "work"
            completed = subprocess.run(
                [sys.executable, str(SCRIPT), "override", "--demo-dir", str(DEMO), "--work-dir", str(work)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertTrue((work / "compose.override.yaml").is_file())

    def test_a_run_rejects_bad_numbers_before_touching_docker(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "run", "--demo-dir", str(DEMO), "--window-seconds", "-1"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 2)
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "run", "--demo-dir", str(DEMO), "--flags", "adFailure"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("unknown flag", completed.stderr)


def otlp_line(service: str, severity: str, body: str, ns: int) -> str:
    record = {
        "timeUnixNano": str(ns),
        "severityNumber": {"INFO": 9, "WARN": 13, "ERROR": 17}[severity],
        "severityText": severity,
        "body": {"stringValue": body},
    }
    resource = {"attributes": [{"key": "service.name", "value": {"stringValue": service}}]}
    return json.dumps({"resourceLogs": [{"resource": resource, "scopeLogs": [{"logRecords": [record]}]}]}) + "\n"


class FakeClock:
    """A clock the test moves with sleep, so the wait loops run without waiting."""

    def __init__(self) -> None:
        self.now = 0.0

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class Counting:
    """A watcher that sees a line only once the flag has been switched on `needed` times."""

    def __init__(self, switches: list[str], needed: int) -> None:
        self.switches = switches
        self.needed = needed

    def poll(self) -> int:
        return 1 if len([name for name in self.switches if name != "off"]) >= self.needed else 0


class GateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load(SCRIPT, "otel_demo_capture_gate_under_test")
        cls.derive = cls.mod.load_script("derive-otel-demo-labels")
        cls.faults = {fault["id"]: fault for fault in json.loads((DATA / "faults.json").read_text(encoding="utf-8"))["faults"]}

    def watcher_dir(self, temp: str) -> pathlib.Path:
        work = pathlib.Path(temp)
        (work / "capture").mkdir()
        (work / "containers").mkdir()
        return work

    def test_the_watcher_counts_only_matching_lines_written_after_it_started(self) -> None:
        rule = self.faults["payment-unreachable"]["rule"]
        with tempfile.TemporaryDirectory() as temp:
            work = self.watcher_dir(temp)
            otlp = work / "capture" / "logs.jsonl"
            otlp.write_text(otlp_line("frontend", "ERROR", "Checkout failed to place order", 5_000), encoding="utf-8")
            watcher = self.mod.LineWatcher(self.derive, rule, work, since_ns=10_000)
            self.assertEqual(watcher.poll(), 0)  # written before the start: the offset skips it
            with otlp.open("a", encoding="utf-8") as handle:
                handle.write(otlp_line("frontend", "ERROR", "Checkout failed to place order", 9_000))  # before since_ns
                handle.write(otlp_line("frontend", "INFO", "Checkout failed to place order", 11_000))  # below the minimum severity
                handle.write(otlp_line("cart", "ERROR", "Checkout failed to place order", 11_000))  # other service
                handle.write(otlp_line("frontend", "ERROR", "Order placed successfully", 11_000))  # other body
            self.assertEqual(watcher.poll(), 0)
            with otlp.open("a", encoding="utf-8") as handle:
                handle.write(otlp_line("frontend", "ERROR", "Checkout failed to place order", 12_000))
            self.assertEqual(watcher.poll(), 1)
            self.assertEqual(watcher.poll(), 1)  # nothing is counted twice

    def test_the_watcher_waits_for_a_complete_line(self) -> None:
        rule = self.faults["payment-unreachable"]["rule"]
        with tempfile.TemporaryDirectory() as temp:
            work = self.watcher_dir(temp)
            otlp = work / "capture" / "logs.jsonl"
            watcher = self.mod.LineWatcher(self.derive, rule, work, since_ns=0)
            line = otlp_line("frontend", "ERROR", "Checkout failed to place order", 1_000)
            with otlp.open("a", encoding="utf-8") as handle:
                handle.write(line[:40])
            self.assertEqual(watcher.poll(), 0)  # half a line is neither parsed nor skipped
            with otlp.open("a", encoding="utf-8") as handle:
                handle.write(line[40:])
            self.assertEqual(watcher.poll(), 1)

    def test_the_watcher_starts_at_a_line_boundary_when_the_file_ends_mid_line(self) -> None:
        # The collector can flush a partial OTLP line. Starting at the current size would later
        # parse the second half as JSON and abort; starting at the last newline keeps the line whole.
        rule = self.faults["payment-unreachable"]["rule"]
        with tempfile.TemporaryDirectory() as temp:
            work = self.watcher_dir(temp)
            otlp = work / "capture" / "logs.jsonl"
            prior = otlp_line("frontend", "INFO", "Order placed successfully", 1_000)
            matching = otlp_line("frontend", "ERROR", "Checkout failed to place order", 2_000)
            otlp.write_text(prior + matching[:40], encoding="utf-8")
            warnings: list[str] = []
            watcher = self.mod.LineWatcher(self.derive, rule, work, since_ns=0, log=warnings.append)
            self.assertEqual(watcher.poll(), 0)
            with otlp.open("a", encoding="utf-8") as handle:
                handle.write(matching[40:])
            self.assertEqual(watcher.poll(), 1)
            self.assertEqual(warnings, [])

    def test_the_watcher_buffers_a_trailing_partial_line_written_after_it_started(self) -> None:
        rule = self.faults["payment-unreachable"]["rule"]
        with tempfile.TemporaryDirectory() as temp:
            work = self.watcher_dir(temp)
            otlp = work / "capture" / "logs.jsonl"
            first = otlp_line("frontend", "ERROR", "Checkout failed to place order", 1_000)
            second = otlp_line("frontend", "ERROR", "Checkout failed to place order", 2_000)
            otlp.write_text(first, encoding="utf-8")
            watcher = self.mod.LineWatcher(self.derive, rule, work, since_ns=0)
            # The complete line already in the file is before the start and is not counted.
            self.assertEqual(watcher.poll(), 0)
            with otlp.open("a", encoding="utf-8") as handle:
                handle.write(second[:55])
            self.assertEqual(watcher.poll(), 0)
            self.assertTrue(watcher.partial[otlp])
            with otlp.open("a", encoding="utf-8") as handle:
                handle.write(second[55:])
            self.assertEqual(watcher.poll(), 1)
            self.assertEqual(watcher.partial[otlp], b"")

    def test_the_watcher_skips_a_malformed_line_and_keeps_going(self) -> None:
        rule = self.faults["payment-unreachable"]["rule"]
        with tempfile.TemporaryDirectory() as temp:
            work = self.watcher_dir(temp)
            otlp = work / "capture" / "logs.jsonl"
            warnings: list[str] = []
            watcher = self.mod.LineWatcher(self.derive, rule, work, since_ns=0, log=warnings.append)
            with otlp.open("a", encoding="utf-8") as handle:
                handle.write("{not json}\n")
                handle.write(otlp_line("frontend", "ERROR", "Checkout failed to place order", 1_000))
            self.assertEqual(watcher.poll(), 1)
            self.assertTrue(any("skipping malformed OTLP line" in message for message in warnings))

    def test_the_watcher_reads_container_lines_by_service_and_body(self) -> None:
        rule = self.faults["ad-manual-gc"]["rule"]
        with tempfile.TemporaryDirectory() as temp:
            work = self.watcher_dir(temp)
            watcher = self.mod.LineWatcher(self.derive, rule, work, since_ns=0)  # the files do not exist yet
            log = work / "containers" / "ad.log"
            log.write_text(
                "2026-12-02T23:49:40.000000000Z 2026-12-02 23:49:40 - oteldemo.AdService - Targeted ad request received for [binoculars]\n"
                "\x1b[33mcompose status text\x1b[0m\n"
                "2026-12-02T23:49:41.000000000Z 2026-12-02 23:49:41 - oteldemo.AdService - Feature Flag adManualGc enabled, performing a manual gc now\n",
                encoding="utf-8",
            )
            self.assertEqual(watcher.poll(), 1)

    def test_wait_for_lines_stops_at_the_first_line_or_the_deadline(self) -> None:
        fake = FakeClock()

        class Late:
            def poll(self) -> int:
                return 1 if fake.now >= 7 else 0

        self.assertEqual(self.mod.wait_for_lines(Late(), 60, poll=2, clock=fake.clock, sleep=fake.sleep), 1)
        self.assertEqual(fake.now, 8)  # polled every 2 seconds, saw it at 8

        fake = FakeClock()

        class Never:
            def poll(self) -> int:
                return 0

        self.assertEqual(self.mod.wait_for_lines(Never(), 5, poll=2, clock=fake.clock, sleep=fake.sleep), 0)
        self.assertEqual(fake.now, 5)  # the last sleep is cut to the deadline

    def switch(self, fault_id: str, needed: int, *, gate: int = 60, strict: bool = True):
        fake = FakeClock()
        switches: list[str] = []
        messages: list[str] = []
        starts = iter(["start-1", "start-2", "start-3"])
        result = self.mod.switch_on(
            self.faults[fault_id],
            set_flag=switches.append,
            make_watcher=lambda: Counting(switches, needed),
            now=lambda: next(starts),
            gate_seconds=gate,
            strict=strict,
            log=messages.append,
            clock=fake.clock,
            sleep=fake.sleep,
        )
        return result, switches, messages

    def test_a_flag_that_takes_effect_is_switched_on_once(self) -> None:
        result, switches, _ = self.switch("ad-manual-gc", needed=1)
        self.assertEqual(switches, ["on"])
        self.assertEqual(result["start"], "start-1")
        self.assertEqual(result["seen"], 1)

    def test_a_silent_flag_is_switched_off_and_on_once_and_the_window_restarts(self) -> None:
        result, switches, messages = self.switch("ad-manual-gc", needed=2)
        self.assertEqual(switches, ["on", "off", "on"])
        self.assertEqual(result["start"], "start-2")  # the window starts at the second switch-on
        self.assertTrue(any("switching it off and on again" in message for message in messages))

    def test_a_flag_that_stays_silent_stops_the_run_with_a_clear_error(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            self.switch("ad-manual-gc", needed=99)
        text = str(raised.exception)
        self.assertIn("adManualGc=on", text)
        self.assertIn("service ad", text)
        self.assertIn("adManualGc enabled", text)

    def test_a_probe_only_warns_when_the_flag_stays_silent(self) -> None:
        result, switches, messages = self.switch("ad-manual-gc", needed=99, strict=False)
        self.assertEqual(switches, ["on", "off", "on"])
        self.assertEqual(result["seen"], 0)
        self.assertTrue(any("warning" in message for message in messages))

    def test_a_rare_fault_and_a_zero_gate_are_not_waited_for(self) -> None:
        self.assertTrue(self.faults["intl-shipping-slowdown"].get("rare"))
        result, switches, _ = self.switch("intl-shipping-slowdown", needed=99)
        self.assertEqual(switches, ["5sec"])
        self.assertEqual(result["start"], "start-1")
        result, switches, _ = self.switch("ad-manual-gc", needed=99, gate=0)
        self.assertEqual(switches, ["on"])

    def test_only_the_intl_shipping_fault_is_rare_and_still_unconfirmed(self) -> None:
        self.assertEqual([fault_id for fault_id, fault in self.faults.items() if fault.get("rare")], ["intl-shipping-slowdown"])
        self.assertTrue(self.faults["payment-unreachable"]["log_site_confirmed"])
        self.assertTrue(self.faults["cart-failure"]["log_site_confirmed"])
        self.assertFalse(self.faults["intl-shipping-slowdown"]["log_site_confirmed"])

    def test_the_gate_seconds_argument_defaults_to_sixty_and_accepts_zero(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "run", "--demo-dir", str(DEMO), "--gate-seconds", "-1"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(self.mod.GATE_SECONDS, 60)


if __name__ == "__main__":
    unittest.main()
