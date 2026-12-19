"""Tests for the new syscalls: rot1 (1-qubit gate) and outcome_source
(the quantum backend deciding measurement outcomes)."""
from __future__ import annotations

import unittest

from qccd_os import DeviceProfile, Kernel, ProcessJob, Zone
from qccd_os.kernel import ZoneViolation


def kernel() -> Kernel:
    k = Kernel(profile=DeviceProfile(name="test"))
    k.boot()
    return k


def job(name="j", zones=("memory", "gate", "readout")):
    return ProcessJob(name=name, zones=zones, declared_motion_us=300.0, motion_budget_us=100000.0)


class TestRot1(unittest.TestCase):
    def test_rot1_costs_gate_time(self):
        k = kernel()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.GATE)
        t0 = k.device_time_s
        k.rot1(pid, "ion-1", "H")
        self.assertAlmostEqual(k.device_time_s - t0, 0.00005)

    def test_rot1_requires_gate_zone(self):
        k = kernel()
        pid = k.spawn(job())
        with self.assertRaises(ZoneViolation):
            k.rot1(pid, "ion-1", "H")

    def test_rot1_bills_device_time_not_motion(self):
        k = kernel()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.GATE)
        k.rot1(pid, "ion-1", "H")
        self.assertAlmostEqual(k.processes[pid].motion_spent_us, 100.0)


class TestOutcomeSource(unittest.TestCase):
    def test_backend_decides_outcome(self):
        k = kernel()
        k.outcome_source = lambda ion_id: 1
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.READOUT)
        cert = k.measure(pid, "ion-1")
        self.assertEqual(cert.outcome, 1)

    def test_backend_per_ion_outcomes(self):
        k = kernel()
        k.outcome_source = {"ion-1": 0, "ion-2": 1}.__getitem__
        pid = k.spawn(job())
        for ion in ("ion-1", "ion-2"):
            k.shuttle(pid, ion, Zone.READOUT)
            cert = k.measure(pid, ion)
            k.init(pid, ion)
            k.shuttle(pid, ion, Zone.MEMORY)
            if ion == "ion-1":
                self.assertEqual(cert.outcome, 0)
            else:
                self.assertEqual(cert.outcome, 1)

    def test_default_outcome_is_one_bit(self):
        k = kernel()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.READOUT)
        cert = k.measure(pid, "ion-1")
        self.assertIn(cert.outcome, (0, 1))


if __name__ == "__main__":
    unittest.main()
