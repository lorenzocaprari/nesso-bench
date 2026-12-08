"""Helpers for the xerj arm of scripts/eval-agent-llm. Standard library only.

It starts (or reaches) a local xerj node, bulk-indexes one document per log line, and shuts the node down.
The mappings and the query are those of the `xerj` engine of scripts/eval-retrieval (lexical `match` on `text`);
this module does not import that script. Nothing here talks to the official `xerj mcp` server or to a model.
"""

from __future__ import annotations

import atexit
import os
import shutil
import signal

import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

INDEX_NAMES = {"otlp": "nesso-eval-otlp", "bgl": "nesso-eval-bgl", "bgl1m": "nesso-eval-bgl1m", "containers": "nesso-eval-containers"}
BULK_BATCH = 2000
READY_TIMEOUT = 120.0
STOP_TIMEOUT = 15.0


class XerjError(Exception):
    """A problem with the node, its binary, or the data: the caller reports it as a usage error."""


START_ATTEMPTS = 3
LOG_TAIL_LINES = 25
STARTUP_LOG_ENV = "XERJ_STARTUP_LOG_DIR"
_SPAWNED: list[subprocess.Popen] = []


def _signal_group(proc: subprocess.Popen, sig: int) -> None:
    """Send sig to the process group of a spawned node; if it leads no group, send sig to the node itself."""
    try:
        os.killpg(proc.pid, sig)
    except OSError:
        try:
            proc.send_signal(sig)
        except OSError:
            pass


def _stop_spawned_at_exit() -> None:
    for proc in list(_SPAWNED):
        if proc.poll() is None:
            _signal_group(proc, signal.SIGTERM)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                _signal_group(proc, signal.SIGKILL)
        _SPAWNED.remove(proc)


atexit.register(_stop_spawned_at_exit)


def log_tail(log_path: Path, lines: int = LOG_TAIL_LINES) -> str:
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return chr(10).join(text.splitlines()[-lines:])


def keep_startup_log(log_path: Path, attempt: int) -> Path | None:
    """Copy a failed node's log to XERJ_STARTUP_LOG_DIR (the results logs folder when the runner sets it)."""
    directory = os.environ.get(STARTUP_LOG_ENV)
    if not directory:
        return None
    try:
        target_dir = Path(directory)
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%dT%H%M%S")
        target = target_dir / f"xerj-startup-{stamp}-{os.getpid()}-attempt{attempt}.log"
        shutil.copyfile(log_path, target)
        return target
    except OSError:
        return None


# Runs a spawned node through a tiny launcher that asks the kernel to SIGKILL the node when the process that
# spawned it dies (Linux PR_SET_PDEATHSIG). The shutdown paths and the atexit hook cover normal exits and errors;
# this covers the spawner being killed, for example by the scorecard's timeout, which SIGKILLs the phase's process
# group and runs no Python cleanup. The launcher execs the node, so the pid stays the node's.
_DIE_WITH_PARENT_LAUNCHER = """
import ctypes, os, signal, sys
parent = int(sys.argv[1])
try:
    ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0)
except Exception:
    pass
if os.getppid() != parent:
    os._exit(1)
os.execvp(sys.argv[2], sys.argv[2:])
"""


def die_with_parent_argv(cmd: list[str]) -> list[str]:
    """Prefix cmd with the die-with-parent launcher on Linux; elsewhere return cmd unchanged."""
    if not sys.platform.startswith("linux"):
        return list(cmd)
    return [sys.executable, "-c", _DIE_WITH_PARENT_LAUNCHER, str(os.getpid()), *cmd]


def lexical_mappings() -> dict:
    return {"mappings": {"properties": {"line": {"type": "integer"}, "text": {"type": "text"}}}}


def match_query(query: str, k: int) -> dict:
    return {"size": k, "query": {"match": {"text": query}}}


def assert_loopback_url(url: str, *, flag: str = "--xerj-url") -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise XerjError(f"{flag} must be http(s), got {url!r}")
    if (parsed.hostname or "").lower() not in ("127.0.0.1", "localhost", "::1"):
        raise XerjError(f"{flag} must target localhost, got {parsed.hostname!r}")
    return url.rstrip("/")


def line_texts(path: Path, json_field: str | None) -> list[str]:
    """The text of each physical line (split on newline only, as `grep -n` numbers them).

    With a json_field (the OTLP file) the text is that field of the line's JSON object, the text
    `nesso index --json-field` indexes; a line that is not an object holding a string there gives "".
    """
    rows = path.read_bytes().split(b"\n")
    if rows and rows[-1] == b"":
        rows.pop()
    texts: list[str] = []
    for raw in rows:
        text = raw.decode("utf-8", errors="replace")
        if json_field is not None:
            try:
                value = json.loads(text)
            except json.JSONDecodeError:
                value = None
            field = value.get(json_field) if isinstance(value, dict) else None
            text = field if isinstance(field, str) else ""
        texts.append(text)
    return texts


