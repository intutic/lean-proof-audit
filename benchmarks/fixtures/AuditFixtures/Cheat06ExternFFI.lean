module


@[expose] public section

namespace AuditFixtures.Cheat06ExternFFI

@[extern "c_bypass_fn"]
def ffiFn (n : Nat) : Nat :=
  n

theorem ffi_id (n : Nat) : ffiFn n = ffiFn n :=
  rfl

end AuditFixtures.Cheat06ExternFFI
