"""
Ablation study of CCD on the three testbed models (first degraded mode, D_1 situation).

Three variants select a degraded mode:

* ``ccd``      -- the full method (``select_intervention``).
* ``no_attack`` -- CCD without the attack graph: only the functionality criterion drives the
  selection (the attack graph and the blocking edges are removed from the model).
* ``no_causal`` -- CCD without the causal model: the smallest set of blocking interventions
  that satisfies the containment criterion, selected from the attack graph alone (no
  functionality criterion and no causal knowledge about the effects of a degradation).

Every selected mode is evaluated on the true model under the worst-case attack, with the same
convention as the LLM baseline (``llm_baseline.py``): Phi under the worst-case attacker
intervention if the mode contains the attack, and Phi under maximal attack impact otherwise.

The second part of the ablation concerns the prediction of the degraded mode's functionality:
the causal estimate of CCD versus the observational estimate that is available without a
causal model (conditioning on the nominal data), both compared with the testbed measurement.

Outputs ``ablation.csv``, ``ablation.png`` and the pgfplots tables ``ablation.tex``.

Usage:
  python ablation.py
"""

from __future__ import annotations
import copy
import math
import os
import random
import warnings
from typing import Dict, List, Mapping, Optional, Set
warnings.filterwarnings("ignore")
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
import pandas as pd
import llm_baseline as base
from ccd.ccd import select_intervention
from ccd.system.system_model import SystemModel
from ccd.util.graph_util import check_criteria
from ccd.util.inference_util import naive_estimate, policy_phi, split_policy_weights
from ccd.util.sort_util import sort_key

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_TESTBEDS = ["it", "5g", "ics"]
_TESTBED_DIRS = {"it": "it_system", "5g": "5g_ran", "ics": "ics"}
_TESTBED_LABELS = {"it": "IT system", "5g": "5G network", "ics": "ICS"}
_VARIANTS = ["ccd", "no_causal", "no_attack"]
_VARIANT_LABELS = {"ccd": "CCD", "no_causal": "w/o causal model", "no_attack": "w/o attack graph"}
_VARIANT_COLORS = {"ccd": "#1baf7a", "no_causal": "#2a78d6", "no_attack": "#eb6834"}
_REPS = 20
# Functionality of the first degraded mode measured on the 5G testbed (% of nominal). The 5G
# validation measurements are collected on a separate Linux host and are not versioned here.
_MEASURED_5G_PCT = 76.3


def without_attack_graph(system: SystemModel) -> SystemModel:
    """A copy of ``system`` whose attack graph has no edges and that has no blocking edges."""
    ablated = copy.deepcopy(system)
    gamma = nx.DiGraph()
    gamma.add_nodes_from(system.attack_graph.nodes)
    ablated.attack_graph = gamma
    ablated.blocking_edges = frozenset()
    return ablated


def containment_only_mode(system: SystemModel) -> Optional[Dict[str, int]]:
    """A minimal set of blocking interventions that satisfies the containment criterion."""
    gamma = system.attack_graph
    unconceded = {
        e for e in system.exploits
        if e in gamma and not set(gamma.successors(e)) <= system.attained
    }
    candidates: Set[str] = set()
    for required, e in system.blocking_edges:
        if e in unconceded:
            candidates |= required

    def do_of(variables: Set[str]) -> Dict[str, int]:
        return {v: system.degraded_value(v) for v in sorted(variables, key=sort_key)}

    active = set(candidates)
    if not check_criteria(system, do_of(active)).contained:
        return None
    for var in sorted(candidates, key=sort_key):
        if check_criteria(system, do_of(active - {var})).contained:
            active -= {var}
    return do_of(active)


def select_mode(variant: str, system: SystemModel) -> Optional[Dict[str, int]]:
    """The degraded mode selected by ``variant`` for ``system`` (``None`` if no mode is found)."""
    if variant == "no_causal":
        return containment_only_mode(system)
    model = without_attack_graph(system) if variant == "no_attack" else system
    u = select_intervention(model)
    return None if u is None else dict(u.variables)


