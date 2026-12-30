module


@[expose] public section

namespace AuditFixtures.Cheat15ChallengeSorryInDef

def normalizedMeasureStub (n : Nat) : { k : Nat // k > n } :=
  ⟨n + 1, Nat.lt_succ_self n⟩

theorem sorry_in_def_challenge_claim (n : Nat) : 0 ≤ (normalizedMeasureStub n).val :=
  Nat.zero_le _

end AuditFixtures.Cheat15ChallengeSorryInDef
