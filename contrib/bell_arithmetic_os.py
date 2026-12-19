"""The original question, executed ON the OS.

The kernel runs every step as real syscalls: shuttles into the 2-slot
gate zone, rot1/gate ops billed in device time, measurements minting
certificates whose outcomes come from the entangled state itself (a
4-qubit statevector backend wired in as the kernel's outcome_source).

Registers (the OS's ions):
  ion-1 = q0: Alice's qubit - entangled with Bob AND the addend's LSB
  ion-2 = q1: addend high bit
  ion-3 = q2: sum carry bit
  ion-4 = q3: Bob's 'useless' Bell partner

Each shot is its own process, billed its own motion. The addend is
(q0, q1) with q0 quantum-random, so the machine computes 2+2 or 3+2 -
the coin is inside the arithmetic.
"""
from __future__ import annotations

import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qccd_os import Kernel, ProcessJob, Zone

SHOTS = 200
ION_TO_QUBIT = {"ion-1": 0, "ion-2": 1, "ion-3": 2, "ion-4": 3}


class BellBackend:
    """4-qubit statevector. This is what the ions are 'really' doing -
    the kernel bills it, this tracks it, measurements collapse it."""

    def __init__(self) -> None:
        self.rng = random.Random(666)
        self.reset()

    def reset(self) -> None:
        self.state = [0j] * 16
        self.state[0] = 1.0 + 0j

    def _apply_1(self, matrix, q: int) -> None:
        s = self.state
        for i in range(16):
            if (i >> q) & 1 == 0:
                a, b = s[i], s[i | (1 << q)]
                s[i] = matrix[0][0] * a + matrix[0][1] * b
                s[i | (1 << q)] = matrix[1][0] * a + matrix[1][1] * b

    def apply(self, op: str, *ion_ids: str) -> None:
        qs = [ION_TO_QUBIT[i] for i in ion_ids]
        if op == "H":
            s = 1 / math.sqrt(2)
            self._apply_1([[s, s], [s, -s]], qs[0])
        elif op == "X":
            self._apply_1([[0, 1], [1, 0]], qs[0])
        elif op == "CX":
            c, t = qs
            st = self.state
            for i in range(16):
                if (i >> c) & 1 and not (i >> t) & 1:
                    st[i], st[i | (1 << t)] = st[i | (1 << t)], st[i]

    def sample_and_collapse(self, ion_id: str) -> int:
        q = ION_TO_QUBIT[ion_id]
        p1 = sum(abs(a) ** 2 for i, a in enumerate(self.state) if (i >> q) & 1)
        bit = int(self.rng.random() < p1)
        norm = math.sqrt(max(p1, 1 - p1))
        self.state = [
            a if ((i >> q) & 1) == bit else 0j
            for i, a in enumerate(self.state)
        ]
        self.state = [a / norm for a in self.state]
        return bit


def job(name="bell-shot"):
    return ProcessJob(
        name=name, zones=("memory", "gate", "readout"),
        declared_motion_us=300.0, motion_budget_us=3000.0,
    )


def _read(kernel: Kernel, pid: int, ion: str) -> int:
    """Readout syscall: shuttle to the readout zone, measure (the outcome
    comes from the entangled state via outcome_source), re-init, return."""
    kernel.shuttle(pid, ion, Zone.READOUT)
    cert = kernel.measure(pid, ion)
    kernel.init(pid, ion)
    kernel.shuttle(pid, ion, Zone.MEMORY)
    return cert.outcome


def _cleanup(kernel: Kernel, pid: int) -> None:
    """Every shot leaves the trap as it found it: all ions back in memory."""
    for ion in ("ion-1", "ion-2", "ion-3", "ion-4"):
        if kernel.ions[ion].zone is not Zone.MEMORY:
            kernel.shuttle(pid, ion, Zone.MEMORY)


