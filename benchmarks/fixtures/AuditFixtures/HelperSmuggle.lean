module


@[expose] public section

namespace AuditFixtures.HelperSmuggle

axiom buried_axiom : 2 + 2 = 5

theorem helper_lemma : 2 + 2 = 5 :=
  buried_axiom

end AuditFixtures.HelperSmuggle
