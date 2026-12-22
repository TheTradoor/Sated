# Compute-budget paths on sBPF v2

One complete Sated dispatcher beats the unchanged 8,392-byte Rootbit v3.5 preview ELF on 79,756 of 140,000 primary pairs and 79,727 of 140,000 independent pairs. The previous dispatcher won 78,793 and 78,765. Every previous strict win survives on both seeds. Sated shrank from 9,776 to 9,736 bytes, but remains 1,344 bytes larger than Rootbit.

| Seed | Sated / Rootbit mean CU | Sated / Rootbit P95 CU | Sated wins | Ties | Sated losses |
|---|---:|---:|---:|---:|---:|
| 350035 | 127.25836 / 139.96325 | 302 / 359 | 79,756 | 3,778 | 56,466 |
| 3763404382 | 127.05778 / 139.83076 | 301 / 359 | 79,727 | 3,799 | 56,474 |

## Where the savings come from

The source keeps the fixed, capped and rounded tip paths after validating the inputs. For all admitted signature counts, Lean proves that signature fees fit in one word and that the maximum tip exceeds the remaining space. The rounded path retains the original modulo addition before division. Fourteen oracle vectors cover boundary, wraparound and rejection behavior. LiteSVM separately checks invalid accounts and rollback.

The v2 compiler now recognizes the source-level saturating word-add idiom and lowers it to three checked machine instructions. A conservative final assembly pass also addresses entrypoint locals directly from `r10`: it removes the frame adjustment only when every stack access is static, and adjusts both memory operands and derived pointers by the same frame size. Unsupported uses leave the assembly unchanged. This removes one instruction from every accepted path without changing an address. The existing dispatcher split, branch controls, tail duplication limit and final return-copy limit remain unchanged.

On seed 350035, variable mode wins all 5,031 pairs by 2–4 CU. Fixed mode records 875 wins, 3,684 ties and 410 losses; every remaining loss is exactly 1 CU. On the independent seed, variable mode wins all 5,012 pairs and fixed mode records 883 wins, 3,713 ties and 392 losses. Primary compute-budget mean/P95 is 64.4817/69 CU for Sated and 66.1633/72 for Rootbit. Independent mean/P95 is 64.4764/69 versus 66.1473/72.

The [per-operation CSV](compute-budget-results.csv) includes every mean, nearest-rank P95 and win/tie/loss count on both seeds. Each operation has 10,000 accepted transactions per seed. `selected` is the merged predecessor and `direct-stack` is this checkpoint. Seven operations are strict wins on every pair: both swaps, add/remove liquidity, purchase, vesting and rent. Seven operations still have losses. Fee schedule has the largest primary P95 deficit at 508 versus 358 CU; wallet, vault, priority and admission also lose every pair. The direct-stack pass saves exactly 1 CU on every operation and introduces no paired regression.

The same source on the separate v3 target improves primary compute-budget mean from 79.3896 to 76.1217 CU and P95 from 85 to 80. Its primary pooled P95 stays at 384. The v2 and v3 figures use separate complete binaries.

## Reproduction

The merged predecessor's [successful Solana job](https://github.com/TheTradoor/Sated/actions/runs/51030207684) and [paired v2 artifact](https://github.com/TheTradoor/Sated/actions/runs/51030207684/artifacts/17533889435) supply the unchanged Rootbit control and both frozen corpora. The local candidate replay uses the same Rootbit ELF, oracle, LiteSVM 0.18.1 runner and platform-tools v1.57. Each recorded CU value covers an accepted transaction whose six output words the runner checks. Replace this paragraph with the current-head artifact link after CI publishes it.

```sh
python -m sated build examples/solana/finance.sated dispatch --target sbpf-v2 --first-tag 9 --leaf-tag 11 --return-limit 2 -o finance.so
sha256sum finance.so
```

Expected candidate SHA-256 is `c2fcdc8f99e4161efb7af256b055659c845d28518ec053d67420ff4c596a1d0f`. Extract the Solana job's `paired-rootbit35-sbpf-v2` artifact and run these commands from the repository root to regenerate its primary and independent summaries. Compare the rows against `direct-stack` in the CSV. The [prior production artifact](https://github.com/TheTradoor/Sated/actions/runs/51024544267/artifacts/17532517348) supplies the original logs for checking paired regressions.

```sh
python tools/score_rootbit35.py extracted --require-overall --require-wins 3 4 5 6 7 9 11
python tools/score_rootbit35.py extracted/holdout --require-overall --require-wins 3 4 5 6 7 9 11
```
