# Two approvals for a funded release

A funder locks a fixed amount for a named beneficiary. Two distinct authorized accounts must approve the release. Either can go first. The second approval pays the beneficiary in the same transaction and leaves the contract in its terminal state. This example has a fixed beneficiary and no recovery or cancellation operation. A beneficiary contract that refuses payment can therefore keep the funds locked.

The shared policy is `examples/portable/release.sated`. Each host authenticates the sender and supplies two role flags to the compiled policy. Its three postconditions specify which approval each resulting state records. The separate trace theorem proves that reaching the paid state requires two distinct identities in the history of accepted approvals, given distinct configured identities. The adapter tests check the identity mapping, balances and host rollback.

| State | Meaning | Accepted next approval |
|---|---|---|
| 0 | Funded, no approvals | Either configured approver |
| 1 | First role approved | Second role |
| 2 | Second role approved | First role |
| 3 | Paid | None |

## Build and replay

Run these commands from the repository root with the toolchains pinned in the conformance workflow.

```sh
python -m sated prove examples/portable/release.sated approve --witness 0 true false --json
lean formal/TwoApprovals.lean
python -m unittest tests.test_two_approvals
python tools/build_release.py --target evm -o /tmp/two-approvals.json
python tools/check_release_evm.py /tmp/two-approvals.json
bash tools/test_cosmwasm.sh /tmp/sated-cw --profiles
```

On Ethereum, append the ABI encoding of `(address first, address second, address payee)` to the creation bytecode and supply the deposit as the transaction value. Call `approve()` with zero value. The payout amount is the original deposit. The EVM runner checks a refusing beneficiary and both intermediate and terminal state after failed transactions.

On Solana, the build takes `--target sbpf --first KEY --second KEY --payee KEY --escrow KEY --amount LAMPORTS` and `-o program.so`. The four public keys must be distinct. Provision the specified program-owned, non-executable escrow account with eight zero-initialized bytes and enough lamports for the payout plus its rent-exempt reserve. The instruction has empty data and three accounts in order: writable escrow, signing approver and writable beneficiary. The LiteSVM replay runs inside `tools/test_sbpf.sh` and leaves the reserve in the escrow.

On CosmWasm, instantiate with the three address strings and one nonzero coin denomination. An execute message of `{}` submits the caller's approval. A query of `{}` returns the state. The replay executes the compiled module in cosmwasm-vm. MultiTest handles bank transfers and atomic batches. These are separate local ledgers.

All four hosts consume `tests/release_cases.csv`. For every row they check the transaction result, the resulting approval state, the escrow balance and the beneficiary balance. A two-call row checks the effect of reverting the whole batch, including any payout made by its first call.

## Native APT escrow and matched comparisons

The Aptos package stores a single `Coin<AptosCoin>` inside a resource under the funder's address. The funder signs `open(first, second, payee, amount)`. Each approver signs `approve(funder)`. Only the configured payee receives the coin. The resource remains after payout, so the same funder cannot reset the escrow or open another one in this module. The package declares an immutable upgrade policy. Losing an approval key before payout can leave the deposit locked.

Build from the repository root using Aptos CLI 9.7.0 and the framework revision pinned in the workflow. The package builder requires an unused destination and an existing local framework checkout. The checkout remains a build dependency of the package.

```sh
git clone https://github.com/aptos-labs/aptos-framework.git .move-framework
git -C .move-framework checkout 4f0d278f806da6d7006f98f43a66f774f07e4d37
python tools/build_release.py --target aptos -o /tmp/funded-aptos --framework .move-framework --address 0xcafe
aptos move compile --package-dir /tmp/funded-aptos
sha256sum -c tests/funded/frozen.sha256
python tools/compare_funded_move.py .move-framework > funded-move.json
python tools/check_funded_workflow.py .move-framework > funded-workflow.json
python tools/compare_funded_cw.py /tmp/funded-cw > funded-cw.json
```

The last command uses Rust 1.100.1, the `wasm32-unknown-unknown` target, both checked-in Cargo lockfiles and Binaryen 123. CI publishes both benchmark-address Move modules, the transaction receipts and all 42 candidate Wasm modules (some are byte-identical). The Rust controls use the same CosmWasm entry points, asset, storage format and settlement logic as the generated Rust. Rust does not run inside the Aptos VM in this comparison.

The primary corpus has 13 transactions and the holdout has 12. Both include rejected batches. In the large-deposit group a call provisionally pays 999,983 units, the next call in the same transaction rejects, and the escrow retains all 999,983. A later valid approval pays the beneficiary once. The Aptos runner reads the escrow resource and five native wallet balances after each transaction, and charges the signing account exactly `receipt.gas_used * gas_unit_price` even on abort. The CosmWasm runner checks the escrow, beneficiary, funder and all other signing roles after each approval, using the VM and MultiTest's transactional bank. Its gas measures guest execution and metered host calls. Bank dispatch and chain transaction fees are outside that meter.

