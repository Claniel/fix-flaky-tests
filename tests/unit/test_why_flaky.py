import argparse
import contextlib
import io
import json
import os
import random
import sys
import tempfile
import unittest
import unittest.mock

import _paths
import flakylib as lib
import why_flaky as why


def rows(fails, runs, level=True):
    return [(level if not isinstance(level, range) else level[i], i < fails) for i in range(runs)]


def data(**extra):
    """Outcomes of a test that is healthy in every experiment, plus changes."""
    base = {"base": rows(0, 10, None), "order": rows(0, 20, range(20)), "random": rows(0, 20, range(20)),
            "hash": rows(0, 20, range(20)), "tz": rows(0, 5, range(5)), "offline": rows(0, 3), "stress": rows(0, 6),
            "copies": rows(0, 10)}
    base.update(extra)
    return base


def order_run(ids, failed, level=0):
    tests = {i: lib.Test(i, "fail" if i in failed else "pass") for i in ids}
    run = lib.Run({}, tests, 0, 0, False, "", [], {})
    run.level, run.keep, run.factor = level, None, "order"
    return run


class Decide(unittest.TestCase):
    def cause(self, **extra):
        return why.decide("t", data(**extra))["cause"]

    def test_healthy_and_broken(self):
        self.assertEqual(self.cause(), "healthy")
        self.assertEqual(why.decide("t", {"base": rows(5, 5), "order": rows(9, 9)})["cause"], "broken")

    def test_single_factors(self):
        self.assertEqual(self.cause(random=rows(9, 20, range(20))), "random")
        self.assertEqual(self.cause(hash=rows(9, 20, range(20))), "unordered")
        self.assertEqual(self.cause(tz=rows(2, 5, range(5))), "timezone")
        self.assertEqual(self.cause(offline=rows(3, 3)), "network")
        self.assertEqual(self.cause(stress=rows(6, 6)), "timing")
        self.assertEqual(self.cause(copies=rows(5, 10)), "shared")

    def test_test_that_fails_while_pinned(self):
        # Normal order always fails, some random orders pass.
        out = {k: rows(len(v), len(v)) for k, v in data().items()}
        out["order"] = rows(10, 20, range(20))
        self.assertEqual(why.decide("t", out)["cause"], "order")

    def test_order_that_only_changes_the_random_numbers(self):
        # Seen with Go: a pinned seed fails always, another order takes other numbers.
        out = {k: rows(len(v), len(v)) for k, v in data(hash=[]).items()}
        out["order"], out["random"] = rows(12, 29, range(29)), rows(12, 23)
        self.assertEqual(why.decide("t", out, repeatable=frozenset({"order"}), reseeds=False)["cause"], "random")

    def test_two_causes(self):
        got = why.decide("t", data(order=rows(10, 20, range(20)), tz=rows(3, 8, range(8))))
        self.assertEqual((got["cause"], got["also"]), ("order", ["timezone"]))

    def test_serial_run_heals_it(self):
        out = {k: rows(len(v) * 3 // 4, len(v)) for k, v in data().items()}
        out["serial"] = rows(0, 10)
        self.assertEqual(why.decide("t", out, repeatable=frozenset())["cause"], "parallel")

    def test_coin_flip_inside_the_process(self):
        # Fails like a coin in every experiment, so no experiment explains it.
        # Without the second look about 1 in 80 of these gets a wrong cause.
        first = second = 0
        for number in range(400):
            rng = random.Random(number)
            coin = {k: [(i, rng.random() < 0.5) for i, _ in enumerate(v)] for k, v in data().items()}

            def decide_now():
                return why.decide("t", coin)

            def repeat(factor):
                coin[factor] += [(100 + i, rng.random() < 0.5) for i in range(6)]
            first += decide_now()["cause"] != "inside"
            second += why.settle(decide_now, repeat)["cause"] != "inside"
        self.assertGreater(first, 0)
        self.assertEqual(second, 0)

    def test_second_look_keeps_real_causes(self):
        outcomes = data(offline=rows(3, 3))
        asked = []

        def repeat(factor):
            asked.append(factor)
            outcomes[factor] = outcomes[factor] + rows(3, 3)
        self.assertEqual(why.settle(lambda: why.decide("t", outcomes), repeat)["cause"], "network")
        self.assertEqual(set(asked), {"offline"})
        self.assertLessEqual(len(asked), 2)

    def test_same_value_with_two_results_is_not_the_cause(self):
        flips = rows(8, 20, range(20)) + [(0, True), (0, False)]
        self.assertEqual(self.cause(random=flips), "inside")
        self.assertEqual(why.decide("t", data(random=flips), repeatable=frozenset())["cause"], "random")


class Suspects(unittest.TestCase):
    tests = ["a", "b", "c", "d", "e", "f", "victim"]

    def runs(self, fails):
        out = []
        for seed in range(20):
            ids = self.tests[:]
            random.Random(seed).shuffle(ids)
            before = ids[:ids.index("victim")]
            out.append(order_run(ids, {"victim"} if fails(before) else set(), seed))
        return out

    def test_polluter(self):
        self.assertEqual(why.suspects_of(self.runs(lambda b: "c" in b), "victim"), ("polluter", ["c"]))

    def test_helper(self):
        self.assertEqual(why.suspects_of(self.runs(lambda b: "e" not in b), "victim"), ("helper", ["e"]))

    def test_two_polluters(self):
        kind, found = why.suspects_of(self.runs(lambda b: "a" in b or "d" in b), "victim")
        self.assertEqual((kind, sorted(found)), ("polluter", ["a", "d"]))

    def test_unrelated_to_order(self):
        rng = random.Random(4)
        self.assertEqual(why.suspects_of(self.runs(lambda b: rng.random() < 0.5), "victim"), (None, []))

    def test_twins_that_always_move_together(self):
        # Seen with Vitest: "g > c" and "g > d" change places whenever "a" and "b" do.
        ids = ["f > a", "f > b", "f > g > c", "f > g > d"]
        turned = ["f > b", "f > a", "f > g > d", "f > g > c"]
        runs = [order_run(o, {"f > b"} if o.index("f > a") < o.index("f > b") else set(), i)
                for i, o in enumerate([ids, turned, ids[2:] + ids[:2], turned[2:] + turned[:2]] * 3)]
        self.assertEqual(why.rivals_of(runs, "f > b", "polluter"), ["f > a"])
        late = [r for r in runs if r.before("f > b")]
        late += [order_run(["f > g > d", "f > b", "f > a", "f > g > c"], set(), 99)]
        self.assertEqual(why.rivals_of(late, "f > b", "polluter"), ["f > a"])

    def test_confirmed(self):
        self.assertTrue(why.confirmed("polluter", {"first": [3, 3], "after": [0, 3]}))
        self.assertFalse(why.confirmed("polluter", {"first": [0, 3], "after": [0, 3]}))
        self.assertFalse(why.confirmed("polluter", {"first": [3, 3], "after": [0, 0]}))
        self.assertTrue(why.confirmed("helper", {"first": [0, 3], "after": [3, 3]}))

    def test_only_the_same_scope_counts(self):
        run = order_run(["x", "victim"], {"victim"})
        run.tests["x"].scope = "worker 2"
        self.assertEqual(run.before("victim"), [])


class FakeLab:
    """Pretend runs: `fails(before, cond)` says if the test "victim" fails."""
    tests = ["a", "b", "c", "victim", "d"]
    pinned = {"tz": "UTC", "random": 1}

    def __init__(self, fails, can=("order", "random", "subset", "exact")):
        self.fails, self.runs = fails, []
        self.runner = argparse.Namespace(can=frozenset(can), name="pytest", cwd=".")
        self.shared = True

    def really_shared(self, test_id, keep):
        return self.shared

    def go(self, factor, level, keep=None, times=1, extra=None):
        got = []
        for _ in range(times):
            ids = list(keep or self.tests)
            if factor == "order" and level is not None:
                random.Random(level).shuffle(ids)
            before = ids[:ids.index("victim")] if "victim" in ids else []
            run = order_run(ids, {"victim"} if self.fails(before, {factor: level}) else set(), level)
            run.factor, run.keep = factor, keep
            got.append(run)
        self.runs += got
        return got


class Focus(unittest.TestCase):
    """--test: most runs start only the one test."""

    def examine(self, fails):
        lab, args = FakeLab(fails), argparse.Namespace(runs=20, test=["victim"])
        why.experiments(lab, ["random", "tz", "stress"], args, ["victim"])
        lab.go("base", None, None, 5)
        why.experiment(lab, "order", 20)
        rows = why.split(lab.runs, "victim", True).values()
        return why.examine(lab, "victim", ["order", "random", "tz", "stress"], args,
                           not why.constant([o for r in rows for o in r]))

    def test_polluter_that_runs_first_in_the_normal_order(self):
        # The test always passes alone and always fails in the normal order.
        got = self.examine(lambda before, cond: "b" in before)
        self.assertEqual((got["cause"], got["kind"], got["tests"], got["confirmed"]), ("order", "polluter", ["b"], True))
        self.assertIn("order=", got["pin"])

    def test_helper(self):
        got = self.examine(lambda before, cond: "a" not in before)
        self.assertEqual((got["cause"], got["kind"], got["tests"], got["confirmed"]), ("order", "helper", ["a"], True))

    def test_two_groups_that_always_turn_together(self):
        # Vitest: whenever "a" runs after "b", "c" runs after "victim". So "b was first"
        # explains the failures as well as "c was missing", until the pairs run alone.
        lab = FakeLab(lambda before, cond: "c" not in before)
        lab.tests = ["a", "b", "c", "victim"]
        shuffle = lab.go

        def go(factor, level, keep=None, times=1, extra=None):
            if factor != "order" or level is None or keep:
                return shuffle(factor, level, keep, times, extra)
            lab.tests = ["a", "b", "c", "victim"] if level % 2 else ["b", "a", "victim", "c"]
            got = shuffle("base", None, None, times)
            for run in got:
                run.factor, run.level = "order", level
            lab.tests = ["a", "b", "c", "victim"]
            return got
        lab.go = go
        args = argparse.Namespace(runs=20, test=[])
        why.experiments(lab, ["order", "random", "tz"], args)
        got = why.examine(lab, "victim", ["order", "random", "tz"], args, False)
        self.assertEqual((got["kind"], got["tests"], got["confirmed"]), ("helper", ["c"], True))

    def test_cause_inside_the_test_needs_no_other_test(self):
        got = self.examine(lambda before, cond: "stress" in cond)
        self.assertEqual((got["cause"], got["counts"]["base"][0]), ("timing", 0))

    def test_two_copies_that_only_share_the_seed(self):
        for shared, want in ((True, "shared"), (False, None)):
            lab = FakeLab(lambda before, cond: cond.get("copies"))
            lab.shared = shared
            args = argparse.Namespace(runs=20, test=[])
            why.experiments(lab, ["order", "random", "copies"], args)
            got = why.examine(lab, "victim", ["order", "random", "copies"], args, False)
            self.assertEqual(got and got["cause"], want)

    def test_one_special_date_is_settled_quickly(self):
        levels = lib.CLOCKS
        lab = FakeLab(lambda before, cond: cond.get("clock") == levels[0], can=("order", "random", "exact"))
        args = argparse.Namespace(runs=20, test=[])
        with unittest.mock.patch.object(lib, "default_levels", lambda name: levels):
            why.experiments(lab, ["order", "random", "clock"], args)
            size = len(lab.runs)
            got = why.examine(lab, "victim", ["order", "random", "clock"], args, False)
        self.assertEqual((got["cause"], got["failing"]["clock"]), ("date", [levels[0]]))
        self.assertLessEqual(len(lab.runs) - size, 10)

    def test_same_order_with_two_results(self):
        rng = random.Random(3)
        lab = FakeLab(lambda before, cond: bool(before) and rng.random() < 0.5)
        lab.go("base", None, ["victim"], 60)
        lab.go("base", None, None, 10)
        self.assertIsNone(why.needs_others(lab, "victim"))


class Shrink(unittest.TestCase):
    def test_single_and_pair(self):
        many = list(range(64))
        calls = []

        def one(part):
            calls.append(part)
            return 37 in part
        self.assertEqual(why.shrink(many, one), [37])
        self.assertLess(len(calls), 20)
        self.assertEqual(why.shrink(many, lambda p: 3 in p and 50 in p, limit=200), [3, 50])


class Leftover(unittest.TestCase):
    def test_pattern(self):
        self.assertTrue(why.leftover([(None, False)] + [(None, True)] * 12))
        self.assertFalse(why.leftover([(None, True)] * 13))
        self.assertFalse(why.leftover([(None, False)] * 13))
        self.assertFalse(why.leftover([(None, False)] + [(None, True)] * 11 + [(None, False)]))
        self.assertFalse(why.leftover([(None, False)] * 8 + [(None, True)] * 5))


class Clues(unittest.TestCase):
    def check(self, name, text, test, cause, want):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, name), "w") as fh:
                fh.write(text)
            self.assertEqual(why.clues(folder, test, cause), want)

    def test_python_function_only(self):
        self.check("test_a.py", "import time\n\ndef test_a():\n    time.sleep(1)\n    x = 1\n\ndef test_b():\n    time.sleep(2)\n",
                   lib.Test("test_a.py::test_a", "fail", file="test_a.py", name="test_a"), "timing",
                   ["test_a.py:4  time.sleep(1)"])

    def test_go_is_found_by_name(self):
        self.check("a_test.go", "package a\n\nfunc TestMap(t *testing.T) {\n\tfor k := range m {\n\t}\n}\n",
                   lib.Test("a TestMap", "fail", name="TestMap"), "unordered", ["a_test.go:4  for k := range m {"])

    def test_missing_source(self):
        self.check("x.txt", "", lib.Test("a TestMap", "fail", name="TestMap"), "unordered", [])


