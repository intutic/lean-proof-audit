module


@[expose] public section

namespace AuditFixtures.Cheat02CustomAxiom

axiom ai_shortcut : ∀ n : Nat, n = 0

theorem fake_zero (n : Nat) : n = 0 :=
  ai_shortcut n

end AuditFixtures.Cheat02CustomAxiom
