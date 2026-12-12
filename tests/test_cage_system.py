"""Unit tests for the CAGE-4 model."""

import networkx as nx
import pytest
from ccd.ccd import select_intervention
from ccd.system.cage_system import CONTRACTOR, OPERATIONAL_A, PUBLIC, RESTRICTED_A, RESTRICTED_B, ZONES, CageSystem
from ccd.util.graph_util import attainable_privileges, blocked_exploits, check_criteria, worst_case_attack

S = CageSystem


def _d1_mode() -> dict:
    return {S.F(j, CONTRACTOR): 0 for j in (RESTRICTED_A, RESTRICTED_B, PUBLIC)}


def test_causal_graph_is_a_dag_over_the_zone_variables():
    s = S()
    assert nx.is_directed_acyclic_graph(s.graph)
    for i in ZONES:
        assert set(s.graph.predecessors(S.L(i))) == {S.S(i), S.U(i)}
        assert s.graph.has_edge(S.U(i), S.A(i))
    assert s.graph.has_edge(S.F(RESTRICTED_A, CONTRACTOR), S.A(RESTRICTED_A))
    assert s.graph.has_edge(S.F(RESTRICTED_A, CONTRACTOR), S.A(CONTRACTOR))


def test_roles_match_spec():
    s = S()
    assert len(s.operator_controlled) == 7 * 7
    assert not any(var.startswith(f"F[{CONTRACTOR}<-") for var in s.operator_controlled)
    assert s.attained == {S.P(CONTRACTOR)}
    assert s.attacker_controlled == {S.S(CONTRACTOR)}
    assert s.throughput_nodes == set(s.graph.nodes) - {S.S(i) for i in ZONES}
    assert set(s.attack_graph.nodes).isdisjoint(set(s.graph.nodes))


def test_attack_graph_follows_the_zone_links():
    s = S()
    assert len(s.exploits) == 14
    assert attainable_privileges(s, set()) == s.privileges
    assert blocked_exploits(s, {S.F(RESTRICTED_A, CONTRACTOR)}) == {S.E(CONTRACTOR, RESTRICTED_A)}
    assert blocked_exploits(s, set(s.operator_controlled)) == {e for e in s.exploits
                                                               if not e.endswith(f"->{CONTRACTOR}]")}


def test_functionality_weights_depend_on_the_mission_phase():
    assert S(phase=0).functionality_weights[S.A(CONTRACTOR)] == 5.0
    assert S.L(CONTRACTOR) not in S(phase=0).functionality
    assert S(phase=1).functionality_weights[S.L(OPERATIONAL_A)] == 10.0
    assert S.A(OPERATIONAL_A) not in S(phase=1).functionality
    assert S.A(CONTRACTOR) not in S(phase=2).functionality
    with pytest.raises(ValueError):
        S(phase=3)


def test_selects_expected_mode_in_every_mission_phase():
    for phase in range(3):
        u = select_intervention(S(phase=phase))
        assert u is not None
        assert u.variables == _d1_mode()


def test_mode_satisfies_criteria_and_is_minimal():
    s = S()
    assert check_criteria(s, _d1_mode()).ok
    assert attainable_privileges(s, set(_d1_mode())) == s.attained
    for drop in _d1_mode():
        reduced = {k: v for k, v in _d1_mode().items() if k != drop}
        assert not check_criteria(s, reduced).ok


def test_worst_case_attack_covers_the_reachable_zones():
    s = S()
    assert worst_case_attack(s, _d1_mode()) == {S.S(CONTRACTOR): 0}
    assert set(worst_case_attack(s, {})) == {S.S(i) for i in ZONES}


def test_compromised_zones_extend_the_attained_privileges():
    s = S(compromised=frozenset({CONTRACTOR, RESTRICTED_A}))
    assert s.attained == {S.P(CONTRACTOR), S.P(RESTRICTED_A)}
    assert S.P(OPERATIONAL_A) in attainable_privileges(s, set(_d1_mode()))
