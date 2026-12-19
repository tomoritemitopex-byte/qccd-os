"""Shor's algorithm as a real statevector simulation, hosted by the kernel.

The quantum part is genuine: full statevector evolution of the phase and
work registers, modular exponentiation as a permutation, quantum Fourier
transform, projective measurement, classical continued fractions.

It is a TOY-SCALE quantum computer in software: enough qubits to prove
the algorithm, nowhere near enough to break real keys. The honesty rule
holds: simulation is labeled simulation, and the wall at real scale is
reported, not hand-waved.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from fractions import Fraction


@dataclass
class ShorResult:
    number: int
    base: int
    order: int
    factors: tuple[int, int]
    shots_used: int
    phase_qubits: int
    work_qubits: int


class StatevectorShor:
    """Order-finding |phase> x |work> statevector, then QFT, then
    measure. Amplitude-level honest for small registers."""

    def __init__(self, shots_seed: int = 666) -> None:
        self.rng = random.Random(shots_seed)

    def _evolve(self, a: int, N: int, m: int) -> list[complex]:
        """Full register evolution: uniform phase superposition, work in
        |1>, U: |x>|w> -> |x>|a^x w mod N> applied as amplitude
        redistribution (a permutation per x - exactly what the circuit
        does)."""
        M = 1 << m
        state = [[0.0 + 0j] * N for _ in range(M)]
        for x in range(M):
            state[x][1] = 1.0 + 0j
        for x in range(M):
            ax = pow(a, x, N)
            if ax == 1:
                continue
            row = state[x]
            new_row = [0.0 + 0j] * N
            for w in range(N):
                if row[w]:
                    new_row[(w * ax) % N] = row[w]
            state[x] = new_row
        flat = [state[x][w] for x in range(M) for w in range(N)]
        return flat, M, N

    def _qft_phase(self, flat: list[complex], M: int, N: int) -> list[complex]:
        """Quantum Fourier transform on the phase register only."""
        out = [0.0 + 0j] * (M * N)
        omega = math.e ** (2j * math.pi / M)
        for w in range(N):
            for s in range(M):
                acc = 0.0 + 0j
                for x in range(M):
                    amp = flat[x * N + w]
                    if amp:
                        acc += amp * omega ** ((s * x) % M)
                out[s * N + w] = acc / math.sqrt(M)
        return out

    def _measure_phase(self, flat: list[complex], M: int, N: int) -> int:
        probs = [0.0] * M
        for idx, amp in enumerate(flat):
            probs[idx // N] += abs(amp) ** 2
        return self.rng.choices(range(M), weights=probs)[0]

    @staticmethod
    def _order_from_phase(s: int, M: int, N: int, a: int) -> int | None:
        """Continued-fraction style recovery: find r < N with a^r = 1 (mod N)
        whose fraction s/M approximates k/r."""
        if s == 0:
            return None
        frac = Fraction(s, M)
        for q in range(1, N + 1):
            if abs(frac - Fraction(round(frac * q), q)) < 1.0 / (2 * M):
                if pow(a, q, N) == 1:
                    return q
        return None

    def attack(self, a: int, N: int, max_shots: int = 50) -> ShorResult:
        if math.gcd(a, N) != 1:
            d = math.gcd(a, N)
            raise ValueError(f"gcd({a},{N})={d} nontrivial: factored without quantum work")
        m = N.bit_length()
        n = N.bit_length()
        for shot in range(1, max_shots + 1):
            flat, M, _ = self._evolve(a, N, m)
            flat = self._qft_phase(flat, M, N)
            s = self._measure_phase(flat, M, N)
            r = self._order_from_phase(s, M, N, a)
            if r is None or r % 2 != 0:
                continue
            half = pow(a, r // 2, N)
            if half == N - 1:
                continue
            f1 = math.gcd(half - 1, N)
            f2 = math.gcd(half + 1, N)
            if 1 < f1 < N:
                return ShorResult(N, a, r, (f1, N // f1), shot, m, n)
            if 1 < f2 < N:
                return ShorResult(N, a, r, (f2, N // f2), shot, m, n)
        raise RuntimeError(f"order finding failed after {max_shots} shots")


def break_rsa_toy(N: int, a: int, shots_seed: int = 666) -> ShorResult:
    return StatevectorShor(shots_seed).attack(a, N)
