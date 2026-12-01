"""Parser for the map description files."""

from pathlib import Path
from typing import Any, cast, get_args

from mapping.map import Map
from mapping.zone import Zone, ZoneType

ZONE_KINDS = ("hub", "start_hub", "end_hub")


class ConfigError(ValueError):
    """Raised when a map file cannot be read or is invalid."""


class Config:
    """Reads a map file and builds the objects needed by the simulation.

    Every syntax or consistency error raises ``ConfigError`` with the file
    name, the line number and the cause.

    Attributes:
        path: Path of the map file.
    """

    def __init__(self, path: str | Path) -> None:
        """Remember the path of the file to parse.

        Args:
            path: Path of the map file.
        """
        self.path = Path(path)
        self._reset()

    def _reset(self) -> None:
        self._nb_drones: int | None = None
        self._start: Zone | None = None
        self._end: Zone | None = None
        self._map = Map()
        self._links: set[frozenset[str]] = set()

    def load(self) -> dict[str, Any]:
        """Parse the file.

        Returns:
            A dict with ``nb_drones`` (int), ``map`` (Map), ``start`` (Zone)
            and ``end`` (Zone). Drones are created later, at the start
            zone's position.

        Raises:
            ConfigError: If the file is unreadable or invalid.
        """
        self._reset()
        try:
            with open(self.path, encoding="utf-8") as handle:
                lines = handle.read().splitlines()
        except (OSError, UnicodeDecodeError) as err:
            raise ConfigError(f"cannot read {self.path}: {err}") from None

        for lineno, raw in enumerate(lines, 1):
            # Everything after a # is a comment (split at the first one).
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            try:
                self._parse_line(line)
            except ValueError as err:
                raise ConfigError(f"{self.path}:{lineno}: {err}") from None

        if self._nb_drones is None:
            raise ConfigError(f"{self.path}: missing nb_drones")
        if self._start is None:
            raise ConfigError(f"{self.path}: missing start_hub")
        if self._end is None:
            raise ConfigError(f"{self.path}: missing end_hub")
        return {
            "nb_drones": self._nb_drones,
            "map": self._map,
            "start": self._start,
            "end": self._end,
        }

    def _parse_line(self, line: str) -> None:
        # "zone: a 0 0 [x=1]" -> kind "zone", sep ":", rest " a 0 0 [x=1]".
        # partition splits at the first match only; sep is empty if absent.
        kind, sep, rest = line.partition(":")
        kind = kind.strip()
        if not sep:
            raise ConfigError(f"expected '<key>: <value>', got {line!r}")
        if self._nb_drones is None:
            if kind != "nb_drones":
                raise ConfigError("the first line must be 'nb_drones: <n>'")
            self._nb_drones = self._positive_int(rest.strip(), "nb_drones")
            return
        body, meta = self._split_metadata(rest)
        if kind == "connection":
            self._parse_connection(body, meta)
        elif kind in ZONE_KINDS:
            self._parse_zone(kind, body, meta)
        elif kind == "nb_drones":
            raise ConfigError("nb_drones is defined twice")
        else:
            raise ConfigError(f"unknown line type {kind!r}")

    @staticmethod
    def _positive_int(text: str, what: str) -> int:
        # isascii() is needed because isdigit() also accepts digits of
        # other scripts (and characters like "²") that int() would reject.
        if not (text.isascii() and text.isdigit()) or int(text) < 1:
            raise ConfigError(f"{what} must be a positive integer, got "
                              f"{text!r}")
        return int(text)

    @staticmethod
    def _integer(text: str, what: str) -> int:
        # Allow one leading minus; the digits check cannot accept it, and
        # int() alone would also accept "+3", " 3" or "1_0".
        digits = text[1:] if text.startswith("-") else text
        if not (digits.isascii() and digits.isdigit()):
            raise ConfigError(f"{what} must be an integer, got {text!r}")
        return int(text)

    @staticmethod
    def _split_metadata(rest: str) -> tuple[str, dict[str, str]]:
        body, sep, tail = rest.partition("[")
        meta: dict[str, str] = {}
        if not sep:
            return body, meta
        tail = tail.strip()
        # tail is what follows "[": it must end with the only "]", and
        # contain no other bracket (so "[a=1] [b=2]" or "[[a=1]" fail).
        if not tail.endswith("]") or "[" in tail or "]" in tail[:-1]:
            raise ConfigError("malformed metadata, expected [key=value ...]")
        for tag in tail[:-1].split():  # [:-1] drops the closing "]"
            key, eq, value = tag.partition("=")
            if not (key and eq and value):
                raise ConfigError(f"malformed metadata tag {tag!r}")
            if key in meta:
                raise ConfigError(f"metadata key {key!r} given twice")
            meta[key] = value
        return body, meta

    def _parse_zone(self, kind: str, body: str, meta: dict[str, str]) -> None:
        fields = body.split()
        if len(fields) != 3:
            raise ConfigError(f"expected '{kind}: <name> <x> <y>'")
        name, x, y = fields
        if "-" in name:
            raise ConfigError(f"zone name {name!r} cannot contain dashes")
        if name in self._map.zones:
            raise ConfigError(f"duplicate zone {name!r}")
        zone_type = meta.pop("zone", "normal")
        if zone_type not in get_args(ZoneType):
            raise ConfigError(f"unknown zone type {zone_type!r}")
        color = meta.pop("color", None)
        capacity = meta.pop("max_drones", "1")
        special = kind != "hub"  # start and end hubs ignore max_drones
        if meta:
            raise ConfigError(f"unknown metadata {sorted(meta)}")
        zone = Zone(
            name=name,
            x=self._integer(x, "x"),
            y=self._integer(y, "y"),
            zone_type=cast(ZoneType, zone_type),  # checked just above
            color=color,
            # Start and end have no capacity limit: the value is ignored.
            max_drones=1 if special else self._positive_int(
                capacity, "max_drones"),
            is_start=kind == "start_hub",
            is_end=kind == "end_hub",
        )
        if zone.is_start:
            if self._start is not None:
                raise ConfigError("more than one start_hub")
            self._start = zone
        if zone.is_end:
            if self._end is not None:
                raise ConfigError("more than one end_hub")
            self._end = zone
        self._map.add_zone(zone)

    def _parse_connection(self, body: str, meta: dict[str, str]) -> None:
        parts = body.split()
        # "a-b" -> ["a", "b"]. Anything else (spaces, 0 or 2+ dashes, an
        # empty name as in "-b") leaves names with the wrong length or an
        # empty item, and is rejected below.
        names = parts[0].split("-") if len(parts) == 1 else []
        if len(names) != 2 or not all(names):
            raise ConfigError("expected 'connection: <zone1>-<zone2>'")
        a, b = names
        if a == b:
            raise ConfigError(f"zone {a!r} cannot link to itself")
        for name in (a, b):
            if name not in self._map.zones:
                raise ConfigError(f"unknown zone {name!r} (zones must be "
                                  f"defined before their connections)")
        # frozenset: unordered, so a-b and b-a give the same key.
        key = frozenset((a, b))
        if key in self._links:
            raise ConfigError(f"connection {a}-{b} is defined twice")
        capacity = self._positive_int(
            meta.pop("max_link_capacity", "1"), "max_link_capacity")
        if meta:
            raise ConfigError(f"unknown metadata {sorted(meta)}")
        self._links.add(key)
        self._map.add_connection(
            self._map.zones[a], self._map.zones[b], capacity)
