"""The usual OS configuration: all 6 ions, everyone working.

Three Bell pairs = three quantum coins:
  coin 0 lives in ion-1, witnessed by ion-4
  coin 1 lives in ion-2, witnessed by ion-5
  coin 2 lives in ion-3, witnessed by ion-6

The 3-bit addend (ion-1..3) is FULLY quantum: 0..7, each equally likely.
The witnesses are read MID-CIRCUIT, before the computation touches the
coins (mid-circuit measurement - the QCCD specialty), so each witness
holds the ORIGINAL coin. The computation then XORs the addend with 011
in place, and the coins are read last:
  witness-0 = NOT result bit 0   (computation X-ed that qubit)
  witness-1 = NOT result bit 1   (computation X-ed that qubit)
  witness-2 = result bit 2       (computation never touched that qubit)
"""
from __future__ import annotations

import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qccd_os import Kernel, ProcessJob, Zone

SHOTS = 200
ION_TO_QUBIT = {f"ion-{i}": i - 1 for i in range(1, 7)}
PAIRS = (("ion-1", "ion-4"), ("ion-2", "ion-5"), ("ion-3", "ion-6"))


class SixQubitBackend:
    def __init__(self) -> None:
        self.rng = random.Random(666)
        self.reset()

    def reset(self) -> None:
        self.state = [0j] * 64
        self.state[0] = 1.0 + 0j

    def _apply_1(self, matrix, q: int) -> None:
        s = self.state
        for i in range(64):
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
            for i in range(64):
                if (i >> c) & 1 and not (i >> t) & 1:
                    st[i], st[i | (1 << t)] = st[i | (1 << t)], st[i]

    def sample_and_collapse(self, ion_id: str) -> int:
        q = ION_TO_QUBIT[ion_id]
        p1 = sum(abs(a) ** 2 for i, a in enumerate(self.state) if (i >> q) & 1)
        bit = int(self.rng.random() < p1)
        norm = math.sqrt(max(p1, 1 - p1))
        self.state = [a if ((i >> q) & 1) == bit else 0j for i, a in enumerate(self.state)]
        self.state = [a / norm for a in self.state]
        return bit


def job():
    return ProcessJob(
        name="six-coin-shot", zones=("memory", "gate", "readout"),
        declared_motion_us=300.0, motion_budget_us=8000.0,
    )


def _read(kernel: Kernel, pid: int, ion: str) -> int:
    kernel.shuttle(pid, ion, Zone.READOUT)
    cert = kernel.measure(pid, ion)
    kernel.init(pid, ion)
    kernel.shuttle(pid, ion, Zone.MEMORY)
    return cert.outcome


def run_shot(kernel: Kernel, backend: SixQubitBackend):
    backend.reset()
    pid = kernel.spawn(job())
    for coin, witness in PAIRS:
        kernel.shuttle(pid, coin, Zone.GATE)
        kernel.shuttle(pid, witness, Zone.GATE)
        kernel.rot1(pid, coin, "H");   backend.apply("H", coin)
        kernel.gate(pid, coin, witness); backend.apply("CX", coin, witness)
        kernel.shuttle(pid, coin, Zone.MEMORY)
        kernel.shuttle(pid, witness, Zone.MEMORY)

    witness_bits = {w: _read(kernel, pid, w) for _, w in PAIRS}

    kernel.shuttle(pid, "ion-1", Zone.GATE)
    kernel.shuttle(pid, "ion-2", Zone.GATE)
    kernel.rot1(pid, "ion-1", "X"); backend.apply("X", "ion-1")
    kernel.rot1(pid, "ion-2", "X"); backend.apply("X", "ion-2")
    kernel.shuttle(pid, "ion-1", Zone.MEMORY)
    kernel.shuttle(pid, "ion-2", Zone.MEMORY)

    coin_bits = {c: _read(kernel, pid, c) for c, _ in PAIRS}
    result = coin_bits["ion-1"] | (coin_bits["ion-2"] << 1) | (coin_bits["ion-3"] << 2)
    witnesses = witness_bits["ion-4"] | (witness_bits["ion-5"] << 1) | (witness_bits["ion-6"] << 2)
    for ion in ("ion-1", "ion-2", "ion-3", "ion-4", "ion-5", "ion-6"):
        if kernel.ions[ion].zone is not Zone.MEMORY:
            kernel.shuttle(pid, ion, Zone.MEMORY)
    return result, witnesses


def main() -> None:
    kernel = Kernel()
    kernel.boot()
    backend = SixQubitBackend()
    kernel.outcome_source = backend.sample_and_collapse

    print("qccd-os: all 6 ions - three quantum coins, three witnesses\n")
    results = [run_shot(kernel, backend) for _ in range(SHOTS)]

    hits: dict[tuple[int, int], int] = {}
    for r, w in results:
        hits[(r, w)] = hits.get((r, w), 0) + 1
    print(f"{SHOTS} shots. The 3-bit addend was quantum: 8 possible numbers:")
    for (r, w), n in sorted(hits.items()):
        print(f"  addend = {w:03b} ({w:>2})  ->  result = {r:03b} ({r:>2})   "
              f"witness held the addend   x{n}")
    print(f"distinct results seen: {len(hits)} of 8 possible")

    ok0 = sum(1 for r, w in results if ((w >> 0) & 1) == (((r >> 0) & 1) ^ 1))
    ok1 = sum(1 for r, w in results if ((w >> 1) & 1) == (((r >> 1) & 1) ^ 1))
    ok2 = sum(1 for r, w in results if ((w >> 2) & 1) == ((r >> 2) & 1))
    print(f"\n  witness-0 == NOT result bit 0: {ok0}/{SHOTS}")
    print(f"  witness-1 == NOT result bit 1: {ok1}/{SHOTS}")
    print(f"  witness-2 == result bit 2:     {ok2}/{SHOTS}")

    total_motion = sum(p.motion_spent_us for p in kernel.processes.values())
    print(f"\n--- the OS's bill ---")
    print(f"processes: {len(kernel.processes)}   device clock: {kernel.device_time_s:.3f}s")
    print(f"motion billed: {total_motion:.0f}us   certificates: {len(kernel.certificates)} (UNATTESTED)")
    print(f"faults: {kernel.faults.counts() or 'none'}")
    print("\nTHE POINT: with 6 ions the witness is not a bit - it is a COMMITTEE.")
    print("Three coins born at readout, three witnesses read MID-CIRCUIT")
    print("holding the originals, and the computation's own gates decide")
    print("who agrees and who contradicts - without disturbing the coins it flips.")


if __name__ == "__main__":
    main()
