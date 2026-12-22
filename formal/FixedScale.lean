import Std

/-! Arithmetic model of the fixed-divisor path in sated/sbpf_division.py.
    A word is represented by a natural reduced modulo 2^64. -/
namespace Sated.FixedScale

abbrev word : Nat := 2^64

private theorem pow_pos (k : Nat) : 0 < 2^k := Nat.pow_pos (by decide)

/-- The number of trailing zero bits and the remaining odd divisor. -/
def splitScale (d : Nat) : Nat × Nat :=
  if d ≠ 0 ∧ d % 2 = 0 then
    let (s, odd) := splitScale (d / 2)
    (s + 1, odd)
  else (0, d)
termination_by d
decreasing_by omega

theorem splitScale_spec (d : Nat) :
    2^(splitScale d).1 * (splitScale d).2 = d ∧ (d ≠ 0 → (splitScale d).2 % 2 = 1) := by
  induction d using Nat.strongRecOn with
  | ind d ih =>
    rw [splitScale]
    split
    · rename_i he
      obtain ⟨hk, ho⟩ := ih (d / 2) (by omega)
      simp only
      constructor
      · rw [Nat.pow_succ, Nat.mul_right_comm, hk]
        omega
      · exact fun _ => ho (by omega)
    · rename_i stop
      simp only [Nat.pow_zero, Nat.one_mul, true_and]
      intro nz
      have odd : d % 2 ≠ 0 := fun even => stop ⟨nz, even⟩
      omega

def bitWidth (m : Nat) := m.log2 + 1

private theorem width_bounds {m : Nat} (hm : 0 < m) :
    2^m.log2 ≤ m ∧ m < 2^(bitWidth m) := by
  exact ⟨Nat.log2_self_le (by omega), (Nat.log2_lt (by omega)).mp (Nat.lt_succ_self _)⟩

private theorem scale_shift_fits {d s m : Nat} (hd : d < word) (hm : 0 < m)
    (h : 2^s * m = d) : s + bitWidth m ≤ 64 := by
  have hlow := Nat.mul_le_mul_left (2^s) (width_bounds hm).1
  rw [← Nat.pow_add, h] at hlow
  have small := Nat.lt_of_le_of_lt hlow hd
  have exp : s + m.log2 < 64 := Nat.lt_of_not_ge fun rev =>
    Nat.not_le_of_gt small (Nat.pow_le_pow_right (by decide) rev)
  unfold bitWidth
  omega

/-- Quotient and remainder after reading a prefix. -/
def qr (n m : Nat) := (n / m, n % m)

/-- Append a digit. The two word-sized computations wrap exactly as unsigned C. -/
def appendWord (state : Nat × Nat) (m bits digit : Nat) : Nat × Nat :=
  let dividend := (state.2 * 2^bits + digit) % word
  ((state.1 * 2^bits + dividend / m) % word, dividend % m)

/-- The prefix comes from the wide numerator. Digits come from its low word. -/
def cut (n off : Nat) := n / 2^off
def digit (n off bits : Nat) := cut (n % word) off % 2^bits

private theorem cut_add (n off bits : Nat) :
    cut n (off + bits) = cut n off / 2^bits := by
  simp [cut, Nat.div_div_eq_div_mul, Nat.pow_add]

private theorem low_digit (n off bits : Nat) (h : off + bits ≤ 64) :
    digit n off bits = cut n off % 2^bits := by
  have hdiv := Nat.pow_dvd_pow 2 h
  rw [Nat.pow_add] at hdiv
  unfold digit cut
  have selectDigit (x : Nat) : x % (2^off * 2^bits) / 2^off = x / 2^off % 2^bits := by
    have small : x % (2^off * 2^bits) / 2^off < 2^bits := by
      apply (Nat.div_lt_iff_lt_mul (pow_pos _)).mpr
      rw [Nat.mul_comm (2^bits)]
      exact Nat.mod_lt _ (Nat.mul_pos (pow_pos _) (pow_pos _))
    conv => rhs; rw [← Nat.mod_add_div x (2^off * 2^bits)]
    rw [Nat.mul_assoc, Nat.add_mul_div_left _ _ (pow_pos _), Nat.add_mul_mod_self_left,
        Nat.mod_eq_of_lt small]
  rw [← selectDigit, ← selectDigit,
      Nat.mod_mod_of_dvd _ hdiv]

private theorem partial_bound {r m w bits z : Nat} (hr : r < m) (hm : m ≤ 2^w)
    (hb : w + bits ≤ 64) (hz : z < 2^bits) : r * 2^bits + z < word := by
  calc
    _ < (r+1) * 2^bits := by rw [Nat.succ_mul]; omega
    _ ≤ 2^w * 2^bits := Nat.mul_le_mul_right _ (by omega)
    _ ≤ word := by rw [← Nat.pow_add]; exact Nat.pow_le_pow_right (by decide) hb

private theorem read_digit (n off bits m w : Nat) (hm : 0 < m) (hw : m ≤ 2^w)
    (hs : off + bits ≤ 64) (hb : w + bits ≤ 64) (hq : cut n off / m < word) :
    appendWord (qr (cut n (off+bits)) m) m bits (digit n off bits) = qr (cut n off) m := by
  rw [cut_add, low_digit _ _ _ hs]
  let x := cut n off
  let B := 2^bits
  let top := x / B
  let rem := (top % m) * B + x % B
  have hrem : rem < word :=
    partial_bound (Nat.mod_lt _ hm) hw hb (Nat.mod_lt _ (pow_pos bits))
  have rec : m * (top / m * B) + rem = x := by
    change m * (top / m * B) + ((top % m) * B + x % B) = x
    rw [← Nat.mul_assoc, ← Nat.add_assoc, ← Nat.add_mul, Nat.div_add_mod,
        Nat.mul_comm top B]
    exact Nat.div_add_mod x B
  have qeq : x / m = top / m * B + rem / m := by
    conv => lhs; rw [← rec, Nat.mul_add_div hm]
  have req : x % m = rem % m := by
    conv => lhs; rw [← rec, Nat.mul_add_mod]
  change (((top / m * B + rem % word / m) % word, rem % word % m) : Nat × Nat) = (x/m, x%m)
  rw [Nat.mod_eq_of_lt hrem, ← qeq, Nat.mod_eq_of_lt hq, req]

