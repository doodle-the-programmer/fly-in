"""Tests: simulation rules on every map, parser errors, edge cases."""

import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
# src/ is not a package: put it on the import path before importing from it.
sys.path.insert(0, str(ROOT / "src"))

# The E402 markers below silence flake8's "import not at top of file".
from parser.config import Config, ConfigError  # noqa: E402
from simulation.display import format_turn  # noqa: E402
from simulation.simulation import Simulation, SimulationError  # noqa: E402

# Optimal number of turns of every map, from the subject.
OPTIMUM = {
    "easy/01_linear_path": 4,
    "easy/02_simple_fork": 4,
    "easy/03_basic_capacity": 4,
    "medium/01_dead_end_trap": 8,
    "medium/02_circular_loop": 10,
    "medium/03_priority_puzzle": 6,
    "hard/01_maze_nightmare": 13,
    "hard/02_capacity_hell": 16,
    "hard/03_ultimate_challenge": 26,
    "challenger/01_the_impossible_dream": 43,
}

# Smallest valid map (4 lines): tests append lines to it.
BASE = "nb_drones: 2\nstart_hub: s 0 0\nend_hub: e 2 0\nhub: m 1 0\n"


def load(text: str) -> dict[str, Any]:
    """Parse map text (the parser reads files, so write a temporary one)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "map.txt"
        path.write_text(text)
        return Config(path).load()


def run(data: dict[str, Any]) -> list[str]:
    """Simulate and return the output lines."""
    # The False argument turns off ANSI color codes: plain text only.
    return [format_turn(moves, False) for moves in Simulation(data).run()]


def check_rules(data: dict[str, Any], lines: list[str]) -> None:
    """Replay the output lines and assert the movement/capacity rules."""
    zones = data["map"].zones
    start, end = data["start"].name, data["end"].name
    # (from, to) -> Connection; every link is stored in both directions.
    ways = {(c.zone_a.name, c.zone_b.name): c
            for conns in data["map"].adj.values() for c in conns}
    # Zone of each drone; None while it crosses a restricted connection.
    where: dict[int, str | None] = {
        i: start for i in range(1, data["nb_drones"] + 1)}
    flying: dict[int, str] = {}  # drone -> zone it must reach next turn

    for turn, line in enumerate(lines, 1):
        link_use: Counter[frozenset[str]] = Counter()  # a dict of counts
        moved: set[int] = set()
        for token in line.split():
            # "D3-hub-roof1" -> ("3", "hub-roof1"): [1:] drops the "D" and
            # partition splits at the first dash only.
            ident, _, target = token[1:].partition("-")
            drone = int(ident)
            moved.add(drone)
            if drone in flying:  # second turn of a restricted crossing
                assert target == flying.pop(drone), token
                where[drone] = target
                continue
            here = where[drone]
            assert here is not None and here != end, token
            if target in zones:
                dest = target
            else:  # "a-b": entering a connection toward a restricted zone
                a, _, b = target.partition("-")
                dest = b if here == a else a  # the other end of the link
                flying[drone] = dest
            # A restricted zone is reached through a connection token (the
            # drone is then in `flying`), and never by a plain zone token.
            assert (zones[dest].zone_type == "restricted") == (
                drone in flying), token
            assert zones[dest].zone_type != "blocked", token
            conn = ways[(here, dest)]  # KeyError if the zones are not linked
            link_use[conn.key] += 1
            assert link_use[conn.key] <= conn.max_link_capacity, token
            where[drone] = None if drone in flying else dest

        # A drone that entered a restricted link must move again next turn.
        assert set(flying) <= moved, f"turn {turn}: waited on a connection"
        zone_use = Counter(z for z in where.values()
                           if z is not None and z not in (start, end))
        for name, count in zone_use.items():
            assert count <= zones[name].max_drones, f"turn {turn}: {name}"
    assert all(z == end for z in where.values()), "drones left undelivered"


class TestSimulation(unittest.TestCase):
    """Scheduling on the shipped maps and on small edge cases."""

    def test_maps_are_valid_and_optimal(self) -> None:
        """Every map respects all rules and reaches the optimum."""
        for name, optimum in OPTIMUM.items():
            with self.subTest(name):
                data = Config(ROOT / "maps" / f"{name}.txt").load()
                lines = run(data)
                check_rules(data, lines)
                self.assertEqual(len(lines), optimum)

    def test_restricted_queue(self) -> None:
        """Two drones queue on a restricted link, as in the subject."""
        data = load(BASE.replace("hub: m 1 0", "hub: m 1 0 [zone=restricted]")
                    + "connection: s-m\nconnection: m-e\n")
        self.assertEqual(run(data), [
            "D1-s-m", "D1-m D2-s-m", "D1-e D2-m", "D2-e"])

    def test_unreachable_end(self) -> None:
        """An end that cannot be reached is a SimulationError."""
        with self.assertRaises(SimulationError):
            Simulation(load(BASE + "connection: s-m\n")).run()

    def test_many_drones(self) -> None:
        """Hundreds of drones still give a valid schedule."""
        data = load(BASE.replace("nb_drones: 2", "nb_drones: 500")
                    + "connection: s-m\nconnection: m-e\n")
        check_rules(data, run(data))


class TestParser(unittest.TestCase):
    """Invalid files raise ConfigError; valid features are accepted."""

    def test_invalid_files(self) -> None:
        """Each broken file is rejected."""
        bad = [
            "",                                    # empty file
            "hub: a 0 0\nnb_drones: 1\n",          # nb_drones not first
            BASE + "start_hub: t 5 5\n",           # two start hubs
            BASE + "hub: m 3 3\n",                 # duplicate zone name
            BASE + "hub: a 1.5 3\n",               # coordinate not integer
            BASE + "hub: a 3 3 [zone=weird]\n",    # unknown zone type
            BASE + "hub: a 3 3 [color=red\n",      # unclosed bracket
            BASE + "connection: s-zz\n",           # unknown zone
            BASE + "connection: s-m\nconnection: m-s\n",  # duplicate link
        ]
        for text in bad:
            with self.subTest(text), self.assertRaises(ConfigError):
                load(text)
        with self.assertRaises(ConfigError):  # unreadable file
            Config("/nonexistent/map.txt").load()

    def test_error_names_the_line(self) -> None:
        """The message contains the line number of the problem."""
        with self.assertRaises(ConfigError) as ctx:
            load(BASE + "hub: a 1.5 3\n")
        self.assertIn(":5:", str(ctx.exception))  # the 5th line is bad

    def test_valid_features(self) -> None:
        """Comments, any tag order, ignored capacity on start and end."""
        data = load(
            "# comment\nnb_drones: 3\n"
            "start_hub: s 0 0 [max_drones=0 color=green]  # ignored\n"
            "end_hub: e 2 0 [color=red max_drones=2]\n"
            "hub: m 1 0 [max_drones=4 zone=priority color=blue]\n"
            "connection: s-m [max_link_capacity=2]\n"
            "connection: m-e\n")
        self.assertEqual(data["nb_drones"], 3)
        self.assertEqual(data["map"].zones["m"].max_drones, 4)


if __name__ == "__main__":
    unittest.main()
