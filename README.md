# Sated

**Specification, Analysis, Testing, Execution, and Diagnostics**

Language preview candidate · 0.1.0-alpha.18

In English, *sated* means fully satisfied. In Sated, a function contract describes what a successful call must satisfy.

Write a rule next to the function that implements it. Run it on one input, check every input of a small type, prove a contract with Lean, or compare two implementations and get the first value where they disagree.

Sated source lives in `.sated` files. This kit includes the language grammar, type checker, interpreter, finite-domain verifier, equivalence checker, and compilers for host executables, Solana sBPF v3, standalone scalar WebAssembly and pure Ethereum contracts. The tools are written in Python. Programs use Sated syntax. The native executable runs on its own after compilation.

Build the 14-operation finance example with `sated build examples/solana/finance.sated dispatch --target sbpf -o finance.so`. The vault path uses 54 CU in the pinned LiteSVM replay. Across all 14 operations the dispatcher averages 174.904 CU against Rootbit’s 238.478 on release and 174.815 against 238.360 on development. Fee schedules average 271.735 CU against Rootbit’s 471.424 on release. Full-width release liquidity has P95 449 CU on 5,000 inputs. See the [toolchain setup, measurements and replay commands](docs/sbpf.md).

Read the [cross-target benchmark and reproduction guide](docs/comparison.md) for signed Solana vouchers, Solidity, Vyper, Yul, Huff, CosmWasm, Aptos Move and the cross-language inspection task.

For live compiler errors while editing, see the [Neovim setup and edit-and-fix example](docs/editor.md).

The [stock reservation HTTP API](docs/stock-api.md) compares a Sated service, handwritten Rust and a direct PostgreSQL function on durable inventory updates, retries and concurrent requests.


## Run the same reservation on Ethereum and Solana

[Inventory](examples/portable/inventory.sated) takes two `u64` quantities and checks that the request fits. On Ethereum, `reserve(12, 5)` returns the ABI word for 7. A request for 12 out of 5 reverts at the source precondition. Install the EVM extra and the pinned Solidity compiler, then build from this checkout:

```sh
sated build examples/portable/inventory.sated reserve --target evm -o reserve.json
sated emit-abi examples/portable/inventory.sated reserve --typescript > reserve.ts
```

The JSON contains deployment bytecode, runtime bytecode, the ABI and a source location for each contract fault. The same source also builds with `--target sbpf`. See [Ethereum setup, local replay and gas measurements](docs/evm.md).

## Release funds with two approvals

The [funded release](docs/two-approvals.md) uses one Sated rule on Aptos, CosmWasm, Ethereum and Solana. The Aptos package holds native APT until two distinct configured accounts approve. Its signed local replay checks escrow and wallet balances, including transaction fees and rollback of a batch that attempted a payout.

## Issue and redeem a reservation voucher

The [reservation voucher](docs/vouchers.md) runs on Ethereum, Solana, CosmWasm and a local Aptos Move VM. Its issuer assigns each voucher to a holder. The holder can redeem it once, and the voucher ID stays consumed. All four adapters compile the same Sated policy and test unauthorized calls against persistent state in their local VMs.

## Try it from this repo

On Linux with Python 3.12 or 3.13, clone the repo and install the CLI in a virtual environment. Install a C99 compiler named `cc` if you want to build native executables or run the two-backend test runner.

```sh
git clone https://github.com/TheTradoor/Sated.git
cd Sated
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
sated init hello-sated
cd hello-sated
sated run src/main.sated double 21
sated test
```

That first call prints `42`. Try changing the expected answer to `43` in `tests/main.satedtest` and rerun the suite. You'll get the line number and the actual answer from each backend. Set it back to `42` to get three passing cases.

## Prove a rule over two 16-bit inputs

Can shipping an order create or lose stock? The [shipping example](examples/shipping.sated) accepts a shipment that fits and promises that the remaining stock plus the shipment equals the starting stock. The two counts have 4,294,967,296 possible combinations. With the pinned Lean 4.19.0 toolchain on your PATH, run this from the repo root.

