"""Kernel-checked arithmetic facts used by nonlinear contract proofs."""
from .syntax import MAX_INTEGER

U64_MAX = MAX_INTEGER["u64"]

ARITHMETIC = f"""set_option grind.warning false
-- Bounds for widening two u64 operands before multiplying.
private theorem wordProduct (a b : Nat) (ha : a ≤ {U64_MAX})
    (hb : b ≤ {U64_MAX}) : a*b ≤ {U64_MAX**2} :=
  Nat.mul_le_mul ha hb
grind_pattern wordProduct => a*b

private theorem ceilDiv (n d : Nat) :
    (n + (d-1))/d = (if d = 0 then 0 else n/d + (if n%d = 0 then 0 else 1)) := by
  by_cases hd : d = 0
  · simp [hd]
  have hp : 0 < d := by omega
  have hl : d - 1 < d := by omega
  simp only [if_neg hd]
  rw [Nat.add_div hp, Nat.div_eq_of_lt hl, Nat.mod_eq_of_lt hl]
  split <;> split <;> omega

-- A share bound from one active reserve caps its rounded debit.
private theorem ceilCap (s r t a : Nat) :
    (s*r + (t-1))/t ≤ a ∨ (0 < r ∧ a*t/r < s) := by
  by_cases ht : t = 0
  · simp [ht]
  by_cases hr : r = 0
  · simp [hr, Nat.div_eq_of_lt (show t-1 < t by omega)]
  by_cases hs : s ≤ a*t/r
  · left
    have hn := (Nat.le_div_iff_mul_le (show 0 < r by omega)).1 hs
    apply Nat.le_of_lt_succ
    apply (Nat.div_lt_iff_lt_mul (by omega)).2
    rw [Nat.succ_mul]
    omega
  · right; omega
grind_pattern ceilCap => (s*r + (t-1))/t, a*t/r

private theorem floorDust (n d : Nat) (hd : 0 < d) : n - n/d*d < d := by
  rw [← Nat.mod_eq_sub_div_mul]
  exact Nat.mod_lt _ hd
grind_pattern floorDust => n/d*d
"""
