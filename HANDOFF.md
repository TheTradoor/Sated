# Sated development handoff

## Checkpoint

Branch `perf/budget-bounds` starts at [df909e8](https://github.com/TheTradoor/Sated/commit/df909e8ddeed68694d109af2fd3a1e121bc917ee).

## Changes

Separate fixed, capped and rounded compute-budget modes. Keep validation and wrapping behavior. Use the tag range midpoint for the first v2 dispatcher split and keep common instructions on their branches in the v2 optimizer. Add fourteen boundary vectors and a Lean fee saturation theorem.

## Verification

The public CLI matches the selected local v2 ELF byte for byte. Both complete local replays passed with 76,066 primary and 76,057 independent strict wins, zero prior wins lost. Both v2 and v3 passed 2,008 VM account transactions each. Current-head cross-target CI and final evidence publication pending.

## Blockers

Primary has 63 ties and 66,528 losses. Independent has 80 ties and 66,502 losses. Rootbit is 1,328 bytes smaller. Receipt P95 is 173 against Rootbit at 169 on the primary seed.

The [private website](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable Sated project. No deployment was possible. Update the Solana build and benchmark pages with the new ELF size, both seeds, the production command and per-operation results in the [prepared-divisor report](docs/prepared-divisor.md). Preserve private access.

## Next

Audit the final CI raw logs against the local experiment, including per-operation P95 and both ELF sizes. Merge only when all current-head checks pass.
