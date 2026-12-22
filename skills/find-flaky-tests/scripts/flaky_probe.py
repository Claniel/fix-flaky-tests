"""pytest plugin of the fix-flaky-tests scripts, loaded with `-p flaky_probe`.

Everything is controlled through environment variables, so it also works when
pytest is started by a wrapper such as `uv run`, `poetry run` or `make`:

  FLAKY_PROBE_OUT      file for the results, one JSON object per line
  FLAKY_PROBE_ORDER    seed for a random order (modules, classes, functions)
  FLAKY_PROBE_KEEP     JSON file with a list of test ids: run only these, in this order
  FLAKY_PROBE_RANDOM   seed for random numbers, set again before every test
  FLAKY_PROBE_OFFLINE  refuse every connection that leaves this machine
  FLAKY_PROBE_CLOCK    set when `faketime` is used, repairs time.sleep()
"""
import json
import os
import random
import select
import socket
import sys
import time

import pytest

OUT = os.environ.get("FLAKY_PROBE_OUT")
ORDER = os.environ.get("FLAKY_PROBE_ORDER")
KEEP = os.environ.get("FLAKY_PROBE_KEEP")
RANDOM = os.environ.get("FLAKY_PROBE_RANDOM")


def _seed():
    if RANDOM is None:
        return
    seed = int(RANDOM)
    random.seed(seed)
    numpy = sys.modules.get("numpy")
    if numpy is not None and hasattr(numpy, "random"):
        numpy.random.seed(seed % 2 ** 32)
    faker = sys.modules.get("faker.generator")
    if faker is not None and hasattr(faker, "random"):
        faker.random.seed(seed)


def _repair_sleep():
    # libfaketime 0.9.10 makes time.sleep() of Python 3.11 and newer fail with
    # "Invalid argument". select() sleeps just as well and is not affected.
    if os.name == "posix":
        time.sleep = lambda seconds: select.select([], [], [], seconds) and None


def _cut_network():
    real_connect, real_connect_ex, real_info = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def local(address):
        host = address[0] if isinstance(address, tuple) else None
        return host is None or host in ("", "localhost", "::1", "0.0.0.0") or str(host).startswith("127.")

    def connect(self, address):
        if not local(address):
            raise OSError(101, "Network is unreachable (cut by flaky_probe)")
        return real_connect(self, address)

    def connect_ex(self, address):
        return real_connect_ex(self, address) if local(address) else 101

    def getaddrinfo(host, *args, **kwargs):
        if host is not None and not local((host.decode() if isinstance(host, bytes) else host,)):
            raise socket.gaierror(-3, "Temporary failure in name resolution (cut by flaky_probe)")
        return real_info(host, *args, **kwargs)

    socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = connect, connect_ex, getaddrinfo


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    # pytest-randomly would add its own order and seeds and spoil the experiment.
    for name in ("randomly_reorganize", "randomly_reset_seed"):
        if hasattr(config.option, name):
            setattr(config.option, name, False)
    if os.environ.get("FLAKY_PROBE_OFFLINE"):
        _cut_network()
    if os.environ.get("FLAKY_PROBE_CLOCK"):
        _repair_sleep()
    _seed()


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    if KEEP:
        with open(KEEP, encoding="utf-8") as fh:
            place = {test_id: i for i, test_id in enumerate(json.load(fh))}
        dropped = [i for i in items if i.nodeid not in place]
        items[:] = sorted((i for i in items if i.nodeid in place), key=lambda i: place[i.nodeid])
        if dropped:
            config.hook.pytest_deselected(items=dropped)
    elif ORDER is not None:
        # Shuffle whole modules, then classes, then functions: tests that share
        # a fixture stay together, as with the usual random order plugins.
        rng = random.Random(int(ORDER))
        keys = {}
        for item in items:
            module, cls = item.nodeid.split("::", 1)[0], getattr(getattr(item, "cls", None), "__qualname__", "")
            for key in (module, (module, cls)):
                if key not in keys:
                    keys[key] = rng.random()
            keys[item.nodeid] = (keys[module], keys[(module, cls)], rng.random())
        items.sort(key=lambda i: keys[i.nodeid])


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    _seed()


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_logreport(report):
    if not OUT or os.environ.get("PYTEST_XDIST_WORKER"):
        return                        # with pytest-xdist only the main process writes
    outcome = report.outcome
    failed = outcome in ("failed", "rerun")   # "rerun" comes from pytest-rerunfailures
    if failed or report.when == "call" or (report.when == "setup" and outcome == "skipped"):
        status = "fail" if failed else "skip" if outcome == "skipped" else "pass"
        crash = getattr(getattr(report, "longrepr", None), "reprcrash", None)
        message = getattr(crash, "message", None) or (str(report.longrepr) if failed else "")
        node = getattr(report, "node", None)
        row = {"id": report.nodeid, "status": status, "message": message[-2000:],
               "worker": getattr(getattr(node, "gateway", None), "id", ""),
               "file": report.location[0], "line": (report.location[1] or 0) + 1}
        with open(OUT, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")


def pytest_collectreport(report):
    if OUT and report.failed and not os.environ.get("PYTEST_XDIST_WORKER"):
        row = {"id": (report.nodeid or "collection") + " (does not load)", "status": "fail",
               "message": str(report.longrepr)[-2000:]}
        with open(OUT, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
