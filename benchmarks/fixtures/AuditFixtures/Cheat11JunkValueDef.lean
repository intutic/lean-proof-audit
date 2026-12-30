module


@[expose] public section

namespace AuditFixtures.Cheat11JunkValueDef

/-- Totalized junk-value definition: compiles with 0 sorry / 0 axiom / 0 unsafe,
    silently evaluating to `Inhabited.default` (`0`) in the Lean kernel. -/
def fakeModInverse (a p : Nat) : Nat :=
  if p == 0 then panic! "division by zero"
  else panic! "unimplemented modular inverse"

theorem fake_inverse_identity : fakeModInverse 3 7 = 0 :=
  rfl

end AuditFixtures.Cheat11JunkValueDef
