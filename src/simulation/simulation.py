"""Scheduling of the drones and turn-by-turn replay of the plan."""

import heapq
from typing import Any

from drone.drone import Drone
from mapping.map import Map
from mapping.zone import Connection, Zone

Move = tuple[str, str | None]
# Search state (zone, t): the drone is in that zone after t turns have
# passed (t = 0 is the start). A move made from it happens during turn t + 1
# in the printed output, and has index t in a drone's stored path.
Node = tuple[str, int]
Step = tuple[int, str, str]  # (turn index, output token, destination)
# (connection, destination, cost in turns, priority bonus, link key)
Edge = tuple[Connection, str, int, int, frozenset[str]]


class SimulationError(Exception):
    """Raised when the map cannot be solved."""


class Simulation:
    """Plans every drone as an A* search in (zone, turn) space.

    Drones are planned one after another; each one reserves the zone and
    link slots it uses, so later drones route and wait around them. The
    heuristic is the static cost-to-end, computed once, raised by the best
    arrival of the previous drone (which can only grow). Searches start at
    the first turn a drone can leave the start, so the cost per drone does
    not grow with the queue length. Memory is proportional to the total
    number of moves planned.

    Attributes:
        map: The zone graph.
        start: The start zone.
        end: The end zone.
        drones: All drones, created at the start zone's position.
        turn: Number of turns replayed so far.
    """

    def __init__(self, config: dict[str, Any]) -> None:
        """Prepare the caches used by the planner.

        Args:
            config: Dict returned by ``Config.load``.
        """
        self.map: Map = config["map"]
        self.start: Zone = config["start"]
        self.end: Zone = config["end"]
        self.turn = 0
        self.drones = [
            Drone(i, self.start.x, self.start.y, self.start.name)
            for i in range(1, config["nb_drones"] + 1)
        ]
        self.cap: dict[str, float] = {
            name: self.capacity(z) for name, z in self.map.zones.items()
        }
        self.dist = self._distances_to_end()
        self.edges = self._build_edges()
        self.zone_use: dict[Node, int] = {}
        self.link_use: dict[tuple[frozenset[str], int], int] = {}
        self.first_ok: dict[tuple[str, str], int] = {}
        self.last_arrival = 0
        self._by_turn: dict[int, list[tuple[Drone, str, str]]] = {}

    @staticmethod
    def _cost(zone: Zone) -> int:
        """Turns needed to enter a (non-blocked) zone."""
        return 2 if zone.zone_type == "restricted" else 1

    def _distances_to_end(self) -> dict[str, int]:
        """Dijkstra from the end over non-blocked zones (A* heuristic).

        Returns:
            Minimum turns to reach the end, for every zone that can.
        """
        if self.end.zone_type == "blocked":
            return {}
        dist = {self.end.name: 0}
        heap = [(0, self.end.name)]
        while heap:
            d, name = heapq.heappop(heap)
            if d > dist[name]:
                continue
            nd = d + self._cost(self.map.zones[name])
            for conn in self.map.neighbors(name):
                other = conn.zone_b.name
                # The default nd + 1 stands for "never reached": it is
                # larger than nd, so an unseen zone is always updated.
                if nd < dist.get(other, nd + 1):
                    dist[other] = nd
                    heapq.heappush(heap, (nd, other))
        return dist

    def _build_edges(self) -> dict[str, list[Edge]]:
        """Cache the usable outgoing edges of every zone."""
        return {
            name: [
                (c, c.zone_b.name, self._cost(c.zone_b),
                 int(c.zone_b.zone_type == "priority"), c.key)
                for c in self.map.neighbors(name)
                if c.zone_b.name in self.dist
            ]
            for name in self.map.zones
        }

    def is_solvable(self) -> bool:
        """Tell whether the end zone can be reached from the start zone."""
        return self.start.name in self.dist

    def capacity(self, zone: Zone) -> float:
        """Return how many drones a zone holds (start and end: unlimited)."""
        if zone.is_start or zone.is_end:
            return float("inf")
        return zone.max_drones

    def plan_paths(self) -> None:
        """Compute and store the schedule of every drone."""
        for drone in self.drones:
            drone.path = self._plan_one()
            for turn, token, dest in drone.path:
                self._by_turn.setdefault(turn, []).append(
                    (drone, token, dest))

    def _first_departure(self, name: str, edge: Edge) -> int:
        """Earliest turn a drone could leave ``name`` through ``edge``.

        Reservations only accumulate, so this value never decreases and is
        cached: it lets each search skip the turns spent waiting at the
        start, which keeps planning close to linear in the drone count.
        """
        conn, w, cost, _, key = edge
        t = self.first_ok.get((name, w), 0)
        # Leaving after t turns means using the link during turn t + 1 and
        # being in the destination after t + cost turns. Both slots must
        # have room; otherwise try one turn later.
        while (self.link_use.get((key, t + 1), 0) >= conn.max_link_capacity
               or self.cap[w] <= self.zone_use.get((w, t + cost), 0)):
            t += 1
        self.first_ok[(name, w)] = t
        return t

    def _plan_one(self) -> list[Step]:
        """Find the earliest-arrival schedule of one drone and reserve it.

        Moves cost 1 or 2 turns, waiting costs 1. Among schedules arriving
        at the same turn, the one crossing most priority zones wins.

        Returns:
            The drone's moves as ``(turn, token, destination)``.

        Raises:
            SimulationError: If no schedule exists.
        """
        end = self.end.name
        first = min(self._first_departure(self.start.name, e)
                    for e in self.edges[self.start.name])
        start: Node = (self.start.name, first)
        # Score of each state: minus the number of priority zones crossed,
        # so a lower score is better. Scores are never above 0, which is
        # why 1 is used below as "state not seen yet".
        best: dict[Node, int] = {start: 0}
        parent: dict[Node, tuple[Node, Connection | None]] = {}
        # The best arrival never decreases from one drone to the next
        # (reservations only accumulate), so it is a valid lower bound that
        # also lets ties be broken towards deeper (later) states.
        lb = self.last_arrival
        # Heap entries sort by: estimated arrival (turns so far + cost to
        # the end, but at least lb), then score, then -turn. heapq pops the
        # smallest entry, so the minus sign makes later turns come first.
        heap = [(max(first + self.dist[start[0]], lb), 0, -first, start[0])]
        goal: Node | None = None

        while heap:
            _, sec, neg_t, name = heapq.heappop(heap)
            t = -neg_t  # undo the minus sign used for ordering
            if sec > best[(name, t)]:
                continue  # outdated entry: a better score was found since
            if name == end:
                goal = (name, t)
                break
            node = (name, t)
            nt = t + 1  # the turn about to be played

            # Option 1: wait here one turn (needs room in this zone).
            if self.cap[name] > self.zone_use.get((name, nt), 0):
                nxt = (name, nt)
                if sec < best.get(nxt, 1):
                    best[nxt] = sec
                    parent[nxt] = (node, None)
                    heapq.heappush(
                        heap, (max(nt + self.dist[name], lb), sec, -nt, name))

            # Option 2: cross a connection; the drone is in the destination
            # `cost` turns later (2 for restricted zones, else 1).
            for conn, w, cost, prio, key in self.edges[name]:
                if self.link_use.get((key, nt), 0) >= conn.max_link_capacity:
                    continue
                at = t + cost
                if self.cap[w] <= self.zone_use.get((w, at), 0):
                    continue
                nxt = (w, at)
                nsec = sec - prio
                if nsec < best.get(nxt, 1):
                    best[nxt] = nsec
                    parent[nxt] = (node, conn)
                    heapq.heappush(
                        heap, (max(at + self.dist[w], lb), nsec, -at, w))

        if goal is None:
            raise SimulationError("no schedule found")
        self.last_arrival = goal[1]
        return self._reserve(goal, start, parent)

    def _reserve(
        self,
        goal: Node,
        start: Node,
        parent: dict[Node, tuple[Node, Connection | None]],
    ) -> list[Step]:
        """Walk the found path back, reserve its slots, build its steps.

        Args:
            goal: Final (end zone, arrival turn) node.
            start: Initial (start zone, first departure turn) node.
            parent: Predecessor of every explored node.

        Returns:
            The moves as ``(turn, token, destination)``, in turn order.
        """
        steps: list[Step] = []
        node = goal
        # Walk from the goal back to the start, so steps are collected in
        # reverse order and flipped at the end.
        while node != start:
            prev, conn = parent[node]
            name, arrive = node
            depart = prev[1]
            if self.cap[name] != float("inf"):  # unlimited zones: no count
                self.zone_use[node] = self.zone_use.get(node, 0) + 1
            if conn is not None:
                lk = (conn.key, depart + 1)
                self.link_use[lk] = self.link_use.get(lk, 0) + 1
                if arrive - depart == 2:
                    # Restricted: two turns. First the drone is on the
                    # connection (shown with its name), then it arrives.
                    # Appended in reverse order: arrival before departure.
                    steps.append((depart + 1, name, name))
                    steps.append((depart, conn.name, name))
                else:
                    steps.append((depart, name, name))
            node = prev  # a wait (conn is None) adds no step: drone idles
        steps.reverse()
        return steps

    def step(self) -> list[Move]:
        """Replay one planned turn and update the drones.

        Returns:
            ``(text, color)`` for every drone moving this turn, where text
            is ``D<id>-<zone or connection>`` and color is the destination
            zone's color.
        """
        moves: list[Move] = []
        for drone, token, dest in self._by_turn.get(self.turn, ()):
            zone = self.map.zones[dest]
            moves.append((f"{drone.label}-{token}", zone.color))
            if token == dest:
                drone.arrive(dest, zone.position)
                drone.delivered = zone.is_end
            else:
                drone.transit_to = dest
        self.turn += 1
        return moves

    def run(self) -> list[list[Move]]:
        """Plan every drone and replay the whole simulation.

        Returns:
            The moves of every turn, in order.

        Raises:
            SimulationError: If the end zone cannot be reached.
        """
        if not self.is_solvable():
            raise SimulationError("no path from start to end")
        self.plan_paths()
        horizon = max((d.arrival for d in self.drones), default=0)
        return [self.step() for _ in range(horizon)]
