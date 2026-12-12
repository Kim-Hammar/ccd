"""
Evaluate a defender on the CAGE-4 simulator: containment of the attack and guaranteed functionality.

The guaranteed functionality of a time step is the functionality Phi of the defender's current operating
mode under the worst-case attack, where the attacker obtains every privilege that the attack graph allows
from the zones it has compromised and stops the services of those zones.

Usage:
  python evaluate.py --defender ccd --data ../data/dataset.csv
  python evaluate.py --defender ppo --checkpoint ../data/ppo --attacker unseen --data ../data/dataset.csv
  python evaluate.py --defender no_degradation --data ../data/dataset.csv
"""

from __future__ import annotations
import argparse
import os
import warnings
from collections import Counter
from functools import lru_cache
from multiprocessing import Pool
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
from dowhy.gcm.config import disable_progress_bars
import cage_lib as cl
from ccd.ccd import select_intervention
from ccd.system.cage_system import CONTRACTOR, CageSystem
from ccd.util.graph_util import attainable_privileges
from ccd.util.inference_util import fit_scm, interventional_samples

disable_progress_bars()

_FIRST_SEED = 5000
_NUM_SAMPLES = 1500
Policy = Callable[[Dict[str, Any]], Dict[str, int]]
Mode = Tuple[int, FrozenSet[str], FrozenSet[str]]


def ccd_policy(env: Any) -> Policy:
    """Enacts the degraded mode selected by CCD at the start of the episode."""
    mode = select_intervention(CageSystem())
    assert mode is not None
    queues = cl.firewall_actions(env, mode.variables)
    return lambda obs: {agent: queue.pop(0) for agent, queue in queues.items() if queue}


def ppo_policy(env: Any, checkpoint: str) -> Policy:
    """Acts according to the PPO policies in ``checkpoint``."""
    from ray.rllib.models.preprocessors import get_preprocessor
    from ray.rllib.policy.policy import Policy as RllibPolicy
    policies = RllibPolicy.from_checkpoint(checkpoint)
    preprocessors = {}
    for agent in env.possible_agents:
        space = env.observation_space(agent)
        preprocessors[agent] = get_preprocessor(space)(space)
    return lambda obs: {
        agent: int(policies[f"Agent{agent[-1]}"].compute_single_action(
            preprocessors[agent].transform(o), explore=True)[0])
        for agent, o in obs.items()
    }


def run_episode(args: Tuple[str, Optional[str], str, int]) -> Dict[str, Any]:
    """Run one episode and record the compromised zones and the time steps per operating mode."""
    defender, checkpoint, attacker, seed = args
    env, cyborg = cl.make_env(seed, attacker=attacker)
    obs, _ = env.reset()
    if defender == "ccd":
        policy = ccd_policy(env)
    elif defender == "ppo":
        assert checkpoint is not None
        policy = ppo_policy(env, checkpoint)
    else:
        policy = lambda obs: {}
    compromised = {CONTRACTOR}
    steps: Counter = Counter()
    for _ in range(cl.EPISODE_LENGTH):
        obs = env.step(policy(obs))[0]
        compromised |= cl.compromised_zones(cyborg)
        steps[(cl.mission_phase(cyborg), frozenset(cl.blocked_rules(cyborg)), frozenset(compromised))] += 1
    return {"compromised": compromised - {CONTRACTOR}, "steps": steps}


class GuaranteedFunctionality:
    """Phi under the worst-case attack, estimated from the dataset ``data`` of nominal operation."""

    def __init__(self, data: pd.DataFrame) -> None:
        self.data = data
        self.phi = lru_cache(maxsize=None)(self._phi)
        self.scm = lru_cache(maxsize=None)(self._scm)

    def _scm(self, phase: int) -> Any:
        system = CageSystem(phase=phase)
        data = self.data[self.data["phase"] == phase].drop(columns=["phase"])
        return fit_scm(data, system.throughput_graph())

    def _phi(self, phase: int, blocked: FrozenSet[str], compromised: FrozenSet[str]) -> float:
        """Phi in mission phase ``phase`` for the mode ``blocked`` when the attacker holds ``compromised``."""
        system = CageSystem(phase=phase, compromised=compromised)
        do = {var: 1 for var in system.operator_controlled}
        do.update({var: 0 for var in blocked})
        for privilege in attainable_privileges(system, blocked):
            do[system.L(privilege[2:-1])] = 0
        samples = interventional_samples(self.scm(phase), do, _NUM_SAMPLES)
        return sum(w * float(samples[var].mean()) for var, w in system.functionality_weights.items())

    def evaluate(self, episodes: List[Dict[str, Any]]) -> float:
        """The guaranteed functionality over ``episodes`` in percent of the nominal functionality."""
        guaranteed, nominal = 0.0, 0.0
        for episode in episodes:
            for (phase, blocked, compromised), n in episode["steps"].items():
                guaranteed += n * self.phi(phase, blocked, compromised)
                nominal += n * self.phi(phase, frozenset(), frozenset())
        return 100.0 * guaranteed / nominal


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate a defender on CAGE-4.")
    parser.add_argument("--defender", required=True, choices=["ccd", "ppo", "no_degradation"])
    parser.add_argument("--checkpoint", default=None, help="PPO checkpoint directory from train_ppo.py")
    parser.add_argument("--attacker", default="default", choices=["default", "unseen"])
    parser.add_argument("--data", required=True, help="dataset CSV from generate_dataset.py")
    parser.add_argument("--episodes", type=int, default=100)
    parser.add_argument("--processes", type=int, default=4)
    args = parser.parse_args()
    if args.defender == "ppo" and args.checkpoint is None:
        parser.error("--checkpoint is required for the ppo defender")

    checkpoint = os.path.abspath(args.checkpoint) if args.checkpoint else None
    jobs = [(args.defender, checkpoint, args.attacker, _FIRST_SEED + k) for k in range(args.episodes)]
    with Pool(args.processes, maxtasksperchild=1) as pool:
        episodes = pool.map(run_episode, jobs, chunksize=1)

    zones = [len(episode["compromised"]) for episode in episodes]
    guaranteed = GuaranteedFunctionality(pd.read_csv(args.data)).evaluate(episodes)
    print(f"\nCAGE-4 -- defender: {args.defender}, attacker: {args.attacker}, episodes: {args.episodes}")
    print(f"Episodes where the attack is contained = {100 * np.mean([z == 0 for z in zones]):5.1f}%")
    print(f"Compromised zones (mean)               = {np.mean(zones):5.2f}")
    print(f"Guaranteed functionality               = {guaranteed:5.1f}% of nominal")


if __name__ == "__main__":
    main()
