# Why build Sated?

Suppose someone changes a threshold from `>= 80` to `> 80`. Both versions have the same types and almost the same text. A developer needs to know whether the difference matters and which input exposes it. Sated gives that question a command, an exact result, and a replayable input.

## Ideas we borrowed

| Upstream idea | Sated decision | Evidence in this kit |
| --- | --- | --- |
| Lean allows executable functions and precise statements about them to live together. | Arithmetic, conditionals, and equality have the same meaning in a Sated body and in its contracts. Parameters are immutable. | Compare the body and postcondition in `examples/vault.sated`. |
| Rattle gives functions explicit caller obligations and return guarantees. Its upstream toolchain writes contracts and proofs in AnTT. | Use `requires` and `ensures` on a function. Enforce the callee's contract even on a call made inside another function. | Run `cancel` and inspect its call to `return_seat` in `examples/booking.sated`. |
| Both projects connect a specification to executable behavior. | Give the alpha a finite input domain where a developer can check every possible input and replay a failure. Compare the interpreter with a separately implemented native lowering. | The native tests check all 65,536 withdrawal inputs against both execution paths and an independent balance rule. |

Upstream references: [Lean language reference](https://lean-lang.org/doc/reference/latest/), [Rattle language overview](https://github.com/anthropics/rattle/tree/main/rattle), [Rattle and AnTT project overview](https://github.com/anthropics/rattle).

Sated has an original front end and execution model. No Lean or Rattle compiler, parser, proof kernel, or source files are bundled. The kit now includes a separately authored Lean specification, checked using the pinned external toolchain. The `prove` command now translates straight-line functions with scalar, text or record inputs and scalar, text, record or tagged results, branches and acyclic calls across modules to replayable Lean obligations. Loops, lists and AnTT integration remain open.

## Why these constraints?

- **Finite input domains.** Two byte-sized inputs cover a complete 65,536-case domain. The limit is visible before a check begins. This makes the claims easy to inspect and reproduce.
- **Checked arithmetic.** A mistaken subtraction at zero reports the subtraction and the input. Silent wraparound would turn the same mistake into a plausible value of 255.
- **Pure expressions.** The same invocation can be replayed without restoring a database, a clock, or a wallet. The vault example is arithmetic only.
- **Two execution paths.** The Python interpreter evaluates the syntax tree. The C emitter lowers it to statements with explicit branches, temporaries, overflow checks, and contract checks. They share the front end. An independent balance oracle in the tests reduces the risk of both backends agreeing on the same error in that example.
- **Visible boundaries.** Domain limits, all-input exclusion, and genuine counterexamples have separate results. Changing a precondition so that it rejects every input cannot silently turn a broken function green.

## How a source file moves through the tools

1. `syntax.py` tokenizes the UTF-8 input, keeps locations, and builds an expression tree for every function.
2. `checker.py` resolves names, checks operator and function types, enforces contract scopes, and checks the call graph.
3. `runtime.py` interprets the checked tree. The verifier enumerates argument tuples and invokes that interpreter. The comparison command runs each candidate with its own call budget.
4. `native.py` traverses the checked tree independently and emits C99. It preserves operand and argument order by materializing intermediate values before later operations. It places short-circuited expressions inside C branches so their checks only run when selected.
5. `__main__.py` connects those stages to files, arguments, exit statuses and the system C compiler. The C toolchain, Python runtime, operating system, and hardware remain part of the trusted environment.

## What would count as “better”?

| Question | Current evidence | A meaningful next test |
| --- | --- | --- |
| Can a programmer locate a bad boundary? | The threshold example identifies input 80. The withdrawal example identifies a specific pair and source location. | Give fresh users the same bug and measure time to reproduce and fix it. |
| Does the guarantee mean what the programmer intended? | The enumerator checks the written contract over typed inputs. A weak contract can pass. | Extend the checked Lean model to the Sated expression tree and establish a correspondence for the evaluator. |
| Can we connect the languages themselves? | Lean checks the byte-arithmetic and contract laws. A differential test connects the model to both production execution paths. | Test one shared contract against an independently authored AnTT specification. |
| Does compiled behavior match source behavior? | Full-domain three-way comparisons cover all five byte arithmetic operators and withdrawal. Contract fixtures cover clause order, nesting, and faults. | Expand independent conformance cases. Establish a correctness theorem for a defined subset before claiming a verified compiler. |
| Is it faster, easier, or usable in more sectors? | The preview supplies reproducible examples. It has no head-to-head benchmark or usability study. | Pin versions, define equivalent workloads, publish the inputs, and separately measure build time, execution, verification, and user outcomes. |
| Would a chain target be useful? | There is no chain or network dependency. | First define serialization, account/state semantics, metering, and a conformance suite. Treat deployment as a separate project decision. |

The order matters. Adding `u32` to a pair of inputs immediately raises the full domain to 2⁶⁴ cases. A larger numeric type needs a different verification strategy if exhaustive checking is meant to stay practical.

## Name

**Sated** stands for **Specification, Analysis, Testing, Execution, and Diagnostics**. `requires` and `ensures` specify a function's contract. The checker analyzes names and types. The test runner compares expected behavior across the interpreter and native executable. Both execute the program. Diagnostics report the failing location or a concrete input that violates a contract. The English word *sated* means fully satisfied.
