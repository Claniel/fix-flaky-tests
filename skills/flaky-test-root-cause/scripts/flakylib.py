"""Shared engine of the fix-flaky-tests scripts. Python 3.9+, standard library only.

Runs a test command many times under controlled conditions, reads the results
of every single test, and does the statistics. The same file is shipped with
each skill that needs it, so a skill still works when it is installed alone
(tools/sync_shared.py keeps the copies identical).

Conditions that can be pinned or varied (a dict, one value per name):

  order    seed for a random test order, None keeps the normal order
  random   seed for random numbers, None leaves them alone
  hash     PYTHONHASHSEED (order of sets of strings in Python)
  tz       value of the TZ environment variable
  clock    fake date and time, needs the `faketime` command
  offline  True cuts the network
  stress   True makes the machine slow (one CPU shared with busy loops)
  copies   2 starts the command twice at the same moment
  serial   True switches off the test runner's own parallelism
"""
import ctypes
import errno
import glob
import json
import math
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
WHOLE = "(whole command)"
FACTORS = ("order", "random", "hash", "tz", "clock", "offline", "stress", "copies", "serial")
# Etc/GMT+12 is 12 hours behind UTC and Etc/GMT-14 is 14 hours ahead (the sign
# is reversed on purpose in that naming scheme). Together they are 26 hours
# apart, so at every moment at least one of them has another date than UTC.
ZONES = ("Etc/GMT+12", "Etc/GMT-14", "America/New_York", "Asia/Kolkata", "Australia/Lord_Howe", "UTC")
CLOCKS = ("2028-02-29 12:00:00", "2027-01-31 12:00:00", "2026-12-31 23:59:57", "2027-03-28 02:30:00",
          "2027-11-07 01:30:00")


# ---------------------------------------------------------------- statistics

def runs_needed(rate, confidence=0.99):
    """Green runs in a row after which luck is less likely than 1 - confidence.

    A test that fails with probability `rate` still passes n times in a row
    with probability (1 - rate) ** n.
    """
    if not 0 < rate <= 1:
        raise ValueError("rate must be above 0 and at most 1")
    if rate == 1:
        return 1
    return math.ceil(round(math.log(1 - confidence) / math.log(1 - rate), 9))


def fisher(fail_a, n_a, fail_b, n_b):
    """One sided Fisher exact test: chance to see at least `fail_a` failures in
    group A (and so few in B) if both groups really fail equally often."""
    fails, total = fail_a + fail_b, n_a + n_b
    denom = math.comb(total, fails)
    top = sum(math.comb(n_a, k) * math.comb(n_b, fails - k)
              for k in range(fail_a, min(n_a, fails) + 1) if fails - k <= n_b)
    return top / denom if denom else 1.0


def runs_to_prove(fails, runs, alpha=0.01, limit=100000):
    """Smallest number of green runs after a fix that makes `fails` of `runs`
    before and 0 after significant (Fisher exact, one sided)."""
    if fails <= 0:
        raise ValueError("the test never failed before, so there is nothing to compare with")
    lo, hi = 1, 1
    while fisher(fails, runs, 0, hi) > alpha:
        hi *= 2
        if hi > limit:
            return None
    while lo < hi:
        mid = (lo + hi) // 2
        if fisher(fails, runs, 0, mid) <= alpha:
            hi = mid
        else:
            lo = mid + 1
    return lo


def _binom_cdf(k, n, p):
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k + 1))


def rate_range(fails, runs, confidence=0.95):
    """Exact (Clopper-Pearson) range for the true failure rate."""
    if runs == 0:
        return 0.0, 1.0
    alpha = 1 - confidence

    def solve(condition):
        lo, hi = 0.0, 1.0
        for _ in range(50):
            mid = (lo + hi) / 2
            if condition(mid):
                lo = mid
            else:
                hi = mid
        return lo

    # With 0 failures (or only failures) the whole doubt is on one side.
    side = alpha if fails in (0, runs) else alpha / 2
    low = 0.0 if fails == 0 else solve(lambda p: 1 - _binom_cdf(fails - 1, runs, p) < side)
    high = 1.0 if fails == runs else solve(lambda p: _binom_cdf(fails, runs, p) > side)
    return low, high


def percent(value):
    text = "%.1f" % (value * 100) if 0 < value < 0.1 or 0.9 < value < 1 else "%.0f" % (value * 100)
    return (text[:-2] if text.endswith(".0") else text) + "%"


# ---------------------------------------------------------------- results

