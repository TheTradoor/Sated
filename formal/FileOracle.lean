import SatedSpec
import Lean.Data.Json

open Lean Sated

-- Split on LF; strip one CR only when it immediately precedes that LF.
def framed (bytes : List UInt8) : List ByteArray := Id.run do
  let mut lines := #[]
  let mut pending := ByteArray.empty
  for b in bytes do
    if b == 10 then
      let line := if pending.data.back? == some 13 then ⟨pending.data.pop⟩ else pending
      lines := lines.push line
      pending := ByteArray.empty
    else pending := pending.push b
  if pending.size > 0 then lines := lines.push pending
  return lines.toList

def observeFile (bytes : List Nat) : Except String Json := do
  unless bytes.all (· < 256) do throw "expected bytes"
  match fileReport 0 0 (framed (bytes.map Nat.toUInt8)) with
  | .ok (rows,total) => return Json.mkObj [("rows", toJson rows), ("total", toJson total)]
  | .error (.input row code) => return Json.mkObj [("input", toJson code), ("row", toJson row)]
  | .error (.data e) => return Json.mkObj [("err", Json.mkObj [("row", toJson e.row.val),
      ("field", toJson e.field), ("code", toJson e.code)])]

def main : IO Unit := do
  let stdin ← IO.getStdin
  let out ← IO.getStdout
  repeat
    let line ← stdin.getLine
    if line.isEmpty then break
    let result := do
      let j ← Json.parse line
      let bytes ← fromJson? j
      observeFile bytes
    match result with
    | .ok j => out.putStrLn j.compress
    | .error e => throw (IO.userError e)
