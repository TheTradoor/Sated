# Cross-target comparison

The finance and voucher workloads measure different operations. Finance checks a one-instruction calculation against six oracle words. The voucher issues a reservation, authenticates its holder, persists a terminal state and rejects repeated redemption. All gas figures below are local to the named runtime.

## Solana finance

For a newer baseline, see the [paired Rootbit v3.5 preview replay](rootbit35.md). The following figures use Rootbit v2.3.

At Anza platform-tools v1.57, the finance ELF is 10,192 bytes, versus 10,216 for Rootbit. Sated averages 174.904 CU on release and 174.815 on development. Rootbit averages 238.478 and 238.360. Each corpus has 10,000 accepted cases for each of 14 operations. Every paired input on both corpora costs fewer CU in Sated. Release P95 is 424, and the maximum is 1,095. The vault uses 54 CU and the 5,000 full-width liquidity inputs have P95 449.

Compiler changes include bounded tag dispatch, static call-budget accounting and shared checked arithmetic. The fee schedule averages 271.735 CU and vesting 60.581. The optimization used the published corpora. A separate 140,000-case corpus, seeded from the frozen ELF digest, gave 139,999 wins and one loss against Rootbit. In remove-liquidity case 5598, Sated used 182 CU and Rootbit used 172.

Run the [Solana replay](sbpf.md) in an empty output directory. The comparison tool joins on opcode and case ID, verifies the pinned corpus and raw archive, and compares rebuilt Rootbit, optimized Rust, Pinocchio and Anchor against upstream observations. The remaining ports use archived upstream observations. Framework account layouts and field checks differ. The randomized finance simulations disable signature verification. Signed voucher measurements use independent transactions with signature checks enabled.

## Stateful vouchers

The portable Sated transition runs behind an adapter on each target. Solana SDK Rust and Pinocchio share one handwritten Rust transition with separate account loaders. Ethereum variants have the same application ABI and one packed record per ID. The CosmWasm comparison keeps the same Rust adapter, serde messages and storage, and changes the policy implementation. Seventeen scenarios include six accepted operations and eleven rejections. The suites verify application state after each scenario. Solana and Ethereum additionally verify atomic rollback of two redemptions in one transaction. The CosmWasm runner tests individual contract executions on MockStorage.

| Target and implementation | Artifact bytes | Cost on the 17 cases, arithmetic mean |
|---|---:|---:|
| Solana · Sated | 1,160 | 66.47 CU |
| Solana · native Rust SDK | 9,048 | 524.47 CU |
| Solana · Pinocchio | 1,456 | 77.53 CU |
| EVM Shanghai · Sated | 433 | 28,315.47 gas |
| EVM Shanghai · Solidity | 722 | 28,625.00 gas |
| EVM Shanghai · Solidity via IR | 593 | 28,475.65 gas |
| EVM Shanghai · Vyper | 631 | 28,552.47 gas |
| CosmWasm · Sated | 155,982 | 14,838,950.12 VM gas |
| CosmWasm · Rust match | 156,007 | 14,843,475.71 VM gas |
| CosmWasm · hand-factored Rust | 156,002 | 14,839,586.00 VM gas |
| CosmWasm · Sated deferred | 155,994 | 14,653,018.24 VM gas |
| CosmWasm · deferred handwritten Rust | 155,994 | 14,653,018.24 VM gas |
| Aptos · generated / handwritten Move | 892 each | 643.71 gas each |

Solana sizes are complete deployable ELFs. EVM sizes are runtime bytecode. EVM gas is from mined receipts, including intrinsic and calldata cost, with one fresh chain per implementation. The input mix includes eleven rejections; a production success mix will produce a different mean. CosmWasm sizes are final optimized modules. The gas includes VM and mock-host metering, with the external portion written per case. These measurements do not estimate mainnet costs or human productivity.

For Ethereum, use the dependencies in the [EVM guide](evm.md), Vyper 0.4.3 and solc 0.8.28. Run `python tools/compare_voucher_evm.py`. It checks the 17 scenarios plus malformed and rollback cases. For a hand-specialized kernel, install npm package huffc 0.0.25 and its ts-node executable on PATH. Run `python tools/compare_reserve_evm.py`. On reserve(12,5), Sated used 21,458 gas, handcrafted Yul used 21,481, and Huff used 21,497. The three runtimes are 76, 81 and 96 bytes respectively. The control checks returns, exact rejection data and nonpayable deployment.

## WebAssembly and CosmWasm

Install Rust 1.100.1 with the wasm32-unknown-unknown standard library. Build a scalar entry with `python -m sated build examples/portable/inventory.sated reserve --target wasm -o reserve.wasm`. Exported function run accepts unsigned i64 bit patterns and returns one i64 bit pattern. Noncanonical narrow inputs and Sated faults trap. Standalone entries support bool and unsigned types through u64. The generated Rust kernel also supports internal u128 operations. `python tools/check_wasm.py` checks real modules through Node against the scalar IR, including nested calls and narrowing.

