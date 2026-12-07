"""WareSync - the 5 virtual robots of the 2D simulation (module A, R1, R5, R10).

Each robot has a task: drive to its pickup cell, take the pod, drive to its
drop cell. The planner (planner.py) plans all paths, the cell locks
(locks.py) keep the robots apart while they run. Robot 1 is sometimes late,
like a real robot on Wi-Fi.

Modes
  "continuous"  the page: a robot that finishes gets a new task at once
  "once"        the tests: every robot does one task, then parks

Every change (a blocked aisle, a new task, a finished task) replans all robots
from where they stand now.
"""
import random

from sim.locks import CellLocks
from sim.planner import central_plan, squeeze


def cell_id(cell, n):
    return cell[1] * n + cell[0]


class Fleet:
    def __init__(self, n=5, robots=5, seed=0, late=0.3, mode="continuous",
                 locks_on=True, limit=60, tries=120, on_collision=None, on_event=None):
        self.n, self.count, self.late_p = n, robots, late
        self.mode, self.locks_on = mode, locks_on
        self.limit, self.tries = limit, tries
        self.on_collision = on_collision or (lambda *a: None)
        self.on_event = on_event or (lambda *a: None)
        self.cells = [(x, y) for y in range(n) for x in range(n)]
        self.blocked = set()
        self.reset(seed)

    # ---------- set-up ----------
    def reset(self, seed=None, jobs=None):
        """Start again. jobs = [(start, pick, drop), ...] or None for random tasks."""
        if seed is not None:
            self.seed = seed
        self.rnd_task = random.Random(self.seed)
        self.rnd_late = random.Random(1000 + self.seed)
        if jobs is None:
            free = [c for c in self.cells if c not in self.blocked]
            starts = self.rnd_task.sample(free, self.count)
            picks = self.rnd_task.sample(free, self.count)
            drops = self.rnd_task.sample(free, self.count)
            jobs = list(zip(starts, picks, drops))
        self.pos = [j[0] for j in jobs]
        self.pick = [j[1] for j in jobs]
        self.drop = [j[2] for j in jobs]
        self.box = [j[0] == j[1] for j in jobs]
        self.done = [False] * self.count
        self.tick = 0
        self.tasks_done = 0
        self.collisions = 0
        self.waiting = {}
        self.late_now = False
        self.message = ""
        self.replan("start")

    def replan(self, why):
        jobs = []
        for r in range(self.count):
            if self.done[r]:
                jobs.append(self.pos[r])            # parked, no job
            else:
                jobs.append((self.pos[r], self.pick[r], self.drop[r], self.box[r]))
        paths, order = central_plan(jobs, self.n, frozenset(self.blocked),
                                    seed=self.seed + self.tick, limit=self.limit, tries=self.tries)
        if paths is None:
            self.routes = None
            self.order = []
            self.message = "No safe plan: a blocked cell cuts a robot off. Unblock a cell or give that robot a new task."
            self.on_event("no plan", why)
            return False
        self.routes = [squeeze(p) for p in paths]
        self.order = order
        self.locks = CellLocks(self.routes)
        self.k = [0] * self.count
        self.plan_tick = self.tick
        self.delay = 0
        self.message = ""
        self.on_event("replan", why)
        return True

    # ---------- changes from the page ----------
    def targets_in_use(self, but=None):
        used = set()
        for r in range(self.count):
            if r == but or self.done[r]:
                continue
            used.add(self.drop[r])
            if not self.box[r]:
                used.add(self.pick[r])
        return used

    def new_task(self, r):
        """Give robot r a new random task (pickup, then drop) and replan everyone."""
        taken = self.targets_in_use(but=r) | self.blocked | {self.pos[r]}
        free = [c for c in self.cells if c not in taken]
        if len(free) < 2:
            self.message = "No free cells for a new task."
            return False
        self.pick[r], self.drop[r] = self.rnd_task.sample(free, 2)
        self.box[r] = False
        self.done[r] = False
        self.on_event("new task", f"robot {r + 1}: pickup {cell_id(self.pick[r], self.n)}, drop {cell_id(self.drop[r], self.n)}")
        return self.replan(f"new task robot {r + 1}")

    def toggle_block(self, cell):
        """Block or unblock one aisle cell, then replan."""
        cell = tuple(cell)
        if cell not in self.cells:
            return False
        if cell in self.blocked:
            self.blocked.discard(cell)
            self.on_event("unblocked", f"cell {cell_id(cell, self.n)}")
        else:
            if cell in self.targets_in_use():
                self.message = f"Cell {cell_id(cell, self.n)} is a pickup or drop. Change that task first."
                return False
            self.blocked.add(cell)
            self.on_event("blocked", f"cell {cell_id(cell, self.n)}")
        return self.replan("blocked aisle changed")

    def set_locks(self, on):
        self.locks_on = bool(on)
        self.on_event("locks", "on" if on else "off")

    # ---------- one time step ----------
    def finished(self):
        return all(self.done)

    def step(self):
        """Move every robot that may move by one cell. Returns the new positions."""
        self.tick += 1
        self.waiting = {}
        self.late_now = False
        if self.routes is None:
            return self.pos
        prev = self.pos[:]
        old = self.k[:]
        s = self.tick - self.plan_tick
        for r in range(self.count):
            route = self.routes[r]
            if old[r] == len(route) - 1:
                continue
            cell, t = route[old[r] + 1]
            if s < t + (self.delay if r == 0 else 0):
                continue                                   # too early for this move
            if r == 0 and self.rnd_late.random() < self.late_p:
                self.delay += 1                            # robot 1 is late this step
                self.late_now = True
                continue
            if self.locks_on:
                who = self.locks.holders(r, old[r] + 1, old)
                if who:
                    self.waiting[r] = (cell, who)          # wait for the cell lock
                    continue
            self.k[r] += 1
        self.pos = [self.routes[r][self.k[r]][0] for r in range(self.count)]
        self._count_collisions(prev)

        replan = []
        for r in range(self.count):
            if self.done[r]:
                continue
            self.box[r] = self.box[r] or self.pos[r] == self.pick[r]
            at_end = self.k[r] == len(self.routes[r]) - 1
            if self.box[r] and self.pos[r] == self.drop[r] and at_end:
                self.done[r] = True
                self.tasks_done += 1
                self.on_event("task done", f"robot {r + 1} at cell {cell_id(self.pos[r], self.n)}")
                if self.mode == "continuous":
                    replan.append(r)
        for r in replan:
            self.done[r] = False
            taken = self.targets_in_use(but=r) | self.blocked | {self.pos[r]}
            free = [c for c in self.cells if c not in taken]
            self.pick[r], self.drop[r] = self.rnd_task.sample(free, 2)
            self.box[r] = False
        if replan:
            self.replan("task finished")
        return self.pos

    def _count_collisions(self, prev):
        for a in range(self.count):
            for b in range(a + 1, self.count):
                kind = None
                if self.pos[a] == self.pos[b]:
                    kind = "same cell"
                elif (self.pos[a] != prev[a] and self.pos[a] == prev[b] and self.pos[b] == prev[a]):
                    kind = "swap"
                if kind:
                    self.collisions += 1
                    self.on_collision(self.tick, a + 1, b + 1, cell_id(self.pos[a], self.n), kind, self.locks_on)

    # ---------- for the page ----------
    def snapshot(self):
        n = self.n
        robots = []
        for r in range(self.count):
            path = []
            if self.routes is not None:
                path = [list(c) for c, _ in self.routes[r][self.k[r]:]]
            w = self.waiting.get(r)
            robots.append({
                "id": r + 1, "cell": list(self.pos[r]), "pick": list(self.pick[r]),
                "drop": list(self.drop[r]), "pod": self.box[r], "done": self.done[r],
                "path": path, "waiting": bool(w),
                "waits_for": [h if h == "real" else h + 1 for h in w[1]] if w else [],
                "late": r == 0 and self.late_now,
            })
        locked = [{"cell": list(c), "robot": r + 1} for r, (c, _) in self.waiting.items()]
        return {
            "n": n, "tick": self.tick, "robots": robots, "blocked": [list(c) for c in sorted(self.blocked)],
            "locked": locked, "locks_on": self.locks_on, "tasks_done": self.tasks_done,
            "collisions": self.collisions, "plan_ok": self.routes is not None,
            "priority": [r + 1 for r in self.order], "message": self.message,
        }
