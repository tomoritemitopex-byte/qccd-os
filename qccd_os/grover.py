"""Grover's algorithm as a real statevector simulation, hosted by the OS.

Genuine amplitude amplification: uniform superposition, oracle phase
flip, diffusion operator, measurement. Oracle calls are counted - the
whole point of Grover is that it needs ~sqrt(N) of them instead of N.

Honesty rule: toy-scale simulation, labeled as such, with the honest
accounting of what Grover can and cannot speed up.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass


@dataclass
class GroverResult:
    qubits: int
    search_space: int
    target: int
    iterations: int
    oracle_calls: int
    success_probability: float
    measured: int
    found: bool


class StatevectorGrover:
    """n-qubit search over 2^n items, one marked item, amplitude-level
    honest evolution."""

    def __init__(self, rng_seed: int = 666) -> None:
        self.rng = random.Random(rng_seed)

    def run(self, n: int, target: int | None = None, shots: int = 1) -> GroverResult:
        N = 1 << n
        if target is None:
            target = self.rng.randrange(N)
        theta = math.asin(1.0 / math.sqrt(N))
        iterations = max(1, round(math.pi / (4 * theta) - 0.5))

        state = [1.0 / math.sqrt(N)] * N
        for _ in range(iterations):
            state = self._oracle(state, target)
            state = self._diffusion(state)

        probs = [a * a for a in state]
        measured = self.rng.choices(range(N), weights=probs)[0]
        success = sum(p for i, p in enumerate(probs) if i == target)
        return GroverResult(
            qubits=n,
            search_space=N,
            target=target,
            iterations=iterations,
            oracle_calls=iterations,
            success_probability=success,
            measured=measured,
            found=measured == target,
        )

    @staticmethod
    def _oracle(state: list[float], target: int) -> list[float]:
        """Phase flip on the marked item: |t> -> -|t>."""
        state = list(state)
        state[target] = -state[target]
        return state

    @staticmethod
    def _diffusion(state: list[float]) -> list[float]:
        """Inversion about the mean: 2|s><s| - I."""
        mean = sum(state) / len(state)
        return [2.0 * mean - a for a in state]


def classical_queries(N: int) -> int:
    """Worst-case classical search: N; average: N/2."""
    return N
