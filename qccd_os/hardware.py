"""Hardware model: zones, ions, the device clock, honesty flags.

Declared constants, H2-1-class figures. The hardware is a model with
honesty flags — it never claims a real ion did anything.
"""
from __future__ import annotations

import hashlib
import math
import os
from dataclasses import dataclass, field
from enum import Enum

N_IONS = 6


class Zone(str, Enum):
    MEMORY = "memory"
    GATE = "gate"
    READOUT = "readout"


GATE_SLOTS = 2
READOUT_SLOTS = 1


@dataclass(frozen=True)
class DeviceProfile:
    """Declared device figures, with honesty about their provenance.

    n_ions / gate_slots / readout_slots are topology: how many ions the
    trap holds and how many ions a zone takes at once. A grid machine
    reads several ions in the same readout wave; a racetrack reads one.
    """

    name: str
    gate_time_us: float = 50.0
    shuttle_time_us: float = 100.0
    readout_time_ms: float = 10.0
    spam_error: float = 0.0006
    coherence_budget_s: float = 60.0
    n_ions: int = N_IONS
    gate_slots: int = GATE_SLOTS
    readout_slots: int = READOUT_SLOTS

    def __post_init__(self) -> None:
        if min(self.gate_time_us, self.shuttle_time_us, self.readout_time_ms) <= 0:
            raise ValueError("device times must be positive")
        if not 0.0 <= self.spam_error <= 1.0:
            raise ValueError("spam_error must be in [0, 1]")
        if self.n_ions < 2:
            raise ValueError("a trap holds at least two ions")
        if min(self.gate_slots, self.readout_slots) < 1:
            raise ValueError("zone slots must be at least one")

    def ghz_shot_time_s(self, k: int) -> float:
        prep = 2 * self.gate_time_us
        entangle = (k - 1) * (2 * self.shuttle_time_us + self.gate_time_us)
        waves = math.ceil(k / self.readout_slots)
        readout = waves * (self.shuttle_time_us + self.readout_time_ms * 1000.0)
        return (prep + entangle + readout) / 1_000_000.0


H2_1 = DeviceProfile(name="H2-1 (modeled, racetrack)")

# Announced targets, second half of 2027, machine does not exist yet:
# 192 physical qubits on a 2D grid, ~100 logical, 2Q gate error < 2e-4,
# ~2x the speed of Helios, ~100 junctions, circuits to 10,000 operations.
# Gate/shuttle times below are the announced "2x faster" applied to the
# H2-1 model. Readout wave width (8) and SPAM (kept at 6e-4) are
# assumptions, not announcements.
SOL = DeviceProfile(
    name="Sol (announced targets, 2D grid)",
    gate_time_us=25.0,
    shuttle_time_us=50.0,
    readout_time_ms=10.0,
    spam_error=0.0006,
    coherence_budget_s=60.0,
    n_ions=192,
    gate_slots=2,
    readout_slots=8,
)


class IonState(str, Enum):
    FRESH = "FRESH"
    STALE = "STALE"
    CONSUMED = "CONSUMED"


@dataclass
class Ion:
    ion_id: str
    zone: Zone = Zone.MEMORY
    state: IonState = IonState.FRESH
    since: float = 0.0
    owner: str | None = None

    def age(self, now: float) -> float:
        return now - self.since


@dataclass(frozen=True)
class Certificate:
    """proof-of-read shape: minted at measurement, never forged after."""

    ion_id: str
    outcome: int
    device_time_s: float
    commitment: str
    signature: str = "UNATTESTED"

    def digest(self) -> str:
        h = hashlib.sha256()
        h.update(self.ion_id.encode())
        h.update(str(self.outcome).encode())
        h.update(f"{self.device_time_s:.6f}".encode())
        h.update(self.commitment.encode())
        return h.hexdigest()


def new_commitment(ion_id: str, serial: int) -> str:
    salt = os.urandom(16)
    h = hashlib.sha256()
    h.update(ion_id.encode())
    h.update(salt)
    h.update(str(serial).encode())
    return h.hexdigest()[:32]