Install Binaryen 123 and run `bash tools/test_cosmwasm.sh /tmp/sated-cw --profiles` with an empty output directory. The runner compiles all five ports against cosmwasm-std 2.3.2, optimizes each binary with the same seven flag sets and executes them in cosmwasm-vm 3.0.12. It checks the exact case order and resulting records, then runs an independent nine-call trace on each default build. It also seeds a legacy JSON record, verifies byte preservation after denial, redeems it, and checks the rewritten record and public query. The JSON files contain gas per call, external gas, module bytes, SHA-256 digests and paired scores. Rust source paths in the compiled modules are remapped to fixed prefixes so machines with different Cargo directories can reproduce the same bytes.

At the default `-Oz` setting Sated beats Rust match on 16 of 17 calls and ties on the invalid recipient. Against hand-factored Rust it wins 14 and ties on the three successful redemptions. The three repeated redemptions that previously lost now beat both controls. On the nine additional calls the same module wins 9 against Rust match and 7 against hand-factored Rust, with 2 ties.

The compact storage encoding, preallocated keys and early empty-holder check benefit all ports. Against [the previous adapter](https://github.com/TheTradoor/Sated/commit/530971f5740d5f7b0c846174350e8df77eb2c5c1) the new default uses less gas on every original call and has fewer bytes than either previous Rust binary. The historical build did not remap compiler paths, so part of that historical size difference comes from path encoding. The baseline file records the archived GitHub Actions run, artifact ID and module hashes. The comparison against the new controls isolates policy lowering on the same adapter.

For workloads with expensive role reads, `emit-rust --defer-bool is_issuer --defer-bool is_holder` generates a second calling convention. Eligible sparse two-arm policies retain an eager action selector and evaluate fallible, read-only callbacks only after the state matches. `Ok(None)` means the policy denied the transition. An error from a required callback propagates. Both deferred variants use 14,653,018.24 gas on average and produce the same size module. Their gas ties on all 17 original and 9 additional calls. Deferral particularly benefits repeated issue and redemption. The default Sated build remains smaller and has a lower successful issue cost. Compare profiles row by row in `score.json`.

## Aptos Move

Use Aptos CLI 9.7.0 and the `move-stdlib` directory at aptos-framework commit `4f0d278f806da6d7006f98f43a66f774f07e4d37`. These commands reproduce the local comparison.

```sh
python -m sated emit-move examples/portable/voucher.sated transition --stateful
python tools/compare_move.py /path/to/aptos-framework/move-stdlib > move.json
```

The emitter supports one checked scalar function with one u8 state and up to three Boolean inputs. It enumerates the entire typed domain, accepts sparse policies with at most 16 admitted tuples, and declines unsupported policies or non-admission faults. The host supplies storage and signer identities. The tiny registry uses a vector with linear lookup. This fixture measures small ledgers.

Both ports use fresh local genesis sessions, the same deterministic test identities, module address, gas price, registry and transaction order. The runner publishes both packages, signs calls and compares the entire registry after each receipt. It checks the expected Move abort code on denial. The two 892-byte modules have identical SHA-256 hashes. Publish costs 23,699 Aptos gas each. The published manifest references the standard library through a fixed relative path. The original 17 transactions total 10,943 gas each and all 9 additional transactions tie. A two-call transaction verifies that the second redemption aborts, restores the whole registry and allows a later single redemption. The `move.json` artifact records receipts and sizes. The source policy has a separate Lean proof.

## Arithmetic safety

Run `python tools/compare_safety.py` for native Sated and Rust and the Aptos comparison above for Move. The positive controls are 254 + 1, 1 − 1 and narrowing 255 to u8. Every implementation returns 255, 0 and 255. For 255 + 1, 0 − 1 and narrowing 256 to u8, compiled Sated and Move reject all three. Default `rustc -O` returns 0, 255 and 0. Debug Rust rejects both arithmetic cases and returns 0 for the cast. Optimized Rust using `checked_add`, `checked_sub` and `u8::try_from` rejects all three. These rows measure those specific expressions and compiler settings.

## Developer workflow comparison

Run `python tools/compare_inspection.py` with rustc, a C compiler, Node and TypeScript 5.9.3 on PATH. The harness builds the existing Sated inspection example, the Rust program and the strict TypeScript program. All three must agree on 125 valid numeric tuples and reject four invalid command lines. Reversed tolerance bounds return an explicit error value. Sated and Rust express the u16 domain in their type systems. The TypeScript CLI checks the numeric domain at the input boundary. Sated also declares the inclusion and reversed-bound rules as postconditions. The harness then changes the upper limit in each implementation from inclusive to exclusive. At (100, 90, 100) the compiled Sated program reports its failed postcondition. The Rust and TypeScript fixtures return false and the shared acceptance test catches the mismatch. Additional assertions or verification tools in those languages could enforce the same rule.

The typo-repair task changes one use of `reading` to `readign`. All three compilers identify the exact file, line and column and suggest the original spelling. Each repair changes one line in one file and uses two commands to rebuild and run. Pass `--output inspection.json` to retain the per-language results. The test begins with installed toolchains.

For a participant study, give each person the same task: implement inclusive tolerance bands, diagnose a reversed band, then modify the upper endpoint to be exclusive. Keep the upper-endpoint change as a separate transfer task with an updated oracle. Counterbalance the language order. Record experience, installation time, minutes until all acceptance cases pass, blocked attempts, and help used. The automated comparison measures functional completion only.
