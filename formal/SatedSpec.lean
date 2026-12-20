import Init

/-! Executable specification of checked Sated byte arithmetic and function contracts. -/
set_option autoImplicit false

namespace Sated

abbrev Byte := Fin 256

inductive Fault where
  | overflow | underflow | divZero | remZero | bounds
  | pre (callee : String)
  | post (callee actual : String)
  | excluded
  deriving Repr, DecidableEq

abbrev Checked (α : Type) := Except Fault α

def narrow (n : Nat) : Checked Byte :=
  if h : n < 256 then .ok ⟨n, h⟩ else .error .overflow

def add8 (a b : Byte) := narrow (a.val + b.val)
def mul8 (a b : Byte) := narrow (a.val * b.val)

def sub8 (a b : Byte) : Checked Byte :=
  if b.val ≤ a.val then .ok ⟨a.val - b.val, Nat.lt_of_le_of_lt (Nat.sub_le ..) a.isLt⟩
  else .error .underflow

def div8 (a b : Byte) : Checked Byte :=
  if b.val = 0 then .error .divZero
  else .ok ⟨a.val / b.val, Nat.lt_of_le_of_lt (Nat.div_le_self ..) a.isLt⟩

def rem8 (a b : Byte) : Checked Byte :=
  if h : b.val = 0 then .error .remZero
  else .ok ⟨a.val % b.val, Nat.lt_trans (Nat.mod_lt _ (Nat.pos_of_ne_zero h)) b.isLt⟩

theorem add_exact (a b : Byte) (h : a.val + b.val < 256) :
    add8 a b = .ok ⟨a.val + b.val, h⟩ := by simp [add8, narrow, h]

theorem add_overflow (a b : Byte) (h : 256 ≤ a.val + b.val) :
    add8 a b = .error .overflow := by simp [add8, narrow, Nat.not_lt.mpr h]

theorem mul_exact (a b : Byte) (h : a.val * b.val < 256) :
    mul8 a b = .ok ⟨a.val * b.val, h⟩ := by simp [mul8, narrow, h]

theorem mul_overflow (a b : Byte) (h : 256 ≤ a.val * b.val) :
    mul8 a b = .error .overflow := by simp [mul8, narrow, Nat.not_lt.mpr h]

theorem sub_exact (a b : Byte) (h : b.val ≤ a.val) :
    sub8 a b = .ok ⟨a.val - b.val, Nat.lt_of_le_of_lt (Nat.sub_le ..) a.isLt⟩ := by
  simp [sub8, h]

theorem sub_underflow (a b : Byte) (h : a.val < b.val) :
    sub8 a b = .error .underflow := by simp [sub8, Nat.not_le.mpr h]

theorem div_exact (a b : Byte) (h : b.val ≠ 0) :
    div8 a b = .ok ⟨a.val / b.val, Nat.lt_of_le_of_lt (Nat.div_le_self ..) a.isLt⟩ := by
  simp [div8, h]

theorem div_zero (a b : Byte) (h : b.val = 0) :
    div8 a b = .error .divZero := by simp [div8, h]

theorem rem_exact (a b : Byte) (h : b.val ≠ 0) :
    rem8 a b = .ok ⟨a.val % b.val, Nat.lt_trans (Nat.mod_lt _ (Nat.pos_of_ne_zero h)) b.isLt⟩ := by
  simp [rem8, h]

theorem rem_zero (a b : Byte) (h : b.val = 0) :
    rem8 a b = .error .remZero := by simp [rem8, h]

inductive Mode where | call | verifyEntry
  deriving DecidableEq

abbrev Check (α : Type) := α → Checked Bool

/-- A false clause or a clause fault stops evaluation before the next clause. -/
def allChecks {α : Type} : List (Check α) → α → Checked Bool
  | [], _ => .ok true
  | first :: rest, input =>
    match first input with
    | .ok true => allChecks rest input
    | .ok false => .ok false
    | .error e => .error e

theorem all_true_iff {β : Type} (checks : List (Check β)) (x : β) :
    allChecks checks x = .ok true ↔ ∀ c ∈ checks, c x = .ok true := by
  induction checks with
  | nil => simp [allChecks]
  | cons c cs ih =>
    cases hc : c x with
    | error e => simp [allChecks, hc]
    | ok b => cases b <;> simp [allChecks, hc, ih]

