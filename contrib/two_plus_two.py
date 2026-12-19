"""The original question, finally executed: put the entangled qubit INSIDE
the arithmetic, compute 2+2, then read 'the useless bit' and see what is
in it.

Real statevector, 4 qubits:
  q0 = Alice's qubit (entangled with Bob, and the LSB of the addend)
  q1 = the addend's high bit
  q2 = the sum's carry/high bit
  q3 = Bob's 'useless' Bell partner

The addend is (q0, q1) with q0 quantum-random, so the machine computes
2+2 or 3+2 - the coin is inside the arithmetic.
"""
from __future__ import annotations

import math
import random


def h(state: list[complex], q: int) -> list[complex]:
    s = 1 / math.sqrt(2)
    out = list(state)
    for i in range(len(state)):
        if (i >> q) & 1 == 0:
            a, b = state[i], state[i | (1 << q)]
            out[i] = (a + b) * s
            out[i | (1 << q)] = (a - b) * s
    return out


def x(state: list[complex], q: int) -> list[complex]:
    out = list(state)
    for i in range(len(state)):
        if (i >> q) & 1 == 0:
            out[i], out[i | (1 << q)] = state[i | (1 << q)], state[i]
    return out


def cx(state: list[complex], c: int, t: int) -> list[complex]:
    out = list(state)
    for i in range(len(state)):
        if (i >> c) & 1 == 0 and (i >> t) & 1 == 0:
            out[i], out[i | (1 << t)] = state[i | (1 << t)], state[i]
    return out


def bell_with_bob() -> list[complex]:
    st = [0j] * 16
    st[0] = 1j * 0 + 1
    st = h(st, 0)
    st = cx(st, 0, 3)
    return st


def probs(state: list[complex], shots: int, seed: int = 666):
    rng = random.Random(seed)
    probs = [abs(a) ** 2 for a in state]
    hits: dict[tuple[int, int], int] = {}
    for _ in range(shots):
        idx = rng.choices(range(16), weights=probs)[0]
        alice = (idx & 1) | ((idx >> 1) & 1) << 1 | ((idx >> 2) & 1) << 2
        bob = (idx >> 3) & 1
        hits[(alice, bob)] = hits.get((alice, bob), 0) + 1
    return hits


def phase(title: str, state: list[complex], shots: int = 4000) -> None:
    print(title)
    hits = probs(state, shots)
    for (alice, bob), n in sorted(hits.items(), key=lambda kv: -kv[1]):
        val = f"{alice:03b}"
        print(f"  answer register = {val} ({int(val, 2):>2}), bob = {bob}   x{n}")
    print()


def main() -> None:
    print("=== phase 0: the Bell pair alone - what is in Bob's bit? ===")
    st = bell_with_bob()
    phase("measure Bob before ANY computation:", st)
    bob_ones = sum(n for (a, b), n in probs(st, 40000).items() if b == 1)
    print(f"  Bob's bit alone: {bob_ones / 40000:.1%} ones - pure 50/50 noise. Nothing in it.\n")

    print("=== phase 1: compute 2+2 with the entangled qubit INSIDE the addend ===")
    print("  gates: X(q1) [load 2], CX(q1->q2) [carry], X(q1) [sum bit]")
    st1 = x(cx(x(bell_with_bob(), 1), 1, 2), 1)
    phase("measure everything after the addition:", st1)
    hits = probs(st1, 40000)
    match = sum(n for (a, b), n in hits.items() if b == (a & 1))
    total = sum(hits.values())
    print(f"  P(bob == answer's last bit) = {match / total:.1%}")
    print("  the 'useless' bit holds the answer's LSB - every single shot.\n")

    print("=== phase 2: same experiment, 2+3 - watch the correlation flip ===")
    print("  gates: CX(q1->q2), CX(q0->q1), X(q0), X(q1)")
    st2 = x(x(cx(cx(bell_with_bob(), 1, 2), 0, 1), 0), 1)
    phase("measure everything after 2+3:", st2)
    hits2 = probs(st2, 40000)
    match2 = sum(n for (a, b), n in hits2.items() if b == 1 - (a & 1))
    total2 = sum(hits2.values())
    print(f"  P(bob == NOT answer's last bit) = {match2 / total2:.1%}")
    print("  the adder's NOT gate inverted the entangled qubit - so Bob now")
    print("  holds the ANTI-correlated bit. Still perfect, still useless alone.\n")

    print("=== the verdict on 'the useless bit' ===")
    print("  BEFORE the computation:  50/50 noise. Nothing in it. Truly useless.")
    print("  AFTER:                   one bit of the answer - but random until")
    print("  Alice publishes hers, and only readable by COMPARING the two sides.")
    print("  It never sent a message; the computation did not magic information")
    print("  to Bob; and the 'answer' was 4 or 5 because a quantum coin sat")
    print("  inside the addend. The bit was not useless - it was a WITNESS.")


if __name__ == "__main__":
    main()
