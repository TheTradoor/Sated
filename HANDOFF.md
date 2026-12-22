# Sated development handoff

## Checkpoint

[PR 57](https://github.com/TheTradoor/Sated/pull/57) on `perf/vault-account-metadata` starts from [f4d8d9b on PR 56](https://github.com/TheTradoor/Sated/commit/f4d8d9b2af6773bc23695efe2bf1a3097e3250fb). [PR 55](https://github.com/TheTradoor/Sated/pull/55) merged the basis-point power optimization. [PR 56](https://github.com/TheTradoor/Sated/pull/56) merged shared ratios after all six conformance jobs passed. The [reference archive](https://github.com/TheTradoor/Sated/actions/runs/51147831965/artifacts/17586122296) contains both locked input corpora and Rootbit's 8,392-byte ELF.

## Changes

The complete sBPF v2 dispatcher checks the common writable-account header first, applies the original mask for other headers, and checks the vault tag first. This reduced vault coverage from 55 CU to a 50 CU tie on every vault input. An instruction trace showed the success path materialized zero immediately before return. The opt-in Solana entry ABI captures initial r0 before any instruction and allows the leading arm to use it for success. Failures return their original codes. The compiler checks both the assembly location of the capture and the actual allocated register name. The [loader contract, pinned sources and exact build command](docs/sbpf.md) describe where the flag applies. No finance inputs, lane settings, reference binary, output validation or transaction boundaries changed.

## Verification

Anza platform-tools v1.57 produced the same ELF from the published CLI command and the experimental build. Sated is 14,984 bytes, SHA-256 `17374479d2b7d1c02a7c1ffde50cc132477544a448549f9a4e60b6682f62ae34`. Rootbit v3.5 preview at `ec5fd4d` is 8,392 bytes, SHA-256 `d1e20ccedc37100b888cd8b567b6b022b22f544f9a7afd63a4cc52106335b88f`. The pinned LiteSVM 0.18.1 decision runner checked all six output words. A second calculation matched operation and case IDs to input rows, checked every strict inequality, and recomputed means and nearest-rank P95s from the raw CU rows. The smallest win was 1 CU on every seed. Two instruction traces at vault cases 0 and 1 each retired 49 instructions with r0 zero throughout. The [initial PR replay](https://github.com/TheTradoor/Sated/actions/runs/51156009774) and [audited replay at 3e26937](https://github.com/TheTradoor/Sated/actions/runs/51156461823/artifacts/17589976599) both reproduced the final ELF. The audited archive matched the local inputs, both ELFs, both per-case CU files and summary byte for byte on each locked seed. Its ZIP SHA-256 is `3d01e2bb363fe72fdec7d728b7e0718b060eb19e936513da778eba3e3d6c1c45`.

| Seed | Sated mean / P95 CU | Rootbit mean / P95 CU | Sated wins / ties / losses |
|---|---:|---:|---:|
| 350035 | 112.453 / 250 | 139.963 / 359 | 140,000 / 0 / 0 |
| 3763404382 | 112.333 / 250 | 139.831 / 359 | 140,000 / 0 / 0 |
| 411350035 (local) | 112.334 / 250 | 139.819 / 359 | 140,000 / 0 / 0 |

The [per-operation CSV](docs/solana-entry-results.csv) includes all 14 means, P95s and paired counts. [replay_sbpf_v2.sh](tools/replay_sbpf_v2.sh) requires strict wins for every tag separately on both locked seeds. Rootbit receipts were byte-identical to the references. The complete v2 ELF passed `sated_accounts full.so edges.csv` (2,008 transactions covering account admission, rejection, rollback and arithmetic). The local sBPF test module passed 27 of 28 tests; the proof CLI test requires Lean 4.19.0, absent locally. Both Python/Lean jobs passed in CI. The [Solana job](https://github.com/TheTradoor/Sated/actions/runs/51156461823/job/157990189582) passed the new header and conditional success-code proofs and axiom audit, compared 3,705 fixed-scale VM observations, and checked 1,344 two-output proportion cases. The final full dispatcher passed 2,010 account and arithmetic transactions including writable and read-only signer cases. Run `python3 .github/check_handoff.py origin/main HEAD` after committing.

## Blockers

The benchmark goal is complete on the selected target. The v2 ELF is 6,592 bytes larger than Rootbit. All operation P95s improve on both locked corpora. The default v3 ELF is 10,184 bytes and has 111,979 primary losses, 2,571 ties and 25,450 wins. Results cover the locked loader and harness; no mainnet or separate validator benchmark ran. This account lacks editor access to the [private Sated site](https://sated-language.bollish-eth.chatgpt.site). Its finance benchmark page needs the v2 build command, register assumption, per-operation table, both seed totals and ELF size loss, with the [audited source revision](https://github.com/TheTradoor/Sated/commit/3e2693701e020e2b41db2a0460d3048bf8ca6cfc) and [paired CI archive](https://github.com/TheTradoor/Sated/actions/runs/51156461823/artifacts/17589976599). No site deployment was made.

## Next

With site-editor access, publish the finance table from the audited CI archive above. Verify both locked seeds, the 14,984 vs 8,392 byte size comparison, and the evidence link on the private page. Preserve the existing audience settings. The per-input CU target has been met; pause the recurring optimization task after the reviewed PR merges green.
