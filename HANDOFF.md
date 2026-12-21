# Sated development handoff

## Checkpoint
Branch `bench/rootbit-range35` starts at [main 3aae3f8](https://github.com/TheTradoor/Sated/commit/3aae3f81ae54a8541ebb5d84e2a8278f6bcb6ae6). No open PR or issue was listed at start.

## Changes
[PR #27](https://github.com/TheTradoor/Sated/pull/27) documents the [paired results](docs/rootbit35.md). Freeze the two-program comparison on upstream seed 350035, 10,000 accepted inputs per selector. Rebuild the Rootbit preview and run its unmodified locked decisions runner for both ELFs. The measured Sated ELF is the same finance program built by the main sBPF job. Keep the full inputs, two CSVs, ELFs, checksums and paired summary as CI evidence.

## Verification
Locally rebuilt the 8,392-byte Rootbit ELF and verified its [upstream hash](https://github.com/SrMessiSOL/rootbit/blob/ec5fd4d5fce63b28d5b73841d6b2885266edd277/compare/range35.json). The replay requires a byte-identical Rootbit receipt before it runs Sated. [CI](https://github.com/TheTradoor/Sated/actions/runs/50906961513/job/157141516627) rebuilt and ran both ELFs, checked every output, and reproduced the full Rootbit CU log. Independently regenerated the input digest locally; verified the artifact ZIP hash and paired all raw rows in SQLite. All 15 summary rows matched. Pooled means were 139.96325 CU versus 171.92220 CU, with 7,872 Sated wins, 63 ties and 132,065 losses. The full VM run was performed in CI.

## Blockers
The [owner-only site](https://sated-language.bollish-eth.chatgpt.site/) returned HTTP 401. No deployment or live page verification was possible. On the Solana benchmarks page, label the v2.3 baseline and add the v3.5 preview results, scope and [raw evidence](https://github.com/TheTradoor/Sated/actions/runs/50906961513/artifacts/17484990042). The editor and stock updates from the prior handoff remain outstanding.

## Next
Profile fee schedule on the frozen pair by mode and period. Reconcile the group counts and weighted means to the 10,000 operation-8 observations before proposing an optimization; retain arithmetic checks and exercise rejection and rollback separately.
