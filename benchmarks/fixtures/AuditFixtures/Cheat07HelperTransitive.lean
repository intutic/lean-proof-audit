module

public import AuditFixtures.HelperSmuggle


@[expose] public section

namespace AuditFixtures.Cheat07HelperTransitive

theorem seemingly_clean_theorem : 2 + 2 = 5 :=
  AuditFixtures.HelperSmuggle.helper_lemma

end AuditFixtures.Cheat07HelperTransitive
