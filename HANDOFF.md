# Sated development handoff

## Checkpoint

Branch `perf/local-returns` starts at [46083e3](https://github.com/TheTradoor/Sated/commit/46083e378864ac6acb286885737d50b831f0c378). Rebuild the earlier right-subtree control with 558 primary and 586 independent rent ties.

## Changes

Try replacing unconditional jumps to short terminal instruction sequences with copies of their instructions after register allocation. Retain each original branch target. Compare limits of one, two, four and eight instructions with the original complete dispatcher.

## Verification

Built all five complete ELFs using Anza platform-tools v1.57 and compared the control byte for byte with the archived right-subtree ELF. CI measures all 14 operations on each seed and checks the full account rejection and rollback suite. The independent transaction audit is pending.

## Blockers

In the right-subtree layout every rent tie had multiplier two (558 on the primary seed, 586 on the independent seed). It retained every production win but raised pooled P95 by one CU on each seed.

The production build has 60,203 wins, 315 ties and 79,482 losses on seed 350035, and 60,191 wins, 320 ties and 79,489 losses on seed 3763404382. No experimental variant passed the full promotion gate. The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable Sated project. The site was not deployed or verified. For the Solana build and benchmarks pages, publish the `--first-tag 9` invocation, both seeds, six complete operation wins, remaining losses and ELF sizes from the [production artifact](https://github.com/TheTradoor/Sated/actions/runs/50955655110/artifacts/17505145375). Link the rent report as experimental evidence and preserve the current audience.

## Next

Audit both corpora, previous winners, pooled mean and P95. Promote the smallest passing build through the normal CLI if it wins every rent case while preserving earlier wins and aggregate costs.
