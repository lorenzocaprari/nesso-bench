#!/usr/bin/env python3
"""A stand-in for the `xerj` binary: `-V` prints a version, and `--insecure --data-dir D --port P` serves fake_es on P."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fake_es import FakeES  # noqa: E402

if sys.argv[1:] == ["-V"]:
    print("xerj 0.0.0-fake")
    raise SystemExit(0)
argv = sys.argv[1:]
if "--insecure" not in argv or "--data-dir" not in argv or not os.path.isdir(argv[argv.index("--data-dir") + 1]):
    print("fake xerj: bad arguments", file=sys.stderr)
    raise SystemExit(2)
port = int(argv[argv.index("--port") + 1])
es = FakeES(port=port).start()
while True:
    time.sleep(0.2)