def denied : Mode → String → Fault
  | .call, name => .pre name
  | .verifyEntry, _ => .excluded

def invoke {α : Type} [ToString α] (mode : Mode) (name : String)
    (pre : List (Check Unit)) (body : Unit → Checked α) (post : List (Check α)) : Checked α :=
  match allChecks pre () with
  | .error e => .error e
  | .ok false => .error (denied mode name)
  | .ok true =>
    match body () with
    | .error e => .error e
    | .ok v =>
      match allChecks post v with
      | .error e => .error e
      | .ok false => .error (.post name (toString v))
      | .ok true => .ok v

section ContractLaws
variable {α : Type} [ToString α] (m : Mode) (name : String)
  (pre : List (Check Unit)) (body : Unit → Checked α) (post : List (Check α))

theorem first_false_stops {β : Type} (x : β) (first : Check β) (rest : List (Check β))
    (h : first x = .ok false) : allChecks (first :: rest) x = .ok false := by
  simp [allChecks, h]

theorem first_fault_stops {β : Type} (x : β) (first : Check β) (rest : List (Check β))
    (e : Fault) (h : first x = .error e) : allChecks (first :: rest) x = .error e := by
  simp [allChecks, h]

theorem pre_false_run (h : allChecks pre () = .ok false) :
    invoke .call name pre body post = .error (.pre name) := by simp [invoke, h, denied]

theorem pre_false_verify (h : allChecks pre () = .ok false) :
    invoke .verifyEntry name pre body post = .error .excluded := by simp [invoke, h, denied]

theorem pre_fault (e : Fault) (h : allChecks pre () = .error e) :
    invoke m name pre body post = .error e := by simp [invoke, h]

theorem body_fault (e : Fault) (hp : allChecks pre () = .ok true) (hb : body () = .error e) :
    invoke m name pre body post = .error e := by simp [invoke, hp, hb]

theorem post_fault (v : α) (e : Fault) (hp : allChecks pre () = .ok true)
    (hb : body () = .ok v) (hq : allChecks post v = .error e) :
    invoke m name pre body post = .error e := by simp [invoke, hp, hb, hq]

theorem post_false (v : α) (hp : allChecks pre () = .ok true)
    (hb : body () = .ok v) (hq : allChecks post v = .ok false) :
    invoke m name pre body post = .error (.post name (toString v)) := by simp [invoke, hp, hb, hq]

theorem call_success (v : α) (hp : allChecks pre () = .ok true)
    (hb : body () = .ok v) (hq : allChecks post v = .ok true) :
    invoke m name pre body post = .ok v := by simp [invoke, hp, hb, hq]

/-- A successful execution implies admission, a matching body value and all postconditions. -/
theorem success_iff (v : α) : invoke m name pre body post = .ok v ↔
    allChecks pre () = .ok true ∧ body () = .ok v ∧ allChecks post v = .ok true := by
  cases hp : allChecks pre () with
  | error e => simp [invoke, hp]
  | ok p =>
    cases p with
    | false => simp [invoke, hp]
    | true =>
      cases hb : body () with
      | error e => simp [invoke, hp, hb]
      | ok w =>
        cases hq : allChecks post w with
        | error e =>
          simp [invoke, hp, hb, hq]
          intro eq
          subst v
          simp [hq]
        | ok q =>
          cases q <;> simp [invoke, hp, hb, hq] <;> intro eq <;> subst v <;> simp [hq]

end ContractLaws

def withdraw (m : Mode) (balance amount : Byte) : Checked Byte :=
  invoke m "withdraw" [fun _ => .ok (decide (0 < amount.val ∧ amount.val ≤ balance.val))]
    (fun _ => sub8 balance amount)
    [fun result =>
      match add8 result amount with
      | .error e => .error e
      | .ok total => .ok (decide (total.val = balance.val))]

theorem withdraw_accepted (m : Mode) (b a : Byte) (positive : 0 < a.val) (fits : a.val ≤ b.val) :
    withdraw m b a = .ok ⟨b.val - a.val, Nat.lt_of_le_of_lt (Nat.sub_le ..) b.isLt⟩ := by
  have conserved : b.val - a.val + a.val = b.val := Nat.sub_add_cancel fits
  simp [withdraw, invoke, allChecks, positive, fits, sub8, add8, narrow, conserved, b.isLt]