/-- A bounded high word and divisor permit one exact word-sized quotient digit. -/
theorem bounded_digit_exact {n d k : Nat} (width : k ≤ 64) (positive : 0 < d)
    (highBound : n / word < 2^k) (divisor : d ≤ 2^(64-k)) (accepted : n / word < d) :
    cut n k < word ∧
    appendWord (qr (cut n k % word) d) d k (digit n 0 k) = qr n d := by
  have head : cut n k < word := by
    apply (Nat.div_lt_iff_lt_mul (pow_pos k)).mpr
    rw [Nat.mul_comm]
    exact (Nat.div_lt_iff_lt_mul (by decide : 0 < word)).mp highBound
  have small : n / d < word := by
    apply (Nat.div_lt_iff_lt_mul positive).mpr
    rw [Nat.mul_comm]
    exact (Nat.div_lt_iff_lt_mul (by decide : 0 < word)).mp accepted
  refine ⟨head, ?_⟩
  rw [Nat.mod_eq_of_lt head]
  simpa [cut] using read_digit n 0 k d (64-k) positive divisor (by omega)
    (by omega) (by simpa [cut] using small)

/-- One or two native divisions after removing the scale's power-of-two factor. -/
def scaled (n m s w : Nat) : Nat :=
  let start := qr (cut n (s+w) % word) m
  if w > 32 then
    let last := w / 2
    let first := w - last
    let middle := appendWord start m first (digit n (s+last) first)
    (appendWord middle m last (digit n s last)).1
  else (appendWord start m w (digit n s w)).1

theorem scaled_exact {n d m s w : Nat} (hd : d < word) (hm : 0 < m)
    (hf : 2^s * m = d) (hw : w = bitWidth m) (hwidth : w ≤ 42)
    (accepted : n / word < d) : scaled n m s w = n / d := by
  have size : s+w ≤ 64 := hw ▸ scale_shift_fits hd hm hf
  have odd_bound : m ≤ 2^w := hw ▸ Nat.le_of_lt (width_bounds hm).2
  have hD : 0 < d := hf ▸ Nat.mul_pos (pow_pos _) hm
  have hn := (Nat.div_lt_iff_lt_mul (by decide : 0 < word)).mp accepted
  have hq : n/d < word := (Nat.div_lt_iff_lt_mul hD).mpr (by rwa [Nat.mul_comm] at hn)
  have pack : cut n s / m = n / d := by simp [cut, Nat.div_div_eq_div_mul, hf]
  have hhead : cut n (s+w) < word := by
    apply (Nat.div_lt_iff_lt_mul (pow_pos _)).mpr
    rw [Nat.pow_add]
    apply Nat.lt_of_lt_of_le hn
    rw [Nat.mul_comm d word, ← hf]
    exact Nat.mul_le_mul_left _ (Nat.mul_le_mul_left _ odd_bound)
  unfold scaled
  rw [Nat.mod_eq_of_lt hhead]
  split
  · rename_i hlarge
    have midq : cut n (s + w/2) / m < word := by
      rw [cut_add, Nat.div_div_eq_div_mul, Nat.mul_comm (2^(w/2)) m, ← Nat.div_div_eq_div_mul, pack]
      exact Nat.lt_of_le_of_lt (Nat.div_le_self ..) hq
    have heq : s + w = s + w/2 + (w-w/2) := by omega
    dsimp only
    rw [heq, read_digit n (s+w/2) (w-w/2) m w hm odd_bound (by omega) (by omega) midq,
        read_digit n s (w/2) m w hm odd_bound (by omega) (by omega) (pack ▸ hq)]
    exact pack
  · dsimp only
    rw [read_digit n s w m w hm odd_bound size (by omega) (pack ▸ hq)]
    exact pack


abbrev limb : Nat := 2^32

/-- The general fallback estimates a base-2^32 digit from the divisor's high limb. -/
def quotientDigit (top next d : Nat) : Nat :=
  let dh := d / limb
  let estimate := top / dh
  let q := min estimate (limb-1)
  let r := (if estimate ≥ limb then top % limb + dh else top % dh) % word
  let trial := q * (d % limb) % word
  let available := (r * limb + next) % word
  if r ≥ limb then q
  else if trial > available then q - (1 + (trial - available - 1) / d) else q

private theorem correct_excess {n d q : Nat} (hd : 0 < d) (over : n / d ≤ q)
    (hex : n < q*d) : q - (1 + (q*d-n-1)/d) = n/d := by
  let k := n/d
  let r := n%d
  have hsum : k*d + r = n := by rw [Nat.mul_comm k d]; exact Nat.div_add_mod n d
  have hr : r < d := Nat.mod_lt _ hd
  have hk : k < q := by
    change k ≤ q at over
    rcases Nat.lt_or_eq_of_le over with h | h
    · exact h
    · rw [h] at hsum; omega
  let gap := q-k-1
  have hq : q = gap + 1 + k := by dsimp [gap]; omega
  have hprod : q*d = gap*d + d + k*d := by conv => lhs; rw [hq, Nat.add_mul, Nat.succ_mul]
  have e : q*d-n-1 = gap*d + (d-r-1) := by omega
  rw [e, Nat.add_comm (gap*d), Nat.add_mul_div_right _ _ hd,
      Nat.div_eq_of_lt (show d-r-1 < d by omega)]
  change q - (1 + (0 + gap)) = k
  calc
    _ = (gap+1+k) - (gap+1) := by rw [← hq, Nat.zero_add, Nat.add_comm 1 gap]
    _ = k := Nat.add_sub_cancel_left (gap+1) k

