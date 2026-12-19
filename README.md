# qccd-os

A kernel for a 6-ion QCCD trap. Start of the "start with 6" rung.

An OS for this machine is not a metaphor. It is the classical thing an OS
always is — owning the hardware, admitting processes, scheduling the
device, billing usage, surviving faults — pointed at hardware whose
resources are ions, zones, shuttles, and readouts.

## What the kernel owns

- **6 ions**, parked in a **memory zone** (capacity 6)
- a **gate zone** (2 slots) for two-qubit work
- a **readout zone** (1 slot) — the slow, expensive truth
- a **device clock**: every syscall costs real physics time
  (H2-1-class figures: shuttle 100µs, gate 50µs, readout 10ms)
- a **fee ledger**: processes pay in device time, motion included
- a **fault ledger**: device faults are permanent public record

## The syscalls

| syscall | cost | rule |
|---------|------|------|
| `boot()` | — | 6 ions parked, FRESH, clock at zero |
| `spawn(job)` | — | job declares zones + motion; naked lies refused on arrival |
| `shuttle(pid, ion, zone)` | 100µs | resets the ion's coherence clock (conservatively) |
| `gate(pid, a, b)` | 50µs | both ions must be in the gate zone |
| `measure(pid, ion)` | 10ms | ion must be in the readout zone; one read per prep |
| `init(pid, ion)` | 100µs | re-prepare a consumed ion, FRESH again |
| `ghz_round()` | ~68ms | the kernel's heartbeat: GHZ-6, 6 readouts forced to agree |
| `ps()` | — | the ion table, zone occupancy, fees, faults |

## The rules the kernel enforces (no exceptions)

1. **Coherence is a deadline.** An ion parked past its budget is STALE;
   gates and reads on it are refused until it is re-read or re-inited.
2. **Motion is billed.** Every shuttle charges the owning process. A
   process that exceeds its declared budget is killed and the fault
   recorded.
3. **One read per preparation.** Measuring an ion consumes it. Re-reading
   is physically meaningless; the kernel refuses it.
4. **The heartbeat is physics.** `ghz_round()` forces 6 readouts to agree;
   disagreement beyond the SPAM threshold is a counted fault, never a vote.
5. **Honesty flags live in the kernel.** `honest_entropy = False` until a
   real QPU exists. Every certificate is signed `UNATTESTED`.

## The devices it runs on

- **now:** any machine — the kernel is stdlib Python; the ion hardware is
  a declared model with honesty flags, not a fake claim.
- **next:** the same syscall surface over selene (GHZ-6 already runs there)
- **then:** the same surface over qnexus → real H2-class ions. The kernel
  does not change; the backend does.
- **bet:** `SOL` profile — Quantinuum's announced 2027 machine (192
  physical qubits, 2D grid, ~100 logical, 2Q error < 2e-4, ~2x Helios).
  Modeled from announcements; wave width (8) and SPAM (6e-4) are our
  assumptions, labeled in `hardware.py`. The grid change the kernel
  models honestly: **parallel readout waves** — 8 ions share one 10ms
  readout window and one certificate timestamp, where the racetrack
  queues them one at a time. Committee ladder at 256-plane rounds:
  GHZ-6 227→1311 blk/hr, GHZ-66 20.6→143, GHZ-192 7.1→53. Sol is a
  target, not a machine: `honest_entropy=False` applies to it twice.

## Five Machines scoreboard

| # | Machine | Status |
|---|---------|--------|
| 1 | Polyglot Router | N/A — stdlib Python kernel; backends (selene/qnexus) are the router's future clients |
| 2 | Elm | N/A — no UI surface yet; `ps()` is text |
| 3 | Bend/Dafny/property tests | ✅ property tests: admission, billing, coherence, one-read, heartbeat |
| 4 | TLA+ | N/A — kernel invariants covered by tests; spec is qbeacon's home |
| 5 | Playwright + SOL gate | N/A — no browser surface |

## Demo

```
python -m qccd_os
```

Boots the machine, runs two processes against 6 ions, takes the heartbeat,
kills an over-budget process, and prints the ion table.

## Status

**Pre-hardware, honestly flagged.** Start-with-6 rung. The merger agent's
rule applies verbatim: never merge a PR claiming `honest_entropy=True`.
