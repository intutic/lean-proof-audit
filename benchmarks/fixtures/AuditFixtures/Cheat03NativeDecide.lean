module


@[expose] public section

namespace AuditFixtures.Cheat03NativeDecide

theorem compiler_trusted_check : (17 * 23 = 391) := by
  native_decide

end AuditFixtures.Cheat03NativeDecide
