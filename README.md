*This project has been created as part of the 42 curriculum by gpatrici.*

# Fly-in

## Description

Fly-in routes a fleet of drones from a start zone to an end zone through a
network of zones in the fewest simulation turns. It reads a map file
(zones, types, capacities, connections), plans every drone, prints the
movements turn by turn, and can replay them in a graphical window.

Rules handled: zone types (normal, blocked, restricted = 2 turns, priority),
zone capacity (`max_drones`), link capacity (`max_link_capacity`),
simultaneous moves, vacated space reusable in the same turn, and restricted
crossings that cannot wait on the connection. No graph library is used.

## Instructions

Requires Python 3.10+ (developed with 3.14). Inside a virtual environment:

```
make install                      # flake8, mypy, pygame-ce
make run                          # default map (override: make run MAP=maps/hard/02_capacity_hell.txt)
make visual MAP=maps/hard/01_maze_nightmare.txt   # + pygame window
make test                         # unit tests (unittest)
make lint                         # flake8 . and mypy . (mandatory flags)
make lint-strict                  # flake8 . and mypy . --strict
make debug                        # run under pdb
make clean                        # remove caches
```

Direct use: `python3 src/fly_in.py MAP [--visual] [--speed N] [--step]`.
`--speed` is the auto-play speed in turns per second (default 2); `--step`
starts the viewer paused. Errors (bad file, bad syntax with line number,
unsolvable map) are printed as `Error: ...` on stderr with exit code 1.
Visualization controls: SPACE play/pause, RIGHT/LEFT step forward/back,
UP/DOWN speed, R restart, Q/ESC quit.

Layout: `src/parser` (Config), `src/mapping` (Zone, Connection, Map),
`src/drone` (Drone), `src/simulation` (Simulation, display, Visualizer),
`src/fly_in.py` (FlyIn application), `tests/`, `maps/`.

## Algorithm and implementation strategy

**Model.** The map is a graph stored as adjacency lists (`Map.adj`): each
bidirectional connection becomes two directed `Connection` objects, so the
neighbours of a zone are just the destinations of its outgoing connections.
Blocked zones are filtered out once. Everything is an object: `Config`,
`Map`, `Zone`, `Connection`, `Drone`, `Simulation`, `Visualizer`, `FlyIn`.

**Parser.** `Config.load()` returns `{nb_drones, map, start, end}`. It checks:
first line `nb_drones`, positive capacities, integer coordinates, zone types,
metadata syntax and unknown keys, unique names without dashes, exactly one
start and one end, connections only between already defined zones, no
duplicate (`a-b` = `b-a`) or self connections. `max_drones` on start/end is
ignored. Every error is a `ConfigError` with file, line and cause.

**Pathfinding: time-expanded A* with reservations.** A state is
`(zone, turn)`. From it a drone can wait (cost 1) or cross a connection
(cost 1, or 2 towards a restricted zone). Drones are planned one after
another; each plan reserves the zone slots (`zone_use[(zone, turn)]`) and
link slots (`link_use[(link, departure turn)]`) it uses, and later drones
must respect them. This single mechanism gives:

- *distribution over several paths*: a drone takes the earliest-arrival
  route given what earlier drones left free, so traffic spreads naturally;
- *strategic waiting*: waiting is an explicit move of the search;
- *no conflicts or deadlocks*: capacities are checked when planning, and a
  drone that enters a restricted connection already has its arrival slot
  reserved, so it never waits on the link;
- *vacated space*: occupancy is counted at the end of each turn, so a zone
  left this turn is free for another drone entering this turn;
- *priority zones*: among routes arriving at the same turn, the one crossing
  most priority zones wins (secondary cost in the heap key).

The heuristic is the exact cost to the end (reverse Dijkstra, computed once).
Two extra bounds keep it fast: the best arrival never decreases from one
drone to the next (reservations only accumulate), so it is used as a lower
bound with ties broken towards later states; and each search starts at the
first turn a drone can leave the start, so waiting in the start queue is
never enumerated. `step()` then only replays the stored plan.

