"""
Train the PPO baseline on the CAGE-4 simulator: one policy per defender agent.

Usage:
  python train_ppo.py --out ../data/ppo
  python train_ppo.py --steps 20000 --out ../data/ppo_quick    # short test run
"""

from __future__ import annotations
import argparse
import os
import time
from typing import Any, Dict
from CybORG.Agents.Wrappers import EnterpriseMAE
from ray.rllib.algorithms.ppo import PPOConfig
from ray.rllib.policy.policy import PolicySpec
from ray.tune import register_env
import cage_lib as cl

_DEFAULT_OUT = os.path.join(os.path.dirname(__file__), "..", "data", "ppo")
_REWARD_SCALE = 0.01
_POLICIES = {f"blue_agent_{k}": f"Agent{k}" for k in range(5)}


class ScaledRewardEnv(EnterpriseMAE):
    """The CAGE-4 environment with rewards scaled by ``_REWARD_SCALE``."""

    def step(self, action_dict=None, messages=None):
        obs, rewards, terminated, truncated, info = super().step(action_dict=action_dict, messages=messages)
        return obs, {agent: r * _REWARD_SCALE for agent, r in rewards.items()}, terminated, truncated, info


def create_env(_config: Dict[str, Any]) -> ScaledRewardEnv:
    return cl.make_env(wrapper=ScaledRewardEnv)[0]


def build(workers: int) -> Any:
    register_env(name="cage4", env_creator=create_env)
    env = create_env({})
    config = (
        PPOConfig().framework("torch")
        .api_stack(enable_rl_module_and_learner=False, enable_env_runner_and_connector_v2=False)
        .environment(env="cage4", disable_env_checking=True)
        .env_runners(num_env_runners=workers, batch_mode="complete_episodes",
                     rollout_fragment_length=cl.EPISODE_LENGTH, sample_timeout_s=3600)
        .training(gamma=0.99, lr=1e-4, train_batch_size=20_000, minibatch_size=2000, num_epochs=10,
                  entropy_coeff=0.01, model={"fcnet_hiddens": [256, 256]})
        .multi_agent(
            policies={policy: PolicySpec(observation_space=env.observation_space(agent),
                                         action_space=env.action_space(agent))
                      for agent, policy in _POLICIES.items()},
            policy_mapping_fn=lambda agent, *args, **kwargs: _POLICIES[agent])
        .debugging(log_level="ERROR")
    )
    return config.build()


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the PPO baseline on CAGE-4.")
    parser.add_argument("--out", default=_DEFAULT_OUT, help="checkpoint directory")
    parser.add_argument("--steps", type=int, default=2_000_000, help="number of training time steps")
    parser.add_argument("--workers", type=int, default=10)
    args = parser.parse_args()

    algorithm = build(args.workers)
    start, steps = time.time(), 0
    while steps < args.steps:
        result = algorithm.train()
        steps = int(result["num_env_steps_sampled"])
        reward = result["env_runners"]["episode_reward_mean"] / _REWARD_SCALE / len(_POLICIES)
        print(f"steps={steps} time={time.time() - start:.0f}s reward={reward:.1f}", flush=True)
    algorithm.save(os.path.abspath(args.out))
    print(f"Wrote checkpoint to {os.path.abspath(args.out)}.")


if __name__ == "__main__":
    main()
