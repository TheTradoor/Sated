# Language reference · 0.1.0-alpha.18

## Files, names and grammar

A module is one UTF-8 source file. The CLI normalizes LF, CRLF, and CR newlines. A diagnostic uses a 1-based line and column. A column counts decoded characters, with a tab counting as one. A `//` comment extends to the end of the line. A space, tab, or newline separates tokens. Names are case-sensitive ASCII identifiers matching `[A-Za-z_][A-Za-z_0-9]*`. Integer literals are ASCII decimal, with no sign or leading zero except `0`.

The reserved words are `fn let if else requires ensures result true false u8 bool`. Whitespace is optional between tokens when their boundaries remain unambiguous. The entry file needs at least one function. An imported file may contain just type declarations. In the following grammar, square brackets mark optional text and braces mark repetition. Quoted symbols are literal Sated tokens.

```ebnf
streamDecl   = "stream", name, "from", qualifiedName, "using", qualifiedName, ";" ;
qualifiedName = name, [ ".", name ] ;
module       = { importDecl }, { function | aggregate | streamDecl } ;
importDecl   = "import", string, "as", name, ";" ;
aggregate    = ( "record" | "variant" ), typeName, "(", params, ")" ;
function     = "fn", name, "(", [ params ], ")", "->", type,
               { "authorizes", expr, ";" }, { "requires", expr, ";" }, { "ensures", expr, ";" },
               "{", { "let", name, "=", expr, ";" }, expr, "}" ;
params       = name, ":", type, { ",", name, ":", type } ;
listElement  = "u8" | "u16" | "bool" ;
scalar       = listElement | "u64" | "u128" ;
type         = scalar | "text" | typeName | "list", "<", listElement, ">" ;
expr         = disjunction ;
disjunction  = conjunction, { "||", conjunction } ;
conjunction  = equality, { "&&", equality } ;
equality     = order, { ( "==" | "!=" ), order } ;
order        = sum, { ( "<" | "<=" | ">" | ">=" ), sum } ;
sum          = product, { ( "+" | "-" ), product } ;
product      = unary, { ( "*" | "/" | "%" ), unary } ;
unary        = "!", unary | atom, { postfix } ;
postfix      = "[", expr, "]" | ".", memberName, [ "(", [ expr, { ",", expr } ], ")" ] ;
atom         = string | number | wordLiteral | "[", listElement, ":", [expr, { ",", expr }], "]"
             | "true" | "false" | name | "result"
             | name, "(", [ expr, { ",", expr } ], ")"
             | "(", expr, ")"
             | "if", expr, "{", expr, "}", "else", "{", expr, "}"
             | "fold", name, "in", expr, "from", name, "=", expr, "{", expr, "}" ;
```

A function ends with an expression without a semicolon. Each local binding ends with a semicolon. Branches contain one expression each. Parameter and argument lists do not accept a trailing comma. Authorization clauses precede ordinary preconditions. Both are checked in source order before evaluating the body. The contextual `authorizes` clause names a caller policy. Stateful voucher adapters require it. A public mutation can explicitly declare `authorizes true;`. The host must supply authenticated roles. All `requires` clauses precede all `ensures` clauses.

## Local imports

Write `import "parser.sated" as parser;` before the first declaration. A path is a relative UTF-8 string ending in `.sated`. Use `/` for subdirectories. Both `./` and `../` are supported. Resolve each import from its declaring file. Files reached through different relative paths or symlinks share the same canonical module and the same named types.

Every declared function, type and stream is exported. Use `parser.split_row(line)` for a call, `parser.Fields` in a type annotation, and `parser.Fields(...)` for a record constructor. An imported variant constructor uses `alias.Type.tag(value)`. Local declarations keep their unqualified names. Each file has its own aliases. Imports are direct and do not re-export another file's names. A module alias cannot be reused by a function, type, parameter, local or fold binding in that file. Different modules may declare the same name. Records with identical fields declared in different files have distinct types.

Every command that runs a Sated entry uses the same module loader. The test runner resolves each suite’s source relative to its file. Select a function in the entry file by name, or a directly imported function as `alias.function`. Without an explicit entry, `verify FILE` enumerates the entry file's functions. Existing domain limits apply. Use the scalar `sample_count` example to exercise the verifier and equivalence checker on an imported call.

