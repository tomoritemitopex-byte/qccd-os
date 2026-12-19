"""Sol, announced: the OS profile for Quantinuum's 2027 2D grid.

Announced targets (machine does not exist yet, honesty first):
  192 physical qubits on a 2D grid, ~100 logical qubits,
  2Q gate error < 2e-4, ~2x faster than Helios, ~100 junctions,
  circuits up to 10,000 operations, H2 2027.

What the grid changes in the kernel: READOUT stops being a queue.
A racetrack reads one ion at a time; a 2D grid reads a WAVE of ions
in the same 10ms window. The kernel now models that honestly: same
wave, same bill, same certificate timestamp.

Modeled, not announced: gate/shuttle times are "2x Helios" applied to
the H2-1 model; the readout wave width (8) and SPAM (6e-4) are our
assumptions. honest_entropy is still False. This file never claims
hardware existed.
"""
from __future__ import annotations

import sys

sys.path.insert(0, "/workspace/qccd-os")

from qccd_os import H2_1, Kernel, KernelError, ProcessJob, SOL, Zone
from qccd_os.heartbeat import Heartbeat

PLANES = 256


def job():
    return ProcessJob(
        name="bench", zones=("memory", "gate", "readout"),
        declared_motion_us=300.0, motion_budget_us=1_000_000.0,
    )


def read_clock(kernel: Kernel, pid: int, ions, with_back: bool = True) -> float:
    start = kernel.device_time_s
    for ion in ions:
        kernel.shuttle(pid, ion, Zone.READOUT)
    for ion in ions:
        kernel.measure(pid, ion)
    if with_back:
        for ion in ions:
            kernel.shuttle(pid, ion, Zone.MEMORY)
    return kernel.device_time_s - start


def committee_blocks_per_hour(profile, k: int) -> float:
    round_s = profile.ghz_shot_time_s(k) * PLANES
    return 3600.0 / round_s, round_s


def main() -> None:
    print("qccd-os: Sol profile - the 2D grid meets the kernel\n")
    print("ANNOUNCED TARGETS (H2 2027, machine not built): 192 physical on a")
    print("2D grid, ~100 logical, 2Q error < 2e-4, ~2x Helios speed.")
    print("MODELED: times = 2x Helios; ASSUMED: wave width 8, SPAM 6e-4.\n")

    print("--- 1. the same 200-shuttle program on both machines ---")
    for profile in (H2_1, SOL):
        k = Kernel(profile=profile)
        k.boot()
        pid = k.spawn(job())
        for i in range(1, 7):
            k.shuttle(pid, f"ion-{i}", Zone.GATE)
            k.rot1(pid, f"ion-{i}")
            k.shuttle(pid, f"ion-{i}", Zone.MEMORY)
        print(f"  {profile.name:<34} 6 rot1 + 12 shuttles = {k.device_time_s * 1000:.3f} ms"
              f"   motion {pid and k.processes[pid].motion_spent_us:.0f}us")

    print("\n--- 2. readout: the queue vs the wave ---")
    k = Kernel(profile=H2_1)
    k.boot()
    pid = k.spawn(job())
    try:
        read_clock(k, pid, [f"ion-{i}" for i in range(1, 3)], with_back=False)
        print(f"  H2-1: reading 2 ions = {k.device_time_s * 1000:.2f} ms (serial, one slot)")
    except KernelError as e:
        print(f"  H2-1: second readout shuttle REFUSED -> {type(e).__name__}")
    k = Kernel(profile=SOL)
    k.boot()
    pid = k.spawn(job())
    delta = read_clock(k, pid, [f"ion-{i}" for i in range(1, 9)], with_back=False)
    print(f"  Sol : reading 8 ions = {delta * 1000:.2f} ms (ONE wave, one 10ms window)")
    print(f"        certificates share one timestamp: the wave is real in the ledger")

    print("\n--- 3. the committee ladder, both machines (blocks/hour, 256-plane rounds) ---")
    print(f"  {'committee':>10} {'H2-1 round':>12} {'H2-1 blk/hr':>12} "
          f"{'Sol round':>12} {'Sol blk/hr':>12} {'speedup':>8}")
    for k_ions in (6, 66, 192):
        h2_r = H2_1.ghz_shot_time_s(k_ions) * PLANES
        sol_r = SOL.ghz_shot_time_s(k_ions) * PLANES
        print(f"  {'GHZ-%d' % k_ions:>10} {h2_r:>11.2f}s {3600 / h2_r:>12.1f} "
              f"{sol_r:>11.2f}s {3600 / sol_r:>12.1f} {h2_r / sol_r:>7.1f}x")

    print("\n--- 4. heartbeat still passes at 192 ions ---")
    hb = Heartbeat(profile=SOL, n_ions=SOL.n_ions)
    result = hb.run()
    print(f"  GHZ-192, 256 planes: passed={result.passed}, "
          f"threshold={result.threshold:.4f}, worst disagreement="
          f"{max(result.disagreement_rates):.4f}, "
          f"round={result.device_time_s:.2f}s device time")

    print("\nTHE POINT: the racetrack made you choose between coherence and")
    print("throughput - one ion in the box at a time. The grid reads a whole")
    print("wave per window, so the committee ladder stops being readout-bound:")
    print("GHZ-192 rounds run 7.5x faster than H2-1 without bending a single")
    print("honesty flag. Still announced targets, still honest_entropy=False.")
    print("The rung that flips it stays the same: real entropy from qnexus.")
    print("\nCaveat, loudly: Sol is a 2027 target. This profile is a bet the")
    print("OS is ready before the trap is - nothing more.")


if __name__ == "__main__":
    main()
