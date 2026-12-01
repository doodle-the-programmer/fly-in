"""Pygame replay of a planned simulation."""

import bisect
import math

import pygame
from pygame.math import Vector2

from mapping.zone import Connection, Zone
from simulation.simulation import Move, Simulation

Point = tuple[float, float]
Color = tuple[int, int, int]

WIDTH, HEIGHT = 1100, 780
TOP, BOTTOM, MARGIN = 30, 86, 60  # legend bar, info panel, map border
BG = (245, 245, 240)
INK = (30, 30, 36)
LINK = (110, 110, 120)
PANEL = (28, 30, 38)
# Ring color and thickness around a zone, by zone type.
RINGS = {
    "restricted": ((190, 30, 45), 4),
    "priority": ((30, 100, 200), 4),
    "blocked": ((20, 20, 24), 3),
    "normal": ((40, 40, 48), 2),
}
START_RING = ((0, 150, 70), 5)
END_RING = ((190, 0, 130), 5)
# Drones take these colors in turn (drone 13 reuses the color of drone 1).
DRONE_COLORS = [
    (230, 70, 70), (60, 130, 230), (60, 180, 90), (240, 170, 40),
    (160, 90, 210), (40, 190, 200), (230, 110, 170), (140, 140, 60),
    (240, 120, 50), (110, 110, 230), (90, 200, 140), (200, 90, 90),
]
STEP_RATE = 5.0  # turns per second when stepping with the arrow keys
MAX_GROUP = 6  # drones sharing a spot: up to this many are drawn one by one
MAX_MOVES_CHARS = 130  # characters of the current turn shown in the panel
FPS = 60


def zone_color(name: str | None) -> pygame.Color:
    """Return the pygame color of a zone color name (gray if unknown)."""
    try:
        return pygame.Color(name or "gray")
    except ValueError:  # pygame does not know this name (e.g. "rainbow")
        return pygame.Color("gray")