class Test:
    """Result of one test in one run."""

    def __init__(self, test_id, status, message="", scope="", file="", line=0, name=""):
        self.id = test_id
        self.status = status          # pass, fail or skip
        self.message = message
        self.scope = scope            # tests in the same scope can disturb each other in memory
        self.file = file
        self.line = line
        self.name = name or test_id


class Run:
    """One start of the test command."""

    def __init__(self, cond, tests, code, seconds, timed_out, output, argv, env):
        self.cond, self.tests, self.code, self.seconds = cond, tests, code, seconds
        self.timed_out, self.output, self.argv, self.env = timed_out, output, argv, env
        self.copy = 0                 # 1 for the second of two copies

    def before(self, test_id):
        """Tests that ran before `test_id` in the same scope, in order."""
        me = self.tests.get(test_id)
        if me is None:
            return []
        out = []
        for t in self.tests.values():
            if t.id == test_id:
                return out
            if t.scope == me.scope and t.status != "skip":
                out.append(t.id)
        return out

    def as_dict(self):
        return {"cond": self.cond, "copy": self.copy, "exit": self.code, "seconds": round(self.seconds, 3),
                "timed_out": self.timed_out, "tests": {t.id: [t.status, first_line(t.message)] if t.message else [t.status]
                          for t in self.tests.values()}}


def first_line(text, limit=160):
    for line in (text or "").splitlines():
        line = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
        if line:
            return line if len(line) <= limit else line[:limit - 3] + "..."
    return ""


def add(tests, test):
    """Keep the worst result when a test is reported more than once."""
    old = tests.get(test.id)
    if old is None or old.status == "skip" or (old.status == "pass" and test.status == "fail"):
        tests[test.id] = test         # a replaced entry keeps its place in the order


def parse_junit(paths):
    """Read JUnit XML files. Retried tests that failed at least once count as failed."""
    tests = {}
    for path in paths:
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError):
            continue
        for case in root.iter("testcase"):
            cls, name = case.get("classname") or "", case.get("name") or ""
            test_id = "%s#%s" % (cls, name) if cls else name
            status, message = "pass", ""
            for child in case:
                tag = child.tag.rsplit("}", 1)[-1]
                if tag in ("failure", "error", "flakyFailure", "flakyError", "rerunFailure", "rerunError"):
                    status = "fail"
                    message = message or child.get("message") or child.text or tag
                elif tag == "skipped" and status == "pass":
                    status = "skip"
            add(tests, Test(test_id, status, message, "", case.get("file") or "", 0, name))
    return tests


# ---------------------------------------------------------------- test runners

class Runner:
    """Base class: any command. Uses JUnit XML files if told where they are."""
    name = "generic"
    can = frozenset()                 # which of order, random, hash, serial, subset it controls
    parallel = False                  # runs tests at the same time by default
    burners = 4                       # busy loops that share the CPU with the tests on a slow machine

    def __init__(self, cmd, cwd, junit=None):
        self.cmd, self.cwd, self.junit = list(cmd), cwd, junit
        if any(re.search(r"(^|/)python[\d.]*$", c) for c in cmd):
            self.can = self.can | {"hash"}
        if any("{seed}" in c for c in cmd):
            self.can = self.can | {"order"}

    def prepare(self, cond, keep, out):
        """Return (argv, extra environment) for one run."""
        seed = str(cond.get("order") if cond.get("order") is not None else 0)
        return [c.replace("{seed}", seed).replace("{out}", out) for c in self.cmd], {}

    def collect(self, out, text, started, code):
        if not self.junit:
            return {}
        paths = []
        for pattern in self.junit.replace("{out}", out).split(","):
            pattern = pattern if os.path.isabs(pattern) else os.path.join(self.cwd, pattern)
            paths += glob.glob(pattern, recursive=True)
        fresh = sorted((os.stat(p).st_mtime_ns, p) for p in set(paths) if os.stat(p).st_mtime >= started - 1)
        return parse_junit([p for _, p in fresh])

    def _insert(self, argv, extra):
        """Add arguments at the end, but before a lone `--` or `-args`."""
        return argv + extra


