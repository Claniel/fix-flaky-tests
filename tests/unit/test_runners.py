import json
import os
import tempfile
import unittest

import _paths  # noqa: F401
import flakylib as lib


class Detect(unittest.TestCase):
    def kind(self, command, package=None):
        with tempfile.TemporaryDirectory() as folder:
            if package:
                with open(os.path.join(folder, "package.json"), "w") as fh:
                    json.dump({"scripts": package}, fh)
            return lib.detect_runner(command.split(), folder)

    def test_direct_commands(self):
        for command, want in (("pytest -q", "pytest"), ("python3 -m pytest tests", "pytest"), ("uv run pytest", "pytest"),
                              ("npx jest", "jest"), ("npx vitest run", "vitest"), ("npx playwright test", "playwright"),
                              ("go test ./...", "go"), ("cargo test", "cargo"), ("./mvnw test", "maven"),
                              ("mvn -q test", "maven"), ("make test", "generic"), ("go vet ./...", "generic")):
            self.assertEqual(self.kind(command), want, command)

    def test_npm_scripts(self):
        self.assertEqual(self.kind("npm test", {"test": "vitest run"}), "vitest")
        self.assertEqual(self.kind("npm run unit", {"unit": "NODE_ENV=test jest --ci"}), "jest")
        self.assertEqual(self.kind("yarn e2e", {"e2e": "playwright test"}), "playwright")
        self.assertEqual(self.kind("npm test"), "generic")


class Prepare(unittest.TestCase):
    """The exact command lines for each runner."""

    def argv(self, command, cond, keep=None):
        runner = lib.make_runner(command.split(), ".")
        with tempfile.TemporaryDirectory() as out:
            argv, env = runner.prepare(cond, keep, out)
        return " ".join(argv).replace(out, "OUT").replace(lib.HERE, "HERE"), env

    def test_pytest_uses_the_environment_only(self):
        line, env = self.argv("uv run pytest -x", {"order": 7, "random": 3}, ["a.py::test_b"])
        self.assertEqual(line, "uv run pytest -x")
        self.assertEqual((env["FLAKY_PROBE_ORDER"], env["FLAKY_PROBE_RANDOM"]), ("7", "3"))
        self.assertIn("-p flaky_probe", env["PYTEST_ADDOPTS"])
        self.assertIn("FLAKY_PROBE_KEEP", env)

    def test_go(self):
        line, env = self.argv("go test ./... -args -v", {"order": 7, "random": 1, "serial": True},
                              ["example.com/a TestX/sub_one", "example.com/a TestY"])
        self.assertEqual(line, "go test ./... -json -count=1 -shuffle=7 -p=1 -parallel=1 -run=^(TestX|TestY)$ -args -v")
        self.assertEqual(env["GODEBUG"], "randautoseed=0")

    def test_vitest(self):
        line, env = self.argv("npx vitest", {"order": 7}, ["a.test.ts > cart > adds (1+1)"])
        self.assertEqual(line, "npx vitest run --reporter=json --reporter=HERE/flaky_probe.mjs --outputFile.json="
                               "OUT/results.json --retry=0 --no-cache --sequence.shuffle.tests --sequence.seed=7 "
                               "-t ^ ?(cart( > | )adds \\(1\\+1\\))$")

    def test_jest_through_npm(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "package.json"), "w") as fh:
                json.dump({"scripts": {"test": "jest"}}, fh)
            argv, _ = lib.make_runner(["npm", "test"], folder).prepare({"order": 7}, None, "OUT")
        self.assertEqual(argv, ["npm", "test", "--", "--json", "--outputFile=OUT/results.json", "--randomize", "--seed=7"])

    def test_maven(self):
        line, _ = self.argv("mvn test", {"order": 7, "offline": True}, ["a.B#x", "a.B#y(int)[1]", "a.C#z"])
        self.assertIn("-Djunit.jupiter.execution.order.random.seed=%d" % lib.spread(7), line)
        self.assertIn(" -o ", line)
        self.assertIn("-Dtest=a.B#x+y,a.C#z", line)

    def test_cargo(self):
        line, _ = self.argv("cargo test -- --nocapture", {"serial": True}, ["tests/a.rs one", "tests/a.rs m::two"])
        self.assertEqual(line, "cargo test --no-fail-fast -- --nocapture --test-threads=1 --exact one m::two")

    def test_playwright(self):
        line, env = self.argv("npx playwright test", {"serial": True}, ["a.spec.ts > cart > adds"])
        self.assertEqual(line, "npx playwright test --reporter=json --retries=0 --workers=1 --grep adds")
        self.assertTrue(env["PLAYWRIGHT_JSON_OUTPUT_NAME"].endswith("results.json"))

    def test_placeholders(self):
        line, _ = self.argv("run-tests --seed {seed} --xml {out}/r.xml", {"order": 7})
        self.assertEqual(line, "run-tests --seed 7 --xml OUT/r.xml")