A project may contain up to 128 canonical modules, including its entry. A cycle is an error even when none of its functions are called. The diagnostic points to the closing import and shows the chain. A missing file points to its import. Syntax, type and runtime failures point to the original file, line and column. File labels are relative to the entry directory. A compiled executable carries these labels and can run after the sources have been moved. The build command protects every source in the graph from being overwritten.

## Types and evaluation

| Form | Input types | Result | Behavior |
| --- | --- | --- | --- |
| `+`, `-`, `*` | Two integers of one width | Same width | A result outside that width raises overflow or underflow at the operator. |
| `/`, `%` | Two integers of one width | Same width | Integer quotient rounded down, or remainder. A zero divisor raises a fault. |
| `<`, `<=`, `>`, `>=` | Two integers of one width | `bool` | Unsigned numerical order. |
| `==`, `!=` | Two values of the same type | `bool` | Exact equality or inequality. |
| `!`, `&&`, `\|\|` | Boolean operands | `bool` | Negation and left-to-right short-circuit logic. |
| `if c { a } else { b }` | Boolean condition, equal branch types | Branch type | Evaluates exactly one branch. |

Binary operators at the same precedence associate to the left. The grammar lists lower-precedence operators first. Arithmetic checks apply to each intermediate value, even inside contracts. For example, `(255 + 1) - 1` fails on the addition. Both branches of an `if` must type-check. A fault in an unselected branch stays unevaluated. Values have explicit types and there are no implicit numeric/Boolean conversions.

Parameters and local bindings are immutable. A local can read the parameters and earlier locals. Duplicate names in a function's value scope are errors. Function names occupy a separate namespace. Calls may refer to a function defined later in the same file. Arguments and ordinary binary operands evaluate from left to right. Cycles in the call graph are rejected, even if the recursive call sits in an unreachable branch.

## Words and typed lists

A `u16` holds 0 through 65,535. Write `640u16` for a word literal. Unsuffixed source numbers remain bytes. Use `x.u16` to widen a byte and `x.u8` to narrow a word. Narrowing 256 raises `u8 overflow`. The arithmetic operators require matching widths. CLI numbers use plain decimal for every width. A `u64` holds 0 through 2⁶⁴ − 1 and a `u128` holds 0 through 2¹²⁸ − 1. Add a width suffix to a source literal, such as `18446744073709551616u128`. Use `a.u128 * b.u128` for a full-width product of two `u64` inputs. Converting the result back with `.u64` checks that it fits. Native programs using wide integers require GCC or Clang with 128-bit integer support.

A `list<T>` holds 0–255 immutable elements of type `u8`, `u16`, or `bool`. Use `[u16:]` for an empty word list, `[u16: 200u16, 180u16]` for a word list, or `[bool: true, false]` for flags. The type is explicit even when the list is empty. Elements evaluate from left to right. A list can be passed, returned, bound to a local, selected by an `if`, or used as a fold accumulator. Equality compares elements in order. Nested lists are outside this version's grammar.

`xs.length` returns a byte. `xs[i]` accepts an unsigned integer index. Index zero selects the first element. An index greater than or equal to the length raises `list index out of bounds` at the opening bracket. For a CLI argument use compact spelling such as `'[200,180,260]'`, `'[]'`, or `'[true,false]'`. The shell quotes keep the list together. Spaces, trailing commas, out-of-range elements, and lists longer than 255 are rejected with exit 2. The output uses the same compact spelling.

## Text, records and variants

A `text` contains at most 65,535 UTF-8 bytes. A source literal uses double quotes and JSON escapes. The lexer rejects malformed escapes and unpaired surrogates. Equality compares the exact sequence of Unicode scalars. A composed `é` and an `e` followed by a combining accent compare unequal. A CLI text argument is passed directly as one shell argument. Source literals can contain an escaped NUL. Operating systems cannot pass an embedded NUL in a command-line argument.

