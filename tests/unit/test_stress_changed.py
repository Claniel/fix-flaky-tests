import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from unittest import mock

import _paths  # noqa: F401
import stress_changed


class Repo(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = folder.name
        self.git("init", "-q", "-b", "main")
        self.write("old_test.go", "package a\n")
        self.git("add", ".")
        self.git("commit", "-qm", "one")
        self.git("checkout", "-qb", "pr")

    def git(self, *args):
        subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True,
                       capture_output=True)

    def write(self, name, text):
        path = os.path.join(self.repo, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)

    def commit(self, **files):
        for name, text in files.items():
            self.write(name, text)
        self.git("add", ".")
        self.git("commit", "-qm", "two")

    def main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = stress_changed.main(["--base", "main", "--cwd", self.repo, *args])
        return code, out.getvalue()

    def test_nothing_changed(self):
        self.commit(**{"readme.txt": "x"})
        self.assertEqual(self.main("--", "go", "test", "./..."), (0, "No test file changed, nothing to stress.\n"))

    def test_runs_only_the_changed_files(self):
        self.commit(**{"pkg/new_test.go": "package pkg\n", "pkg/new.go": "package pkg\n"})
        seen = []

        def fake(argv):
            seen.append(argv)
            print("the report")
            return 1
        summary = os.path.join(self.repo, "summary.md")
        with mock.patch.object(stress_changed.flaky_run, "main", fake), \
                mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": summary}):
            code, out = self.main("--runs", "9", "--", "go", "test", "./...")
        self.assertEqual(code, 1)
        self.assertIn("pkg/new_test.go", out)
        self.assertEqual(seen[0][seen[0].index("--") + 1:], ["go", "test", "./pkg"])
        self.assertEqual(seen[0][:2], ["--runs", "9"])
        with open(summary) as fh:
            self.assertIn("### Stress test of changed tests: failed", fh.read())

    def test_unknown_base(self):
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(io.StringIO()) as err:
            stress_changed.main(["--base", "nope", "--cwd", self.repo, "--", "pytest"])
        self.assertEqual(stop.exception.code, 2)
        self.assertIn("fetch-depth: 0", err.getvalue())


class Commands(unittest.TestCase):
    def test_add_files(self):
        self.assertEqual(stress_changed.add_files(["pytest", "-q"], "pytest", ["tests/test_a.py"]),
                         ["pytest", "-q", "tests/test_a.py"])
        self.assertEqual(stress_changed.add_files(["go", "test", "./..."], "go", ["a/x_test.go", "a/y_test.go", "z_test.go"]),
                         ["go", "test", ".", "./a"])
        self.assertEqual(stress_changed.add_files(["mvn", "test"], "maven", ["src/test/java/a/BTest.java"]),
                         ["mvn", "test", "-Dtest=BTest", "-Dsurefire.failIfNoSpecifiedTests=false"])
        self.assertEqual(stress_changed.add_files(["cargo", "test", "--", "--nocapture"], "cargo", ["tests/shop.rs"]),
                         ["cargo", "test", "--test", "shop", "--", "--nocapture"])

    def test_select(self):
        files = ["tests/test_a.py", "tests/data.py", "src/a_test.py", "web/a.test.ts"]
        self.assertEqual(stress_changed.select(files, stress_changed.PATTERNS["pytest"]), ["tests/test_a.py", "src/a_test.py"])
        self.assertEqual(stress_changed.select(files, stress_changed.PATTERNS["jest"]), ["web/a.test.ts"])
        rust = ["src/lib.rs", "tests/shop.rs", "tests/common/mod.rs", "crates/cart/tests/cart.rs"]
        self.assertEqual(stress_changed.select(rust, stress_changed.PATTERNS["cargo"], "cargo"),
                         ["tests/shop.rs", "crates/cart/tests/cart.rs"])


if __name__ == "__main__":
    unittest.main()
