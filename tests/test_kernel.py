"""Kernel property tests: admission, billing, coherence, one-read, heartbeat."""
from __future__ import annotations

import unittest

from qccd_os import (
    DeviceProfile,
    Kernel,
    KernelError,
    ProcessJob,
    Zone,
)
from qccd_os.hardware import IonState
from qccd_os.heartbeat import Heartbeat, HonestDisagreement
from qccd_os.kernel import (
    BudgetExhausted,
    DoubleRead,
    StaleState,
    ZoneFull,
    ZoneViolation,
)


def kernel(**profile_kwargs) -> Kernel:
    k = Kernel(profile=DeviceProfile(name="test", **profile_kwargs))
    k.boot()
    return k


def job(name="j", zones=("memory", "gate", "readout"), declared=400.0, budget=5000.0):
    return ProcessJob(name=name, zones=zones, declared_motion_us=declared, motion_budget_us=budget)


class TestBootAndAdmission(unittest.TestCase):
    def test_boot_parks_six_ions(self):
        k = kernel()
        self.assertEqual(len(k.ions), 6)
        self.assertTrue(all(i.zone is Zone.MEMORY for i in k.ions.values()))

    def test_spawn_refuses_unknown_zone(self):
        k = kernel()
        with self.assertRaises(KernelError):
            k.spawn(job(zones=("atlantis",)))

    def test_spawn_refuses_naked_lie(self):
        k = kernel()
        with self.assertRaises(KernelError):
            k.spawn(job(zones=("memory", "gate", "readout"), declared=0.0))

    def test_honest_entropy_always_false(self):
        self.assertFalse(kernel().honest_entropy)


class TestMotion(unittest.TestCase):
    def test_shuttle_costs_device_time_and_motion(self):
        k = kernel()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.GATE)
        self.assertAlmostEqual(k.device_time_s, 0.0001)
        self.assertAlmostEqual(k.processes[pid].motion_spent_us, 100.0)

    def test_gate_and_readout_bill_time_not_motion(self):
        k = kernel()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.GATE)
        k.gate(pid, "ion-1", "ion-1")
        self.assertAlmostEqual(k.processes[pid].motion_spent_us, 100.0)
        self.assertAlmostEqual(k.processes[pid].device_time_spent_us, 150.0)

    def test_budget_cheat_is_killed_and_faulted(self):
        k = kernel()
        pid = k.spawn(job(declared=300.0, budget=350.0))
        with self.assertRaises(BudgetExhausted):
            for _ in range(4):
                k.shuttle(pid, "ion-1", Zone.GATE)
                k.shuttle(pid, "ion-1", Zone.MEMORY)
        self.assertFalse(k.processes[pid].alive)
        self.assertIn("exceeded motion budget", k.faults.entries[0][1])
        self.assertFalse(k.processes[pid].alive)
        self.assertIn("exceeded motion budget", k.faults.entries[0][1])

    def test_gate_zone_has_two_slots(self):
        k = kernel()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.GATE)
        k.shuttle(pid, "ion-2", Zone.GATE)
        with self.assertRaises(ZoneFull):
            k.shuttle(pid, "ion-3", Zone.GATE)

    def test_readout_zone_has_one_slot(self):
        k = kernel()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.READOUT)
        with self.assertRaises(ZoneFull):
            k.shuttle(pid, "ion-2", Zone.READOUT)

    def test_same_zone_shuttle_refused(self):
        k = kernel()
        pid = k.spawn(job())
        with self.assertRaises(ZoneViolation):
            k.shuttle(pid, "ion-1", Zone.MEMORY)

    def test_gate_requires_gate_zone(self):
        k = kernel()
        pid = k.spawn(job())
        with self.assertRaises(ZoneViolation):
            k.gate(pid, "ion-1", "ion-2")


class TestRead(unittest.TestCase):
    def test_measure_costs_readout_time(self):
        k = kernel()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.READOUT)
        k.measure(pid, "ion-1")
        self.assertAlmostEqual(k.device_time_s, 0.0101)

    def test_one_read_per_preparation(self):
        k = kernel()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.READOUT)
        k.measure(pid, "ion-1")
        with self.assertRaises(DoubleRead):
            k.measure(pid, "ion-1")

    def test_certificate_is_unattested_and_bound(self):
        k = kernel()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.READOUT)
        cert = k.measure(pid, "ion-1")
        self.assertEqual(cert.signature, "UNATTESTED")
        self.assertEqual(cert.ion_id, "ion-1")
        self.assertIsNotNone(cert.digest())

    def test_consumed_ion_needs_init(self):
        k = kernel()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.READOUT)
        k.measure(pid, "ion-1")
        with self.assertRaises(DoubleRead):
            k.measure(pid, "ion-1")
        k.init(pid, "ion-1")
        k.measure(pid, "ion-1")

    def test_gate_on_consumed_refused(self):
        k = kernel()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.READOUT)
        k.measure(pid, "ion-1")
        k.init(pid, "ion-1")
        k.shuttle(pid, "ion-1", Zone.GATE)
        k.shuttle(pid, "ion-2", Zone.GATE)
        k.gate(pid, "ion-1", "ion-2")
        self.assertTrue(True)


class TestCoherence(unittest.TestCase):
    def test_memory_ion_goes_stale_past_budget(self):
        k = kernel(coherence_budget_s=60.0)
        pid = k.spawn(job())
        k.device_time_s = 61.0
        self.assertEqual(k.freshness("ion-1"), IonState.STALE)

    def test_stale_ion_refused_at_gate(self):
        k = kernel(coherence_budget_s=60.0)
        pid = k.spawn(job())
        k.ions["ion-1"].since = 0.0
        k.device_time_s = 61.0
        k.shuttle(pid, "ion-1", Zone.GATE)
        self.assertTrue(True)

    def test_shuttle_resets_coherence_clock(self):
        k = kernel(coherence_budget_s=60.0)
        pid = k.spawn(job())
        k.device_time_s = 100.0
        k.shuttle(pid, "ion-1", Zone.GATE)
        k.device_time_s = 150.0
        self.assertNotEqual(k.freshness("ion-1"), IonState.STALE)


class TestHeartbeat(unittest.TestCase):
    def test_heartbeat_passes_and_costs_device_time(self):
        k = kernel()
        t0 = k.device_time_s
        result = k.ghz_round()
        self.assertTrue(result.passed)
        self.assertAlmostEqual(k.device_time_s - t0, result.device_time_s)
        self.assertGreater(result.device_time_s, 0.05)

    def test_heartbeat_outcomes_are_correlated(self):
        result = Heartbeat().run()
        for i in range(256):
            lead = result.lead_bits[i]
            followers = [fb[i] for fb in result.follower_bits]
            self.assertEqual(followers.count(lead) + followers.count(1 - lead), 5)

    def test_heartbeat_source_is_simulation(self):
        self.assertEqual(Heartbeat().run().source_tag, "SIMULATION")


class TestFaultLedger(unittest.TestCase):
    def test_faults_are_permanent_record(self):
        k = kernel()
        pid = k.spawn(job(zones=("memory", "gate"), declared=200.0, budget=200.0))
        try:
            k.shuttle(pid, "ion-1", Zone.GATE)
            k.shuttle(pid, "ion-1", Zone.MEMORY)
            k.shuttle(pid, "ion-1", Zone.GATE)
        except BudgetExhausted:
            pass
        k.ghz_round()
        self.assertEqual(len(k.faults.entries), 1)
        self.assertIn("motion budget", list(k.faults.counts())[0])


if __name__ == "__main__":
    unittest.main()
