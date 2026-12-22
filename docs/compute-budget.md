# Compute-budget paths on sBPF v2

One complete Sated dispatcher beats the unchanged 8,392-byte Rootbit v3.5 preview ELF on 82,975 of 140,000 primary pairs and 82,955 of 140,000 independent pairs. Every previous strict win survives on both seeds. Sated grows from 9,736 to 9,784 bytes and remains 1,392 bytes larger than Rootbit.

| Seed | Sated / Rootbit mean CU | Sated / Rootbit P95 CU | Sated wins | Ties | Sated losses |
|---|---:|---:|---:|---:|---:|
| 350035 | 127.21238 / 139.96325 | 302 / 359 | 82,975 | 969 | 56,056 |
| 3763404382 | 127.01166 / 139.83076 | 301 / 359 | 82,955 | 963 | 56,082 |

## Where the savings come from

The source keeps the fixed, capped and rounded tip paths after validating the inputs. For all admitted signature counts, Lean proves that signature fees fit in one word and that the maximum tip exceeds the remaining space. The rounded path retains the original modulo addition before division. Fourteen oracle vectors cover boundary, wraparound and rejection behavior. LiteSVM separately checks invalid accounts and rollback.

The v2 compiler recognizes the source-level saturating word-add idiom and lowers it to three checked machine instructions. It also addresses entrypoint locals directly from `r10` when every stack access is static. This checkpoint adds a conservative constant terminal-tail specialization: when a branch assigns one signed-32-bit constant, jumps forward to a tail of at most eight stores/moves and `exit`, and that register has exactly one store use, the compiler duplicates the tail and writes the constant directly. Function boundaries, non-terminal instructions, multiple uses and unsupported stores leave assembly unchanged.

Compute budget has no remaining paired losses: seed 350035 records 9,125 wins and 875 ties, while seed 3763404382 records 9,123 wins and 877 ties. Primary compute-budget mean/P95 is 63.8379/69 CU for Sated and 66.1633/72 for Rootbit. Independent mean/P95 is 63.8308/69 versus 66.1473/72. The pass changes no other operation, so every previous win remains and pooled P95 is unchanged.

The [per-operation CSV](compute-budget-results.csv) includes every mean, nearest-rank P95 and win/tie/loss count on both seeds. Each operation has 10,000 accepted transactions per seed. `direct-stack` is the merged predecessor and `terminal-tail` is this checkpoint. Seven operations are strict wins on every pair; compute budget adds zero losses but is not yet a strict all-pair win because of its ties. Six operations still have losses. Fee schedule has the largest primary P95 deficit at 508 versus 358 CU; wallet, vault, priority and admission lose every pair.

The same source on the separate v3 target improves primary compute-budget mean from 79.3896 to 76.1217 CU and P95 from 85 to 80. Its primary pooled P95 stays at 384. The v2 and v3 figures use separate complete binaries.

## Reproduction

The [successful current-head Solana job](https://github.com/TheTradoor/Sated/actions/runs/51059130120) and [paired v2 artifact](https://github.com/TheTradoor/Sated/actions/runs/51059130120/artifacts/17547981041) rebuild the candidate and reuse the unchanged Rootbit control and both frozen corpora. The job uses the pinned Rootbit and oracle revisions, LiteSVM 0.18.1 and platform-tools v1.57. Each CU value covers an accepted transaction whose six output words the runner checks. The artifact ZIP reports SHA-256 `a2b6bea90915272d12a754a9677732e9063231f4cb5a41afcfe82aae6a98042b`.

```sh
python -m sated build examples/solana/finance.sated dispatch --target sbpf-v2 --first-tag 9 --leaf-tag 11 --return-limit 2 -o finance.so
sha256sum finance.so
```

Expected candidate SHA-256 is `3196976d4d587d97c8599aae91b35157d0941717b1ecdebffd0d1d7f86807be7`. Extract the Solana job's `paired-rootbit35-sbpf-v2` artifact and run these commands from the repository root to regenerate its primary and independent summaries. Compare the rows against `terminal-tail` in the CSV. The merged predecessor artifact above supplies the prior logs for checking paired regressions.

```sh
python tools/score_rootbit35.py extracted --require-overall --require-wins 3 4 5 6 7 9 11
python tools/score_rootbit35.py extracted/holdout --require-overall --require-wins 3 4 5 6 7 9 11
```