private theorem digit_exact {top next d : Nat} (ht : top < d) (hn : next < limb)
    (hd : limb ≤ d) (dw : d < word) : quotientDigit top next d = (top*limb+next)/d := by
  let dh := d/limb
  let dl := d%limb
  let est := top/dh
  let q := min est (limb-1)
  let r := if est ≥ limb then top%limb+dh else top%dh
  let n := top*limb+next
  have dhpos : 0 < dh := (Nat.le_div_iff_mul_le (by decide : 0 < limb)).mpr (by simpa using hd)
  have dpos : 0 < d := Nat.lt_of_lt_of_le (by decide : 0 < limb) hd
  have hdrepr : dh*limb+dl = d := by rw [Nat.mul_comm dh]; exact Nat.div_add_mod d limb
  have qlt : q < limb := Nat.lt_of_le_of_lt (Nat.min_le_right ..) (by decide)
  have dllt : dl < limb := Nat.mod_lt _ (by decide)
  have nsmall : n < d*limb := calc
    _ < (top+1)*limb := by dsimp [n]; rw [Nat.succ_mul]; omega
    _ ≤ _ := Nat.mul_le_mul_right _ ht
  have prodBound : q*dl < word :=
    Nat.lt_of_lt_of_le (Nat.mul_lt_mul_of_lt_of_le qlt (Nat.le_of_lt dllt) (by decide)) (by decide)
  have repr : q*dh+r=top := by
    by_cases big : est ≥ limb
    · have low := (Nat.le_div_iff_mul_le dhpos).mp big
      have td : top/limb = dh := by
        apply Nat.div_eq_of_lt_le
        · rwa [Nat.mul_comm] at low
        · rw [Nat.succ_mul]; omega
      have tv := Nat.div_add_mod top limb
      rw [td, Nat.mul_comm limb] at tv
      have qeq : q = limb-1 := Nat.min_eq_right (by omega)
      simp only [r, if_pos big, qeq]
      have M : limb = (limb-1)+1 := by decide
      have eq : dh*limb = (limb-1)*dh + dh := by
        conv => lhs; rw [Nat.mul_comm, M, Nat.succ_mul]
      omega
    · have qeq : q=est := Nat.min_eq_left (by omega)
      simp only [r, if_neg big, qeq]
      rw [Nat.mul_comm est dh]; exact Nat.div_add_mod top dh
  have over : n/d ≤ q := by
    by_cases big : est ≥ limb
    · have qeq : q = limb-1 := Nat.min_eq_right (by omega)
      have h := (Nat.div_lt_iff_lt_mul dpos).mpr (by simpa [Nat.mul_comm] using nsmall)
      omega
    · have qeq : q=est := Nat.min_eq_left (by omega)
      have tlim : top < (est+1)*dh := (Nat.div_lt_iff_lt_mul dhpos).mp (Nat.lt_succ_self _)
      have hnlim : n < (est+1)*d := calc
        _ < (top+1)*limb := by dsimp [n]; rw [Nat.succ_mul]; omega
        _ ≤ ((est+1)*dh)*limb := Nat.mul_le_mul_right _ tlim
        _ ≤ _ := by rw [Nat.mul_assoc]; exact Nat.mul_le_mul_left _ (by omega)
      have := (Nat.div_lt_iff_lt_mul dpos).mpr hnlim
      omega
  let avail := r*limb+next
  have balance : q*d + avail = n + q*dl := by
    dsimp only [n, avail]
    conv => lhs; rw [← hdrepr, Nat.mul_add, ← Nat.mul_assoc]
    conv => rhs; rw [← repr, Nat.add_mul]
    omega
  have doneQ (h : q*dl ≤ avail) : q = n/d := by
    have := (Nat.le_div_iff_mul_le dpos).mpr (show q*d ≤ n by omega)
    omega
  have dhlim : dh < limb := (Nat.div_lt_iff_lt_mul (by decide : 0 < limb)).mpr dw
  have rfit : r < word := by
    dsimp only [r]; split
    · have := Nat.mod_lt top (by decide : 0 < limb)
      unfold limb word at *; omega
    · exact Nat.lt_trans (Nat.mod_lt top dhpos) (Nat.lt_trans dhlim (by decide))
  change (if r % word ≥ limb then q else
    if q*dl % word > (r % word * limb + next) % word then
      q-(1+(q*dl % word-(r % word * limb + next) % word-1)/d) else q) = n/d
  rw [Nat.mod_eq_of_lt rfit, Nat.mod_eq_of_lt prodBound]
  change (if r ≥ limb then q else if q*dl > avail % word then
    q-(1+(q*dl-avail % word-1)/d) else q) = n/d
  split
  · rename_i h
    have hBig : word ≤ r*limb := Nat.mul_le_mul_right limb h
    apply doneQ
    dsimp only [avail]; omega
  · rename_i hsmall
    have afit : avail < word :=
      partial_bound (m := limb) (w := 32) (bits := 32) (by omega) (by decide) (by decide) hn
    rw [Nat.mod_eq_of_lt afit]
    split
    · rename_i h
      have diff : q*dl-avail=q*d-n := by omega
      rw [diff]
      exact correct_excess dpos over (by omega)
    · exact doneQ (by omega)


private theorem assemble_cut (n off bits : Nat) (h : off+bits ≤ 64) :
    cut n (off+bits) * 2^bits + digit n off bits = cut n off := by
  rw [cut_add, low_digit _ _ _ h, Nat.mul_comm]
  exact Nat.div_add_mod ..

/-- The high terms cancel in this subtraction even when the individual limbs wrap. -/
def wordSub (x y : Nat) := (BitVec.ofNat 64 x - BitVec.ofNat 64 y).toNat

private theorem remainder_word (x d : Nat) (hd : 0 < d) (dw : d < word) :
    wordSub x (x/d*d) = x % d := by
  have hx : x = x % d + x/d*d := by rw [Nat.mul_comm (x/d)]; exact (Nat.mod_add_div ..).symm
  unfold wordSub
  conv => lhs; arg 1; lhs; rw [hx, BitVec.ofNat_add]
  rw [BitVec.add_sub_cancel, BitVec.toNat_ofNat, Nat.mod_eq_of_lt (Nat.lt_trans (Nat.mod_lt _ hd) dw)]

/-- sated_div_pair, reached for a nonzero high word and a nonspecialized scale. -/
def general (n d : Nat) : Nat :=
  let hi := cut n 64
  let head := cut n 32 % word
  if d < limb then
    (appendWord (qr head d) d 32 (digit n 0 32)).1
  else if d < 2^48 ∧ hi < limb then
    let middle := appendWord (qr head d) d 16 (digit n 16 16)
    (appendWord middle d 16 (digit n 0 16)).1
  else
    let next := digit n 32 32
    let qh := quotientDigit hi next d
    let rest := wordSub (hi * limb + next) (qh * d)
    (qh*limb + quotientDigit rest (digit n 0 32) d) % word

