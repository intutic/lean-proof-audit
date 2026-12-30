module

public import LeanProofAudit.Core


public section

open Lean LeanProofAudit.Core

private structure CliArgs where
  modules : Array String := #[]
  rootPrefixes : Array String := #[]
  projectDir : Option String := none
  specPath : Option String := none
  comparatorConfigPath : Option String := none
  requireDefWitnesses : Bool := false
  jsonOut : Option String := none

private def parseCli (args : List String) : Except String CliArgs := do
  let rec go (rest : List String) (acc : CliArgs) : Except String CliArgs :=
    match rest with
    | [] => .ok acc
    | "--module" :: m :: tl => go tl { acc with modules := acc.modules.push m }
    | "--root-prefix" :: p :: tl => go tl { acc with rootPrefixes := acc.rootPrefixes.push p }
    | "--project-dir" :: d :: tl => go tl { acc with projectDir := some d }
    | "--spec" :: s :: tl => go tl { acc with specPath := some s }
    | "--audit-comparator-config" :: c :: tl => go tl { acc with comparatorConfigPath := some c }
    | "--require-def-witnesses" :: tl => go tl { acc with requireDefWitnesses := true }
    | "--json" :: j :: tl => go tl { acc with jsonOut := some j }
    | "--help" :: _ | "-h" :: _ =>
      .error "Usage: lean_proof_audit --module <Mod> [--root-prefix <Pfx>] [--project-dir <Dir>] [--spec <spec.json>] [--audit-comparator-config <comparator.json>] [--require-def-witnesses] [--json <out.json>]"
    | bad :: _ => .error s!"Unknown or incomplete flag: {bad}"
  let parsed ← go args {}
  if parsed.modules.isEmpty then
    .error "At least one --module <ModName> is required."
  return parsed

