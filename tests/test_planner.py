"""WareSync - R1 and R10 evidence: 20 seeded simulations of 5 robots.

Runs the same 20 task sets as Finished Assignments/fleet_simulation.py through
the live simulation code (server/sim). Robot 1 is late 30% of the time.
Pass: 0 collisions and 20 of 20 runs finished, with cell locks on.
For comparison it also runs the same tasks with the locks off.

Run from the project folder:
    python3 tests/test_planner.py
Also works with pytest:  python3 -m pytest tests
"""
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import config  # noqa: E402
import logs  # noqa: E402
from sim.fleet import Fleet  # noqa: E402

RUNS, ROBOTS, N, STEPS = 20, 5, 5, 200


def make_task(seed):
    """Same task sets as fleet_simulation.py."""
    cells = [(x, y) for x in range(N) for y in range(N)]
    rnd = random.Random(seed)
    return list(zip(rnd.sample(cells, ROBOTS), rnd.sample(cells, ROBOTS), rnd.sample(cells, ROBOTS)))


def run(seed, locks_on):
    fleet = Fleet(N, ROBOTS, seed=seed, late=config.SIM_LATE, mode="once", locks_on=locks_on,
                  limit=config.SIM_PLAN_LIMIT, tries=config.SIM_ORDER_TRIES)
    fleet.reset(seed, jobs=make_task(seed))
    if not fleet.routes:
        return None, False, 0
    for _ in range(STEPS):
        fleet.step()
        if fleet.finished():
            break
    return fleet.collisions, fleet.finished(), fleet.tick


def main():
    t0 = time.time()
    result = {}
    header = ["time", "seed", "locks_on", "plan_found", "collisions", "finished", "steps"]
    for locks_on in (True, False):
        hits = done = planned = 0
        for seed in range(RUNS):
            c, ok, steps = run(seed, locks_on)
            planned += c is not None
            hits += c or 0
            done += ok
            logs.write("test_planner", seed, locks_on, c is not None, c, ok, steps, header=header)
        result[locks_on] = (planned, hits, done)
    print(f"{RUNS} runs, {ROBOTS} robots, {N}x{N} grid, robot 1 late {config.SIM_LATE:.0%}")
    for locks_on, (planned, hits, done) in result.items():
        name = "locks on " if locks_on else "locks off"
        print(f"{name}: plan found {planned}/{RUNS}, {hits} collisions, {done}/{RUNS} runs finished")
    planned, hits, done = result[True]
    passed = planned == RUNS and hits == 0 and done == RUNS
    print(f"R1 and R10: {'PASS' if passed else 'FAIL'} (needs 0 collisions and {RUNS}/{RUNS} finished)"
          f"  [{time.time() - t0:.1f} s, rows in logs/test_planner.csv]")
    return passed


def test_r1_r10():
    assert main()


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