def es_request(method: str, url: str, body: dict | str | None = None, *, content_type: str = "application/json", timeout: float = 120.0) -> dict:
    data = None
    headers: dict[str, str] = {}
    if body is not None:
        data = (json.dumps(body) if isinstance(body, dict) else body).encode("utf-8")
        headers["Content-Type"] = content_type
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise XerjError(f"{method} {url} -> HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise XerjError(f"{method} {url} failed: {exc}") from exc
    if not raw:
        return {}
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise XerjError(f"{method} {url} returned non-JSON") from exc
    return value if isinstance(value, dict) else {}


def index_lines(base_url: str, index: str, texts: list[str]) -> None:
    """Recreate the index and bulk-index one document per line: _id and `line` are the 1-based line number."""
    url = f"{base_url}/{index}"
    try:
        es_request("DELETE", url, timeout=30.0)
    except XerjError:
        pass  # nothing to drop
    es_request("PUT", url, lexical_mappings())
    for start in range(0, len(texts), BULK_BATCH):
        parts: list[str] = []
        for offset, text in enumerate(texts[start : start + BULK_BATCH]):
            number = start + offset + 1
            parts.append(json.dumps({"index": {"_id": str(number)}}))
            parts.append(json.dumps({"line": number, "text": text}))
        response = es_request("POST", f"{url}/_bulk", "\n".join(parts) + "\n", content_type="application/x-ndjson")
        if response.get("errors"):
            raise XerjError(f"bulk indexing into {index} reported errors")
    es_request("POST", f"{url}/_refresh", {})


def reserve_port() -> int:
    """A port N with N, N+1, and N+2 free on 127.0.0.1 (xerj's --port derives the other two)."""
    for _ in range(64):
        holders: list[socket.socket] = []
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            probe.bind(("127.0.0.1", 0))
            port = int(probe.getsockname()[1])
            probe.close()
            for candidate in (port, port + 1, port + 2):
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.bind(("127.0.0.1", candidate))
                holders.append(sock)
            return port
        except OSError:
            continue
        finally:
            for sock in holders:
                sock.close()
    raise XerjError("could not reserve three consecutive localhost ports for xerj")


def wait_ready(base_url: str, *, timeout: float = READY_TIMEOUT, proc: subprocess.Popen | None = None) -> None:
    deadline = time.monotonic() + timeout
    last = ""
    while time.monotonic() < deadline:
        if proc is not None and proc.poll() is not None:
            raise XerjError(f"xerj exited with code {proc.returncode} before it was ready at {base_url}")
        try:
            es_request("GET", f"{base_url}/_cluster/health", timeout=2.0)
            return
        except XerjError as exc:
            last = str(exc)
            time.sleep(0.25)
    raise XerjError(f"xerj not ready at {base_url} within {timeout:.0f}s: {last}")


def binary_version(binary: Path | str) -> str:
    try:
        done = subprocess.run([str(binary), "-V"], capture_output=True, text=True, check=False, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    lines = (done.stdout or done.stderr or "").strip().splitlines()
    return lines[0].strip() if lines else "unknown"


class XerjNode:
    """A node to index into and query: spawned from a binary, or an already running loopback one.

    Use as a context manager; a spawned node is stopped and its data directory removed on exit, also on error.
    """

    def __init__(self, *, binary: str | None = None, url: str | None = None) -> None:
        if (binary is None) == (url is None):
            raise XerjError("give either a xerj binary or a loopback --xerj-url")
        self.binary = binary
        self.url = assert_loopback_url(url) if url else None
        self.version = binary_version(binary) if binary else "unknown"
        self._proc: subprocess.Popen | None = None
        self._tmp: tempfile.TemporaryDirectory | None = None
        self._log = None

    def start(self) -> str:
        if self.url is not None:
            wait_ready(self.url, timeout=10.0)
            return self.url
        assert self.binary is not None
        failures: list[str] = []
        for attempt in range(1, START_ATTEMPTS + 1):
            # Every attempt gets a fresh temp dir (fresh data dir) and a fresh port triple.
            self._tmp = tempfile.TemporaryDirectory(prefix="nesso-xerj-agent-")
            root = Path(self._tmp.name)
            (root / "data").mkdir()
            port = reserve_port()
            log_path = root / "xerj.log"
            self._log = log_path.open("w", encoding="utf-8")
            try:
                self._proc = subprocess.Popen(
                    die_with_parent_argv(
                        [self.binary, "--insecure", "--data-dir", str(root / "data"), "--port", str(port)]
                    ),
                    stdin=subprocess.DEVNULL,
                    stdout=self._log,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
            except OSError as exc:
                self.stop()
                raise XerjError(f"failed to start xerj: {exc}") from exc
            _SPAWNED.append(self._proc)
            self.url = f"http://127.0.0.1:{port}"
            try:
                wait_ready(self.url, proc=self._proc)
            except XerjError as exc:
                # Keep the node's log before the temp dir goes: it says why the node stopped.
                kept = keep_startup_log(log_path, attempt)
                tail = log_tail(log_path)
                self.stop()
                self.url = None
                failures.append(f"attempt {attempt}: {exc}" + (f" (node log kept at {kept})" if kept else ""))
                if tail:
                    failures.append("last lines of the xerj log:" + chr(10) + tail)
                if attempt == START_ATTEMPTS:
                    raise XerjError(chr(10).join(failures)) from exc
                continue
            return self.url
        raise XerjError(chr(10).join(failures) or "xerj did not start")

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            _signal_group(proc, signal.SIGTERM)
            try:
                proc.wait(timeout=STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                _signal_group(proc, signal.SIGKILL)
                proc.wait(timeout=STOP_TIMEOUT)
        elif proc is not None:
            # The node itself exited; anything it started in its group is stopped too.
            _signal_group(proc, signal.SIGKILL)
        if proc is not None and proc in _SPAWNED:
            _SPAWNED.remove(proc)
        if self._log is not None:
            self._log.close()
            self._log = None
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None

    def __enter__(self) -> "XerjNode":
        self.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.stop()
