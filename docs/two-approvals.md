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

All three hosts consume `tests/release_cases.csv`. For every row they check the transaction result, the resulting approval state, the escrow balance and the beneficiary balance. A two-call row checks the effect of reverting the whole batch, including any payout made by its first call.
