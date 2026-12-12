"""
Shared helpers for the CAGE-4 scripts: environment creation, attackers, and readouts of the simulator state.
"""

from __future__ import annotations
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple
from CybORG import CybORG
from CybORG.Agents import EnterpriseGreenAgent, FiniteStateRedAgent, SleepAgent
from CybORG.Agents.Wrappers import EnterpriseMAE
from CybORG.Shared import Observation
from CybORG.Simulator.Actions.ConcreteActions.PhishingEmail import PhishingEmail
from CybORG.Simulator.Actions.GreenActions import GreenAccessService, GreenLocalWork
from CybORG.Simulator.Scenarios import EnterpriseScenarioGenerator
from ccd.system.cage_system import CageSystem, ZONES

EPISODE_LENGTH = 500


class UnseenRedAgent(FiniteStateRedAgent):
    """An attacker with a different behavior than the default one: it skips stealth and prioritizes impact."""

    def __init__(self, name=None, np_random=None, agent_subnets=None):
        super().__init__(name=name, np_random=np_random, agent_subnets=agent_subnets)
        self.prioritise_servers = True

    def state_transitions_probability(self) -> Dict[str, List[Optional[float]]]:
        """Columns: DiscoverRemoteSystems, AggressiveServiceDiscovery, StealthServiceDiscovery,
        DiscoverDeception, ExploitRemoteService, PrivilegeEscalate, Impact, DegradeServices, Withdraw."""
        return {
            "K": [0.0, 1.0, 0.0, None, None, None, None, None, None],
            "KD": [None, 1.0, 0.0, None, None, None, None, None, None],
            "S": [0.0, None, None, 0.0, 1.0, None, None, None, None],
            "SD": [None, None, None, 0.0, 1.0, None, None, None, None],
            "U": [0.0, None, None, None, None, 1.0, None, None, 0.0],
            "UD": [None, None, None, None, None, 1.0, None, None, 0.0],
            "R": [0.2, None, None, None, None, None, 0.4, 0.4, 0.0],
            "RD": [None, None, None, None, None, None, 0.5, 0.5, 0.0],
        }


ATTACKERS = {"default": FiniteStateRedAgent, "unseen": UnseenRedAgent, "none": SleepAgent}


def make_env(seed: Optional[int] = None, attacker: str = "default", wrapper: Any = EnterpriseMAE) -> Tuple[Any, Any]:
    """Create the CAGE-4 environment, in which the attacker spreads through lateral movement (no phishing)."""
    PhishingEmail.execute = lambda self, state: Observation(False)
    scenario = EnterpriseScenarioGenerator(
        blue_agent_class=SleepAgent, green_agent_class=EnterpriseGreenAgent,
        red_agent_class=ATTACKERS[attacker], steps=EPISODE_LENGTH,
    )
    cyborg = CybORG(scenario, "sim", seed=seed)
    return wrapper(cyborg), cyborg


def rule(var: str) -> Tuple[str, str]:
    """The zones ``(j, i)`` of the firewall variable ``F[j<-i]``."""
    j, i = var[2:-1].split("<-")
    return j, i


def mission_phase(cyborg: Any) -> int:
    return int(cyborg.environment_controller.state.mission_phase)


def compromised_zones(cyborg: Any) -> Set[str]:
    """The zones in which the attacker has an active session."""
    state = cyborg.environment_controller.state
    return {
        state.hostname_subnet_map[session.hostname].value
        for agent, sessions in state.sessions.items() if "red" in agent
        for session in sessions.values() if session.active
    }


def blocked_rules(cyborg: Any) -> Set[str]:
    """The firewall variables ``F[j<-i]`` with value 0."""
    blocks = cyborg.environment_controller.state.blocks
    return {CageSystem.F(j, i) for j, sources in blocks.items() for i in sources if j in ZONES and i in ZONES}


def set_firewall(cyborg: Any, config: Mapping[str, int]) -> None:
    """Set the firewall variables to the values in ``config``."""
    blocks = cyborg.environment_controller.state.blocks
    blocks.clear()
    for var, value in config.items():
        if value == 0:
            j, i = rule(var)
            blocks.setdefault(j, []).append(i)


def users(cyborg: Any) -> Dict[str, int]:
    """U_i: the number of users per zone."""
    state = cyborg.environment_controller.state
    count = {CageSystem.U(i): 0 for i in ZONES}
    for agent, sessions in state.sessions.items():
        if "green" in agent:
            for session in sessions.values():
                count[CageSystem.U(state.hostname_subnet_map[session.hostname].value)] += 1
    return count


def user_activity(cyborg: Any) -> List[Tuple[str, bool]]:
    """The user actions of the last time step as ``(variable, success)`` with variable ``L[i]`` or ``A[i]``."""
    controller = cyborg.environment_controller
    state = controller.state
    activity = []
    for agent, actions in controller.action.items():
        if not actions or not isinstance(actions[0], (GreenAccessService, GreenLocalWork)):
            continue
        if not any(session.active for session in state.sessions[agent].values()):
            continue
        zone = state.hostname_subnet_map[state.ip_addresses[actions[0].ip_address]].value
        var = CageSystem.A(zone) if isinstance(actions[0], GreenAccessService) else CageSystem.L(zone)
        success = controller.observation[agent].observations[0].data["success"]
        activity.append((var, bool(success == True)))  # noqa: E712
    return activity


def firewall_actions(env: Any, mode: Mapping[str, int]) -> Dict[str, List[int]]:
    """The actions per defender agent that enact the degraded mode ``mode``."""
    actions: Dict[str, List[int]] = {agent: [] for agent in env.possible_agents}
    for var, value in mode.items():
        if value != 0:
            continue
        j, i = rule(var)
        for agent in env.possible_agents:
            matches = [k for k, label in enumerate(env.action_labels(agent))
                       if label.startswith(f"BlockTrafficZone {j} ") and f"<- {i} " in label]
            if matches:
                actions[agent].append(matches[0])
                break
    return actions
