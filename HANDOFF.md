# Sated development handoff

## Checkpoint

Branch `perf/receipt-refund` starts at [b9bce96](https://github.com/TheTradoor/Sated/commit/b9bce96def77fc837541c4f10306cf8cd933915c). Production wins seven complete operations. Primary receipt cases 4 and 0 have deficits of 32 and 53 CU respectively.

## Changes

Measure the current build and six full-dispatcher source variants. Keep the payout and validation in every path. Test explicit zero refunds, both refund endpoints, a wide-product fallback and bounded quotient reconstruction. Add fifteen oracle transactions at endpoints, word limits and invalid raised/paid/used values. Prove the refund endpoint identities in Lean.

## Verification

All seven ELFs built locally with Anza v1.57 and the control matched the 9,736-byte production ELF. The experiment traces cases 0 and 4 and replays two complete 140,000-input corpora with the unchanged Rootbit ELF. Current-head VM and proof checks are pending.

The first [raw replay](https://github.com/TheTradoor/Sated/actions/runs/51000810211/artifacts/17522849363) shows a 10-CU saving on fully used case 4 but 396 primary prior winners lost. Case 0 calls the same division helper twice for 31 instructions each. Test an exact two-step quotient inside the existing sub-48-bit divisor branch and leave full-width divisors on their former path.

## Blockers

Vault cost 59 CU in production and 50 in Rootbit on each input. Moving vault first reduced that to 54 but lost every vesting win. The matched Sated trace and reconstructed Rootbit path both contain six debit comparisons and six subtractions. Four additional tag comparisons account for four of the nine extra instructions. Register tracing could not load Rootbit's sectionless ELF. Its path was verified against the exact disassembly, admitted case, oracle outputs and locked transaction count.

The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401 and there is no editable Sated project on this account. No deployment was possible. Update the Solana build and benchmark pages with the command, sizes and both seeds from the [seven-operation report](docs/local-returns.md) and link the vault study as experimental evidence. Preserve private access.

## Next

Audit both complete replays. Accept a candidate only if it adds strict wins on both seeds, preserves all prior winning pairs and neither receipt nor pooled mean or P95 regresses. Publish every operation and size, or retain the evidence and next experiment.
