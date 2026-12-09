import copy
import hashlib
import importlib.machinery
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "fetch-otel-demo"
DEMO = ROOT / "test" / "scripts" / "fixtures" / "otel-demo" / "demo"
SHA = "a" * 64
CAPTURED = ["payment-failure", "product-catalog-lock-contention", "ad-manual-gc", "recommendation-cache-failure", "payment-unreachable", "cart-failure", "intl-shipping-slowdown"]


def load(path: pathlib.Path, name: str):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


def read(name: str) -> dict:
    return json.loads((ROOT / "test" / "eval" / "otel-demo" / name).read_text(encoding="utf-8"))


class CheckedInFilesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load(SCRIPT, "fetch_otel_demo_under_test")

    def test_committed_files_are_consistent(self) -> None:
        # The check CI relies on: pins, fault rules and the captured manifest agree.
        self.assertEqual(self.mod.check_all(), "captured")
        completed = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("(captured)", completed.stderr)

    def test_the_committed_manifest_is_a_pinned_release_capture(self) -> None:
        manifest = read("manifest.json")
        self.assertEqual(manifest["status"], "captured")
        self.assertFalse(manifest["probe"])
        self.assertEqual(manifest["storage"], "release")
        self.assertRegex(manifest["archive"]["sha256"], r"^[0-9a-f]{64}$")
        self.assertTrue(manifest["archive"]["url"].startswith("https://"))
        self.assertTrue(manifest["runner"]["development_only"])
        self.mod.require_captured(manifest)  # does not raise
        window_ids = {window["id"] for window in manifest["windows"]}
        faults = read("faults.json")["faults"]
        # The v2 capture holds a window for every fault, including the rare one that left no matching line.
        self.assertEqual(window_ids, {"baseline", *CAPTURED})
        self.assertEqual({fault["id"] for fault in faults if fault["id"] not in window_ids}, set())

    def test_every_image_is_pinned_by_digest(self) -> None:
        pins = read("pins.json")
        self.assertEqual(len(pins["images"]), 20)
        for service, ref in pins["images"].items():
            self.assertRegex(ref, r"@sha256:[0-9a-f]{64}$", service)
        self.assertEqual(pins["digest_kind"], "index")
        self.assertIn("2026-12-02", pins["digest_note"])
        self.assertRegex(pins["demo"]["commit"], r"^[0-9a-f]{40}$")

    def test_flags_are_in_the_demos_flag_file_vocabulary(self) -> None:
        faults = read("faults.json")
        self.assertEqual(
            [fault["id"] for fault in faults["faults"]],
            CAPTURED,
        )
        excluded = {entry["flag"] for entry in faults["excluded"]}
        self.assertFalse(excluded & {fault["flag"] for fault in faults["faults"]})


class FaultRuleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load(SCRIPT, "fetch_otel_demo_fault_rules")

    def test_rare_must_be_a_boolean(self) -> None:
        faults = read("faults.json")
        self.mod.check_faults(faults)  # does not raise
        faults["faults"][-1]["rare"] = "yes"
        with self.assertRaises(SystemExit) as raised:
            self.mod.check_faults(faults)
        self.assertIn("rare must be true or false", str(raised.exception))

    def test_a_symptom_needs_a_service_and_a_body_regex(self) -> None:
        faults = read("faults.json")
        payment = next(fault for fault in faults["faults"] if fault["id"] == "payment-failure")
        payment["rule"]["symptoms"] = [{"service": "frontend", "min_severity": "INFO"}]
        with self.assertRaises(SystemExit) as raised:
            self.mod.check_faults(faults)
        self.assertIn("body_regex", str(raised.exception))
        payment["rule"]["symptoms"] = [{"service": "frontend", "body_regex": "(unterminated"}]
        with self.assertRaises(SystemExit) as raised:
            self.mod.check_faults(faults)
        self.assertIn("body_regex", str(raised.exception))
        payment["rule"]["symptoms"] = "frontend"
        with self.assertRaises(SystemExit) as raised:
            self.mod.check_faults(faults)
        self.assertIn("symptoms", str(raised.exception))


class PinTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load(SCRIPT, "fetch_otel_demo_pins")

    def test_a_tag_without_a_digest_is_refused(self) -> None:
        pins = read("pins.json")
        pins["images"]["ad"] = "ghcr.io/open-telemetry/demo:3.1.0-ad"
        with self.assertRaises(SystemExit) as raised:
            self.mod.check_pins(pins)
        self.assertIn("not pinned by digest", str(raised.exception))

    def test_a_short_commit_is_refused(self) -> None:
        pins = read("pins.json")
        pins["demo"]["commit"] = pins["demo"]["commit"][:12]
        with self.assertRaises(SystemExit):
            self.mod.check_pins(pins)

    def test_compose_images_must_match_the_pins(self) -> None:
        pins = {
            "demo": {"tag": "3.1.0"},
            "images": {
                "ad": f"ghcr.io/open-telemetry/demo:3.1.0-ad@sha256:{SHA}",
                "flagd": f"ghcr.io/open-feature/flagd:v0.16.0@sha256:{SHA}",
                "otel-collector": (
                    "ghcr.io/open-telemetry/opentelemetry-collector-releases/opentelemetry-collector-contrib:0.159.0"
                    f"@sha256:{SHA}"
                ),
            },
        }
        self.mod.check_compose(DEMO, pins)  # the demo says latest; the pins use the release tag
        wrong_tag = copy.deepcopy(pins)
        wrong_tag["images"]["flagd"] = f"ghcr.io/open-feature/flagd:v0.17.0@sha256:{SHA}"
        with self.assertRaises(SystemExit) as raised:
            self.mod.check_compose(DEMO, wrong_tag)
        self.assertIn("flagd", str(raised.exception))
        missing = copy.deepcopy(pins)
        del missing["images"]["ad"]
        with self.assertRaises(SystemExit) as raised:
            self.mod.check_compose(DEMO, missing)
        self.assertIn("no pin", str(raised.exception))
        extra = copy.deepcopy(pins)
        extra["images"]["quote"] = f"ghcr.io/open-telemetry/demo:3.1.0-quote@sha256:{SHA}"
        with self.assertRaises(SystemExit) as raised:
            self.mod.check_compose(DEMO, extra)
        self.assertIn("quote", str(raised.exception))


class ManifestTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load(SCRIPT, "fetch_otel_demo_manifest")
        cls.pins = read("pins.json")
        cls.faults = read("faults.json")["faults"]

    def captured(self, **changes) -> dict:
        windows = [
            {"id": "baseline", "flag": None, "variant": None, "start": "2026-12-03T10:00:00.000000Z", "end": "2026-12-03T10:05:00.000000Z"},
            {"id": "payment-failure", "flag": "paymentFailure", "variant": "100%", "start": "2026-12-03T10:05:00.000000Z", "end": "2026-12-03T10:07:00.000000Z"},
        ]
        manifest = {
            "schema": 1,
            "status": "captured",
            "demo": {key: self.pins["demo"][key] for key in ("repo", "tag", "commit")},
            "digest_kind": "index",
            "images": self.pins["images"],
            "storage": "release",
            "archive": {"name": "x.tar.gz", "path": None, "url": "https://example.invalid/x.tar.gz", "sha256": SHA, "bytes": 10},
            "windows": windows,
            "load": {"LOCUST_USERS": "5", "LOCUST_SPAWN_RATE": None},
            "runner": {"development_only": True},
            "probe": False,
        }
        manifest.update(changes)
        return manifest

    def check(self, manifest: dict, root: pathlib.Path = ROOT) -> str:
        return self.mod.check_manifest(manifest, self.pins, self.faults, root)

    def refused(self, manifest: dict, text: str, root: pathlib.Path = ROOT) -> None:
        with self.assertRaises(SystemExit) as raised:
            self.check(manifest, root)
        self.assertIn(text, str(raised.exception))

    def placeholder(self) -> dict:
        """A placeholder manifest built here; the committed one is a capture."""
        return {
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

    def test_the_placeholder_is_accepted_and_refused_for_data(self) -> None:
        manifest = self.placeholder()
        self.assertEqual(self.check(manifest), "placeholder")
        with self.assertRaises(SystemExit) as raised:
            self.mod.require_captured(manifest)
        self.assertIn("placeholder", str(raised.exception))
        # The command that fetches data stops at the placeholder, whatever the committed manifest is.
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with mock.patch.object(self.mod, "MANIFEST", path):
                with self.assertRaises(SystemExit) as raised:
                    self.mod.main(["--out-dir", str(pathlib.Path(temp) / "out")])
            self.assertIn("placeholder", str(raised.exception))
            self.assertFalse((pathlib.Path(temp) / "out").exists())

    def test_a_placeholder_cannot_carry_data(self) -> None:
        manifest = self.placeholder()
        manifest["archive"]["sha256"] = SHA
        self.refused(manifest, "empty archive")
        manifest = self.placeholder()
        manifest["note"] = ""
        self.refused(manifest, "say so in note")
        manifest = self.placeholder()
        manifest["storage"] = "release"
        self.refused(manifest, "no storage and no windows")

    def test_a_valid_capture_passes(self) -> None:
        self.assertEqual(self.check(self.captured()), "captured")

    def test_captures_that_do_not_match_the_pins_are_refused(self) -> None:
        other = dict(self.pins["images"], ad=f"ghcr.io/open-telemetry/demo:3.1.0-ad@sha256:{SHA}")
        self.refused(self.captured(images=other), "differ from pins.json")
        manifest = self.captured()
        manifest["demo"]["commit"] = "b" * 40
        self.refused(manifest, "commit differs")

    def test_probe_runs_and_bad_windows_are_refused(self) -> None:
        self.refused(self.captured(probe=True), "probe run")
        manifest = self.captured()
        manifest["windows"][1]["start"] = "2026-12-03T10:04:00.000000Z"
        self.refused(manifest, "overlaps")
        manifest = self.captured()
        manifest["windows"][1]["end"] = manifest["windows"][1]["start"]
        self.refused(manifest, "ends before it starts")
        manifest = self.captured()
        manifest["windows"][1]["id"] = "no-such-fault"
        self.refused(manifest, "not a fault")
        manifest = self.captured()
        manifest["windows"][1]["variant"] = "10%"
        self.refused(manifest, "differs from faults.json")
        manifest = self.captured()
        manifest["windows"][0]["start"] = "2026-12-03 10:00:00"
        self.refused(manifest, "must be UTC")
        manifest = self.captured()
        manifest["windows"] = manifest["windows"][1:]
        self.refused(manifest, "baseline")

    def test_storage_rules(self) -> None:
        manifest = self.captured()
        manifest["archive"]["url"] = "http://example.invalid/x"
        self.refused(manifest, "https")
        self.refused(self.captured(storage="somewhere"), "storage must be")
        # A committed file is checked on disk, and may not exceed the large-file limit.
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            data = b"export"
            (root / "x.tar.gz").write_bytes(data)
            archive = {"name": "x.tar.gz", "path": "x.tar.gz", "url": None, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
            repo = self.captured(storage="repo", archive=archive)
            self.assertEqual(self.check(repo, root), "captured")
            self.refused(self.captured(storage="repo", archive=dict(archive, sha256=SHA)), "does not match", root)
            self.refused(self.captured(storage="repo", archive=dict(archive, path="../x.tar.gz")), "relative path", root)
            self.refused(self.captured(storage="repo", archive=dict(archive, bytes=600 * 1024)), "release asset", root)


class FetchArchiveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load(SCRIPT, "fetch_otel_demo_archive")

    def manifest(self, source: pathlib.Path, sha256: str, size: int, storage: str = "release") -> dict:
        archive = {"name": "x.tar.gz", "path": None, "url": source.as_uri(), "sha256": sha256, "bytes": size}
        return {"storage": storage, "archive": archive}

    def test_a_matching_download_is_kept_and_a_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            directory = pathlib.Path(temp)
            source = directory / "source.bin"
            source.write_bytes(b"synthetic export")
            good = hashlib.sha256(b"synthetic export").hexdigest()
            out = directory / "out"
            path = self.mod.fetch_archive(self.manifest(source, good, 16), out)
            self.assertEqual(path.read_bytes(), b"synthetic export")
            # A second call uses the cache.
            self.assertEqual(self.mod.fetch_archive(self.manifest(source, good, 16), out), path)
            out2 = directory / "out2"
            with self.assertRaises(SystemExit) as raised:
                self.mod.fetch_archive(self.manifest(source, SHA, 16), out2)
            self.assertIn("sha256 mismatch", str(raised.exception))
            self.assertFalse((out2 / "x.tar.gz").exists())
            self.assertFalse((out2 / "x.tar.gz.partial").exists())
            with self.assertRaises(SystemExit) as raised:
                self.mod.fetch_archive(self.manifest(source, good, 17), directory / "out3")
            self.assertIn("size mismatch", str(raised.exception))

    def test_a_committed_file_is_copied_and_checked(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            (root / "data").mkdir()
            (root / "data" / "x.tar.gz").write_bytes(b"abc")
            archive = {"name": "x.tar.gz", "path": "data/x.tar.gz", "url": None, "sha256": hashlib.sha256(b"abc").hexdigest(), "bytes": 3}
            out = self.mod.fetch_archive({"storage": "repo", "archive": archive}, root / "out", root)
            self.assertEqual(out.read_bytes(), b"abc")
            (root / "data" / "x.tar.gz").write_bytes(b"abd")
            (root / "out" / "x.tar.gz").unlink()
            with self.assertRaises(SystemExit):
                self.mod.fetch_archive({"storage": "repo", "archive": archive}, root / "out", root)

    def test_only_https_and_file_urls(self) -> None:
        with self.assertRaises(SystemExit):
            self.mod.download("ftp://example.invalid/x", pathlib.Path(tempfile.gettempdir()) / "never")


class DemoFixtureTest(unittest.TestCase):
    def test_fixture_demo_is_a_small_tree(self) -> None:
        self.assertTrue((DEMO / "compose.yaml").is_file())
        total = sum(path.stat().st_size for path in (ROOT / "test" / "scripts" / "fixtures" / "otel-demo").rglob("*") if path.is_file())
        self.assertLess(total, 50 * 1024)


if __name__ == "__main__":
    unittest.main()
