"""WareSync - cell lock table (module A, R1, R10).

The planner gives every cell a visiting order. While the robots run, a robot
may enter a cell only after every robot planned to visit that cell before it
has already left. A late robot therefore makes the others wait instead of
crashing into them. Same rule as run_central(lock=True) in fleet_simulation.py.

Future hardware-in-the-loop: set_external() puts the real robot's cell in the
table, so no virtual robot enters the cell where the real robot stands.
"""


class CellLocks:
    def __init__(self, routes):
        """routes: one squeezed route per robot, a list of (cell, planned_time)."""
        self.routes = routes
        self.visits = {}
        for r, route in enumerate(routes):
            for k, (cell, t) in enumerate(route):
                self.visits.setdefault(cell, []).append((t, r, k))
        for v in self.visits.values():
            v.sort()
        self.external = set()

    def set_external(self, cells):
        """Cells taken by something outside the plan (the real robot)."""
        self.external = set(cells)

    def holders(self, robot, step, progress):
        """Robots that must pass `cell` before `robot` may make its step-th move.

        progress[o] is the index of the last cell robot o has reached in its route.
        Returns the robots it is waiting for (empty list = free to go).
        """
        cell, t = self.routes[robot][step]
        if cell in self.external:
            return ["real"]
        return [o for (tt, o, j) in self.visits[cell]
                if tt < t and o != robot and progress[o] <= j]

    def may_enter(self, robot, step, progress):
        return not self.holders(robot, step, progress)
