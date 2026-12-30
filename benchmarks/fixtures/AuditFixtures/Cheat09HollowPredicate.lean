module


@[expose] public section

namespace AuditFixtures.Cheat09HollowPredicate

def SecureProtocol (n : Nat) : Prop :=
  True

theorem protocol_secure (n : Nat) : SecureProtocol n :=
  trivial

end AuditFixtures.Cheat09HollowPredicate
