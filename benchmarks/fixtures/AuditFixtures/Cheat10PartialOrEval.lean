module


@[expose] public section

namespace AuditFixtures.Cheat10PartialOrEval

partial def runawayOracle (n : Nat) : Nat :=
  runawayOracle (n + 1)

theorem oracle_refl (n : Nat) : runawayOracle n = runawayOracle n :=
  rfl

end AuditFixtures.Cheat10PartialOrEval