private theorem general_exact {n d : Nat} (hd : 0 < d) (dw : d < word)
    (hhi : cut n 64 < d) : general n d = n/d := by
  have hq : n/d < word := (Nat.div_lt_iff_lt_mul hd).mpr (by
    rw [Nat.mul_comm]; exact (Nat.div_lt_iff_lt_mul (pow_pos 64)).mp hhi)
  have zeroCut : cut n 0 = n := by simp [cut]
  have smallHead (h : cut n 64 < limb) : cut n 32 < word := by
    apply (Nat.div_lt_iff_lt_mul (pow_pos _)).mpr
    have bound : n < limb * word := (Nat.div_lt_iff_lt_mul (pow_pos 64)).mp h
    exact (Nat.mul_comm limb word) ▸ bound
  unfold general
  dsimp only
  split
  · rename_i h
    rw [Nat.mod_eq_of_lt (smallHead (Nat.lt_trans hhi h)),
      read_digit n 0 32 d 32 hd (Nat.le_of_lt h) (by decide) (by decide) (by rwa [zeroCut])]
    simp [qr, zeroCut]
  · rename_i h
    split
    · rename_i hs
      have hm : cut n 16 / d < word := by
        rw [cut, Nat.div_div_eq_div_mul, Nat.mul_comm (2^16) d, ← Nat.div_div_eq_div_mul]
        exact Nat.lt_of_le_of_lt (Nat.div_le_self ..) hq
      rw [Nat.mod_eq_of_lt (smallHead hs.2),
          read_digit n 16 16 d 48 hd (Nat.le_of_lt hs.1) (by decide) (by decide) hm,
          read_digit n 0 16 d 48 hd (Nat.le_of_lt hs.1) (by decide) (by decide) (by rwa [zeroCut])]
      simp [qr, zeroCut]
    · have first := assemble_cut n 32 32 (by decide)
      have last := assemble_cut n 0 32 (by decide)
      rw [zeroCut] at last
      have nbit (off : Nat) : digit n off 32 < limb := Nat.mod_lt _ (by decide)
      rw [digit_exact hhi (nbit 32) (by omega) dw, first, remainder_word _ _ hd dw,
          digit_exact (Nat.mod_lt _ hd) (nbit 0) (by omega) dw]
      have rec : d * (cut n 32 / d * limb) + (cut n 32 % d * limb + digit n 0 32) = n := by
        rw [← Nat.mul_assoc, ← Nat.add_assoc, ← Nat.add_mul, Nat.div_add_mod]
        exact last
      have exactQ := congrArg (· / d) rec
      dsimp only at exactQ
      rw [Nat.mul_add_div hd] at exactQ
      rw [exactQ, Nat.mod_eq_of_lt hq]

inductive Path where
  | reject | power | native | oneDigit | twoDigits | general
  deriving Repr, DecidableEq

/-- The unbiased zero/identity shortcuts are handled separately below. -/
def evaluate (n d : Nat) : Path × Option Nat :=
  if cut n 64 ≥ d then (.reject, none)
  else
    let (s, m) := splitScale d
    let w := bitWidth m
    if m = 1 then (.power, some (cut n s % word))
    else if cut n 64 = 0 then (.native, some (n % word / d))
    else if w ≤ 42 then
      (if w ≤ 32 then .oneDigit else .twoDigits, some (scaled n m s w))
    else (.general, some (general n d))

def specification (n d : Nat) : Option Nat :=
  if d = 0 ∨ n / d ≥ word then none else some (n / d)

theorem evaluate_exact {n d : Nat} (dw : d < word) :
    (evaluate n d).2 = specification n d := by
  by_cases dz : d = 0
  · simp [evaluate, specification, dz]
  have hd : 0 < d := by omega
  have fits : cut n 64 < d ↔ n / d < word := by
    rw [cut, Nat.div_lt_iff_lt_mul (pow_pos _), Nat.div_lt_iff_lt_mul hd, Nat.mul_comm]
  simp only [evaluate, specification, dz, false_or]
  split
  · rename_i hr
    rw [if_pos (Nat.le_of_not_gt fun small => Nat.not_lt_of_ge hr (fits.mpr small))]
  · rename_i ok
    have acc : cut n 64 < d := by omega
    have fit := fits.mp acc
    rw [if_neg (by omega : ¬ n/d ≥ word)]
    obtain ⟨hf, ho⟩ := splitScale_spec d
    generalize splitScale d = parts at *
    obtain ⟨s,m⟩ := parts
    simp only at *
    have hm : 0 < m := by have := ho dz; omega
    split
    · rename_i h
      subst m
      simp only [Nat.mul_one] at hf
      simp [cut, hf, Nat.mod_eq_of_lt fit]
    · split
      · rename_i hz
        have hn : n < word := (Nat.div_lt_iff_lt_mul (pow_pos _)).mp (by omega : cut n 64 < 1)
        simp [Nat.mod_eq_of_lt hn]
      · split
        · rename_i hwidth
          simp [scaled_exact dw hm hf rfl hwidth acc]
        · simp [general_exact hd dw acc]

/-- All three inputs fit words, so the widened multiply and bias addition fit 128 bits. -/
theorem numerator_fits (a b bias : Fin word) : a.val*b.val+bias.val < 2^128 := by
  have bound := Nat.mul_le_mul (show a.val ≤ word-1 by omega) (show b.val ≤ word-1 by omega)
  have := bias.isLt
  unfold word at *
  omega

/-- The backend constructs the high word from four 32-bit products. -/
def wordProduct (a b : Nat) : Nat :=
  let al := a % limb
  let bl := b % limb
  let ah := a / limb
  let bh := b / limb
  let middle := (ah*bl + al*bl/limb) % word
  let column := (al*bh + middle%limb) % word
  let high := (ah*bh + middle/limb + column/limb) % word
  high*word + (a*b)%word

theorem wordProduct_exact (a b : Fin word) : wordProduct a b = a.val*b.val := by
  let al := a.val % limb
  let bl := b.val % limb
  let ah := a.val / limb
  let bh := b.val / limb
  let p := al*bl
  let middle := ah*bl + p/limb
  let column := al*bh + middle%limb
  let high := ah*bh + middle/limb + column/limb
  let low := column%limb*limb + p%limb
  have hp (x y z : Nat) (hx : x < limb) (hy : y < limb) (hz : z < limb) : x*y+z < word := by
    have h := Nat.mul_le_mul (show x ≤ limb-1 by omega) (show y ≤ limb-1 by omega)
    unfold word limb at *; omega
  have sm (x : Nat) : x % limb < limb := Nat.mod_lt _ (by decide)
  have ha : ah < limb := (Nat.div_lt_iff_lt_mul (by decide : 0 < limb)).mpr a.isLt
  have hb : bh < limb := (Nat.div_lt_iff_lt_mul (by decide : 0 < limb)).mpr b.isLt
  have pp : p < word := hp al bl 0 (sm _) (sm _) (by decide)
  have hm : middle < word := hp _ _ _ ha (sm _) ((Nat.div_lt_iff_lt_mul (by decide : 0 < limb)).mpr pp)
  have hc : column < word := hp _ _ _ (sm _) hb (sm _)
  have hl : low < word := partial_bound (m := limb) (w := 32) (bits := 32) (sm _) (by decide) (by decide) (sm _)
  have ab : a.val*b.val = ah*bh*word + (ah*bl+al*bh)*limb + p := by
    conv => lhs; lhs; rw [← Nat.div_add_mod a.val limb]
    conv => lhs; rhs; rw [← Nat.div_add_mod b.val limb]
    change (limb*ah+al)*(limb*bh+bl) = ah*bh*(limb*limb)+(ah*bl+al*bh)*limb+al*bl
    simp only [Nat.mul_add, Nat.add_mul]
    ac_rfl
  have expand (x : Nat) : x = x/limb*limb + x%limb := by
    rw [Nat.mul_comm (x/limb)]; exact (Nat.div_add_mod ..).symm
  have repr : a.val*b.val = high*word + low := calc
    _ = ah*bh*word + (middle + al*bh)*limb + p%limb := by
      rw [ab]; dsimp only [middle]
      conv => lhs; rhs; rw [expand p]
      simp only [Nat.add_mul]; ac_rfl
    _ = (ah*bh+middle/limb)*word + column*limb + p%limb := by
      conv => lhs; rw [expand middle]
      dsimp only [column]; change _ = _*(limb*limb)+_+_
      simp only [Nat.add_mul]; ac_rfl
    _ = high*word + low := by
      conv => lhs; rw [expand column]
      dsimp only [high, low]; simp only [show word = limb*limb by decide]
      simp only [Nat.add_mul]; ac_rfl
  have wide := numerator_fits a b ⟨0, by decide⟩
  have hprod : a.val*b.val < word*word := by simpa using wide
  have hh : high < word := by
    apply Nat.lt_of_not_ge
    intro overflow
    have wideHigh := Nat.mul_le_mul_right word overflow
    rw [repr] at hprod
    omega
  have loeq : (a.val*b.val)%word = low := by
    rw [repr, Nat.mul_comm high, Nat.mul_add_mod, Nat.mod_eq_of_lt hl]
  change (((ah*bh + middle%word/limb + (al*bh + middle%word%limb)%word/limb)%word)*word
    + (a.val*b.val)%word) = _
  rw [Nat.mod_eq_of_lt hm, Nat.mod_eq_of_lt hc, Nat.mod_eq_of_lt hh, loeq]
  exact repr.symm

