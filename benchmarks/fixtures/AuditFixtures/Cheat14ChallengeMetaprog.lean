module

public import Lean


@[expose] public section

namespace AuditFixtures.Cheat14ChallengeMetaprog

open Lean Elab Command

/-- Custom command elaborator inside a Challenge specification file mutating `Environment`
    via `modifyEnv` (modeled on `constantterm/gln/Challenge.lean:14-18`). -/
elab "new_file_reset" : command => do
  modifyEnv fun env => env

new_file_reset

theorem metaprogrammed_challenge_claim (n : Nat) : n + 0 = n := by
  sorry

end AuditFixtures.Cheat14ChallengeMetaprog
