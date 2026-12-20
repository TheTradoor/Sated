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
end TwoApprovals
