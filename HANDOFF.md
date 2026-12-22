# Sated development handoff

## Checkpoint

[PR #38](https://github.com/TheTradoor/Sated/pull/38), branch `perf/receipt-refund`, started at [b9bce96](https://github.com/TheTradoor/Sated/commit/b9bce96def77fc837541c4f10306cf8cd933915c). The 9,736-byte production dispatcher still wins all pairs for seven operations. The primary seed has 70,518 wins, 215 ties and 69,267 losses. The independent seed has 70,511 wins, 227 ties and 69,262 losses. Rootbit is 8,392 bytes.

## Changes

Compared six receipt-source variants and four bounded-division variants against production on two complete corpora. The [report](docs/receipt-claim.md) includes per-operation results, source revisions, raw evidence, traces and reproduction commands. No candidate added strict claim wins on both seeds. Retain the production compiler and finance source. Added Lean proofs for both refund endpoints and an exact bounded quotient digit. Added 17 unique oracle cases covering endpoints, the divisor cutoff and invalid inputs.

## Verification

The [source experiment](https://github.com/TheTradoor/Sated/actions/runs/51000810211/artifacts/17522849363) and [compiler experiment](https://github.com/TheTradoor/Sated/actions/runs/51002728454/artifacts/17524256750) each used locked LiteSVM 0.18.1, the unchanged Rootbit ELF, seeds 350035 and 3763404382 and 1,983 VM boundary, rejection and rollback transactions per measured build. Locally matched all twelve measured ELFs and both archive digests. Ran `python tools/audit_finance_replays.py` against both artifacts and independently recomputed all 360 rows from the raw transactions. Both input corpora and Rootbit CU logs match production byte for byte. Reconstructed Rootbit cases 0 and 4 from the measured ELF and matched their six oracle outputs and 81 and 70 CU.

Ran `python -m unittest discover -s tests` with pinned Lean on PATH (134 passed). Compiled `formal/FixedScale.lean` with Lean 4.19.0 at trust level zero, warnings as errors, and checked all 20 theorem declarations with the repository axiom parser. Generated the final 1,970 oracle rows with `python tools/sbpf_edges.py`; 14 new valid and three invalid claim rows are distinct. The [PR checks](https://github.com/TheTradoor/Sated/pull/38/checks) run the final VM suite and other backend integrations. Those integrations were not run locally.

## Blockers

The early divider cut the primary claim mean from 142.4468 to 135.1151 CU but left claim P95 at 177 and the strict-win count at 518. Rootbit averaged 119.2097 with P95 169. The zero-refund guard lost 396 previous primary wins and 380 independent wins. See the [production report](docs/local-returns.md) and [vault study](docs/vault-coverage.md) for other remaining losses.

The [private site](https://sated-language.bollish-eth.chatgpt.site) returned HTTP 401. This account had no editable Sated project and could not build, deploy or verify the live pages. On the Solana build and benchmark pages publish the production build command, both seeds and sizes from the production report. Link the vault and receipt studies as experiments and preserve private access.

## Next

Prototype a shared 21-bit split of the paid amount for the two receipt ratios when the positive raised amount is below 2^42. Preserve the full-width path and existing rejection checks. Prove the word bounds for the remainder and two partial products. Trace primary cases 4 and 0, then run both full seeds. Promote only if claim wins increase on each seed, all prior wins survive, and claim and pooled mean and P95 do not increase. Publish per-operation CU, ties, losses and ELF size.