| Expression on text `s` | Result |
| --- | --- |
| `s.length`, `s.byte_length` | A `u16` counting Unicode scalars or UTF-8 bytes respectively. A scalar count may differ from the number of characters a reader perceives. |
| `s.contains(d)` | A Boolean indicating whether the delimiter occurs. |
| `s.before(d)`, `s.after(d)` | Text before or after the first occurrence. For a missing delimiter the results are the whole input and empty text respectively. All three delimiter methods require exactly one Unicode scalar. |
| `s.fits_u16`, `s.to_u16` | Test or convert a canonical ASCII decimal in the range 0–65,535. Only zero may start with `0`. Signs and whitespace fail. Invalid conversion raises a runtime fault. |

Declare a named type before its first use. Its name starts with an uppercase ASCII letter. A `record` has 1–16 distinct, ordered fields of a scalar type or `text`. For `record Attendance(name: text, count: u16)`, construct `Attendance("José", 260u16)` and read `.name` or `.count`. Records of different named types cannot be substituted for each other.

A `variant` declares 1–16 distinct alternatives, each with one payload. Payloads may also be a previously declared record. For `variant ReadRow(ok: Attendance, err: RowError)`, construct `ReadRow.ok(value)` or `ReadRow.err(error)`. Use `v.is_ok` or `v.is_err` to check the active alternative before accessing its payload. Accessing an inactive alternative raises a runtime fault. Alternative names beginning with `is_` are reserved. Equality compares the active alternative and payload, or all fields for a record.

The interpreter accepts text, scalars, scalar lists and record inputs. Pass a record to `run` or as a `prove` witness using one JSON object with the declared keys and field types. Key order is free. Missing, duplicate or extra keys are errors. The native CLI accepts scalar, text and scalar-list arguments. To pass a record to native code or a variant to any entry, construct it in a Sated wrapper. Entry points may return records and variants directly. Text and aggregate output use compact JSON. A typed error returned by the program has exit status 0. Malformed UTF-8 or an oversized argument has exit status 2.

The [attendance row parser](../examples/attendance_row.sated) checks for a comma, then a nonempty name, then a canonical count, in that order. It preserves the name as supplied. An extra comma makes the count invalid. The caller supplies the row number included in an error.

## Bounded iteration

`fold day in days from total = 0 { step }` evaluates `days` and the initial `0` once, from left to right. The count accepts any unsigned integer width. The index has the same width as the count. The step runs with `day` starting at zero and ending just before the count. Each step returns the next `total`. The last value becomes the value of the whole expression. A count of zero still evaluates the initial value and skips the step.

The initial value may have any supported type. The step must return that same type. The two names are visible only inside the step and must be distinct from each other and from active value bindings. A step can use an enclosing parameter or accumulator. Checks apply to unreachable steps as well. Conditional and short-circuit evaluation still skip unused expressions. The [workday example](../examples/schedule.sated) counts Monday through Friday and skips the weekend.

Folds can appear in bodies or contracts. A function call inside a fold is permitted wherever an ordinary function call is permitted. Arithmetic faults propagate immediately. Each entered iteration spends one unit of the same 4,096-unit budget used by function entries, including iterations inside contracts or nested folds. Exhaustion produces exit 3. During verification or comparison this is an incomplete check. `fold`, `in`, and `from` are contextual and remain valid identifiers outside the matching syntax.

## Contracts and scope

1. Evaluate entry arguments, then check each `requires` clause in order.
2. Evaluate local bindings in declaration order and then the body.
3. Bind its value to `result`. Check each `ensures` clause in order and return the value.

Contracts are Boolean expressions. Preconditions can read parameters. Postconditions can read parameters and `result`. Locals are private to the body. Function calls are allowed in the body and local expressions. The contracts themselves use literals, operators, names, conditionals, and folds.

In `run` and compiled executables, the first false precondition fails the call. During exhaustive checking, a false *entry* precondition excludes that tuple. A fault while evaluating a precondition is a counterexample. Once an entry is admitted, calling another function outside its preconditions is also a counterexample. In every mode, the body and postconditions of an excluded entry stay unevaluated.

## Commands

