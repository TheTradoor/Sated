# Sated development handoff

## Checkpoint
Branch `bench/rootbit-range35` starts at [main 3aae3f8](https://github.com/TheTradoor/Sated/commit/3aae3f81ae54a8541ebb5d84e2a8278f6bcb6ae6). No open PR or issue was listed at start.

## Changes
Freeze the two-program comparison on upstream seed 350035, 10,000 accepted inputs per selector. Rebuild the Rootbit preview and run its unmodified locked decisions runner for both ELFs. The measured Sated ELF is the same finance program built by the main sBPF job. Keep the full inputs, two CSVs, ELFs, checksums and paired summary as CI evidence.

## Verification
Locally rebuilt the 8,392-byte Rootbit ELF and verified its [upstream hash](https://github.com/SrMessiSOL/rootbit/blob/ec5fd4d5fce63b28d5b73841d6b2885266edd277/compare/range35.json). The replay requires a byte-identical Rootbit receipt before it runs Sated. Local VM measurements and full compiler tests were not run.

## Blockers
Paired measurements await CI. The owner-only website and its outstanding editor and stock updates are tracked in the preceding main checkpoint.

## Next
Download the paired-rootbit35 artifact, independently verify hashes and recompute the per-operation and pooled nearest-rank P95, means and paired win/tie/loss counts; publish the table with the exact run and artifact links.