def main (args : List String) : IO UInt32 := do
  let cli ← match parseCli args with
    | .ok c => pure c
    | .error msg =>
      IO.eprintln msg
      return 2

  let sysroot ← Lean.findSysroot
  let mut extraLeanPath : String := (← IO.getEnv "LEAN_PATH").getD ""
  if let some projDir := cli.projectDir then
    let lpOut ← IO.Process.output {
      cmd := "lake",
      args := #["env", "printenv", "LEAN_PATH"],
      cwd := some projDir
    }
    if lpOut.exitCode != 0 then
      IO.eprintln s!"Failed to resolve LEAN_PATH in {projDir}: {lpOut.stderr}"
      return 2
    let p := lpOut.stdout.trimAscii.toString
    if !p.isEmpty then
      extraLeanPath := if extraLeanPath.isEmpty then p else s!"{extraLeanPath}:{p}"
    Lean.searchPathRef.modify fun sp => sp ++ (System.SearchPath.parse p)

  let existingSp := if extraLeanPath.isEmpty then [] else System.SearchPath.parse extraLeanPath
  Lean.initSearchPath sysroot
  if !existingSp.isEmpty then
    Lean.searchPathRef.modify fun sp =>
      existingSp ++ sp

  let modNames := cli.modules.map parseName
  let prefixes :=
    if cli.rootPrefixes.isEmpty then
      modNames.map fun n => n.getRoot
    else
      cli.rootPrefixes.map parseName

  let imports := modNames.map fun m => ({ module := m } : Import)
  let env ← Lean.importModules imports {}
  let l1 := runLayer1Scan env prefixes

  let mut compViolations : Array Violation := #[]
  if let some cpath := cli.comparatorConfigPath then
    compViolations ← auditComparatorConfig cpath

  -- Spawn extension-loaded official Lean kernel for Meta/Compiler pass
  let pid ← IO.monoNanosNow
  let cfgPath := s!"/tmp/lpa_cfg_{pid}.json"
  let metaOutPath := s!"/tmp/lpa_meta_{pid}.json"
  let cfgObj := Json.mkObj [
    ("root_prefixes", Json.arr (prefixes.map fun p => Json.str p.toString)),
    ("spec_path", Json.str (cli.specPath.getD "")),
    ("require_def_witnesses", Json.bool cli.requireDefWitnesses)
  ]
  IO.FS.writeFile cfgPath cfgObj.compress

  let importLines := String.intercalate "\n" (
    "import LeanProofAudit.Core" :: (cli.modules.toList.map fun m => s!"import {m}")
  )
  let stdinScript :=
    s!"{importLines}\n" ++
    "run_cmd LeanProofAudit.Core.runMetaPassToFile " ++
    s!"{(Json.str cfgPath).compress} {(Json.str metaOutPath).compress}\n"

  let leanBin := (sysroot / "bin" / "lean").toString
  let childEnv : Array (String × Option String) :=
    if extraLeanPath.isEmpty then #[] else #[("LEAN_PATH", some extraLeanPath)]
  let out ← IO.Process.output {
    cmd := leanBin,
    args := #["--stdin"],
    env := childEnv
  } (some stdinScript)

  let mut allViolations := l1.violations ++ compViolations
  let mut targetTheorems : Nat := 0
  let mut targetDefinitions : Nat := 0
  let mut ballooningJson : Json := Json.mkObj []
  let mut axiomLedger : Array Json := #[]
  let mut unfoldedPreds : Array Json := #[]

  if out.exitCode != 0 then
    allViolations := allViolations.push {
      code := "META_PASS_ERROR",
      module := "",
      decl := "",
      message := s!"Extension-loaded Lean meta pass exited with {out.exitCode}: {out.stderr.trimAscii.toString}"
    }
  else
    let metaText ← IO.FS.readFile metaOutPath
    match Json.parse metaText with
    | .error e =>
      allViolations := allViolations.push {
        code := "META_PASS_ERROR",
        module := "",
        decl := "",
        message := s!"Failed to parse meta pass JSON: {e}"
      }
    | .ok mj =>
      if let .ok (.num n) := mj.getObjVal? "target_theorems" then
        targetTheorems := n.toString.toNat?.getD 0
      if let .ok (.num nd) := mj.getObjVal? "target_definitions" then
        targetDefinitions := nd.toString.toNat?.getD 0
      if let .ok bj := mj.getObjVal? "definition_ballooning" then
        ballooningJson := bj
      if let .ok (.arr va) := mj.getObjVal? "violations" then
        for vj in va do
          if let some v := Violation.fromJson? vj then
            allViolations := allViolations.push v
      if let .ok (.arr aa) := mj.getObjVal? "axiom_ledger" then
        axiomLedger := aa
      if let .ok (.arr pa) := mj.getObjVal? "unfolded_predicates" then
        unfoldedPreds := pa

  try IO.FS.removeFile cfgPath catch _ => pure ()
  try IO.FS.removeFile metaOutPath catch _ => pure ()

  let passed := allViolations.isEmpty
  let reportObj := Json.mkObj [
    ("tool", Json.str "lean_proof_audit"),
    ("version", Json.str "0.2.1"),
    ("status", Json.str (if passed then "PASS" else "FAIL")),
    ("modules_requested", Json.arr (cli.modules.map Json.str)),
    ("root_prefixes", Json.arr (prefixes.map fun p => Json.str p.toString)),
    ("universe_modules", Json.num l1.universeModules),
    ("universe_constants", Json.num l1.universeConstants),
    ("target_modules", Json.arr (l1.targetModules.map Json.str)),
    ("target_constants", Json.num l1.targetConstants),
    ("target_definitions", Json.num targetDefinitions),
    ("target_theorems", Json.num targetTheorems),
    ("definition_ballooning", ballooningJson),
    ("violation_count", Json.num allViolations.size),
    ("violations", Json.arr (allViolations.map Violation.toJson)),
    ("unfolded_predicates", Json.arr unfoldedPreds),
    ("axiom_ledger", Json.arr axiomLedger)
  ]

  if let some jp := cli.jsonOut then
    IO.FS.writeFile jp reportObj.pretty

  IO.println s!"lean_proof_audit v0.2.1: status={if passed then "PASS" else "FAIL"} target_modules={l1.targetModules.size} target_theorems={targetTheorems} violations={allViolations.size}"
  for v in allViolations do
    IO.eprintln s!"  [{v.code}] {v.decl} ({v.module}): {v.message}"
  return if passed then 0 else 1
