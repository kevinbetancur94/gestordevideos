import random
from pathlib import Path

from core.api_schema import Source
from core.suggest import health
from core.suggest.health import SourceHealth


def source(name: str) -> Source:
    return Source(name=name, template=f"https://{name.lower()}.test/s?q={{q}}")


def test_unknown_source_gets_a_full_chance(tmp_path: Path) -> None:
    assert SourceHealth(tmp_path).weight("Nueva") == 1.0


def test_working_sources_weigh_more_than_failing_ones(tmp_path: Path) -> None:
    memory = SourceHealth(tmp_path)
    for _ in range(5):
        memory.record({"Buena": True, "Mala": False})
    assert memory.weight("Buena") > 0.8
    assert memory.weight("Mala") < 0.2


def test_three_failures_in_a_row_rest_the_source_for_hours(tmp_path: Path) -> None:
    now = [1000.0]
    memory = SourceHealth(tmp_path, clock=lambda: now[0])
    for _ in range(health.STREAK):
        memory.record({"Caida": False})
    assert memory.weight("Caida") == health.TINY
    now[0] += health.REST_S + 1  # pasado el descanso vuelve a intentarse
    assert memory.weight("Caida") > health.TINY
    memory.record({"Caida": True})
    assert memory.weight("Caida") > 0.2


def test_pick_prefers_working_sources_but_never_repeats(tmp_path: Path) -> None:
    memory = SourceHealth(tmp_path, rng=random.Random(7))
    for _ in range(6):
        memory.record({"Buena": True, "Otra": True, "Muerta": False})
    names = ["Buena", "Otra", "Muerta"]
    firsts = 0
    for _ in range(200):
        chosen = memory.pick([source(n) for n in names], 2)
        assert len({s.name for s in chosen}) == 2
        firsts += "Muerta" not in {s.name for s in chosen}
    assert firsts > 160  # la muerta casi nunca entra entre las dos primeras
    assert len(memory.pick([source("A")], 5)) == 1


def test_damaged_file_is_ignored_and_rewritten(tmp_path: Path) -> None:
    (tmp_path / health.FILE).write_text("{no es json", encoding="utf-8")
    memory = SourceHealth(tmp_path)
    assert memory.weight("X") == 1.0
    memory.record({"X": True})
    assert memory.weight("X") > 0.5
    assert memory.pick([source("X")], 1)[0].name == "X"


def test_old_history_fades(tmp_path: Path) -> None:
    memory = SourceHealth(tmp_path)
    for _ in range(health.WINDOW + 10):
        memory.record({"S": False})
    memory.record({"S": True})
    for _ in range(30):
        memory.record({"S": True})
    assert memory.weight("S") > 0.5  # lo reciente pesa más que lo viejo
