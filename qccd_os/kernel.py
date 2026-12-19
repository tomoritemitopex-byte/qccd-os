"""The kernel: owns the ions, the zones, the clock, the fees, the faults.

Syscalls are eager: each one advances the device clock by its physics
cost and enforces its rules. Nothing is virtual; there is no swap space;
a fault is permanent public record.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from .hardware import (
    Certificate,
    DeviceProfile,
    H2_1,
    Ion,
    IonState,
    Zone,
    new_commitment,
)
from .heartbeat import Heartbeat, HonestDisagreement, RoundResult

MOTION_MIN_PER_DISTINCT_ZONE_US = 100.0


class KernelError(RuntimeError):
    pass


class UnknownIon(KernelError):
    pass


class StaleState(KernelError):
    pass


class ZoneFull(KernelError):
    pass


class ZoneViolation(KernelError):
    pass


class BudgetExhausted(KernelError):
    pass


class DoubleRead(KernelError):
    pass


@dataclass
class FaultLedger:
    """Device faults: permanent public record. No rollback, no muting."""

    entries: List[Tuple[float, str]] = field(default_factory=list)

    def record(self, device_time_s: float, reason: str) -> None:
        if not reason:
            raise KernelError("a fault must be named")
        self.entries.append((device_time_s, reason))

    def counts(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for _, reason in self.entries:
            counts[reason] = counts.get(reason, 0) + 1
        return counts


@dataclass
class ProcessJob:
    """What a process declares on arrival: zones it touches, motion it
    needs, motion it has paid for. The kernel refuses naked lies."""

    name: str
    zones: Tuple[str, ...]
    declared_motion_us: float
    motion_budget_us: float

    def __post_init__(self) -> None:
        if not self.name:
            raise KernelError("anonymous process")
        known = {z.value for z in Zone}
        for zone in self.zones:
            if zone not in known:
                raise KernelError(f"unknown zone {zone!r}: job touches hardware the trap does not have")
        distinct = len(set(self.zones))
        minimum = distinct * MOTION_MIN_PER_DISTINCT_ZONE_US
        if self.declared_motion_us < minimum:
            raise KernelError(
                f"declared motion {self.declared_motion_us:.0f}us below topology minimum "
                f"{minimum:.0f}us: naked lie, refused on arrival"
            )
        if self.motion_budget_us < self.declared_motion_us:
            raise KernelError("motion budget cannot be below declared motion")


@dataclass
class Process:
    pid: int
    job: ProcessJob
    motion_spent_us: float = 0.0
    device_time_spent_us: float = 0.0
    alive: bool = True
    ions: List[str] = field(default_factory=list)


@dataclass
class Kernel:
    profile: DeviceProfile = H2_1
    outcome_source: Optional[Callable[[str], int]] = None
    device_time_s: float = field(default=0.0, init=False)
    ions: Dict[str, Ion] = field(default_factory=dict, init=False)
    processes: Dict[int, Process] = field(default_factory=dict, init=False)
    faults: FaultLedger = field(default_factory=FaultLedger, init=False)
    heartbeat: Heartbeat = field(default_factory=Heartbeat, init=False)
    certificates: List[Certificate] = field(default_factory=list, init=False)
    _next_pid: int = field(default=1, init=False)
    _next_serial: int = field(default=0, init=False)
    honest_entropy: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        self.heartbeat = Heartbeat(profile=self.profile, n_ions=self.profile.n_ions)
        self._readout_wave: Dict[str, float] = {}
        self._readout_wave_start: Optional[float] = None

    def boot(self) -> None:
        """The profile's ions, parked in memory, FRESH, clock at zero."""
        self.ions = {
            f"ion-{i}": Ion(ion_id=f"ion-{i}", zone=Zone.MEMORY, since=0.0)
            for i in range(1, self.profile.n_ions + 1)
        }

    def _zone_occupancy(self, zone: Zone, exclude: Optional[str] = None) -> int:
        return sum(
            1 for ion in self.ions.values()
            if ion.zone is zone and ion.ion_id != exclude
        )

    def spawn(self, job: ProcessJob) -> int:
        pid = self._next_pid
        self._next_pid += 1
        self.processes[pid] = Process(pid=pid, job=job)
        return pid

    def _bill(self, pid: int, us: float, motion: bool = False) -> None:
        """Every syscall bills device time; only shuttles bill motion."""
        proc = self.processes.get(pid)
        if proc is None:
            raise KernelError(f"unknown pid {pid}")
        if not proc.alive:
            raise KernelError(f"pid {pid} was killed")
        proc.device_time_spent_us += us
        if motion:
            proc.motion_spent_us += us
            if proc.motion_spent_us > proc.job.motion_budget_us:
                proc.alive = False
                reason = f"pid {pid} ({proc.job.name}) exceeded motion budget: killed"
                self.faults.record(self.device_time_s, reason)
                raise BudgetExhausted(reason)

    def _usable(self, pid: int, ion_id: str, needed: Zone) -> Ion:
        ion = self.ions.get(ion_id)
        if ion is None:
            raise UnknownIon(f"unknown ion {ion_id}: the kernel does not invent ions")
        if ion.state is IonState.CONSUMED:
            raise DoubleRead(f"ion {ion_id} is CONSUMED: one read per preparation, init() before reuse")
        if ion.zone is not needed:
            raise ZoneViolation(
                f"ion {ion_id} is in {ion.zone.value}, syscall needs {needed.value}: shuttle first"
            )
        if ion.state is IonState.STALE:
            raise StaleState(
                f"ion {ion_id}: STALE_STATE - coherence budget exceeded, refresh required"
            )
        _ = pid
        return ion

    def shuttle(self, pid: int, ion_id: str, zone: Zone) -> None:
        ion = self.ions.get(ion_id)
        if ion is None:
            raise UnknownIon(f"unknown ion {ion_id}")
        if ion.zone is zone:
            raise ZoneViolation(f"ion {ion_id} is already in {zone.value}")
        capacity = {
            Zone.GATE: self.profile.gate_slots,
            Zone.READOUT: self.profile.readout_slots,
        }.get(zone)
        if capacity is not None and self._zone_occupancy(zone) >= capacity:
            raise ZoneFull(f"{zone.value} zone full ({capacity} slots): no swap space on a trap")
        if zone is Zone.MEMORY and self._zone_occupancy(Zone.MEMORY) >= len(self.ions):
            raise ZoneFull("memory zone full")
        self._bill(pid, self.profile.shuttle_time_us, motion=True)
        self.device_time_s += self.profile.shuttle_time_us / 1_000_000.0
        ion.zone = zone
        ion.since = self.device_time_s
        ion.state = IonState.FRESH
        if zone is Zone.READOUT:
            readout_s = self.profile.readout_time_ms / 1000.0
            wave_open = (
                self._readout_wave_start is not None
                and self.device_time_s < self._readout_wave_start + readout_s
            )
            if not wave_open:
                self._readout_wave_start = self.device_time_s
            self._readout_wave[ion_id] = self._readout_wave_start

    def rot1(self, pid: int, ion_id: str, gate: str = "X") -> None:
        """One-qubit operation (e.g. H or X): the ion alone in a gate zone."""
        ion = self._usable(pid, ion_id, Zone.GATE)
        _ = ion, gate
        self._bill(pid, self.profile.gate_time_us)
        self.device_time_s += self.profile.gate_time_us / 1_000_000.0

    def gate(self, pid: int, a: str, b: str) -> None:
        ion_a = self._usable(pid, a, Zone.GATE)
        ion_b = self._usable(pid, b, Zone.GATE)
        _ = pid, ion_a, ion_b
        self._bill(pid, self.profile.gate_time_us)
        self.device_time_s += self.profile.gate_time_us / 1_000_000.0

    def init(self, pid: int, ion_id: str) -> None:
        ion = self.ions.get(ion_id)
        if ion is None:
            raise UnknownIon(f"unknown ion {ion_id}")
        self._bill(pid, 2 * self.profile.gate_time_us)
        self.device_time_s += 2 * self.profile.gate_time_us / 1_000_000.0
        ion.state = IonState.FRESH
        ion.since = self.device_time_s

    def measure(self, pid: int, ion_id: str) -> Certificate:
        ion = self._usable(pid, ion_id, Zone.READOUT)
        if ion.state is IonState.CONSUMED:
            raise DoubleRead(f"ion {ion_id} already read: one read per preparation")
        wave_start = self._readout_wave.get(ion_id, self.device_time_s)
        wave_end = wave_start + self.profile.readout_time_ms / 1000.0
        bill_ms = max(0.0, (wave_end - self.device_time_s) * 1000.0)
        self._bill(pid, bill_ms)
        self.device_time_s += bill_ms / 1000.0
        ion.state = IonState.CONSUMED
        ion.since = self.device_time_s
        self._next_serial += 1
        if self.outcome_source is not None:
            raw = int(self.outcome_source(ion_id))
        else:
            raw = os.urandom(1)[0]
        cert = Certificate(
            ion_id=ion_id,
            outcome=raw & 1,
            device_time_s=self.device_time_s,
            commitment=new_commitment(ion_id, self._next_serial),
        )
        self.certificates.append(cert)
        return cert

    def freshness(self, ion_id: str) -> IonState:
        ion = self.ions.get(ion_id)
        if ion is None:
            raise UnknownIon(f"unknown ion {ion_id}")
        if ion.zone is Zone.MEMORY and ion.state is IonState.FRESH:
            if ion.age(self.device_time_s) > self.profile.coherence_budget_s:
                ion.state = IonState.STALE
        return ion.state

    def ghz_round(self) -> RoundResult:
        """The heartbeat: exclusive device use, all 6 ions, forced agreement."""
        result = self.heartbeat.run()
        self.device_time_s += result.device_time_s
        if not result.passed:
            worst = max(result.disagreement_rates)
            reason = f"heartbeat fault: disagreement {worst:.4f} > threshold {result.threshold:.4f}"
            self.faults.record(self.device_time_s, reason)
            raise HonestDisagreement(reason)
        return result

    def ps(self) -> str:
        lines = [
            f"device_time={self.device_time_s:.4f}s honest_entropy={self.honest_entropy}",
            f"{'ION':<8}{'ZONE':<9}{'STATE':<9}{'AGE(s)':>8}  OWNER",
        ]
        for ion_id in sorted(self.ions):
            ion = self.ions[ion_id]
            self.freshness(ion_id)
            lines.append(
                f"{ion_id:<8}{ion.zone.value:<9}{ion.state.value:<9}{ion.age(self.device_time_s):>8.2f}  {ion.owner or '-'}"
            )
        lines.append(f"faults: {self.faults.counts() or 'none'}")
        return "\n".join(lines)
