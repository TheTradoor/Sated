# Sated development handoff

## Checkpoint

Branch `perf/cache-divisor-prefix` starts from main at [8aebb6d](https://github.com/TheTradoor/Sated/commit/8aebb6dfd663e083a7cbbcb84faa026d065ed7b6). No pull request, issue, or overlapping worker was open at the start. The predecessor's paired CI archive supplies the unchanged Rootbit v3.5 preview ELF and both locked corpora. This checkpoint improves the paired score but does not yet achieve a strict win on every input.

## Changes

The sBPF v2 wide-division wrapper prepares the divisor's low base-2^32 digit at the call site and passes it to the noinline quotient helper. Adjacent checked ratios with the same runtime divisor can retain that value instead of extracting it inside every call. The quotient estimate, correction, zero-divisor rejection, narrowing checks, output commit, and default-v3 path are unchanged. A source-level regression test fixes the prepared-helper boundary. [`docs/shared-low-divisor.md`](docs/shared-low-divisor.md) explains the transformation and tradeoffs; [`docs/shared-low-divisor-results.csv`](docs/shared-low-divisor-results.csv) publishes all three per-operation replays. The locked replay checks the new ELF digest.

## Verification

The documented build produced a 10,592-byte complete v2 finance ELF with SHA-256 `a0af1f373b9f0b14bddeb099616f79098983b86b801847957a49952dd8f4fba9`. Rootbit remained 8,392 bytes. Seed 350035 scored 112,079 wins, 113 ties, and 27,808 losses with mean/P95 120.503/278 versus Rootbit 139.963/359. Independent seed 3763404382 scored 112,123/110/27,767 with 120.294/278 versus 139.831/359. Extra seed 411350035 scored 112,145/113/27,742 with 120.267/277 versus 139.819/359. Relative to the preceding Sated ELF these are 175, 172, and 173 additional strict wins, with no former winning pair becoming a loss. Receipt-claim P95 fell from 160 to 156 CU on both locked seeds.

All three replays passed the aggregate gate, fixed and linear fee gates, and strict operation gates for operations 1, 3, 4, 5, 6, 7, 9, 11, 12, and 14. The candidate passed 2,008 LiteSVM account, owner, writable, malformed-input, arithmetic-rejection, and rollback transactions. All 124 local tests that do not require Lean passed, including the new regression test. The local environment lacks Lean 4.19.0, so current-head CI must run the proof suite and paired artifact audit. The default-v3 finance ELF rebuilt byte-identically at 9,952 bytes with SHA-256 `e426e22b556ac48e3b1df913ebc45df128dbce326eabfbda4f0d4b2be0bca936`. Run `python3 .github/check_handoff.py origin/main HEAD` after committing.

## Blockers

The target is not complete. Receipt claim still has 5,021/5,023 losses on the locked seeds. Exponential fee schedules retain 2,787/2,744 losses; vault coverage and leader priority each lose all 10,000 pairs. The selected ELF is 2,200 bytes larger than Rootbit. Default v3 still loses aggregate mean and P95. The private [Sated site](https://sated-language.bollish-eth.chatgpt.site) is not editable from this account; its finance table needs the v2 rows in `docs/shared-low-divisor-results.csv` and the green current-head paired artifact, while preserving the existing audience.

## Next

Disassemble and trace one losing and one winning prepared-divisor receipt on each locked seed, then test hoisting the full prepared divisor state only when data-flow proves adjacent ratios share the exact divisor. Accept the next compiler candidate only if it creates additional strict wins on seeds 350035 and 3763404382, loses no former win, preserves all ten strict operation gates, keeps pooled P95 at or below 278 on both locked seeds, and passes proof, account, rejection, and rollback checks.
