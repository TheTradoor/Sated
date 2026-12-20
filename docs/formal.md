# The Lean specification

Sated 0.1.0-alpha.18 includes a handwritten, executable Lean model for byte and word arithmetic, function contracts, bounded iteration, list indexing, attendance totals, UTF-8 text, and typed row results. The same definitions that appear in the theorems generate the expected results used in conformance tests. The existing Sated interpreter and C emitter are separate implementations.

The release also checks generated theorems about user-written functions with scalar, text, record or tagged results through `sated prove`. For text inputs the generated theorem bounds UTF-8 byte length, and a kernel-checked induction relates scalar length to byte length. The generated proof for `examples/report.sated read_row` unfolds the parser and validator calls and checks the full success or error record. Its text operations implement first-delimiter splitting and checked decimal conversion. Regression tests replay the emitted definitions against fixed inputs in Lean. These proofs are separate from the handwritten model and its 70 theorems. See [Proving a scalar contract](language.md#proving-a-scalar-contract) for the translation boundary and proof replay.

## Reproduce the checks

Use the official Lean 4.19.0 toolchain, CPython 3.12 or 3.13, and a C99 compiler named `cc`. With the elan toolchain manager installed, run the following from the extracted kit:

```sh
elan toolchain install leanprover/lean4:v4.19.0
lean --version
python3 tools/check_formal.py
python3 tools/release.py --output-dir dist
```

An extracted official Lean distribution also works if its `bin` directory is on PATH. The gate checks the version and full Git commit against the pinned values. The installer uses the network. The proof, conformance and packaging commands run locally with the toolchain already installed. [Official release](https://github.com/leanprover/lean4/releases/tag/v4.19.0)

To inspect just the theorem check and its transitive axiom report:

```sh
cd formal
mkdir -p ../build/lean
lean -t 0 -DwarningAsError=true -o ../build/lean/SatedSpec.olean SatedSpec.lean
LEAN_PATH=../build/lean lean -t 0 -DwarningAsError=true Audit.lean
```

`formal/SatedSpec.lean` imports Lean’s `Init` library. It has 70 theorem declarations. The model uses ordinary Lean proofs, including simplification and case analysis. The gate builds its own fresh module, sets trust level zero, treats warnings as errors, and reads the output of `#print axioms` for each theorem. The observed dependencies are propositional extensionality (`propext`) and quotient soundness (`Quot.sound`). The audit rejects an unexpected dependency such as `sorryAx`. As a negative control, Lean must reject a proof claiming that adding 255 and 1 returns zero. [Lean proof validation](https://lean-lang.org/doc/reference/latest/ValidatingProofs/)

## What the 70 theorems say

| Theorems | Claim |
| --- | --- |
| `add_exact`, `add_overflow`, `mul_exact`, `mul_overflow` | When the mathematical sum or product fits, the byte value is exact. At 256 or above the operation faults. |
| `sub_exact`, `sub_underflow` | A subtraction returns the exact difference when the amount fits. Subtracting a larger amount faults. |
| `div_exact`, `div_zero`, `rem_exact`, `rem_zero` | For a positive divisor, quotient and remainder agree with natural-number division and modulus. A zero divisor produces the operator-specific fault. |
| `all_true_iff`, `first_false_stops`, `first_fault_stops` | A list of clauses succeeds exactly when each clause is true. The first false clause or fault prevents evaluation of later clauses. |
| `pre_false_run`, `pre_false_verify`, `pre_fault` | A false entry precondition fails an ordinary call and excludes that tuple in verifier-entry mode. An arithmetic fault while evaluating a precondition propagates in both modes. |
| `body_fault`, `post_fault`, `post_false` | A body fault propagates before postconditions run. A postcondition fault propagates. A false postcondition identifies the callee and the returned value. |
| `call_success`, `success_iff` | A call returns a value exactly when its preconditions succeed, its body returns that value, and its postconditions succeed on it. |
| `withdraw_accepted`, `withdraw_rejected`, `withdraw_conserves` | For every byte balance and amount, a positive withdrawal up to the balance returns the exact remainder. Other inputs follow the mode’s rejection rule. Every successful return satisfies `remaining + amount = original balance` in the natural numbers. |
| `fold_empty`, `fold_exhausted`, `fold_step_error`, `fold_pure` | Zero steps return the seed and preserve fuel. A positive count with zero fuel stops. The first step error propagates. When a pure step needs no extra fuel and the budget is sufficient, the result equals sequential accumulation over the index range and consumes exactly the count. |

The byte type is `Fin 256`, so a successful numeric result carries a bound. Arithmetic is performed on natural-number values and narrowed explicitly. This matters for `0 - 1` and `255 + 1`, which both fault in Sated. The contract laws quantify over arbitrary pure clause lists and bodies of the specified types. They go beyond the particular fixtures used in testing.

## What ran in three implementations

[Oracle.lean](../formal/Oracle.lean) encodes fixtures independently of the Sated parser. [Cases.sated](../formal/Cases.sated) and the shipped [withdrawal example](../examples/vault.sated) supply the executable Sated functions. A batch driver runs the functions produced by the production C99 emitter in a real native executable. This avoids starting hundreds of thousands of processes. The separate native CLI smoke test still exercises the end-user entry point.

| Domain | Calls compared across Lean, interpreter and native |
| --- | ---: |
| Five arithmetic operators × 256 left inputs × 256 right inputs | 327,680 |
| Withdrawal × 256 balances × 256 amounts | 65,536 |
| Six one-byte contract fixtures × 256 inputs | 1,536 |
| Boolean postcondition fixture × two inputs | 2 |
| Workday counting, Boolean alternation, a faulting step, and nested iteration × 256 inputs | 1,024 |
| **Total exhaustive byte/Boolean calls** | **395,778** |

The checker compares each labelled input directly. Every success must match in value. Every fault must match in kind, with matching callee and returned value where relevant. Interpreter and native faults must also agree on their source location. The Lean model has no parser locations. Output digests are recorded after the per-row comparison.

The tool makes a further **68,098 Lean/interpreter comparisons** for verifier-entry behavior across the withdrawal, contract fixtures, and fold examples. A native executable exposes ordinary calls. For instance, an invalid top-level withdrawal raises a precondition fault in native execution and excludes a tuple in the verifier. A failed precondition inside `parent` stays a fault in both contexts.

| Replay | Ordinary result | What the case catches |
| --- | --- | --- |
| `staged(0)` | Precondition failure | The first false clause suppresses division by zero in the next clause. |
| `staged(1)` | Division by zero | The entry is admitted. A later postcondition evaluates an invalid division. |
| `post_overflow(255)` | Overflow | Computing a postcondition uses the same checked arithmetic as the body. |
| `parent(0)` | Precondition failure in `child` | The outer function was admitted. Its callee violated a precondition. |
| `flagged(true)` | Postcondition failure with result `false` | A wrapped or stringified numeric zero must not replace the Boolean result. |

The nested-loop fixture uses one unit for the entry call plus `n + n²` iterations. All three executions complete at 63 and report resource exhaustion at 64. An independent calendar formula also checks the workday example for every byte input.

Run `python3 -m sated run formal/Cases.sated parent 0` to inspect one of those failures. Run `python3 tools/check_formal.py --json` to see the complete theorem inventory, per-function outcome counts, and result-stream digests.

## Wide arithmetic and typed lists

`Word` is `Fin 65536`. The word arithmetic theorems establish exact results and failure conditions for all five operators. Widening preserves every byte, and narrowing any word above 255 fails. For any element type, `index_valid` returns the element at a valid index and `index_outside` returns a bounds fault when the index is at or beyond the length. This includes every index into an empty list. `length_exact` covers all permitted lengths.

`attendance_spec` relates checked left-to-right accumulation to the mathematical sum plus a starting value. Its corollaries cover every list of word values. Starting at zero, an empty list returns zero, a sum below 65,536 returns exactly that sum, and a larger sum raises overflow. The example theorem reduces the counts 200, 180 and 260 to 640. Sated accepts lists of up to 255 items.

The wide conformance gate runs **2,062 three-way calls**. It replays identical input rows in Lean, the interpreter and production native CLIs. They cover boundary pairs and seeded word pairs, every byte widening, selected narrowings, word-list totals and lengths, and indexing of all three element types. Cases include 255 elements, index 65,535, zero, 65,535, and the first overflowing total. The gate compares fault positions and exit status between the execution backends and compares values or fault categories to Lean. See the receipt's `formal.wide` object for counts by entry and outcome. These are finite conformance vectors. The general sum and bounds properties above are checked proofs about the Lean model.

## UTF-8 and attendance rows

The Lean model decodes raw byte arrays. It rejects invalid UTF-8 and inputs above 65,535 bytes. The text theorems cover those rejection rules, scalar counts under concatenation, byte counts, and the two lengths of `José`. The row theorems specify what happens when the name is empty, when a nonempty name has a valid count, and when its count fails decimal conversion. The two concrete row proofs hold for every possible `u16` row number.

`formal/TextOracle.lean` supplies expected results for 194 byte strings. The same inputs reach four Sated entry points in the interpreter and native executables. The resulting 776 three-way comparisons include composed and decomposed names, multibyte boundaries, counts at and above 65,535, extra delimiters, truncated sequences, and seeded byte strings. Invalid input is rejected before the Sated function runs. The receipt records the vector and rejection counts under `formal.text`.

## Local module resolution and execution

The Lean definition `resolveDecl` takes the declaring module, its direct aliases, the exported names, and a reference. Five kernel-checked laws cover local lookup, qualified lookup, missing aliases, missing exports, and equality of results through two aliases of the same module. Filesystem behavior is checked by running the loader on real files, including relative imports, cycles and shared dependencies.

The release suite runs the same 194 raw vectors through both the single-file attendance example and the three-file report. Each program supplies four entry points. Its interpreter and compiled C99 output are compared to the independent Lean oracle, including invalid UTF-8. Each form adds 776 three-way calls. The JSON receipt records them under `formal.text` and `formal.modules`. The comparisons cover these inputs and the resolution proofs apply to the model.

## Whole-file attendance reports

Four theorems cover the model in `SatedSpec.lean`. `file_empty` returns zero rows and zero total. `file_first_error` shows a failing step returns the same error regardless of the remaining lines. `file_total_overflow` identifies the row where a valid count makes the total exceed 65,535. `file_exact` proves by induction that, for all valid, bounded lines whose row count and sum fit, the returned row count and total equal the mathematical length and sum plus their starting values.

`FileOracle.lean` frames raw bytes into lines and evaluates the same model. The gate compares 63 whole inputs with the public interpreter and native executable using exit status, stdout bytes and stderr bytes. It includes empty files, CRLF, final unterminated lines, invalid UTF-8, byte boundaries, malformed counts and overflowing sums. The receipt records the results under `formal.files`. Filesystem replacement and write failures are covered by OS-level tests on Linux.

## Scope of the evidence

The kernel checks the mathematical model. The conformance gate compares actual implementation results on the complete input domains listed above. Source parsing, the general expression evaluator, call budgets, C lowering, the C compiler, and machine code do not have a refinement proof in this release. The native compiler, Python runtime and test harness are part of the empirical comparison. General applications, unbounded types, and arbitrary Sated programs require additional evidence.

## Source proof receipts

Use `python -m sated prove examples/portable/voucher.sated transition --json --witness 0 true true false`. A successful receipt identifies the entry, admitted witness, source precondition locations, hashes of the normalized UTF-8 modules, kernel revision, theorem dependencies, and generated Lean hash. Ordinary proof output remains available. An excluded witness or unresolved obligation returns status 3 with an inconclusive receipt. A witnessed fault returns status 1 with a counterexample receipt. Toolchain and malformed-input errors retain the diagnostic exit status. These receipts cover source contracts. The fixed-scale arithmetic-model audit and sampled VM comparisons have separate reports.