def run_shot(kernel: Kernel, backend: BellBackend, measure_bob_only: bool):
    """One shot through real syscalls. Returns (alice_register, bob)."""
    backend.reset()
    pid = kernel.spawn(job())

    kernel.shuttle(pid, "ion-1", Zone.GATE)
    kernel.shuttle(pid, "ion-4", Zone.GATE)
    kernel.rot1(pid, "ion-1", "H");      backend.apply("H", "ion-1")
    kernel.gate(pid, "ion-1", "ion-4");  backend.apply("CX", "ion-1", "ion-4")
    kernel.shuttle(pid, "ion-4", Zone.MEMORY)

    if measure_bob_only:
        bob = _read(kernel, pid, "ion-4")
        _cleanup(kernel, pid)
        return None, bob

    kernel.shuttle(pid, "ion-2", Zone.GATE)
    kernel.rot1(pid, "ion-2", "X");      backend.apply("X", "ion-2")
    kernel.shuttle(pid, "ion-1", Zone.MEMORY)
    kernel.shuttle(pid, "ion-3", Zone.GATE)
    kernel.gate(pid, "ion-2", "ion-3");  backend.apply("CX", "ion-2", "ion-3")
    kernel.rot1(pid, "ion-2", "X");      backend.apply("X", "ion-2")
    kernel.shuttle(pid, "ion-2", Zone.MEMORY)
    kernel.shuttle(pid, "ion-3", Zone.MEMORY)

    bits = {ion: _read(kernel, pid, ion) for ion in ("ion-1", "ion-2", "ion-3", "ion-4")}
    alice = bits["ion-1"] | (bits["ion-2"] << 1) | (bits["ion-3"] << 2)
    _cleanup(kernel, pid)
    return alice, bits["ion-4"]


def main() -> None:
    kernel = Kernel()
    kernel.boot()
    backend = BellBackend()
    kernel.outcome_source = backend.sample_and_collapse

    print("qccd-os: 2+2 with the entangled qubit inside the addend\n")

    print("PHASE 0 - Bob's bit BEFORE any computation (what's in it?):")
    bobs = [run_shot(kernel, backend, measure_bob_only=True)[1] for _ in range(SHOTS)]
    ones = sum(bobs) / SHOTS
    print(f"  {SHOTS} shots: Bob's bit = 1 in {ones:.1%} of shots - pure 50/50 noise.\n")

    print("PHASE 1 - compute 2+2 (or 3+2) with the entangled qubit in the addend:")
    results = [run_shot(kernel, backend, measure_bob_only=False) for _ in range(SHOTS)]
    hits: dict[tuple[int, int], int] = {}
    for alice, bob in results:
        hits[(alice, bob)] = hits.get((alice, bob), 0) + 1
    for (alice, bob), n in sorted(hits.items()):
        print(f"  answer = {alice:03b} ({alice:>2}), bob = {bob}   x{n}")
    match = sum(n for (a, b), n in hits.items() if b == (a & 1))
    total = sum(hits.values())
    fours = sum(n for (a, _), n in hits.items() if a == 4)
    fives = sum(n for (a, _), n in hits.items() if a == 5)
    print(f"\n  2+2=4 came up {fours} times, 3+2=5 came up {fives} times:")
    print("  the quantum coin inside the addend chose.")
    print(f"  P(bob == answer's last bit) = {match / total:.1%}")
    print("  the 'useless' bit held the answer's LSB on every single shot.")

    total_motion = sum(p.motion_spent_us for p in kernel.processes.values())
    print(f"\n--- the OS's bill for answering your question ---")
    print(f"processes spawned (one per shot): {len(kernel.processes)}")
    print(f"kernel device clock: {kernel.device_time_s:.4f}s")
    print(f"total motion billed: {total_motion:.0f}us ({total_motion / kernel.processes[1].job.motion_budget_us * 100:.0f}% of one process's budget)")
    print(f"certificates minted: {len(kernel.certificates)}, all UNATTESTED")
    print(f"kernel faults: {kernel.faults.counts() or 'none'}")


if __name__ == "__main__":
    main()
