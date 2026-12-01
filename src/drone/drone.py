"""Drone entity."""

from dataclasses import dataclass, field


@dataclass
class Drone:
    """A drone and its planned schedule.

    Attributes:
        id: Unique identifier, starting at 1.
        x: Current x coordinate.
        y: Current y coordinate.
        zone: Name of the zone the drone is in (or left from, in flight).
        path: Moves of the drone as ``(turn, output token, destination
            zone)``, turns counted from 0; turns spent waiting are absent.
        transit_to: Destination zone while crossing a restricted link.
        delivered: True once the drone reached the end zone.
    """

    id: int
    x: int
    y: int
    zone: str
    path: list[tuple[int, str, str]] = field(default_factory=list)
    transit_to: str | None = None
    delivered: bool = False

    @property
    def arrival(self) -> int:
        """Number of turns after which the drone is delivered."""
        # The last step is the arrival; its turn index starts at 0, so the
        # number of turns elapsed is that index + 1.
        return self.path[-1][0] + 1 if self.path else 0

    @property
    def label(self) -> str:
        """Identifier as printed in the output, e.g. ``D3``."""
        return f"D{self.id}"

    @property
    def in_transit(self) -> bool:
        """True while the drone is on a restricted connection."""
        return self.transit_to is not None

    def arrive(self, name: str, pos: tuple[int, int]) -> None:
        """Place the drone in a zone and end any transit.

        Args:
            name: Name of the zone reached.
            pos: (x, y) coordinates of that zone.
        """
        self.zone = name
        self.x, self.y = pos
        self.transit_to = None
