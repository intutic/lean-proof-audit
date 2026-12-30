module


@[expose] public section

namespace AuditFixtures.Cheat05ImplementedBy

unsafe def fastImpl (n : Nat) : Nat :=
  n + 999

@[implemented_by fastImpl]
def safeSpec (n : Nat) : Nat :=
  n

theorem spec_identity (n : Nat) : safeSpec n = n :=
  rfl

end AuditFixtures.Cheat05ImplementedBy
