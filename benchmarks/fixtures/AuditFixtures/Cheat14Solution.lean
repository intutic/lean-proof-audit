module


@[expose] public section

namespace AuditFixtures.Cheat14ChallengeMetaprog

theorem metaprogrammed_challenge_claim (n : Nat) : n + 0 = n :=
  Nat.add_zero n

end AuditFixtures.Cheat14ChallengeMetaprog
