"""Work out the score curves in app/detectors/models.py from a tuning run.

    python scripts/evaluate.py --public tune --count 300 --each > tune.log
    python scripts/fit_curves.py tune.log

For each model, the pictures are put in bins by raw score. A bin's log-odds is
log((share of AI pictures + a bit) / (share of real pictures + a bit)), where "a bit"
pulls small bins toward 0. Neighbouring bins are merged until the curve only rises.
"""
import math
import sys

EDGES = (0, 1, 3, 10, 20, 35, 50, 65, 80, 90, 97, 101)
PRIOR = 2.0  # imagined pictures of each kind in every bin
CAP = 3.5

rows = [line.split() for line in open(sys.argv[1]) if line.startswith("ROW ")]
for column, name in ((3, "community_forensics"), (4, "detectra")):
    scores = {kind: [int(r[column]) for r in rows if r[1] == kind] for kind in ("real", "ai")}
    bins = []  # [lowest score, highest score, AI pictures, real pictures]
    for low, high in zip(EDGES, EDGES[1:]):
        bins.append([low, high - 1, *(sum(low <= s < high for s in scores[k]) for k in ("ai", "real"))])

    def odds(b) -> float:
        size = max(len(scores["ai"]), len(scores["real"]))
        value = math.log((b[2] * size / len(scores["ai"]) + PRIOR) / (b[3] * size / len(scores["real"]) + PRIOR))
        return max(-CAP, min(CAP, value))

    done = []
    for b in bins:
        done.append(b)
        while len(done) > 1 and odds(done[-1]) <= odds(done[-2]):
            last = done.pop()
            done[-1] = [done[-1][0], last[1], done[-1][2] + last[2], done[-1][3] + last[3]]
    print(name, {k: len(v) for k, v in scores.items()})
    for b in done:
        print(f"  score {b[0]:3}-{min(b[1], 100):3}: {b[2]:3} AI, {b[3]:3} real, log-odds {odds(b):+.2f} at {(b[0] + min(b[1], 100)) / 200:.3f}")
