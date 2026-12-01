"""Command-line entry point of the Fly-in drone simulation."""

import argparse
import os
import sys

from parser.config import Config, ConfigError
from simulation.display import format_turn, use_color
from simulation.simulation import Move, Simulation, SimulationError


class FlyIn:
    """Command-line application: parse, simulate, print, optionally show.

    Attributes:
        args: Parsed command-line arguments.
    """

    def __init__(self, argv: list[str] | None = None) -> None:
        """Parse the command line.

        Args:
            argv: Arguments to parse; defaults to ``sys.argv[1:]``.
        """
        parser = argparse.ArgumentParser(description="Fly-in drone simulation")
        parser.add_argument("map", nargs="?",
                            default="maps/easy/01_linear_path.txt",
                            help="map file to simulate")
        parser.add_argument("-v", "--visual", action="store_true",
                            help="open the pygame visualization")
        parser.add_argument("--speed", type=float, default=2.0,
                            help="auto-play speed, turns per second (def. 2)")
        parser.add_argument("--step", action="store_true",
                            help="start paused and advance turn by turn")
        self.args = parser.parse_args(argv)
        if self.args.speed <= 0:
            parser.error("--speed must be positive")

    def run(self) -> int:
        """Run the application without ever letting an exception escape.

        Returns:
            The process exit code (0 on success).
        """
        try:
            sim = Simulation(Config(self.args.map).load())
            turns = sim.run()
            self._print(turns)
            if self.args.visual:
                return self._show(sim, turns)
        except (ConfigError, SimulationError) as err:
            return self._fail(str(err))
        except BrokenPipeError:
            # The reader closed the pipe (e.g. `| head`). Point stdout at
            # /dev/null so that Python's exit-time flush does not fail.
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except KeyboardInterrupt:
            return 130  # shell convention: 128 + signal 2 (Ctrl-C)
        except Exception as err:  # last resort: report, do not crash
            return self._fail(f"unexpected {type(err).__name__}: {err}")
        return 0

    @staticmethod
    def _fail(message: str) -> int:
        """Print an error message on stderr and return the exit code 1."""
        print(f"Error: {message}", file=sys.stderr)
        return 1

    @staticmethod
    def _print(turns: list[list[Move]]) -> None:
        """Print one line per turn, colored when writing to a terminal."""
        color = use_color()
        for moves in turns:
            print(format_turn(moves, color))
        print(f"Total turns: {len(turns)}", file=sys.stderr)

    def _show(self, sim: Simulation, turns: list[list[Move]]) -> int:
        """Open the graphical replay; return an exit code."""
        try:
            from simulation.visualizer import Visualizer
            Visualizer(sim, turns, self.args.speed, not self.args.step).run()
        except ImportError:
            return self._fail("the visualization needs pygame "
                              "(pip install pygame-ce)")
        except Exception as err:
            return self._fail(f"cannot run the visualization: {err}")
        return 0


if __name__ == "__main__":
    sys.exit(FlyIn().run())
