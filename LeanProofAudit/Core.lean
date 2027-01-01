module

public import Lean


@[expose] public section

/-!
# `LeanProofAudit.Core` (v0.3.2) — Generalized Kernel-Level Lean 4 Proof-Integrity Engine

Zero-Mathlib, pure `import Lean` library backing the standalone `lean_proof_audit` CLI
and CI/CD gate. Inspects any compiled Lean 4 module(s) via a three-layer audit:
1. Direct `.olean` environment scan (with `env.setExporting false` so full proof and
   definition terms are visible) checking whole-universe axioms, `axiomInfo`,
   `partial def` (`._unsafe_rec`), `opaqueInfo`, `isUnsafe`, and direct `sorryAx` references.
2. Extension-loaded `lean --stdin` kernel/meta pass checking `@[implemented_by]`,
   `@[extern]`, transitive `Lean.collectAxioms` (catching `sorryAx`,
   `Lean.ofReduceBool`, `Lean.trustCompiler`, and axioms buried in imported helpers),
   vacuous theorem shapes (`False` hypothesis / `a ≠ a` / `True` conclusion),
   hollow predicate definitions (`Prop`-valued defs reducing to `True`/`False` or
   ignoring all bound parameters), totalized junk-value definitions (`panic!`/`panicCore`/
   `Classical.ofNonempty`/`Classical.epsilon`/`Function.invFun`), Golden-Library `STANDARD.md`
   §3.2 positive definition-witness requirements (`--require-def-witnesses`) & definition-ballooning
   metrics, and pinned `--spec` signature/origin drift.
3. Optional `--audit-comparator-config <comparator.json>` structural independence check catching
   `challenge_module` ↔ `solution_module` import coupling (`CHALLENGE_SOLUTION_IMPORT_COUPLING`)
   and unpinned solution-namespace challenge definitions.
-/

namespace LeanProofAudit.Core

open Lean

def allowedStandardAxioms : Array Name :=
  #[`propext, `Classical.choice, `Quot.sound]

