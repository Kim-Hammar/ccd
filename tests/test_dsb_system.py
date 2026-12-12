"""Unit tests for the DeathStarBench (hotel reservation) model."""

import warnings
import networkx as nx
import pytest

warnings.filterwarnings("ignore")
from ccd.ccd import select_intervention
from ccd.system.dsb_system import DATASTORES, REGISTRY, REQUEST_TYPES, SERVICES, DsbSystem
from ccd.util.graph_util import attainable_privileges, blocked_exploits, check_criteria, worst_case_attack
from ccd.util.scenario_util import run_ccd_on_benchmark

S = DsbSystem


def test_causal_graph_is_a_dag_of_known_products():
    s = S("geo")
    assert nx.is_directed_acyclic_graph(s.graph)
    rate_cache = {S.N("rate", "memcached-rate"), S.integrity("memcached-rate")}
    assert s.product_functions[S.L("rate")] == {S.K("rate")} | rate_cache
    assert s.product_functions[S.H("geo")] == {S.A("geo"), S.L("geo")}
    assert s.product_functions[S.T("search")] == {
        S.W("search"), S.H("frontend"), S.H("search"), S.H("geo"), S.H("rate"),
        S.N("frontend", "search"), S.N("search", "geo"), S.N("search", "rate"),
    }
    reservation_db = {S.N("reservation", "mongodb-reservation"), S.integrity("mongodb-reservation")}
    assert reservation_db <= s.product_functions[S.T("reserve")]
    for out, factors in s.product_functions.items():
        assert set(s.graph.predecessors(out)) == factors


def test_roles_match_spec():
    s = S("geo")
    assert s.functionality == {S.T(r) for r in REQUEST_TYPES}
    assert {S.A(x) for x in SERVICES} <= s.operator_controlled
    assert s.attained == {S.P("geo")}
    assert s.attacker_controlled == {S.L("geo")}
    assert s.throughput_nodes == set(s.graph.nodes)
    assert set(s.attack_graph.nodes).isdisjoint(set(s.graph.nodes))
    with pytest.raises(ValueError):
        S("mongodb-geo")
    with pytest.raises(ValueError):
        S("geo", critical_request="login")


def test_attack_graph_reaches_every_datastore_and_the_registry():
    s = S("geo")
    targets = DATASTORES + [REGISTRY]
    assert len(s.exploits) == len(SERVICES) * len(targets)
    assert attainable_privileges(s, set()) == {S.P("geo")} | {S.P(d) for d in targets}
    assert blocked_exploits(s, {S.A("geo")}) == {S.E("geo", d) for d in targets}
    assert blocked_exploits(s, {S.N("geo", REGISTRY)}) == {S.E("geo", REGISTRY)}


def test_functionality_weights_give_the_critical_request_its_share():
    for critical in ("search", "reserve"):
        s = S("geo", critical_request=critical)
        share = {r: s.functionality_weights[S.T(r)] * s.offered_load[r] for r in REQUEST_TYPES}
        assert share[critical] == pytest.approx(S.CRITICAL_SHARE)
        assert sum(share.values()) == pytest.approx(1.0)


def test_selects_removal_of_the_compromised_microservice():
    for service in SERVICES:
        s = S(service)
        u = select_intervention(s)
        assert u is not None
        assert u.variables == {S.A(service): 0}
        assert check_criteria(s, u.variables).ok
        assert attainable_privileges(s, set(u.variables)) == s.attained


def test_no_degradation_attack_covers_the_datastores():
    s = S("geo")
    attack = worst_case_attack(s, {})
    assert set(attack) == {S.L("geo")} | {S.integrity(d) for d in DATASTORES + [REGISTRY]}
    assert worst_case_attack(s, {S.A("geo"): 0}) == {S.L("geo"): 0}


def test_reference_sim_roundtrip_is_feasible_unless_the_critical_request_is_lost():
    for service, critical, feasible in [("geo", "search", False), ("user", "search", True), ("geo", "reserve", True)]:
        s = S(service, critical_request=critical)
        data = s.generate_dataset(steps=3000, seed=1)
        result = run_ccd_on_benchmark(s, data, title="test", num_samples=3000)
        assert result.intervention is not None
        assert result.intervention.variables == {S.A(service): 0}
        assert result.feasible == feasible
        assert 0.0 < result.phi < result.alpha / s.alpha_fraction
