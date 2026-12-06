# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function, unicode_literals

from dornix_dashboard.core.shopping import ShoppingList


def test_add_dedup_and_order():
    shop = ShoppingList(persist=False)
    calls = []
    shop.add_listener(lambda: calls.append(1))
    assert shop.add("  Milk ") and not shop.add("milk") and not shop.add("   ")
    assert shop.add_many(["Eggs", "MILK", "Bread"], source="Pancakes") == 2
    assert [i["text"] for i in shop.get_items()] == ["Milk", "Eggs", "Bread"]
    shop.toggle(0)
    assert [i["text"] for i in shop.get_items()] == ["Eggs", "Bread", "Milk"]
    assert shop.count_open() == 2 and shop.as_text() == "Eggs\nBread"
    assert shop.add("milk")  # un-ticks it
    assert shop.count_open() == 3
    shop.toggle(1)  # Eggs
    assert shop.clear_done() == 1 and [i["text"] for i in shop.items] == ["Milk", "Bread"]
    shop.remove(5)  # out of range: ignored
    shop.remove(0)
    assert [i["text"] for i in shop.get_items()] == ["Bread"]
    shop.clear()
    assert shop.get_items() == [] and calls


def test_saved_between_runs(sandbox):
    shop = ShoppingList()
    shop.add_many(["Flour", "Sugar"])
    shop.toggle(1)
    again = ShoppingList()
    assert [(i["text"], i["done"]) for i in again.get_items()] == [
        ("Flour", False),
        ("Sugar", True),
    ]
