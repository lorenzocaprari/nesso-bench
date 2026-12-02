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
        self.assertIsNone(manifest["archive"]["sha256"])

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


if __name__ == "__main__":
    unittest.main()