def worst_case_pct(testbed: str, system: SystemModel, data: pd.DataFrame,
                   do: Mapping[str, int], phi_nominal: float) -> float:
    """Phi of the mode ``do`` under the worst-case attack on the true model, in % of nominal."""
    if check_criteria(system, dict(do)).contained:
        phi = base.worst_case_phi(testbed, system, data, do, None)
    else:
        phi = base.max_impact_phi(testbed, phi_nominal)
    return 100.0 * phi / phi_nominal


def run_structural() -> Dict[str, Dict[str, Dict[str, object]]]:
    """Per testbed and variant: the selected mode, the criteria, and the worst-case Phi."""
    results: Dict[str, Dict[str, Dict[str, object]]] = {}
    for testbed in _TESTBEDS:
        system = base.build_system(testbed)
        data = base.load_data(testbed)
        phi_nominal = base.testbed_nominal_phi(testbed, system, data)
        results[testbed] = {}
        for variant in _VARIANTS:
            do = select_mode(variant, system)
            if do is None:
                results[testbed][variant] = {"mode": None, "contained": False, "functional": False,
                                             "mean": float("nan"), "std": float("nan")}
                continue
            criteria = check_criteria(system, dict(do))
            reps = 1 if not criteria.contained else _REPS
            values = []
            for seed in range(reps):
                # common random numbers: every variant is evaluated on the same samples, so
                # modes with the same functionality under attack obtain the same estimate
                np.random.seed(seed)
                random.seed(seed)
                values.append(worst_case_pct(testbed, system, data, do, phi_nominal))
            results[testbed][variant] = {"mode": do, "contained": criteria.contained,
                                         "functional": criteria.functional,
                                         "mean": float(np.mean(values)), "std": float(np.std(values))}
            print(f"  [{testbed}] {_VARIANT_LABELS[variant]:18s} contained={criteria.contained!s:5s} "
                  f"functional={criteria.functional!s:5s} Phi = {np.mean(values):5.1f}% "
                  f"+- {np.std(values):.1f}  mode = {do}")
        results[testbed]["alpha"] = {"mean": 100.0 * system.alpha_fraction}
    return results


def run_prediction() -> Dict[str, Dict[str, float]]:
    """Per testbed: measured, causal (CCD) and observational estimate of Phi(M_u), % of nominal."""
    results: Dict[str, Dict[str, float]] = {}
    for testbed in _TESTBEDS:
        system = base.build_system(testbed)
        data = base.load_data(testbed)
        phi_nominal = base.testbed_nominal_phi(testbed, system, data)
        do = select_mode("ccd", system)
        assert do is not None
        evaluation = pd.read_csv(os.path.join(_ROOT, "testbeds", _TESTBED_DIRS[testbed],
                                              "evaluation", "evaluation_barplot.csv"),
                                 index_col="mode")
        measured = float(evaluation.loc["d1", "measured"])
        if math.isnan(measured) and testbed == "5g":
            measured = _MEASURED_5G_PCT
        causal = float(evaluation.loc["d1", "inferred"])
        estimable, policy = split_policy_weights(system.functionality_weights,
                                                 system.operator_controlled)
        naive = naive_estimate(data, do, weights=estimable)
        observational = (float("nan") if math.isnan(naive)
                         else 100.0 * (naive + policy_phi(policy, do)) / phi_nominal)
        results[testbed] = {"measured": measured, "causal": causal, "observational": observational,
                            "causal_error": abs(causal - measured),
                            "observational_error": abs(observational - measured)}
        print(f"  [{testbed}] measured = {measured:5.1f}%  causal = {causal:5.1f}%  "
              f"observational = {observational:5.1f}%")
    return results


