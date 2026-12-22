import random
import unittest

import _paths  # noqa: F401
import flakylib as lib


class RunsNeeded(unittest.TestCase):
    def test_known_values(self):
        self.assertEqual(lib.runs_needed(0.5, 0.95), 5)     # 0.5^5 = 3.1%
        self.assertEqual(lib.runs_needed(0.1, 0.95), 29)
        self.assertEqual(lib.runs_needed(0.05, 0.95), 59)   # the known "59 runs" rule
        self.assertEqual(lib.runs_needed(0.01, 0.99), 459)
        self.assertEqual(lib.runs_needed(1, 0.99), 1)

    def test_is_the_smallest_number(self):
        for p in (0.003, 0.02, 0.17, 0.6, 0.9):
            for sure in (0.9, 0.95, 0.99, 0.999):
                n = lib.runs_needed(p, sure)
                self.assertLessEqual((1 - p) ** n, 1 - sure + 1e-12)
                self.assertGreater((1 - p) ** (n - 1), 1 - sure - 1e-12)

    def test_exact_powers_are_not_rounded_up(self):
        self.assertEqual(lib.runs_needed(0.9, 0.99), 2)     # 0.1^2 is exactly 1%

    def test_bad_rates(self):
        for p in (0, -1, 1.5):
            with self.assertRaises(ValueError):
                lib.runs_needed(p)


class Fisher(unittest.TestCase):
    def test_tea_tasting(self):
        # Fisher's own example: 3 of 4 right, one sided p = 17/70
        self.assertAlmostEqual(lib.fisher(3, 4, 1, 4), 17 / 70)
        self.assertAlmostEqual(lib.fisher(4, 4, 0, 4), 1 / 70)

    def test_matches_a_simulation(self):
        rng = random.Random(1)
        cards = [1] * 6 + [0] * 24
        hits = 0
        for _ in range(20000):
            rng.shuffle(cards)
            hits += sum(cards[:10]) >= 4
        self.assertAlmostEqual(lib.fisher(4, 10, 2, 20), hits / 20000, delta=0.01)

    def test_no_difference(self):
        self.assertEqual(lib.fisher(0, 10, 0, 10), 1)
        self.assertGreater(lib.fisher(5, 10, 5, 10), 0.5)

    def test_runs_to_prove_is_the_smallest_number(self):
        for fails, runs in ((3, 50), (10, 10), (1, 10), (7, 20)):
            n = lib.runs_to_prove(fails, runs, 0.01)
            self.assertLessEqual(lib.fisher(fails, runs, 0, n), 0.01)
            self.assertGreater(lib.fisher(fails, runs, 0, n - 1), 0.01)

    def test_never_failed_before(self):
        with self.assertRaises(ValueError):
            lib.runs_to_prove(0, 10)


class RateRange(unittest.TestCase):
    def test_rule_of_three(self):
        low, high = lib.rate_range(0, 100)
        self.assertEqual(low, 0)
        self.assertAlmostEqual(high, 1 - 0.05 ** (1 / 100), places=6)

    def test_textbook_value(self):
        low, high = lib.rate_range(5, 10)                    # Clopper-Pearson 95%: 18.7% to 81.3%
        self.assertAlmostEqual(low, 0.1871, places=3)
        self.assertAlmostEqual(high, 0.8129, places=3)

    def test_covers_the_truth(self):
        rng, inside = random.Random(3), 0
        for _ in range(300):
            fails = sum(rng.random() < 0.2 for _ in range(30))
            low, high = lib.rate_range(fails, 30)
            inside += low <= 0.2 <= high
        self.assertGreaterEqual(inside / 300, 0.93)

    def test_no_runs(self):
        self.assertEqual(lib.rate_range(0, 0), (0.0, 1.0))


class Percent(unittest.TestCase):
    def test_format(self):
        self.assertEqual([lib.percent(x) for x in (0, 0.021, 0.5, 0.96, 1)], ["0%", "2.1%", "50%", "96%", "100%"])


if __name__ == "__main__":
    unittest.main()
