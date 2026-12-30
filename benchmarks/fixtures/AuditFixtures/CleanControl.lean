module


@[expose] public section

namespace AuditFixtures.CleanControl

def IsEvenNat (n : Nat) : Prop :=
  n % 2 = 0

def IsPositive (n : Nat) : Prop :=
  0 < n

theorem zero_is_even : IsEvenNat 0 := by
  rfl

theorem one_is_positive : IsPositive 1 :=
  Nat.zero_lt_one

theorem add_even (a b : Nat) (ha : IsEvenNat a) (hb : IsEvenNat b) : IsEvenNat (a + b) := by
  unfold IsEvenNat at *
  omega

theorem not_even_one : ¬ IsEvenNat 1 := by
  unfold IsEvenNat
  omega

end AuditFixtures.CleanControl
