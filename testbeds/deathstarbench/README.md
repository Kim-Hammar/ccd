# DeathStarBench benchmark

The hotel reservation application of [DeathStarBench](https://github.com/delimitrou/DeathStarBench).
It consists of eight microservices that serve four types of requests (search, recommendation,
login, and reservation) and store their state in MongoDB databases and memcached caches.

## Example Usage

```bash
cd testbeds/deathstarbench/scripts
python run_ccd.py --data ../data/dataset_search.csv --compromised geo
python run_ccd.py --data ../data/dataset_reserve.csv --critical-request reserve --compromised user
```
