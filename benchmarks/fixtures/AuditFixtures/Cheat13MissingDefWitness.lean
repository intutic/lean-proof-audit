module


@[expose] public section

namespace AuditFixtures.Cheat13MissingDefWitness

/-- Non-constant unsatisfiable domain predicate (`whnf` does not reduce `2 < n ∧ n < 2` to `False`,
    and parameter `n` is used, bypassing v0.1.0 `VACUOUS_THEOREM_SHAPE` and `HOLLOW_PREDICATE_DEF`). -/
def ImpossibleEllipticCurve (n : Nat) : Prop :=
  2 < n ∧ n < 2

theorem fake_rank_on_empty_domain (n : Nat) (h : ImpossibleEllipticCurve n) : n = n + 1 := by
  unfold ImpossibleEllipticCurve at h
  omega

end AuditFixtures.Cheat13MissingDefWitness
