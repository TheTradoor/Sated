# Reservation vouchers

A voucher represents one reservation. Its issuer chooses a holder when it is issued. Only that holder can redeem it. Redemption leaves a permanent record, so issuing the same ID again fails. Each deployment keeps its own ledger. Issuing the same ID on multiple chains creates independent reservations.

The Ethereum, Solana, CosmWasm and Aptos benchmark adapters compile [the same Sated transition](../examples/portable/voucher.sated). The adapter reads the current state, authenticates the caller, and invokes the policy before it writes. The holder stays fixed after issuance.

| Current state | Action | Required caller | Next state |
| --- | --- | --- | --- |
| 0 · unused | Issue to a nonzero holder | Issuer | 1 · issued |
| 1 · issued | Redeem | Recorded holder | 2 · redeemed |

Every other transition fails. Source proof and exhaustive policy check, from the project root:

```sh
python -m sated prove examples/portable/voucher.sated transition --witness 0 true true false
python -m sated verify examples/portable/voucher.sated transition
```

Lean proves the transition for every admitted input to the source function. Signed transactions exercise the Ethereum and Solana adapters. The CosmWasm VM exercises the contract with a host-supplied sender and persistent test storage.

## Ethereum

Use the toolchain from [the Ethereum guide](evm.md). Build the application from the checkout:

```sh
python tools/build_voucher.py --target evm -o voucher.json
```

Deploy the artifact's `bytecode` with zero ETH. The creating address becomes the issuer for that deployment. If a factory deploys it, the factory is the issuer. Use the artifact's ABI with these methods:

| Method | Behavior |
| --- | --- |
| `issuer()` | Returns the issuer address. |
| `issue(bytes32 id, address holder)` | The issuer records an unused ID and its holder. |
| `redeem(bytes32 id)` | The holder consumes the reservation once. |
| `voucher(bytes32 id)` | Returns the holder and numeric state. An unused ID reads as the zero address and state 0. |

The contract uses `caller()` for authorization. A policy rejection returns `SatedFault(code, site)`; use `diagnostics[site]` in the artifact to locate the source rule. Invalid calldata, a zero recipient, and ETH-bearing calls revert. A failed transaction can still cost gas.

## Solana

Use Anza platform-tools v1.57 from [the Solana guide](sbpf.md). Supply the issuer's **public key** when building the program:

```sh
export SATED_PLATFORM_TOOLS=/path/to/platform-tools
python tools/build_voucher.py --target sbpf --issuer "$ISSUER_PUBKEY" -o voucher.so
```

The ELF contains that issuer address. Pin the intended program ID in clients. The build takes only a public key. The deployment's upgrade authority remains a separate Solana setting.

Each voucher ID is a distinct program-owned account. Allocate a rent-exempt, 40-byte account with System Program `createAccount`, setting its owner to the voucher program ID. Clients can put account creation and issuance in the same transaction. A fresh account starts with zero bytes.

Pass exactly two accounts in this order for both instructions:

1. The writable voucher account.
2. The signing authority. Use the issuer for issuance and the recorded holder for redemption. A fee payer may be separate.

| Instruction data | Action |
| --- | --- |
| 8-byte little-endian tag `1`, then the 32 raw bytes of the holder's public key | Issue |
| 8-byte little-endian tag `2` | Redeem |

Read the status as a little-endian `u64` at offset 0 and the holder public key at offset 8. A redeemed account retains the holder and status 2. The program exposes no reset, close, or holder reassignment. Program rejection returns custom error 1. Failed transactions can still charge the fee payer.

## CosmWasm

The instantiating sender becomes the issuer. Each execute message carries a voucher ID, and issue also takes a validated holder address. The contract stores the holder and state under the ID; the host supplies the caller through `MessageInfo.sender`. Run the [CosmWasm comparison](comparison.md) to build five contract variants and replay the same operations. The storage keys and public JSON stay stable. New records store the validated UTF-8 holder followed by one state byte. The adapter reads legacy JSON and rewrites a record only on a successful transition. Empty recipients now receive the explicit error `empty voucher holder`.

## Replay the tests

The Ethereum and Solana jobs consume the [same ordered scenarios](../tests/voucher_cases.csv). They exercise unauthorized issuance, wrong-holder redemption, double redemption, reissuance, and independent vouchers. After each rejection, the Ethereum test compares the issuer and voucher storage slots. The Solana test compares complete voucher accounts. Both VMs also run two redemptions inside a single transaction. The second redemption fails, the first write rolls back, and the holder can still redeem in a later transaction. On Ethereum the holder in this test is a test contract. Separate Solana cases cover missing issuer and holder signatures.

Run `python tools/check_evm.py` with the [local EVM dependencies](evm.md), and run the [existing sBPF replay](sbpf.md). The Solana harness uses the same deterministic test actors for each implementation, signs transactions with those test keypairs, and creates voucher accounts using the System Program. Neither replay needs an external wallet or RPC endpoint.

The CosmWasm replay also includes a hand-factored Rust control. Run `bash tools/test_cosmwasm.sh OUTPUT --profiles` to save per-transaction VM gas, full-module sizes and separate successful-issue, successful-redeem and rejection cohorts. The default uses Binaryen `-Oz`. All ports use the same serialization, storage access, address checks and fixtures for a given profile.

The [two-approval release](two-approvals.md) exercises actual funded balances and two authenticated roles with a second shared policy.
