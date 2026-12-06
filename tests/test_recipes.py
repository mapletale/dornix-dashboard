# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

import os

import pytest

from dornix_dashboard.convert_recipes import split_ingredient
from dornix_dashboard.core import recipes
from dornix_dashboard.core.recipes_legacy import _RANGE_RE, BULLET_RE
from dornix_dashboard.core.compat import string_types, to_text


@pytest.mark.parametrize(
    "line, amount, unit, name",
    [
        ("300 g flour", 300, "g", "flour"),
        ("3 eggs", 3, None, "eggs"),
        ("Salt to taste", None, None, "Salt to taste"),
    ],
)
def test_split_ingredient(line, amount, unit, name):
    parsed = split_ingredient(line)
    assert parsed["amount"] == amount and parsed["name"] == name
    if unit:
        assert parsed["unit"] == unit


def test_unicode_patterns():
    assert BULLET_RE.match("• мука")
    assert not BULLET_RE.match("u2 x")
    assert not _RANGE_RE.match("123")
    assert _RANGE_RE.match("1–3")


def test_save_rename_and_keep_one_file(tmp_path):
    manager = recipes.RecipeManager(to_text(tmp_path))
    filename, error = manager.save(
        {"title": "Борщ", "steps": ["варить"], "ingredients": [{"amount": 2, "name": "свёкла"}]}
    )
    assert error is None and manager.files == [filename]
    recipe = manager.get_recipe(manager.index_of(filename))
    assert recipe["title"] == "Борщ" and not recipe["error"]
    same, error = manager.save(dict(recipe, title="Борщ"), filename=filename)
    assert same == filename and manager.files == [filename]
    renamed, error = manager.save(dict(recipe, title="Борщ зелёный"), filename=same)
    assert error is None and manager.files == [renamed]


@pytest.mark.parametrize(
    "text",
    [
        '{"title":"x","tags":" "}',
        '{"title":"x","tags":5,"ingredients":{"a":1},"steps":"one"}',
        "[1]",
        "{bad",
        '{"title":{"a":1}}',
    ],
)
def test_malformed_json_never_raises(text):
    recipe = recipes.parse_json(text, "b.json")
    assert isinstance(recipe["title"], string_types)
    assert isinstance(recipe["ingredients"], list)
    assert isinstance(recipe["steps"], list)


def test_example_recipes(tmp_path, monkeypatch):
    from dornix_dashboard import config
    monkeypatch.setattr(config, "RECIPES_SAMPLES_ON_START", True, raising=False)
    monkeypatch.setattr(config, "DATA_DIR", to_text(tmp_path / "data"))
    folder = tmp_path / "new"
    manager = recipes.RecipeManager(to_text(folder), language="ru")
    count = manager.get_count()
    assert count >= 8
    titles = [manager.get_recipe(i)["title"] for i in range(count)]
    assert "Борщ" in titles and all(
        manager.get_recipe(i).get("error") is None for i in range(count)
    )
    assert manager.install_samples("ru") == 0  # nothing twice
    assert manager.install_samples("en") >= 8  # other language: added beside
    # A folder that already exists (with the user's own recipes) gets the
    # examples beside them, once: deleted by hand, they do not come back.
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "own.json").write_text('{"title": "Own", "ingredients": [], "steps": []}')
    manager = recipes.RecipeManager(to_text(mine), language="en")
    assert manager.get_count() >= 9
    for name in os.listdir(to_text(mine)):
        if name != "own.json":
            os.remove(to_text(mine / name))
    assert recipes.RecipeManager(to_text(mine), language="en").get_count() == 1
    assert recipes.sample_folder("xx").endswith("en")


def test_list_names_come_from_file_names():
    assert recipes._title_from_filename("гречка_с_грибами.json") == "Гречка с грибами"
    assert recipes._title_from_filename("Pasta carbonara.json") == "Pasta carbonara"
