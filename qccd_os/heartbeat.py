"""The kernel heartbeat: a GHZ-6 round across all 6 ions.

Agreement is physics, never a vote (ghz-committee rung). Disagreement
beyond the SPAM-derived threshold is a counted fault.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from statistics import NormalDist
from typing import List, Tuple

from .hardware import DeviceProfile, H2_1, N_IONS

PLANES = 256
FAMILYWISE_ALPHA = 1e-9


class HeartbeatError(RuntimeError):
    pass


class HonestDisagreement(HeartbeatError):
    """The register disagreed beyond what SPAM error can explain."""


def disagreement_threshold(profile: DeviceProfile, n_followers: int = 1) -> float:
    """SPAM-derived disagreement limit, calibrated family-wise.

    A per-follower 6-sigma line does not survive scale: with m followers
    the LARGEST of m disagreement rates trips it far more often than any
    single one would (the multiple-comparisons trap). The threshold is
    widened so m simultaneous followers keep the same false-alarm rate
    as one: alpha split across the family.
    """
    p = 2 * profile.spam_error * (1 - profile.spam_error)
    sigma = (p * (1 - p) / PLANES) ** 0.5
    m = max(1, n_followers)
    z = NormalDist().inv_cdf(1 - FAMILYWISE_ALPHA / (2 * m))
    return max(0.005, p + z * sigma)


@dataclass
class RoundResult:
    lead_bits: List[int]
    follower_bits: List[List[int]]
    disagreement_rates: List[float]
    threshold: float
    device_time_s: float
    source_tag: str = "SIMULATION"

    @property
    def passed(self) -> bool:
        return all(r <= self.threshold for r in self.disagreement_rates)

    @property
    def outcome(self) -> Tuple[int, ...]:
        return tuple(self.lead_bits)


def spam_flip(bit: int, profile: DeviceProfile) -> int:
    uniform = int.from_bytes(os.urandom(4), "big") / 2**32
    return bit ^ 1 if uniform < profile.spam_error else bit


@dataclass
class Heartbeat:
    profile: DeviceProfile = H2_1
    n_ions: int = N_IONS
    honest_entropy: bool = field(default=False, init=False)

    def run(self) -> RoundResult:
        """One ideal GHZ round: 256 planes, every ion's bit correlated,
        then independent per-readout SPAM flips. SIMULATION — never claims
        hardware."""
        if self.n_ions < 2:
            raise HeartbeatError("a heartbeat needs at least two ions")
        threshold = disagreement_threshold(self.profile, self.n_ions - 1)
        lead_bits: List[int] = []
        follower_bits: List[List[int]] = [[] for _ in range(self.n_ions - 1)]
        for _ in range(PLANES):
            shared = os.urandom(1)[0] & 1
            lead = spam_flip(shared, self.profile)
            lead_bits.append(lead)
            for f in range(self.n_ions - 1):
                follower_bits[f].append(spam_flip(shared, self.profile))
        rates = [
            sum(1 for a, b in zip(lead_bits, fb) if a != b) / PLANES
            for fb in follower_bits
        ]
        device_time = self.profile.ghz_shot_time_s(self.n_ions) * PLANES
        return RoundResult(
            lead_bits=lead_bits,
            follower_bits=follower_bits,
            disagreement_rates=rates,
            threshold=threshold,
            device_time_s=device_time,
        )


@dataclass
class GhzRound:
    heartbeat: Heartbeat = field(default_factory=Heartbeat)

    def tick(self) -> RoundResult:
        return self.heartbeat.run()
