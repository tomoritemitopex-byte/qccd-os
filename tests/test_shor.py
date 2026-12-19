"""Tests: the statevector Shor simulation actually factors numbers."""
from __future__ import annotations

import unittest

from qccd_os.shor import StatevectorShor


class TestShorSimulation(unittest.TestCase):
    def test_factors_15(self):
        result = StatevectorShor(shots_seed=7).attack(7, 15)
        f1, f2 = result.factors
        self.assertEqual(f1 * f2, 15)
        self.assertIn(f1, (3, 5))
        self.assertEqual(result.order, 4)

    def test_factors_21(self):
        result = StatevectorShor(shots_seed=11).attack(2, 21)
        f1, f2 = result.factors
        self.assertEqual(f1 * f2, 21)
        self.assertEqual(result.order, 6)

    def test_factors_33(self):
        result = StatevectorShor(shots_seed=13).attack(5, 33)
        f1, f2 = result.factors
        self.assertEqual(f1 * f2, 33)

    def test_shot_accounting(self):
        result = StatevectorShor(shots_seed=3).attack(7, 15)
        self.assertGreaterEqual(result.shots_used, 1)

    def test_register_sizes_reported(self):
        result = StatevectorShor().attack(7, 15)
        self.assertEqual(result.phase_qubits, 4)
        self.assertEqual(result.work_qubits, 4)


if __name__ == "__main__":
    unittest.main()
