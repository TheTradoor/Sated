# Sated development handoff

## Checkpoint

[PR #35](https://github.com/TheTradoor/Sated/pull/35), branch `perf/bounded-rent-shift`, starts at [60af7d7](https://github.com/TheTradoor/Sated/commit/60af7d7e8c1ac8b29bdbae8a1bf9c49a9bc14143). The previous [rent study](docs/rent-transition.md) found 558 primary and 586 independent rent ties in the right subtree, all with multiplier two.

## Changes

Implement a guarded shift for a rate bounded by 2^32−1 and a multiplier of one or two. Compile the complete program with three layouts and three arithmetic forms. Keep the input guards, rejection and checked threshold narrowing. The separate Lean theorem `bounded_rate_shift` establishes equality and the word bound on this domain.

The shift saved one CU on every rent input versus its matched product control and eight bytes on every layout. No candidate won all rent inputs. Production remains at six sweeps. [Report, per-operation results and reproduction](docs/bounded-rent-shift.md).

## Verification

Built all nine ELFs locally using Anza v1.57 and compiled formal/FixedScale.lean with Lean 4.19.0, trust level zero and warnings as errors. The [experimental CI](https://github.com/TheTradoor/Sated/actions/runs/50973700767/job/157365006878) ran 1,956 VM edge and rejection transactions plus both complete corpora on each build. Verified the artifact digest, all nine local ELFs and the original corpora, Rootbit ELF and per-case Rootbit CU bytes. Recomputed 270 rows with `python tools/audit_finance_replays.py modular-ci/wrap shift-ci`. Local sBPF and guide tests passed (6 and 2). Other backend tests run in CI.

## Blockers

In the right-subtree layout every rent tie had multiplier two (558 on the primary seed, 586 on the independent seed). It retained every production win but raised pooled P95 by one CU on each seed.

The production build has 60,203 wins, 315 ties and 79,482 losses on seed 350035, and 60,191 wins, 320 ties and 79,489 losses on seed 3763404382. No experimental variant passed the full promotion gate. The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable Sated project. The site was not deployed or verified. For the Solana build and benchmarks pages, publish the `--first-tag 9` invocation, both seeds, six complete operation wins, remaining losses and ELF sizes from the [production artifact](https://github.com/TheTradoor/Sated/actions/runs/50955655110/artifacts/17505145375). Link the rent report as experimental evidence and preserve the current audience.

## Next

From the [earlier right-subtree build](docs/rent-transition.md), test late duplication of short return blocks reached by unconditional jumps. The rent arm jumps to a shared zero return after its last store. Preserve all incoming branches and exact return semantics. Run both complete corpora, the VM rejection and rollback suite and the Lean gates. Promote only with 10,000 strict rent wins per seed, retention of all prior wins and no pooled mean or P95 regression. Report code size.