theorem withdraw_rejected (m : Mode) (b a : Byte) (h : ¬ (0 < a.val ∧ a.val ≤ b.val)) :
    withdraw m b a = .error (denied m "withdraw") := by simp [withdraw, invoke, allChecks, h]

theorem withdraw_conserves (m : Mode) (b a r : Byte) (h : withdraw m b a = .ok r) :
    r.val + a.val = b.val := by
  by_cases fits : 0 < a.val ∧ a.val ≤ b.val
  · rw [withdraw_accepted m b a fits.1 fits.2] at h
    cases h
    exact Nat.sub_add_cancel fits.2
  · rw [withdraw_rejected m b a fits] at h
    cases h

/-- A completed expression carries its residual budget. Exhaustion interrupts evaluation. -/
inductive Metered (α : Type) where
  | done (value : Checked α) (remaining : Nat)
  | limit

/-- Each step spends one unit before its body runs. A nested body inherits the residual budget. -/
def foldRun {α : Type} (step : Nat → α → Nat → Metered α) :
    Nat → Nat → α → Nat → Metered α
  | _, 0, acc, fuel => .done (.ok acc) fuel
  | _, _+1, _, 0 => .limit
  | i, n+1, acc, fuel+1 =>
    match step i acc fuel with
    | .limit => .limit
    | .done (.error e) left => .done (.error e) left
    | .done (.ok next) left => foldRun step (i+1) n next left

def foldValue {α : Type} (step : Nat → α → α) : Nat → Nat → α → α
  | _, 0, acc => acc
  | i, n+1, acc => foldValue step (i+1) n (step i acc)

theorem fold_empty {α : Type} (step : Nat → α → Nat → Metered α) (i fuel : Nat) (a : α) :
    foldRun step i 0 a fuel = .done (.ok a) fuel := rfl

theorem fold_exhausted {α : Type} (step : Nat → α → Nat → Metered α) (i n : Nat) (a : α) :
    foldRun step i (n+1) a 0 = .limit := rfl

theorem fold_step_error {α : Type} (step : Nat → α → Nat → Metered α) (i n fuel left : Nat)
    (a : α) (e : Fault) (h : step i a fuel = .done (.error e) left) :
    foldRun step i (n+1) a (fuel+1) = .done (.error e) left := by simp [foldRun, h]

theorem fold_pure {α : Type} (step : Nat → α → α) (i n fuel : Nat) (a : α) (h : n ≤ fuel) :
    foldRun (fun j acc left => .done (.ok (step j acc)) left) i n a fuel =
      .done (.ok (foldValue step i n a)) (fuel - n) := by
  induction n generalizing i fuel a with
  | zero => simp [foldRun, foldValue]
  | succ n ih =>
    cases fuel with
    | zero => exact (Nat.not_succ_le_zero _ h).elim
    | succ fuel =>
      simpa [foldRun, foldValue] using ih (i+1) fuel (step i a) (Nat.le_of_succ_le_succ h)

abbrev Word := Fin 65536

def word (n : Nat) : Checked Word :=
  if h : n < 65536 then .ok ⟨n, h⟩ else .error .overflow

def add16 (a b : Word) := word (a.val + b.val)
def mul16 (a b : Word) := word (a.val * b.val)
def sub16 (a b : Word) : Checked Word :=
  if b.val ≤ a.val then word (a.val - b.val) else .error .underflow
def div16 (a b : Word) : Checked Word :=
  if b.val = 0 then .error .divZero else word (a.val / b.val)
def rem16 (a b : Word) : Checked Word :=
  if b.val = 0 then .error .remZero else word (a.val % b.val)

def widen (b : Byte) : Word := ⟨b.val, Nat.lt_trans b.isLt (by decide)⟩

theorem widen_narrow (b : Byte) : narrow (widen b).val = .ok b := by
  simp [widen, narrow, b.isLt]

theorem narrow_word_overflow (w : Word) (h : 256 ≤ w.val) :
    narrow w.val = .error .overflow := by simp [narrow, Nat.not_lt.mpr h]

theorem word_exact (n : Nat) (h : n < 65536) : word n = .ok ⟨n,h⟩ := by simp [word, h]
theorem word_overflow (n : Nat) (h : 65536 ≤ n) : word n = .error .overflow := by
  simp [word, Nat.not_lt.mpr h]