class Pytest(Runner):
    name = "pytest"
    can = frozenset({"order", "random", "hash", "subset", "exact", "serial"})

    def __init__(self, cmd, cwd, junit=None):
        super().__init__(cmd, cwd, junit)
        self.parallel = any(c == "-n" or re.match(r"-n\d|-nauto|--numprocesses|--dist", c) for c in cmd)

    def prepare(self, cond, keep, out):
        env = {"FLAKY_PROBE_OUT": os.path.join(out, "pytest.jsonl"),
               "PYTHONPATH": os.pathsep.join(p for p in (HERE, os.environ.get("PYTHONPATH")) if p),
               "PYTEST_ADDOPTS": (os.environ.get("PYTEST_ADDOPTS", "") + " -p flaky_probe").strip()}
        if cond.get("order") is not None:
            env["FLAKY_PROBE_ORDER"] = str(cond["order"])
        if cond.get("random") is not None:
            env["FLAKY_PROBE_RANDOM"] = str(cond["random"])
        if keep is not None:
            path = os.path.join(out, "keep.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(list(keep), fh)
            env["FLAKY_PROBE_KEEP"] = path
        argv = list(self.cmd)
        if cond.get("serial") and self.parallel:
            argv += ["-n", "0"]
        return argv, env

    def collect(self, out, text, started, code):
        tests = {}
        try:
            with open(os.path.join(out, "pytest.jsonl"), encoding="utf-8") as fh:
                rows = [json.loads(line) for line in fh if line.endswith("\n")]
        except OSError:
            return tests
        for r in rows:
            add(tests, Test(r["id"], r["status"], r.get("message", ""), r.get("worker", ""), r.get("file", ""),
                            r.get("line", 0), r["id"].rsplit("::", 1)[-1]))
        return tests


class JsRunner(Runner):
    """Shared parts of Jest and Vitest, which write the same JSON format."""
    parallel = True

    def _base(self):
        argv = list(self.cmd)
        if argv[0] == "npm" and "--" not in argv:
            argv.append("--")
        return argv

    def _pattern(self, keep):
        parts = []
        for test_id in keep:
            names = test_id.split(" > ")[1:]
            parts.append("( > | )".join(re.sub(r"([.*+?^${}()|\[\]\\/])", r"\\\1", n) for n in names))
        return "^ ?(%s)$" % "|".join(parts)

    def collect(self, out, text, started, code):
        tests = {}
        try:
            with open(os.path.join(out, "results.json"), encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return tests
        for suite in data.get("testResults", []):
            path = os.path.relpath(suite.get("name", ""), self.cwd)
            if not suite.get("assertionResults") and suite.get("status") == "failed":
                add(tests, Test(path + " > (file does not load)", "fail", suite.get("message", ""), path, path))
            for a in suite.get("assertionResults", []):
                names = [n for n in a.get("ancestorTitles", []) if n] + [a.get("title", "")]
                status = {"passed": "pass", "failed": "fail"}.get(a.get("status"), "skip")
                if a.get("retryReasons") or a.get("retryMessages"):
                    status = "fail"
                add(tests, Test(" > ".join([path] + names), status, "\n".join(a.get("failureMessages") or []), path,
                                path, 0, names[-1]))
        return tests


class Jest(JsRunner):
    name = "jest"
    can = frozenset({"order", "random", "serial", "subset"})
    _setup = None

    def _setup_files(self):
        """`--setupFiles` replaces the list of the project, so repeat that list."""
        if self._setup is None:
            self._setup = []
            try:
                raw = subprocess.run(self._base() + ["--showConfig"], cwd=self.cwd, capture_output=True, text=True,
                                     timeout=120).stdout
                data = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
                if len(data["configs"]) == 1:
                    self._setup = list(data["configs"][0].get("setupFiles", [])) + [os.path.join(HERE, "flaky_probe.cjs")]
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                pass
            if not self._setup:
                self.can = self.can - {"random"}
        return self._setup

    def prepare(self, cond, keep, out):
        argv = self._base() + ["--json", "--outputFile=" + os.path.join(out, "results.json")]
        env = {}
        if cond.get("random") is not None and self._setup_files():
            env["FLAKY_PROBE_RANDOM"] = str(cond["random"])
            for path in self._setup_files():
                argv += ["--setupFiles", path]
        if cond.get("order") is not None:
            argv += ["--randomize", "--seed=%d" % cond["order"]]
        if cond.get("serial"):
            argv.append("--runInBand")
        if keep is not None:
            argv += ["-t", self._pattern(keep)]
        return argv, env


class Vitest(JsRunner):
    name = "vitest"
    can = frozenset({"order", "random", "serial", "subset"})

    def prepare(self, cond, keep, out):
        argv = self._base()
        if os.path.basename(argv[-1]) == "vitest":
            argv.append("run")        # never start watch mode
        argv += ["--reporter=json", "--reporter=" + os.path.join(HERE, "flaky_probe.mjs"),
                 "--outputFile.json=" + os.path.join(out, "results.json"), "--retry=0",
                 "--no-cache"]        # the cache runs failed files first, so one run would change the next
        env = {"FLAKY_PROBE_OUT": os.path.join(out, "order.json"), "CI": os.environ.get("CI", "1")}
        if cond.get("random") is not None:
            env.update(FLAKY_PROBE_RANDOM=str(cond["random"]), FLAKY_PROBE_ONLY_IF="VITEST", NODE_OPTIONS=node_options())
        if cond.get("order") is not None:
            argv += ["--sequence.shuffle.tests", "--sequence.seed=%d" % cond["order"]]
        if cond.get("serial"):
            argv += ["--no-file-parallelism", "--maxConcurrency=1"]
        if keep is not None:
            argv += ["-t", self._pattern(keep)]
        return argv, env

    def collect(self, out, text, started, code):
        tests = super().collect(out, text, started, code)
        try:                          # the JSON report lists tests as written, not as executed
            with open(os.path.join(out, "order.json"), encoding="utf-8") as fh:
                order = {" > ".join([os.path.relpath(r["file"], self.cwd), r["name"]]): i
                         for i, r in enumerate(json.load(fh))}
        except (OSError, ValueError):
            return tests
        return dict(sorted(tests.items(), key=lambda kv: order.get(kv[0], len(order))))


class Playwright(Runner):
    name = "playwright"
    can = frozenset({"serial", "subset"})
    parallel = True
    burners = 1                       # a browser is many processes that already compete

    def prepare(self, cond, keep, out):
        argv = list(self.cmd)
        if argv[0] == "npm" and "--" not in argv:
            argv.append("--")
        argv += ["--reporter=json", "--retries=0"]
        if cond.get("serial"):
            argv.append("--workers=1")
        if keep is not None:
            argv += ["--grep", "|".join(re.sub(r"([.*+?^${}()|\[\]\\/])", r"\\\1", t.rsplit(" > ", 1)[-1])
                                        for t in keep)]
        return argv, {"PLAYWRIGHT_JSON_OUTPUT_NAME": os.path.join(out, "results.json"),
                      "PLAYWRIGHT_HTML_OPEN": "never"}

    def collect(self, out, text, started, code):
        rows = []

        def walk(suite, names, root):
            names = names + ([suite["title"]] if suite.get("title") and not suite.get("title") == suite.get("file") else [])
            for spec in suite.get("specs", []):
                for t in spec.get("tests", []):
                    project = t.get("projectName") or ""
                    test_id = " > ".join([suite.get("file", "")] + ([project] if project else []) + names + [spec["title"]])
                    for r in t.get("results", []):
                        status = {"passed": "pass", "skipped": "skip"}.get(r.get("status"), "fail")
                        message = (r.get("error") or {}).get("message", "")
                        rows.append((r.get("startTime", ""), Test(
                            test_id, status, message, "worker %s" % r.get("workerIndex"),
                            os.path.relpath(os.path.join(root, suite.get("file", "")), self.cwd), spec.get("line", 0),
                            spec["title"])))
            for child in suite.get("suites", []):
                walk(child, names, root)

        try:
            with open(os.path.join(out, "results.json"), encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return {}
        for s in data.get("suites", []):
            walk(s, [], data.get("config", {}).get("rootDir", self.cwd))
        tests = {}
        for _, t in sorted(rows, key=lambda r: r[0]):
            add(tests, t)
        return tests


class Go(Runner):
    name = "go"
    can = frozenset({"order", "random", "serial", "subset"})
    parallel = True

    def prepare(self, cond, keep, out):
        extra = ["-json", "-count=1"]
        env = {}
        if cond.get("order") is not None:
            extra.append("-shuffle=%d" % cond["order"])
        if cond.get("random") is not None:
            # Go cannot take a seed from outside, but it can switch the random
            # start value of math/rand off. Seed 1 means off, others mean on.
            old = os.environ.get("GODEBUG", "")
            env["GODEBUG"] = ",".join(x for x in (old, "randautoseed=%d" % (0 if cond["random"] == 1 else 1)) if x)
        if cond.get("serial"):
            extra += ["-p=1", "-parallel=1"]
        if keep is not None:
            names = sorted({k.rsplit(" ", 1)[-1].split("/")[0] for k in keep})
            extra.append("-run=^(%s)$" % "|".join(names))
        argv = list(self.cmd)
        at = argv.index("-args") if "-args" in argv else len(argv)
        return argv[:at] + extra + argv[at:], env

    def collect(self, out, text, started, code):
        rows, order, output, broken = {}, [], {}, {}
        for line in text.splitlines():
            if not line.startswith("{"):
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            pkg, name, action = e.get("Package", e.get("ImportPath", "")), e.get("Test"), e.get("Action")
            key = (pkg, name)
            if action == "output":
                output.setdefault(key, []).append(e.get("Output", ""))
            elif action == "build-output":
                broken.setdefault(pkg.split(" ")[0], []).append(e.get("Output", ""))
            elif name and action == "run":
                order.append(key)
                rows[key] = "fail"    # stays so if the process dies before the result
            elif name and action in ("pass", "fail", "skip"):
                rows[key] = action
        parents = {(pkg, name.rsplit("/", 1)[0]) for pkg, name in order if "/" in name}
        tests = {}
        for pkg, name in order:
            failed_child = any(rows[k] == "fail" and k[0] == pkg and k[1].startswith(name + "/") for k in rows)
            if (pkg, name) in parents and (rows[(pkg, name)] != "fail" or failed_child):
                continue              # the subtests are listed on their own
            lines = [x.strip() for x in output.get((pkg, name), []) if not re.match(r"\s*(=== |--- |PASS|FAIL)", x)]
            add(tests, Test("%s %s" % (pkg, name), rows[(pkg, name)], "\n".join(x for x in lines if x), pkg, "", 0, name))
        for pkg, lines in broken.items():
            add(tests, Test("%s (does not build)" % pkg, "fail", "".join(lines), pkg))
        return tests


def spread(seed):
    """java.util.Random starts nearly the same way for 1, 2, 3 ..., so small
    seeds would give the same few orders again and again."""
    return seed * 2654435761 % 2 ** 31


class Maven(Runner):
    name = "maven"
    can = frozenset({"order", "subset", "serial"})
    burners = 2                       # Maven, the compiler and the tests already compete

    def prepare(self, cond, keep, out):
        argv = list(self.cmd) + ["-Dsurefire.rerunFailingTestsCount=0", "-Dstyle.color=never"]
        if cond.get("order") is not None:
            argv += ["-Djunit.jupiter.testmethod.order.default=org.junit.jupiter.api.MethodOrderer$Random",
                     "-Djunit.jupiter.testclass.order.default=org.junit.jupiter.api.ClassOrderer$Random",
                     "-Djunit.jupiter.execution.order.random.seed=%d" % spread(cond["order"])]
        if cond.get("serial"):
            argv.append("-Djunit.jupiter.execution.parallel.enabled=false")
        if cond.get("offline") and "-o" not in argv:
            argv.append("-o")
        if keep is not None:
            by_class = {}
            for test_id in keep:
                cls, _, name = test_id.partition("#")
                by_class.setdefault(cls, []).append(re.sub(r"[({\[].*", "", name))
            argv += ["-Dtest=" + ",".join("%s#%s" % (c, "+".join(sorted(set(n)))) for c, n in by_class.items()),
                     "-Dsurefire.failIfNoSpecifiedTests=false"]
        return argv, {}

    def collect(self, out, text, started, code):
        paths = glob.glob(os.path.join(self.cwd, "**", "target", "surefire-reports", "TEST-*.xml"), recursive=True)
        # A report is written when its class is done, so the time gives the class order.
        fresh = sorted((os.stat(p).st_mtime_ns, p) for p in paths if os.stat(p).st_mtime >= started - 0.01)
        return parse_junit([p for _, p in fresh])


class Cargo(Runner):
    name = "cargo"
    can = frozenset({"serial", "subset"})
    parallel = True

    def prepare(self, cond, keep, out):
        argv, after = list(self.cmd), []
        if "--" in argv:
            at = argv.index("--")
            argv, after = argv[:at], argv[at + 1:]
        if "--no-fail-fast" not in argv:
            argv.append("--no-fail-fast")
        if cond.get("serial"):
            after.append("--test-threads=1")
        if keep is not None:
            after += ["--exact"] + [k.rsplit(" ", 1)[-1] for k in keep]
        return argv + (["--"] + after if after else []), {}

    def collect(self, out, text, started, code):
        tests, target, messages, current = {}, "", {}, None
        for line in text.splitlines():
            m = re.match(r"\s*(?:Running (?:unittests )?(\S+) \(|Doc-tests (\S+))", line)
            if m:
                target = m.group(1) or "doc " + m.group(2)
                continue
            m = re.match(r"test (.+?)(?: - should panic)? \.\.\. (ok|FAILED|ignored)", line)
            if m:
                status = {"ok": "pass", "FAILED": "fail"}.get(m.group(2), "skip")
                add(tests, Test("%s %s" % (target, m.group(1)), status, "", target, "", 0, m.group(1)))
                continue
            m = re.match(r"---- (.+) stdout ----", line)
            if m:
                current = "%s %s" % (target, m.group(1))
            elif current and line.strip() and not line.startswith("note:"):
                messages.setdefault(current, []).append(line)
        for test_id, lines in messages.items():
            if test_id in tests:
                body = [x for x in lines if not x.startswith("thread '")] or lines
                tests[test_id].message = "\n".join(body)
        return tests


RUNNERS = {r.name: r for r in (Pytest, Jest, Vitest, Playwright, Go, Maven, Cargo, Runner)}


def detect_runner(cmd, cwd):
    """Guess the test runner from the command, for npm scripts from package.json."""
    words = [os.path.basename(c) for c in cmd]
    if words and words[0] in ("npm", "pnpm", "yarn", "bun"):
        script = next((w for w in words[1:] if w not in ("run", "--", "-s", "--silent")), "test")
        try:
            with open(os.path.join(cwd, "package.json"), encoding="utf-8") as fh:
                words += re.split(r"[\s=]+", json.load(fh).get("scripts", {}).get("test" if script == "t" else script, ""))
        except (OSError, ValueError):
            pass
    for name in ("vitest", "jest", "playwright"):
        if name in words:
            return name
    if any(w in ("pytest", "py.test") for w in words):
        return "pytest"
    if words[:2] == ["go", "test"]:
        return "go"
    if words[:2] == ["cargo", "test"]:
        return "cargo"
    if words and words[0] in ("mvn", "mvnw", "mvnd"):
        return "maven"
    return "generic"


def make_runner(cmd, cwd=None, name=None, junit=None):
    cwd = os.path.abspath(cwd or os.getcwd())
    kind = name or ("generic" if junit else detect_runner(cmd, cwd))
    return RUNNERS[kind](cmd, cwd, junit)


# ---------------------------------------------------------------- conditions

def node_options():
    old = os.environ.get("NODE_OPTIONS", "")
    return (old + ' --require "%s"' % os.path.join(HERE, "flaky_probe.cjs")).strip()


def have_faketime():
    return shutil.which("faketime")


_NETNS = None


def can_cut_network():
    """True if this user may start a process without any network (Linux only)."""
    global _NETNS
    if _NETNS is None:
        _NETNS = False
        if sys.platform.startswith("linux"):
            try:
                _NETNS = subprocess.run([sys.executable, os.path.join(HERE, "flakylib.py"), "offline", "true"],
                                        capture_output=True, timeout=20).returncode == 0
            except (OSError, subprocess.SubprocessError):
                pass
    return _NETNS


def exec_offline(argv):
    """Replace this process by argv inside a network namespace that only has loopback."""
    import fcntl
    import socket
    import struct
    libc = ctypes.CDLL(None, use_errno=True)
    uid, gid = os.getuid(), os.getgid()
    if libc.unshare(0x10000000 | 0x40000000) != 0:          # CLONE_NEWUSER | CLONE_NEWNET
        raise OSError(ctypes.get_errno(), "unshare")
    for path, text in (("/proc/self/setgroups", "deny"), ("/proc/self/uid_map", "%d %d 1" % (uid, uid)),
                       ("/proc/self/gid_map", "%d %d 1" % (gid, gid))):
        with open(path, "w") as fh:
            fh.write(text)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        fcntl.ioctl(s, 0x8914, struct.pack("16sh14x", b"lo", 0x1))   # SIOCSIFFLAGS, IFF_UP
    os.execvp(argv[0], argv)


BURN = ("import os,time\np=os.getppid()\nend=time.time()+%d\n"
        "while os.getppid()==p and time.time()<end:\n for _ in range(20000): pass\n")


class SlowMachine:
    """Busy loops that share one CPU with the tests, so the rest of the machine stays free."""

    def __init__(self, burners=4, seconds=3600):
        self.cpu, self.procs, self.burners, self.seconds = None, [], burners, seconds

    def __enter__(self):
        count = self.burners
        if hasattr(os, "sched_getaffinity"):
            self.cpu = max(os.sched_getaffinity(0))
        else:                                               # macOS and Windows cannot pin
            count = self.burners * (os.cpu_count() or 1)
        for _ in range(count):
            self.procs.append(subprocess.Popen([sys.executable, "-c", BURN % self.seconds], preexec_fn=self.pin()))
        return self

    def pin(self):
        if self.cpu is None:
            return None
        cpu = self.cpu
        return lambda: os.sched_setaffinity(0, {cpu})

    def __exit__(self, *exc):
        for p in self.procs:
            p.kill()
        for p in self.procs:
            p.wait()


def _wrap(argv, env, cond, tool=""):
    if cond.get("tz"):
        env["TZ"] = cond["tz"]
    if cond.get("hash") is not None:
        env["PYTHONHASHSEED"] = str(cond["hash"])
    if cond.get("clock"):
        fake = [have_faketime() or "faketime", "-f", "@" + cond["clock"]]
        env["FLAKY_PROBE_CLOCK"] = "1"
        if tool != "maven":           # with this setting Object.wait() returns too early in Java
            env["FAKETIME_DONT_FAKE_MONOTONIC"] = "1"
        if tool == "cargo":           # cargo itself hangs with a false date, so only the tests get one
            at = 2 if argv[1:2] and argv[1].startswith("+") else 1
            argv = argv[:at] + ["--config", "target.'cfg(all())'.runner=" + json.dumps(fake)] + argv[at:]
        else:
            argv = fake + argv
    if cond.get("offline"):
        dead = "http://127.0.0.1:9"
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            env[key] = dead
        env["NO_PROXY"] = env["no_proxy"] = "localhost,127.0.0.1,::1"
        env["FLAKY_PROBE_OFFLINE"] = "1"
        env.setdefault("NODE_OPTIONS", node_options())
        if tool in ("maven", "generic"):
            java = "-Dhttp.proxyHost=127.0.0.1 -Dhttp.proxyPort=9 -Dhttps.proxyHost=127.0.0.1 -Dhttps.proxyPort=9"
            env["JAVA_TOOL_OPTIONS"] = (os.environ.get("JAVA_TOOL_OPTIONS", "") + " " + java).strip()
        if can_cut_network():
            argv = [sys.executable, os.path.join(HERE, "flakylib.py"), "offline"] + argv
    return argv, env


def _start(runner, cond, keep, base, slow, cwd):
    out = tempfile.mkdtemp(dir=base)
    argv, env = runner.prepare(cond, keep, out)
    argv, env = _wrap(argv, env, cond, runner.name)
    full = dict(os.environ)
    full.update(env)
    log = open(os.path.join(out, "output.txt"), "wb")
    pin = slow.pin() if slow else None
    kwargs = {"start_new_session": True} if os.name == "posix" else {}
    proc = subprocess.Popen(argv, cwd=cwd, env=full, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                            preexec_fn=pin, **kwargs)
    log.close()
    return {"proc": proc, "out": out, "argv": argv, "env": env, "started": time.time(), "cwd": cwd}


def _finish(runner, cond, h, timeout):
    timed_out = False
    try:
        code = h["proc"].wait(timeout=max(0.1, h["started"] + timeout - time.time()))
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            if os.name == "posix":
                os.killpg(h["proc"].pid, signal.SIGKILL)
            else:
                h["proc"].kill()
        except OSError as exc:
            if exc.errno != errno.ESRCH:
                raise
        code = h["proc"].wait()
    seconds = time.time() - h["started"]
    with open(os.path.join(h["out"], "output.txt"), encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    old_cwd, runner.cwd = runner.cwd, h["cwd"]
    try:
        tests = runner.collect(h["out"], text, h["started"], code)
    finally:
        runner.cwd = old_cwd
    if not any(t.status == "fail" for t in tests.values()) and (code != 0 or not tests):
        # No single test explains the result, so report the command as a whole.
        why = "no result after %d s, stopped" % timeout if timed_out else "exit code %d" % code
        lines = [x for x in map(first_line, text.splitlines()) if x]
        hint = next((x for x in lines if re.search(r"error\b.*: |panic", x, re.I)), lines[-1] if lines else "")
        tests[WHOLE] = Test(WHOLE, "fail" if code else "pass", why + (": " + hint if hint and code else ""))
    return Run(dict(cond), tests, code, seconds, timed_out, text, h["argv"], h["env"])


def execute(runner, cond, keep=None, timeout=900, same_seed=False):
    """Run the command once (or `copies` times at the same moment). Returns a list of Run.

    Every copy gets its own random seed. With the same one, two copies would also choose
    the same "random" port or file name, which real copies do not."""
    base = tempfile.mkdtemp(prefix="flaky-")
    try:
        slow = SlowMachine(runner.burners).__enter__() if cond.get("stress") else None
        try:
            dirs = [runner.cwd] * int(cond.get("copies") or 1)
            if isinstance(runner, Maven):                   # Maven writes its reports into the project
                for i in range(1, len(dirs)):
                    dirs[i] = os.path.join(base, "copy%d" % i)
                    shutil.copytree(runner.cwd, dirs[i], ignore=shutil.ignore_patterns(".git"))
            conds = [dict(cond) for _ in dirs]
            for i, c in enumerate(conds):
                if c.get("random") is not None and not same_seed:
                    c["random"] += 1000 * i
            handles = [_start(runner, c, keep, base, slow, d) for c, d in zip(conds, dirs)]
            runs = [_finish(runner, c, h, timeout) for c, h in zip(conds, handles)]
            for i, run in enumerate(runs):
                run.copy = i
            return runs
        finally:
            if slow:
                slow.__exit__()
    finally:
        shutil.rmtree(base, ignore_errors=True)


def default_levels(name):
    return {"tz": ZONES, "clock": CLOCKS if have_faketime() else ()}.get(name, ())


def available(runner, names):
    """Split the asked conditions into those this runner supports and those it does not."""
    good, bad = [], []
    for n in names:
        if n in ("order", "random", "hash"):
            ok = n in runner.can
        elif n == "serial":
            ok = "serial" in runner.can and runner.parallel
        elif n == "clock":
            ok = bool(have_faketime()) and runner.name != "go"     # Go does not use the C library
        else:
            ok = True
        (good if ok else bad).append(n)
    return good, bad


def schedule(vary, i, base_seed=0):
    """Conditions of run number i. The same i always gives the same conditions,
    which is what makes a failure repeatable."""
    cond = {}
    for name in vary:
        if name in ("order", "random", "hash"):
            cond[name] = base_seed + i + 1
        elif name == "tz":
            cond["tz"] = ZONES[i % len(ZONES)]
        elif name == "clock":
            cond["clock"] = CLOCKS[i // 4 % len(CLOCKS)] if i % 4 == 1 else None
        elif name == "stress":
            cond["stress"] = i % 4 == 3
        elif name == "copies":
            cond["copies"] = 2 if i % 3 == 2 else 1
        elif name == "offline":
            cond["offline"] = i % 7 == 4
        elif name == "serial":
            cond["serial"] = i % 2 == 0
    if cond.get("stress"):            # two copies on one slow CPU would time out for healthy tests too
        cond.pop("copies", None)
    return {k: v for k, v in cond.items() if v not in (None, False) and not (k == "copies" and v == 1)}


def describe(cond):
    return ", ".join("%s=%s" % (k, "on" if v is True else v) for k, v in cond.items()) or "as is"


def parse_pins(text):
    """'order=7,tz=UTC,stress' -> {'order': 7, 'tz': 'UTC', 'stress': True}"""
    cond = {}
    for part in filter(None, (text or "").split(",")):
        key, sep, value = part.partition("=")
        key = key.strip()
        if key not in FACTORS:
            raise ValueError("unknown condition '%s', choose from: %s" % (key, ", ".join(FACTORS)))
        if key in ("offline", "stress", "serial"):
            cond[key] = value not in ("off", "0", "no", "false")
        elif key in ("tz", "clock"):
            cond[key] = value
        else:
            cond[key] = int(value)
    return cond


def quote(argv):
    return " ".join(shlex.quote(a) for a in argv)


def progress(text):
    if sys.stderr is not None:
        sys.stderr.write(text)
        sys.stderr.flush()


def tally(runs):
    """{test id: [failures, runs, first failing Run]} in the order of first sight."""
    out = {}
    for run in runs:
        for t in run.tests.values():
            if t.status == "skip":
                continue
            row = out.setdefault(t.id, [0, 0, None])
            row[1] += 1
            if t.status == "fail":
                row[0] += 1
                row[2] = row[2] or run
    if WHOLE in out:                  # it is only reported when it fails
        out[WHOLE][1] = len(runs)
    return out


def table(rows, header):
    widths = [max(len(str(r[i])) for r in [header] + rows) for i in range(len(header))]
    lines = []
    for r in [header] + rows:
        lines.append("  ".join(str(c).ljust(w) for c, w in zip(r, widths)).rstrip())
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "offline":
        try:
            exec_offline(sys.argv[2:])
        except OSError as exc:
            sys.exit("cannot cut the network: %s" % exc)
    sys.exit("This is a library. Use the scripts next to it.")
