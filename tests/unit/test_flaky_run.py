import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest

import _paths
import flaky_run
import flakylib as lib


class Case(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.state = self.folder.name

    def command(self, *names, seed="{seed}"):
        return ["--junit", "{out}/r.xml", "--", sys.executable, _paths.FAKE, "{out}/r.xml", seed, self.state, *names]

    def main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = flaky_run.main(list(args))
        return code, out.getvalue()

    def summary(self, *args):
        code, out = self.main("--json", *args)
        data = json.loads(out)
        return code, {r["test"]: (r["failures"], r["runs"], r["verdict"]) for r in data["summary"]}, data


class FlakyRun(Case):
    def test_finds_hash_and_order_and_broken(self):
        code, rows, data = self.summary("--runs", "16", "--vary", "order,hash", *self.command("ok", "hash", "order", "broken"))
        self.assertEqual(code, 1)
        self.assertEqual(rows["fake#ok"], (0, 16, "healthy"))
        self.assertEqual(rows["fake#broken"], (16, 16, "BROKEN"))
        self.assertEqual(rows["fake#hash"][2], "FLAKY")
        self.assertEqual(rows["fake#order"][2], "FLAKY")
        self.assertEqual(data["vary"], ["order", "hash"])

    def test_same_schedule_gives_the_same_failures(self):
        args = ("--runs", "8", "--vary", "order,hash", *self.command("ok", "hash", "order"))
        self.assertEqual(self.summary(*args)[1], self.summary(*args)[1])

    def test_time_zone(self):
        _, rows, _ = self.summary("--runs", "6", "--vary", "tz", *self.command("tz", "ok"))
        self.assertEqual(rows["fake#tz"], (5, 6, "FLAKY"))              # only UTC passes

    def test_two_copies_at_once(self):
        _, rows, data = self.summary("--runs", "3", "--vary", "copies", *self.command("port", "ok"))
        self.assertEqual(rows["fake#port"], (1, 4, "FLAKY"))
        self.assertEqual([r["copy"] for r in data["runs"]], [0, 0, 0, 1])

    def test_pin_repeats_a_failure(self):
        code, rows, _ = self.summary("--runs", "4", "--pin", "tz=Asia/Kolkata", *self.command("tz", "ok"))
        self.assertEqual((code, rows["fake#tz"]), (1, (4, 4, "BROKEN")))

    def test_healthy_suite(self):
        code, out = self.main("--runs", "10", *self.command("ok"))
        self.assertEqual(code, 0)
        self.assertIn("1 test never failed in 10 runs", out)
        self.assertIn("26% of the runs or more", out)

    def test_command_that_dies(self):
        code, rows, _ = self.summary("--runs", "2", "--vary", "none", *self.command("ok", "boom"))
        self.assertEqual((code, rows), (1, {lib.WHOLE: (2, 2, "BROKEN")}))
        code = "import sys; print('Error: port is in use'); print('see the manual'); sys.exit(3)"
        out = self.main("--runs", "1", "--vary", "none", "--", sys.executable, "-c", code)[1]
        self.assertIn("exit code 3: Error: port is in use", out)

    def test_hanging_command_is_stopped(self):
        started = time.time()
        code, out = self.main("--runs", "1", "--vary", "none", "--timeout", "1", *self.command("hang"))
        self.assertEqual(code, 1)
        self.assertIn("no result after 1 s, stopped", out)
        self.assertLess(time.time() - started, 20)

    def test_plain_exit_codes(self):
        flip = os.path.join(self.state, "flip")
        code = "import os,sys; p=%r; e=os.path.exists(p); os.remove(p) if e else open(p,'w').close(); sys.exit(e)" % flip
        _, rows, _ = self.summary("--runs", "6", "--vary", "none", "--", sys.executable, "-c", code)
        self.assertEqual(rows, {lib.WHOLE: (3, 6, "FLAKY")})

    def test_jobs(self):
        _, rows, _ = self.summary("--runs", "6", "--jobs", "3", "--vary", "tz", *self.command("tz", "ok"))
        self.assertEqual(rows["fake#tz"], (5, 6, "FLAKY"))

    def test_saved_file(self):
        path = os.path.join(self.state, "before.json")
        self.main("--runs", "2", "--save", path, *self.command("ok", "broken"))
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["tool"], "flaky_run")
        self.assertEqual(data["runs"][0]["tests"]["fake#broken"], ["fail", "broken is unhappy"])
        self.assertNotIn(os.path.expanduser("~") + os.sep, json.dumps(data["runs"]))

    def test_wrong_usage(self):
        for args in (["--runs", "3"], ["--vary", "moon", "--", "true"], ["--pin", "moon=1", "--", "true"],
                     ["--runs", "0", "--", "true"], ["--jobs", "2", "--vary", "stress", "--", "true"],
                     ["--", "/no/such/command"]):
            with self.assertRaises(SystemExit) as stop:
                self.main(*args)
            self.assertEqual(stop.exception.code, 2, args)


class Stress(Case):
    @unittest.skipUnless(sys.platform.startswith("linux"), "needs CPU pinning")
    def test_slow_machine_is_slower_and_cleans_up(self):
        burn = "import time; t=time.process_time()\nwhile time.process_time()-t<0.15: pass"
        runner = lib.make_runner([sys.executable, "-c", burn])
        calm = lib.execute(runner, {})[0].seconds
        slow = lib.execute(runner, {"stress": True})[0].seconds
        self.assertGreater(slow, calm + 0.15)
        with lib.SlowMachine() as machine:
            procs = machine.procs
        self.assertTrue(all(p.poll() is not None for p in procs))

    @unittest.skipUnless(lib.can_cut_network(), "this user may not create a network namespace")
    def test_offline_keeps_loopback(self):
        code = ("import socket\ns=socket.create_server(('127.0.0.1',0)); socket.create_connection(s.getsockname())\n"
                "try: socket.create_connection(('192.0.2.1', 80), timeout=5)\n"
                "except OSError as e: print(e.errno)")
        run = lib.execute(lib.make_runner([sys.executable, "-c", code]), {"offline": True})[0]
        self.assertEqual((run.code, run.output.strip()), (0, "101"))


if __name__ == "__main__":
    unittest.main()
