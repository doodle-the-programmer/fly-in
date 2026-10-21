from dataclasses import dataclass, field
from math import inf
from typing import Literal, Optional

ZoneType = Literal["normal", "blocked", "restricted", "priority"]


@dataclass
class Connection:
    zone_a: "Zone"
    zone_b: "Zone"
    max_link_capacity: int = 1


@dataclass
class Zone:
    name: str
    x: int
    y: int
    zone_type: ZoneType = "normal"
    color: Optional[str] = None
    max_drones: int = 1
    is_start: bool = False
    is_end: bool = False
    connections: list[Connection] = field(default_factory=list)

    def __post_init__(self) -> None:
        valid_types = {"normal", "blocked", "restricted", "priority"}
        if self.zone_type not in valid_types:
            raise ValueError(
                f"zone_type must be one of {sorted(valid_types)},"
                f" got {self.zone_type!r}"
            )
        if self.max_drones < 1:
            raise ValueError("max_drones must be at least 1")

    @property
    def position(self) -> tuple[int, int]:
        return (self.x, self.y)

    @property
    def movement_cost(self) -> int | float:
        if self.zone_type == "blocked":
            return inf
        if self.zone_type == "restricted":
            return 2
        return 1

    def can_accept(self, occupants: int) -> bool:
        return occupants < self.max_drones

    def __str__(self) -> str:
        return self.name

    def add_connection(self, connection: Connection) -> None:
        if connection not in self.connections:
            self.connections.append(connection)

    @property
    def neighbors(self) -> list["Zone"]:
        result = []
        for c in self.connections:
            if c.zone_a is self:
                result.append(c.zone_b)
            elif c.zone_b is self:
                result.append(c.zone_a)
        return result
