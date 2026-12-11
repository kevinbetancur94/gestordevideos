"""La etiqueta «incesto» en gustos, emociones y recomendaciones.

Es una etiqueta de contenido para adultos como las demás: solo existe para quien
confirmó ser mayor de edad. Estas pruebas fijan que quede así.
"""

import random

import pytest

import strings
from core import insights, tastes
from core.suggest import moods

TAG = "incesto"
MOODS_WITH_IT = ("wild", "night", "direct")


def test_it_is_an_explicit_adult_taste_with_a_name() -> None:
    assert TAG in tastes.EXPLICIT and TAG in tastes.ADULT
    assert TAG not in tastes.GENERAL and TAG not in tastes.SUGGESTIVE
    assert strings.UI_TASTE_LABELS[TAG] == "Incesto"


def test_without_the_adult_confirmation_it_is_never_kept() -> None:
    assert tastes.clean(["incesto", "Incesto "], adult=False) == []
    assert tastes.clean(["incesto", "accion", "incesto"], adult=True) == [
        "incesto",
        "accion",
    ]


@pytest.mark.parametrize(
    "title", ["Incesto en familia", "STEPMOM caught", "step-dad and me", "stepsis trip"]
)
def test_titles_with_those_words_teach_the_taste(title: str) -> None:
    assert TAG in insights.tags_in(title)


@pytest.mark.parametrize(
    "title",
    [
        "Cenicienta, la madrastra y la calabaza",
        "Documental sobre las tradiciones",
        "Receta de arepas",
    ],
)
def test_ordinary_titles_do_not_trigger_it(title: str) -> None:
    assert TAG not in insights.tags_in(title)


@pytest.mark.parametrize("mood", MOODS_WITH_IT)
def test_the_moods_that_fit_include_it_for_adults(mood: str) -> None:
    assert TAG in moods.POOLS[mood]  # type: ignore[index]
    seen = {
        tag
        for seed in range(200)
        for tag in moods.pick(mood, [TAG], True, [], random.Random(seed))  # type: ignore[arg-type]
    }
    assert TAG in seen


def test_a_chosen_taste_wins_inside_the_pool() -> None:
    picked = moods.pick("wild", [TAG], True, [], random.Random(1))
    assert picked == [TAG]


def test_intense_uses_it_when_it_is_the_only_explicit_taste() -> None:
    assert moods.pick("intense", ["accion", TAG], True, [], random.Random(1)) == [TAG]


@pytest.mark.parametrize(
    "mood", sorted(moods.POOLS) + ["soft", "intense", "same", "new"]
)
def test_it_never_comes_out_for_someone_not_confirmed_as_adult(mood: str) -> None:
    for seed in range(60):
        picked = moods.pick(mood, [TAG, "accion"], False, [TAG], random.Random(seed))  # type: ignore[arg-type]
        assert TAG not in picked
