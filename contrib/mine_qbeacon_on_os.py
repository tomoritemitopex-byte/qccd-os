"""Mine qbeacon on the qccd-os kernel.

The kernel owns the 6 ions; every block's entropy is a GHZ-6 heartbeat
round executed as exclusive device use. The readout delay is the device
clock itself - wall time equals device time, which is the honest pace of
this machine.
"""
from __future__ import annotations

import sys
import time

sys.path.insert(0, "/workspace/github__tomoritemitopex-byte__qbeacon")

from qccd_os import Kernel, ProcessJob, Zone

try:
    from qbeacon.beacon import (
        Beacon,
        EmulatedPrepared,
        OUTCOME_BYTES,
        Preparation,
        commitment_of,
    )
    from qbeacon.chain import Chain
except ImportError as exc:
    raise SystemExit(f"qbeacon unavailable: {exc}")


class OSBeacon(Beacon):
    """qbeacon backend backed by the qccd-os kernel's GHZ-6 heartbeat.

    honest_entropy stays False: the heartbeat is SIMULATION inside the
    kernel. The readout delay is the device time the round actually cost.
    """

    name = "qccd-os"

    def __init__(self, kernel: Kernel) -> None:
        self.kernel = kernel
        self.honest_entropy = False
        self.last_delay = 0.0
        self.rounds = 0

    def prepare(self, salt: bytes, serial: int) -> EmulatedPrepared:
        result = self.kernel.ghz_round()
        self.rounds += 1
        self.last_delay = result.device_time_s
        bits = result.lead_bits
        outcome = bytes(
            int("".join(str(b) for b in bits[base : base + 8]), 2)
            for base in range(0, OUTCOME_BYTES * 8, 8)
        )
        return EmulatedPrepared(
            Preparation(salt, serial, commitment_of(salt, serial), self.name),
            outcome,
            self.last_delay,
        )

    def readout_delay_seconds(self) -> float:
        return self.last_delay


def main() -> None:
    kernel = Kernel()
    kernel.boot()

    pid = kernel.spawn(ProcessJob(
        name="chain-tender", zones=("memory",),
        declared_motion_us=100.0, motion_budget_us=1000.0,
    ))

    beacon = OSBeacon(kernel)
    print("booting qccd-os, wiring qbeacon to the GHZ-6 heartbeat…", flush=True)
    t0 = time.perf_counter()
    chain = Chain.genesis(beacon)
    print(f"genesis: device_time={kernel.device_time_s:.2f}s "
          f"honest_entropy={chain.honest_entropy}", flush=True)

    WALL_BUDGET = 440.0
    mined = 0
    failures = 0
    while time.perf_counter() - t0 < WALL_BUDGET:
        t_block = time.perf_counter()
        try:
            block = chain.mine_block(beacon, "os-miner", [])
            mined += 1
            print(f"block {block.height:>3} mined  wall={time.perf_counter() - t0:6.1f}s  "
                  f"device={kernel.device_time_s:7.2f}s  "
                  f"delay={beacon.last_delay:.2f}s", flush=True)
        except Exception as exc:
            failures += 1
            kernel.faults.record(kernel.device_time_s, f"mining fault: {exc}")
            print(f"fault recorded: {exc}", flush=True)
            break

    _ = pid, Zone.MEMORY
    problems = chain.verify()
    dt = time.perf_counter() - t0
    print("\n--- qbeacon on qccd-os: the run ---", flush=True)
    print(f"beacon blocks mined:  {mined}")
    print(f"faults:               {failures}")
    print(f"chain verify:         {problems or 'honest'}")
    print(f"wall time:            {dt:.1f}s")
    print(f"kernel device clock:  {kernel.device_time_s:.1f}s")
    print(f"pace:                 {3600 / (dt / max(1, mined + failures)):.0f} blocks/hour")
    print(f"heartbeat rounds:     {beacon.rounds} (genesis + one per block)")
    print(f"process fees:         chain-tender billed 0us (heartbeat is kernel-owned)")
    print(f"kernel faults:        {kernel.faults.counts() or 'none'}")


if __name__ == "__main__":
    main()
