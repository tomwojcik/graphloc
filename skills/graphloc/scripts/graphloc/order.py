"""The order in which a scene is read, although it is a graph."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

Links = Mapping[str, Sequence[str]]


def reading_order(links: Links, starts: Iterable[str] = ()) -> tuple[list[str], set[tuple[str, str]]]:
    """Depth first, and a line where branches meet comes after all of them.

    links: every line of the scene, in the order of the file, with the lines of the same scene that can follow.
    Returns the order, and the links that lead back to an earlier line. Conversations may go round in circles.
    """
    led_to = {target for targets in links.values() for target in targets}
    roots = list(dict.fromkeys([*starts, *(name for name in links if name not in led_to)]))
    reached = set(_depth_first(links, roots)[0])
    for name in links:
        if name not in reached:
            # A circle that nothing leads into
            roots.append(name)
            reached |= set(_depth_first(links, [name])[0])

    returns = _depth_first(links, roots)[1]
    onward = {name: [target for target in targets if (name, target) not in returns] for name, targets in links.items()}
    # Whoever is left last comes first, so everything goes in backwards
    left = _depth_first({name: targets[::-1] for name, targets in onward.items()}, roots[::-1])[0]
    return left[::-1], returns


def _depth_first(links: Links, roots: Iterable[str]) -> tuple[list[str], set[tuple[str, str]]]:
    """The lines in the order in which they are left, and the links to a line that is still open. Without recursion, because scenes can be long."""
    left: list[str] = []
    returns: set[tuple[str, str]] = set()
    is_open: dict[str, bool] = {}
    for root in roots:
        if root in is_open:
            continue
        is_open[root] = True
        path = [(root, iter(links[root]))]
        while path:
            name, rest = path[-1]
            for target in rest:
                if target not in is_open:
                    is_open[target] = True
                    path.append((target, iter(links[target])))
                    break
                if is_open[target]:
                    returns.add((name, target))
            else:
                path.pop()
                is_open[name] = False
                left.append(name)
    return left, returns
