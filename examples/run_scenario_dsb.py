"""
Runs CCD for the DeathStarBench (hotel reservation) scenario where the microservice ``geo`` is compromised.
"""

from __future__ import annotations
import sys
from ccd.util.scenario_util import run_ccd_on_benchmark
from ccd.system.dsb_system import DsbSystem


def main(steps: int = 6000) -> None:
    system = DsbSystem("geo", critical_request="reserve")
    run_ccd_on_benchmark(
        system,
        system.generate_dataset(steps=steps),
        title="Scenario (DeathStarBench): attack detected -- containment mode (D_1)",
    )


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 6000)
