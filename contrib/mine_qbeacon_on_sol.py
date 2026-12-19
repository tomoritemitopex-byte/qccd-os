"""Mine qbeacon on the qccd-os kernel running the Sol profile.

Same bridge as mine_qbeacon_on_os.py, different machine declaration:
the kernel declares Sol (announced targets: 192 physical qubits, 2D
grid, ~2x Helios). The machine does not exist until 2027 — every block
here is SIMULATION at Sol's modeled pace, honest_entropy=False, the
same rule as always.

The heartbeat committee defaults to 6 ions out of the 192: the grid's
promise is that a small committee beacons while the rest of the
register stays free for user work. --committee 192 runs the full
register instead.
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, "/workspace/github__tomoritemitopex-byte__qbeacon")

from qccd_os import Kernel, ProcessJob, SOL, Zone
from qccd_os.heartbeat import Heartbeat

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


class SolBeacon(Beacon):
    """qbeacon backend backed by the Sol-profile kernel's GHZ heartbeat.

    honest_entropy stays False twice over: the heartbeat is SIMULATION
    inside the kernel, and Sol itself is a 2027 target, not a machine.
    """

    name = "qccd-os-sol"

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
    committee = 6
    if "--committee" in sys.argv:
        committee = int(sys.argv[sys.argv.index("--committee") + 1])
    target_blocks = 27
    if "--blocks" in sys.argv:
        target_blocks = int(sys.argv[sys.argv.index("--blocks") + 1])

    kernel = Kernel(profile=SOL)
    kernel.boot()
    if committee != SOL.n_ions:
        kernel.heartbeat = Heartbeat(profile=SOL, n_ions=committee)

    pid = kernel.spawn(ProcessJob(
        name="chain-tender", zones=("memory",),
        declared_motion_us=100.0, motion_budget_us=1000.0,
    ))

    beacon = SolBeacon(kernel)
    print(f"booting qccd-os SOL profile ({SOL.name}), "
          f"GHZ-{committee} committee heartbeat…", flush=True)
    print("labels: SIMULATION on announced targets — machine not built, "
          "honest_entropy=False", flush=True)
    t0 = time.perf_counter()
    chain = Chain.genesis(beacon)
    print(f"genesis: device_time={kernel.device_time_s:.2f}s "
          f"honest_entropy={chain.honest_entropy}", flush=True)

    mined = 0
    failures = 0
    while mined + failures < target_blocks:
        t_block = time.perf_counter()
        try:
            block = chain.mine_block(beacon, "sol-miner", [])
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
    print("\n--- qbeacon on SOL profile: the run ---", flush=True)
    print(f"beacon blocks mined:  {mined}")
    print(f"faults:               {failures}")
    print(f"chain verify:         {problems or 'honest'}")
    print(f"wall time:            {dt:.1f}s")
    print(f"kernel device clock:  {kernel.device_time_s:.1f}s")
    print(f"pace:                 {3600 / (dt / max(1, mined + failures)):.0f} blocks/hour")
    print(f"heartbeat rounds:     {beacon.rounds} (genesis + one per block)")
    print(f"kernel faults:        {kernel.faults.counts() or 'none'}")
    print("provenance:           SIMULATION, Sol announced targets, honest_entropy=False")


if __name__ == "__main__":
    main()
