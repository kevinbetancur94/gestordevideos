"""Gustos que cada persona marca al abrir la app por primera vez.

Los identificadores son fijos (la interfaz les pone nombre). Los de adultos solo se
guardan si la persona confirmó ser mayor de edad.
"""

SUGGESTIVE = ("erotico", "sensual", "pasional", "solo_adultos")
EXPLICIT = (
    "porno",
    "amateur",
    "parejas",
    "lenceria",
    "lesbico",
    "maduras",
    "pov",
    "masajes",
    "latinas",
    "rubias",
    "morenas",
    "incesto",
)
ADULT = (*SUGGESTIVE, *EXPLICIT)
GENERAL = (
    "accion",
    "terror",
    "comedia",
    "ciencia_ficcion",
    "drama",
    "animacion",
    "musica",
    "documentales",
    "misterio",
    "suspenso",
    "aventura",
)
ALL = (*ADULT, *GENERAL)


def clean(tags: list[str], adult: bool) -> list[str]:
    """Solo identificadores conocidos, sin repetir; sin los de adultos si no aplica."""
    allowed = ALL if adult else GENERAL
    found: list[str] = []
    for tag in tags:
        key = tag.strip().lower()
        if key in allowed and key not in found:
            found.append(key)
    return found
