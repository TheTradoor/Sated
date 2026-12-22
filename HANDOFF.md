# Sated development handoff

## Checkpoint

Branch `perf/coalesce-dispatch-ranges` starts at [843e0d4](https://github.com/TheTradoor/Sated/commit/843e0d4f19802f67b127eca0a853757ff2fbf878). Production results remain in the [paired v2 benchmark](docs/sbpf-v2-rootbit35.md).

## Changes

Added a standalone experiment comparing three compiler dispatch layouts. The [report](docs/dispatch-layouts.md) and [per-operation evidence](docs/dispatch-layout-results.csv) cover both joint seeds. No candidate met the vesting and no-regression criteria. Production code and proofs are unchanged.

## Verification

Ran `python tools/profile_dispatch_ranges.py` with verified Anza v1.57, the pinned decisions runner and `python tools/score_rootbit35.py` on six candidate/seed combinations. Rootbit logs matched the published baseline on both seeds. Upper midpoint yielded 315 additional primary wins but raised mean CU from 132.00202 to 134.33047 and P95 from 311 to 314. Grouped and individual upper builds matched byte-for-byte. Lower midpoint lost 3,276 existing input-fee swap wins. All candidates lost every vesting pair. Each passed 1,886 transactions with sated_accounts and the oracle edge corpus. Six Python sBPF tests passed with Lean 4.19.0. An initial CI release check exposed a missing benchmark CSV in the source kit. Added documentation CSVs to its manifest and verified the guide links from an extracted kit. Full cross-target tests run in CI.

## Blockers

Nine operations still have losses. Sated's ELF exceeds Rootbit's by 1,384 bytes. The [private website](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and this account has no editable project. No deployment was made. The site editor should add the v2 build option to the Solana setup page and publish the paired comparison, including all losses and both ELF sizes, on the Solana benchmark page using the [named artifact](https://github.com/TheTradoor/Sated/actions/runs/50925535079/artifacts/17492271840). Preserve owner-only access.

## Next

Specialize the known selector field inside each singleton tag arm before lowering calls to freestanding C. Retain the original account and out-of-range tag checks. Rebuild the complete dispatcher and run the published primary and independent replay. Gate on a sixth strict sweep, retention of every prior winning pair, no higher overall mean or P95, and passing rollback and checked-arithmetic tests. Report ELF bytes.