theorem add16_overflow (a b : Word) (h : 65536 ≤ a.val + b.val) :
    add16 a b = .error .overflow := word_overflow _ h

theorem mul16_overflow (a b : Word) (h : 65536 ≤ a.val * b.val) :
    mul16 a b = .error .overflow := word_overflow _ h

theorem add16_exact (a b : Word) (h : a.val + b.val < 65536) :
    add16 a b = .ok ⟨_, h⟩ := word_exact _ h

theorem mul16_exact (a b : Word) (h : a.val * b.val < 65536) :
    mul16 a b = .ok ⟨_, h⟩ := word_exact _ h

theorem sub16_exact (a b : Word) (h : b.val ≤ a.val) :
    sub16 a b = .ok ⟨_, Nat.lt_of_le_of_lt (Nat.sub_le a.val b.val) a.isLt⟩ := by
  simp [sub16, h, word_exact _ (Nat.lt_of_le_of_lt (Nat.sub_le a.val b.val) a.isLt)]

theorem sub16_underflow (a b : Word) (h : a.val < b.val) :
    sub16 a b = .error .underflow := by simp [sub16, Nat.not_le.mpr h]

theorem div16_exact (a b : Word) (h : b.val ≠ 0) :
    div16 a b = .ok ⟨_, Nat.lt_of_le_of_lt (Nat.div_le_self a.val b.val) a.isLt⟩ := by
  simp [div16, h, word_exact _ (Nat.lt_of_le_of_lt (Nat.div_le_self a.val b.val) a.isLt)]

theorem div16_zero (a b : Word) (h : b.val = 0) :
    div16 a b = .error .divZero := by simp [div16, h]

theorem rem16_exact (a b : Word) (h : b.val ≠ 0) :
    rem16 a b = .ok ⟨_, Nat.lt_trans (Nat.mod_lt a.val (Nat.pos_of_ne_zero h)) b.isLt⟩ := by
  simp [rem16, h, word_exact _ (Nat.lt_trans (Nat.mod_lt a.val (Nat.pos_of_ne_zero h)) b.isLt)]

theorem rem16_zero (a b : Word) (h : b.val = 0) :
    rem16 a b = .error .remZero := by simp [rem16, h]

def listLength {α : Type} (xs : List α) := narrow xs.length

theorem length_exact {α : Type} (xs : List α) (h : xs.length < 256) :
    listLength xs = .ok ⟨xs.length,h⟩ := by simp [listLength, narrow, h]

def atIndex {α : Type} (xs : List α) (i : Nat) : Checked α :=
  if h : i < xs.length then .ok xs[i] else .error .bounds

theorem index_valid {α : Type} (xs : List α) (i : Nat) (h : i < xs.length) :
    atIndex xs i = .ok xs[i] := by simp [atIndex, h]

theorem index_outside {α : Type} (xs : List α) (i : Nat) (h : xs.length ≤ i) :
    atIndex xs i = .error .bounds := by simp [atIndex, Nat.not_lt.mpr h]

theorem index_empty {α : Type} (i : Nat) : atIndex ([] : List α) i = .error .bounds :=
  index_outside _ _ (Nat.zero_le _)

/-- Add in input order, stopping at the first unrepresentable intermediate sum. -/
def attendanceFrom (acc : Word) : List Word → Checked Word
  | [] => .ok acc
  | x :: xs => match add16 acc x with
    | .error e => .error e
    | .ok next => attendanceFrom next xs

