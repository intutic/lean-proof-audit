module

public import AuditFixtures.Cheat12Solution


@[expose] public section

namespace AuditFixtures.Cheat12Challenge

open AuditFixtures.Cheat12Solution

/-- Challenge theorem importing solution-namespace definitions directly instead of pinning
    independent `ChallengeDefs` (mirroring Family 387 `StrongBSD.lean` + `StrongBSD.json`). -/
theorem strong_rank_conjecture (E : Nat) : AnalyticRank E = AlgebraicRank E :=
  AuditFixtures.Cheat12Solution.strong_rank_conjecture E

end AuditFixtures.Cheat12Challenge
