#!/usr/bin/env python3
"""A stand-in for the xerj server for startup tests.

FAKE_XERJ_STATE names a counter file. The first FAKE_XERJ_FAIL_FIRST starts (default 0) print a reason and
exit 1, as a node that cannot bind does. Later starts serve /_cluster/health on --port. FAKE_XERJ_IGNORE_TERM=1
makes the server ignore SIGTERM, to test the escalation to SIGKILL.
"""
import http.server
import os
import signal
import sys
import time

args = sys.argv[1:]
if "-V" in args or "--version" in args:
    print("xerj v0.0.0-fake")
    sys.exit(0)
port = int(args[args.index("--port") + 1])
state = os.environ["FAKE_XERJ_STATE"]
fail_first = int(os.environ.get("FAKE_XERJ_FAIL_FIRST", "0"))
count = 0
if os.path.exists(state):
    count = int(open(state).read() or 0)
open(state, "w").write(str(count + 1))
if count < fail_first:
    print(f"Error: ES-compat: bind 127.0.0.1:{port}: Address in use (os error 98).", flush=True)
    sys.exit(1)
if os.environ.get("FAKE_XERJ_IGNORE_TERM") == "1":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


print(f"fake xerj listening on {port}", flush=True)
http.server.HTTPServer(("127.0.0.1", port), Handler).serve_forever()
