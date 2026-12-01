"""Domain objects of the drone map: zones and the links between them."""

from dataclasses import dataclass, field
from math import inf
from typing import Literal, get_args

from drone.drone import Drone

# normal: 1 turn. blocked: forbidden. restricted: 2 turns.
# priority: 1 turn, but preferred by the pathfinding.
ZoneType = Literal["normal", "blocked", "restricted", "priority"]


# eq=False: compare by identity. The default field-by-field comparison would
# loop forever, since a Zone holds Connections that point back to the Zone.
@dataclass(eq=False)
class Connection:
    """One direction of a bidirectional link between two zones.

    Attributes:
        zone_a: Zone the connection leaves from.
        zone_b: Zone the connection leads to.
        max_link_capacity: Drones allowed to use the link in one turn.
        label: Name as written in the map file ("a-b"); empty if unset.
    """

    zone_a: "Zone"
    zone_b: "Zone"
    max_link_capacity: int = 1
    label: str = ""

    @property
    def name(self) -> str:
        """Connection name used in the simulation output."""
        return self.label or f"{self.zone_a.name}-{self.zone_b.name}"

    @property
    def key(self) -> frozenset[str]:
        """Direction-independent id, to track usage shared by both ways."""
        # frozenset is unordered: (a, b) and (b, a) give the same key.
        return frozenset((self.zone_a.name, self.zone_b.name))


@dataclass(eq=False)
class Zone:
    """A node of the map.

    Attributes:
        name: Unique zone name (no dashes or spaces).
        x: Integer x coordinate.
        y: Integer y coordinate.
        zone_type: One of normal, blocked, restricted, priority.
        color: Optional color name used by the displays.
        is_start: True for the unique start hub.
        is_end: True for the unique end hub.
        max_drones: Drones the zone can hold at once (ignored on start/end).
        local_drones: Drones currently in the zone (free for callers' use).
        connections: Outgoing connections, filled in by ``Map``.
    """

    name: str
    x: int
    y: int
    zone_type: ZoneType = "normal"
    color: str | None = None
    is_start: bool = False
    is_end: bool = False

    max_drones: int = 1
    local_drones: list[Drone] = field(default_factory=list)
    connections: list[Connection] = field(default_factory=list)

    def __post_init__(self) -> None:
        """Validate the zone type and capacity.

        Raises:
            ValueError: If the zone type is unknown or ``max_drones`` < 1.
        """
        valid_types = get_args(ZoneType)
        if self.zone_type not in valid_types:
            raise ValueError(
                f"zone_type must be one of {sorted(valid_types)},"
                f" got {self.zone_type!r}"
            )
        if self.max_drones < 1:
            raise ValueError("max_drones must be at least 1")

    @property
    def position(self) -> tuple[int, int]:
        """Return the (x, y) coordinates of the zone."""
        return (self.x, self.y)

    @property
    def movement_cost(self) -> int | float:
        """Turns needed to enter this zone (infinite when blocked)."""
        if self.zone_type == "blocked":
            return inf
        if self.zone_type == "restricted":
            return 2
        return 1

    def can_accept(self, occupants: int) -> bool:
        """Tell whether one more drone fits given the current occupants.

        Args:
            occupants: Number of drones already in the zone.

        Returns:
            True if ``occupants`` is below ``max_drones``.
        """
        return occupants < self.max_drones

    def __str__(self) -> str:
        """Return the zone name."""
        return self.name

    def add_connection(self, connection: Connection) -> None:
        """Register an outgoing connection (ignored if already known).

        Args:
            connection: Connection leaving from this zone.
        """
        if connection not in self.connections:
            self.connections.append(connection)

    @property
    def neighbors(self) -> list["Zone"]:
        """Zones reachable through the registered connections."""
        return [c.zone_b for c in self.connections if c.zone_a is self]
