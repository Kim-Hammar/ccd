"""
The two-layer system model for the CAGE-4 benchmark: an enterprise network with eight security zones.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import ClassVar, Dict, FrozenSet, List, Mapping, Set, Tuple
import networkx as nx
from ccd.system.system_model import SystemModel

CONTRACTOR = "contractor_network_subnet"
RESTRICTED_A = "restricted_zone_a_subnet"
OPERATIONAL_A = "operational_zone_a_subnet"
RESTRICTED_B = "restricted_zone_b_subnet"
OPERATIONAL_B = "operational_zone_b_subnet"
PUBLIC = "public_access_zone_subnet"
ADMIN = "admin_network_subnet"
OFFICE = "office_network_subnet"
ZONES: List[str] = [CONTRACTOR, RESTRICTED_A, OPERATIONAL_A, RESTRICTED_B, OPERATIONAL_B, PUBLIC, ADMIN, OFFICE]

# Zone pairs between which the attacker can move laterally (in both directions)
_LINKS: List[Tuple[str, str]] = [
    (CONTRACTOR, RESTRICTED_A), (CONTRACTOR, RESTRICTED_B), (CONTRACTOR, PUBLIC),
    (RESTRICTED_A, OPERATIONAL_A), (RESTRICTED_B, OPERATIONAL_B), (PUBLIC, ADMIN), (PUBLIC, OFFICE),
]

# Weights (w_i, w~_i) of local work L_i and service access A_i per mission phase; (1, 1) unless listed
_WEIGHTS: Dict[int, Dict[str, Tuple[float, float]]] = {
    0: {CONTRACTOR: (0.0, 5.0), RESTRICTED_A: (1.0, 3.0), RESTRICTED_B: (1.0, 3.0)},
    1: {CONTRACTOR: (0.0, 0.0), RESTRICTED_A: (2.0, 1.0), OPERATIONAL_A: (10.0, 0.0)},
    2: {CONTRACTOR: (0.0, 0.0), RESTRICTED_A: (1.0, 3.0), RESTRICTED_B: (2.0, 1.0), OPERATIONAL_B: (10.0, 0.0)},
}


@dataclass
class CageSystem(SystemModel):
    """The CAGE-4 instance for mission phase ``phase``; the attacker holds the zones ``compromised``."""

    alpha_fraction: ClassVar[float] = 0.75

    phase: int = 0
    compromised: FrozenSet[str] = frozenset({CONTRACTOR})
    graph: nx.DiGraph = field(default_factory=nx.DiGraph)
    attack_graph: nx.DiGraph = field(default_factory=nx.DiGraph)
    operator_controlled: Set[str] = field(default_factory=set)
    functionality: Set[str] = field(default_factory=set)
    privileges: Set[str] = field(default_factory=set)
    exploits: Set[str] = field(default_factory=set)
    attained: Set[str] = field(default_factory=set)
    capability_edges: FrozenSet[Tuple[FrozenSet[str], str]] = field(default_factory=frozenset)
    blocking_edges: FrozenSet[Tuple[FrozenSet[str], str]] = field(default_factory=frozenset)
    throughput_nodes: Set[str] = field(default_factory=set)
    product_functions: Dict[str, FrozenSet[str]] = field(default_factory=dict)

    @staticmethod
    def F(j: str, i: str) -> str:
        """Firewall of zone ``j``: 1 if traffic from zone ``i`` is allowed, 0 if it is blocked."""
        return f"F[{j}<-{i}]"

    @staticmethod
    def S(i: str) -> str:
        """Availability of the services in zone ``i``."""
        return f"S[{i}]"

    @staticmethod
    def L(i: str) -> str:
        """Successful local work per time step by the users in zone ``i``."""
        return f"L[{i}]"

    @staticmethod
    def A(i: str) -> str:
        """Successful service accesses per time step by the users in zone ``i``."""
        return f"A[{i}]"

    @staticmethod
    def U(i: str) -> str:
        """Number of users in zone ``i``."""
        return f"U[{i}]"

    @staticmethod
    def P(i: str) -> str:
        return f"P[{i}]"

    @staticmethod
    def E(i: str, j: str) -> str:
        """Lateral movement from zone ``i`` to zone ``j``."""
        return f"E[{i}->{j}]"

    def __post_init__(self) -> None:
        if self.phase not in _WEIGHTS:
            raise ValueError(f"unknown mission phase {self.phase}")
        self._build()

    def _build(self) -> None:
        g = self.graph
        for j in ZONES:
            if j == CONTRACTOR:
                continue
            for i in ZONES:
                if i != j:
                    g.add_edge(self.F(j, i), self.A(j))
                    g.add_edge(self.F(j, i), self.A(i))
                    self.operator_controlled.add(self.F(j, i))
        for i in ZONES:
            g.add_edge(self.S(i), self.L(i))
            g.add_edge(self.U(i), self.L(i))
            g.add_edge(self.U(i), self.A(i))

        gamma = self.attack_graph
        gamma.add_nodes_from(self.P(i) for i in ZONES)
        blocking = []
        for i, j in _LINKS + [(j, i) for i, j in _LINKS]:
            gamma.add_edge(self.P(i), self.E(i, j))
            gamma.add_edge(self.E(i, j), self.P(j))
            self.exploits.add(self.E(i, j))
            if j != CONTRACTOR:
                blocking.append((frozenset({self.F(j, i)}), self.E(i, j)))

        self.functionality = set(self.functionality_weights)
        self.privileges = {self.P(i) for i in ZONES}
        self.attained = {self.P(i) for i in self.compromised}
        self.capability_edges = frozenset((frozenset({self.P(i)}), self.S(i)) for i in ZONES)
        self.blocking_edges = frozenset(blocking)
        self.throughput_nodes = set(g.nodes) - {self.S(i) for i in ZONES}

    @property
    def functionality_weights(self) -> Mapping[str, float]:
        weights: Dict[str, float] = {}
        for i in ZONES:
            w_local, w_access = _WEIGHTS[self.phase].get(i, (1.0, 1.0))
            if w_local > 0:
                weights[self.L(i)] = w_local
            if w_access > 0:
                weights[self.A(i)] = w_access
        return weights