The Sated and handwritten Move packages share the same native asset adapter and are published at the same address in separate genesis sessions. The protocol fixes invalid opening configurations, deposits, account roles, transaction order, expected state and payout. The Rust controls use tuple matching, a state-first branch and a bit mask. All three compete across the seven committed Binaryen profiles. Selection minimizes total primary VM gas, breaking ties by module size and name, before replaying the holdout. Two additional handwritten challengers use a combined invalid-bit mask or a selected opposite role. The report preserves the preregistered three-control ranking and separately selects the fastest among all five handwritten implementations. The table-driven compiler recognizes the complete four-transition relation before emitting bit operations. A change to an admission or successor falls back to general policy lowering.

### PR #20 reference measurements

In PR #20 both packages compiled to the same 967-byte Move module (SHA-256 `8a6039f3e7087a9dce9e7d5f4648dbf40b74b607010a958eb7d5edf866711741`). Each paid 20,211 gas to publish, 4,890 per valid opening, 30,330 for the 13 primary approvals and 40,074 for the 12 holdout approvals. Each of the 25 transaction gas receipts tied individually. Before the compiler recognized the two-flag transition table, Sated produced a 1,061-byte module and used two additional gas units on each corpus.

### PR #20 CosmWasm reference

On the original JSON-storage host, the fastest preregistered Rust combination was the bit-mask implementation under `-O3 -Oz --converge`. Sated emitted the same 154,731-byte Wasm (SHA-256 `c27ecaddfdbdf750fabdca0f736264d6205a9bf7465b125184bd25cf43fd0bd2`). Each used 379,472,051 guest gas on the primary corpus and 326,618,350 on the holdout. Before lowering the two flags directly, the best Sated build used 379,497,466 and 326,645,030 respectively, and occupied 154,771 bytes. For the separate ranking that also includes the two exploratory controls, see `selected.strongest_measured_rust` and `strongest_comparisons` in the `funded-cosmwasm` CI artifact.

## Profiling the funded release

The same 13 primary transactions select each implementation and compiler profile. The same 12 additional transactions check the selection on the previously published second corpus. New runs include a paired comparison on today's shared host and a separate comparison against the exact main-branch PR #20 artifacts. `tests/funded/baseline-pr20.json` records the original artifact digests, raw case IDs, publication and opening costs. The `pr20` fields use the original case IDs and order.

Each Aptos receipt includes the VM's fee statement, with execution gas, I/O gas, storage fees in octas and any refund. The ledger charges the receipt's total gas. Separately rounded gas components can differ from that total. In the original 13 transactions, storage accounted for 2,949,600 octas at 100 octas per gas unit. The first valid payout in the forward sequence cost 108 gas; a failed two-call payout batch from the new signer cost 5,030, including 491,600 octas of storage fees.

The additional `--primary-store` replay holds native APT in the primary store of a fresh on-chain signer. Only the module can access its signer capability. The runner independently queries the vault's APT balance after every approval, including failed payout batches. This benchmark fixture pays the recorded principal once. A third party can transfer additional APT to that address, which the fixture leaves there. It costs more to open this layout, so the regular package builder continues to emit the embedded-coin contract. Compare opening and publishing separately when interpreting its approval fees.

On CosmWasm, the runner also measures the VM's internal and external gas deltas around each contract call and checks their sum against the change in gas remaining. The two-call transaction includes both executions whenever the first succeeds. Every approval previously decoded all three addresses and the coin and serialized the entire escrow. Fresh instances now assign immutable roles and store a payout separately. An accepted approval updates one state byte. Only the final approval reads the payment. The same adapter is used for all five handwritten Rust controls. Existing JSON-format escrows keep their original state, signer order and payout format.

## Developer change task

The production policy permits either role to start. The frozen maintenance task restricts the first approval to one designated role in temporary copies. Moving the existing Sated policy to Aptos required zero edits to its nine nonblank, noncomment source lines. The new Move asset adapter accounts for 30 such lines, shared by both Aptos implementations. The original CosmWasm adapter accounted for 85. The current source counts are in the workflow receipt. The handwritten Move policy has six lines and the three preregistered Rust policies have seven to eight.

For this change, every implementation adds one guard in one policy file. Sated regenerates both target policies from that edit. Maintaining independent handwritten Move and Rust policies requires changing two files across the targets. Tests execute all 1,024 typed inputs against an independent four-entry admission table before and after the change. Of the original four accepted inputs, exactly three remain accepted. The eight compiled implementations make 4,096 Move decisions and 12,288 Rust decisions across both versions. These are reproducible implementation counts. No human completion times or learning-curve measurements were collected.