```sh
sated prove examples/shipping.sated after_shipment --witness 120 35
sated run examples/shipping.sated after_shipment 120 35
```

The first command checks the translated contract for every typed input and confirms that at least one input is admitted. The second prints `85`. To inspect and replay the proof, add `--emit-lean > Shipping.lean` to the first command and run `lean -t 0 Shipping.lean`. The [language reference](docs/language.md#proving-a-scalar-contract) lists supported expressions and explains an inconclusive result.

## Prove a call to another function

In [booking.sated](examples/booking.sated), `cancel` calls `return_seat` only when a booking exists. Returning a seat needs an open-seat count below 255. From the repo root, run:

```sh
sated prove examples/booking.sated cancel --witness 254 true
sated verify examples/booking.sated cancel
sated prove examples/failures/unguarded_cancel.sated cancel --witness 255 true
```

The first command proves the contract over all 512 typed inputs. The second counts 511 admitted and one excluded. With 255 open seats and no booking, cancellation leaves the count at 255 and never calls the helper. The last command deliberately drops the caller's guard. It exits 1 and identifies the failed precondition in `return_seat`. With a passing witness, that broken caller still cannot earn a proof.

## Prove both sides of a stock reservation

An order for the last four units succeeds with `{"ok":0}`. An order for six units when four are available returns `{"err":2}`. In [stock.sated](examples/industry/stock.sated), `reserve` promises the right tag and the exact number in it. Its caller, `backorder`, checks the tag before reading the shortage.

```sh
sated prove examples/industry/stock.sated reserve --witness 4 4
sated prove examples/industry/stock.sated backorder --witness 4 6
```

Each proof covers all 4,294,967,296 pairs of 16-bit quantities. To see what a failure looks like, try either of these:

```sh
sated prove examples/failures/reservation_boundary.sated reserve --witness 4 4
sated prove examples/failures/inactive_reservation.sated remaining --witness 4 6
```

The first reports the wrong tag at exact stock, `{"err":0}`. The second points to the caller reading `.ok` on an `err` result. Both exit 1.

## Prove a UTF-8 field fits

A label has room for 24 bytes. Six 📦 characters fit exactly. Add a space and the field is too long. The label contract preserves every accepted string and returns the exact error code for an empty or oversized label.

```sh
sated prove examples/industry/label.sated check_label --witness 'Paket 📦'
sated prove examples/industry/inspection.sated inspect --witness 100 110 90
sated prove examples/failures/label_width.sated fits --witness 'ééé'
```

The first proof covers every valid Sated text input. The second covers every combination of reading and tolerance bounds, including the configuration error `{"err":"reversed_bounds"}`. The last command exits 1. Three `é` characters take six UTF-8 bytes, so counting characters lets an oversized value through a four-byte field.

## Prove which row needs fixing

If the count on row 42 is `65536`, the importer must report row 42, the field `count`, and the code `invalid_u16`. A valid row like `José,260` must preserve the name and return the number 260. Both are part of one contract on the [three-module row reader](examples/report.sated).

```sh
sated prove examples/report.sated read_row --witness 'José,260' 7
sated run examples/report.sated read_row 'José,65536' 42
sated prove examples/failures/wrong_error_row.sated check_count --witness '65536' 42
```

The proof covers every valid input line and every 16-bit row number. The second command returns `{"err":{"row":42,"field":"count","code":"invalid_u16"}}`. The last command checks a version that always blames row 1. It exits 1 and prints the incorrect record.

## Try it on a real rule

From the repository root, run `sated test examples/industry` to exercise three small apps on both backends. [Stock reservations](examples/industry/stock.sated) return the remaining stock or a typed shortage. [Batch inspection](examples/industry/inspection.sated) checks whether a measurement falls inside an inclusive tolerance band. The suites cover exact stock, an empty bin, both tolerance boundaries, a reversed range and Unicode label limits.

## Install the `sated` command

From the extracted release on Linux, install the portable CLI into a directory on your PATH. The launcher uses `python3` (3.12 or 3.13).

```sh
install -Dm755 sated.pyz "$HOME/.local/bin/sated"
export PATH="$HOME/.local/bin:$PATH"
sated --version
sated init hello-sated
cd hello-sated
sated run src/main.sated double 21
sated test
```

The last two commands print `42` and a summary with three passing cases. The test command needs a C99 compiler named `cc`.

## Run the portable CLI without installing it

Extract the release ZIP and open the folder containing `sated.pyz`. With Python 3.12 or 3.13, run these commands:

```sh
python3 sated.pyz init hello-sated
cd hello-sated
python3 ../sated.pyz run src/main.sated double 21
python3 ../sated.pyz test
```

The program prints `42`. The test runner checks `0 → 0`, `21 → 42`, and `255 → 510` in the interpreter and native executable. Its summary is `3 passed, 0 failed, 3 cases run`. Install a C99 compiler named `cc` on PATH for the test command. Creating the project and running the interpreter need only Python.

The starter includes `src/main.sated`, `tests/main.satedtest`, and a README that walks through a failing expectation. Choose a new directory or an empty one. If it already contains files, `init` exits 2 and keeps them intact. Put quotes around directory names with spaces.

## Run Sated from any project folder

The source ZIP includes `sated.pyz`, a single-file CLI. The local release gate also writes this file separately as `Sated-0.1.0-alpha.18.pyz`. Keep the file anywhere and pass it to Python 3.12 or 3.13. The interpreter and verifier need only Python’s standard library. A native build also needs a C99 compiler named `cc`.

From the extracted ZIP, try the included workday calculator:

```sh
python3 sated.pyz run examples/schedule.sated workdays 14
python3 sated.pyz verify examples/schedule.sated workdays
```

The first command prints `10` for a two-week period starting on Monday. The second checks every period length from 0 to 255 days. To use the CLI in another folder, pass the path to the downloaded CLI and the path to your own source file.

## Total attendance across a list

Three counts of 200, 180, and 260 add up to 640. The example takes a `list<u16>` and returns a checked 16-bit total. Pass the list as one quoted argument.

```sh
python3 sated.pyz run examples/attendance.sated total_attendance '[200,180,260]'
python3 sated.pyz build examples/attendance.sated total_attendance -o attendance
./attendance '[200,180,260]'
```

Both commands that run the program print `640`. An empty list returns `0`. A total of `65535` fits. Adding one more reports `u16 overflow` at the addition. To look up a count, run `python3 sated.pyz run examples/attendance.sated attendance_at '[200,180,260]' 2`. It prints `260`. Index 3 reports a bounds fault. The full example is in [attendance.sated](examples/attendance.sated).

## Parse an attendance row

From a checkout, run the same row in the interpreter and a standalone executable:

```sh
python3 -m sated run examples/attendance_row.sated read_row 'José,260' 7
python3 -m sated build examples/attendance_row.sated read_row -o read-row
./read-row 'José,260' 7
./read-row 'José,65536' 7
```

Both successful parses print `{"ok":{"name":"José","count":260}}`. The last call prints `{"err":{"row":7,"field":"count","code":"invalid_u16"}}`. The program returns a typed value in both cases. A caller can inspect `.is_ok` before reading `.ok.count`. Try `scalar_length` and `byte_length` with the single argument `'José'` to see the difference between four Unicode scalars and five UTF-8 bytes. See [the complete example](examples/attendance_row.sated).

## Split the program across local files

The [parser](examples/parser.sated) splits a line, the [validator](examples/validation.sated) checks its fields, and the [report](examples/report.sated) connects them. From the extracted kit, run:

```sh
python3 sated.pyz check examples/report.sated
python3 sated.pyz run examples/report.sated read_row 'José,260' 7
python3 sated.pyz verify examples/report.sated sample_count
python3 sated.pyz compare examples/report.sated sample_count expected_count
python3 sated.pyz build examples/report.sated read_row -o read-row
./read-row 'José,65536' 7
```

The interpreted call returns `{"ok":{"name":"José","count":260}}`. The executable returns `{"err":{"row":7,"field":"count","code":"invalid_u16"}}` for the overflowing count. To inspect the C translation, run `python3 sated.pyz emit-c examples/report.sated read_row`. Imports resolve relative to the file that contains them, so an absolute path to the entry file also works from another directory.

## Read an entire attendance file

Save three attendance rows and process them with the CLI from the extracted kit.

```sh
printf 'José,260\nAyu,180\nBima,200\n' > attendance.txt
python3 sated.pyz process examples/attendance_file.sated attendance attendance.txt
python3 sated.pyz build examples/attendance_file.sated attendance -o attendance
./attendance attendance.txt --output report.json
cat report.json
```

Both runs produce `{"rows":3,"total":640}`. Omit the input path to read from standard input. Omit `--output` to print the report. An empty file produces `{"rows":0,"total":0}`.

```sh
printf 'José,260\nAyu,65536\n' | ./attendance --output report.json
```

This exits with status 1 and writes `{"err":{"row":2,"field":"count","code":"invalid_u16"}}` to standard error. The previous report still contains 640. A valid count that would push the running total above 65,535 reports `total_overflow` on the offending row. The [Sated application](examples/attendance_file.sated) defines how to accumulate rows and which errors to return.

## Test your Sated app

From the extracted ZIP, run the included attendance suite with Python 3.12 or 3.13 and a C99 compiler named `cc` on PATH.

```sh
python3 sated.pyz test tests/
```

Expect `4 passed, 0 failed, 4 cases run`. Every case runs in the interpreter and a compiled executable. The runner also checks the output file for each stream case. Change the expected total on line 3 of [attendance.satedtest](tests/attendance.satedtest) from 640 to 641 to see the case name, location, and both actual results. Put it back to 640 to pass again. See [Writing application tests](docs/testing.md) for the format and a pure-function example.

## Your first five minutes

Extract the ZIP. Open a terminal in the extracted folder containing this README. Use Python 3.12 or 3.13. The interpreter, verifier, and comparison tool use only the standard library. On Windows, use `py -3.12` in place of `python3` if that is how Python is installed. The tested operating system for this preview is Linux x86-64.

Run these from the same folder:

```sh
python3 -m sated --version
python3 -m sated check examples/vault.sated
python3 -m sated run examples/vault.sated withdraw 100 40
python3 -m sated verify examples/vault.sated withdraw
```

The third command prints `60`. The fourth prints:

```text
PASS withdraw: 32640 admitted, 32896 excluded, 65536 total
```

Here is the whole withdrawal function:

```sated
fn withdraw(balance: u8, amount: u8) -> u8
    requires amount > 0 && amount <= balance;
    ensures result + amount == balance;
{
    balance - amount
}
```

- `fn` defines a function. `balance` and `amount` are its inputs. Each `u8` is a whole number from 0 to 255, inclusive. The arrow gives the return type.
- `requires` sets the rule a caller must meet. A caller may withdraw a positive amount up to the available balance.
- `ensures` sets the rule the function promises. Adding the withdrawal back to the returned balance must recover the starting balance.
- The final expression inside the braces is the returned value. Both the interpreter and compiled program check the contracts at runtime.
- There are 256 × 256 possible pairs. Of these, 32,640 meet the entry rule and complete with the promised result. The other 32,896 are reported as excluded. With balance 0, for instance, the function admits no withdrawal.

## Catch a real mistake

`examples/failures/off_by_one.sated` adds an extra unit after subtracting the withdrawal. Run:

```sh
python3 -m sated verify examples/failures/off_by_one.sated withdraw
python3 -m sated run examples/failures/off_by_one.sated withdraw 1 1
```

Verification stops at `balance=1, amount=1`. Subtracting the full balance should leave 0. The buggy body returns 1, so its postcondition fails. The second command replays the exact input. Both commands deliberately exit with status 1. Edit the body to return `remaining` and rerun verification.

## Compare two ways to implement a rule

One sensor function rounds down using division and multiplication. Another subtracts the remainder. Run:

```sh
python3 -m sated compare examples/sensor.sated bucket bucket_by_remainder
```

The functions produce the same value for all 256 sensor readings. Try two similar-looking threshold functions:

```sh
python3 -m sated compare examples/failures/threshold.sated intended candidate
```

Sated reports `MISMATCH (80): intended=true, candidate=false`. Both functions type-check. Replacing `>=` with `>` changed exactly what happens at the threshold. Comparison can also detect when one function accepts an input and the other rejects it.

## Write a program of your own

Save the block below as `passes.sated` in this folder. A guest pass adds one visit to a counter. At 255 the caller must stop, because another visit would overflow the counter.

```sated
fn visit(count: u8, guest: bool) -> u8
    requires !guest || count < 255;
    ensures if guest { result > count } else { result == count };
{
    let next = if guest { count + 1 } else { count };
    next
}
```

```sh
python3 -m sated run passes.sated visit 3 true
python3 -m sated verify passes.sated visit
```

Expect `4`, then `511 admitted, 1 excluded, 512 total`. Try removing the precondition. The verifier finds `count=255, guest=true` and points at the overflowing addition. Also try changing `count + 1` to `count + 2`. The rule `result > count` by itself allows increments larger than one. A rule for exactly one additional visit can say `result == count + 1` in the `guest` branch.

## Build and run a native executable

With a C99 compiler available as `cc` on Linux or a compatible Unix host:

```sh
python3 -m sated build examples/vault.sated withdraw -o withdraw
./withdraw 100 40
```

The executable prints `60`. To inspect the generated C or compile it yourself:

```sh
python3 -m sated emit-c examples/vault.sated withdraw > withdraw.c
cc -std=c99 -O2 withdraw.c -o withdraw
```

The output path passed to `build` must have an existing parent folder. Successful builds replace an existing output file. A failed compile preserves it. Each executable has one entry. Function entries accept arguments in declaration order. Stream entries accept an input path and an optional output path.

## Check the Lean proofs yourself

Lean checks 70 theorems covering text decoding, row results, byte and word arithmetic, conversions, function contracts, bounded iteration, list indexing, and attendance totals. The gate compares 395,778 byte and Boolean calls across Lean and both Sated backends. Another 2,062 comparisons exercise wide arithmetic and lists through the native command-line executables, including every byte-to-word widening and reproducible boundary and generated cases. The text oracle adds 776 comparisons across four entry points, including malformed and truncated UTF-8. The same oracle runs another 776 comparisons on the three-file report, and a separate file oracle checks 63 complete input streams. That makes 399,455 three-way comparisons. Five theorems cover module resolution and four cover file reports.

Install the toolchain pinned in `lean-toolchain` and make `lean` and `cc` available on PATH. From this folder:

```sh
python3 tools/check_formal.py
```

The interpreter still runs with Python alone. See [Formal specification and evidence](docs/formal.md) for theorem statements, examples of failure behavior, the comparison domains, and instructions for reproducing the proof check separately.

## Before handing anyone a build

From the project root on Linux with Python, `cc`, and pinned Lean 4.19.0:

```sh
python3 tools/release.py --output-dir dist
```

The gate creates a candidate ZIP, extracts it into a clean directory, and runs the tests and example commands there. It writes the distributable ZIP, a standalone CLI and a JSON check receipt after they pass. A skipped test fails the gate. See [Release checks](docs/release.md) for coverage and failure behavior.

## Where to go next

| File | What it answers |
| --- | --- |
| [Language reference](docs/language.md) | Which programs are valid? What happens at boundaries? What does each command check? |
| [Development roadmap](docs/roadmap.md) | Which capabilities would let a developer build a larger application, and how will we test them? |
| [Design and scope](docs/design.md) | What came from Lean and Rattle/AnTT? What does this preview establish? What would justify expanding it? |
| [Release checks](docs/release.md) | Which checks guard a candidate? How do I reproduce or interpret the results? |
| [Examples](examples/) | Try balance arithmetic, seat reservations, sensor bucketing, and deliberately broken programs. |

The preview has its own syntax and semantics. It supports pure functions and command-line programs that reduce UTF-8 lines into a JSON report. Lean now checks properties of the formal arithmetic and contract model. A correctness proof of the native backend, heap-managed applications, and on-chain deployment remain future work.
