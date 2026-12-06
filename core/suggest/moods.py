"""Búsquedas por ánimo, armadas con los gustos de la persona."""

import random
from typing import Literal

from core import tastes

Mood = Literal["soft", "intense", "new", "same"]
PER_MOOD = 3  # consultas por ánimo
FALLBACK = ("accion", "suspenso", "aventura")


def pick(
    mood: Mood,
    chosen: list[str],
    adult: bool,
    week: list[str],
    rng: random.Random | None = None,
) -> list[str]:
    """Identificadores del catálogo a buscar; sin los +18 si no se confirmó."""
    rng = rng or random.Random()
    allowed = tastes.ALL if adult else tastes.GENERAL
    mine = [t for t in chosen if t in allowed]
    if mood == "soft":
        pool = [t for t in mine if t in tastes.SUGGESTIVE or t in tastes.GENERAL]
    elif mood == "intense":
        pool = [t for t in mine if t in tastes.EXPLICIT] or [
            t for t in mine if t in tastes.SUGGESTIVE
        ]
    elif mood == "same":
        pool = [t for t in week if t in allowed]
    else:  # new: algo que quizá no marcó
        pool = [t for t in allowed if t not in mine] or list(allowed)
    pool = pool or mine or list(FALLBACK)
    return rng.sample(pool, min(PER_MOOD, len(pool)))
