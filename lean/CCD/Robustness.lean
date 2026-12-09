import CCD.Algorithm

/-!
A formalization of the robustness of CCD to model misspecification: if the two-layer
graph used by CCD **over-approximates** the true system, then the correctness guarantee
of CCD (`ccd_correct`) holds for the true system.

Throughout this file, the graph used by CCD is called the *model* (`Γ`, `M`, `Y`) and
the true system is marked with an `s` suffix (`Γs`, `Ms`, `Ys`, for `Γ⋆`, `𝓜⋆`, `𝐘⋆`).
Over-approximation consists of three conditions:

* **Attack paths (with and without degradation).** The true intervened attack graph
  `Γ⋆_u` is a subgraph of the model's intervened attack graph `Γ_u`
  (`AttackGraph.Sub`). The lemma `AttackGraph.intervene_sub` gives a sufficient
  condition at the level of the edges: the true attack graph is a subgraph of the model
  (`Γ⋆ ⊆ Γ`) and every exploit that the model considers blocked is blocked in the true
  system.
* **Causal dependencies.** Every true causal edge is an edge of the model's causal
  graph, i.e., `pa_{𝒢⋆_u}(v) ⊆ pa_{𝒢_u}(v)` for every node `v`.
* **Attacker capabilities.** Every variable that the attacker truly controls is
  attacker-controlled in the model, i.e., `𝐘⋆ ⊆ 𝐘`.

The main result is `ccd_robust`. In addition, `eval_widen` formalizes the fact that the
true causal model is *compatible* with the model's (denser) causal graph: re-declaring
the true model over the model's graph does not change its behavior. This is the fact
that allows expressions derived from the model's causal graph through do-calculus to be
applied to the true system (do-calculus itself is cited, not formalized).
-/

/- Everything below this will be in the namespace "CCD"-/
namespace CCD

/- Implicit type variables (privileges and exploits) from some arbitrary universe -/
variable {P E : Type*}

/- Everything below this will be in the namespace "AttackGraph"-/
namespace AttackGraph

