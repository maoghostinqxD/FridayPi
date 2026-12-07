"""ASCII-логотип Friday: круг из букв «ПЯТНИЦА».

Модуль без внешних зависимостей, чтобы его можно было тестировать
и использовать где угодно.
"""

from __future__ import annotations

import math

LETTERS = "ПЯТНИЦА"


def circle_frame(
    radius: int = 6,
    letters: str = LETTERS,
    phase: float = 0.0,
    y_scale: float = 0.5,
    dots: bool = True,
) -> list[str]:
    """Один кадр круга: буквы расставлены по окружности под углом phase.

    y_scale < 1 нужен потому, что символы терминала выше, чем шире.
    """
    radius = max(2, int(radius))
    size = radius * 2 + 1
    grid = [[" "] * size for _ in range(size)]

    if dots:
        for step in range(48):
            angle = 2 * math.pi * step / 48
            x = round(radius + radius * math.cos(angle))
            y = round(radius + radius * math.sin(angle) * y_scale)
            if 0 <= x < size and 0 <= y < size and grid[y][x] == " ":
                grid[y][x] = "·"

    if letters:
        for index, char in enumerate(letters):
            angle = phase + 2 * math.pi * index / len(letters)
            x = round(radius + radius * math.cos(angle))
            y = round(radius + radius * math.sin(angle) * y_scale)
            if 0 <= x < size and 0 <= y < size:
                grid[y][x] = char

    rows = ["".join(row).rstrip() for row in grid]
    while rows and not rows[0]:
        rows.pop(0)
    while rows and not rows[-1]:
        rows.pop()
    return rows


def circle_text(**kwargs) -> str:
    """Готовый многострочный логотип."""
    return "\n".join(circle_frame(**kwargs))
