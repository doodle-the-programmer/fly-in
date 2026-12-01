"""Graph container holding the zones and their connections."""

from mapping.zone import Connection, Zone


class Map:
    """Directed adjacency-list graph built from bidirectional links.

    Every link is stored twice (a->b and b->a), so the neighbours of a
    zone are simply the ``zone_b`` of its outgoing connections.

    Attributes:
        zones: Zones indexed by name.
        adj: Outgoing connections indexed by zone name.
    """

    def __init__(self) -> None:
        """Create an empty map."""
        self.zones: dict[str, Zone] = {}
        self.adj: dict[str, list[Connection]] = {}

    def add_zone(self, zone: Zone) -> None:
        """Add a zone to the map.

        Args:
            zone: Zone to add.

        Raises:
            ValueError: If a zone with the same name already exists.
        """
        if zone.name in self.zones:
            raise ValueError(f"duplicate zone {zone.name!r}")
        self.zones[zone.name] = zone
        self.adj[zone.name] = []

    def add_connection(self, a: Zone, b: Zone,
                       max_link_capacity: int = 1) -> None:
        """Link two zones in both directions.

        Args:
            a: First zone (already added).
            b: Second zone (already added).
            max_link_capacity: Drones allowed on the link per turn.

        Raises:
            ValueError: If a zone is unknown or both zones are the same.
        """
        if a.name not in self.zones or b.name not in self.zones:
            raise ValueError("both zones must be added to the map first")
        if a is b:
            raise ValueError(f"zone {a.name!r} cannot link to itself")
        # One object per direction, both keeping the name as written in the
        # file (a-b), so the output uses the same name either way.
        label = f"{a.name}-{b.name}"
        forward = Connection(a, b, max_link_capacity, label)
        backward = Connection(b, a, max_link_capacity, label)
        self.adj[a.name].append(forward)
        self.adj[b.name].append(backward)
        a.add_connection(forward)
        b.add_connection(backward)

    def neighbors(self, name: str) -> list[Connection]:
        """Return the usable outgoing connections of a zone.

        Args:
            name: Name of the origin zone.

        Returns:
            Connections whose destination is not a blocked zone.
        """
        return [c for c in self.adj[name] if c.zone_b.zone_type != "blocked"]
