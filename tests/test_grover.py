"""Tests: the statevector Grover simulation actually finds the marked item,
in ~sqrt(N) oracle calls."""
from __future__ import annotations

import unittest

from qccd_os.grover import StatevectorGrover, classical_queries


class TestGrover(unittest.TestCase):
    def test_finds_target_in_small_space(self):
        g = StatevectorGrover(rng_seed=7)
        result = g.run(4, target=13)
        self.assertTrue(result.found)
        self.assertEqual(result.measured, 13)

    def test_oracle_calls_are_sqrt_of_classical(self):
        g = StatevectorGrover(rng_seed=7)
        result = g.run(6, target=42)
        self.assertEqual(result.search_space, 64)
        self.assertEqual(classical_queries(64), 64)
        self.assertLessEqual(result.oracle_calls, 7)
        self.assertLess(result.oracle_calls, classical_queries(64) / 4)

    def test_success_probability_high(self):
        g = StatevectorGrover(rng_seed=7)
        for n, target in ((4, 0), (5, 17), (6, 63)):
            result = g.run(n, target=target)
            self.assertGreater(result.success_probability, 0.94, f"n={n}")

    def test_iteration_count_follows_sqrt_law(self):
        g = StatevectorGrover(rng_seed=7)
        r4 = g.run(4, target=1)
        r6 = g.run(6, target=1)
        self.assertGreater(r6.iterations, r4.iterations)

    def test_finds_when_target_random(self):
        g = StatevectorGrover(rng_seed=666)
        result = g.run(5)
        self.assertTrue(result.found)


if __name__ == "__main__":
    unittest.main()