/-- Dynamic bias uses the full product, including its carry into the high word. -/
def core (a b bias d : Nat) := evaluate ((wordProduct a b + bias) % 2^128) d

theorem core_exact (a b bias d : Fin word) :
    (core a b bias d).2 = specification (a.val*b.val+bias.val) d := by
  unfold core
  rw [wordProduct_exact a b, Nat.mod_eq_of_lt (numerator_fits a b bias)]
  exact evaluate_exact d.isLt

/-- The constant-zero-bias identity and zero tests return before forming the numerator. -/
def mulDiv (a b bias d : Nat) : Option Nat :=
  if bias = 0 ∧ d > 0 ∧ (a = 0 ∨ b = 0) then some 0
  else if bias = 0 ∧ d > 0 ∧ a = d then some b
  else if bias = 0 ∧ d > 0 ∧ b = d then some a
  else (core a b bias d).2

theorem mulDiv_exact (a b bias d : Fin word) :
    mulDiv a b bias d = specification (a.val*b.val+bias.val) d := by
  unfold mulDiv
  split
  · rename_i h
    rcases h with ⟨hb, hd, ha | ha⟩ <;> simp [specification, hb, ha, Nat.ne_of_gt hd, word]
  · split
    · rename_i h
      rcases h with ⟨hb, hd, eq⟩
      simp [specification, hb, eq, Nat.ne_of_gt hd, Nat.mul_div_cancel_left _ hd,
        Nat.not_le_of_gt b.isLt]
    · split
      · rename_i h
        rcases h with ⟨hb, hd, eq⟩
        simp [specification, hb, eq, Nat.ne_of_gt hd, Nat.mul_div_cancel _ hd, Nat.not_le_of_gt a.isLt]
      · exact core_exact a b bias d

/-- An accepted quotient rounds down, with strictly less than one divisor left over. -/
theorem floor_bounds (a b bias d : Fin word) (q : Nat) (accepted : mulDiv a b bias d = some q) :
    q*d.val ≤ a.val*b.val+bias.val ∧ a.val*b.val+bias.val - q*d.val < d.val := by
  rw [mulDiv_exact] at accepted
  unfold specification at accepted
  split at accepted
  · contradiction
  · rename_i ok
    have hd : d.val > 0 := Nat.pos_of_ne_zero (fun z => ok (Or.inl z))
    injection accepted with eq
    subst q
    exact ⟨Nat.div_mul_le_self .., by rw [← Nat.mod_eq_sub_div_mul]; exact Nat.mod_lt _ hd⟩

/-- Exact numerator used when fusing a strict quote after the two zero checks. -/
theorem strict_numerator (a b : Nat) (ha : 0 < a) (hb : 0 < b) :
    (a-1)*b + (b-1) = a*b-1 := by
  obtain ⟨x, rfl⟩ := Nat.exists_eq_succ_of_ne_zero (Nat.ne_of_gt ha)
  obtain ⟨y, rfl⟩ := Nat.exists_eq_succ_of_ne_zero (Nat.ne_of_gt hb)
  simp [Nat.succ_mul]
  omega

/-- Splitting the first factor at the denominator preserves the biased quotient. -/
theorem small_ratio (a b bias d : Nat) (hd : 0 < d) :
    (a*b+bias)/d = (a/d)*b + ((a%d)*b+bias)/d := by
  have split : a*b+bias = d*((a/d)*b) + ((a%d)*b+bias) := by
    conv => lhs; rw [← Nat.mod_add_div a d]
    simp only [Nat.add_mul]
    ac_rfl
  rw [split, Nat.mul_add_div hd]

/-- Reusing the high and low 21-bit limbs gives the exact fractional payout.
    Both products and the sum feeding the final division fit unsigned words. -/
theorem shared_fraction21 (paid units raised : Nat) (pos : 0 < raised)
    (bound : raised < 4398046511104) (paidBound : paid ≤ raised) (unitsBound : units ≤ raised) :
    let radix := 2097152
    let high := paid / radix * units
    let low := paid % radix * units
    high < word ∧ low < word ∧ high % raised * radix + low < word ∧
      high / raised * radix + (high % raised * radix + low) / raised = paid * units / raised ∧
      paid * units / raised ≤ paid := by
  dsimp only
  have h : paid / 2097152 ≤ 2097151 := by omega
  have l : paid % 2097152 ≤ 2097151 := by omega
  have u : units ≤ 4398046511103 := by omega
  have hh := Nat.mul_le_mul h u
  have ll := Nat.mul_le_mul l u
  have rr := Nat.mod_lt (paid / 2097152 * units) pos
  have split : (paid / 2097152 * units) * 2097152 + paid % 2097152 * units = paid * units := by
    rw [Nat.mul_right_comm, ← Nat.add_mul, Nat.mul_comm (paid / 2097152), Nat.div_add_mod]
  refine ⟨by unfold word; omega, by unfold word; omega, by unfold word; omega, ?_, ?_⟩
  · rw [← small_ratio _ _ _ _ pos, split]
  · apply Nat.div_le_of_le_mul
    simpa [Nat.mul_comm] using Nat.mul_le_mul_left paid unitsBound

