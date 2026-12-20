import FixedScale
import Lean.Data.Json

open Sated.FixedScale

private def readWord (s : String) : IO Nat := do
  let some n := s.toNat? | throw (IO.userError s!"invalid word: {s}")
  unless n < word do throw (IO.userError s!"outside u64: {s}")
  return n

/-- Each row comes from the output account or a checked rejection in LiteSVM. -/
def main (args : List String) : IO Unit := do
  let [file] := args | throw (IO.userError "expected a LiteSVM observations CSV")
  let lines ← IO.FS.lines file
  let mut counts : Std.HashMap Nat Nat := {}
  let mut seen : Array (Nat × Path) := #[]
  let mut rejects := 0
  for line in lines do
    let [ds, as_, bs, biases, observed] := line.splitOn ","
      | throw (IO.userError s!"bad VM observation: {line}")
    let d ← readWord ds
    let a ← readWord as_
    let b ← readWord bs
    let bias ← readWord biases
    let (path, predicted) := core a b bias d
    let expected := predicted.elim "reject" toString
    unless observed == expected do
      throw (IO.userError s!"VM observation {line}; model expected {expected}")
    if predicted.isNone then rejects := rejects + 1
    counts := counts.insert d (counts.getD d 0 + 1)
    unless seen.contains (d, path) do seen := seen.push (d, path)
  let scales := [0, 1, 2, 3, 4294967295, 4294967297, 4398046511103, 4398046511105,
    100000000000, 1000000000000000000, 9223372036854775808, 18446744073705357312, 18446744073709551615]
  unless counts.size == scales.length && scales.all (fun d => counts.getD d 0 == 285) do
    throw (IO.userError "incomplete fixed-scale corpus; expected 285 rows at each of 13 scales")
  let required : List (Nat × Path) := [(0, .reject), (2, .power), (3, .native), (3, .reject),
    (4294967295, .oneDigit), (4294967297, .twoDigits), (4398046511103, .twoDigits),
    (4398046511105, .general), (18446744073705357312, .twoDigits), (18446744073709551615, .general)]
  for boundary in required do
    unless seen.contains boundary do throw (IO.userError s!"missing model boundary: {repr boundary}")
  let report := Lean.Json.mkObj [("rows", Lean.toJson lines.size), ("scales", Lean.toJson counts.size),
    ("accepted", Lean.toJson (lines.size - rejects)), ("rejected", Lean.toJson rejects)]
  IO.println report.compress