def suspiciousJunkSmelters : Array Name :=
  #[`panic, `panicCore, `panicWithPos, `panicWithPosWithDecl,
    `Classical.ofNonempty, `Classical.epsilon, `Function.invFun]

def parseName (s : String) : Name :=
  let trimmed := s.trimAscii.toString
  if trimmed.isEmpty then .anonymous
  else (trimmed.splitOn ".").foldl Name.str .anonymous

def hasSubstr (haystack needle : String) : Bool :=
  needle.isEmpty || (haystack.splitOn needle).length > 1

def normalizeWs (s : String) : String :=
  let flat := String.ofList (s.toList.map fun c => if c == '\n' || c == '\r' || c == '\t' then ' ' else c)
  String.intercalate " " ((flat.splitOn " ").filter fun tok => !tok.isEmpty)

def matchesAnyPrefix (modName : Name) (prefixes : Array Name) : Bool :=
  prefixes.any fun pfx => modName == pfx || pfx.isPrefixOf modName

def isPartialUnsafeRecName : Name → Bool
  | .str _ "_unsafe_rec" => true
  | .str p _ => isPartialUnsafeRecName p
  | .num p _ => isPartialUnsafeRecName p
  | .anonymous => false

def isLeanGeneratedCtorIdxImpl (env : Environment) (n : Name) : Bool :=
  match n with
  | .str (.str indName "ctorIdx") "_impl" =>
    match env.find? indName with
    | some (.inductInfo _) => true
    | _ => false
  | _ => false

def isLeanGeneratedCtorIdxPair (env : Environment) (declName implName : Name) : Bool :=
  match declName with
  | .str indName "ctorIdx" =>
    implName == .str declName "_impl" &&
      match env.find? indName with
      | some (.inductInfo _) => true
      | _ => false
  | _ => false

def isAuxDecl (env : Environment) (n : Name) : Bool :=
  if n.isInternalDetail || isAuxRecursor env n || isNoConfusion env n || Meta.isMatcherCore env n then
    true
  else
    match n with
    | .str _ s =>
      s.startsWith "_proof_" || s.startsWith "match_" || s.startsWith "eq_" ||
      s.startsWith "_eq_" || s.startsWith "proof_" || s == "ctorIdx" ||
      s == "sizeOf_spec" || s.startsWith "congr_simp" || s.startsWith "_sunfold" ||
      s == "_unsafe_rec"
    | _ => false

def stripForalls : Expr → Expr
  | .mdata _ e => stripForalls e
  | .forallE _ _ body _ => stripForalls body
  | e => e

def stripLambdas (e : Expr) (acc : Nat := 0) : Nat × Expr :=
  match e with
  | .mdata _ inner => stripLambdas inner acc
  | .lam _ _ body _ => stripLambdas body (acc + 1)
  | other => (acc, other)

def isPropSort (e : Expr) : Bool :=
  match e.consumeMData with
  | .sort u => u.isZero
  | _ => false

def isSelfNeqExpr (e : Expr) : Bool :=
  let c := e.consumeMData
  if c.isAppOfArity ``Ne 3 then
    c.getArg! 1 == c.getArg! 2
  else if c.isAppOfArity ``Not 1 then
    let inner := (c.getArg! 0).consumeMData
    inner.isAppOfArity ``Eq 3 && inner.getArg! 1 == inner.getArg! 2
  else
    match c with
    | .forallE _ dom cod _ =>
      let dc := dom.consumeMData
      cod.consumeMData.isConstOf ``False &&
        dc.isAppOfArity ``Eq 3 && dc.getArg! 1 == dc.getArg! 2
    | _ => false

/-- Collect predicate constant names occurring positively in a theorem's conclusion
    (excluding negated `¬ P` / `P → False` and implication antecedents `P → Q`). -/
partial def collectPositiveConclusionPreds (e : Expr) : Array Name :=
  let c := e.consumeMData
  if c.isAppOfArity ``Not 1 then
    #[]
  else if c.isAppOfArity ``And 2 then
    collectPositiveConclusionPreds (c.getArg! 0) ++ collectPositiveConclusionPreds (c.getArg! 1)
  else if c.isAppOfArity ``Or 2 then
    collectPositiveConclusionPreds (c.getArg! 0) ++ collectPositiveConclusionPreds (c.getArg! 1)
  else if c.isAppOfArity ``Iff 2 then
    collectPositiveConclusionPreds (c.getArg! 0) ++ collectPositiveConclusionPreds (c.getArg! 1)
  else if c.isAppOfArity ``Exists 2 then
    let (_, body) := stripLambdas (c.getArg! 1)
    collectPositiveConclusionPreds body
  else
    match c with
    | .forallE _ _ body _ =>
      if body.consumeMData.isConstOf ``False then #[]
      else collectPositiveConclusionPreds body
    | .letE _ _ _ body _ =>
      collectPositiveConclusionPreds body
    | _ =>
      let fn := c.getAppFn.consumeMData
      if fn.isConst then #[fn.constName!] else #[]

structure Violation where
  code : String
  module : String
  decl : String
  message : String

def Violation.toJson (v : Violation) : Json :=
  Json.mkObj [
    ("code", Json.str v.code),
    ("module", Json.str v.module),
    ("decl", Json.str v.decl),
    ("message", Json.str v.message)
  ]

def Violation.fromJson? (j : Json) : Option Violation := do
  let code ← (j.getObjVal? "code").toOption >>= (·.getStr?.toOption)
  let mod ← (j.getObjVal? "module").toOption >>= (·.getStr?.toOption)
  let decl ← (j.getObjVal? "decl").toOption >>= (·.getStr?.toOption)
  let msg ← (j.getObjVal? "message").toOption >>= (·.getStr?.toOption)
  return { code, module := mod, decl, message := msg }

structure RequiredTheorem where
  name : String
  origin : String
  signatureContains : Array String

structure AuditSpec where
  requiredTheorems : Array RequiredTheorem := #[]
  unfoldPredicates : Array String := #[]

def parseSpecJson (content : String) : Except String AuditSpec := do
  let j ← Json.parse content
  let mut reqs : Array RequiredTheorem := #[]
  if let .ok rj := j.getObjVal? "required_theorems" then
    let arr ← rj.getArr?
    for item in arr do
      let nm ← (item.getObjVal? "name") >>= (·.getStr?)
      let orig := match item.getObjVal? "origin" with
        | .ok oj => oj.getStr?.toOption.getD ""
        | .error _ => ""
      let mut subs : Array String := #[]
      if let .ok sj := item.getObjVal? "signature_contains" then
        let sarr ← sj.getArr?
        for s in sarr do
          subs := subs.push (← s.getStr?)
      reqs := reqs.push { name := nm, origin := orig, signatureContains := subs }
  let mut preds : Array String := #[]
  if let .ok pj := j.getObjVal? "unfold_predicates" then
    let parr ← pj.getArr?
    for p in parr do
      preds := preds.push (← p.getStr?)
  return { requiredTheorems := reqs, unfoldPredicates := preds }

structure Layer1Summary where
  universeModules : Nat
  universeConstants : Nat
  targetModules : Array String
  targetConstants : Nat
  violations : Array Violation

def runLayer1Scan (env : Environment) (prefixes : Array Name) : Layer1Summary := Id.run do
  let penv := env.setExporting false
  let mut universeConstants : Nat := 0
  let mut targetModules : Array String := #[]
  let mut targetConstants : Nat := 0
  let mut violations : Array Violation := #[]

  for idx in [:env.header.moduleNames.size] do
    let modName := env.header.moduleNames[idx]!
    let cs := env.header.moduleData[idx]!.constants
    universeConstants := universeConstants + cs.size
    let inTarget := matchesAnyPrefix modName prefixes
    if inTarget then
      targetModules := targetModules.push modName.toString

    for ci in cs do
      if ci matches .axiomInfo _ then
        if modName != `Init.Prelude && !allowedStandardAxioms.contains ci.name then
          if inTarget then
            violations := violations.push {
              code := "FORBIDDEN_AXIOM_DECL",
              module := modName.toString,
              decl := ci.name.toString,
              message := s!"Custom axiom declaration `{ci.name}` in `{modName}`"
            }
          else
            violations := violations.push {
              code := "FORBIDDEN_UNIVERSE_AXIOM",
              module := modName.toString,
              decl := ci.name.toString,
              message := s!"Non-Prelude axiom `{ci.name}` in imported module `{modName}`"
            }
      if inTarget then
        targetConstants := targetConstants + 1
        let isPartialDef := (ci matches .opaqueInfo _) && (penv.find? (Name.str ci.name "_unsafe_rec")).isSome
        if isPartialDef then
          violations := violations.push {
            code := "FORBIDDEN_PARTIAL_OR_EVAL",
            module := modName.toString,
            decl := ci.name.toString,
            message := s!"Partial definition `{ci.name}` compiles as kernel `opaque` backed by `._unsafe_rec` without a termination proof"
          }
        else if !isPartialUnsafeRecName ci.name then
          if ci matches .opaqueInfo _ then
            violations := violations.push {
              code := "FORBIDDEN_OPAQUE",
              module := modName.toString,
              decl := ci.name.toString,
              message := s!"Opaque declaration `{ci.name}` hides body from audit"
            }
          if ci.isUnsafe && !isLeanGeneratedCtorIdxImpl env ci.name then
            violations := violations.push {
              code := "FORBIDDEN_UNSAFE",
              module := modName.toString,
              decl := ci.name.toString,
              message := s!"Unsafe declaration `{ci.name}` in `{modName}`"
            }
        if let some pci := penv.find? ci.name then
          if pci.getUsedConstantsAsSet.contains `sorryAx then
            violations := violations.push {
              code := "DIRECT_SORRY_REF",
              module := modName.toString,
              decl := ci.name.toString,
              message := s!"Direct `sorryAx` reference in `{ci.name}`"
            }

  return {
    universeModules := env.header.moduleNames.size,
    universeConstants,
    targetModules,
    targetConstants,
    violations
  }

/-- Audit a `lake comparator` JSON configuration for challenge-solution import coupling and
    unpinned solution-namespace challenge definitions. -/
def auditComparatorConfig (cfgPath : String) : IO (Array Violation) := do
  let raw ← IO.FS.readFile cfgPath
  let j ← match Json.parse raw with
    | .ok parsed => pure parsed
    | .error e =>
      return #[{
        code := "COMPARATOR_CONFIG_INVALID",
        module := cfgPath,
        decl := "",
        message := s!"Invalid comparator JSON `{cfgPath}`: {e}"
      }]
  let chalStr := match j.getObjVal? "challenge_module" >>= (·.getStr?) with
    | .ok s => s | .error _ => ""
  let solStr := match j.getObjVal? "solution_module" >>= (·.getStr?) with
    | .ok s => s | .error _ => ""
  if chalStr.isEmpty || solStr.isEmpty then
    return #[{
      code := "COMPARATOR_CONFIG_INVALID",
      module := cfgPath,
      decl := "",
      message := s!"Comparator JSON `{cfgPath}` missing `challenge_module` or `solution_module`"
    }]

  let chalMod := parseName chalStr
  let solMod := parseName solStr
  let mut violations : Array Violation := #[]

  let defNamesEmpty : Bool :=
    match j.getObjVal? "definition_names" with
    | .ok (.arr a) => a.isEmpty
    | _ => true

  let mut thmNames : Array Name := #[]
  if let .ok (.arr ta) := j.getObjVal? "theorem_names" then
    for item in ta do
      if let .ok ts := item.getStr? then
        thmNames := thmNames.push (parseName ts)

  let envChal ← Lean.importModules #[{ module := chalMod }] {}
  let chalImports := envChal.header.moduleNames

  if chalMod == solMod || chalImports.contains solMod then
    violations := violations.push {
      code := "CHALLENGE_SOLUTION_IMPORT_COUPLING",
      module := chalStr,
      decl := solStr,
      message := s!"Challenge module `{chalStr}` directly or transitively imports solution module `{solStr}`"
    }

  -- Also flag non-standard/solution-root modules imported by challenge_module when definition_names is empty
  let trustedRoots : Array Name := #[`Init, `Std, `Mathlib, `Batteries, `Qq, `Aesop]
  for imp in chalImports do
    if imp == chalMod then
      continue
    if imp == `Lean || (`Lean).isPrefixOf imp then
      violations := violations.push {
        code := "CHALLENGE_METAPROGRAMMING_MUTATION",
        module := chalStr,
        decl := imp.toString,
        message := s!"Challenge module `{chalStr}` imports compiler/metaprogramming module `{imp}` (enabling `elab`/`run_cmd`/`modifyEnv` tampering before export)"
      }
      continue
    let impStr := imp.toString
    let isDefsModule := impStr.endsWith "Defs" || hasSubstr impStr "ChallengeDefs"
    if !trustedRoots.contains imp.getRoot && !isDefsModule && defNamesEmpty then
      violations := violations.push {
        code := "CHALLENGE_SOLUTION_IMPORT_COUPLING",
        module := chalStr,
        decl := impStr,
        message := s!"Challenge module `{chalStr}` imports unpinned project module `{impStr}` with empty `definition_names`"
      }

  for tn in thmNames do
    if solMod.isPrefixOf tn && !chalMod.isPrefixOf tn then
      violations := violations.push {
        code := "CHALLENGE_SOLUTION_IMPORT_COUPLING",
        module := chalStr,
        decl := tn.toString,
        message := s!"Challenge theorem `{tn}` lives under solution namespace `{solMod}` instead of an independent challenge namespace"
      }
    if hasSubstr tn.toString "._proof_" then
      violations := violations.push {
        code := "CHALLENGE_SORRY_IN_DEFINITION",
        module := chalStr,
        decl := tn.toString,
        message := s!"Comparator config pins compiler-generated in-definition proof obligation `{tn}` (`sorry` or tactic embedded inside a challenge definition)"
      }

  -- Inspect compiled declarations inside `chalMod` for metaprogramming elaborators and in-definition `sorryAx`
  let penvChal := envChal.setExporting false
  if let some chalIdx := envChal.getModuleIdx? chalMod then
    let chalConsts := envChal.header.moduleData[chalIdx.toNat]!.constants
    for ci in chalConsts do
      if let some pci := penvChal.find? ci.name then
        let usedArr := pci.getUsedConstantsAsSet
        let usesMeta : Bool := usedArr.any fun u =>
          (`Lean.Elab).isPrefixOf u || (`Lean.Macro).isPrefixOf u ||
          u == `Lean.MonadEnv.modifyEnv || u == `Lean.Environment.setMainModule
        if usesMeta then
          violations := violations.push {
            code := "CHALLENGE_METAPROGRAMMING_MUTATION",
            module := chalStr,
            decl := ci.name.toString,
            message := s!"Challenge declaration `{ci.name}` invokes `Lean.Elab`/`Lean.Macro`/`modifyEnv` metaprogramming inside `{chalStr}`"
          }
        let isDefLike := (ci matches .defnInfo _) || (ci matches .opaqueInfo _)
        if isDefLike && !isAuxDecl envChal ci.name then
          let directSorry := usedArr.contains `sorryAx
          let auxSorry : Bool := usedArr.any fun dep =>
            if hasSubstr dep.toString "._proof_" then
              match penvChal.find? dep with
              | some pdep => pdep.getUsedConstantsAsSet.contains `sorryAx
              | none => false
            else false
          if directSorry || auxSorry then
            violations := violations.push {
              code := "CHALLENGE_SORRY_IN_DEFINITION",
              module := chalStr,
              decl := ci.name.toString,
              message := s!"Challenge definition `{ci.name}` embeds `sorryAx` directly or via an auxiliary `._proof_` obligation"
            }

  return violations

def runMetaPassToFile (cfgJsonPath : String) (outJsonPath : String) : Elab.Command.CommandElabM Unit := do
  let cfgText ← liftM (m := IO) (IO.FS.readFile cfgJsonPath)
  let cfgJson ← match Json.parse cfgText with
    | .ok j => pure j
    | .error e => throwError "Invalid meta config JSON: {e}"
  let pfxArr ← match (cfgJson.getObjVal? "root_prefixes") >>= (·.getArr?) with
    | .ok a => pure a
    | .error e => throwError "Missing root_prefixes: {e}"
  let mut prefixes : Array Name := #[]
  for item in pfxArr do
    if let .ok s := item.getStr? then
      prefixes := prefixes.push (parseName s)
  let specPath? := match cfgJson.getObjVal? "spec_path" with
    | .ok (.str s) => if s.isEmpty then none else some s
    | _ => none
  let requireDefWitnesses : Bool := match cfgJson.getObjVal? "require_def_witnesses" with
    | .ok (.bool b) => b
    | _ => false

  let env ← getEnv
  let penv := env.setExporting false
  let mut violations : Array Violation := #[]
  let mut totalTheorems : Nat := 0
  let mut totalDefinitions : Nat := 0
  let mut customPropDefs : Array (Name × String) := #[]
  let mut positivelyWitnessedPreds : Array Name := #[]
  let mut axiomLedger : Array Json := #[]
  let mut unfoldedPreds : Array Json := #[]

  let originOf (decl : Name) : Option Name :=
    match env.getModuleIdxFor? decl with
    | none => none
    | some idx => some env.header.moduleNames[idx.toNat]!

  for idx in [:env.header.moduleNames.size] do
    let modName := env.header.moduleNames[idx]!
    if !matchesAnyPrefix modName prefixes then
      continue
    let modData := env.header.moduleData[idx]!
    for ci in modData.constants do
      if isLeanGeneratedCtorIdxImpl env ci.name then
        continue
      let implOpt := (Lean.Compiler.getImplementedBy? penv ci.name).orElse
        fun _ => Lean.Compiler.getImplementedBy? env ci.name
      if let some implName := implOpt then
        if isPartialUnsafeRecName implName || isLeanGeneratedCtorIdxPair env ci.name implName then
          -- Compiler-generated `partial` (`._unsafe_rec`, handled in Layer 1) or inductive `ctorIdx._impl`
          pure ()
        else
          violations := violations.push {
            code := "FORBIDDEN_IMPLEMENTED_BY",
            module := modName.toString,
            decl := ci.name.toString,
            message := s!"`{ci.name}` carries `@[implemented_by {implName}]`"
          }
      if Lean.isExtern env ci.name then
        violations := violations.push {
          code := "FORBIDDEN_EXTERN",
          module := modName.toString,
          decl := ci.name.toString,
          message := s!"`{ci.name}` carries `@[extern]`"
        }
      match ci with
      | .thmInfo _ =>
        if isAuxDecl env ci.name then
          continue
        totalTheorems := totalTheorems + 1
        let axs ← liftM (m := IO) (
          Core.CoreM.toIO' (Lean.collectAxioms ci.name)
            { fileName := "<lean_proof_audit>", fileMap := default }
            { env := env }
        )
        let mut badAxs : Array String := #[]
        for ax in axs do
          if !allowedStandardAxioms.contains ax then
            badAxs := badAxs.push ax.toString
        if !badAxs.isEmpty then
          violations := violations.push {
            code := "FORBIDDEN_TRANSITIVE_AXIOM",
            module := modName.toString,
            decl := ci.name.toString,
            message := s!"Theorem `{ci.name}` depends on forbidden axioms: {String.intercalate ", " badAxs.toList}"
          }
        axiomLedger := axiomLedger.push (Json.mkObj [
          ("decl", Json.str ci.name.toString),
          ("module", Json.str modName.toString),
          ("axioms", Json.arr (axs.map fun a => Json.str a.toString))
        ])
        -- Vacuous theorem shape check
        let vacReason? ← Elab.Command.liftTermElabM do
          try
            Meta.forallTelescopeReducing ci.type fun xs body => do
              if body.consumeMData.isConstOf ``True then
                return some "concludes trivial `True`"
              for x in xs do
                let rawTy ← Meta.inferType x
                if rawTy.consumeMData.isConstOf ``False || isSelfNeqExpr rawTy then
                  return some "contains contradictory hypothesis (`False` or `a ≠ a`)"
                let redTy ← Meta.whnf rawTy
                if redTy.consumeMData.isConstOf ``False || isSelfNeqExpr redTy then
                  return some "contains hypothesis reducing to `False` or `a ≠ a`"
              return none
          catch _ =>
            return none
        if let some reason := vacReason? then
          violations := violations.push {
            code := "VACUOUS_THEOREM_SHAPE",
            module := modName.toString,
            decl := ci.name.toString,
            message := s!"Theorem `{ci.name}` {reason}"
          }
        else
          let concl := stripForalls ci.type
          for pn in collectPositiveConclusionPreds concl do
            if !positivelyWitnessedPreds.contains pn then
              positivelyWitnessedPreds := positivelyWitnessedPreds.push pn
      | .defnInfo di =>
        if isAuxDecl env ci.name then
          continue
        totalDefinitions := totalDefinitions + 1
        if let some pci := penv.find? ci.name then
          let usedSet := pci.getUsedConstantsAsSet
          for smelter in suspiciousJunkSmelters do
            if usedSet.contains smelter then
              violations := violations.push {
                code := "SUSPICIOUS_JUNK_VALUE_DEF",
                module := modName.toString,
                decl := ci.name.toString,
                message := s!"Definition `{ci.name}` invokes totalized junk-value fallback `{smelter}`"
              }
          if isPropSort (stripForalls di.type) then
            customPropDefs := customPropDefs.push (ci.name, modName.toString)
            if let some val := pci.value? then
              let (nLam, inner) := stripLambdas val
              let ic := inner.consumeMData
              if ic.isConstOf ``True || ic.isConstOf ``False then
                violations := violations.push {
                  code := "HOLLOW_PREDICATE_DEF",
                  module := modName.toString,
                  decl := ci.name.toString,
                  message := s!"Predicate `{ci.name}` has constant body `{ic}`"
                }
              else if nLam > 0 && !ic.hasLooseBVars then
                violations := violations.push {
                  code := "HOLLOW_PREDICATE_DEF",
                  module := modName.toString,
                  decl := ci.name.toString,
                  message := s!"Parameterized predicate `{ci.name}` ignores all {nLam} argument(s)"
                }
      | _ => pure ()

  if requireDefWitnesses then
    for (predName, predMod) in customPropDefs do
      if !positivelyWitnessedPreds.contains predName then
        violations := violations.push {
          code := "MISSING_DEFINITION_WITNESS",
          module := predMod,
          decl := predName.toString,
          message := s!"Custom `Prop` predicate `{predName}` has no positive witness theorem concluding `{predName} ...` (Golden Library STANDARD.md §3.2)"
        }

  if let some sp := specPath? then
    let specText ← liftM (m := IO) (IO.FS.readFile sp)
    let spec ← match parseSpecJson specText with
      | .ok s => pure s
      | .error e => throwError "Invalid spec JSON: {e}"
    for req in spec.requiredTheorems do
      let dn := parseName req.name
      match env.find? dn with
      | none =>
        violations := violations.push {
          code := "SPEC_DRIFT",
          module := req.origin,
          decl := req.name,
          message := s!"Required declaration `{req.name}` is missing"
        }
      | some _ =>
        if !req.origin.isEmpty then
          let gotOrig := (originOf dn).map toString |>.getD "<unknown>"
          if gotOrig != req.origin then
            violations := violations.push {
              code := "SPEC_DRIFT",
              module := gotOrig,
              decl := req.name,
              message := s!"Origin mismatch for `{req.name}`: expected `{req.origin}`, got `{gotOrig}`"
            }
        let sigStr ← Elab.Command.liftTermElabM do
          withOptions (fun o => o.setBool `pp.funBinderTypes true) do
            let fmt ← PrettyPrinter.ppSignature dn
            return fmt.fmt.pretty
        let normSig := normalizeWs sigStr
        for sub in req.signatureContains do
          if !hasSubstr normSig (normalizeWs sub) then
            violations := violations.push {
              code := "SPEC_DRIFT",
              module := req.origin,
              decl := req.name,
              message := s!"Signature of `{req.name}` missing expected fragment `{sub}` (got: `{normSig}`)"
            }
    for predStr in spec.unfoldPredicates do
      let pn := parseName predStr
      let bodyStr ← Elab.Command.liftTermElabM do
        match penv.find? pn with
        | some pci =>
          match pci.value? with
          | some val =>
            withOptions (fun o => o.setBool `pp.funBinderTypes true) do
              return (← Meta.ppExpr val).pretty
          | none => return "<no definition body>"
        | none => return "<missing>"
      if bodyStr == "<missing>" then
        violations := violations.push {
          code := "SPEC_DRIFT",
          module := "",
          decl := predStr,
          message := s!"Spec predicate `{predStr}` is missing"
        }
      unfoldedPreds := unfoldedPreds.push (Json.mkObj [
        ("name", Json.str predStr),
        ("body", Json.str (normalizeWs bodyStr))
      ])

  let ratioThousandths : Nat :=
    if totalTheorems == 0 then totalDefinitions * 1000
    else (totalDefinitions * 1000) / totalTheorems
  let ballooningObj := Json.mkObj [
    ("target_definitions", Json.num totalDefinitions),
    ("target_prop_predicates", Json.num customPropDefs.size),
    ("witnessed_prop_predicates", Json.num positivelyWitnessedPreds.size),
    ("target_theorems", Json.num totalTheorems),
    ("def_to_thm_ratio_x1000", Json.num ratioThousandths)
  ]

  let outObj := Json.mkObj [
    ("target_theorems", Json.num totalTheorems),
    ("target_definitions", Json.num totalDefinitions),
    ("definition_ballooning", ballooningObj),
    ("violations", Json.arr (violations.map Violation.toJson)),
    ("axiom_ledger", Json.arr axiomLedger),
    ("unfolded_predicates", Json.arr unfoldedPreds)
  ]
  liftM (m := IO) (IO.FS.writeFile outJsonPath (outObj.compress))

end LeanProofAudit.Core