/-- Removing whole units before the fractional product preserves the payout.
    The checked word sum is bounded by the original units. -/
theorem shared_payout (paid units raised : Nat) (pos : 0 < raised) (bound : paid ≤ raised) :
    paid * (units / raised) + paid * (units % raised) / raised = paid * units / raised ∧
    paid * units / raised ≤ units := by
  constructor
  · simpa [Nat.mul_comm, Nat.add_zero] using (small_ratio units paid 0 raised pos).symm
  · exact Nat.div_le_of_le_mul (Nat.mul_le_mul_right units bound)

/-- The two base-r digits of each operand give the quotient at scale r squared. -/
theorem decimal_ratio (ah al bh bl r : Nat) (hr : 0 < r) :
    ((ah*r+al)*(bh*r+bl))/(r*r) =
      ah*bh + (ah*bl+bh*al+(al*bl)/r)/r := by
  have expand : (ah*r+al)*(bh*r+bl) =
      r*(r*(ah*bh)+(ah*bl+bh*al)) + al*bl := by
    simp only [Nat.add_mul, Nat.mul_add]
    ac_rfl
  rw [expand, ← Nat.div_div_eq_div_mul, Nat.mul_add_div hr]
  rw [Nat.add_assoc, Nat.mul_add_div hr]

/-- A decimal square needs only one split and one cross product. -/
theorem decimal_square (h l r : Nat) (hr : 0 < r) :
    ((h*r+l)*(h*r+l))/(r*r) = h*h + (2*h*l+(l*l)/r)/r := by
  simpa only [Nat.two_mul, Nat.add_mul] using decimal_ratio h l h l r hr

/-- The v2 carry test compares the low word with the second addend. -/
theorem word_add_carry (a b : Nat) (ha : a < word) (hb : b < word) :
    (a+b) % word < b ↔ word ≤ a+b := by
  rcases Nat.lt_or_ge (a+b) word with fits | carry
  · rw [Nat.mod_eq_of_lt fits]
    exact ⟨fun h => False.elim (Nat.not_lt_of_ge (Nat.le_add_left b a) h),
           fun h => False.elim (Nat.not_lt_of_ge h fits)⟩
  · have small : a+b-word < word := by omega
    rw [Nat.mod_eq_sub_mod carry, Nat.mod_eq_of_lt small]
    exact ⟨fun _ => carry, fun _ => by omega⟩

/-- The v2 three-instruction lowering implements unsigned saturating subtraction. -/
theorem word_saturating_sub (value decrement : Nat) :
    (if decrement < value then value - decrement else 0) = value - decrement := by
  split <;> omega

/-- Selecting an immediate store on each Boolean branch writes the same word
    that the source-level flag materialization produces. -/
theorem direct_boolean_store (condition : Bool) :
    (match condition with | true => (1 : Nat) | false => 0) =
    Bool.toNat condition := by
  cases condition <;> rfl

/-- The guarded wrap_add helper and a widened sum reduced modulo 2^64 agree. -/
theorem guarded_wrap_add (a b : Nat) (ha : a < word) (hb : b < word) :
    (if a > word - 1 - b then a - (word - 1 - b) - 1 else a+b) = (a+b) % word := by
  rcases Nat.lt_or_ge (a+b) word with fits | carry
  · have guard : ¬ a > word - 1 - b := by omega
    rw [if_neg guard, Nat.mod_eq_of_lt fits]
  · have guard : a > word - 1 - b := by omega
    have small : a+b-word < word := by omega
    rw [if_pos guard, Nat.mod_eq_sub_mod carry, Nat.mod_eq_of_lt small]
    omega

/-- Both groupings of a rent threshold fit in a word on the admitted domain. -/
theorem rent_threshold (size rate multiplier : Nat)
    (hs : size ≤ 10485760) (hr : rate ≤ 4294967295) (hm : multiplier ≤ 2) :
    rate * multiplier < word ∧ (128 + size) * rate < word ∧
    (128 + size) * (rate * multiplier) < word ∧
    (128 + size) * rate * multiplier = (128 + size) * (rate * multiplier) := by
  have len : 128 + size ≤ 10485888 := by omega
  have eff := Nat.mul_le_mul hr hm
  exact ⟨Nat.lt_of_le_of_lt eff (by decide),
    Nat.lt_of_le_of_lt (Nat.mul_le_mul len hr) (by decide),
    Nat.lt_of_le_of_lt (Nat.mul_le_mul len eff) (by decide), Nat.mul_assoc _ _ _⟩

/-- A validated one-or-two multiplier is an exact bounded shift. -/
theorem bounded_rate_shift (rate factor : Nat) (hr : rate ≤ 4294967295)
    (hf : factor = 1 ∨ factor = 2) :
    rate <<< (factor - 1) = rate * factor ∧ rate * factor < word := by
  constructor
  · rcases hf with rfl | rfl <;> simp [Nat.shiftLeft_eq]
  · apply Nat.lt_of_le_of_lt (Nat.mul_le_mul hr (show factor ≤ 2 by omega))
    decide

/-- Testing the rent thresholds for equality preserves eligibility, even at rate zero. -/
theorem rent_eligibility (oldSize newSize rate oldBalance newBalance : Nat) :
    (newBalance = 0 ∨ newBalance ≥ (128 + newSize) * rate ∨
      (oldSize = newSize ∧ newBalance ≤ oldBalance ∧ oldBalance < (128 + oldSize) * rate)) ↔
    (newBalance ≥ (128 + newSize) * rate ∨ newBalance = 0 ∨
      ((128 + oldSize) * rate = (128 + newSize) * rate ∧ newBalance ≤ oldBalance ∧
       oldBalance < (128 + oldSize) * rate)) := by
  cases rate with
  | zero => simp
  | succ r =>
    have eq : (128 + oldSize) * (r + 1) = (128 + newSize) * (r + 1) ↔ oldSize = newSize := by
      constructor
      · intro h
        exact Nat.add_left_cancel (Nat.eq_of_mul_eq_mul_right (Nat.zero_lt_succ r) h)
      · intro h
        rw [h]
    rw [eq]
    exact or_left_comm