| Command after `python3 -m sated` | Meaning |
| --- | --- |
| `init DIR` | Create a starter project in a new or empty directory. Its parent must exist. An occupied destination or a destination symlink exits 2. |
| `test [PATH]` | Run application cases on the interpreter and compiled native executable. Defaults to `tests/`. See [Writing application tests](testing.md). |
| `process FILE STREAM [INPUT] [--output PATH]` | Reduce UTF-8 lines and write the final state as JSON. A path of `-` selects stdin or stdout. |
| `check FILE` | Parse and type-check every function, validate names, and reject cycles. The command does not execute program logic. |
| `run FILE ENTRY [ARGS ...]` | Interpret one invocation. Arguments are positional and typed. Print the returned value or a diagnostic. |
| `verify FILE [ENTRY] [--max-cases N]` | Enumerate one function, or each function in source order. Stop on the first failure or incomplete check. |
| `prove FILE ENTRY [--witness VALUE ...] [--emit-lean]` | Prove a scalar, text, record or tagged-result contract with Lean. Optionally print the checked proof for replay. |
| `compare FILE LEFT RIGHT [--max-cases N]` | Check entry admission and returns for every tuple of matching parameter types. The return types must also agree. Parameter names may differ. |
| `emit-c FILE ENTRY` | Write a complete C99 translation unit to stdout. Capture it with shell redirection. |
| `build FILE ENTRY -o PATH` | Compile the emitted C with `cc -std=c99 -O2` and write a local executable. |
| `--version`, `--help` | Print the version or command help. Each subcommand accepts `--help`. |

CLI integer inputs use unsuffixed decimal spelling and lowercase `true` or `false`. Integers with a plus sign, padding or embedded whitespace are rejected. Modules are always checked before a command can evaluate an entry or emit code.

## Proving a scalar contract

