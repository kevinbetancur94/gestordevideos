"""Frase con que la app presenta una recomendación (sin decir quién la mandó).

Si quien recomienda escribió una nota, se usa tal cual; si no, se arma una frase
según lo que aparezca en el título, siempre la misma para el mismo título.
"""

import zlib

from core.insights import tags_in

PREFIX = "La app te susurra: "
NOTE_MAX = 140

BY_TAG: dict[str, tuple[str, ...]] = {
    "erotico": ("para quien disfruta lo que se insinúa", "con calma, sin prisa"),
    "sensual": ("mejor con las luces bajas", "de las que se disfrutan despacio"),
    "pasional": ("para cuando la noche se pone intensa", "piel y ganas"),
    "porno": ("directo a lo que querías", "sin rodeos esta noche"),
    "amateur": ("natural, sin guion", "casero y de verdad"),
    "parejas": ("dos y la química se nota", "para verla en buena compañía"),
    "lenceria": ("el detalle importa", "encaje y mirada"),
    "lesbico": ("complicidad de la buena", "ellas se entienden"),
    "maduras": ("la experiencia se nota", "sabe lo que hace"),
    "masajes": ("manos que saben", "empieza suave y se complica"),
    "accion": ("para subir el pulso", "adrenalina pura"),
    "suspenso": ("no podrás dejarla a la mitad", "tensión hasta el final"),
    "terror": ("para no dormir tranquilo", "apaga la luz si te atreves"),
}
GENERIC = (
    "creo que te va a gustar",
    "tiene algo que te va a atrapar",
    "te tocaba verla esta noche",
)


def clean_note(note: str | None) -> str | None:
    text = " ".join((note or "").split())[:NOTE_MAX]
    return text or None


def teaser(title: str, note: str | None = None) -> str:
    written = clean_note(note)
    if written:
        return PREFIX + written
    pool: tuple[str, ...] = ()
    for tag in tags_in(title):
        pool = BY_TAG.get(tag, ())
        if pool:
            break
    pool = pool or GENERIC
    return PREFIX + pool[zlib.crc32(title.encode("utf-8")) % len(pool)]
