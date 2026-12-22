import contextlib
import io
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import _paths  # noqa: F401
import ci_flakes

LOGS = {
    "pytest": ("2026-12-01T10:00:00.1234567Z \x1b[31mFAILED\x1b[0m tests/test_a.py::test_b[x-1] - assert 1 == 2\n"
               "2026-12-01T10:00:00.1234567Z ERROR tests/test_c.py::test_d - RuntimeError: no\n"
               "2026-12-01T10:00:00.1234567Z ===== 2 failed, 10 passed in 3.21s =====\n",
               ["tests/test_a.py::test_b[x-1]", "tests/test_c.py::test_d"]),
    "unittest": ("FAIL: test_x (pkg.test_mod.Case.test_x)\n", ["test_x (pkg.test_mod.Case.test_x)"]),
    "go": ("--- FAIL: TestA (0.01s)\n    --- FAIL: TestA/sub_one (0.00s)\n        a_test.go:9: got 1\n--- FAIL: TestB (0.00s)\n",
           ["TestA/sub_one", "TestB"]),
    "cargo": ("test tests::bad ... FAILED\ntest tests::ok ... ok\n", ["tests::bad"]),
    "maven": ("[ERROR] Failures: \n[ERROR]   OrderTest.defaultDiscount:21 expected: <90> but was: <50>\n"
              "[ERROR] Tests run: 12, Failures: 1, Errors: 0, Skipped: 0\n", ["OrderTest.defaultDiscount"]),
    "gradle": ("OrderTest > defaultDiscount() FAILED\n", ["OrderTest > defaultDiscount()"]),
    "playwright": ("  1) [chromium] › cart.spec.ts:4:5 › cart › shows the mug ─────────\n",
                   ["[chromium] › cart.spec.ts:4:5 › cart › shows the mug"]),
    "vitest": ("\x1b[31m FAIL \x1b[0m src/a.test.ts > cart > adds one\n   × src/a.test.ts > cart > adds one 12ms\n",
               ["src/a.test.ts > cart > adds one"]),
    "jest": ("FAIL src/a.test.js\n  ● cart › adds one\n\n    expect(received).toBe(expected)\n  ● Console\n"
             "  ● Test suite failed to run\n", ["cart › adds one"]),
}


class Names(unittest.TestCase):
    def test_every_runner(self):
        for name, (log, want) in LOGS.items():
            self.assertEqual(ci_flakes.failed_tests(log), want, name)


def run(run_id, sha, conclusion="success", attempt=1, event="push", workflow=1):
    return {"id": run_id, "head_sha": sha, "conclusion": conclusion, "run_attempt": attempt, "event": event,
            "workflow_id": workflow, "name": "CI"}


def job(job_id, name, conclusion):
    return {"id": job_id, "name": name, "conclusion": conclusion, "completed_at": "2026-12-0%dT10:00:00Z" % (job_id % 9 + 1),
            "html_url": "https://github.com/o/r/job/%d" % job_id,
            "steps": [{"name": "Checkout", "conclusion": "success"}, {"name": "Run tests", "conclusion": conclusion}]}


RUNS = [
    run(1, "aaa", attempt=2),                                    # failed, then passed on the second attempt
    run(2, "bbb", "failure"), run(3, "bbb", "success"),          # two runs of the same commit
    run(4, "ccc", "failure", attempt=2),                         # failed twice: a real bug
    run(5, "ddd"),                                               # simply green
    run(6, "eee", "failure", event="pull_request"), run(7, "eee", "success", event="pull_request"),
]
JOBS = {(1, 1): [job(11, "test", "failure"), job(12, "lint", "success")], (1, 2): [job(13, "test", "success")],
        (2, 1): [job(21, "test", "failure")], (3, 1): [job(31, "test", "success")],
        (4, 1): [job(41, "test", "failure")], (4, 2): [job(42, "test", "failure")]}


class FakeGitHub(BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        path = self.path.split("?")[0]
        FakeGitHub.seen.append((self.path, self.headers.get("Authorization")))
        parts = path.strip("/").split("/")
        if path == "/repos/o/r/actions/runs":
            return self.answer({"workflow_runs": RUNS})
        if parts[-1] == "jobs":
            return self.answer({"jobs": JOBS.get((int(parts[-4]), int(parts[-2])), [])})
        if parts[-1] == "logs":                                  # GitHub sends the reader to another address
            self.send_response(302)
            self.send_header("Location", "/storage/log.txt")
            return self.end_headers()
        if path == "/storage/log.txt":
            return self.answer(LOGS["pytest"][0], raw=True)
        self.send_error(404)

    def answer(self, data, raw=False):
        body = (data if raw else json.dumps(data)).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Report(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeGitHub)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = "http://127.0.0.1:%d" % self.server.server_port
        FakeGitHub.seen = []

    def main(self, *args, token="secret-token"):
        out, env = io.StringIO(), {k: v for k, v in os.environ.items() if k not in ("GITHUB_TOKEN", "GH_TOKEN")}
        env.update({"PATH": "", "GITHUB_TOKEN": token} if token else {"PATH": ""})
        with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            code = ci_flakes.main([*args, "--api", self.url])
        return code, out.getvalue()

    def test_finds_only_changes_of_mind(self):
        code, out = self.main("o/r", "--json")
        data = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual([(r["test"], r["times"], r["commits"]) for r in data["flaky"]],
                         [("tests/test_a.py::test_b[x-1]", 2, 2), ("tests/test_c.py::test_d", 2, 2)])

    def test_text_and_token_safety(self):
        code, out = self.main("o/r")
        self.assertIn("tests/test_a.py::test_b[x-1]", out)
        self.assertNotIn("secret-token", out)
        storage = [auth for path, auth in FakeGitHub.seen if path.startswith("/storage")]
        self.assertEqual(set(storage), {None})

    def test_without_token_only_steps(self):
        code, out = self.main("o/r", token=None)
        self.assertEqual(code, 1)
        self.assertIn("(step) Run tests", out)
        self.assertIn("No token", out)
        self.assertFalse([p for p, _ in FakeGitHub.seen if "logs" in p])

    def test_errors(self):
        code, out = self.main("o/missing")
        self.assertEqual(code, 2)
        self.assertIn("no such repository", out)
        with self.assertRaises(SystemExit):
            self.main("not a repo")


if __name__ == "__main__":
    unittest.main()
