"""
Run CCD on a dataset collected from the CAGE-4 simulator.

Usage:
  python run_ccd.py --data ../data/dataset.csv              # mission phase 0
  python run_ccd.py --data ../data/dataset.csv --phase 1
"""

from __future__ import annotations
import argparse
import pandas as pd
from ccd.system.cage_system import CageSystem
from ccd.util.scenario_util import run_ccd_on_benchmark


def main() -> None:
    parser = argparse.ArgumentParser(description="Run CCD on a CAGE-4 dataset.")
    parser.add_argument("--data", required=True, help="collected dataset CSV")
    parser.add_argument("--phase", type=int, default=0, choices=[0, 1, 2], help="mission phase")
    args = parser.parse_args()

    data = pd.read_csv(args.data)
    data = data[data["phase"] == args.phase].drop(columns=["phase"])
    run_ccd_on_benchmark(CageSystem(phase=args.phase), data,
                         title=f"CAGE-4 (mission phase {args.phase}) -- CCD")


if __name__ == "__main__":
    main()
