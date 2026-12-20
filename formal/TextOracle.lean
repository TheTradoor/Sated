import SatedSpec
import Lean.Data.Json
open Lean Sated

structure Input where
  id : Nat
  row : Nat
  bytes : List Nat
  deriving FromJson

def observation (v : Input) : Except String Json := do
  let row : Word ← if h : v.row < 65536 then pure ⟨v.row,h⟩ else throw "invalid row"
  unless v.bytes.all (· < 256) do throw "invalid byte"
  let id := ("id", toJson v.id)
  let some s := decodeText ⟨(v.bytes.map Nat.toUInt8).toArray⟩
    | return Json.mkObj [id, ("invalid", toJson true)]
  let r := readRow s row
  let (obj, count) := match r with
    | .ok a =>
      (Json.mkObj [("ok", Json.mkObj [("name", toJson a.name), ("count", toJson a.count.val)])], a.count.val)
    | .error e =>
      (Json.mkObj [("err", Json.mkObj [("row", toJson e.row.val), ("field", toJson e.field),
        ("code", toJson e.code)])], 0)
  return Json.mkObj [id, ("read_row", obj), ("count_or_zero", toJson count),
    ("scalar_length", toJson (scalarCount s)), ("byte_length", toJson (byteCount s))]

def main : IO Unit := do
  let input ← IO.getStdin
  let out ← IO.getStdout
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    let result := do
      let json ← Json.parse line
      let fixture ← fromJson? json
      observation fixture
    match result with
    | .ok json => out.putStrLn json.compress
    | .error e => throw (IO.userError e)
