import SatedSpec

/-! Independent specifications for the conformance fixtures. Rows include the input identity. -/
namespace Sated.Oracle

def positive (x : Byte) := decide (0 < x.val)

def staged (m : Mode) (x : Byte) : Checked Byte :=
  invoke m "staged" [fun _ => .ok (positive x), fun _ => (div8 16 x).map positive]
    (fun _ => sub8 x 1)
    [fun r => .ok (decide (r.val < 10)), fun r => (div8 8 r).map positive]

def preFault (m : Mode) (x : Byte) : Checked Byte :=
  invoke m "pre_fault" [fun _ => (rem8 8 x).map (fun r => decide (r.val = 0))]
    (fun _ => .ok x) []

def bodyFault (m : Mode) (x : Byte) : Checked Byte :=
  invoke m "body_fault" [fun _ => .ok (positive x)] (fun _ => sub8 0 x) [fun _ => .ok false]

def postOverflow (m : Mode) (x : Byte) : Checked Byte :=
  invoke m "post_overflow" [] (fun _ => .ok x)
    [fun r => (add8 r 1).map (fun s => decide (r.val < s.val))]

def child (m : Mode) (x : Byte) : Checked Byte :=
  invoke m "child" [fun _ => .ok (positive x)] (fun _ => .ok x) [fun r => .ok (decide (r.val < 7))]

def parent (m : Mode) (x : Byte) : Checked Byte :=
  invoke m "parent" [] (fun _ => child .call x) []

def flagged (m : Mode) (x : Bool) : Checked Bool :=
  invoke m "flagged" [] (fun _ => .ok (!x)) [fun r => .ok r]

def observe {α : Type} [ToString α] : Checked α → String
  | .ok v => "ok/" ++ toString v
  | .error .bounds => "bounds"
  | .error .overflow => "overflow"
  | .error .underflow => "underflow"
  | .error .divZero => "division-by-zero"
  | .error .remZero => "remainder-by-zero"
  | .error (.pre f) => "pre/" ++ f
  | .error (.post f v) => "post/" ++ f ++ "/" ++ v
  | .error .excluded => "excluded"

def observation {α : Type} [ToString α] : Metered α → String
  | .limit => "fold-limit"
  | .done value _ => observe value

-- The entry call has already spent one of the 4,096 units.
def schedule (days : Byte) : Metered Byte :=
  foldRun (fun i a fuel =>
    .done (if i % 7 < 5 then add8 a 1 else .ok a) fuel) 0 days.val 0 4095

def alternating (days : Byte) : Metered Bool :=
  foldRun (fun _ a fuel => .done (.ok (!a)) fuel) 0 days.val false 4095

def earlyFault (days : Byte) : Metered Byte :=
  foldRun (fun i a fuel => .done (if i = 3 then div8 1 0 else add8 a 1) fuel)
    0 days.val 0 4095

def nestedCost (days : Byte) : Metered Byte :=
  foldRun (fun _ a fuel => foldRun (fun _ b left => .done (.ok b) left) 0 days.val a fuel)
    0 days.val 0 4095

def bytes : List Byte := List.finRange 256

def writeRows (out : IO.FS.Stream) : IO Unit := do
  let ops : List (String × (Byte → Byte → Checked Byte)) :=
    [("add", add8), ("sub", sub8), ("mul", mul8), ("quot", div8), ("rem", rem8)]
  for (name, op) in ops do
    for a in bytes do
      for b in bytes do
        out.putStrLn s!"{name}\t{a}\t{b}\t{observe (op a b)}"
  for a in bytes do
    for b in bytes do
      out.putStrLn s!"withdraw\t{a}\t{b}\t{observe (withdraw .call a b)}\t{observe (withdraw .verifyEntry a b)}"
  let cases : List (String × (Mode → Byte → Checked Byte)) :=
    [("staged", staged), ("pre_fault", preFault), ("body_fault", bodyFault),
     ("post_overflow", postOverflow), ("child", child), ("parent", parent)]
  for (name, run) in cases do
    for x in bytes do
      out.putStrLn s!"{name}\t{x}\t{observe (run .call x)}\t{observe (run .verifyEntry x)}"
  for flag in [false, true] do
    out.putStrLn s!"flagged\t{flag}\t{observe (flagged .call flag)}\t{observe (flagged .verifyEntry flag)}"
  for x in bytes do
    let result := observation (schedule x)
    out.putStrLn s!"workdays\t{x}\t{result}\t{result}"
  for x in bytes do
    let result := observation (alternating x)
    out.putStrLn s!"alternating\t{x}\t{result}\t{result}"
  for x in bytes do
    let result := observation (earlyFault x)
    out.putStrLn s!"early_fault\t{x}\t{result}\t{result}"
  for x in bytes do
    let result := observation (nestedCost x)
    out.putStrLn s!"nested_cost\t{x}\t{result}\t{result}"

end Sated.Oracle

def main : IO Unit := do Sated.Oracle.writeRows (← IO.getStdout)
