"""
Run CCD on a dataset collected from the hotel reservation application of DeathStarBench.

Usage:
  python run_ccd.py --data ../data/dataset_search.csv --compromised geo
  python run_ccd.py --data ../data/dataset_reserve.csv --critical-request reserve --compromised user
"""

from __future__ import annotations
import argparse
import pandas as pd
from ccd.system.dsb_system import DsbSystem, SERVICES
from ccd.util.scenario_util import run_ccd_on_benchmark


def main() -> None:
    parser = argparse.ArgumentParser(description="Run CCD on a DeathStarBench dataset.")
    parser.add_argument("--data", required=True, help="collected dataset CSV")
    parser.add_argument("--compromised", required=True, choices=SERVICES, help="compromised microservice")
    parser.add_argument("--critical-request", default="search", choices=["search", "reserve"])
    args = parser.parse_args()

    system = DsbSystem(args.compromised, critical_request=args.critical_request)
    run_ccd_on_benchmark(
        system, pd.read_csv(args.data),
        title=f"DeathStarBench ({args.compromised} compromised, {args.critical_request} critical) -- CCD",
    )


if __name__ == "__main__":
    main()
