import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest

import _paths  # noqa: F401
import check_fix


def diff(path, *lines):
    return "diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -10,3 +10,3 @@ x\n" % ((path,) * 4) + "\n".join(lines) + "\n"


def kinds(path, *lines):
    return [f["kind"] for f in check_fix.check(diff(path, *lines))]


class Rules(unittest.TestCase):
    def test_hiding_changes(self):
        for path, line, want in (
                ("tests/test_a.py", "    time.sleep(2)", "sleep"),
                ("src/a.test.ts", "  await new Promise((r) => setTimeout(r, 500));", "sleep"),
                ("e2e/cart.spec.ts", "  await page.waitForTimeout(1000);", "sleep"),
                ("pkg/a_test.go", "\ttime.Sleep(time.Second)", "sleep"),
                ("src/test/java/ATest.java", "    Thread.sleep(1000);", "sleep"),
                ("tests/api.rs", "    std::thread::sleep(Duration::from_secs(1));", "sleep"),
                ("tests/test_a.py", "@pytest.mark.flaky(reruns=3)", "retry"),
                ("a.test.js", "jest.retryTimes(3);", "retry"),
                ("playwright.config.ts", "  retries: 2,", "retry"),
                ("pom.xml", "<rerunFailingTestsCount>2</rerunFailingTestsCount>", "retry"),
                (".github/workflows/ci.yml", "      run: pytest --reruns 2", "retry"),
                ("tests/test_a.py", "@pytest.mark.skip(reason='flaky')", "skip"),
                ("a.spec.ts", "test.fixme('adds', async () => {", "skip"),
                ("src/test/java/ATest.java", "    @Disabled", "skip"),
                ("tests/api.rs", "#[ignore]", "skip"),
                ("pytest.ini", "addopts = -p no:randomly", "pinned"),
                ("package.json", '    "test": "jest --runInBand"', "pinned"),
                (".github/workflows/ci.yml", '        PYTHONHASHSEED: "0"', "pinned")):
            self.assertEqual(kinds(path, "+" + line), [want], line)

    def test_real_fixes_are_left_alone(self):
        for path, line in (("tests/test_a.py", "    thread.join(timeout=30)"), ("a.spec.ts", "  await expect(row).toHaveCount(1);"),
                           ("playwright.config.ts", "  retries: 0,"), ("src/worker.py", "    time.sleep(2)"),
                           ("tests/test_a.py", "    await asyncio.sleep(0)"), ("README.md", "use --reruns 3"),
                           ("tests/test_a.py", "    time.sleep(2)  # flaky-ok: tests the rate limiter itself")):
            self.assertEqual(kinds(path, "+" + line), [], line)

    def test_longer_wait(self):
        self.assertEqual(kinds("tests/test_a.py", "-    q.get(timeout=5)", "+    q.get(timeout=60)"), ["longer wait"])
        self.assertEqual(kinds("tests/test_a.py", "-    q.get(timeout=60)", "+    q.get(timeout=5)"), [])
        self.assertEqual(kinds("tests/test_a.py", "-    assert total == 5", "+    assert total == 6"), [])

    def test_moved_line(self):
        self.assertEqual(kinds("tests/test_a.py", "-time.sleep(1)", "+    time.sleep(1)"), [])

    def test_fewer_assertions(self):
        self.assertEqual(kinds("tests/test_a.py", "-    assert a == 1", "-    assert b == 2", "+    assert a"), ["fewer checks"])
        self.assertEqual(kinds("tests/test_a.py", "-    assert a == 1", "+    assert a == 2"), [])

    def test_line_numbers(self):
        got = check_fix.check(diff("tests/test_a.py", " def test():", "-    old()", "+    time.sleep(1)"))
        self.assertEqual((got[0]["file"], got[0]["line"]), ("tests/test_a.py", 11))


class Git(unittest.TestCase):
    def test_reads_the_working_tree_and_a_branch(self):
        with tempfile.TemporaryDirectory() as repo:
            def git(*args):
                subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                               check=True, capture_output=True)
            path = os.path.join(repo, "test_a.py")
            git("init", "-q", "-b", "main")
            with open(path, "w") as fh:
                fh.write("def test_a():\n    pass\n")
            git("add", "."), git("commit", "-qm", "one")
            self.assertEqual(self.run_main("--cwd", repo), (0, []))
            with open(path, "a") as fh:
                fh.write("    time.sleep(3)\n")
            code, found = self.run_main("--cwd", repo)
            self.assertEqual((code, [f["line"] for f in found]), (1, [3]))
            git("checkout", "-qb", "fix"), git("commit", "-qam", "two")
            self.assertEqual(self.run_main("--cwd", repo)[0], 0)
            self.assertEqual(self.run_main("--cwd", repo, "--base", "main")[0], 1)

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check_fix.main(["--json", *args])
        return code, json.loads(out.getvalue())


if __name__ == "__main__":
    unittest.main()
