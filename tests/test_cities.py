# -*- coding: utf-8 -*-
"""The built-in city list for the weather location."""

from __future__ import absolute_import, division, print_function, unicode_literals

from dornix_dashboard import config
from dornix_dashboard.core import cities


def test_rows_are_complete_and_unique():
    ids = [row[0] for row in cities.CITIES]
    assert len(ids) == len(set(ids)) >= 200
    for row in cities.CITIES:
        assert len(row) == 7
        assert all(row[1:5]), row
        assert -90 <= row[5] <= 90 and -180 <= row[6] <= 180, row


def test_labels_follow_the_language():
    paris = next(row for row in cities.CITIES if row[0] == "paris")
    assert cities.label(paris, "en") == "Paris, France"
    assert cities.label(paris, "ru") == "Париж, Франция"
    assert cities.label(paris, "fr") == "Paris, France"
    labels = [label for _id, label in cities.choices("ru")]
    assert labels == sorted(labels, key=lambda text: text.lower())


def test_search_words_cover_both_languages():
    words = cities.search_words()["paris"].lower()
    assert "paris" in words and "париж" in words


def test_city_wins_over_own_coordinates():
    assert config._weather_location("paris", (1.0, 2.0)) == cities.coords_of("paris")
    assert config._weather_location(None, (1.0, 2.0)) == (1.0, 2.0)
    assert config._weather_location("nowhere", [1.0, 2.0]) == (1.0, 2.0)
    assert config._weather_location(None, None) is None