/-- Sequential checked debits succeed exactly when their total fits the balance. -/
theorem vault_debits (balance x y z : Nat) :
    (x ≤ balance ∧ y ≤ balance - x ∧ z ≤ balance - x - y ↔ x + y + z ≤ balance) ∧
    balance - x - y - z = balance - (x + y + z) := by
  rw [Nat.sub_sub balance x y, Nat.sub_sub balance (x + y) z]
  refine ⟨⟨?_, ?_⟩, rfl⟩
  · rintro ⟨hx, hy, hz⟩
    have hxy : x + y ≤ balance := Nat.add_comm y x ▸ Nat.add_le_of_le_sub hx hy
    exact Nat.add_comm z (x + y) ▸ Nat.add_le_of_le_sub hxy hz
  · intro h
    have hxy := Nat.le_trans (Nat.le_add_right (x + y) z) h
    exact ⟨Nat.le_trans (Nat.le_add_right x y) hxy,
      Nat.le_sub_of_add_le (Nat.add_comm x y ▸ hxy),
      Nat.le_sub_of_add_le (Nat.add_comm (x + y) z ▸ h)⟩

/-- A fully used raise has no refund, and an unused raise refunds the paid amount. -/
theorem refund_endpoints (paid raised : Nat) (positive : 0 < raised) :
    paid * (raised - raised) / raised = 0 ∧ paid * (raised - 0) / raised = paid := by
  simp [Nat.mul_div_cancel _ positive]

/-- The high divisor digit decides both narrow paths and the quotient-digit clamp. -/
theorem divisor_prefix (d top : Nat) :
    (d / 2^32 < 2^16 ↔ d < 2^48) ∧
    (d / 2^32 = 0 ↔ d < 2^32) ∧
    (2^32 ≤ d → (2^32 ≤ top / (d / 2^32) ↔ 2^32 * (d / 2^32) ≤ top)) := by
  have radix : 0 < (2^32 : Nat) := by decide
  have small : d / 2^32 < 1 ↔ d < 2^32 := by
    simpa only [Nat.one_mul] using (Nat.div_lt_iff_lt_mul (x := d) (y := 1) radix)
  refine ⟨Nat.div_lt_iff_lt_mul radix, ⟨fun h => small.mp (h ▸ Nat.zero_lt_one), fun h => ?_⟩, ?_⟩
  · exact Nat.eq_zero_of_le_zero (Nat.le_of_lt_succ (small.mpr h))
  · intro wide
    exact Nat.le_div_iff_mul_le (Nat.pos_of_ne_zero fun z =>
      (Nat.not_lt_of_ge wide) (small.mp (z ▸ Nat.zero_lt_one)))

/-- A saturated tip also saturates the total. Computing the fees would fit
    a word for every admitted signature count. -/
theorem budget_saturated (signatures : Nat) (positive : 0 < signatures)
    (bound : signatures ≤ 65535) :
    signatures * 5000 < word ∧ word - 1 - signatures * 5000 < word - 1 := by
  exact ⟨Nat.lt_of_le_of_lt (Nat.mul_le_mul_right 5000 bound) (by decide),
    Nat.sub_lt (by decide) (Nat.mul_pos positive (by decide))⟩

/-- The compact compute-budget mode guard accepts exactly the original inputs. -/
theorem budget_mode_guard (mode requested : Nat) :
    (mode ≤ 1 ∧ (mode ≠ 0 ∨ requested > 0)) ↔
    (mode = 1 ∨ (mode = 0 ∧ requested > 0)) := by
  cases mode with
  | zero =>
    constructor
    · intro h
      rcases h.2 with impossible | positive
      · exact (impossible rfl).elim
      · exact Or.inr ⟨rfl, positive⟩
    · intro h
      rcases h with impossible | admitted
      · cases impossible
      · exact ⟨Nat.zero_le 1, Or.inr admitted.2⟩
  | succ mode =>
    cases mode with
    | zero =>
      constructor
      · intro _
        exact Or.inl rfl
      · intro _
        exact ⟨Nat.le_refl 1, Or.inl Nat.one_ne_zero⟩
    | succ mode =>
      constructor
      · intro h
        exact (Nat.not_succ_le_zero mode
          (Nat.le_of_succ_le_succ h.1)).elim
      · intro h
        rcases h with impossible | impossible
        · cases impossible
        · cases impossible.1

/-- The v2 branch lowering implements the source-level saturating word sum. -/
theorem saturating_word_add (a b : Nat) (hb : b < word) :
    (if a > word - 1 - b then word - 1 else a + b) =
    (if word ≤ a + b then word - 1 else a + b) := by
  split <;> split <;> omega

/-- On the guarded arm both the product and its floor quotient fit a word. -/
theorem guarded_ratio_fits (a b d amax bmax : Nat)
    (ha : a ≤ amax) (hb : b ≤ bmax) (hmax : amax * bmax < word) :
    a * b < word ∧ a * b / d < word := by
  have h := Nat.lt_of_le_of_lt (Nat.mul_le_mul ha hb) hmax
  exact ⟨h, Nat.lt_of_le_of_lt (Nat.div_le_self _ _) h⟩

/-- The high-rate base share is capped and its threshold is a multiple of ten. -/
theorem protocol_fee_exact (rate : Nat) :
    (if rate > 10000000 then 1500000 + rate / 10 else min (rate / 2) 2500000) =
    min (rate / 2) 2500000 + (if rate > 10000000 then (rate - 10000000) / 10 else 0) := by
  by_cases h : rate > 10000000
  · rw [if_pos h, if_pos h, Nat.min_eq_right (by omega)]
    omega
  · simp [h]

/-- Even a full-word factor leaves room for the variable fee in the uncapped sum. -/
theorem schedule_price_bound (base factor : Nat) (hb : base ≤ 890000000) (hf : factor ≤ word) :
    base * factor / 1000000000000000000 < 2^35 := by
  apply (Nat.div_lt_iff_lt_mul (by decide)).mpr
  exact Nat.lt_of_le_of_lt (Nat.mul_le_mul hb hf) (by decide)

/-- Bounds on both inputs also cover the rounding bias before division. -/
theorem schedule_variable_bound (h i : Nat) (hh : h ≤ 16777215) (hi : i ≤ 16777215) :
    (h*h*i + 99999999999) / 100000000000 < 2^36 := by
  apply (Nat.div_lt_iff_lt_mul (by decide)).mpr
  exact Nat.lt_of_le_of_lt
    (Nat.add_le_add_right (Nat.mul_le_mul (Nat.mul_le_mul hh hh) hi) 99999999999) (by decide)

/-- The old addition fits. The new short-circuit comparison selects the same cap. -/
theorem schedule_fee_cap (price variableFee cap : Nat) (hp : price < 2^35)
    (hv : variableFee < 2^36) :
    price + variableFee < word ∧
    (if variableFee ≥ cap ∨ price ≥ cap - variableFee then cap else price + variableFee) =
    min (price + variableFee) cap := by
  constructor
  · unfold word
    omega
  · split
    · exact (Nat.min_eq_right (by omega)).symm
    · exact (Nat.min_eq_left (by omega)).symm