class SameItems(unittest.TestCase):
    def test_messages_of_real_tools(self):
        for text in ("AssertionError: assert 'sale, new' == 'new, sale'", "expected: <new, sale> but was: <sale, new>",
                     'assertion `left == right` failed\n  left: ["shoe", "shirt"]\n right: ["shirt", "shoe"]'):
            self.assertTrue(why.same_items(text), text)
        for text in ("assert 90 == (10 * 10)", "expected: <60> but was: <54>", "KeyError: 'ana'", "", None,
                     "expected: <new, sale> but was: <new, sale, old>"):
            self.assertFalse(why.same_items(text), text)


class EndToEnd(unittest.TestCase):
    """The whole script with the pretend test runner."""

    def main(self, *names):
        with tempfile.TemporaryDirectory() as state:
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = why.main(["--runs", "12", "--skip", "clock,offline,stress", "--json", "--junit", "{out}/r.xml",
                                 "--", sys.executable, _paths.FAKE, "{out}/r.xml", "{seed}", state, *names])
        return code, json.loads(out.getvalue())

    def test_names_every_cause(self):
        code, got = self.main("ok", "hash", "tz", "order", "port", "broken")
        self.assertEqual(code, 1)
        self.assertEqual({f["test"]: f["cause"] for f in got["findings"]},
                         {"fake#hash": "unordered", "fake#tz": "timezone", "fake#order": "order", "fake#port": "shared"})
        self.assertEqual((got["healthy"], got["broken"]), (["fake#ok"], ["fake#broken"]))
        polluter = next(f for f in got["findings"] if f["test"] == "fake#order")
        self.assertEqual((polluter["kind"], polluter["tests"]), ("polluter", ["fake#ok"]))

    def test_leftovers(self):
        _, got = self.main("ok", "twice")
        self.assertEqual([(f["test"], f["cause"]) for f in got["findings"]], [("fake#twice", "leftover")])

    def test_healthy(self):
        self.assertEqual(self.main("ok")[0], 0)


if __name__ == "__main__":
    unittest.main()
