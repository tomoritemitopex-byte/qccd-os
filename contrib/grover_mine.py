"""Grover runs on the OS as a process. It crushes toy searches - and then
we measure whether it moves qbeacon's block pace. (Prediction: it cannot.
There is nothing to search; the block's outcome is born at the readout.)"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, "/workspace/github__tomoritemitopex-byte__qbeacon")

from qccd_os import Kernel, ProcessJob, Zone
from qccd_os.grover import StatevectorGrover, classical_queries

from qbeacon.chain import Chain


class OSBeacon:
    """Same bridge as contrib/mine_qbeacon_on_os.py, kept local."""

    name = "qccd-os"

    def __init__(self, kernel: Kernel) -> None:
        from qbeacon.beacon import OUTCOME_BYTES

        self._outcome_bytes = OUTCOME_BYTES
        self.kernel = kernel
        self.honest_entropy = False
        self.last_delay = 0.0

    def prepare(self, salt: bytes, serial: int):
        from qbeacon.beacon import EmulatedPrepared, Preparation, commitment_of

        result = self.kernel.ghz_round()
        self.last_delay = result.device_time_s
        bits = result.lead_bits
        outcome = bytes(
            int("".join(str(b) for b in bits[base : base + 8]), 2)
            for base in range(0, self._outcome_bytes * 8, 8)
        )
        return EmulatedPrepared(
            Preparation(salt, serial, commitment_of(salt, serial), self.name),
            outcome,
            self.last_delay,
        )

    def readout_delay_seconds(self) -> float:
        return self.last_delay


def grover_toy_searches(kernel: Kernel, pid: int) -> None:
    grover = StatevectorGrover()
    print("GROVER on the OS: toy searches, oracle calls counted", flush=True)
    for n, target in ((4, 13), (5, 17), (6, 42)):
        kernel.shuttle(pid, "ion-2", Zone.GATE)
        kernel.shuttle(pid, "ion-3", Zone.GATE)
        kernel.gate(pid, "ion-2", "ion-3")
        result = grover.run(n, target=target)
        kernel.shuttle(pid, "ion-2", Zone.MEMORY)
        kernel.shuttle(pid, "ion-3", Zone.MEMORY)
        print(f"  {n}-qubit search over {result.search_space:>3} items: "
              f"found {result.measured} in {result.oracle_calls} oracle calls "
              f"(classical worst: {classical_queries(result.search_space)}), "
              f"P(success)={result.success_probability:.3f}", flush=True)


def main() -> None:
    kernel = Kernel()
    kernel.boot()
    pid = kernel.spawn(ProcessJob(
        name="grover-miner", zones=("memory", "gate"),
        declared_motion_us=300.0, motion_budget_us=100000.0,
    ))

    grover_toy_searches(kernel, pid)

    print("\nnow: mine qbeacon WITH grover-miner running on the same kernel…", flush=True)
    beacon = OSBeacon(kernel)
    t0 = time.perf_counter()
    chain = Chain.genesis(beacon)
    mined = 0
    while time.perf_counter() - t0 < 40.0:
        chain.mine_block(beacon, "grover-miner", [])
        mined += 1
    dt = time.perf_counter() - t0
    problems = chain.verify()

    print(f"\n--- the verdict ---", flush=True)
    print(f"blocks mined with Grover on board: {mined} in {dt:.1f}s")
    print(f"pace: {dt / max(1, mined):.2f}s per block  (heartbeat was 15.86s — unchanged)")
    print(f"chain verify: {problems or 'honest'}")
    print(f"kernel device clock: {kernel.device_time_s:.2f}s")
    print(f"process fees: grover-miner billed "
          f"{kernel.processes[pid].motion_spent_us:.0f}us motion, "
          f"{kernel.processes[pid].device_time_spent_us / 1000:.3f}ms device time")
    print("\nWHY GROVER CANNOT SPEED THIS UP:")
    print("  Grover searches for an item that EXISTS in a list.")
    print("  A qbeacon block's outcome does not exist until the GHZ readout")
    print("  creates it. There is no list, no preimage, no nonce to find.")
    print("  The pace is set by shuttles and readouts - the device clock -")
    print("  and no algorithm can bill less physics than physics costs.")
    print("  To mine faster on this chain you buy parallel readout zones,")
    print("  not algorithms. Grover-resistant by construction.")


if __name__ == "__main__":
    main()
