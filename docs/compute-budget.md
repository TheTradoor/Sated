# Compute-budget paths on sBPF v2

One complete Sated dispatcher beats the unchanged 8,392-byte Rootbit v3.5 preview ELF on 78,793 of 140,000 primary pairs and 78,765 of 140,000 independent pairs. The previous dispatcher won 73,409 and 73,418. Every previous strict win survives on both seeds. Sated grew from 9,720 to 9,776 bytes.

| Seed | Sated / Rootbit mean CU | Sated / Rootbit P95 CU | Sated wins | Ties | Sated losses |
|---|---:|---:|---:|---:|---:|
| 350035 | 128.46589 / 139.96325 | 303 / 359 | 78,793 | 88 | 61,119 |
| 3763404382 | 128.26611 / 139.83076 | 302 / 359 | 78,765 | 79 | 61,156 |

## Where the savings come from

The source splits the fixed, capped and rounded tip paths after validating the inputs. A capped tip can return both saturated output fields immediately. For all admitted signature counts, Lean proves that signature fees fit in one word and that the maximum tip exceeds the remaining space. The rounded path retains the original modulo addition before division. Fourteen new oracle vectors cover boundary, wraparound and rejection behavior. LiteSVM separately checks invalid accounts and rollback.

The v2 compiler splits the complete tag range at its midpoint before balancing the remaining leaves. It keeps common instructions on their branches during LLVM control-flow simplification and allows tails of up to eight instructions in LLVM tail duplication. The separate final assembly return-copy limit stays at two. These are general v2 code-generation changes.

On seed 350035, rounded and capped mode wins all 5,031 pairs by 1–2 CU. Fixed mode loses all 4,969 by 8–9 CU. On the independent seed the corresponding counts are 5,012 and 4,988, with the same margins. Primary compute-budget mean/P95 is 69.3870/71 CU for Sated and 66.1633/72 for Rootbit. Independent mean/P95 is 69.3930/71 versus 66.1473/72. Primary cases 0 and 3 execute 70 and 67 guest instructions, versus Rootbit's 72 and 69 CU.

The [per-operation CSV](compute-budget-results.csv) includes every mean, nearest-rank P95 and win/tie/loss count on both seeds. Each operation has 10,000 accepted transactions per seed. The control is the previous release. Fusing the two 32-bit bounds checks gained no paired wins. The checkpoint disabled common-instruction hoisting. Relative to it, `sink` disables common-instruction sinking and `machine` separately sets the machine sinking split probability threshold to 100. `selected` disables common-instruction sinking and sets LLVM tail duplication size to eight. The machine variant has a slightly better mean and fewer strict wins. Seven operations still have losses. Fee schedule has the largest primary P95 deficit at 508 versus 358 CU.

The same source on the separate v3 target improves primary compute-budget mean from 79.3896 to 76.1217 CU and P95 from 85 to 80. Its primary pooled P95 stays at 384. The v2 and v3 figures use separate complete binaries.

## Reproduction

Use the [successful current-head Solana job](https://github.com/TheTradoor/Sated/actions/runs/51030207684) and its [paired v2 artifact](https://github.com/TheTradoor/Sated/actions/runs/51030207684/artifacts/17533889435). It builds Rootbit at ec5fd4d, checks the oracle at d9db059, and replays both lanes with the locked LiteSVM 0.18.1 runner and platform-tools v1.57. Each recorded CU value covers an accepted transaction whose six output words the runner checks. The artifact ZIP reports SHA-256 `07ee9554a42a5a55c5da8397782cabf98041ab8921f65eeebe9dec023d2b1e2f`. Set SATED_PLATFORM_TOOLS to the extracted platform toolchain directory.

```sh
python -m sated build examples/solana/finance.sated dispatch --target sbpf-v2 --first-tag 9 --leaf-tag 11 --return-limit 2 -o finance.so
sha256sum finance.so
```

Expected SHA-256 is `37dfbd2aa1c7e8780e8b3ce528f9ef31c76c5d763f881d2f007ceb07ae0b3b58`. Extract the Solana job's `paired-rootbit35-sbpf-v2` artifact and run these commands from the repository root to regenerate its primary and independent summaries. Compare the rows against `selected` in the CSV. The [prior production artifact](https://github.com/TheTradoor/Sated/actions/runs/51024544267/artifacts/17532517348) supplies the original logs for checking paired regressions.

```sh
python tools/score_rootbit35.py extracted --require-overall --require-wins 3 4 5 6 7 9 11
python tools/score_rootbit35.py extracted/holdout --require-overall --require-wins 3 4 5 6 7 9 11
```