class Visualizer:
    """Window showing the map and the drones, with play and step controls.

    Controls: SPACE play/pause, RIGHT/LEFT step, UP/DOWN speed, R restart,
    Q or ESC quit.

    The drones' schedules are turned into "timelines" (where each drone is
    after each turn it moves), so any turn can be displayed, forwards or
    backwards. Between two turns the drones are drawn at an interpolated
    position, which gives the sliding animation.

    Attributes:
        sim: The simulation whose schedule is replayed.
        turns: Moves of every turn (for the text shown in the panel).
        total: Number of turns.
        speed: Auto-play speed in turns per second.
        playing: True while auto-playing.
        shown: Turn currently displayed (fractional while animating).
        target: Turn the animation is moving towards.
    """

    def __init__(self, sim: Simulation, turns: list[list[Move]],
                 speed: float = 2.0, autoplay: bool = True) -> None:
        """Open the window and prepare the drawing data.

        Args:
            sim: Simulation already run (drones hold their schedules).
            turns: Result of ``Simulation.run``.
            speed: Auto-play speed in turns per second.
            autoplay: Start playing instead of waiting for a key press.
        """
        self.sim = sim
        self.turns = turns
        self.total = len(turns)
        self.speed = speed
        self.playing = autoplay and self.total > 0
        self.shown = 0.0
        self.target = self.total if self.playing else 0
        self.dirty = True  # the screen must be redrawn

        pygame.init()
        pygame.display.set_caption("Fly-in")
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.font = pygame.font.Font(None, 22)
        self._build_timelines()
        self._layout()
        self._render_map()

    def _build_timelines(self) -> None:
        """Store, per drone, its position after every turn it moves."""
        zone_pos = {
            name: (float(z.x), float(z.y))
            for name, z in self.sim.map.zones.items()
        }
        # times[i][j] is a turn number; points[i][j] is where drone i is at
        # the end of that turn. Turns spent waiting are not stored: between
        # two stored turns the drone stays where it was.
        self.times: list[list[int]] = []
        self.points: list[list[Point]] = []
        for drone in self.sim.drones:
            here = self.sim.start.name
            times = [0]  # turn 0: every drone is in the start zone
            points = [zone_pos[here]]
            for turn, token, dest in drone.path:
                if token == dest:
                    here = dest
                    point = zone_pos[dest]
                else:
                    # Crossing a restricted link: draw the drone halfway.
                    half = Vector2(zone_pos[here]).lerp(zone_pos[dest], 0.5)
                    point = (half.x, half.y)
                times.append(turn + 1)  # paths count turns from 0
                points.append(point)
            self.times.append(times)
            self.points.append(points)

    def _layout(self) -> None:
        """Compute how map coordinates convert to window pixels."""
        zones = list(self.sim.map.zones.values())
        xs = [z.x for z in zones]
        ys = [z.y for z in zones]
        # max(..., 1) avoids dividing by zero when the map is a single line.
        width = max(max(xs) - min(xs), 1)
        height = max(max(ys) - min(ys), 1)
        free_w = WIDTH - 2 * MARGIN
        free_h = HEIGHT - TOP - BOTTOM - 2 * MARGIN
        # Pixels per map unit: the largest value that fits both directions
        # (and not more than 140, so tiny maps are not drawn gigantic).
        self.scale = min(free_w / width, free_h / height, 140.0)
        # Pixel position of the map point (0, 0), chosen so that the middle
        # of the map ends up in the middle of the free area.
        mid_x = (max(xs) + min(xs)) / 2
        mid_y = (max(ys) + min(ys)) / 2
        self.origin = Vector2(
            WIDTH / 2 - mid_x * self.scale,
            TOP + (HEIGHT - TOP - BOTTOM) / 2 + mid_y * self.scale)
        self.radius = max(8.0, min(26.0, self.scale * 0.3))  # zone radius
        self.drone_radius = max(6.0, self.radius * 0.5)

    def _px(self, point: Point | Vector2) -> Vector2:
        """Convert a map position to a window pixel position."""
        # Pixel rows grow downward but map y grows upward: hence the minus.
        return Vector2(self.origin.x + point[0] * self.scale,
                       self.origin.y - point[1] * self.scale)

    def _text(self, surf: pygame.Surface, text: str, color: Color,
              center: Vector2) -> None:
        """Draw text centered on a pixel position."""
        image = self.font.render(text, True, color)
        surf.blit(image, image.get_rect(center=(center.x, center.y)))

    def _render_map(self) -> None:
        """Draw links and zones once; frames start from this picture."""
        surf = pygame.Surface((WIDTH, HEIGHT))
        surf.fill(BG)
        legend = ("Ring: red=restricted, blue=priority, green=start, "
                  "magenta=end | X=blocked | (N) after a name=max drones | "
                  "xN on a link=link capacity")
        self._text(surf, legend, (90, 90, 100), Vector2(WIDTH / 2, 14))
        seen: set[frozenset[str]] = set()
        for conns in self.sim.map.adj.values():
            for conn in conns:
                if conn.key not in seen:  # each link is stored twice
                    seen.add(conn.key)
                    self._draw_link(surf, conn)
        for zone in self.sim.map.zones.values():
            self._draw_zone(surf, zone)
        self.map_surface = surf

    def _draw_arrow(self, surf: pygame.Surface, tip: Vector2,
                    direction: Vector2) -> None:
        """Draw an arrowhead (a triangle) pointing along ``direction``."""
        size = max(9.0, self.radius * 0.7)
        back = tip - direction * size  # middle of the head's back edge
        # rotate(90) turns the vector a quarter turn: it is then
        # perpendicular to the arrow, which gives the half-width of the head.
        side = direction.rotate(90) * size * 0.45
        pygame.draw.polygon(surf, LINK, [tip, back + side, back - side])

    def _draw_link(self, surf: pygame.Surface, conn: Connection) -> None:
        """Draw a connection as a line with an arrowhead at both ends."""
        start = self._px(conn.zone_a.position)
        end = self._px(conn.zone_b.position)
        if start == end:
            return
        # Same direction as the link but with length 1: "direction * 10"
        # is then exactly 10 pixels along the link.
        direction = (end - start).normalize()
        # Stop at the edge of each circle instead of at its center.
        line_start = start + direction * self.radius
        line_end = end - direction * self.radius
        cap = conn.max_link_capacity
        pygame.draw.line(surf, LINK, line_start, line_end,
                         2 if cap == 1 else 4)  # thicker = larger capacity
        self._draw_arrow(surf, line_end, direction)
        self._draw_arrow(surf, line_start, -direction)
        if cap > 1:
            # Label next to the middle of the line, pushed 11 pixels along
            # the perpendicular so that it does not cover the line.
            middle = (start + end) / 2 + direction.rotate(90) * 11
            self._text(surf, f"x{cap}", INK, middle)

    def _draw_zone(self, surf: pygame.Surface, zone: Zone) -> None:
        """Draw a zone: colored disc, type ring and name."""
        center = self._px(zone.position)
        if zone.is_start:
            ring, width = START_RING
        elif zone.is_end:
            ring, width = END_RING
        else:
            ring, width = RINGS[zone.zone_type]
        fill = zone_color(zone.color)
        if zone.zone_type == "blocked":
            fill = pygame.Color(50, 50, 56)
        pygame.draw.circle(surf, fill, center, self.radius)
        pygame.draw.circle(surf, ring, center, self.radius, width)
        if zone.zone_type == "blocked":
            half = self.radius * 0.5  # a white X: its two diagonals
            for corner in (Vector2(half, half), Vector2(half, -half)):
                pygame.draw.line(surf, (255, 255, 255), center - corner,
                                 center + corner, 3)
        label = zone.name
        if zone.is_start:
            label += " (start)"
        elif zone.is_end:
            label += " (end)"
        elif zone.max_drones > 1:
            label += f" ({zone.max_drones})"
        # Neighbouring zones have x + y of different parity: alternating the
        # label above/below keeps their names from overlapping.
        side = 1 if (zone.x + zone.y) % 2 == 0 else -1
        self._text(surf, label, INK,
                   center + Vector2(0, side * (self.radius + 11)))

    def _at(self, i: int, turn: int) -> Point:
        """Map position of drone ``i`` at the end of a turn."""
        # bisect_right counts the stored turns <= `turn`; minus 1 is the
        # index of the latest one: where the drone was last seen.
        index = bisect.bisect_right(self.times[i], turn) - 1
        return self.points[i][index]

    def _dot(self, i: int, center: Vector2, radius: float,
             numbered: bool) -> None:
        """Draw drone ``i`` as a colored dot, optionally with its number."""
        color = DRONE_COLORS[i % len(DRONE_COLORS)]
        pygame.draw.circle(self.screen, color, center, radius)
        pygame.draw.circle(self.screen, INK, center, radius, 1)
        if numbered:
            self._text(self.screen, str(i + 1), INK, center)

    def draw(self) -> None:
        """Draw one frame: map, drones and the info panel."""
        self.screen.blit(self.map_surface, (0, 0))
        turn = int(self.shown)  # turns fully played
        progress = self.shown - turn  # 0 to 1: how far into the next turn
        next_turn = min(turn + 1, self.total)

        # Drones at the same pixel are grouped so they do not hide each other.
        groups: dict[tuple[int, int], list[int]] = {}
        for i in range(len(self.times)):
            # lerp: the point `progress` of the way from the first position
            # to the second (0 = at the first, 1 = at the second).
            point = Vector2(self._at(i, turn)).lerp(
                self._at(i, next_turn), progress)
            pixel = self._px(point)
            groups.setdefault((round(pixel.x), round(pixel.y)), []).append(i)

        for (x, y), ids in groups.items():
            center = Vector2(x, y)
            if len(ids) == 1:
                self._dot(ids[0], center, self.drone_radius,
                          numbered=len(self.times) < 100)
            elif len(ids) <= MAX_GROUP:
                # Small dots in a grid of 3 columns, centered on the spot.
                gap = self.drone_radius * 1.5
                for j, i in enumerate(ids):
                    column, row = j % 3, j // 3
                    offset = Vector2((column - 1) * gap, (row - 0.5) * gap)
                    self._dot(i, center + offset, self.drone_radius * 0.75,
                              numbered=False)
            else:  # too many to draw: a dark disc with their count
                pygame.draw.circle(self.screen, (40, 40, 48), center,
                                   self.radius * 0.9)
                self._text(self.screen, str(len(ids)), (255, 255, 255),
                           center)
        self._draw_panel(turn)

    def _draw_panel(self, done_turns: int) -> None:
        """Draw the bottom panel: status, controls and current moves."""
        top = HEIGHT - BOTTOM
        pygame.draw.rect(self.screen, PANEL, (0, top, WIDTH, BOTTOM))
        if self.total:  # progress bar: width proportional to progress
            bar = int(WIDTH * self.shown / self.total)
            pygame.draw.rect(self.screen, (80, 170, 255), (0, top, bar, 4))
        delivered = sum(1 for d in self.sim.drones if d.arrival <= done_turns)
        shown_turn = math.ceil(self.shown)  # a turn in progress counts
        state = "PLAYING" if self.playing else "PAUSED"
        info = (f"Turn {shown_turn}/{self.total}    Delivered {delivered}/"
                f"{len(self.sim.drones)}    {state}    "
                f"Speed {self.speed:.2f} turns/s")
        keys = ("SPACE play/pause   RIGHT/LEFT step   UP/DOWN speed   "
                "R restart   Q/ESC quit")
        moves = ""
        if shown_turn > 0:
            moves = " ".join(text for text, _ in self.turns[shown_turn - 1])
        if len(moves) > MAX_MOVES_CHARS:
            moves = moves[:MAX_MOVES_CHARS] + "..."
        lines = ((info, (235, 235, 240)), (keys, (150, 155, 170)),
                 (moves, (235, 235, 240)))
        for row, (text, color) in enumerate(lines):
            image = self.font.render(text, True, color)
            self.screen.blit(image, (10, top + 10 + row * 24))

    def _pause(self) -> None:
        """Stop auto-play, finishing the turn being animated."""
        self.playing = False
        self.target = min(self.total, math.ceil(self.shown))

    def _on_key(self, key: int) -> bool:
        """Handle a key press.

        Args:
            key: A ``pygame.K_*`` code.

        Returns:
            False when the user asked to quit, True otherwise.
        """
        if key in (pygame.K_q, pygame.K_ESCAPE):
            return False
        if key == pygame.K_SPACE:
            if self.playing:
                self._pause()
            else:
                if self.shown >= self.total:  # finished: start over
                    self.shown = 0.0
                self.playing = True
                self.target = self.total
        elif key == pygame.K_RIGHT:
            self._pause()
            self.target = min(self.total, self.target + 1)
        elif key == pygame.K_LEFT:
            self._pause()
            self.target = max(0, self.target - 1)
        elif key == pygame.K_UP:
            self.speed = min(30.0, self.speed * 1.5)
        elif key == pygame.K_DOWN:
            self.speed = max(0.25, self.speed / 1.5)
        elif key == pygame.K_r:
            self.playing = False
            self.shown = 0.0
            self.target = 0
        return True

    def _advance(self, dt: float) -> bool:
        """Move the displayed turn towards the target.

        Args:
            dt: Seconds elapsed since the previous frame.

        Returns:
            True if the displayed turn changed.
        """
        if self.shown == self.target:
            return False
        rate = self.speed if self.playing else STEP_RATE
        distance = rate * dt  # turns to cover during this frame
        if self.shown < self.target:
            self.shown = min(self.shown + distance, self.target)
        else:
            self.shown = max(self.shown - distance, self.target)
        if self.playing and self.shown >= self.total:
            self.playing = False
        return True

    def run(self) -> None:
        """Run the event loop until the window is closed."""
        clock = pygame.time.Clock()
        running = True
        try:
            while running:
                # tick() waits to cap the frame rate and returns the
                # milliseconds since the last frame (capped: no big jumps).
                dt = min(clock.tick(FPS) / 1000, 0.1)
                for event in pygame.event.get():
                    self.dirty = True
                    if event.type == pygame.QUIT:
                        running = False
                    elif event.type == pygame.KEYDOWN:
                        running = running and self._on_key(event.key)
                if self._advance(dt) or self.dirty:
                    self.draw()
                    pygame.display.flip()  # show what was just drawn
                    self.dirty = False
        finally:
            pygame.quit()
