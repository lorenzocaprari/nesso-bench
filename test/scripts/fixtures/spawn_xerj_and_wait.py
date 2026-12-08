
"""Test helper: start a fake xerj node through one of the eval scripts, report its pid, then wait to be killed.

argv: <scripts dir> <retrieval|agent> <fake xerj> <pid file>
"""
import importlib.machinery
import importlib.util
import os
import sys
import time

scripts, which, fake, pidfile = sys.argv[1:5]


def load(name, filename):
    loader = importlib.machinery.SourceFileLoader(name, os.path.join(scripts, filename))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    loader.exec_module(mod)
    return mod


if which == "retrieval":
    mod = load("eval_retrieval", "eval-retrieval")
    ctx = mod.open_xerj_context(engines=["xerj"], xerj_url=None, xerj_bin=fake, xerj_model_dir=None)
    pid = ctx._proc.pid
else:
    mod = load("xerj_eval", "xerj_eval.py")
    node = mod.XerjNode(binary=fake)
    node.start()
    pid = node._proc.pid
with open(pidfile, "w") as handle:
    handle.write(str(pid))
time.sleep(120)

