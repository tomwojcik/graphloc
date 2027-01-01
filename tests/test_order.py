from __future__ import annotations

import random

from graphloc.order import reading_order


def test_one_branch_after_the_other_and_then_where_they_meet() -> None:
    links = {"start": ["left", "right"], "end": [], "left": ["left_2"], "right": ["end"], "left_2": ["end"]}
    assert reading_order(links) == (["start", "left", "left_2", "right", "end"], set())


def test_a_menu_that_one_returns_to() -> None:
    links = {"hello": ["menu"], "menu": ["ask", "leave"], "ask": ["answer"], "answer": ["menu"], "leave": []}
    assert reading_order(links, ["hello"]) == (["hello", "menu", "ask", "answer", "leave"], {("answer", "menu")})


def test_lines_without_links_stay_in_the_order_of_the_file() -> None:
    assert reading_order({"c": [], "a": [], "b": []})[0] == ["c", "a", "b"]


def test_circles_that_nothing_leads_into() -> None:
    order, returns = reading_order({"a": ["a"], "b": ["c"], "c": ["b"], "d": []})
    assert sorted(order) == ["a", "b", "c", "d"] and returns == {("a", "a"), ("c", "b")}


def test_long_scenes() -> None:
    names = [str(number) for number in range(20_000)]
    links = {name: names[index + 1:index + 2] for index, name in enumerate(names)}
    assert reading_order(links)[0] == names


def test_any_graph() -> None:
    """Every line once, and never before a line that leads to it, except over the links that return."""
    chance = random.Random(1)
    for _ in range(500):
        names = [str(number) for number in range(chance.randint(1, 9))]
        links = {name: chance.sample(names, chance.randint(0, min(3, len(names)))) for name in names}
        order, returns = reading_order(links, chance.sample(names, chance.randint(0, 2) if len(names) > 1 else 0))
        assert sorted(order) == sorted(names)
        place = {name: index for index, name in enumerate(order)}
        for name, targets in links.items():
            for target in targets:
                assert (name, target) in returns or place[name] < place[target], (links, order)
