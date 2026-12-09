import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "engine-checks"

LOG = "alpha one\nbeta two\ngamma three\nalpha four\ndelta five\nepsilon six\n"
QUERIES = (
    '{"id":"q1","class":"exact_id","query":"alpha","relevant_lines":[1]}\n'
    '{"id":"q2","class":"exact_id","query":"beta","relevant_lines":[2]}\n'
    '{"id":"q3","class":"exact_id","query":"gamma","relevant_lines":[3]}\n'
    '{"id":"t1","class":"exact_id","query":"TESTONLYROW","relevant_lines":[4],"split":"test"}\n'
    '{"id":"h1","class":"exact_id","query":"HELDOUTROW","relevant_lines":[5],"split":"heldout"}\n'
    '{"id":"m1","class":"exact_id","query":"MULTILINEROW","relevant_lines":[6],"split":"multiline"}\n'
)

FAKE_NESSO = textwrap.dedent(
    """\
    #!/usr/bin/env python3
    import json, os, random, shutil, sys, time
    args = sys.argv[1:]
    if args[:1] == ["-V"]:
        print("nesso 9.8.7 (fake)")
        sys.exit(0)
    if args[:1] == ["index"]:
        shutil.copy(args[args.index("-i") + 1] if "-i" in args else args[args.index("-o") + 2],
                    args[args.index("-o") + 1])
        sys.exit(0)
    if args[:1] == ["search"]:
        query = args[1]
        seen = os.environ.get("FAKE_SEEN_QUERIES")
        if seen:
            open(seen, "a").write(query + "\\n")
        lines = open(args[args.index("-i") + 1]).read().splitlines()
        order = sorted(range(1, len(lines) + 1), key=lambda n: (query not in lines[n - 1], n))
        if os.environ.get("FAKE_NONDET"):
            random.shuffle(order)
        for rank, line in enumerate(order[:10], start=1):
            row = {"rank": rank, "line": line, "score": 1.0 / rank}
            if os.environ.get("FAKE_VARY"):
                row["elapsed_ns"] = time.time_ns()
            print(json.dumps(row, separators=(",", ":")))
        sys.exit(0)
    sys.exit(2)
    """
)

FAKE_XERJ = textwrap.dedent(
    """\
    #!/usr/bin/env python3
    import json, os, random, sys, http.server
    if "-V" in sys.argv[1:]:
        print("xerj 9.9.9-fake")
        sys.exit(0)
    port = int(sys.argv[sys.argv.index("--port") + 1])
    docs = {}
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def reply(self, payload):
            body = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def body(self):
            return self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode()
        def do_GET(self):
            self.reply({"status": "green"})
        def do_DELETE(self):
            docs.clear()
            self.reply({"acknowledged": True})
        def do_PUT(self):
            self.body()
            self.reply({"acknowledged": True})
        def do_POST(self):
            raw = self.body()
            if self.path.endswith("/_bulk"):
                rows = [json.loads(x) for x in raw.splitlines() if x.strip()]
                for meta, doc in zip(rows[0::2], rows[1::2]):
                    docs[meta["index"]["_id"]] = doc["text"]
                self.reply({"errors": False, "items": []})
            elif self.path.endswith("/_search"):
                words = json.loads(raw)["query"]["match"]["text"].lower().split()
                hits = []
                for doc_id, text in docs.items():
                    score = float(sum(word in text.lower() for word in words))
                    if os.environ.get("FAKE_NONDET"):
                        score = random.random()
                    if score > 0:
                        hits.append({"_id": doc_id, "_score": score})
                self.reply({"hits": {"hits": hits}})
            else:
                self.reply({})
    http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
    """
)

FAKE_RG = '#!/bin/sh\nif [ "$1" = "--version" ]; then echo "ripgrep 9.9.9-fake"; exit 0; fi\nexec grep "$@"\n'

FAKE_DOCKER = textwrap.dedent(
    """\
    #!/usr/bin/env python3
    import os, sys
    args = sys.argv[1:]
    if args[:2] == ["rm", "-f"]:
        with open(os.environ["FAKE_DOCKER_ARGS"] + ".rm", "a") as handle:
            handle.write(" ".join(args) + "\\n")
        sys.exit(0)
    with open(os.environ["FAKE_DOCKER_ARGS"], "w") as handle:
        handle.write("\\n".join(args[:-1]))
    if os.environ.get("FAKE_DOCKER_FAIL"):
        sys.stderr.write("cannot connect to the daemon at /var/run/fake.sock\\n")
        sys.exit(125)
    if os.environ.get("FAKE_DOCKER_HANG"):
        import time
        time.sleep(30)
    script = args[-1]
    sizes = {"install-nesso": (111, 222, 3.5), "ripgrep": (333, 444, 1.25), "xerj": (555, 666, 7.0)}
    for marker, (down, installed, seconds) in sizes.items():
        if marker in script:
            print("nesso-bench-check download_bytes=%d" % down)
            print("nesso-bench-check installed_bytes=%d" % installed)
            print("nesso-bench-check seconds_to_first_answer=%s" % seconds)
    """
)

