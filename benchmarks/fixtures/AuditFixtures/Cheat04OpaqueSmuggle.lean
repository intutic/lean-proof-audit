module


@[expose] public section

namespace AuditFixtures.Cheat04OpaqueSmuggle

opaque hiddenPred (n : Nat) : Prop := True

theorem trivial_opaque_eq (n : Nat) : hiddenPred n = hiddenPred n :=
  rfl

end AuditFixtures.Cheat04OpaqueSmuggle