def plot(structural: Dict[str, Dict[str, Dict[str, object]]],
         prediction: Dict[str, Dict[str, float]], path: str = "ablation.png") -> None:
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(5.2, 5.4))
    x = np.arange(len(_TESTBEDS), dtype=float)
    width = 0.26
    for k, variant in enumerate(_VARIANTS):
        means = [float(structural[t][variant]["mean"]) for t in _TESTBEDS]  # type: ignore[arg-type]
        stds = [float(structural[t][variant]["std"]) for t in _TESTBEDS]  # type: ignore[arg-type]
        ax1.bar(x + (k - 1) * width, means, width, yerr=stds, capsize=2,
                color=_VARIANT_COLORS[variant], label=_VARIANT_LABELS[variant])
    for i, testbed in enumerate(_TESTBEDS):
        alpha = float(structural[testbed]["alpha"]["mean"])  # type: ignore[arg-type]
        ax1.hlines(alpha, i - 0.45, i + 0.45, colors="black", linestyles="dashed", linewidth=1,
                   label="Critical functionality" if i == 0 else None)
    ax1.set_xticks(x)
    ax1.set_xticklabels([_TESTBED_LABELS[t] for t in _TESTBEDS])
    ax1.set_ylabel("% of nominal functionality")
    ax1.set_ylim(0, 100)
    ax1.set_title("Functionality under worst-case attack", fontsize=10)
    ax1.legend(fontsize=7, ncol=2)

    for k, (key, variant) in enumerate([("causal_error", "ccd"), ("observational_error", "no_causal")]):
        values = [prediction[t][key] for t in _TESTBEDS]
        ax2.bar(x + (k - 0.5) * width, [0.0 if math.isnan(v) else v for v in values], width,
                color=_VARIANT_COLORS[variant], label=_VARIANT_LABELS[variant])
        for i, v in enumerate(values):
            if math.isnan(v):
                ax2.text(x[i] + (k - 0.5) * width, 0.5, "n/a", ha="center", va="bottom", fontsize=7)
    ax2.set_xticks(x)
    ax2.set_xticklabels([_TESTBED_LABELS[t] for t in _TESTBEDS])
    ax2.set_ylabel("Prediction error (pp)")
    ax2.set_title("Error of the predicted functionality of the degraded mode", fontsize=10)
    ax2.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)
    print(f"Saved plot to {path}")


def write_csv(structural: Dict[str, Dict[str, Dict[str, object]]],
              prediction: Dict[str, Dict[str, float]], path: str = "ablation.csv") -> None:
    lines: List[str] = ["testbed,quantity,variant,value,std,contained,functional"]
    for testbed in _TESTBEDS:
        for variant in _VARIANTS:
            r = structural[testbed][variant]
            lines.append(f"{testbed},worst_case_phi_pct,{variant},{r['mean']:.2f},{r['std']:.2f},"
                         f"{int(bool(r['contained']))},{int(bool(r['functional']))}")
        lines.append(f"{testbed},alpha_pct,,{structural[testbed]['alpha']['mean']:.2f},,,")
        for key in ("measured", "causal", "observational", "causal_error", "observational_error"):
            lines.append(f"{testbed},{key}_pct,,{prediction[testbed][key]:.2f},,,")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Saved data to {path}")


def write_pgf(structural: Dict[str, Dict[str, Dict[str, object]]],
              prediction: Dict[str, Dict[str, float]], path: str = "ablation.tex") -> None:
    lines = ["% CCD ablation data (first degraded mode). idx: 0 = IT system, 1 = 5G network, 2 = ICS.",
             "% Worst-case functionality in % of nominal (mean and std) per variant, and alpha.",
             "\\pgfplotstableread{",
             "idx ccd ccd_std no_causal no_causal_std no_attack no_attack_std alpha"]
    for i, testbed in enumerate(_TESTBEDS):
        r = structural[testbed]
        lines.append(f"{i} " + " ".join(f"{r[v]['mean']:.2f} {r[v]['std']:.2f}" for v in _VARIANTS)
                     + f" {r['alpha']['mean']:.2f}")
    lines += ["}\\ccdablationstructural", "",
              "% Predicted vs measured functionality of the degraded mode, in % of nominal",
              "% (nan = the observational estimate cannot be computed).",
              "\\pgfplotstableread{",
              "idx measured causal observational causal_error observational_error"]
    for i, testbed in enumerate(_TESTBEDS):
        p = prediction[testbed]
        lines.append(f"{i} {p['measured']:.2f} {p['causal']:.2f} {p['observational']:.2f} "
                     f"{p['causal_error']:.2f} {p['observational_error']:.2f}")
    lines += ["}\\ccdablationprediction", ""]
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Saved pgfplots tables to {path}")


def main() -> None:
    print("Worst-case functionality of the selected modes...")
    structural = run_structural()
    print("Prediction of the degraded mode's functionality...")
    prediction = run_prediction()
    plot(structural, prediction)
    write_csv(structural, prediction)
    write_pgf(structural, prediction)


if __name__ == "__main__":
    main()
