"""Sol profile: 192 ions, 2D grid, parallel readout waves.

The machine does not exist yet (announced targets, H2 2027). These
tests pin the *model*: topology from the announcements, speed as
"2x Helios", readout wave width and SPAM as labeled assumptions.
"""
from __future__ import annotations

import unittest

from qccd_os import Kernel, KernelError, ProcessJob, SOL, Zone
from qccd_os.hardware import DeviceProfile, H2_1
from qccd_os.heartbeat import Heartbeat


def job():
    return ProcessJob(
        name="sol-shot", zones=("memory", "gate", "readout"),
        declared_motion_us=300.0, motion_budget_us=100000.0,
    )


class TestSolTopology(unittest.TestCase):
    def test_boots_192_ions_in_memory(self):
        k = Kernel(profile=SOL)
        k.boot()
        self.assertEqual(len(k.ions), 192)
        self.assertTrue(all(i.zone is Zone.MEMORY for i in k.ions.values()))
        self.assertTrue(all(i.state.value == "FRESH" for i in k.ions.values()))

    def test_readout_zone_holds_a_wave_of_8(self):
        k = Kernel(profile=SOL)
        k.boot()
        pid = k.spawn(job())
        for i in range(1, 9):
            k.shuttle(pid, f"ion-{i}", Zone.READOUT)
        with self.assertRaises(KernelError):
            k.shuttle(pid, "ion-9", Zone.READOUT)

    def test_h2_readout_still_one_slot(self):
        k = Kernel(profile=H2_1)
        k.boot()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.READOUT)
        with self.assertRaises(KernelError):
            k.shuttle(pid, "ion-2", Zone.READOUT)

    def test_memory_full_at_profile_size(self):
        k = Kernel(profile=SOL)
        k.boot()
        self.assertEqual(k._zone_occupancy(Zone.MEMORY), 192)


class TestParallelReadoutWaves(unittest.TestCase):
    def test_eight_ions_read_in_one_wave(self):
        k = Kernel(profile=SOL)
        k.boot()
        pid = k.spawn(job())
        for i in range(1, 9):
            k.shuttle(pid, f"ion-{i}", Zone.READOUT)
        certs = [k.measure(pid, f"ion-{i}") for i in range(1, 9)]
        clock_delta_ms = k.device_time_s * 1000.0
        first_arrival_ms = SOL.shuttle_time_us / 1000.0
        self.assertAlmostEqual(
            clock_delta_ms, first_arrival_ms + SOL.readout_time_ms, places=6,
        )
        self.assertEqual(len({c.device_time_s for c in certs}), 1)

    def test_second_wave_pays_a_second_readout(self):
        k = Kernel(profile=SOL)
        k.boot()
        pid = k.spawn(job())
        for i in range(1, 9):
            k.shuttle(pid, f"ion-{i}", Zone.READOUT)
        for i in range(1, 9):
            k.measure(pid, f"ion-{i}")
            k.shuttle(pid, f"ion-{i}", Zone.MEMORY)
        for i in range(9, 17):
            k.shuttle(pid, f"ion-{i}", Zone.READOUT)
        for i in range(9, 17):
            k.measure(pid, f"ion-{i}")
        shuttles_ms = 24 * SOL.shuttle_time_us / 1000.0
        wave_ms = SOL.readout_time_ms - 7 * SOL.shuttle_time_us / 1000.0
        self.assertAlmostEqual(
            k.device_time_s * 1000.0, shuttles_ms + 2 * wave_ms, places=6,
        )

    def test_h2_readout_bills_full_time_per_ion(self):
        k = Kernel(profile=H2_1)
        k.boot()
        pid = k.spawn(job())
        k.shuttle(pid, "ion-1", Zone.READOUT)
        k.measure(pid, "ion-1")
        self.assertAlmostEqual(
            k.device_time_s * 1000.0,
            H2_1.shuttle_time_us / 1000.0 + H2_1.readout_time_ms,
            places=6,
        )


class TestSolClock(unittest.TestCase):
    def test_gates_are_half_of_h2(self):
        slow = Kernel(profile=H2_1); slow.boot()
        fast = Kernel(profile=SOL); fast.boot()
        for k in (slow, fast):
            pid = k.spawn(job())
            k.shuttle(pid, "ion-1", Zone.GATE)
            k.shuttle(pid, "ion-2", Zone.GATE)
            k.rot1(pid, "ion-1")
            k.gate(pid, "ion-1", "ion-2")
        self.assertAlmostEqual(fast.device_time_s * 2, slow.device_time_s, places=9)

    def test_ghz_shot_time_matches_wave_model(self):
        self.assertAlmostEqual(
            H2_1.ghz_shot_time_s(6),
            (2 * 50.0 + 5 * 250.0 + 6 * 10100.0) / 1_000_000.0,
            places=12,
        )
        self.assertAlmostEqual(
            SOL.ghz_shot_time_s(192),
            (2 * 25.0 + 191 * 125.0 + 24 * 10050.0) / 1_000_000.0,
            places=12,
        )

    def test_sol_heartbeat_runs_192_ions(self):
        hb = Heartbeat(profile=SOL, n_ions=SOL.n_ions)
        result = hb.run()
        self.assertTrue(result.passed)
        self.assertEqual(len(result.lead_bits), 256)
        expected = SOL.ghz_shot_time_s(192) * 256
        self.assertAlmostEqual(result.device_time_s, expected, places=9)

    def test_motion_budget_still_kills_on_sol(self):
        k = Kernel(profile=SOL)
        k.boot()
        poor = ProcessJob(
            name="broke", zones=("memory", "gate"),
            declared_motion_us=200.0, motion_budget_us=200.0,
        )
        pid = k.spawn(poor)
        from qccd_os.kernel import BudgetExhausted
        with self.assertRaises(BudgetExhausted):
            for _ in range(10):
                k.shuttle(pid, "ion-1", Zone.GATE)
                k.shuttle(pid, "ion-1", Zone.MEMORY)
        self.assertFalse(k.processes[pid].alive)
        self.assertEqual(k.faults.counts().get(
            f"pid {pid} (broke) exceeded motion budget: killed"), 1)


class TestThresholdScaling(unittest.TestCase):
    def test_threshold_widens_with_register_size(self):
        from qccd_os.heartbeat import disagreement_threshold
        one = disagreement_threshold(SOL, 1)
        six = disagreement_threshold(SOL, 5)
        full = disagreement_threshold(SOL, SOL.n_ions - 1)
        self.assertGreater(six, one)
        self.assertGreater(full, six)
        p = 2 * SOL.spam_error * (1 - SOL.spam_error)
        sigma = (p * (1 - p) / 256) ** 0.5
        self.assertLess(abs(one - (p + 6 * sigma)) / (p + 6 * sigma), 0.02)

    def test_full_register_heartbeat_survives_its_own_alarm(self):
        hb = Heartbeat(profile=SOL, n_ions=SOL.n_ions)
        for _ in range(3):
            self.assertTrue(hb.run().passed)


class TestProfileHonesty(unittest.TestCase):
    def test_profiles_name_their_provenance(self):
        self.assertIn("modeled", H2_1.name)
        self.assertIn("announced targets", SOL.name)
        self.assertIn("2D grid", SOL.name)

    def test_bad_profile_refused(self):
        with self.assertRaises(ValueError):
            DeviceProfile(name="junk", gate_time_us=0.0)
        with self.assertRaises(ValueError):
            DeviceProfile(name="junk", n_ions=1)
        with self.assertRaises(ValueError):
            DeviceProfile(name="junk", readout_slots=0)


if __name__ == "__main__":
    unittest.main()
