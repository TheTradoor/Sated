import SatedSpec

/-! Replay named input rows in the independent Lean semantics. -/
open Sated

def asWord (s : String) : Option Word := do
  let n ← s.toNat?
  if h : n < 65536 then some ⟨n, h⟩ else none

def asByte (s : String) : Option Byte := do
  let n ← s.toNat?
  if h : n < 256 then some ⟨n, h⟩ else none

def items {α : Type} (parse : String → Option α) (s : String) : Option (List α) := do
  if !(s.startsWith "[" && s.endsWith "]") then none else
    let xs ← if s == "[]" then some [] else
      ((s.drop 1).dropRight 1 |>.splitOn ",").mapM parse
    if xs.length ≤ 255 then some xs else none

def observed {α : Type} [ToString α] : Checked α → String
  | .ok x => "ok/" ++ toString x
  | .error .overflow => "overflow"
  | .error .underflow => "underflow"
  | .error .divZero => "division-by-zero"
  | .error .remZero => "remainder-by-zero"
  | .error .bounds => "bounds"
  | .error _ => "unexpected-contract-fault"

def observeRow : List String → Option String
  | ["widen_byte", s] => do return observed (.ok (widen (← asByte s)))
  | ["narrow_word", s] => do return observed (narrow (← asWord s).val)
  | ["total_attendance", s] => do return observed (attendanceFrom 0 (← items asWord s))
  | ["list_size", s] => do return observed (listLength (← items asWord s))
  | ["attendance_at", s, i] => do return observed (atIndex (← items asWord s) (← asWord i).val)
  | ["byte_at", s, i] => do return observed (atIndex (← items asByte s) (← asWord i).val)
  | ["bool_at", s, i] => do
    let parse := fun x => if x == "true" then some true else if x == "false" then some false else none
    return observed (atIndex (← items parse s) (← asWord i).val)
  | [op, l, r] => do
    let a ← asWord l
    let b ← asWord r
    let f ← ([("add_word", add16), ("sub_word", sub16), ("mul_word", mul16),
              ("div_word", div16), ("rem_word", rem16)] : List _).lookup op
    return observed (f a b)
  | _ => none

def main : IO Unit := do
  let input ← IO.getStdin
  let out ← IO.getStdout
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let key := line.trimRight
    match observeRow (key.splitOn "\t") with
    | some value => out.putStrLn (key ++ "\t" ++ value)
    | none => throw (IO.userError "invalid wide conformance row")