GO = """not json
{"Action":"build-output","ImportPath":"example.com/b [example.com/b.test]","Output":"b_test.go:3: undefined: x\\n"}
{"Action":"run","Package":"example.com/a","Test":"TestTwo"}
{"Action":"output","Package":"example.com/a","Test":"TestTwo","Output":"=== RUN   TestTwo\\n"}
{"Action":"run","Package":"example.com/a","Test":"TestTwo/first"}
{"Action":"output","Package":"example.com/a","Test":"TestTwo/first","Output":"    a_test.go:9: got 1, want 2\\n"}
{"Action":"fail","Package":"example.com/a","Test":"TestTwo/first"}
{"Action":"fail","Package":"example.com/a","Test":"TestTwo"}
{"Action":"run","Package":"example.com/a","Test":"TestOne"}
{"Action":"pass","Package":"example.com/a","Test":"TestOne"}
{"Action":"run","Package":"example.com/a","Test":"TestSkip"}
{"Action":"skip","Package":"example.com/a","Test":"TestSkip"}
{"Action":"run","Package":"example.com/a","Test":"TestPanics"}
{"Action":"output","Package":"example.com/a","Test":"TestPanics","Output":"panic: oh no\\n"}
"""

CARGO = """     Running unittests src/lib.rs (target/debug/deps/p-15de)

running 4 tests
test tests::ign ... ignored
test tests::ok ... ok
test tests::bad ... FAILED
test tests::pan - should panic ... ok

failures:

---- tests::bad stdout ----

thread 'tests::bad' (81) panicked at src/lib.rs:4:24:
assertion `left == right` failed: nope
  left: 1
note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace

     Running tests/api.rs (target/debug/deps/api-77aa)
test tests::ok ... ok
"""


class Parse(unittest.TestCase):
    def status(self, tests):
        return [(t.id, t.status) for t in tests.values()]

    def test_go(self):
        tests = lib.make_runner(["go", "test"], ".").collect("", GO, 0, 1)
        self.assertEqual(self.status(tests), [
            ("example.com/a TestTwo/first", "fail"), ("example.com/a TestOne", "pass"), ("example.com/a TestSkip", "skip"),
            ("example.com/a TestPanics", "fail"), ("example.com/b (does not build)", "fail")])
        self.assertEqual(tests["example.com/a TestTwo/first"].message, "a_test.go:9: got 1, want 2")
        self.assertEqual(tests["example.com/a TestPanics"].message, "panic: oh no")

    def test_cargo(self):
        tests = lib.make_runner(["cargo", "test"], ".").collect("", CARGO, 0, 101)
        self.assertEqual(self.status(tests), [
            ("src/lib.rs tests::ign", "skip"), ("src/lib.rs tests::ok", "pass"), ("src/lib.rs tests::bad", "fail"),
            ("src/lib.rs tests::pan", "pass"), ("tests/api.rs tests::ok", "pass")])
        self.assertIn("left == right", lib.first_line(tests["src/lib.rs tests::bad"].message))

    def test_jest_and_vitest_json(self):
        data = {"testResults": [
            {"name": os.path.abspath("a.test.js"), "status": "failed", "assertionResults": [
                {"ancestorTitles": ["cart"], "title": "adds", "status": "failed", "failureMessages": ["Error: boom\n at x"]},
                {"ancestorTitles": [], "title": "ok", "status": "passed"},
                {"ancestorTitles": [], "title": "retried", "status": "passed", "retryReasons": ["flaked once"]},
                {"ancestorTitles": [], "title": "later", "status": "pending"}]},
            {"name": os.path.abspath("b.test.js"), "status": "failed", "assertionResults": [], "message": "SyntaxError"}]}
        with tempfile.TemporaryDirectory() as out:
            with open(os.path.join(out, "results.json"), "w") as fh:
                json.dump(data, fh)
            tests = lib.make_runner(["jest"], ".").collect(out, "", 0, 1)
        self.assertEqual(self.status(tests), [
            ("a.test.js > cart > adds", "fail"), ("a.test.js > ok", "pass"), ("a.test.js > retried", "fail"),
            ("a.test.js > later", "skip"), ("b.test.js > (file does not load)", "fail")])

    def test_junit_xml_counts_hidden_retries_as_failures(self):
        xml = """<testsuite><testcase classname="a.B" name="ok"/>
          <testcase classname="a.B" name="bad"><failure message="1 != 2"/></testcase>
          <testcase classname="a.B" name="retried"><flakyFailure message="only once"/></testcase>
          <testcase classname="a.B" name="off"><skipped/></testcase></testsuite>"""
        with tempfile.TemporaryDirectory() as out:
            path = os.path.join(out, "r.xml")
            with open(path, "w") as fh:
                fh.write(xml)
            tests = lib.parse_junit([path, os.path.join(out, "missing.xml")])
        self.assertEqual(self.status(tests), [("a.B#ok", "pass"), ("a.B#bad", "fail"), ("a.B#retried", "fail"),
                                              ("a.B#off", "skip")])


