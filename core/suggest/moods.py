"""Búsquedas por ánimo, armadas con los gustos de la persona."""

import random
from typing import Literal

from core import tastes

Mood = Literal[
    "soft",
    "intense",
    "new",
    "same",
    "romantic",
    "tease",
    "couple",
    "wild",
    "night",
    "adrenaline",
    "laugh",
    "direct",
    "homemade",
    "girls",
    "forbidden",
]
PER_MOOD = 4  # consultas por ánimo
FALLBACK = ("accion", "suspenso", "aventura")
# Solo «Prohibido» busca porno. Los demás ánimos se quedan en lo sugerente y lo
# general, aunque la persona haya marcado etiquetas explícitas en «Mis gustos».
# Ánimos con etiquetas propias; si la persona marcó alguna de ellas se usan primero.
POOLS: dict[Mood, tuple[str, ...]] = {
    "romantic": ("pasional", "sensual", "erotico", "drama", "musica"),
    "tease": ("sensual", "erotico", "solo_adultos", "pasional", "comedia"),
    "couple": ("pasional", "sensual", "erotico", "drama", "comedia"),
    "wild": ("erotico", "sensual", "pasional", "accion", "aventura", "terror"),
    "night": ("misterio", "suspenso", "terror", "erotico", "pasional", "solo_adultos"),
    "adrenaline": ("accion", "aventura", "ciencia_ficcion", "suspenso", "terror"),
    "direct": ("solo_adultos", "erotico", "sensual", "pasional"),
    "homemade": ("sensual", "pasional", "drama", "comedia", "musica"),
    "girls": ("sensual", "erotico", "pasional", "drama", "musica"),
    "forbidden": tastes.EXPLICIT,
    "laugh": ("comedia", "animacion", "musica", "documentales", "aventura"),
}


def pick(
    mood: Mood,
    chosen: list[str],
    adult: bool,
    week: list[str],
    rng: random.Random | None = None,
) -> list[str]:
    """Identificadores del catálogo a buscar; sin los +18 si no se confirmó."""
    rng = rng or random.Random()
    allowed: tuple[str, ...] = tastes.ALL if adult else tastes.GENERAL
    if mood != "forbidden":  # lo explícito vive solo en «Prohibido»
        allowed = tuple(t for t in allowed if t not in tastes.EXPLICIT)
    mine = [t for t in chosen if t in allowed]
    if mood == "soft":
        pool = [t for t in mine if t in tastes.SUGGESTIVE or t in tastes.GENERAL]
    elif mood == "intense":
        wanted = (*tastes.SUGGESTIVE, "accion", "terror", "suspenso")
        pool = [t for t in mine if t in wanted] or [t for t in wanted if t in allowed]
    elif mood == "same":
        pool = [t for t in week if t in allowed]
    elif mood in POOLS:
        theirs = [t for t in POOLS[mood] if t in allowed]
        pool = [t for t in theirs if t in mine] or theirs
    else:  # new: algo que quizá no marcó
        pool = [t for t in allowed if t not in mine] or list(allowed)
    pool = pool or mine or list(FALLBACK)
    return rng.sample(pool, min(PER_MOOD, len(pool)))
