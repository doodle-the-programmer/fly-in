"""Colored terminal output helpers."""

import sys
from zlib import crc32

RESET = "\033[0m"

_COLORS = {  # color name -> code in the 256-color terminal palette
    "black": 244, "gray": 245, "grey": 245, "white": 15,
    "red": 196, "darkred": 124, "maroon": 88, "crimson": 161,
    "orange": 208, "brown": 130, "gold": 220, "yellow": 226,
    "lime": 118, "green": 46, "cyan": 51, "blue": 33,
    "purple": 129, "violet": 177, "magenta": 201, "pink": 213,
}


def _code(color: str) -> int:
    """Return the xterm-256 code of a color name (hashed if unknown)."""
    code = _COLORS.get(color.lower())
    if code is None:
        # Unknown name: crc32 turns it into a number that is always the
        # same for the same name (unlike hash(), which changes per run).
        # % 216 keeps it inside the 216-color cube, which starts at code 16.
        code = 16 + crc32(color.encode()) % 216
    return code


def paint(text: str, color: str | None, enabled: bool) -> str:
    """Wrap text in ANSI color codes.

    Args:
        text: Text to color.
        color: Color name, or None for no color.
        enabled: When False the text is returned untouched.

    Returns:
        The (possibly colored) text.
    """
    if not enabled or color is None:
        return text
    # \033[38;5;<code>m selects a foreground color from the 256-color
    # palette; \033[0m (RESET) goes back to the terminal's normal color.
    return f"\033[38;5;{_code(color)}m{text}{RESET}"


def format_turn(moves: list[tuple[str, str | None]], enabled: bool) -> str:
    """Format one turn as a single line of space-separated movements.

    Args:
        moves: ``(text, color)`` pairs of the turn.
        enabled: Whether to use ANSI colors.

    Returns:
        The output line.
    """
    return " ".join(paint(text, color, enabled) for text, color in moves)


def use_color() -> bool:
    """Tell whether standard output is a terminal (colors are useful)."""
    return sys.stdout.isatty()