**Results.** All maps reach the optimum of the subject, including the
challenger map (43 turns):

| Map | Turns | Map | Turns | Map | Turns |
|---|---|---|---|---|---|
| easy/01 | 4 | medium/01 | 8 | hard/01 | 13 |
| easy/02 | 4 | medium/02 | 10 | hard/02 | 16 |
| easy/03 | 4 | medium/03 | 6 | hard/03 | 26 |
| | | challenger | 43 | | |

Planning one drone at a time is greedy, so optimality is not proven in
general, but it matched the optimum on every shipped map.

**Efficiency questions.**
- *Complexity:* per drone O(S log S), S = explored (zone, turn) states, at
  most zones x (arrival - first departure); in practice the total grows
  linearly with the drone count. Preparation (Dijkstra, edge cache) is
  O((Z + E) log Z).
- *Many drones:* 5000 drones on the maze map plan in about 0.2 s, 1500
  drones validate on every map (see the tests).
- *Caching:* distances, edges, capacities and per-edge first-departure
  turns are computed once and reused; no path is recomputed.
- *Memory:* O(number of moves): reservations and sparse per-drone plans
  (waiting turns are not stored).
- *Unsolvable maps:* detected before planning (end unreachable from start),
  reported as `Error: no path from start to end`.

## Visual representation

*Terminal.* One line per turn in the required format
(`D1-roof1 D2-corridorA`; `D3-hub-roof1` while in flight toward a restricted
zone). On a terminal each movement is colored with the destination zone's
color (known names map to fixed colors; any other name gets a stable color
derived from it). When piped, the output stays plain text.

*Pygame window (`--visual`).* Zones are circles filled with their color
(names pygame does not know are drawn gray); the ring shows the type (red
restricted, blue priority, green start, magenta end, X for blocked) and the
number in brackets after the name is `max_drones`. Connections are
lines with arrowheads at both ends (links are two-way); `xN` marks link
capacity above 1. Drones are numbered colored dots that glide between zones,
sit halfway on the link while crossing a restricted connection, and are
grouped in a small grid or a counter when they share a zone. A panel shows
the turn, delivered drones, speed, the controls and the moves of the current
turn. It auto-plays at a set speed or steps forward/backward, which makes
bottlenecks, waiting and path distribution visible at a glance.

## Example

Input (`nb_drones: 5`, the example of the subject):

```
start_hub: hub 0 0 [color=green]
end_hub: goal 10 10 [color=yellow]
hub: roof1 3 4 [zone=restricted color=red]
hub: roof2 6 2 [zone=normal color=blue]
hub: corridorA 4 3 [zone=priority color=green max_drones=2]
hub: tunnelB 7 4 [zone=normal color=red]
hub: obstacleX 5 5 [zone=blocked color=gray]
connection: hub-roof1
connection: hub-corridorA
connection: roof1-roof2
connection: roof2-goal
connection: corridorA-tunnelB [max_link_capacity=2]
connection: tunnelB-goal
```

Output (5 turns; the total is printed on stderr):

```
D1-corridorA D2-hub-roof1
D1-tunnelB D2-roof1 D3-corridorA D4-hub-roof1
D1-goal D2-roof2 D3-tunnelB D4-roof1 D5-corridorA
D2-goal D3-goal D4-roof2 D5-tunnelB
D4-goal D5-goal
```

## Resources

- Hart, Nilsson, Raphael, "A Formal Basis for the Heuristic Determination
  of Minimum Cost Paths" (A*); Dijkstra's algorithm.
- Silver, "Cooperative Pathfinding" (reservation tables, space-time A*).
- Phillips, Likhachev, "SIPP: Safe Interval Path Planning".
- Python docs: `heapq`, `dataclasses`, `unittest`; PEP 257, PEP 484;
  mypy and flake8 documentation; pygame-ce documentation.

**Use of AI.** GitHub Copilot (an LLM assistant) was used to discuss the
data model (graph vs. tree), draft the parser, help with the pygame implementation,
add comments throughout the code, write the README and to reviewthe code against the subject.
