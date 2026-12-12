"""
Collect the nominal-operation dataset D from the CAGE-4 simulator and save it as CSV.
Each row is a window of time steps without an attack, in which the firewall rules are
switched at random and the user activity per zone is recorded.

Usage:
  python generate_dataset.py --out ../data/dataset.csv
  python generate_dataset.py --episodes 2 --out ../data/quick.csv    # short test run
"""

from __future__ import annotations
import argparse
import os
from multiprocessing import Pool
from typing import Dict, List
import numpy as np
import pandas as pd
import cage_lib as cl
from ccd.system.cage_system import CageSystem, ZONES

_DEFAULT_OUT = os.path.join(os.path.dirname(__file__), "..", "data", "dataset.csv")
_WINDOW = 10
_P_BLOCK = 0.15
_FIRST_SEED = 1000


def collect(seed: int) -> List[Dict[str, float]]:
    """The rows of one episode."""
    env, cyborg = cl.make_env(seed, attacker="none")
    env.reset()
    rng = np.random.default_rng(seed)
    users = cl.users(cyborg)
    rules = sorted(CageSystem().operator_controlled)
    activities = [CageSystem.A(i) for i in ZONES] + [CageSystem.L(i) for i in ZONES]
    rows: List[Dict[str, float]] = []
    row: Dict[str, float] = {}
    for t in range(cl.EPISODE_LENGTH):
        if t % _WINDOW == 0:
            config = {var: int(rng.random() > _P_BLOCK) for var in rules}
            cl.set_firewall(cyborg, config)
            row = {**config, **{var: 0.0 for var in activities}}
        env.step({})
        for var, success in cl.user_activity(cyborg):
            row[var] += int(success) / _WINDOW
        if t % _WINDOW == _WINDOW - 1:
            rows.append({"phase": cl.mission_phase(cyborg), **row, **users})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect dataset D from the CAGE-4 simulator.")
    parser.add_argument("--out", default=_DEFAULT_OUT)
    parser.add_argument("--episodes", type=int, default=40)
    parser.add_argument("--processes", type=int, default=10)
    args = parser.parse_args()

    with Pool(args.processes) as pool:
        episodes = pool.map(collect, range(_FIRST_SEED, _FIRST_SEED + args.episodes))
    data = pd.DataFrame([row for episode in episodes for row in episode])

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    data.to_csv(args.out, index=False)
    print(f"Wrote {len(data)} rows to {os.path.abspath(args.out)} "
          f"(rows per mission phase: {data.groupby('phase').size().to_dict()}).")


if __name__ == "__main__":
    main()
