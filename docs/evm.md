# Ethereum from the portable scalar IR

Build one Sated function as a pure, nonpayable Ethereum entry point. Its external name is the function's source name, including when you select an imported function by its alias. Parameters use standard ABI words for `bool`, `uint8`, `uint16`, `uint64` and `uint128`. The checked body, helpers, and contracts compile from [Sated's scalar IR](language.md#running-the-portable-scalar-ir) to strict Yul. This profile has no storage, external calls, or token operations.

## Build an artifact

Use Python 3.12 or 3.13 and native `solc` version `0.8.28+commit.7893614a` on PATH. From the checkout, install the optional Ethereum build dependency and compile the inventory example:

```sh
python -m pip install '.[evm]'
sated build examples/portable/inventory.sated reserve --target evm -o reserve.json
sated emit-yul examples/portable/inventory.sated reserve
sated emit-abi examples/portable/inventory.sated reserve --typescript > reserve.ts
```

The target uses Shanghai opcodes and the solc optimizer with 200 runs. On Linux x86-64, CI uses [this compiler binary](https://raw.githubusercontent.com/ethereum/solc-bin/gh-pages/linux-amd64/solc-linux-amd64-v0.8.28+commit.7893614a). Its SHA-256 is `9a0fb7e0db2c0641dbae1c5cc645dc686820c83af516226abb1c0a2f76636f25`. Other targets and the source prover run without these optional Ethereum dependencies.

Pass `bytecode` from the JSON to a contract creation transaction. `deployedBytecode` is the code expected at the new address. Encode calls with `abi`. For the inventory example the signature is `reserve(uint64,uint64)` and the selector is `0xd342ee0e`. The generated TypeScript file exports a literal ABI. A viem client can infer argument and result types directly:

```ts
import { encodeFunctionData } from 'viem'
import { abi } from './reserve.js'

const data = encodeFunctionData({ abi, functionName: 'reserve', args: [12n, 5n] })
```

## Rejections

The entry checks the selector, exact calldata length, canonical integer widths and booleans, and zero ETH value. A malformed call reverts with empty data. A Sated program fault reverts with the ABI error `SatedFault(uint8 code,uint32 site)`. Use the artifact's `diagnostics[site]` to get the function, relative source file, line, column, and reason. Site indices belong to the artifact that produced them. Running out of EVM gas is a separate VM failure.

| Code | Reason |
| --- | --- |
| 1 | Failed precondition |
| 2 | Failed postcondition |
| 3 | Arithmetic or narrowing overflow |
| 4 | Subtraction underflow |
| 5 | Division by zero |
| 6 | Remainder by zero |
| 7 | Sated function-call budget exhausted |

## Run the local replay

From the checkout, run the pinned local EVM. The harness creates and calls the actual compiled contracts using a local test account. It needs no RPC service, wallet setup, or network funds.

```sh
python -m pip install 'eth-tester==0.13.0b1' 'py-evm==0.12.1b1'
python tools/check_evm.py
```

To run the inventory corpus on both chains in one command, build the `sated_accounts` runner as described in the [sBPF replay](sbpf.md), set `SATED_PLATFORM_TOOLS` to the Anza toolchain, and pass the path to that runner:

```sh
python tools/check_evm.py --sbpf-runner /path/to/release/sated_accounts
```

Both VMs replay the 36 ordered pairs drawn from 0, 1, 5, 12, and the two largest `u64` values. The Ethereum harness checks arithmetic across all four widths, failure ordering, both short-circuit operators, imported contracts, high-arity calls, the shared call budget and invalid ABI inputs. It compares supported calls with the source interpreter and IR evaluator. Use `sated prove examples/portable/inventory.sated reserve --witness 12 5` for the separate source-level Lean proof.

| Shanghai measurement for this example | Result |
| --- | ---: |
| Creation bytecode | 229 bytes |
| Deployed runtime | 211 bytes |
| Deployment transaction | 98,953 gas |
| Successful transaction, `reserve(12, 5)` | 21,647 gas |
| Rejected transaction, `reserve(5, 12)` | 21,580 gas |

Gas comes from mined local transaction receipts and includes intrinsic transaction and calldata gas. The replay prints fresh measurements for the built artifact.
