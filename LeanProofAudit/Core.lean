import Lean

/-!
# `LeanProofAudit.Core` — Generalized Kernel-Level Lean 4 Proof-Integrity Engine

Zero-Mathlib, pure `import Lean` library backing the standalone `lean_proof_audit` CLI
and CI/CD gate. Inspects any compiled Lean 4 module(s) via a two-layer audit:
1. Direct `.olean` environment scan (with `env.setExporting false` so full proof and
   definition terms are visible) checking whole-universe axioms, `axiomInfo`,
   `opaqueInfo`, `isUnsafe`, and direct `sorryAx` references.
2. Extension-loaded `lean --stdin` kernel/meta pass checking `@[implemented_by]`,
   `@[extern]`, transitive `Lean.collectAxioms` (catching `sorryAx`,
   `Lean.ofReduceBool`, `Lean.trustCompiler`, and axioms buried in imported helpers),
   vacuous theorem shapes (`False` hypothesis / `a ≠ a` / `True` conclusion),
   hollow predicate definitions (`Prop`-valued defs reducing to `True`/`False` or
   ignoring all bound parameters), and pinned `--spec` signature/origin drift.
-/

namespace LeanProofAudit.Core

open Lean

def allowedStandardAxioms : Array Name :=
  #[`propext, `Classical.choice, `Quot.sound]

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

def isLeanGeneratedCtorIdxImpl (env : Environment) (n : Name) : Bool :=
  match n with
  | .str (.str indName "ctorIdx") "_impl" =>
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
      s == "sizeOf_spec" || s.startsWith "congr_simp" || s.startsWith "_sunfold"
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

  let env ← getEnv
  let penv := env.setExporting false
  let mut violations : Array Violation := #[]
  let mut totalTheorems : Nat := 0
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
      if let some implName := Lean.Compiler.getImplementedBy? env ci.name then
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
      | .defnInfo di =>
        if isAuxDecl env ci.name then
          continue
        if isPropSort (stripForalls di.type) then
          if let some pci := penv.find? ci.name then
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

  let outObj := Json.mkObj [
    ("target_theorems", Json.num totalTheorems),
    ("violations", Json.arr (violations.map Violation.toJson)),
    ("axiom_ledger", Json.arr axiomLedger),
    ("unfolded_predicates", Json.arr unfoldedPreds)
  ]
  liftM (m := IO) (IO.FS.writeFile outJsonPath (outObj.compress))

end LeanProofAudit.Core
