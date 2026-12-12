"""
The two-layer system model for the hotel reservation application of DeathStarBench:
eight microservices, nine datastores, and a service registry.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import ClassVar, Dict, FrozenSet, List, Mapping, Set, Tuple
import networkx as nx
import numpy as np
import pandas as pd
from ccd.system.system_model import SystemModel

SERVICES: List[str] = ["frontend", "geo", "profile", "rate", "recommendation", "reservation", "search", "user"]
DATASTORES: List[str] = [
    "memcached-profile", "memcached-rate", "memcached-reserve", "mongodb-geo", "mongodb-profile",
    "mongodb-rate", "mongodb-recommendation", "mongodb-reservation", "mongodb-user",
]
REGISTRY = "consul"
REQUEST_TYPES: List[str] = ["search", "recommend", "login", "reserve"]

# R_r: the calls between microservices that request type r requires
_CALLS: Dict[str, List[Tuple[str, str]]] = {
    "search": [("frontend", "search"), ("search", "geo"), ("search", "rate")],
    "recommend": [],
    "login": [("frontend", "user")],
    "reserve": [("frontend", "reservation")],
}
# D_s: the datastores that microservice s requires to serve requests
_STORES: Dict[str, List[str]] = {
    "profile": ["memcached-profile"],
    "rate": ["memcached-rate"],
    "reservation": ["memcached-reserve"],
}
_RESERVATION_DB: Tuple[str, str] = ("reservation", "mongodb-reservation")
# Mean offered load (requests/s) per request type in the two configurations, keyed by the critical request type
_OFFERED_LOAD: Dict[str, Dict[str, float]] = {
    "search": {"search": 600.0, "recommend": 390.0, "login": 5.0, "reserve": 5.0},
    "reserve": {"search": 450.0, "recommend": 400.0, "login": 100.0, "reserve": 50.0},
}

# Nominal-operation parameters
_P_CLOSED = 0.02
_K_LOW = 0.9
_W_SPREAD = 0.5
_T_NOISE = 0.01


@dataclass
class DsbSystem(SystemModel):
    """The hotel reservation instance where the attacker holds the microservice ``compromised``."""

    CRITICAL_SHARE: ClassVar[float] = 0.6
    use_known_product_mechanisms: ClassVar[bool] = True
    alpha_fraction: ClassVar[float] = 0.5

    compromised: str
    critical_request: str = "search"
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
    def W(r: str) -> str:
        """Offered load of request type ``r``."""
        return f"W[{r}]"

    @staticmethod
    def T(r: str) -> str:
        """Successful requests of type ``r``."""
        return f"T[{r}]"

    @staticmethod
    def A(s: str) -> str:
        """1 if microservice ``s`` is deployed, 0 if it is removed."""
        return f"A[{s}]"

    @staticmethod
    def N(s: str, x: str) -> str:
        """1 if the network policy allows microservice ``s`` to reach component ``x``, 0 otherwise."""
        return f"N[{s}->{x}]"

    @staticmethod
    def integrity(d: str) -> str:
        """Integrity of datastore ``d``."""
        return f"I[{d}]"

    @staticmethod
    def K(s: str) -> str:
        """Capacity of microservice ``s``."""
        return f"K[{s}]"

    @staticmethod
    def L(s: str) -> str:
        """Load that microservice ``s`` can carry."""
        return f"L[{s}]"

    @staticmethod
    def H(s: str) -> str:
        """Load that microservice ``s`` serves."""
        return f"H[{s}]"

    @staticmethod
    def P(x: str) -> str:
        return f"P[{x}]"

    @staticmethod
    def E(s: str, d: str) -> str:
        """Lateral movement from microservice ``s`` to datastore ``d``."""
        return f"E[{s}->{d}]"

    def __post_init__(self) -> None:
        if self.compromised not in SERVICES:
            raise ValueError(f"unknown microservice {self.compromised!r}")
        if self.critical_request not in _OFFERED_LOAD:
            raise ValueError(f"unknown critical request type {self.critical_request!r}")
        self._build()

    @staticmethod
    def required_services(r: str) -> List[str]:
        """S_r: the microservices that request type ``r`` requires."""
        return sorted({"frontend"} | {s for call in _CALLS[r] for s in call})

    def _build(self) -> None:
        g = self.graph
        targets = DATASTORES + [REGISTRY]
        pf: Dict[str, FrozenSet[str]] = {}
        g.add_nodes_from(self.integrity(d) for d in targets)
        for s in SERVICES:
            parents = [self.K(s)]
            for d in _STORES.get(s, []):
                parents += [self.N(s, d), self.integrity(d)]
            pf[self.L(s)] = frozenset(parents)      # L_s = K_s * prod_{d in D_s} N_{s,d} * I_d
            pf[self.H(s)] = frozenset({self.A(s), self.L(s)})      # H_s = A_s * L_s
        for r in REQUEST_TYPES:
            parents = [self.W(r)] + [self.H(s) for s in self.required_services(r)]
            parents += [self.N(s, x) for s, x in _CALLS[r]]
            if r == "reserve":
                parents += [self.N(*_RESERVATION_DB), self.integrity(_RESERVATION_DB[1])]
            pf[self.T(r)] = frozenset(parents)      # T_r = W_r * prod_{s in S_r} H_s * prod_{(s,s') in R_r} N_{s,s'}
        for out, factors in pf.items():
            for parent in factors:
                g.add_edge(parent, out)
        self.product_functions = pf
        self.throughput_nodes = set(g.nodes)
        self.functionality = {self.T(r) for r in REQUEST_TYPES}

        gamma = self.attack_graph
        self.privileges = {self.P(x) for x in SERVICES + targets}
        gamma.add_nodes_from(self.privileges)
        blocking = []
        for s in SERVICES:
            for d in targets:
                gamma.add_edge(self.P(s), self.E(s, d))
                gamma.add_edge(self.E(s, d), self.P(d))
                self.exploits.add(self.E(s, d))
                blocking += [(frozenset({self.N(s, d)}), self.E(s, d)), (frozenset({self.A(s)}), self.E(s, d))]
        self.attained = {self.P(self.compromised)}
        self.capability_edges = frozenset(
            [(frozenset({self.P(s)}), self.L(s)) for s in SERVICES]
            + [(frozenset({self.P(d)}), self.integrity(d)) for d in targets]
        )
        self.blocking_edges = frozenset(blocking)
        self.operator_controlled = (
            {self.A(s) for s in SERVICES}
            | {self.N(s, d) for s in SERVICES for d in targets}
            | {self.N(s, x) for r in REQUEST_TYPES for s, x in _CALLS[r]}
        )

    def degradation_cost(self, var: str) -> float:
        """Network policies are dropped from a candidate mode before microservice removals."""
        return 1.0 if var.startswith("N[") else 0.0

    @property
    def offered_load(self) -> Mapping[str, float]:
        return _OFFERED_LOAD[self.critical_request]

    @property
    def functionality_weights(self) -> Mapping[str, float]:
        """The critical request type carries ``CRITICAL_SHARE`` of Phi; the rest is split by offered load."""
        load = self.offered_load
        rest = sum(load[r] for r in REQUEST_TYPES if r != self.critical_request)
        weights: Dict[str, float] = {}
        for r in REQUEST_TYPES:
            if r == self.critical_request:
                weights[self.T(r)] = self.CRITICAL_SHARE / load[r]
            else:
                weights[self.T(r)] = (1.0 - self.CRITICAL_SHARE) / rest
        return weights

    def generate_dataset(self, steps: int = 10_000, seed: int = 0) -> pd.DataFrame:
        """Return ``steps`` rows of nominal operation over the observed variables."""
        rng = np.random.RandomState(seed)
        data: Dict[str, np.ndarray] = {}
        for node in sorted(self.graph.nodes):
            if node.startswith(("A[", "N[")):
                data[node] = (rng.uniform(0.0, 1.0, steps) > _P_CLOSED).astype(float)
            elif node.startswith("I["):
                data[node] = np.ones(steps)
            elif node.startswith("K["):
                data[node] = rng.uniform(_K_LOW, 1.0, steps)
        for r in REQUEST_TYPES:
            mean = self.offered_load[r]
            data[self.W(r)] = rng.uniform(mean * (1.0 - _W_SPREAD), mean * (1.0 + _W_SPREAD), steps)
        for node in nx.topological_sort(self.graph):
            if node in self.product_functions:
                data[node] = np.prod([data[p] for p in sorted(self.product_functions[node])], axis=0)
        for r in REQUEST_TYPES:
            data[self.T(r)] = data[self.T(r)] + rng.normal(0.0, _T_NOISE * self.offered_load[r], steps)
        return pd.DataFrame(data)
