import contextlib
import io
import os
import sys
import tempfile
import unittest

import _paths
import flaky_run
import flakylib as lib
import prove_fix


def call(main, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = main(list(args))
    return code, out.getvalue()


class Numbers(unittest.TestCase):
    def test_need_from_a_rate(self):
        code, out = call(prove_fix.main, "need", "--rate", "5%", "--confidence", "95")
        self.assertEqual(code, 0)
        self.assertIn("needs 59 green runs", out)

    def test_need_from_counts_takes_the_stricter_answer(self):
        self.assertEqual(prove_fix.green_runs(3, 50, 0.99), (179, 75, 179))
        self.assertEqual(prove_fix.green_runs(10, 10, 0.99)[0], 3)
        self.assertIn("179 green runs", call(prove_fix.main, "need", "--before", "3/50")[1])

    def test_need_without_a_failure(self):
        code, out = call(prove_fix.main, "need", "--before", "0/50")
        self.assertEqual(code, 1)
        self.assertIn("Make it fail first", out)

    def test_compare(self):
        for before, after, code, word in (("3/50", "0/20", 1, "TOO FEW RUNS"), ("3/50", "0/200", 0, "PROVEN"),
                                          ("3/50", "1/200", 1, "STILL FAILS"), ("10/10", "0/3", 0, "PROVEN"),
                                          ("0/50", "0/50", 1, "NOTHING TO PROVE")):
            got = call(prove_fix.main, "compare", "--before", before, "--after", after)
            self.assertEqual(got[0], code, (before, after))
            self.assertIn(word, got[1])

    def test_table(self):
        out = call(prove_fix.main, "table")[1]
        self.assertRegex(out, r"10% +35% +29 +44 +66")
        self.assertRegex(out, r"0\.1% +99% +2,995 +4,603 +6,905")

    def test_wrong_usage(self):
        for args in (["need"], ["need", "--rate", "0"], ["need", "--before", "5"], ["compare", "--before", "9/5",
                     "--after", "0/5"], ["run", "--before", "x.json"], ["run", "--before", "/no/file", "--", "true"]):
            with self.assertRaises(SystemExit) as stop:
                call(prove_fix.main, *args)
            self.assertEqual(stop.exception.code, 2, args)


class Judge(unittest.TestCase):
    def test_skipped_test_is_not_a_fix(self):
        self.assertEqual(prove_fix.judge((5, 10), (0, 0), 0.99)[0], "NOT RUN")

    def test_split_tests_are_matched(self):
        def run(**status):
            return lib.Run({}, {k: lib.Test(k, v) for k, v in status.items()}, 0, 0, False, "", [], {})
        runs = [run(**{"t[1]": "pass", "t[2]": "pass"}), run(**{"t[1]": "pass", "t[2]": "fail"}), run(other="pass")]
        self.assertEqual(prove_fix.results_for(runs, "t"), (1, 2))


class Run(unittest.TestCase):
    """Before and after with the pretend test runner. The 'fix' is another test list."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.before = os.path.join(self.folder.name, "before.json")

    def suite(self, *names):
        return ["--junit", "{out}/r.xml", "--", sys.executable, _paths.FAKE, "{out}/r.xml", "{seed}", self.folder.name, *names]

    def test_proven_and_not_proven(self):
        call(flaky_run.main, "--runs", "12", "--vary", "order", "--save", self.before, *self.suite("ok", "order"))
        code, out = call(prove_fix.main, "run", "--before", self.before, *self.suite("order"))
        self.assertEqual(code, 0, out)
        self.assertIn("PROVEN: 99% sure", out)
        code, out = call(prove_fix.main, "run", "--before", self.before, *self.suite("ok", "order"))
        self.assertEqual(code, 1)
        self.assertIn("STILL FAILS", out)

    def test_removed_test_and_new_failure(self):
        call(flaky_run.main, "--runs", "6", "--pin", "tz=Asia/Kolkata", "--save", self.before, *self.suite("ok", "tz"))
        code, out = call(prove_fix.main, "run", "--before", self.before, *self.suite("ok", "broken"))
        self.assertEqual(code, 1)
        self.assertRegex(out, r"fake#tz .*NOT RUN")
        self.assertRegex(out, r"fake#broken .*NEW FAILURE")
        self.assertRegex(out, r"\nfake#broken\n  \w+")            # with its message
        self.assertIn("skipped, renamed or deleted", out)

    def test_limit(self):
        call(flaky_run.main, "--runs", "12", "--vary", "order", "--save", self.before, *self.suite("ok", "order"))
        code, out = call(prove_fix.main, "run", "--before", self.before, "--max-runs", "2", *self.suite("order"))
        self.assertEqual(code, 1)
        self.assertIn("TOO FEW RUNS", out)


if __name__ == "__main__":
    unittest.main()