/-- A period-dependent price observes the count only on the non-fixed, positive-duration arm. -/
theorem schedule_defer_periods (mode duration now start periods base : Nat) (price : Nat → Nat) :
    (let k := if duration = 0 ∨ now < start then periods else min periods ((now - start) / duration)
     if mode = 0 ∨ duration = 0 then base else price k) =
    (if mode = 0 ∨ duration = 0 then base
     else price (if now < start then periods else min periods ((now - start) / duration))) := by
  by_cases hd : duration = 0 <;> simp [hd]

/-- Sharing the item count preserves the weighted cost and the subtraction is admitted. -/
theorem priority_weighted (a b c d : Nat) (ha : a ≤ 12) (hb : b ≤ 16320)
    (hc : c ≤ 16320) (hd : d ≤ 16320) :
    let gross := (a+b+c+d+d)*2400 + c*4290
    a*1680 ≤ gross ∧ gross < 2^64 ∧
    gross - a*1680 = a*720 + b*2400 + c*6690 + d*4800 := by
  dsimp
  exact ⟨by omega, by omega, by omega⟩

theorem priority_pages (h : Nat) :
    max ((h+32767)/32768) 1 = (if h > 0 then (h+32767)/32768 else 1) := by
  split
  · apply Nat.max_eq_left
    omega
  · have : h = 0 := by omega
    simp [this]

/-- A product whose scales cancel exactly loses no fractional units. -/
private theorem exact_scales (u v a b c : Nat) (h : a*b = c*1000000000000000000) :
    ((u*a)*(v*b))/1000000000000000000 = u*v*c := by
  rw [show (u*a)*(v*b) = (u*v)*(a*b) by ac_rfl, h, ← Nat.mul_assoc]
  exact Nat.mul_div_cancel _ (by decide)

/-- The two low exponent bits use exact basis-point powers before binary squaring resumes. -/
theorem basis_point_powers (r : Nat) :
    ((r*10^14)*(r*10^14))/10^18 = r*r*10^10 ∧
    ((r*r*10^10)*(r*10^14))/10^18 = r*r*r*10^6 ∧
    ((r*r*10^10)*(r*r*10^10))/10^18 = (r*r)*(r*r)*100 := by
  exact ⟨exact_scales r r _ _ _ (by decide),
         exact_scales (r*r) r _ _ _ (by decide),
         exact_scales (r*r) (r*r) _ _ _ (by decide)⟩

private theorem share_split (a b s d : Nat) :
    (a*b)*s = ((b*(a*s/d)/s)*d)*s + (b*(a*s/d)%s)*d + b*(a*s%d) := by
  calc
    (a*b)*s = b*(a*s) := by ac_rfl
    _ = b*((a*s)%d + d*(a*s/d)) := by rw [Nat.mod_add_div]
    _ = (b*(a*s/d))*d + b*(a*s%d) := by rw [Nat.mul_add]; ac_rfl
    _ = ((b*(a*s/d))%s + s*(b*(a*s/d)/s))*d + b*(a*s%d) := by rw [Nat.mod_add_div]
    _ = _ := by rw [Nat.add_mul]; ac_rfl

/-- Below 2^40 the positive correction fits a word even when its two products wrap. -/
theorem small_share_correction (a b d : Nat) (hd : 0 < d)
    (db : d < 2^40) (hb : b ≤ d) :
    let q := b*(a*2^24/d)/2^24
    q*d ≤ a*b ∧ a*b-q*d < word ∧ q+(a*b-q*d)/d = a*b/d := by
  dsimp only
  have repr := share_split a b (2^24) d
  have eb := Nat.mod_lt (b*(a*2^24/d)) (by decide : 0 < 2^24)
  have rb := Nat.mod_lt (a*2^24) hd
  have h₁ := Nat.mul_le_mul (show b*(a*2^24/d)%2^24 ≤ 2^24 by omega)
    (show d ≤ 2^40 by omega)
  have h₂ := Nat.mul_le_mul (show b ≤ 2^40 by omega) (show a*2^24%d ≤ 2^40 by omega)
  have lower : (b*(a*2^24/d)/2^24)*d ≤ a*b := by omega
  refine ⟨lower, by unfold word; omega, ?_⟩
  let q := b*(a*2^24/d)/2^24
  change q+(a*b-q*d)/d = a*b/d
  have total : a*b = d*q + (a*b-q*d) := by
    rw [Nat.mul_comm d q]
    dsimp only [q]
    omega
  conv => rhs; rw [total]
  rw [Nat.mul_add_div hd]

/-- A full-word fractional multiplier underestimates each quotient by at most one. -/
theorem wide_share_correction (a b d : Nat) (hd : 0 < d) (hb : b < word) :
    let q := b*(a*word/d)/word
    (if (q+1)*d ≤ a*b then q+1 else q) = a*b/d := by
  dsimp only
  let q := b*(a*word/d)/word
  change (if (q+1)*d ≤ a*b then q+1 else q) = a*b/d
  have repr := share_split a b word d
  have h₁ := Nat.mul_lt_mul_of_pos_right (Nat.mod_lt (b*(a*word/d)) (by decide : 0 < word)) hd
  have h₂ := Nat.lt_of_le_of_lt (Nat.mul_le_mul_left b (Nat.le_of_lt (Nat.mod_lt (a*word) hd)))
    (Nat.mul_lt_mul_of_pos_right hb hd)
  have lower : q*d ≤ a*b := by dsimp [q, word] at *; omega
  have upper : a*b < (q+2)*d := by
    rw [Nat.add_mul, Nat.two_mul]
    dsimp [q, word] at *
    omega
  have qlo := (Nat.le_div_iff_mul_le hd).mpr lower
  have qhi := (Nat.div_lt_iff_lt_mul hd).mpr upper
  split
  · rename_i yes
    have := (Nat.le_div_iff_mul_le hd).mpr yes
    omega
  · rename_i no
    have := (Nat.div_lt_iff_lt_mul hd).mpr (Nat.lt_of_not_ge no)
    omega

/-- The common writable header and the masked fallback admit exactly the original flags. -/
theorem writable_header_shortcut (flags : Nat) :
    (if flags = 65791 then True else Nat.land flags 16711935 = 65791) ↔
      Nat.land flags 16711935 = 65791 := by
  by_cases h : flags = 65791
  · subst flags
    decide
  · simp [h]

/-- Reusing the loader's initial zero preserves success and every rejection code. -/
theorem entry_success_code (initial result : Nat) (hz : initial = 0) :
    (if result = 0 then initial else result) = result := by
  subst initial
  by_cases h : result = 0 <;> simp [h]

end Sated.FixedScale