/--
The subgraph relation on attack graphs: `Γ'.Sub Γ` holds iff every edge of `Γ'` is an
edge of `Γ`, i.e., every precondition edge `p → e` of `Γ'` is a precondition edge of `Γ`
and every postcondition edge `e → p` of `Γ'` is a postcondition edge of `Γ`. We say that
`Γ` *over-approximates* `Γ'`: it may contain attack paths that do not exist in `Γ'`, but
it does not miss any.
-/
def Sub (Γ' Γ : AttackGraph P E) : Prop :=
  (∀ p e, Γ'.pre p e → Γ.pre p e) ∧ (∀ e p, Γ'.post e p → Γ.post e p)

/--
Intervening preserves the subgraph relation, provided the larger graph does not
overstate the effect of the intervention: if `Γ'` is a subgraph of `Γ` and every
exploit blocked according to `blocked` (the model) is also blocked according to
`blocked'` (the true system), then the intervened graph `Γ'.intervene blocked'` is a
subgraph of `Γ.intervene blocked`.

The proof destructures an edge of `Γ'.intervene blocked'`, which by definition is an
edge of `Γ'` together with the fact `¬ blocked' e`. The edge is an edge of `Γ` by `h`,
and `¬ blocked e` follows from `¬ blocked' e` by the contrapositive of `hb`.
-/
theorem intervene_sub {Γ' Γ : AttackGraph P E} {blocked' blocked : E → Prop}
    (h : Γ'.Sub Γ) (hb : ∀ e, blocked e → blocked' e) :
    (Γ'.intervene blocked').Sub (Γ.intervene blocked) :=
  ⟨fun p e ⟨hpre, hnb⟩ => ⟨h.1 p e hpre, fun hbe => hnb (hb e hbe)⟩,
   fun e p ⟨hpost, hnb⟩ => ⟨h.2 e p hpost, fun hbe => hnb (hb e hbe)⟩⟩

/--
Graph descendants are monotone in the graph: a privilege-layer descendant of `S` in a
subgraph `Γ'` is also a descendant of `S` in the larger graph `Γ`.

The proof is by induction on the derivation of `Γ'.GDescend S p`. The `init` case is
immediate. In the `step` case the path ends with an edge pair `p' → e → p` of `Γ'`,
which is also an edge pair of `Γ` by `h`, so the `step` rule of `Γ` applies to the
induction hypothesis.
-/
theorem GDescend.of_sub {Γ' Γ : AttackGraph P E} (h : Γ'.Sub Γ) {S : Set P} {p : P}
    (hp : Γ'.GDescend S p) : Γ.GDescend S p := by
  induction hp with
  | init hp => exact .init hp
  | step _ hpre hpost ih => exact .step ih (h.1 _ _ hpre) (h.2 _ _ hpost)

/--
Containment transfers to subgraphs: if the attack is contained for `S` in the graph `Γ`,
then it is contained for `S` in every subgraph `Γ'` of `Γ`. In other words, a degraded
mode that contains the attack in an over-approximated attack graph also contains the
attack in the true attack graph.
-/
theorem GContained.of_sub {Γ' Γ : AttackGraph P E} (h : Γ'.Sub Γ) {S : Set P}
    (hc : Γ.GContained S) : Γ'.GContained S :=
  fun p hp => hc p (hp.of_sub h)

end AttackGraph

/-
Defines the node/value types `α`, `V` of the causal layer as implicit type variables
from some universe, where equality of causal nodes is decidable.
-/
variable {α : Type*} {V : Type*} [DecidableEq α]

omit [DecidableEq α] in
/--
Causal descendants are monotone in the causal graph and in the source set: if every
causal edge of the true model `Ms` is an edge of the model `M` (hypothesis `hG`:
`pa_{𝒢⋆}(v) ⊆ pa_{𝒢}(v)` for every `v`) and `Ys ⊆ Y`, then
`de_{𝒢⋆}(𝐘⋆) ∪ 𝐘⋆ ⊆ de_{𝒢}(𝐘) ∪ 𝐘`.

The proof takes a node `w` reached from some `y ∈ Ys` by a path in the true causal
graph. Every edge of this path is an edge of the model's graph by `hG`
(`Relation.ReflTransGen.mono`), and `y ∈ Y` by `hY`, so `w` is a descendant of `Y` in
the model's graph.
-/
theorem descendants_mono {Ms M : SCM α V} {Ys Y : Finset α}
    (hG : ∀ v, Ms.parents v ⊆ M.parents v) (hY : Ys ⊆ Y) :
    descendants Ms Ys ⊆ descendants M Y := by
  rintro w ⟨y, hy, hyw⟩
  exact ⟨y, hY hy, Relation.ReflTransGen.mono (fun p v hpv => hG v hpv) hyw⟩

/--
**Robustness of CCD to model misspecification.** Suppose that the two-layer graph used
by CCD over-approximates the true system:

* `hΓ` — attack paths: the true intervened attack graph `Γ⋆_u = Γs.intervene blockedS`
  is a subgraph of the model's intervened attack graph `Γ_u = Γ.intervene blocked`;
* `hG` — causal dependencies: every true causal edge is an edge of the model's causal
  graph (as in `ccd_correct`, `M` and `Ms` describe the degraded mode, i.e., the causal
  graphs are `𝒢_u` and `𝒢⋆_u`);
* `hY` — attacker capabilities: `𝐘⋆ \ 𝐗' ⊆ 𝐘 \ 𝐗'`.

If the degraded mode satisfies the two graphical criteria **with respect to the model**
(hypotheses `hC` and `hF`, exactly as in `ccd_correct`) and the functionality of the
degraded mode meets the critical level (hypothesis `hα`), then the degraded mode
contains the attack and preserves functionality against every attacker intervention
**in the true system**.

The hypothesis `hα` concerns the true functionality `Φ(𝓜⋆_u)`. As in `ccd_correct`, it
abstracts the causal inference step of CCD, which is assumed to be exact. This step
remains valid when the estimand is derived from the model's causal graph, since the
true causal model is compatible with that graph; see `eval_widen` below.

The proof transfers the two criteria from the model to the true system and then invokes
the results that establish the correctness of CCD. For containment, `hC` yields the
criterion `ch_{Γ_u}(ch_{Γ_u}(P̃)) ⊆ P̃` on the model's intervened graph; since every edge
of `Γ⋆_u` is an edge of `Γ_u` (`hΓ`), the criterion also holds on `Γ⋆_u`, and
`contained_of_child_child` concludes. For functionality, `descendants_mono` shows that
the true descendant set of `𝐘⋆` is a subset of the model's descendant set of `𝐘`, which
is disjoint from `J` by `hF`; hence the functionality criterion holds for the true
system and `functionality_invariant_of_disjoint` shows that no attacker intervention
changes the functionality, which is at least `α₀` by `hα`.
-/
theorem ccd_robust (Γ Γs : AttackGraph P E) (blocked blockedS : E → Prop) (Ptil : Set P)
    (M Ms : SCM α V) (Y Ys J : Finset α)
    (Φagg : ((α → V) → {x // x ∈ J} → V) → ℝ) (α₀ : ℝ)
    (hΓ : (Γs.intervene blockedS).Sub (Γ.intervene blocked))
    (hG : ∀ v, Ms.parents v ⊆ M.parents v)
    (hY : Ys ⊆ Y)
    (hC : ∀ e, ¬ blocked e → (∃ p ∈ Ptil, Γ.pre p e) → ∀ q, Γ.post e q → q ∈ Ptil)
    (hF : (↑J : Set α) ∩ descendants M Y = ∅)
    (hα : Phi Ms J Φagg noI ≥ α₀) :
    (Γs.intervene blockedS).GContained Ptil ∧ PreservesΦ Ms Ys J Φagg α₀ := by
  refine ⟨?_, ?_⟩
  · apply contained_of_child_child
    rintro e ⟨p, hpS, hpre⟩ q hpost
    obtain ⟨hpre', hnb⟩ := hΓ.1 p e hpre
    exact hC e hnb ⟨p, hpS, hpre'⟩ q (hΓ.2 e q hpost).1
  · have hFs : (↑J : Set α) ∩ descendants Ms Ys = ∅ := by
      apply Set.eq_empty_of_subset_empty
      rw [← hF]
      exact Set.inter_subset_inter_right _ (descendants_mono hG hY)
    intro a ha
    rw [functionality_invariant_of_disjoint Ms Ys J Φagg hFs a ha]
    exact hα

/--
**Robustness of CCD, stated on the edges of the two-layer graph.** A corollary of
`ccd_robust` in which the over-approximation of the attack paths is expressed directly
on the attack graph and the blocking effects: the true attack graph is a subgraph of
the model's attack graph (`hΓ`) and the model does not overstate the effect of the
degradation, i.e., every exploit that is blocked according to the model is blocked in
the true system (`hB`). By `AttackGraph.intervene_sub`, these two conditions imply
that the true intervened attack graph is a subgraph of the model's intervened attack
graph, which is the hypothesis of `ccd_robust`.
-/
theorem ccd_robust_of_edges (Γ Γs : AttackGraph P E) (blocked blockedS : E → Prop)
    (Ptil : Set P) (M Ms : SCM α V) (Y Ys J : Finset α)
    (Φagg : ((α → V) → {x // x ∈ J} → V) → ℝ) (α₀ : ℝ)
    (hΓ : Γs.Sub Γ)
    (hB : ∀ e, blocked e → blockedS e)
    (hG : ∀ v, Ms.parents v ⊆ M.parents v)
    (hY : Ys ⊆ Y)
    (hC : ∀ e, ¬ blocked e → (∃ p ∈ Ptil, Γ.pre p e) → ∀ q, Γ.post e q → q ∈ Ptil)
    (hF : (↑J : Set α) ∩ descendants M Y = ∅)
    (hα : Phi Ms J Φagg noI ≥ α₀) :
    (Γs.intervene blockedS).GContained Ptil ∧ PreservesΦ Ms Ys J Φagg α₀ :=
  ccd_robust Γ Γs blocked blockedS Ptil M Ms Y Ys J Φagg α₀
    (AttackGraph.intervene_sub hΓ hB) hG hY hC hF hα

/--
The true causal model `Ms` re-declared over the causal graph of the model `M`: the
causal functions are those of `Ms`, whereas the parents (and the topological rank that
witnesses acyclicity) are those of `M`. This is a well-defined SCM whenever the graph of
`M` contains every edge of the graph of `Ms` (hypothesis `hG`): a causal function of
`Ms` reads only the true parents of its node, which are among the parents declared by
`M`, so it simply ignores the additional parents.
-/
def SCM.widen (Ms M : SCM α V) (hG : ∀ v, Ms.parents v ⊆ M.parents v) : SCM α V where
  rank := M.rank
  parents := M.parents
  edge_rank := M.edge_rank
  f := Ms.f
  f_parents := fun v g h hgh => Ms.f_parents v g h (fun p hp => hgh p (hG v hp))

/--
**The true causal model is compatible with the over-approximated causal graph.** If the
causal graph of `M` contains every edge of the true causal graph (`hG`) and the two
graphs agree on which variables are exogenous (hypothesis `hU`: a node with parents in
the model's graph has parents in the true graph; the converse follows from `hG`), then
re-declaring the true model over the model's graph (`SCM.widen`) does not change its
behavior: every variable takes the same value under every intervention `I` and every
exogenous sample `ω`.

Consequently, the true system can be described by a causal model whose causal graph is
the one used by CCD. Any statement that holds for all causal models with that graph, in
particular an expression for the effect of a degradation intervention derived through
do-calculus, therefore applies to the true system.

The proof is by strong induction on the rank of the node in the model's graph, which
decreases along the edges of both graphs. Unfolding `eval` on both sides, the two
evaluations agree immediately if the node is intervened on. Otherwise, if the node has
true parents, both sides apply the true causal function, which reads only the true
parents (`Ms.f_parents`); these are parents in both graphs and have a strictly smaller
rank, so their values agree by the induction hypothesis. If the node has no true
parents, it has no parents in the model's graph either (`hU`), so both sides read the
exogenous sample.
-/
theorem eval_widen (Ms M : SCM α V) (hG : ∀ v, Ms.parents v ⊆ M.parents v)
    (hU : ∀ v, (M.parents v).Nonempty → (Ms.parents v).Nonempty)
    (I : α → Option V) (ω : α → V) :
    ∀ v, eval (Ms.widen M hG) I ω v = eval Ms I ω v := by
  have key : ∀ n, ∀ v, M.rank v = n → eval (Ms.widen M hG) I ω v = eval Ms I ω v := by
    intro n
    induction n using Nat.strong_induction_on with
    | _ n ih =>
      intro v hrank
      rw [eval_def, eval_def]
      cases I v with
      | some x => rfl
      | none =>
          by_cases hne : (Ms.parents v).Nonempty
          · have hneM : (M.parents v).Nonempty := hne.mono (hG v)
            simp only [SCM.widen, hne, hneM, if_true]
            apply Ms.f_parents
            intro p hp
            have hpM : p ∈ M.parents v := hG v hp
            have hplt : M.rank p < n := hrank ▸ M.edge_rank v p hpM
            simp only [hp, hpM, dif_pos]
            exact ih (M.rank p) hplt p rfl
          · have hneM : ¬ (M.parents v).Nonempty := fun h => hne (hU v h)
            simp only [SCM.widen, hne, hneM, if_false]
  intro v
  exact key (M.rank v) v rfl

/--
The functionality of the true causal model is unchanged when the model is re-declared
over the over-approximated causal graph (`SCM.widen`), under every intervention `I`.
This is `eval_widen` lifted to the functionality `Φ`, which depends on the causal model
only through the values of the functionality variables `J`.
-/
theorem Phi_widen (Ms M : SCM α V) (hG : ∀ v, Ms.parents v ⊆ M.parents v)
    (hU : ∀ v, (M.parents v).Nonempty → (Ms.parents v).Nonempty)
    (J : Finset α) (Φagg : ((α → V) → {x // x ∈ J} → V) → ℝ) (I : α → Option V) :
    Phi (Ms.widen M hG) J Φagg I = Phi Ms J Φagg I := by
  unfold Phi
  congr 1
  funext ω p
  exact eval_widen Ms M hG hU I ω p

end CCD
