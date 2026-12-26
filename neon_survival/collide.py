"""Circle overlap checks. Uses squared distance so collision tests skip square roots."""

from __future__ import annotations


def circles_overlap(
    ax: float,
    ay: float,
    ar: float,
    bx: float,
    by: float,
    br: float,
) -> bool:
    """True when two circles touch or overlap."""
    dx = ax - bx
    dy = ay - by
    radius = ar + br
    return dx * dx + dy * dy <= radius * radius


def distance_squared(ax: float, ay: float, bx: float, by: float) -> float:
    dx = ax - bx
    dy = ay - by
    return dx * dx + dy * dy