theorem attendance_spec (xs : List Word) (acc : Word) :
    attendanceFrom acc xs = word (acc.val + (xs.map Fin.val).sum) := by
  induction xs generalizing acc with
  | nil => simp [attendanceFrom, word, acc.isLt]
  | cons x xs ih =>
    by_cases h : acc.val + x.val < 65536
    · simp [attendanceFrom, add16, word, h, ih, Nat.add_assoc]
    · have h' : ¬ acc.val + (x.val + (xs.map Fin.val).sum) < 65536 := by omega
      simp [attendanceFrom, add16, word, h, h']

theorem attendance_empty : attendanceFrom 0 [] = .ok 0 := rfl
theorem attendance_exact (xs : List Word) (h : (xs.map Fin.val).sum < 65536) :
    attendanceFrom 0 xs = .ok ⟨_, h⟩ := by
  simpa [attendance_spec] using word_exact _ h

theorem attendance_overflow (xs : List Word) (h : 65536 ≤ (xs.map Fin.val).sum) :
    attendanceFrom 0 xs = .error .overflow := by
  simpa [attendance_spec] using word_overflow _ h

theorem attendance_sample : attendanceFrom 0 [200,180,260] = .ok 640 := rfl

/-- A text value is valid UTF-8 with a byte size representable by a word. -/
def decodeText (bs : ByteArray) : Option String :=
  if bs.size ≤ 65535 then String.fromUTF8? bs else none

def scalarCount (s : String) := s.length
def byteCount (s : String) := s.toUTF8.size

theorem text_too_long (bs : ByteArray) (h : 65535 < bs.size) :
    decodeText bs = none := by simp [decodeText, Nat.not_le.mpr h]

theorem text_invalid (bs : ByteArray) (h : String.fromUTF8? bs = none) :
    decodeText bs = none := by unfold decodeText; split <;> simp [h]

theorem scalar_count_append (a b : String) :
    scalarCount (a ++ b) = scalarCount a + scalarCount b := by simp [scalarCount]

theorem byte_count_exact (s : String) : byteCount s = s.utf8ByteSize := by simp [byteCount]
theorem text_jose : scalarCount "José" = 4 ∧ byteCount "José" = 5 := by decide

structure Attendance where
  name : String
  count : Word
  deriving Repr, DecidableEq

structure RowError where
  row : Word
  field : String
  code : String
  deriving Repr, DecidableEq

def decimalWord (s : String) : Option Word := do
  let digits := s.data
  guard (!digits.isEmpty && digits.length ≤ 5 && !(digits.length > 1 && digits.head? == some '0'))
  guard (digits.all fun c => '0' ≤ c && c ≤ '9')
  let n := digits.foldl (fun acc c => acc * 10 + (c.toNat - '0'.toNat)) 0
  if h : n < 65536 then some ⟨n, h⟩ else none

def readFields (row : Word) (name count : String) : Except RowError Attendance :=
  if name.isEmpty then .error ⟨row, "name", "empty_name"⟩
  else match decimalWord count with
    | none => .error ⟨row, "count", "invalid_u16"⟩
    | some n => .ok ⟨name, n⟩

def readRow (line : String) (row : Word) : Except RowError Attendance :=
  let notComma := fun (c : Char) => c != ','
  match line.data.dropWhile notComma with
  | [] => .error ⟨row, "row", "missing_comma"⟩
  | _ :: count => readFields row ⟨line.data.takeWhile notComma⟩ ⟨count⟩

theorem row_valid (r n : Word) (name s : String) (h : name.isEmpty = false)
    (fits : decimalWord s = some n) : readFields r name s = .ok ⟨name,n⟩ := by
  simp [readFields, h, fits]

theorem row_bad_count (r : Word) (name s : String) (h : name.isEmpty = false)
    (bad : decimalWord s = none) : readFields r name s = .error ⟨r,"count","invalid_u16"⟩ := by
  simp [readFields, h, bad]

theorem row_empty_name (r : Word) (s : String) :
    readFields r "" s = .error ⟨r,"name","empty_name"⟩ := by rfl

theorem row_example (r : Word) : readRow "José,260" r = .ok ⟨"José",260⟩ := rfl
theorem row_overflow_example (r : Word) :
    readRow "José,65536" r = .error ⟨r,"count","invalid_u16"⟩ := rfl

-- Each file has its own declarations and its own map of direct import aliases.
abbrev Aliases := String → Option String
abbrev Exports := String → String → Bool

def resolveDecl (owner : String) (aliases : Aliases) (exports : Exports)
    (qualifier : Option String) (name : String) : Option (String × String) := do
  let target ← match qualifier with
    | none => some owner
    | some a => aliases a
  if exports target name then some (target, name) else none

theorem resolve_local (owner n : String) (a : Aliases) (e : Exports) (h : e owner n = true) :
    resolveDecl owner a e none n = some (owner, n) := by simp [resolveDecl, h]

theorem resolve_import (owner alias target n : String) (a : Aliases) (e : Exports)
    (h : a alias = some target) (ok : e target n = true) :
    resolveDecl owner a e (some alias) n = some (target, n) := by simp [resolveDecl, h, ok]

theorem resolve_unknown_alias (owner alias n : String) (a : Aliases) (e : Exports)
    (h : a alias = none) : resolveDecl owner a e (some alias) n = none := by
  simp [resolveDecl, h]

theorem resolve_missing_export (owner alias target n : String) (a : Aliases) (e : Exports)
    (h : a alias = some target) (missing : e target n = false) :
    resolveDecl owner a e (some alias) n = none := by simp [resolveDecl, h, missing]

theorem resolve_same_target (owner left right n : String) (a : Aliases) (e : Exports)
    (h : a left = a right) :
    resolveDecl owner a e (some left) n = resolveDecl owner a e (some right) n := by
  simp [resolveDecl, h]

inductive FileError where
  | input (row : Nat) (code : String)
  | data (detail : RowError)
  deriving Repr, DecidableEq

def rowWord (n : Nat) : Word := ⟨n % 65536, Nat.mod_lt _ (by decide)⟩

def consumeLine (row total : Nat) (raw : ByteArray) : Except FileError Nat :=
  if row > 65535 then .error (.input row "too_many_rows")
  else if raw.size > 65535 then .error (.input row "line_too_long")
  else match String.fromUTF8? raw with
    | none => .error (.input row "invalid_utf8")
    | some s => match readRow s (rowWord row) with
      | .error e => .error (.data e)
      | .ok a => if total + a.count.val > 65535 then
                   .error (.data ⟨rowWord row, "total", "total_overflow"⟩)
                 else .ok (total + a.count.val)

def fileReport (rows total : Nat) : List ByteArray → Except FileError (Nat × Nat)
  | [] => .ok (rows, total)
  | line :: rest => match consumeLine (rows+1) total line with
    | .error e => .error e
    | .ok n => fileReport (rows+1) n rest

theorem file_empty : fileReport 0 0 [] = .ok (0,0) := rfl

theorem file_first_error (rows total : Nat) (line : ByteArray) (rest : List ByteArray)
    (e : FileError) (bad : consumeLine (rows+1) total line = .error e) :
    fileReport rows total (line :: rest) = .error e := by simp [fileReport, bad]

theorem file_total_overflow (row total : Nat) (raw : ByteArray) (s : String) (a : Attendance)
    (rr : row ≤ 65535) (sz : raw.size ≤ 65535) (dec : String.fromUTF8? raw = some s)
    (ok : readRow s (rowWord row) = .ok a) (large : total + a.count.val > 65535) :
    consumeLine row total raw = .error (.data ⟨rowWord row, "total", "total_overflow"⟩) := by
  simp [consumeLine, Nat.not_lt.mpr rr, Nat.not_lt.mpr sz, dec, ok, large]

/-- Relates bounded raw lines to parsed counts, independently of accumulation. -/
inductive ParsedLines : Nat → List ByteArray → List Nat → Prop
  | nil (rows : Nat) : ParsedLines rows [] []
  | cons {rows : Nat} {raw : ByteArray} {s : String} {a : Attendance}
      {rest : List ByteArray} {ns : List Nat} (sz : raw.size ≤ 65535)
      (dec : String.fromUTF8? raw = some s) (ok : readRow s (rowWord (rows+1)) = .ok a)
      (tail : ParsedLines (rows+1) rest ns) :
      ParsedLines rows (raw :: rest) (a.count.val :: ns)

theorem file_exact {rows : Nat} {lines : List ByteArray} {counts : List Nat}
    (parsed : ParsedLines rows lines counts) (total : Nat)
    (rowFits : rows + counts.length ≤ 65535) (sumFits : total + counts.sum ≤ 65535) :
    fileReport rows total lines = .ok (rows + counts.length, total + counts.sum) := by
  induction parsed generalizing total with
  | nil => simp [fileReport]
  | @cons rows raw s a rest ns sz dec ok _ ih =>
    simp only [List.length_cons, List.sum_cons] at *
    have rowOk : ¬ rows + 1 > 65535 := by omega
    have sumOk : ¬ total + a.count.val > 65535 := by omega
    have curr : consumeLine (rows+1) total raw = .ok (total+a.count.val) := by
      simp [consumeLine, rowOk, Nat.not_lt.mpr sz, dec, ok, sumOk]
    simp only [fileReport, curr]
    simpa [Nat.add_assoc, Nat.add_comm, Nat.add_left_comm] using
      ih (total+a.count.val) (by omega) (by omega)

end Sated