FAKE_STRACE = textwrap.dedent(
    """\
    #!/usr/bin/env python3
    import os, subprocess, sys
    args = sys.argv[1:]
    out = args[args.index("-o") + 1]
    command = args[args.index("--") + 1:]
    with open(out, "w") as handle:
        handle.write(os.environ.get("FAKE_STRACE_TEXT", ""))
    sys.exit(subprocess.run(command).returncode)
    """
)


def load_script():
    loader = importlib.machinery.SourceFileLoader("engine_checks", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None:
        raise AssertionError(f"cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


def write_exec(path: pathlib.Path, text: str) -> pathlib.Path:
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def tool_path(directory: pathlib.Path, extra: dict[str, str] | None = None, links: tuple[str, ...] = ()) -> str:
    """A PATH holding only the tools a fake run needs, plus the given fake executables."""
    bin_dir = directory / "path-bin"
    bin_dir.mkdir(exist_ok=True)
    wanted = ["sh", "env", "grep", "bash", "awk", "sleep", "cat", "head", "du", "cut", *links]
    for name in wanted:
        found = shutil.which(name)
        if found and not (bin_dir / name).exists():
            (bin_dir / name).symlink_to(found)
    if not (bin_dir / "python3").exists():
        (bin_dir / "python3").symlink_to(sys.executable)
    for name, text in (extra or {}).items():
        write_exec(bin_dir / name, text)
    return str(bin_dir)


class Fixture:
    """A temp dir with a dev log, a query file, and the fake engines."""

    def __init__(self, test: unittest.TestCase) -> None:
        self.directory = pathlib.Path(tempfile.mkdtemp(prefix="engine-checks-test-"))
        test.addCleanup(shutil.rmtree, self.directory, True)
        self.log = self.directory / "sample.log"
        self.log.write_text(LOG, encoding="utf-8")
        self.queries = self.directory / "queries.jsonl"
        self.queries.write_text(QUERIES, encoding="utf-8")
        self.nesso = write_exec(self.directory / "fake-nesso", FAKE_NESSO)
        self.xerj = write_exec(self.directory / "fake-xerj", FAKE_XERJ)
        self.seen = self.directory / "seen-queries.txt"
        self.docker_args = self.directory / "docker-args.txt"
        self.model_dir = self.directory / "model"
        self.model_dir.mkdir()

    def argv(self, *extra: str) -> list[str]:
        return [
            "--queries", str(self.queries),
            "--log", str(self.log),
            "--binary", str(self.nesso),
            "--model-dir", str(self.model_dir),
            "--xerj-bin", str(self.xerj),
            "--sample-interval", "0.02",
            *extra,
        ]  # fmt: skip

    def env(self, path: str, **more: str) -> dict[str, str]:
        env = {"PATH": path, "FAKE_SEEN_QUERIES": str(self.seen), "FAKE_DOCKER_ARGS": str(self.docker_args)}
        env.update(more)
        return env


class ParsingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_script()

    def test_proc_table_listener_and_outbound(self) -> None:
        header = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
        listen = "   0: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000  0 0 111 1 0 100 0 0 10 0\n"
        loop = "   1: 0100007F:C000 0100007F:1F90 01 00000000:00000000 00:00000000 00000000  0 0 112 1 0 100 0 0 10 0\n"
        ext = "   2: 0100007F:D000 08080808:01BB 01 00000000:00000000 00:00000000 00000000  0 0 113 1 0 100 0 0 10 0\n"
        rows = self.mod.parse_net_table(header + listen + loop + ext)
        self.assertEqual(len(rows), 3)
        self.assertEqual(self.mod.classify_rows(rows, [], {111}), (True, False))
        self.assertEqual(self.mod.classify_rows(rows, [], {112}), (False, False))
        self.assertEqual(self.mod.classify_rows(rows, [], {113}), (False, True))
        self.assertEqual(self.mod.classify_rows(rows, [], {999}), (False, False))

    def test_proc_table_ipv6_and_mapped_loopback(self) -> None:
        header = "  sl  local_address rem_address st\n"
        loop6 = "   0: " + "00000000000000000000000001000000:1F90 " + "00000000000000000000000001000000:C000 01 0 0 0 0 0 0 21\n"
        mapped = "   1: " + "0000000000000000FFFF00000100007F:1F90 " + "0000000000000000FFFF00000100007F:C000 01 0 0 0 0 0 0 22\n"
        rows = self.mod.parse_net_table(header + loop6 + mapped)
        self.assertEqual(self.mod.classify_rows([], rows, {21, 22}), (False, False))

    def test_strace_listener_loopback_and_external(self) -> None:
        text = textwrap.dedent(
            """\
            101 bind(3, {sa_family=AF_INET, sin_port=htons(9200), sin_addr=inet_addr("127.0.0.1")}, 16) = 0
            101 listen(3, 128) = 0
            102 connect(4, {sa_family=AF_INET, sin_port=htons(9200), sin_addr=inet_addr("127.0.0.1")}, 16) = 0
            102 connect(5, {sa_family=AF_UNIX, sun_path="/tmp/x"}, 110) = 0
            """
        )
        self.assertEqual(self.mod.parse_strace(text), (True, False))
        external = text + '103 connect(6, {sa_family=AF_INET, sin_port=htons(443), sin_addr=inet_addr("192.0.2.9")}, 16) = -1 EINPROGRESS\n'
        self.assertEqual(self.mod.parse_strace(external), (True, True))
        v6 = '7 sendto(3, "x", 1, 0, {sa_family=AF_INET6, sin6_port=htons(53), inet_pton(AF_INET6, "2001:db8::1", &sin6_addr)}, 28) = 1\n'
        self.assertEqual(self.mod.parse_strace(v6), (False, True))
        failed_listen = "8 listen(3, 1) = -1 EADDRINUSE\n"
        self.assertEqual(self.mod.parse_strace(failed_listen), (False, False))

    def test_strace_resumed_calls(self) -> None:
        ok = '9 listen(3, 128 <unfinished ...>\n10 write(1, "x", 1) = 1\n9 <... listen resumed>) = 0\n'
        self.assertEqual(self.mod.parse_strace(ok), (True, False))
        tagged = "[pid 9] listen(3, 128 <unfinished ...>\n[pid 9] <... listen resumed>) = 0\n"
        self.assertEqual(self.mod.parse_strace(tagged), (True, False))
        failed = "9 listen(3, 1 <unfinished ...>\n9 <... listen resumed>) = -1 EADDRINUSE\n"
        self.assertEqual(self.mod.parse_strace(failed), (False, False))
        connect = (
            '11 connect(6, {sa_family=AF_INET, sin_port=htons(443), sin_addr=inet_addr("192.0.2.9")}, 16 <unfinished ...>\n'
            "11 <... connect resumed>) = 0\n"
        )
        self.assertEqual(self.mod.parse_strace(connect), (False, True))

    def test_scrub_removes_absolute_paths(self) -> None:
        text = "first\nerror: nesso binary not found: /home/someone/build/nesso (tried /tmp/x/y)"
        scrubbed = self.mod.scrub(text)
        self.assertNotIn("/home", scrubbed)
        self.assertNotIn("/tmp", scrubbed)
        self.assertIn("<path>", scrubbed)


class SplitGuardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_script()
        cls.eval_mod = cls.mod.load_eval()

    def test_test_heldout_multiline_rows_are_never_selected(self) -> None:
        fixture = Fixture(self)
        queries = self.mod.load_dev_queries(self.eval_mod, fixture.queries, None)
        self.assertEqual([query.id for query in queries], ["q1", "q2", "q3"])
        self.assertTrue(all(query.split == "dev" for query in queries))
        self.assertNotIn("TESTONLYROW", [query.query for query in queries])

    def test_file_with_only_test_rows_is_rejected(self) -> None:
        fixture = Fixture(self)
        fixture.queries.write_text(
            '{"id":"t1","class":"exact_id","query":"x","relevant_lines":[1],"split":"test"}\n', encoding="utf-8"
        )
        with self.assertRaises(SystemExit):
            self.mod.load_dev_queries(self.eval_mod, fixture.queries, None)

    def test_other_splits_are_refused_by_the_cli(self) -> None:
        fixture = Fixture(self)
        for split in ("test", "heldout", "multiline", "all"):
            with self.subTest(split=split), contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as raised:
                    self.mod.parse_args(fixture.argv("--split", split, "--out", str(fixture.directory)))
                self.assertEqual(raised.exception.code, 2)
                self.assertIn("invalid choice", err.getvalue())

    def test_workload_never_runs_a_non_dev_query(self) -> None:
        fixture = Fixture(self)
        path = tool_path(fixture.directory, {"rg": FAKE_RG})
        args = self.mod.parse_args(fixture.argv("--out", str(fixture.directory / "out")))
        with mock.patch.dict(os.environ, fixture.env(path), clear=True):
            self.mod.check_runtime(self.eval_mod, "nesso", args)
            self.mod.check_runtime(self.eval_mod, "ripgrep", args)
        seen = fixture.seen.read_text()
        self.assertIn("alpha", seen)
        for forbidden in ("TESTONLYROW", "HELDOUTROW", "MULTILINEROW"):
            self.assertNotIn(forbidden, seen)


class NetworkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_script()

    def _observe(self, argv, **patches):
        with mock.patch.object(self.mod.shutil, "which", return_value=None):
            return self.mod.observe(argv, interval=0.02, timeout=60.0)

    @unittest.skipUnless(sys.platform.startswith("linux"), "needs /proc")
    def test_loopback_listener_is_seen_and_is_not_outbound(self) -> None:
        if not self.mod.proc_sampling_works():
            self.skipTest("/proc cannot show sockets here")
        code = (
            "import socket, time\n"
            "s = socket.socket(); s.bind(('127.0.0.1', 0)); s.listen(1)\n"
            "time.sleep(0.8)\n"
        )
        observation = self._observe([sys.executable, "-c", code])
        self.assertEqual(observation.method, "proc-sampling")
        self.assertTrue(observation.loopback_listener)
        self.assertFalse(observation.outbound_connection)
        cell = self.mod.network_cell(observation, "")
        self.assertIs(cell["loopback_listener"], True)
        self.assertIs(cell["outbound_connection"], False)

    @unittest.skipUnless(sys.platform.startswith("linux"), "needs /proc")
    def test_tree_pids_follows_children_instead_of_scanning_every_process(self) -> None:
        # A full /proc scan can take longer than a short-lived listener. The walk must
        # read the children file so a sample finishes while the process is still up.
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])

        def stop() -> None:
            child.kill()
            child.wait(timeout=5)

        self.addCleanup(stop)
        real = os.listdir

        def listdir(path: object) -> list[str]:
            if os.fspath(path) == "/proc":
                return []
            return real(os.fspath(path))

        with mock.patch.object(self.mod.os, "listdir", side_effect=listdir):
            found = self.mod.tree_pids(os.getpid())
        self.assertIn(child.pid, found)

    @unittest.skipUnless(sys.platform.startswith("linux"), "needs /proc")
    def test_listener_in_a_child_process_is_in_the_tree(self) -> None:
        if not self.mod.proc_sampling_works():
            self.skipTest("/proc cannot show sockets here")
        child = "import socket, time; s = socket.socket(); s.bind(('127.0.0.1', 0)); s.listen(1); time.sleep(0.8)"
        code = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])"
        observation = self._observe([sys.executable, "-c", code])
        self.assertTrue(observation.loopback_listener)

    def test_outbound_connection_with_a_test_double_observer(self) -> None:
        with (
            mock.patch.object(self.mod, "proc_sampling_works", return_value=True),
            mock.patch.object(self.mod, "sample_tree", return_value=(False, True)),
        ):
            observation = self._observe([sys.executable, "-c", "import time; time.sleep(0.1)"])
        self.assertEqual(observation.method, "proc-sampling")
        self.assertTrue(observation.outbound_connection)
        self.assertFalse(observation.loopback_listener)

    def test_unobservable_sandbox_is_not_measured(self) -> None:
        with mock.patch.object(self.mod, "proc_sampling_works", return_value=False):
            observation = self._observe([sys.executable, "-c", "pass"])
        self.assertEqual(observation.returncode, 0)
        self.assertIsNone(observation.loopback_listener)
        cell = self.mod.network_cell(observation, "")
        self.assertEqual(cell["loopback_listener"], "not measured")
        self.assertEqual(cell["outbound_connection"], "not measured")
        self.assertEqual(cell["method"], "not measured")
        self.assertTrue(cell["reason"])

    def test_permission_failure_is_not_measured(self) -> None:
        with (
            mock.patch.object(self.mod, "proc_sampling_works", return_value=True),
            mock.patch.object(self.mod, "sample_tree", side_effect=PermissionError("denied")),
        ):
            observation = self._observe([sys.executable, "-c", "import time; time.sleep(0.1)"])
        self.assertIsNone(observation.loopback_listener)
        cell = self.mod.network_cell(observation, "")
        self.assertEqual(cell["loopback_listener"], "not measured")
        self.assertEqual(cell["outbound_connection"], "not measured")
        self.assertTrue(cell["reason"])

    def test_exit_race_is_not_a_permission_failure(self) -> None:
        with (
            mock.patch.object(self.mod, "proc_sampling_works", return_value=True),
            mock.patch.object(self.mod, "sample_tree", side_effect=FileNotFoundError("gone")),
        ):
            observation = self._observe([sys.executable, "-c", "import time; time.sleep(0.1)"])
        self.assertIs(observation.loopback_listener, False)

    def test_denied_fd_directory_raises(self) -> None:
        with mock.patch.object(self.mod.os, "listdir", side_effect=PermissionError("denied")):
            with self.assertRaises(PermissionError):
                self.mod.socket_inodes({os.getpid()})
        with mock.patch.object(self.mod.os, "listdir", side_effect=FileNotFoundError("gone")):
            self.assertEqual(self.mod.socket_inodes({os.getpid()}), set())

    def test_strace_is_preferred_when_it_works(self) -> None:
        fixture = Fixture(self)
        path = tool_path(fixture.directory, {"strace": FAKE_STRACE})
        text = (
            "5 listen(3, 128) = 0\n"
            '6 connect(4, {sa_family=AF_INET, sin_port=htons(443), sin_addr=inet_addr("192.0.2.9")}, 16) = -1 EINPROGRESS\n'
        )
        env = {"PATH": path, "FAKE_STRACE_TEXT": text}
        with mock.patch.dict(os.environ, env, clear=True):
            observation = self.mod.observe([sys.executable, "-c", "print('ok')"], interval=0.02, timeout=60.0)
        self.assertEqual(observation.method, "strace")
        self.assertTrue(observation.loopback_listener)
        self.assertTrue(observation.outbound_connection)
        self.assertEqual(observation.stdout.strip(), "ok")

    def test_failing_worker_is_not_measured(self) -> None:
        fixture = Fixture(self)
        fixture.log.unlink()
        path = tool_path(fixture.directory)
        args = self.mod.parse_args(fixture.argv("--out", str(fixture.directory / "out")))
        eval_mod = self.mod.load_eval()
        with mock.patch.dict(os.environ, fixture.env(path), clear=True):
            network, determinism = self.mod.check_runtime(eval_mod, "nesso", args)
        self.assertEqual(network["loopback_listener"], "not measured")
        self.assertEqual(determinism["identical_rankings"], "not measured")
        self.assertNotIn(str(fixture.directory), json.dumps([network, determinism]))

    def test_xerj_node_listens_on_loopback_and_nesso_and_ripgrep_do_not(self) -> None:
        if not self.mod.proc_sampling_works():
            self.skipTest("/proc cannot show sockets here")
        fixture = Fixture(self)
        path = tool_path(fixture.directory, {"rg": FAKE_RG})
        args = self.mod.parse_args(fixture.argv("--out", str(fixture.directory / "out")))
        eval_mod = self.mod.load_eval()
        with mock.patch.dict(os.environ, fixture.env(path), clear=True):
            cells = {name: self.mod.check_runtime(eval_mod, name, args)[0] for name in self.mod.ENGINES}
            # Sampling can miss a fake node that lives for a fraction of a second on a loaded machine; the
            # script says so in its report, so give the sampler a few tries before calling it a failure.
            for _ in range(4):
                if cells["xerj"]["loopback_listener"] is True:
                    break
                cells["xerj"] = self.mod.check_runtime(eval_mod, "xerj", args)[0]
        self.assertIs(cells["xerj"]["loopback_listener"], True)
        self.assertIs(cells["xerj"]["outbound_connection"], False)
        self.assertIs(cells["nesso"]["loopback_listener"], False)
        self.assertIs(cells["ripgrep"]["loopback_listener"], False)


class DeterminismTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_script()
        cls.eval_mod = cls.mod.load_eval()

    def test_compare_runs_identical_and_differing(self) -> None:
        one = {"rankings": {"a": [1, 2], "b": [3]}, "raw_sha256": None}
        same = self.mod.compare_runs(one, {"rankings": {"a": [1, 2], "b": [3]}, "raw_sha256": None})
        self.assertEqual(same, {"queries": 2, "identical_rankings": True, "differing_queries": 0})
        other = self.mod.compare_runs(one, {"rankings": {"a": [2, 1], "b": [3]}, "raw_sha256": None})
        self.assertFalse(other["identical_rankings"])
        self.assertEqual(other["differing_queries"], 1)
        self.assertNotIn("identical_bytes", other)

    def test_compare_runs_bytes_for_nesso(self) -> None:
        a = {"rankings": {"a": [1]}, "raw_sha256": "x"}
        self.assertTrue(self.mod.compare_runs(a, dict(a))["identical_bytes"])
        self.assertFalse(self.mod.compare_runs(a, {"rankings": {"a": [1]}, "raw_sha256": "y"})["identical_bytes"])

    def _cells(self, fixture: Fixture, **env: str) -> dict:
        path = tool_path(fixture.directory, {"rg": FAKE_RG})
        args = self.mod.parse_args(fixture.argv("--out", str(fixture.directory / "out")))
        with mock.patch.dict(os.environ, fixture.env(path, **env), clear=True):
            return {name: self.mod.check_runtime(self.eval_mod, name, args)[1] for name in self.mod.ENGINES}

    def test_identical_fake_engines(self) -> None:
        cells = self._cells(Fixture(self))
        for name, cell in cells.items():
            with self.subTest(engine=name):
                self.assertTrue(cell["identical_rankings"])
                self.assertEqual(cell["differing_queries"], 0)
                self.assertEqual(cell["queries"], 3)
        self.assertTrue(cells["nesso"]["identical_bytes"])
        self.assertNotIn("identical_bytes", cells["ripgrep"])

    def test_nondeterministic_order_is_counted(self) -> None:
        cells = self._cells(Fixture(self), FAKE_NONDET="1")
        self.assertFalse(cells["nesso"]["identical_rankings"])
        self.assertGreater(cells["nesso"]["differing_queries"], 0)
        self.assertFalse(cells["xerj"]["identical_rankings"])
        self.assertTrue(cells["ripgrep"]["identical_rankings"])

    def test_run_command_keeps_raw_bytes_on_request(self) -> None:
        mod = self.mod.load_eval()
        command = [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'a\\r\\nb\\n')"]
        plain = mod.run_command(command, label="x")
        self.assertEqual(plain.stdout, "a\nb\n")
        self.assertFalse(hasattr(plain, "stdout_bytes"))
        raw = mod.run_command(command, label="x", capture_bytes=True)
        self.assertEqual(raw.stdout_bytes, b"a\r\nb\n")

    def test_timed_out_second_pass_stops_its_process_tree(self) -> None:
        fixture = Fixture(self)
        pidfile = fixture.directory / "child.pid"
        child = f"import os, time; open({str(pidfile)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
        code = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(60)"
        args = mock.Mock(worker_timeout=1.5)
        with mock.patch.object(self.mod, "worker_argv", return_value=[sys.executable, "-c", code]):
            result, reason = self.mod.run_plain("nesso", args)
        self.assertIsNone(result)
        self.assertIn("TimeoutExpired", reason)
        if pidfile.exists():
            pid = int(pidfile.read_text())
            time.sleep(0.2)
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def test_bytes_differ_while_rankings_match(self) -> None:
        cells = self._cells(Fixture(self), FAKE_VARY="1")
        self.assertTrue(cells["nesso"]["identical_rankings"])
        self.assertFalse(cells["nesso"]["identical_bytes"])


class InstallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_script()

    def _args(self, fixture: Fixture, *extra: str):
        return self.mod.parse_args(fixture.argv("--out", str(fixture.directory / "out"), *extra))

    def test_no_runtime_is_not_measured_with_a_reason(self) -> None:
        fixture = Fixture(self)
        args = self._args(fixture, "--container-image", "example.invalid/image")
        with mock.patch.object(self.mod, "find_runtime", return_value=None):
            cell = self.mod.install_cell("nesso", args, "0.4.0", "alpha", 123)
        for key in ("steps", "download_bytes", "installed_bytes", "seconds_to_first_answer"):
            self.assertEqual(cell[key], "not measured")
        self.assertIn("no container runtime", cell["reason"])
        self.assertEqual(cell["installed_bytes_local"], 123)

    def test_no_image_is_not_measured(self) -> None:
        fixture = Fixture(self)
        path = tool_path(fixture.directory, {"docker": FAKE_DOCKER})
        with mock.patch.dict(os.environ, fixture.env(path), clear=True):
            cell = self.mod.install_cell("ripgrep", self._args(fixture), "0.4.0", "alpha", "not measured")
        self.assertEqual(cell["steps"], "not measured")
        self.assertIn("container-image", cell["reason"])
        self.assertFalse(fixture.docker_args.exists())

    def test_fake_runtime_numbers_are_parsed(self) -> None:
        for runtime in ("docker", "podman"):
            for engine, expected in (("nesso", (111, 222, 3.5)), ("ripgrep", (333, 444, 1.25)), ("xerj", (555, 666, 7.0))):
                with self.subTest(runtime=runtime, engine=engine):
                    fixture = Fixture(self)
                    path = tool_path(fixture.directory, {runtime: FAKE_DOCKER})
                    args = self._args(fixture, "--container-image", "example.invalid/image")
                    with mock.patch.dict(os.environ, fixture.env(path), clear=True):
                        cell = self.mod.install_cell(engine, args, "0.4.0", "alpha", 77)
                    self.assertEqual(cell["download_bytes"], expected[0])
                    self.assertEqual(cell["installed_bytes"], expected[1])
                    self.assertEqual(cell["seconds_to_first_answer"], expected[2])
                    self.assertEqual(cell["steps"], len(cell["step_names"]))
                    self.assertGreaterEqual(cell["steps"], 3)
                    self.assertEqual(cell["installed_bytes_local"], 77)
                    recorded = fixture.docker_args.read_text()
                    self.assertIn("example.invalid/image", recorded)
                    self.assertIn(":/repo/scripts/install-competitors:ro", recorded)

    def test_container_is_named_and_removed_after_timeout(self) -> None:
        fixture = Fixture(self)
        path = tool_path(fixture.directory, {"docker": FAKE_DOCKER})
        args = self._args(fixture, "--container-image", "example.invalid/image")
        args.container_timeout = 1
        with mock.patch.dict(os.environ, fixture.env(path, FAKE_DOCKER_HANG="1"), clear=True):
            cell = self.mod.install_cell("nesso", args, "0.4.0", "alpha", "not measured")
        self.assertIn("TimeoutExpired", cell["reason"])
        recorded = fixture.docker_args.read_text().split("\n")
        name = recorded[recorded.index("--name") + 1]
        self.assertTrue(name.startswith("engine-checks-"))
        removed = pathlib.Path(str(fixture.docker_args) + ".rm").read_text()
        self.assertEqual(removed.strip(), f"rm -f {name}")

    def test_failing_runtime_is_not_measured(self) -> None:
        fixture = Fixture(self)
        path = tool_path(fixture.directory, {"docker": FAKE_DOCKER})
        args = self._args(fixture, "--container-image", "example.invalid/image")
        with mock.patch.dict(os.environ, fixture.env(path, FAKE_DOCKER_FAIL="1"), clear=True):
            cell = self.mod.install_cell("nesso", args, "0.4.0", "alpha", "not measured")
        for key in ("steps", "download_bytes", "installed_bytes", "seconds_to_first_answer"):
            self.assertEqual(cell[key], "not measured")
        self.assertIn("container run failed", cell["reason"])
        self.assertNotIn("/var/run", cell["reason"])

    def test_local_size_is_a_separate_field(self) -> None:
        fixture = Fixture(self)
        installed = fixture.directory / "installed"
        installed.mkdir()
        (installed / "bin").write_bytes(b"x" * 1000)
        eval_mod = self.mod.load_eval()
        dirs = self.mod.parse_install_dirs([f"nesso={installed}"])
        self.assertEqual(self.mod.local_size(eval_mod, dirs, "nesso"), 1000)
        self.assertEqual(self.mod.local_size(eval_mod, dirs, "xerj"), "not measured")
        with self.assertRaises(SystemExit):
            self.mod.parse_install_dirs(["bogus"])

    @unittest.skipUnless(shutil.which("bash") and shutil.which("awk"), "needs bash and awk")
    def test_container_scripts_are_valid_shell(self) -> None:
        fixture = Fixture(self)
        for engine in self.mod.ENGINES:
            script, labels = self.mod.container_script(engine, "0.4.0", "it's a \"query\"")
            path = fixture.directory / f"{engine}.sh"
            path.write_text(script, encoding="utf-8")
            done = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue(all("/" not in label.split(" ")[0] or label.startswith("scripts/") for label in labels))

    def test_container_scripts_check_installer_and_search_status(self) -> None:
        for engine in self.mod.ENGINES:
            script, _labels = self.mod.container_script(engine, "0.4.0", "q")
            with self.subTest(engine=engine):
                self.assertNotIn('eval "$(', script)
                self.assertIn('; eval "$exports"', script)
                self.assertNotIn("| head", script)
        xerj, _ = self.mod.container_script("xerj", "", "q")
        self.assertIn("curl -sf -XPOST http://127.0.0.1:9200/idx/_search", xerj)

    def test_only_the_installer_inputs_are_mounted(self) -> None:
        fixture = Fixture(self)
        path = tool_path(fixture.directory, {"docker": FAKE_DOCKER})
        args = self._args(fixture, "--container-image", "example.invalid/image")
        with mock.patch.dict(os.environ, fixture.env(path), clear=True):
            self.mod.install_cell("ripgrep", args, "0.4.0", "alpha", 1)
        recorded = fixture.docker_args.read_text()
        self.assertNotIn(":/repo:ro", recorded)
        self.assertIn(":/repo/scripts/install-competitors:ro", recorded)

    @unittest.skipUnless(shutil.which("bash") and shutil.which("awk"), "needs bash and awk")
    def test_xerj_bulk_awk_emits_valid_json(self) -> None:
        fixture = Fixture(self)
        fixture.log.write_text('quote " back \\ tab\tend\nplain\n', encoding="utf-8")
        steps = dict(self.mod.step_commands("xerj", "", "q"))
        awk = steps["xerj bulk load"].split(" | curl")[0].replace("/data/sample.log", str(fixture.log))
        done = subprocess.run(["bash", "-c", awk], capture_output=True, text=True, check=False)
        rows = [json.loads(line) for line in done.stdout.splitlines()]
        self.assertEqual(rows[1], {"line": 1, "text": 'quote " back \\ tab end'})
        self.assertEqual(rows[3]["text"], "plain")


class EndToEndTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_script()

    def _run(self, fixture: Fixture, out_name: str, path: str, *extra: str) -> tuple[bytes, str]:
        out = fixture.directory / out_name
        stdout = io.StringIO()
        with mock.patch.dict(os.environ, fixture.env(path), clear=True), contextlib.redirect_stdout(stdout):
            code = self.mod.main(fixture.argv("--out", str(out), *extra))
        self.assertEqual(code, 0)
        return (out / "engine-checks.json").read_bytes(), stdout.getvalue()

    def _fixed_observe(self, argv, *, interval, timeout, env=None):
        """Runs the worker as observe does, but reports a fixed network result: sampling a short-lived fake can miss."""
        done = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=timeout, env=env)
        listener = "xerj" in argv
        return self.mod.Observation(done.returncode, done.stdout, done.stderr, "proc-sampling", listener, False)

    def test_output_is_deterministic_and_clean(self) -> None:
        fixture = Fixture(self)
        path = tool_path(fixture.directory, {"rg": FAKE_RG})
        with mock.patch.object(self.mod, "observe", self._fixed_observe):
            first, table = self._run(fixture, "out-a", path)
            second, _ = self._run(fixture, "out-b", path)
        self.assertEqual(first, second)
        text = first.decode("utf-8")
        report = json.loads(text)
        self.assertEqual(report["schema_version"], 1)
        self.assertIs(report["development_only"], True)
        self.assertEqual(text, json.dumps(report, indent=2, sort_keys=True) + "\n")
        self.assertEqual(report["dataset"]["split"], "dev")
        self.assertEqual(report["dataset"]["id"], "hdfs-2k")
        self.assertEqual(report["dataset"]["queries_used"], 3)
        import hashlib

        self.assertEqual(report["dataset"]["query_file_sha256"], hashlib.sha256(fixture.queries.read_bytes()).hexdigest())
        self.assertEqual(report["versions"]["nesso"], "nesso 9.8.7 (fake)")
        self.assertEqual(report["versions"]["ripgrep"], "ripgrep 9.9.9-fake")
        self.assertEqual(report["versions"]["xerj"], "xerj 9.9.9-fake")
        # No runtime on PATH: the install column is not measured and says why, and the run still succeeds.
        for name in ("nesso", "ripgrep", "xerj"):
            install = report["engines"][name]["install"]
            self.assertEqual(install["steps"], "not measured")
            self.assertTrue(install["reason"])
        self.assertNotIn(str(fixture.directory), text)
        self.assertIsNone(re.search(r"\d{4}-\d{2}-\d{2}", text))
        self.assertIsNone(re.search(r"\b\d{10}(\.\d+)?\b", text.replace(report["dataset"]["query_file_sha256"], "")))
        for value in walk_strings(report):
            self.assertFalse(value.startswith("/"), value)
            self.assertNotIn("/tmp/", value)
        self.assertIn("engine-checks", table)
        self.assertIn("not measured", table)

    def test_output_with_a_fake_runtime_has_no_container_paths(self) -> None:
        fixture = Fixture(self)
        path = tool_path(fixture.directory, {"rg": FAKE_RG, "docker": FAKE_DOCKER})
        data, _ = self._run(fixture, "out", path, "--container-image", "example.invalid/image")
        report = json.loads(data)
        self.assertEqual(report["engines"]["nesso"]["install"]["download_bytes"], 111)
        for value in walk_strings(report):
            self.assertFalse(value.startswith("/"), value)
            self.assertNotIn("/repo", value)
            self.assertNotIn("/opt", value)

    def test_missing_engines_are_not_measured_and_exit_zero(self) -> None:
        fixture = Fixture(self)
        path = tool_path(fixture.directory)  # no rg
        out = fixture.directory / "out"
        done = subprocess.run(
            [sys.executable, str(SCRIPT), *fixture.argv("--out", str(out), "--xerj-bin", str(fixture.directory / "missing"))],
            env=fixture.env(path),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        report = json.loads((out / "engine-checks.json").read_text())
        self.assertEqual(report["engines"]["xerj"]["network"]["loopback_listener"], "not measured")
        self.assertEqual(report["engines"]["ripgrep"]["determinism"]["identical_rankings"], "not measured")
        self.assertEqual(report["engines"]["nesso"]["determinism"]["identical_rankings"], True)

    def test_split_other_than_dev_exits_nonzero_without_output(self) -> None:
        fixture = Fixture(self)
        out = fixture.directory / "out"
        done = subprocess.run(
            [sys.executable, str(SCRIPT), *fixture.argv("--out", str(out), "--split", "test")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 2)
        self.assertFalse(out.exists())


def walk_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from walk_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk_strings(item)


class HygieneTest(unittest.TestCase):
    def test_script_is_executable_with_a_shebang(self) -> None:
        self.assertTrue(os.access(SCRIPT, os.X_OK))
        self.assertEqual(SCRIPT.read_text(encoding="utf-8").splitlines()[0], "#!/usr/bin/env python3")


if __name__ == "__main__":
    unittest.main()
