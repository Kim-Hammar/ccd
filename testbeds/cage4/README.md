# CAGE-4 benchmark

The enterprise network of the [CAGE-4 benchmark](https://github.com/cage-challenge/cage-challenge-4),
simulated with CybORG. It consists of eight security zones that are separated by firewalls;
the attacker starts in the contractor zone and spreads through lateral movement.

## Installation

```bash
git clone https://github.com/cage-challenge/cage-challenge-4
pip install -r cage-challenge-4/Requirements.txt
export PYTHONPATH=$PWD/cage-challenge-4
pip install "ray[rllib]==2.38.0" torch     # only for the PPO baseline
```

## Example Usage

```bash
cd testbeds/cage4/scripts
python generate_dataset.py --out ../data/dataset.csv
python run_ccd.py --data ../data/dataset.csv
```

## Comparison with PPO

```bash
cd testbeds/cage4/scripts
python train_ppo.py --out ../data/ppo
python evaluate.py --defender ccd --data ../data/dataset.csv
python evaluate.py --defender ppo --checkpoint ../data/ppo --data ../data/dataset.csv
python evaluate.py --defender ppo --checkpoint ../data/ppo --attacker unseen --data ../data/dataset.csv
python evaluate.py --defender no_degradation --data ../data/dataset.csv
```
