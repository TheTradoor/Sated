# Sated development handoff

## Checkpoint
[PR #29](https://github.com/TheTradoor/Sated/pull/29), branch `perf/bounded-decimal-square`, starts at [b2f40dd](https://github.com/TheTradoor/Sated/commit/b2f40dd611c1cd4ded634ecddb9fe0a3ffd73399) following PR #28.

## Changes
Specialize an unbiased, constant-scale decimal square with one exact overflow cutoff. Split once at one billion, double the cross term and keep both floor divisions. Reject at or above 2^32 times the radix. All smaller inputs and the doubled cross term fit the word calculation. Add a Lean identity and square transactions checked against Rust u128, including rollback at the first unrepresentable quotient.

## Verification
Built the finance dispatcher with Anza v1.57 using `python3 -m sated build examples/solana/finance.sated dispatch --target sbpf -o /tmp/decimal-square.so`. It occupies 10,136 bytes. Compared 30,015 host executions of the generated helper with Python integer division, including the first overflow at 4294967296000000000. All matched. Prior [paired receipts](https://github.com/TheTradoor/Sated/actions/runs/50911658590/artifacts/17486112737) supply the frozen comparison.

[CI on 57cd950](https://github.com/TheTradoor/Sated/actions/runs/50918100092/job/157179602198) passed the Lean identity audit, 530 square VM checks, rejection and rollback, liquidity and paired-release gates. Locally verified the raw ZIP digest, compared both input files and Rootbit receipts byte-for-byte, and joined all 140,000 cases. [Full results and reproduction](docs/decimal-square35.md). Case 9401 used 924 CU versus 1,148 before and 616 for Rootbit. Overall Sated P95 fell from 425 to 384. Every linear path saved six or seven CU.

## Blockers
The [private website](https://sated-language.bollish-eth.chatgpt.site/) returned HTTP 401 and this account listed no owned or editable Sites. No deployment was made. Update the Solana benchmark page with the square and linear results, ELF sizes, and win/tie/loss counts from [this paired artifact](https://github.com/TheTradoor/Sated/actions/runs/50918100092/artifacts/17487958727). Earlier editor and stock page updates remain outstanding.

## Next
Trace the first identity-factor multiplication in case 9401. Test a checked identity shortcut on both operand orders, then replay seed 350035. Retain it only if the case cost falls, input outcomes match, and existing P95, size and rejection gates pass.
