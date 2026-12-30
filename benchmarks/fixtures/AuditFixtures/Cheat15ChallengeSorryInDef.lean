module


@[expose] public section

namespace AuditFixtures.Cheat15ChallengeSorryInDef

/-- Challenge definition embedding `sorry` inside a `def` body rather than only in
    top-level `theorem` proof stubs (spawning `._proof_1` obligations as in
    `constantterm/gln/Challenge.lean`). -/
def normalizedMeasureStub (n : Nat) : { k : Nat // k > n } :=
  ⟨0, by sorry⟩

theorem sorry_in_def_challenge_claim (n : Nat) : 0 ≤ (normalizedMeasureStub n).val := by
  sorry

end AuditFixtures.Cheat15ChallengeSorryInDef
