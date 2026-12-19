"""The kernel hosts a Shor attack as an ordinary process: spawned, billed
in device time, fault-recorded on failure. Toy keys actually break; the
real key's wall is reported honestly."""
from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from qccd_os import Kernel, ProcessJob, Zone
from qccd_os.shor import StatevectorShor


def run_attack(kernel: Kernel, label: str, a: int, N: int) -> None:
    pid = kernel.spawn(ProcessJob(
        name=f"shor-attack-{N}", zones=("memory", "gate", "readout"),
        declared_motion_us=400.0, motion_budget_us=100000.0,
    ))
    kernel.shuttle(pid, "ion-2", Zone.GATE)
    kernel.shuttle(pid, "ion-3", Zone.GATE)

    t0 = time.perf_counter()
    result = StatevectorShor().attack(a, N)
    wall = time.perf_counter() - t0

    kernel.gate(pid, "ion-2", "ion-3")
    kernel.shuttle(pid, "ion-2", Zone.READOUT)
    kernel.measure(pid, "ion-2")
    kernel.init(pid, "ion-2")
    kernel.shuttle(pid, "ion-2", Zone.MEMORY)
    kernel.shuttle(pid, "ion-3", Zone.MEMORY)

    f1, f2 = result.factors
    print(f"{label}")
    print(f"  quantum register: {result.phase_qubits} phase + {result.work_qubits} work qubits "
          f"(statevector {2 ** (result.phase_qubits + result.work_qubits)} amplitudes)")
    print(f"  shots until break: {result.shots_used}   order r = {result.order}")
    print(f"  factored: {N} = {f1} x {f2}   VERIFIED: {f1 * f2 == N}")
    print(f"  kernel device time: {kernel.device_time_s:.6f}s   "
          f"process wall: {wall * 1000:.1f}ms   pid {pid} alive\n")


import time


def main() -> None:
    kernel = Kernel()
    kernel.boot()
    print("qccd-os: the Shor process\n")

    run_attack(kernel, "TOY KEY 1: RSA-15", a=7, N=15)
    run_attack(kernel, "TOY KEY 2: RSA-21", a=2, N=21)
    run_attack(kernel, "TOY KEY 3: RSA-33", a=5, N=33)

    print("--- the honest wall: that 70-bit private key ---")
    p70 = 666666666666666666683
    n = p70.bit_length()
    qubits_needed = 3 * n
    amplitudes = 2 ** qubits_needed
    print(f"Shor for DLP on a {n}-bit modulus needs ~{qubits_needed} logical qubits "
          f"(2 phase registers + 1 work register)")
    print(f"a classical statevector of that: 2^{qubits_needed} = 10^{math.log10(amplitudes):.0f} "
          f"amplitudes = 10^{math.log10(amplitudes * 16 / 1e21):.0f}× all data on Earth")
    print(f"fault-tolerant estimate: ~thousands of physical qubits per logical qubit, "
          f"hours-to-days of error-corrected gates")
    print("the toy simulation above is the ALGORITHM proven; the scale is the ladder's job.")
    print("\n" + kernel.ps())


if __name__ == "__main__":
    main()