`sated prove FILE ENTRY [--witness VALUE ...] [--emit-lean]` checks one function with Lean 4.19.0. It handles `u8`, `u16`, `u64`, `u128`, `bool` and `text`, literals, parameters, eager local bindings, checked integer conversions, addition, subtraction, multiplication, integer division, remainder, comparisons, boolean operators, and `if`. Select a directly imported function by its qualified entry name. Calls can target functions in the same module or its imports. These types and named records can be entry parameters. Helpers and return values can also use variants, including variants carrying records. The proof covers record constructors, field access and equality across every field. Each product must fit its declared width before division, and every evaluated divisor must be positive. The prover can discharge common quotient and rounding identities. An unresolved nonlinear obligation gives exit 3, as do folds and lists. See the [liquidity proof](sbpf.md#prove-liquidity-rounding) for an example.

Text supports exact equality and inequality, `.length` (Unicode scalar count) and `.byte_length` (UTF-8 byte count). Equality preserves the original sequence of scalars, including combining marks. The generated theorem quantifies over Lean strings of up to 65,535 UTF-8 bytes and checks the relationship between the two lengths. For `contains`, `before` and `after`, the proof checks that the delimiter has exactly one Unicode scalar and uses its first occurrence. The prover also models canonical ASCII decimal text. Guard `to_u16` with `fits_u16` when the input may be invalid. Use `examples/industry/label.sated` to try a byte-limited field.

A `PROVED` result means the generated Lean theorem holds for every input of the declared types. Preconditions can exclude an input. Every precondition that actually runs must be safe, including on excluded inputs. On an admitted input, every evaluated operation must be safe and all postconditions must hold. An empty postcondition list leaves a runtime-safety claim. Branches and boolean operators follow Sated’s short-circuit rules. The compiler and the source-to-Lean translation are outside the theorem.

An entry precondition can exclude a tuple. Once an entry is admitted, each executed call must evaluate its arguments safely, meet every callee precondition, execute the callee body safely and satisfy its postconditions. A call in an untaken branch or a skipped boolean operand consumes no budget. The generated proof checks the total against the same 4,096 function-entry budget as the interpreter. A shared helper appears once in the Lean file. The caller's proof unfolds that definition at its call sites, so an incorrect guarantee in a helper cannot justify a caller.

The default witness uses zero for numbers, false for booleans and an empty string for text. A record uses those defaults field by field. For example, try `sated prove examples/validation.sated validate --witness '{"name":"José","count":"260","has_comma":true}' 7`. If it is excluded, supply an admitted tuple with `--witness`. Both the interpreter and a separate Lean theorem check it. An interpreter fault at that input reports a counterexample (exit 1). Unsupported syntax, an excluded witness, an unclosed proof, or exhausting the prover's time budget gives `INCONCLUSIVE` (exit 3). Lean has 30 seconds per invocation by default. Use `--timeout 90` for larger contracts. A JSON receipt records the selected budget. Malformed arguments and an unavailable or mismatched Lean installation give exit 2. `verify` still enumerates small domains and prints concrete counterexamples.

Use `--emit-lean` to print the checked file on stdout. A successful proof runs at Lean trust level zero. Its axiom report must contain only standard Lean axioms from the allowlist (`propext`, `Classical.choice`, `Quot.sound`). You can check the emitted file independently with the pinned Lean installation. No Lean install is needed to run the interpreter or your compiled program.

### Tagged results

The proof checks the tag and its payload together. Constructing a variant checks the expression that supplies the payload. A tag test such as `r.is_ok` is safe on either alternative. Reading `r.ok` requires a proof that `ok` is active on that path. Branches, preconditions and short-circuit operators can establish this. Comparing two variants of the same declared type compares both tags and payloads.

Each named record becomes its own Lean structure. For a record input the theorem bounds every integer and UTF-8 field, just as it bounds a top-level argument. A variant stores a tag and one typed slot per alternative. Its constructor initializes the active slot and gives every other slot its canonical default. Reading a payload still requires a proof that the tag is active. Imported types retain their identities.

## Line streams

A declaration such as `stream attendance from empty using add_row;` connects two ordinary Sated functions. The initializer takes zero arguments and returns the state. The step takes that state, a decoded `text` line and its one-based `u16` row number. It returns a variant with exactly two tags. The `ok` payload must have the same type as the initial state. The `err` payload carries the application's error. Both callbacks may be qualified direct imports. Each callback gets a fresh budget of 4,096 function entries and fold iterations. Existing type rules govern record fields and variant payloads.

`process` runs the stream in the interpreter. `build` creates a standalone POSIX executable accepting `[INPUT|-] [--output PATH|-]`. `emit-c` emits its source. A directly imported stream can be selected as `alias.name`. Use `verify` and `compare` on individual functions with supported domains.

The reader accepts at most 65,535 lines of at most 65,535 UTF-8 bytes each, excluding LF or CRLF. A final line may lack a terminator. A bare CR, an embedded NUL and a byte-order mark are data. A trailing newline does not add a phantom row. An empty input returns the initializer's state. A blank line calls the step with empty text.

The first framing or callback error stops processing. An application error emits the complete tagged JSON on stderr and exits 1. An invalid byte sequence, overlong line, or excess row gives an input diagnostic and exits 2. Runtime faults identify the source location and row. Budget exhaustion exits 3. A fault in the initializer uses row 0.

On success the writer emits one compact UTF-8 JSON value followed by LF. A named output is written to a temporary sibling, closed and atomically renamed into place. A failed read, failed step, or failed file write preserves a previous report. The destination must be a regular file or a new name, distinct from the input, including hard links. Output symlinks are rejected. Standard output is a stream and cannot roll back a partial device write. The rename provides atomic visibility. Crash durability is outside the guarantee.

## Reading the verifier

A `u8` has 256 values, a `u16` has 65,536, and a `bool` has two. Entries with `u64`, `u128`, list, text, record or variant parameters return `INCONCLUSIVE` (exit 3) from `verify` and `compare` because this enumerator supports `u8`, `u16` and `bool` parameters. Lists constructed inside scalar-input entries are supported. Multiply the parameter domain sizes to find the number of input tuples. A parameterless function has one tuple. Tuples follow declaration order, with the last parameter changing fastest. Integers are ascending. Booleans enumerate `false` then `true`. The first witness can be replayed with `run`.

| Output | Interpretation |
| --- | --- |
| `PASS` | At least one tuple was admitted. Every admitted tuple completed and satisfied all contracts in this interpreter run. |
| `MATCH` | Both entries had the same admission decision for every tuple, completed successfully on every admitted tuple, and returned equal values. At least one tuple was admitted. |
| `COUNTEREXAMPLE` | A tuple raised a fault, failed an applicable contract, or called another function outside its contract. |
| `MISMATCH` | The compared functions disagreed on admission or returned different values. |
| `VACUOUS` | Every tuple was excluded. This fails the check. |
| `INCONCLUSIVE` | The domain or execution budget prevented a complete result. No successful claim is issued. |

An unannotated function can pass verification. In that case the observation is simply that every admitted execution completes without a language fault. A postcondition that says `true` establishes no additional property. Verification trusts the parser, type checker, interpreter and enumerator. Native code has separate differential tests.

## Limits and exit codes

| Limit | Value or behavior |
| --- | --- |
| Sated source file size | 131,072 bytes including comments and newlines |
| Functions / parameters | 128 functions per file, 16 parameters per function |
| Expressions | Parser nesting and expression tree height are each limited to 32 |
| Calls | At most 8 functions in a call chain and 4,096 total function entries and fold iterations per top-level execution, including the entry call |
| Domain | 65,536 tuples per entry or comparison by default. `--max-cases N` raises or lowers the cap. It must be positive. The full domain is counted before any precondition filtering. |
| Memory and effects | Three scalar types, bounded text and scalar lists, records, variants, local values, bounded folds, and pure calls. Functions are pure. File and standard-stream I/O occurs at an explicit stream entry. |

Exit status 0 means the command succeeded. Status 1 indicates a program fault, contract violation, divergent result, or vacuous check. Status 2 reports syntax, types, arguments, file handling, or build errors. Status 3 means evaluation ran out of budget or the domain was too large. Compiled executables use the same success, argument, contract and budget statuses. Both execution modes report file, line and column for faults in programs loaded from disk.

See [Solana sBPF](sbpf.md) for the executable ABI, supported entry types and VM checks.


## Running the portable scalar IR

The same checked source can run through a second evaluator. Try the [inventory example](../examples/portable/inventory.sated) from the project root.

```sh
python -m sated run examples/portable/inventory.sated reserve 12 5 --engine ir
python -m sated run examples/portable/inventory.sated reserve 5 12 --engine ir
python -m sated prove examples/portable/inventory.sated reserve --witness 12 5
```

The first call returns `7`. The second exits 1 at the precondition. The third asks Lean to check the source contract for every admitted pair of `u64` values. The default `run` engine is `ast`. The native and sBPF compilers still lower the checked source directly. Their output and the IR are checked against independent implementations in the release suite.

### Scalar semantics for compiler targets

| Operation | Observable behavior |
| --- | --- |
| Integers and casts | `u8`, `u16`, `u64` and `u128` range from zero to two to the power of their width minus one. A cast preserves the value if it fits the destination type. Out-of-range narrowing faults at the cast. |
| Arithmetic | Both operands have the same width. Each addition, subtraction and multiplication must fit that width before its result can be used. Integer division rounds down. Division and remainder by zero have distinct faults. |
| Evaluation | Evaluate arguments and binary operands left to right. Every local initializer runs once in declaration order, even when unused. Evaluate only the selected `if` arm. `&&` skips its right operand when the left is false, and `\|\|` skips it when the left is true. |
| Function calls | Charge a single shared 4,096-entry budget, including the top-level entry. Evaluate preconditions in order, then locals, the return expression, and postconditions in order with `result` bound. Stop at the first fault. A false clause in execution is a contract failure. An arithmetic fault inside a clause points to the operation that failed. |
| Diagnostics | A program fault exits 1, an unsupported IR construct exits 2, and budget exhaustion exits 3. Diagnostics keep the source file, line and column, including in imported helpers. |

The IR accepts checked integers, booleans, comparisons, casts, immutable locals, conditionals and acyclic calls across local modules. Lowering checks both branch arms and every statically reachable helper before execution. A reachable fold, text, list or aggregate is diagnosed at its source. Unrelated helpers can still use the full language. An IR run executes one input. Lean's supported proof fragment is described above.
