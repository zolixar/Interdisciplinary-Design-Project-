"""WareSync - prioritized space-time A* planner (module A, R1, R10).

Taken from plan() and central_plan() in Finished Assignments/fleet_simulation.py
(the Assignment 2 record). Two changes for the live page:
  - blocked cells (blocked aisles) are never entered, and
  - a job can start half done: a robot that already carries its pod only
    needs to reach its drop cell.

A cell is (x, y) with 0 <= x, y < n. A path is a list of cells, one per time
step, starting at the robot's cell at t = 0. Staying in a cell is a move too.
"""
import heapq
import itertools
import random

MOVES = [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)]


def dist(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def plan(job, used, parked, last_use, n=5, blocked=frozenset(), limit=60):
    """A* search in space and time for one robot.

    job      (start, pick, drop, has_pod)
    used     set of (cell, t) taken by robots planned before this one
    parked   {cell: t} a robot planned before stays in that cell from time t on
    last_use {cell: t} the last time a robot planned before uses that cell

    A cell must also be empty one step before a robot enters it, so no robot
    follows directly behind another one. This also stops two robots swapping.
    Returns the path, or None when no path exists within `limit` steps.
    """
    start, pick, drop, has_pod = job
    box0 = has_pod or start == pick
    h0 = dist(start, drop) if box0 else dist(start, pick) + dist(pick, drop)
    todo = [(h0, 0, start, box0, (start,))]
    seen = set()
    while todo:
        _, t, pos, box, path = heapq.heappop(todo)
        if (pos, t, box) in seen:
            continue
        seen.add((pos, t, box))
        if box and pos == drop and t >= last_use.get(drop, -1):
            return list(path)
        if t >= limit:
            continue
        for dx, dy in MOVES:
            nxt = (pos[0] + dx, pos[1] + dy)
            if not (0 <= nxt[0] < n and 0 <= nxt[1] < n):
                continue
            if nxt != pos and nxt in blocked:
                continue
            if (nxt, t + 1) in used:
                continue
            if nxt != pos and ((nxt, t) in used or (pos, t + 1) in used):
                continue
            if nxt in parked and t + 1 >= parked[nxt]:
                continue
            b = box or nxt == pick
            left = dist(nxt, drop) if b else dist(nxt, pick) + dist(pick, drop)
            heapq.heappush(todo, (t + 1 + left, t + 1, nxt, b, path + (nxt,)))
    return None


def central_plan(jobs, n=5, blocked=frozenset(), seed=0, limit=60, tries=120):
    """Plan every robot, one after the other, each around the ones before it.

    jobs   list with one entry per robot: (start, pick, drop, has_pod), or a
           plain cell for a robot with no job (it stays where it is).
    Returns (paths, order): one path per robot and the order they were
    planned in (earlier = higher priority). Returns (None, None) when no
    order works, for example when a blocked cell cuts a robot off.
    """
    count = len(jobs)
    idle = {r: j for r, j in enumerate(jobs) if not isinstance(j[0], tuple)}
    busy = [r for r in range(count) if r not in idle]
    orders = list(itertools.permutations(busy))
    random.Random(seed).shuffle(orders)
    orders.sort(key=lambda o: 0 if list(o) == busy else 1)   # try 0, 1, 2 ... first
    for order in orders[:tries]:
        used, parked, last_use, paths = set(), {}, {}, {}
        for r, cell in idle.items():          # robots with no job are fixed obstacles
            parked[cell] = 0
            used.add((cell, 0))
        ok = True
        for r in order:
            # cells where the robots still to be planned stand at t = 0
            for o in order:
                if o not in paths and o != r:
                    used.add((jobs[o][0], 0))
            p = plan(jobs[r], used, parked, last_use, n, blocked, limit)
            if p is None:
                ok = False
                break
            paths[r] = p
            for t, c in enumerate(p):
                used.add((c, t))
                last_use[c] = max(last_use.get(c, -1), t)
            parked[p[-1]] = len(p) - 1
        if ok:
            for r, cell in idle.items():
                paths[r] = [cell]
            return [paths[r] for r in range(count)], list(order)
    return None, None


def squeeze(path):
    """Remove waiting: keep only the cells visited and the time each is entered."""
    return [(c, t) for t, c in enumerate(path) if t == 0 or path[t - 1] != c]
