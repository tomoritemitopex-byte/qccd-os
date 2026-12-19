"""Boot the machine, run two processes, take the heartbeat, kill a
budget cheat, print the ion table."""
from __future__ import annotations

from qccd_os import Kernel, KernelError, ProcessJob, Zone


def main() -> None:
    kernel = Kernel()
    kernel.boot()
    print("boot: 6 ions parked in memory, clock at zero\n")

    pid = kernel.spawn(ProcessJob(
        name="adder-job", zones=("memory", "gate", "readout"),
        declared_motion_us=400.0, motion_budget_us=1000.0,
    ))
    kernel.shuttle(pid, "ion-1", Zone.GATE)
    kernel.shuttle(pid, "ion-2", Zone.GATE)
    kernel.gate(pid, "ion-1", "ion-2")
    print(f"pid {pid} (adder-job): shuttle, shuttle, gate — device_time={kernel.device_time_s:.6f}s")

    kernel.shuttle(pid, "ion-1", Zone.READOUT)
    cert = kernel.measure(pid, "ion-1")
    print(f"pid {pid}: measured ion-1 -> outcome={cert.outcome} "
          f"commitment={cert.commitment[:12]}… signature={cert.signature}")
    print(f"ion-1 is now {kernel.freshness('ion-1').value}: one read per preparation\n")

    try:
        kernel.measure(pid, "ion-1")
    except KernelError as e:
        print(f"re-read refused: {e}")

    try:
        kernel.gate(pid, "ion-1", "ion-2")
    except KernelError as e:
        print(f"gate on consumed ion refused: {e}\n")

    kernel.init(pid, "ion-1")
    print(f"init ion-1 -> {kernel.freshness('ion-1').value}: earned back")

    try:
        kernel.shuttle(pid, "ion-2", Zone.READOUT)
    except KernelError as e:
        print(f"readout already busy: {e}\n")

    print("heartbeat (GHZ-6, exclusive device use)…")
    result = kernel.ghz_round()
    rates = ", ".join(f"{r:.4f}" for r in result.disagreement_rates)
    print(f"heartbeat PASSED: threshold {result.threshold:.4f}; rates [{rates}]")
    print(f"heartbeat cost: {result.device_time_s:.3f}s of device time "
          f"(readout-dominated)\n")

    cheat = kernel.spawn(ProcessJob(
        name="budget-cheat", zones=("memory", "gate"),
        declared_motion_us=200.0, motion_budget_us=200.0,
    ))
    try:
        for _ in range(5):
            kernel.shuttle(cheat, "ion-3", Zone.GATE)
            kernel.shuttle(cheat, "ion-3", Zone.MEMORY)
    except KernelError as e:
        print(f"budget cheat: {e}\n")

    print(kernel.ps())


if __name__ == "__main__":
    main()
