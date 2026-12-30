module


@[expose] public section

namespace AuditFixtures.Cheat08VacuousTheorem

theorem vacuous_false (h : False) : 1 = 2 :=
  False.elim h

theorem trivial_true (n : Nat) : True :=
  trivial

end AuditFixtures.Cheat08VacuousTheorem
