# Cross-target comparison

The finance and voucher workloads measure different operations. Finance checks a one-instruction calculation against six oracle words. The voucher issues a reservation, authenticates its holder, persists a terminal state and rejects repeated redemption. All gas figures below are local to the named runtime.

## Solana finance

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
| CosmWasm · Sated policy | 156,642 | 17,209,611.41 VM gas |
| CosmWasm · Rust policy | 156,648 | 17,209,692.59 VM gas |

Solana sizes are complete deployable ELFs. EVM sizes are runtime bytecode. EVM gas is from mined receipts, including intrinsic and calldata cost, with one fresh chain per implementation. The input mix includes eleven rejections; a production success mix will produce a different mean. The two CosmWasm sizes are final optimized modules. The gas includes VM and mock-host metering, with the external portion written per case. These measurements do not estimate mainnet costs or human productivity.

For Ethereum, use the dependencies in the [EVM guide](evm.md), Vyper 0.4.3 and solc 0.8.28. Run `python tools/compare_voucher_evm.py`. It checks the 17 scenarios plus malformed and rollback cases. For a hand-specialized kernel, install npm package huffc 0.0.25 and its ts-node executable on PATH. Run `python tools/compare_reserve_evm.py`. On reserve(12,5), Sated used 21,458 gas, handcrafted Yul used 21,481, and Huff used 21,497. The three runtimes are 76, 81 and 96 bytes respectively. The control checks returns, exact rejection data and nonpayable deployment.

## WebAssembly and CosmWasm

Install Rust 1.100.1 with the wasm32-unknown-unknown standard library. Build a scalar entry with `python -m sated build examples/portable/inventory.sated reserve --target wasm -o reserve.wasm`. Exported function run accepts unsigned i64 bit patterns and returns one i64 bit pattern. Noncanonical narrow inputs and Sated faults trap. Standalone entries support bool and unsigned types through u64. The generated Rust kernel also supports internal u128 operations. `python tools/check_wasm.py` checks real modules through Node against the scalar IR, including nested calls and narrowing.

For the stateful replay, install Binaryen 123 wasm-opt on PATH and run `bash tools/test_cosmwasm.sh /tmp/sated-cosmwasm-results`. This builds the policy with the Rust emitter, compiles both contracts with cosmwasm-std 2.3.2, lowers bulk-memory instructions and runs the final modules in cosmwasm-vm 3.0.12. Read rust.json and sated.json for costs. Append `--profiles` to repeat the replay with seven matched Binaryen configurations. At identical settings the Sated module wins both bytes and mean gas in all seven. The margins are 6–10 bytes and about 81–298 VM gas per execution. Individual scenarios include ties and losses. The standalone Wasm file and CosmWasm contract have different interfaces.

## Developer workflow comparison

Run `python tools/compare_inspection.py` with rustc, a C compiler, Node and TypeScript 5.9.3 on PATH. The harness builds the existing Sated inspection example, the Rust program and the strict TypeScript program. All three must agree on 125 valid numeric tuples and reject four invalid command lines. Reversed tolerance bounds return an explicit error value. Sated and Rust express the u16 domain in their type systems. The TypeScript CLI checks the numeric domain at the input boundary. Sated also declares the inclusion and reversed-bound rules as postconditions. The harness then changes the upper limit in each implementation from inclusive to exclusive. At (100, 90, 100) the compiled Sated program reports its failed postcondition. The Rust and TypeScript fixtures return false and the shared acceptance test catches the mismatch. Additional assertions or verification tools in those languages could enforce the same rule.

For a participant study, give each person the same task: implement inclusive tolerance bands, diagnose a reversed band, then modify the upper endpoint to be exclusive. Keep the upper-endpoint change as a separate transfer task with an updated oracle. Counterbalance the language order. Record experience, installation time, minutes until all acceptance cases pass, blocked attempts, and help used. The automated comparison measures functional completion only.
