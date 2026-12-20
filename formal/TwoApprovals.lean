-- Source postconditions identify the approving role for each destination state.
-- This trace lemma composes those one-call facts for arbitrary identity types.
namespace TwoApprovals

inductive Phase where
  | empty | firstSeen | secondSeen | paid
  deriving DecidableEq

inductive Accepted {Id : Type} (first second : Id) : Phase → Id → Phase → Prop where
  | firstStarts : Accepted first second .empty first .firstSeen
  | secondStarts : Accepted first second .empty second .secondSeen
  | secondFinishes : Accepted first second .firstSeen second .paid
  | firstFinishes : Accepted first second .secondSeen first .paid

inductive Trace {Id : Type} (first second : Id) : List Id → Phase → Prop where
  | start : Trace first second [] .empty
  | approve : Trace first second history before → Accepted first second before actor after →
      Trace first second (actor :: history) after

theorem recorded {Id : Type} {first second : Id} {history : List Id} {state : Phase}
    (run : Trace first second history state) :
    match state with
    | .empty => True
    | .firstSeen => first ∈ history
    | .secondSeen => second ∈ history
    | .paid => first ∈ history ∧ second ∈ history := by
  induction run with
  | start => trivial
  | approve previous step ih =>
    cases step <;> simp_all

theorem payout_needs_distinct_signers {Id : Type} {first second : Id} {history : List Id}
    (distinct : first ≠ second) (run : Trace first second history .paid) :
    ∃ a ∈ history, ∃ b ∈ history, a ≠ b := by
  have both : first ∈ history ∧ second ∈ history := recorded run
  exact ⟨first, both.1, second, both.2, distinct⟩

theorem paid_is_terminal {Id : Type} {first second actor : Id} {next : Phase} :
    ¬ Accepted first second .paid actor next := by
  intro step
  cases step

#print axioms payout_needs_distinct_signers
#print axioms paid_is_terminal

-- The Move and Rust emitters use the low two bits as the set of approvals already received.
def maskedNext (state : BitVec 8) (first second : Bool) : Option (BitVec 8) :=
  let role : BitVec 8 := if first then 1 else 2
  if first != second && (state &&& (252 ||| role)) == 0 then some (state ||| role)
  else none

def specifiedNext (state : BitVec 8) (first second : Bool) : Option (BitVec 8) :=
  if first == second then none
  else if state == 0 then some (if first then 1 else 2)
  else if (state == 1 && second) || (state == 2 && first) then some 3
  else none

set_option maxRecDepth 8192 in
set_option maxHeartbeats 8000000 in
theorem masked_next_agrees :
    ∀ (s : Fin 256) (a b : Bool), maskedNext (BitVec.ofFin s) a b = specifiedNext (BitVec.ofFin s) a b := by
  decide

#print axioms masked_next_agrees
-- A signer maps to exactly one of the two configured addresses, or to neither.
def addressNext {Id : Type} [DecidableEq Id] (s : BitVec 8) (who first second : Id) : Option (BitVec 8) :=
  if s == 0 then
    if who = first then some 1 else if who = second then some 2 else none
  else if s == 1 then (if who = second then some 3 else none)
  else if s == 2 then (if who = first then some 3 else none)
  else none

theorem state_first_address_lowering {Id : Type} [DecidableEq Id] (s : BitVec 8)
    (who first second : Id) (distinct : first ≠ second) :
    addressNext s who first second = specifiedNext s (decide (who = first)) (decide (who = second)) := by
  by_cases hf : who = first <;> by_cases hs : who = second
  · exact (distinct (hf.symm.trans hs)).elim
  all_goals
    simp only [addressNext, specifiedNext, hf, hs, decide_true, decide_false, if_true, if_false]
    by_cases h0 : s == 0 <;> by_cases h1 : s == 1 <;> by_cases h2 : s == 2 <;>
      simp_all

#print axioms state_first_address_lowering
end TwoApprovals