class Conditions(unittest.TestCase):
    def test_schedule_is_repeatable(self):
        names = ["order", "random", "hash", "tz", "clock", "offline", "stress", "copies"]
        first = [lib.schedule(names, i) for i in range(26)]
        self.assertEqual(first, [lib.schedule(names, i) for i in range(26)])
        self.assertEqual(len({c["order"] for c in first}), 26)

    def test_schedule_contains_every_condition_often_enough(self):
        # tests/e2e/check_example.py depends on this.
        runs = [lib.schedule(["tz", "clock", "offline", "stress", "copies"], i) for i in range(26)]
        for zone in lib.ZONES:
            self.assertGreaterEqual(sum(c["tz"] == zone for c in runs), 4)
        self.assertGreaterEqual(sum(c.get("clock", "").startswith("2028-02-29") for c in runs), 2)
        self.assertGreaterEqual(sum("offline" in c for c in runs), 3)
        self.assertEqual(sum("copies" in c for c in runs), 6)
        self.assertEqual(sum("stress" in c for c in runs), 6)
        self.assertFalse(any("copies" in c and "stress" in c for c in runs))

    def test_pins(self):
        self.assertEqual(lib.parse_pins("order=7,tz=UTC,stress,clock=2028-02-29 12:00:00"),
                         {"order": 7, "tz": "UTC", "stress": True, "clock": "2028-02-29 12:00:00"})
        self.assertEqual(lib.parse_pins("offline=off"), {"offline": False})
        self.assertEqual(lib.parse_pins(""), {})
        with self.assertRaises(ValueError):
            lib.parse_pins("moon=full")

    def test_available(self):
        good, bad = lib.available(lib.make_runner(["go", "test"], "."), ["order", "hash", "clock", "serial", "tz"])
        self.assertEqual((good, bad), (["order", "serial", "tz"], ["hash", "clock"]))


class Wrap(unittest.TestCase):
    clock = {"clock": "2028-02-29 12:00:00"}

    def test_only_the_tests_of_cargo_get_a_false_date(self):
        argv, env = lib._wrap(["cargo", "+nightly", "test", "--no-fail-fast"], {}, self.clock, "cargo")
        self.assertEqual(argv[:3] + argv[4:], ["cargo", "+nightly", "--config", "test", "--no-fail-fast"])
        self.assertRegex(argv[3], r"^target\.'cfg\(all\(\)\)'\.runner=\[.*faketime\", \"-f\", \"@2028-02-29 12:00:00\"\]$")

    def test_false_date_and_no_network_together(self):
        both = dict(self.clock, offline=True)
        argv, _ = lib._wrap(["cargo", "test"], {}, both, "cargo")
        self.assertEqual(argv[argv.index("cargo") + 1], "--config")
        argv, _ = lib._wrap(["pytest"], {}, both, "pytest")
        self.assertEqual(argv[-3:], ["-f", "@2028-02-29 12:00:00", "pytest"])

    def test_false_date_for_python_and_java(self):
        argv, env = lib._wrap(["pytest"], {}, self.clock, "pytest")
        self.assertEqual((argv[1:], env["FAKETIME_DONT_FAKE_MONOTONIC"]), (["-f", "@2028-02-29 12:00:00", "pytest"], "1"))
        self.assertNotIn("FAKETIME_DONT_FAKE_MONOTONIC", lib._wrap(["mvn", "test"], {}, self.clock, "maven")[1])

    def test_java_gets_a_dead_proxy(self):
        env = lib._wrap(["mvn", "test"], {}, {"offline": True}, "maven")[1]
        self.assertIn("-Dhttp.proxyPort=9", env["JAVA_TOOL_OPTIONS"])

    def test_small_java_seeds_are_spread_out(self):
        seeds = [lib.spread(n) for n in range(1, 200)]
        self.assertEqual(len(set(seeds)), 199)
        self.assertTrue(all(0 <= s < 2 ** 31 for s in seeds))
        self.assertGreater(min(abs(a - b) for a, b in zip(seeds, seeds[1:])), 2 ** 24)


if __name__ == "__main__":
    unittest.main()
